#!/bin/sh
# 从源码打出 .deb —— Build the .deb from source
#
#   ./build.sh            打包到 dist/
#   ./build.sh --install  打包并安装（需要 sudo）
#
# 依赖 / Requires: dpkg-deb (dpkg-dev), python3

set -eu

HERE=$(cd "$(dirname "$0")" && pwd)
cd "$HERE"

VERSION=$(awk -F': ' '/^Version:/{print $2}' debian/control | tr -d ' \r')
PKG=barcode-mapper
STAGE="$HERE/.build/$PKG"
DIST="$HERE/dist"
DEB="$DIST/${PKG}_${VERSION}_all.deb"

command -v dpkg-deb >/dev/null 2>&1 || {
    echo "缺少 dpkg-deb，请先执行: sudo apt install dpkg-dev" >&2
    exit 1
}

echo "==> 检查语法 / syntax check"
python3 -m py_compile src/barcode-mapperd src/guiserver.py
rm -rf src/__pycache__
for f in src/barcode-mapper-gui debian/postinst debian/prerm debian/postrm; do
    sh -n "$f"
done

echo "==> 组装目录树 / staging"
rm -rf "$HERE/.build"
mkdir -p "$STAGE"/DEBIAN \
         "$STAGE"/usr/bin \
         "$STAGE"/usr/lib/$PKG/web \
         "$STAGE"/usr/share/applications \
         "$STAGE"/usr/share/doc/$PKG \
         "$STAGE"/usr/share/icons/hicolor/scalable/apps \
         "$STAGE"/lib/systemd/system

install -m 0755 src/barcode-mapperd        "$STAGE/usr/bin/"
install -m 0755 src/barcode-mapper-gui     "$STAGE/usr/bin/"
install -m 0644 src/guiserver.py           "$STAGE/usr/lib/$PKG/"
install -m 0644 src/web/index.html         "$STAGE/usr/lib/$PKG/web/"
install -m 0644 systemd/barcode-mapper.service \
                                           "$STAGE/lib/systemd/system/"
install -m 0644 desktop/barcode-mapper.desktop \
                                           "$STAGE/usr/share/applications/"
install -m 0644 icons/barcode-mapper.svg \
                "$STAGE/usr/share/icons/hicolor/scalable/apps/"
install -m 0644 README.md                     "$STAGE/usr/share/doc/$PKG/README.md"
install -m 0644 LICENSE                    "$STAGE/usr/share/doc/$PKG/"

install -m 0644 debian/control             "$STAGE/DEBIAN/"
install -m 0755 debian/postinst debian/prerm debian/postrm "$STAGE/DEBIAN/"

echo "==> 计算校验和与体积 / md5sums + size"
( cd "$STAGE" && find usr lib -type f -print0 | xargs -0 md5sum > DEBIAN/md5sums )
chmod 0644 "$STAGE/DEBIAN/md5sums"
SIZE=$(du -sk --exclude=DEBIAN "$STAGE" | cut -f1)
sed -i "s/^Installed-Size:.*/Installed-Size: $SIZE/" "$STAGE/DEBIAN/control"

echo "==> 打包 / building"
mkdir -p "$DIST"
rm -f "$DEB"
dpkg-deb --root-owner-group --build "$STAGE" "$DEB" >/dev/null
rm -rf "$HERE/.build"

echo
echo "完成 / done: $DEB"
ls -lh "$DEB" | awk '{print "  " $5}'

if [ "${1:-}" = "--install" ]; then
    echo
    echo "==> 安装 / installing"
    sudo apt install -y "$DEB"
fi
