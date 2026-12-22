#!/bin/sh
# 安装后 / 卸载前的公共步骤, .deb 和 install.sh 共用
#   setup.sh install   建数据目录、迁移旧数据、启动服务
#   setup.sh remove    停服务、关界面
set -e

DATA=/var/lib/barcode-mapper
OLD=/opt/barcode-mapper
OLDUNIT=/etc/systemd/system/barcode-mapper.service
INITD=/etc/init.d/barcode-mapper
LIB=/usr/lib/barcode-mapper

# systemd 真的在当 1 号进程才算 (容器里、老系统上可能只有命令没有服务)
has_systemd() { [ -d /run/systemd/system ] && command -v systemctl >/dev/null 2>&1; }

stop_gui() {
    # 旧版界面进程不退出的话, 升级后打开的还是旧界面
    pkill -f "$LIB/guiserver.py" >/dev/null 2>&1 || true
}

do_install() {
# ---------- 1. 用户与目录 ----------
OWNER=""
if [ -n "${SUDO_USER:-}" ] && [ "$SUDO_USER" != "root" ] \
   && id "$SUDO_USER" >/dev/null 2>&1; then
    OWNER="$SUDO_USER"
fi
if [ -z "$OWNER" ]; then
    OWNER=$(awk -F: '$3>=1000 && $3<65534 && $7!~/(nologin|false)$/{print $1; exit}' \
            /etc/passwd 2>/dev/null || true)
fi
[ -n "$OWNER" ] || OWNER=root

mkdir -p "$DATA"
chown "$OWNER": "$DATA" 2>/dev/null || true
chmod 0775 "$DATA"

# ---------- 2. 顶掉 1.x 的旧服务 ----------
# /etc 下的 unit 会盖住 /lib 下的同名 unit, 必须先挪走
if [ -f "$OLDUNIT" ] && grep -q "$OLD" "$OLDUNIT" 2>/dev/null; then
    echo "检测到旧版 barcode-mapper 服务，正在接管…"
    systemctl stop barcode-mapper.service >/dev/null 2>&1 || true
    systemctl disable barcode-mapper.service >/dev/null 2>&1 || true
    mv -f "$OLDUNIT" "${OLDUNIT}.v1-backup" 2>/dev/null || true
fi

# ---------- 3. 迁移旧数据 ----------
if [ ! -f "$DATA/mapping.csv" ] && [ -f "$OLD/mapping.csv" ]; then
    cp -f "$OLD/mapping.csv" "$DATA/mapping.csv" 2>/dev/null \
        && echo "已导入旧版映射表: $OLD/mapping.csv"
fi
[ -f "$DATA/mapping.csv" ] || printf '原条码,新条码,备注\n' > "$DATA/mapping.csv"

if [ ! -f "$DATA/config.json" ]; then
    DEVJSON='[]'
    if [ -f "$OLD/barcode_mapper.py" ]; then
        DEVJSON=$(python3 - "$OLD/barcode_mapper.py" <<'PYEOF' 2>/dev/null || echo '[]'
import json, re, sys
try:
    src = open(sys.argv[1], encoding="utf-8", errors="replace").read()
    m = re.search(r"DEVICE_NAMES\s*=\s*\[(.*?)\]", src, re.S)
    names = re.findall(r'"([^"]+)"|\'([^\']+)\'', m.group(1)) if m else []
    out = [a or b for a, b in names]
    print(json.dumps([n for n in out if n.strip()]))
except Exception:
    print("[]")
PYEOF
)
        if [ "$DEVJSON" != "[]" ]; then echo "已导入旧版扫码枪设置: $DEVJSON"; fi
    fi
    cat > "$DATA/config.json" <<EOF
{
  "enabled": true,
  "devices": $DEVJSON,
  "key_delay": 0.002,
  "frame_timeout": 0.3,
  "kill_barcode": "99900000000001",
  "recent_limit": 40
}
EOF
fi

for f in mapping.csv config.json; do
    [ -f "$DATA/$f" ] || continue
    chown "$OWNER": "$DATA/$f" 2>/dev/null || true
    chmod 0664 "$DATA/$f"
done

# ---------- 4. 启动服务 ----------
stop_gui
modprobe uinput >/dev/null 2>&1 || true
if has_systemd; then
    systemctl daemon-reload >/dev/null 2>&1 || true
    systemctl enable barcode-mapper.service >/dev/null 2>&1 || true
    systemctl restart barcode-mapper.service >/dev/null 2>&1 || true
elif [ -d /etc/init.d ]; then
    install -m 0755 "$LIB/barcode-mapper.init" "$INITD"
    if command -v update-rc.d >/dev/null 2>&1; then
        update-rc.d barcode-mapper defaults >/dev/null 2>&1 || true
    elif command -v chkconfig >/dev/null 2>&1; then
        chkconfig --add barcode-mapper >/dev/null 2>&1 || true
    fi
    "$INITD" restart || true
else
    echo "没认出这台机器的开机服务系统, 请自行让 /usr/bin/barcode-mapperd 以 root 开机运行。"
fi

# ---------- 5. 桌面集成 ----------
update-desktop-database -q /usr/share/applications >/dev/null 2>&1 || true
gtk-update-icon-cache -qf /usr/share/icons/hicolor >/dev/null 2>&1 || true

# ---------- 6. 看一眼到底起没起来 ----------
# 隔一秒看两次: 反复崩溃重启的不算起来了
alive() { pgrep -f 'python3 /usr/bin/barcode-mapperd' >/dev/null 2>&1; }
sleep 3
echo ""
if alive && sleep 1 && alive; then
    echo "安装完成，后台已经在运行。"
    echo "在「应用程序菜单」里找「条码映射管理」，或在终端执行 barcode-mapper-gui 打开界面。"
else
    echo "文件装好了，但后台没有运行起来。请执行下面这条，把输出发给开发者:"
    echo "    sudo barcode-mapperd --check"
fi
echo ""
}

do_remove() {
    if has_systemd; then
        systemctl stop barcode-mapper.service >/dev/null 2>&1 || true
        systemctl disable barcode-mapper.service >/dev/null 2>&1 || true
    fi
    if [ -f "$INITD" ]; then
        "$INITD" stop >/dev/null 2>&1 || true
        rm -f "$INITD"
        if command -v update-rc.d >/dev/null 2>&1; then
            update-rc.d barcode-mapper remove >/dev/null 2>&1 || true
        elif command -v chkconfig >/dev/null 2>&1; then
            chkconfig --del barcode-mapper >/dev/null 2>&1 || true
        fi
    fi
    stop_gui
}

case "${1:-}" in
    install) do_install ;;
    remove)  do_remove ;;
    *) echo "用法: $0 install|remove" >&2; exit 1 ;;
esac
