"""Phím tắt toàn máy, dùng được cả khi video đang toàn màn hình.

Đăng ký qua Carbon nên không cần quyền Trợ năng: macOS chỉ báo đúng những tổ
hợp đã đăng ký, app không thấy phím nào khác.
"""
import ctypes
import ctypes.util

PREFIX = "⌃⌥"
CONTROL, OPTION = 0x1000, 0x0800
KEYS = {"D": 2, "P": 35, "R": 15, "V": 9}  # mã phím theo vị trí trên bàn phím
_KEYBOARD, _PRESSED = int.from_bytes(b"keyb", "big"), 5
_DIRECT, _HOTKEY_ID = int.from_bytes(b"----", "big"), int.from_bytes(b"hkid", "big")
_SIGNATURE = int.from_bytes(b"MDch", "big")


class _HotKeyID(ctypes.Structure):
    _fields_ = [("signature", ctypes.c_uint32), ("id", ctypes.c_uint32)]


class _EventType(ctypes.Structure):
    _fields_ = [("kind_class", ctypes.c_uint32), ("kind", ctypes.c_uint32)]


_Handler = ctypes.CFUNCTYPE(ctypes.c_int32, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p)


def _carbon():
    lib = ctypes.CDLL(ctypes.util.find_library("Carbon"))
    p, u, i = ctypes.c_void_p, ctypes.c_uint32, ctypes.c_int32
    lib.GetApplicationEventTarget.restype = p
    lib.InstallEventHandler.argtypes = [p, _Handler, ctypes.c_ulong, ctypes.POINTER(_EventType), p, p]
    lib.InstallEventHandler.restype = i
    lib.RegisterEventHotKey.argtypes = [u, u, _HotKeyID, p, u, ctypes.POINTER(p)]
    lib.RegisterEventHotKey.restype = i
    lib.UnregisterEventHotKey.argtypes = [p]
    lib.GetEventParameter.argtypes = [p, u, u, p, ctypes.c_ulong, p, p]
    lib.GetEventParameter.restype = i
    return lib


class HotKeys:
    """actions: {"P": hàm gọi khi bấm ⌃⌥P, …}. failed: các phím app khác đã giữ."""

    def __init__(self, actions: dict):
        self._actions = [actions[k] for k in actions]
        self._refs, self.failed = [], []
        self._lib = _carbon()
        self._handler = _Handler(self._pressed)  # phải giữ lại, Carbon không giữ hộ
        target = self._lib.GetApplicationEventTarget()
        if self._lib.InstallEventHandler(target, self._handler, 1, _EventType(_KEYBOARD, _PRESSED), None, None):
            self.failed = list(actions)
            return
        for n, key in enumerate(actions):
            ref = ctypes.c_void_p()
            if self._lib.RegisterEventHotKey(KEYS[key], CONTROL | OPTION, _HotKeyID(_SIGNATURE, n), target, 0, ref):
                self.failed.append(key)
            else:
                self._refs.append(ref)

    def _pressed(self, _call, event, _data) -> int:
        found = _HotKeyID()
        self._lib.GetEventParameter(event, _DIRECT, _HOTKEY_ID, None, ctypes.sizeof(found), None, ctypes.byref(found))
        if found.signature == _SIGNATURE and found.id < len(self._actions):
            self._actions[found.id]()
            return 0
        return -9874  # eventNotHandledErr

    def close(self):
        for ref in self._refs:
            self._lib.UnregisterEventHotKey(ref)
        self._refs = []
