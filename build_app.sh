#!/bin/bash
# Tạo "Elumi.app" trong thư mục này để mở bằng cách nhấp đúp.
# Đường dẫn thư mục được ghi cứng vào app: dời thư mục thì chạy lại script này,
# và macOS sẽ hỏi lại quyền Ghi màn hình.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")"
APP="Elumi.app"
mkdir -p "$APP/Contents/MacOS" "$APP/Contents/Resources"
cp launcher/Info.plist "$APP/Contents/"
# Mã riêng, để quyền Ghi màn hình không giẫm lên bản cài từ launcher/mac/build.sh
plutil -replace CFBundleIdentifier -string local.elumi.dev "$APP/Contents/Info.plist"
cc -O2 -Wall -DPROJECT_DIR="\"$PWD\"" -o "$APP/Contents/MacOS/elumi" launcher/launcher.c
cp launcher/AppIcon.icns "$APP/Contents/Resources/"
codesign --force --sign - "$APP"
echo "Đã tạo $PWD/$APP"
