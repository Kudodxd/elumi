"""Gửi sự kiện phím tắt trong nội bộ tiến trình, không bấm phím thật của máy."""
import ctypes

from man_dich import hotkeys


def send(lib, signature, number):
    p, u = ctypes.c_void_p, ctypes.c_uint32
    lib.CreateEvent.argtypes = [p, u, u, ctypes.c_double, u, p]
    lib.SetEventParameter.argtypes = [p, u, u, ctypes.c_ulong, p]
    lib.SendEventToEventTarget.argtypes = [p, p]
    event, key = p(), hotkeys._HotKeyID(signature, number)
    assert lib.CreateEvent(None, hotkeys._KEYBOARD, hotkeys._PRESSED, 0, 0, ctypes.byref(event)) == 0
    assert lib.SetEventParameter(event, hotkeys._DIRECT, hotkeys._HOTKEY_ID, ctypes.sizeof(key), ctypes.byref(key)) == 0
    return lib.SendEventToEventTarget(event, lib.GetApplicationEventTarget())


def test_each_hotkey_calls_its_own_action(qapp):
    pressed = []
    keys = hotkeys.HotKeys({"D": lambda: pressed.append("D"), "P": lambda: pressed.append("P")})
    try:
        assert keys.failed == [] and len(keys._refs) == 2
        assert send(keys._lib, hotkeys._SIGNATURE, 1) == 0
        assert send(keys._lib, hotkeys._SIGNATURE, 0) == 0
        send(keys._lib, hotkeys._SIGNATURE, 9)  # số lạ và app khác thì bỏ qua
        send(keys._lib, 1234, 0)
        assert pressed == ["P", "D"]
    finally:
        keys.close()
    assert keys._refs == []
