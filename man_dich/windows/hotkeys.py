"""Phím tắt toàn máy trên Windows, dùng được cả khi video đang toàn màn hình.

Windows chỉ báo đúng những tổ hợp đã đăng ký, app không thấy phím nào khác.
"""
import ctypes
from ctypes import wintypes

from PySide6.QtCore import QAbstractNativeEventFilter, QCoreApplication, QTimer

PREFIX = "Ctrl+Alt+"
_ALT, _CONTROL, _NO_REPEAT = 0x1, 0x2, 0x4000
_WM_HOTKEY = 0x0312
_FIRST = 0x4D00  # số của phím tắt đầu tiên; app được dùng 0x0000 tới 0xBFFF

_user32 = ctypes.WinDLL("user32")
_user32.RegisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int, wintypes.UINT, wintypes.UINT]
_user32.UnregisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int]


class HotKeys(QAbstractNativeEventFilter):
    """actions: {"P": hàm gọi khi bấm Ctrl+Alt+P, …}. failed: các phím app khác đã giữ."""

    def __init__(self, actions: dict):
        super().__init__()
        self._actions, self.failed = {}, []
        for number, (key, action) in enumerate(actions.items(), _FIRST):
            if _user32.RegisterHotKey(None, number, _CONTROL | _ALT | _NO_REPEAT, ord(key)):
                self._actions[number] = action
            else:
                self.failed.append(key)
        QCoreApplication.instance().installNativeEventFilter(self)

    def nativeEventFilter(self, _kind, message):
        event = wintypes.MSG.from_address(int(message))
        if event.message == _WM_HOTKEY and event.wParam in self._actions:
            QTimer.singleShot(0, self._actions[event.wParam])  # xong lượt nhận tin này rồi mới mở cửa sổ
            return True, 0
        return False, 0

    def close(self):
        QCoreApplication.instance().removeNativeEventFilter(self)
        for number in self._actions:
            _user32.UnregisterHotKey(None, number)
        self._actions = {}
