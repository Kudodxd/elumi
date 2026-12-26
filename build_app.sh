#!/bin/bash
# Tạo "Elumi.app" trong thư mục này để mở bằng cách nhấp đúp.
# Đường dẫn thư mục được ghi cứng vào app: dời thư mục thì chạy lại script này,
# và macOS sẽ hỏi lại quyền Ghi màn hình.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")"
APP="Elumi.app"
mkdir -p "$APP/Contents/MacOS" "$APP/Contents/Resources"
cat > "$APP/Contents/Info.plist" <<'PLIST'
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>CFBundleName</key><string>Elumi</string>
  <key>CFBundleDisplayName</key><string>Elumi</string>
  <key>CFBundleIdentifier</key><string>local.elumi</string>
  <key>CFBundleExecutable</key><string>elumi</string>
  <key>CFBundleIconFile</key><string>AppIcon</string>
  <key>CFBundlePackageType</key><string>APPL</string>
  <key>CFBundleShortVersionString</key><string>1.0</string>
  <key>LSMinimumSystemVersion</key><string>14.0</string>
  <key>LSUIElement</key><true/>
</dict></plist>
PLIST
cc -O2 -Wall -DPROJECT_DIR="\"$PWD\"" -o "$APP/Contents/MacOS/elumi" launcher/launcher.c
cp launcher/AppIcon.icns "$APP/Contents/Resources/"
codesign --force --sign - "$APP"
echo "Đã tạo $PWD/$APP"
