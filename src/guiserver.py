#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
条码映射管理界面 —— 本地 web 服务 (只监听 127.0.0.1)

以普通桌面用户身份运行, 负责读写:
    config.json   总开关 / 扫码枪列表 / 参数
    mapping.csv   映射表
只读:
    status.json   守护进程状态
    recent.json   最近扫描

守护进程会自动感知这两个文件的变化, 所以界面改完即时生效,
不需要 sudo, 也不需要重启服务。
"""

import base64
import csv
import io
import json
import os
import re
import secrets
import socket
import sys
import threading
import time
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse, parse_qs

DATA_DIR = os.environ.get("BARCODE_MAPPER_DATA", "/var/lib/barcode-mapper")
WEB_DIR = os.environ.get(
    "BARCODE_MAPPER_WEB",
    os.path.join(os.path.dirname(os.path.abspath(__file__)), "web"),
)
CONFIG_F = os.path.join(DATA_DIR, "config.json")
MAPPING_F = os.path.join(DATA_DIR, "mapping.csv")
STATUS_F = os.path.join(DATA_DIR, "status.json")
RECENT_F = os.path.join(DATA_DIR, "recent.json")
TOKEN_F = os.path.join(DATA_DIR, "gui-token")

HOST = "127.0.0.1"
PORT = int(os.environ.get("BARCODE_MAPPER_PORT", "7623"))

DEFAULT_CONFIG = {
    "enabled": True,
    "devices": [],
    "key_delay": 0.002,
    "frame_timeout": 0.30,
    "kill_barcode": "99900000000001",
    "recent_limit": 40,
}

# 绝对不能接管的设备 (与守护进程保持一致)
NEVER_GRAB = [
    "barcode-mapper-virtual-kbd", "ilitek", "mouse", "alipay",
    "power button", "sleep button", "video bus", "hda ", "alsa",
]
# 高危: 允许勾选但会警告
RISKY = ["keyboard"]

TOKEN = secrets.token_urlsafe(24)
LOCK = threading.Lock()


# ---------------- 工具 ----------------

def atomic_write(path, text):
    tmp = path + ".tmp.%d" % os.getpid()
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(text)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)
    try:
        os.chmod(path, 0o664)
    except OSError:
        pass


def read_json(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def load_config():
    cfg = dict(DEFAULT_CONFIG)
    raw = read_json(CONFIG_F, {})
    if isinstance(raw, dict):
        cfg.update(raw)
    return cfg


def save_config(cfg):
    atomic_write(CONFIG_F, json.dumps(cfg, ensure_ascii=False, indent=2))


def load_mapping():
    rows = []
    try:
        with open(MAPPING_F, newline="", encoding="utf-8-sig") as f:
            for row in csv.reader(f):
                if not row or len(row) < 2:
                    continue
                src, dst = row[0].strip(), row[1].strip()
                if not src or src.startswith("#") or src == "原条码":
                    continue
                note = row[2].strip() if len(row) > 2 else ""
                rows.append({"src": src, "dst": dst, "note": note})
    except FileNotFoundError:
        pass
    return rows


def save_mapping(rows):
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(["原条码", "新条码", "备注"])
    for r in rows:
        w.writerow([r["src"], r["dst"], r.get("note", "")])
    atomic_write(MAPPING_F, buf.getvalue())


CODE_RE = re.compile(r"^[0-9A-Za-z\-_.]{1,64}$")


def clean_code(v):
    """把表格里常见的脏数据洗干净: 科学计数法 / 浮点尾巴 / 空格"""
    if v is None:
        return ""
    if isinstance(v, float):
        if v == int(v):
            return str(int(v))
        return repr(v)
    if isinstance(v, int):
        return str(v)
    s = str(v).strip().replace(" ", "")
    if not s:
        return ""
    # 6.9012E+12 这种还原不回去, 直接判为坏数据
    if re.match(r"^\d+(\.\d+)?[eE][+-]?\d+$", s):
        return "!SCI!"
    if re.match(r"^\d+\.0+$", s):
        s = s.split(".")[0]
    return s


def list_input_devices():
    """不依赖 evdev, 直接读 /proc/bus/input/devices"""
    out = []
    src = os.environ.get("BARCODE_MAPPER_DEVSRC", "/proc/bus/input/devices")
    try:
        with open(src, encoding="utf-8", errors="replace") as f:
            text = f.read()
    except OSError:
        return out
    for block in text.split("\n\n"):
        name = None
        handlers = ""
        phys = ""
        for line in block.splitlines():
            if line.startswith('N: Name='):
                name = line.split("=", 1)[1].strip().strip('"')
            elif line.startswith("H: Handlers="):
                handlers = line.split("=", 1)[1].strip()
            elif line.startswith("P: Phys="):
                phys = line.split("=", 1)[1].strip()
        if not name:
            continue
        ev = ""
        for h in handlers.split():
            if h.startswith("event"):
                ev = "/dev/input/" + h
        if not ev:
            continue
        low = name.lower()
        out.append({
            "name": name,
            "path": ev,
            "phys": phys,
            "is_kbd": "kbd" in handlers,
            "blocked": any(b in low for b in NEVER_GRAB),
            "risky": any(b in low for b in RISKY),
        })
    out.sort(key=lambda d: d["name"].lower())
    return out


def parse_table(filename, data_bytes):
    """返回 (rows, warnings)。rows = [{src,dst,note}]"""
    warn = []
    rows = []
    name = (filename or "").lower()

    if name.endswith((".xlsx", ".xlsm")):
        try:
            import openpyxl
        except ImportError:
            raise RuntimeError("@no_openpyxl")
        wb = openpyxl.load_workbook(io.BytesIO(data_bytes), data_only=True)
        ws = wb[wb.sheetnames[0]]
        raw_rows = []
        for r in ws.iter_rows(values_only=True):
            raw_rows.append(list(r) if r else [])
    else:
        text = None
        for enc in ("utf-8-sig", "gbk", "utf-8", "latin-1"):
            try:
                text = data_bytes.decode(enc)
                break
            except UnicodeDecodeError:
                continue
        if text is None:
            raise RuntimeError("@bad_encoding")
        sample = text[:4096]
        delim = ","
        for d in [",", "\t", ";"]:
            if sample.count(d) > sample.count(delim):
                delim = d
        raw_rows = [r for r in csv.reader(io.StringIO(text), delimiter=delim)]

    for idx, r in enumerate(raw_rows, 1):
        if not r or len(r) < 2:
            continue
        src = clean_code(r[0])
        dst = clean_code(r[1])
        note = ""
        if len(r) > 2 and r[2] is not None:
            note = str(r[2]).strip()
        if not src or not dst:
            continue
        if src in ("原条码", "原条形码") or dst in ("新条码", "新条形码"):
            continue
        if src == "!SCI!" or dst == "!SCI!":
            warn.append({"code": "sci", "line": idx})
            continue
        if not CODE_RE.match(src) or not CODE_RE.match(dst):
            warn.append({"code": "bad_char", "line": idx,
                         "detail": "%s / %s" % (src[:20], dst[:20])})
            continue
        rows.append({"src": src, "dst": dst, "note": note})
    return rows, warn


# ---------------- HTTP ----------------

class Handler(BaseHTTPRequestHandler):
    server_version = "BarcodeMapperGUI/2.0"

    def log_message(self, fmt, *args):
        pass

    # --- 响应helper ---

    def _send(self, code, body, ctype="application/json; charset=utf-8",
              extra_headers=None):
        if isinstance(body, str):
            body = body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        for k, v in (extra_headers or {}).items():
            self.send_header(k, v)
        self.end_headers()
        try:
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def _json(self, obj, code=200):
        self._send(code, json.dumps(obj, ensure_ascii=False))

    def _err(self, msg, code=400, ec=""):
        self._json({"ok": False, "error": msg, "code": ec}, code)

    def _auth_ok(self):
        if self.headers.get("X-Token") == TOKEN:
            return True
        return False

    def _origin_ok(self):
        o = self.headers.get("Origin")
        if not o:
            return True
        try:
            h = urlparse(o)
        except Exception:
            return False
        return h.hostname in ("127.0.0.1", "localhost")

    # --- GET ---

    def do_GET(self):
        u = urlparse(self.path)
        path = u.path

        if path.startswith("/api/"):
            if not self._auth_ok():
                return self._err("未授权，请从菜单重新打开本程序", 403, "unauth")
            return self._api_get(path)

        if path in ("/", "/index.html"):
            q = parse_qs(u.query)
            if q.get("t", [""])[0] != TOKEN:
                return self._send(
                    403,
                    "<meta charset=utf-8><body style='font-family:sans-serif;padding:40px'>"
                    "<h2>请从「应用程序菜单 → 条码映射管理」打开本程序</h2>"
                    "<p>直接输入网址无法进入。</p></body>",
                    "text/html; charset=utf-8")
            return self._serve_file("index.html")

        if re.match(r"^/[A-Za-z0-9_.\-]+$", path):
            return self._serve_file(path[1:])
        return self._send(404, "not found", "text/plain; charset=utf-8")

    def _serve_file(self, name):
        full = os.path.normpath(os.path.join(WEB_DIR, name))
        if not full.startswith(os.path.abspath(WEB_DIR)) or not os.path.isfile(full):
            return self._send(404, "not found", "text/plain; charset=utf-8")
        ctype = "text/html; charset=utf-8"
        if name.endswith(".js"):
            ctype = "text/javascript; charset=utf-8"
        elif name.endswith(".css"):
            ctype = "text/css; charset=utf-8"
        elif name.endswith(".svg"):
            ctype = "image/svg+xml"
        with open(full, "rb") as f:
            body = f.read()
        if name == "index.html":
            body = body.replace(b"__TOKEN__", TOKEN.encode())
        return self._send(200, body, ctype)

    def _api_get(self, path):
        if path == "/api/state":
            with LOCK:
                cfg = load_config()
                rows = load_mapping()
            status = read_json(STATUS_F, {})
            recent = read_json(RECENT_F, [])
            alive = _daemon_alive(status)
            return self._json({
                "ok": True,
                "config": cfg,
                "mappings": rows,
                "status": status,
                "alive": alive,
                "recent": recent if isinstance(recent, list) else [],
                "devices": list_input_devices(),
                "has_xlsx": _has_openpyxl(),
            })
        if path == "/api/export":
            with LOCK:
                rows = load_mapping()
            buf = io.StringIO()
            w = csv.writer(buf, lineterminator="\n")
            w.writerow(["原条码", "新条码", "备注"])
            for r in rows:
                w.writerow([r["src"], r["dst"], r.get("note", "")])
            fn = "mapping-%s.csv" % time.strftime("%Y%m%d-%H%M")
            return self._send(
                200, "﻿" + buf.getvalue(), "text/csv; charset=utf-8",
                {"Content-Disposition": 'attachment; filename="%s"' % fn})
        return self._err("未知接口", 404, "no_route")

    # --- POST ---

    def do_POST(self):
        if not self._auth_ok() or not self._origin_ok():
            return self._err("未授权，请从菜单重新打开本程序", 403, "unauth")
        length = int(self.headers.get("Content-Length") or 0)
        if length > 32 * 1024 * 1024:
            return self._err("文件太大", 413, "too_big")
        raw = self.rfile.read(length) if length else b"{}"
        try:
            body = json.loads(raw.decode("utf-8"))
        except Exception:
            return self._err("请求格式错误", 400, "bad_json")

        path = urlparse(self.path).path
        try:
            with LOCK:
                return self._api_post(path, body)
        except Exception as ex:
            m = str(ex)
            if m.startswith("@"):
                return self._err(m, 400, m[1:])
            return self._err(m, 500, "server")

    def _api_post(self, path, body):
        if path == "/api/toggle":
            cfg = load_config()
            cfg["enabled"] = bool(body.get("enabled"))
            save_config(cfg)
            return self._json({"ok": True, "enabled": cfg["enabled"]})

        if path == "/api/devices":
            names = body.get("devices") or []
            clean = []
            for n in names:
                n = str(n).strip()
                if not n:
                    continue
                if any(b in n.lower() for b in NEVER_GRAB):
                    return self._err("这个设备不能接管：%s" % n, 400, "dev_blocked|" + n)
                if len(n) < 3:
                    return self._err("设备名太短，可能误抓其它设备：%s" % n, 400, "dev_short|" + n)
                clean.append(n)
            cfg = load_config()
            cfg["devices"] = clean
            save_config(cfg)
            return self._json({"ok": True, "devices": clean})

        if path == "/api/settings":
            cfg = load_config()
            for k, lo, hi in (("key_delay", 0.0, 0.2),
                              ("frame_timeout", 0.05, 3.0)):
                if k in body:
                    try:
                        v = float(body[k])
                    except (TypeError, ValueError):
                        return self._err("%s 不是数字" % k, 400, "nan|" + k)
                    cfg[k] = max(lo, min(hi, v))
            if "kill_barcode" in body:
                kb = str(body["kill_barcode"]).strip()
                if kb and not CODE_RE.match(kb):
                    return self._err("停用条码含非法字符", 400, "kill_bad")
                cfg["kill_barcode"] = kb
            save_config(cfg)
            return self._json({"ok": True, "config": cfg})

        if path == "/api/mapping/save":
            src = clean_code(body.get("src"))
            dst = clean_code(body.get("dst"))
            note = str(body.get("note") or "").strip()[:80]
            old = str(body.get("old_src") or "").strip()
            if not src or not dst:
                return self._err("原条码和新条码都要填", 400, "need_both")
            if src == "!SCI!" or dst == "!SCI!":
                return self._err("条码被表格软件改成了科学计数法，请重新输入", 400, "sci")
            if not CODE_RE.match(src) or not CODE_RE.match(dst):
                return self._err("条码只能是数字、字母和 - _ .", 400, "bad_char")
            if src == dst:
                return self._err("原条码和新条码一样，没有意义", 400, "same")
            rows = load_mapping()
            if old and old != src:
                rows = [r for r in rows if r["src"] != old]
            hit = False
            for r in rows:
                if r["src"] == src:
                    r["dst"], r["note"], hit = dst, note, True
                    break
            if not hit:
                rows.append({"src": src, "dst": dst, "note": note})
            save_mapping(rows)
            return self._json({"ok": True, "count": len(rows)})

        if path == "/api/mapping/delete":
            targets = set(str(s).strip() for s in (body.get("srcs") or []))
            if not targets:
                return self._err("没有选中任何行", 400, "none_sel")
            rows = load_mapping()
            before = len(rows)
            rows = [r for r in rows if r["src"] not in targets]
            save_mapping(rows)
            return self._json({"ok": True, "removed": before - len(rows),
                               "count": len(rows)})

        if path == "/api/mapping/bulk":
            targets = [str(s).strip() for s in (body.get("srcs") or []) if str(s).strip()]
            if not targets:
                return self._err("没有选中任何行", 400, "none_sel")

            set_dst = "dst" in body and str(body.get("dst") or "").strip() != ""
            dst = clean_code(body.get("dst")) if set_dst else ""
            if set_dst:
                if dst == "!SCI!":
                    return self._err("条码被表格软件改成了科学计数法，请重新输入",
                                     400, "sci")
                if not CODE_RE.match(dst):
                    return self._err("条码只能是数字、字母和 - _ .", 400, "bad_char")
                if dst in targets:
                    # 会让这一行自己映射自己
                    return self._err("新条码和选中的某个原条码一样，没有意义",
                                     400, "bulk_same")

            clear_note = bool(body.get("clear_note"))
            set_note = clear_note or ("note" in body
                                      and str(body.get("note") or "").strip() != "")
            note = "" if clear_note else str(body.get("note") or "").strip()[:80]

            if not set_dst and not set_note:
                return self._err("没有要修改的内容", 400, "no_change")

            rows = load_mapping()
            # 改之前先备份, 和导入一样
            if rows:
                try:
                    save_path_backup(rows, MAPPING_F + ".bak")
                except Exception:
                    pass

            tset = set(targets)
            changed = 0
            for r in rows:
                if r["src"] not in tset:
                    continue
                hit = False
                if set_dst and r["dst"] != dst:
                    r["dst"] = dst
                    hit = True
                if set_note and r.get("note", "") != note:
                    r["note"] = note
                    hit = True
                if hit:
                    changed += 1
            save_mapping(rows)
            return self._json({"ok": True, "changed": changed, "count": len(rows)})

        if path == "/api/import/preview":
            fn = str(body.get("filename") or "")
            try:
                data = base64.b64decode(body.get("data") or "")
            except Exception:
                return self._err("文件读取失败", 400, "read_fail")
            rows, warn = parse_table(fn, data)
            if not rows:
                return self._err("没有读到有效数据。"
                                 "请确认第一列是原条码、第二列是新条码。",
                                 400, "no_rows")
            cur = {r["src"]: r for r in load_mapping()}
            add, upd, same, dupe = [], [], [], []
            seen = set()
            for r in rows:
                if r["src"] in seen:
                    dupe.append(r["src"])
                    continue
                seen.add(r["src"])
                old = cur.get(r["src"])
                if old is None:
                    add.append(r)
                elif old["dst"] != r["dst"]:
                    upd.append({"src": r["src"], "dst": r["dst"],
                                "note": r["note"], "old_dst": old["dst"]})
                else:
                    same.append(r)
            return self._json({"ok": True, "add": add, "update": upd,
                               "same_count": len(same), "warn": warn,
                               "dupe": dupe[:20]})

        if path == "/api/import/apply":
            items = body.get("rows") or []
            mode = body.get("mode") or "merge"
            clean = []
            for r in items:
                src = clean_code(r.get("src"))
                dst = clean_code(r.get("dst"))
                if not src or not dst or src == "!SCI!" or dst == "!SCI!":
                    continue
                if not CODE_RE.match(src) or not CODE_RE.match(dst):
                    continue
                clean.append({"src": src, "dst": dst,
                              "note": str(r.get("note") or "")[:80]})
            if not clean:
                return self._err("没有可导入的数据", 400, "nothing")
            backup = ""
            rows = load_mapping()
            if rows:
                backup = MAPPING_F + ".bak"
                try:
                    save_path_backup(rows, backup)
                except Exception:
                    backup = ""
            if mode == "replace":
                rows = []
            cur = {r["src"]: r for r in rows}
            for r in clean:
                cur[r["src"]] = r
            merged = list(cur.values())
            save_mapping(merged)
            return self._json({"ok": True, "count": len(merged),
                               "imported": len(clean), "backup": backup})

        return self._err("未知接口", 404, "no_route")


def save_path_backup(rows, path):
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(["原条码", "新条码", "备注"])
    for r in rows:
        w.writerow([r["src"], r["dst"], r.get("note", "")])
    atomic_write(path, buf.getvalue())


def _daemon_alive(status):
    """进程还在 + 状态文件是新的, 两条都满足才算在跑"""
    try:
        pid = int(status.get("pid") or 0)
    except (TypeError, ValueError):
        return False
    if pid <= 0:
        return False
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        pass          # 进程存在但不是本用户的(守护进程是 root), 算活着
    except OSError:
        return False
    try:
        age = time.time() - os.path.getmtime(STATUS_F)
    except OSError:
        return False
    return age < 15


def _has_openpyxl():
    try:
        import openpyxl  # noqa: F401
        return True
    except ImportError:
        return False


def port_in_use(host, port):
    s = socket.socket()
    s.settimeout(0.4)
    try:
        s.connect((host, port))
        return True
    except Exception:
        return False
    finally:
        s.close()


def main():
    os.makedirs(DATA_DIR, exist_ok=True)
    if port_in_use(HOST, PORT):
        # 已经有一份在跑, 复用它的 token
        try:
            with open(TOKEN_F, encoding="utf-8") as f:
                print(f.read().strip())
            return 0
        except OSError:
            sys.stderr.write("端口 %d 被占用\n" % PORT)
            return 1

    try:
        with open(TOKEN_F, "w", encoding="utf-8") as f:
            f.write(TOKEN)
        os.chmod(TOKEN_F, 0o600)
    except OSError as ex:
        sys.stderr.write("无法写入 %s: %s\n" % (TOKEN_F, ex))
        return 1

    srv = ThreadingHTTPServer((HOST, PORT), Handler)
    srv.daemon_threads = True
    print(TOKEN)
    sys.stdout.flush()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
