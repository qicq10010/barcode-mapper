#!/bin/sh
# 通用安装脚本: 不是 Debian/Ubuntu 系的 Linux 用这个 (也可用于 .deb 装不上的机器)
#   sudo sh install.sh              安装 / 升级
#   sudo sh install.sh --uninstall  卸载 (映射表保留)
set -e
cd "$(dirname "$0")"

[ "$(id -u)" = 0 ] || { echo "请用 root 运行: sudo sh install.sh"; exit 1; }

if command -v dpkg >/dev/null 2>&1 && dpkg -s barcode-mapper 2>/dev/null | grep -q '^Status: install ok installed'; then
    echo "这台机器已经用 .deb 装过了, 请继续用 .deb 升级或卸载, 混着装会乱。"
    exit 1
fi

if [ "${1:-}" = "--uninstall" ]; then
    [ -f /usr/lib/barcode-mapper/setup.sh ] && sh /usr/lib/barcode-mapper/setup.sh remove
    rm -rf /usr/lib/barcode-mapper /usr/share/doc/barcode-mapper
    rm -f /usr/bin/barcode-mapperd /usr/bin/barcode-mapper-gui \
          /lib/systemd/system/barcode-mapper.service \
          /usr/lib/systemd/system/barcode-mapper.service \
          /usr/share/applications/barcode-mapper.desktop \
          /usr/share/icons/hicolor/scalable/apps/barcode-mapper.svg
    [ -d /run/systemd/system ] && systemctl daemon-reload || true
    echo "已卸载。映射表还在 /var/lib/barcode-mapper/，不要了可以手动删。"
    exit 0
fi

command -v python3 >/dev/null 2>&1 || {
    echo "没有找到 python3。这是唯一的依赖, 请先用系统的软件管理器装上:"
    echo "  yum/dnf install python3 ・ zypper install python3 ・ pacman -S python"
    exit 1
}
python3 -c 'import sys; sys.exit(sys.version_info < (3, 4))' || {
    echo "python3 版本太旧: $(python3 -V 2>&1), 需要 3.4 或以上。"; exit 1; }

(cd files && tar cf - usr) | (cd / && tar xf - --no-same-owner)
if [ -d /run/systemd/system ]; then
    U=/lib/systemd/system; [ -d "$U" ] || U=/usr/lib/systemd/system
    mkdir -p "$U"
    install -m 0644 files/lib/systemd/system/barcode-mapper.service "$U/"
fi
sh /usr/lib/barcode-mapper/setup.sh install
