#!/bin/bash
# Mở thử Elumi.app vừa đóng gói bằng một nhà tạm, chụp màn hình rồi đóng: launcher/mac/try.sh Elumi.app thư-mục-ảnh
set -euo pipefail
HOME_DIR="$(mktemp -d)"
LOG="$HOME_DIR/elumi.log"
open -n --env MANDICH_HOME="$HOME_DIR" "$1"
for _ in $(seq 120); do grep -q "đã mở" "$LOG" 2>/dev/null && break; sleep 0.5; done
cat "$LOG"
PID="$(sed -n 's/.*(pid \([0-9]*\)).*/\1/p' "$LOG")"
sleep 5
screencapture -x "$2/app.png" || true
kill "$PID"
sleep 2
if kill -0 "$PID" 2>/dev/null; then echo "App không chịu thoát" >&2; exit 1; fi
if grep -q Traceback "$LOG"; then exit 1; fi
codesign --verify --strict "$1"  # chạy xong không được làm hỏng chữ ký
