# -*- coding: utf-8 -*-
"""
直接和 Linux 内核的 evdev / uinput 接口打交道, 只用 Python 标准库。

以前用第三方库 python3-evdev, 但很多收银机装不上(系统太旧、断网、没有软件源)。
这里只实现本程序用得到的那一小部分, 接口名字和 evdev 库保持一致。

Pure-stdlib replacement for the small part of python-evdev this tool needs.
兼容 / works with: Python 3.4+, 32/64 位 x86 和 ARM。
"""

import errno
import fcntl
import glob
import os
import struct
import subprocess
import time


class _Codes(object):
    """linux/input-event-codes.h 里用到的常量"""
    EV_SYN = 0
    EV_KEY = 1
    SYN_REPORT = 0
    SYN_DROPPED = 3


ecodes = _Codes()


def _define(first, names):
    for i, n in enumerate(names.split()):
        setattr(_Codes, "KEY_" + n, first + i)


_define(1, "ESC 1 2 3 4 5 6 7 8 9 0 MINUS EQUAL BACKSPACE TAB")
_define(16, "Q W E R T Y U I O P LEFTBRACE RIGHTBRACE ENTER LEFTCTRL")
_define(30, "A S D F G H J K L SEMICOLON APOSTROPHE GRAVE LEFTSHIFT BACKSLASH")
_define(44, "Z X C V B N M COMMA DOT SLASH RIGHTSHIFT KPASTERISK LEFTALT SPACE")
_define(71, "KP7 KP8 KP9 KPMINUS KP4 KP5 KP6 KPPLUS KP1 KP2 KP3 KP0 KPDOT")
_define(96, "KPENTER RIGHTCTRL KPSLASH")

# struct input_event: 两个 long 的时间戳 + type + code + value
_EVENT = struct.Struct("llHHi")

_EVIOCGRAB = 0x40044590
_EVIOCGNAME_256 = 0x81004506
_UI_SET_EVBIT = 0x40045564
_UI_SET_KEYBIT = 0x40045565
_UI_DEV_CREATE = 0x5501
_UI_DEV_DESTROY = 0x5502

UINPUT_NODES = ("/dev/uinput", "/dev/input/uinput", "/dev/misc/uinput")


class InputEvent(object):
    __slots__ = ("ts", "type", "code", "value")

    def __init__(self, ts, type_, code, value):
        self.ts = ts
        self.type = type_
        self.code = code
        self.value = value


def list_devices():
    return sorted(glob.glob("/dev/input/event*"))


def device_name(path):
    """不打开设备就读到它的名字; 读不到返回 None"""
    p = "/sys/class/input/%s/device/name" % os.path.basename(path)
    try:
        with open(p, "rb") as f:
            return f.read().strip().decode("utf-8", "replace")
    except OSError:
        return None


class InputDevice(object):
    def __init__(self, path):
        self.path = path
        self.fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK)
        try:
            raw = fcntl.ioctl(self.fd, _EVIOCGNAME_256, b"\0" * 256)
        except (OSError, IOError):
            os.close(self.fd)
            raise
        self.name = raw.split(b"\0", 1)[0].decode("utf-8", "replace")

    def grab(self):
        fcntl.ioctl(self.fd, _EVIOCGRAB, 1)

    def ungrab(self):
        fcntl.ioctl(self.fd, _EVIOCGRAB, 0)

    def read(self):
        """取出当前所有待读事件; 没有就返回空表; 设备拔掉抛 OSError"""
        try:
            data = os.read(self.fd, _EVENT.size * 256)
        except OSError as ex:
            if ex.errno in (errno.EAGAIN, errno.EINTR):
                return []
            raise
        if not data:
            raise OSError(errno.ENODEV, "device closed")
        out = []
        for off in range(0, len(data) - _EVENT.size + 1, _EVENT.size):
            sec, usec, t, c, v = _EVENT.unpack_from(data, off)
            out.append(InputEvent(sec + usec / 1e6, t, c, v))
        return out

    def drain(self):
        """丢掉缓冲区里残留的事件"""
        while self.read():
            pass

    def close(self):
        if self.fd >= 0:
            os.close(self.fd)
            self.fd = -1


def find_uinput():
    """找到 uinput 节点; 没有就尝试加载内核模块"""
    for attempt in range(2):
        for p in UINPUT_NODES:
            if os.path.exists(p):
                return p
        if attempt == 0:
            for exe in ("/sbin/modprobe", "/usr/sbin/modprobe", "modprobe"):
                try:
                    if subprocess.call([exe, "uinput"]) == 0:
                        break
                except OSError:
                    continue
            time.sleep(0.5)
    return None


class UInput(object):
    """虚拟键盘。用老式的 write(uinput_user_dev) 创建, 新旧内核都支持。"""

    def __init__(self, name):
        path = find_uinput()
        if path is None:
            raise OSError(errno.ENOENT, "内核没有 uinput 支持 / no uinput in this kernel")
        self.fd = os.open(path, os.O_WRONLY | os.O_NONBLOCK)
        try:
            fcntl.ioctl(self.fd, _UI_SET_EVBIT, ecodes.EV_KEY)
            # 声明成一把完整键盘(1~111), 否则有些桌面不把它当键盘
            for code in range(1, 112):
                fcntl.ioctl(self.fd, _UI_SET_KEYBIT, code)
            os.write(self.fd, user_dev(name))
            fcntl.ioctl(self.fd, _UI_DEV_CREATE)
        except (OSError, IOError):
            os.close(self.fd)
            raise

    def write(self, type_, code, value):
        os.write(self.fd, _EVENT.pack(0, 0, type_, code, value))

    def syn(self):
        self.write(ecodes.EV_SYN, ecodes.SYN_REPORT, 0)

    def close(self):
        if self.fd >= 0:
            try:
                fcntl.ioctl(self.fd, _UI_DEV_DESTROY)
            except (OSError, IOError):
                pass
            os.close(self.fd)
            self.fd = -1


def user_dev(name):
    """struct uinput_user_dev: name[80], input_id, ff_effects_max, 4 x abs[64]"""
    return struct.pack("80sHHHHI256i",
                       name.encode("utf-8")[:79], 0x03, 0x1209, 0xBC01, 1, 0,
                       *([0] * 256))
