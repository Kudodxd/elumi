#!/bin/bash
# Mở Màn Dịch. Lần đầu sẽ tự tạo môi trường và cài thư viện nếu còn thiếu.
#   ./run.sh                 mở app
#   ./run.sh --check         xem trạng thái quyền
#   ./run.sh --print-python  xem Python nào sẽ được dùng
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")"

VENV="${MANDICH_VENV:-.venv}"
SEARCH_PATH="${MANDICH_SEARCH_PATH:-$PATH:/opt/homebrew/bin:/usr/local/bin:$HOME/.local/bin}"

is_supported() { "$1" -c 'import sys; sys.exit(sys.version_info < (3, 10))' >/dev/null 2>&1; }

find_python() {
  local name path
  if [ -x "$VENV/bin/python" ] && is_supported "$VENV/bin/python"; then
    echo "$VENV/bin/python"; return 0
  fi
  for name in python3.13 python3.12 python3.11 python3.10 python3.14 python3 python; do
    while IFS= read -r path; do
      if is_supported "$path"; then echo "$path"; return 0; fi
    done < <(PATH="$SEARCH_PATH" type -aP "$name" 2>/dev/null || true)
  done
  return 1
}

if ! PYTHON="$(find_python)"; then
  echo "Không tìm thấy Python 3.10 trở lên. Cài từ https://www.python.org/downloads/ rồi chạy lại." >&2
  exit 1
fi
if [ "${1:-}" = "--print-python" ]; then echo "$PYTHON"; exit 0; fi

if [ "$PYTHON" != "$VENV/bin/python" ]; then
  if [ -e "$VENV" ]; then
    echo "Thư mục $VENV dùng Python quá cũ hoặc đã hỏng. Đổi tên nó đi rồi chạy lại." >&2
    exit 1
  fi
  echo "Đang tạo môi trường bằng $PYTHON…"
  "$PYTHON" -m venv "$VENV"
fi

if ! "$VENV/bin/python" - <<'PY'
import importlib.util as u, sys
need = ["rapidocr", "onnxruntime", "cv2", "numpy", "PySide6", "requests", "anthropic", "keyring"]
if sys.platform == "darwin":
    need += ["AppKit", "Quartz"]
sys.exit(any(u.find_spec(n) is None for n in need))
PY
then
  echo "Đang cài thư viện (chỉ lần đầu)…"
  UV="$(PATH="$SEARCH_PATH" type -P uv || true)"
  if [ -n "$UV" ]; then
    "$UV" pip install --python "$VENV/bin/python" -r requirements.txt
  else
    "$VENV/bin/python" -m pip install -r requirements.txt
  fi
fi

exec "$VENV/bin/python" -m man_dich "$@"
