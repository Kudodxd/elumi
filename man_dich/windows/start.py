"""Những việc phải làm trước khi mở app trên Windows."""
import ctypes
import faulthandler
import os
import sys
from pathlib import Path

from .. import config
from . import words

VULKAN = config.PROJECT_DIR / "vulkan"  # bản dự phòng cho máy chưa có Vulkan trong driver
_CLIENT_ID = "Kudodxd.ManDich"  # để thanh tác vụ hiện biểu tượng của app thay vì của Python


def prepare():
    if sys.stderr is None:  # mở bằng pythonw.exe thì không có cửa sổ dòng lệnh: ghi vào nhật ký
        home = Path(os.environ.get("MANDICH_HOME", config.PROJECT_DIR))
        sys.stdout = sys.stderr = open(home / "man-dich.log", "w", encoding="utf-8", buffering=1)
    faulthandler.enable()
    ctypes.WinDLL("shell32").SetCurrentProcessExplicitAppUserModelID(ctypes.c_wchar_p(_CLIENT_ID))
    # Qt mang theo một bản thư viện C++ cũ hơn bản onnxruntime cần. Nạp sẵn bản mới thì cả hai dùng chung.
    if (runtime := Path(sys.base_prefix) / "msvcp140.dll").exists():
        ctypes.WinDLL(str(runtime))
    try:
        ctypes.WinDLL("vulkan-1.dll")
    except OSError:
        if VULKAN.exists():
            ctypes.WinDLL(str(VULKAN / "vulkan-1.dll"))
    words.prepare()


def tell(message: str):
    """Hộp thoại nhỏ, dùng khi app chưa mở được cửa sổ nào."""
    ctypes.WinDLL("user32").MessageBoxW(None, message, "Màn Dịch", 0x40)
