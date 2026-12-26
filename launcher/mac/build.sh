#!/bin/bash
# Đóng gói Elumi.app có sẵn Python và thư viện, chép sang máy Mac khác là chạy (chip Apple, macOS 14 trở lên):
#   launcher/mac/build.sh thư-mục-của-llama.sh thư-mục-ra
# Cần Xcode có SDK macOS 26.4 trở lên và uv.
set -euo pipefail
LLAMA="$(cd "$1" && pwd)"
OUT="$(mkdir -p "$2" && cd "$2" && pwd)"
cd "$(dirname "${BASH_SOURCE[0]}")/../.."
export MACOSX_DEPLOYMENT_TARGET=14.0
CONTENTS="$OUT/Elumi.app/Contents"
RES="$CONTENTS/Resources"
APP="$RES/app"
mkdir -p "$CONTENTS/MacOS" "$APP/launcher" "$APP/helpers/build"

cp launcher/Info.plist "$CONTENTS/"
cp launcher/AppIcon.icns "$RES/"
cp launcher/AppIcon.icns "$APP/launcher/"
cc -O2 -Wall -o "$CONTENTS/MacOS/elumi" launcher/launcher.c

cp -R man_dich "$APP/"
cp helpers/*.swift "$APP/helpers/"
swiftc -O -parse-as-library -target arm64-apple-macos14.0 helpers/system_audio.swift -o "$APP/helpers/build/system_audio"
swiftc -O -parse-as-library -target arm64-apple-macos26.4 helpers/apple_translate.swift -o "$APP/helpers/build/apple_translate"

uv python install --install-dir "$OUT/python" 3.13
mv "$OUT"/python/cpython-3.13.*-macos-aarch64-none "$RES/python"
LIB="$RES/python/lib/python3.13"
SITE="$LIB/site-packages"
rm -rf "$SITE"/* "$RES/python"/{include,share} "$LIB"/{test,idlelib,tkinter,ensurepip,turtledemo,lib2to3} \
  "$RES/python"/lib/{tcl*,tk*,itcl*,thread*,pkgconfig}
grep -vE '^(llama-cpp-python|pytest|pillow)' requirements.txt > "$OUT/requirements.txt"
uv pip install --target "$SITE" --python-platform aarch64-apple-darwin --python-version 3.13 --only-binary :all: \
  -r "$OUT/requirements.txt" "$LLAMA"/llama_cpp_python-*.whl

# Qt: chỉ giữ phần app dùng. QtDBus là phần QtGui cần, QtTest để chạy được bộ thử ngay trên bản này.
QT="$SITE/PySide6"
rm -rf "$SITE/bin" "$QT"/{*.app,*.pyi,doc,glue,include,scripts,support,typesystems,lrelease,lupdate,qml*,svgtoqml} \
  "$QT"/Qt/{libexec,metatypes,qml,translations}
keep() {  # thư mục, mẫu tên; xoá mọi thứ không khớp
  find "$1" -mindepth 1 -maxdepth 1 | grep -vE "/($2)$" | tr '\n' '\0' | xargs -0 rm -rf
}
PARTS="Qt(Core|Gui|Widgets|Svg|DBus|Test)"
keep "$QT/Qt/lib" "$PARTS\.framework"
keep "$QT/Qt/plugins" "platforms|styles|imageformats|iconengines"
find "$QT" -maxdepth 1 -name 'Qt*.abi3.so' | grep -vE "/$PARTS\.abi3\.so$" | tr '\n' '\0' | xargs -0 rm -f

find "$RES" -name __pycache__ -prune -exec rm -rf {} +
compile() { "$RES/python/bin/python3" -m compileall -q -j 0 --invalidation-mode unchecked-hash "$1"; }
compile "$APP/man_dich"
compile "$LIB" || true  # vài file mẫu trong thư viện không phải Python đúng cú pháp
codesign --force --sign - "$OUT/Elumi.app"
codesign --verify --strict "$OUT/Elumi.app"
rm -rf "$OUT/python" "$OUT/requirements.txt"
ditto -c -k --keepParent "$OUT/Elumi.app" "$OUT/Elumi-mac.zip"
du -sh "$OUT/Elumi.app" "$OUT/Elumi-mac.zip"
