"""Chụp một vùng màn hình trên Windows bằng GDI.

Toạ độ vùng là toạ độ toàn cục của Qt: góc trên trái của mỗi màn hình giữ nguyên theo
điểm ảnh thật, còn khoảng cách bên trong màn hình chia cho mức phóng to của nó.
Cửa sổ của chính app được đánh dấu để Windows bỏ ra khỏi mọi ảnh chụp, nên bản dịch
không bị đọc ngược lại. Dấu này có từ Windows 10 bản 2004; bản cũ hơn thì bỏ qua.
"""
import ctypes
import os
from ctypes import wintypes

import numpy as np

from ..capture import CaptureError, Rect, locate

_SRCCOPY = 0x00CC0020
_EXCLUDE_FROM_CAPTURE = 0x11

_user32 = ctypes.WinDLL("user32")
_gdi32 = ctypes.WinDLL("gdi32")
_shcore = ctypes.WinDLL("shcore")
_dwmapi = ctypes.WinDLL("dwmapi")

_MonitorProc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HMONITOR, wintypes.HDC,
                                  ctypes.POINTER(wintypes.RECT), wintypes.LPARAM)
_WindowProc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)


class _BitmapInfo(ctypes.Structure):
    _fields_ = [("size", wintypes.DWORD), ("width", wintypes.LONG), ("height", wintypes.LONG),
                ("planes", wintypes.WORD), ("bits", wintypes.WORD), ("compression", wintypes.DWORD),
                ("image_size", wintypes.DWORD), ("x_per_meter", wintypes.LONG), ("y_per_meter", wintypes.LONG),
                ("used", wintypes.DWORD), ("important", wintypes.DWORD), ("colors", wintypes.DWORD * 3)]


_user32.EnumDisplayMonitors.argtypes = [wintypes.HDC, ctypes.c_void_p, _MonitorProc, wintypes.LPARAM]
_user32.EnumWindows.argtypes = [_WindowProc, wintypes.LPARAM]
_user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
_user32.IsWindowVisible.argtypes = [wintypes.HWND]
_user32.GetWindowDisplayAffinity.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
_user32.SetWindowDisplayAffinity.argtypes = [wintypes.HWND, wintypes.DWORD]
_user32.GetDC.argtypes, _user32.GetDC.restype = [wintypes.HWND], wintypes.HDC
_user32.ReleaseDC.argtypes = [wintypes.HWND, wintypes.HDC]
_shcore.GetDpiForMonitor.argtypes = [wintypes.HMONITOR, ctypes.c_int, ctypes.POINTER(wintypes.UINT),
                                     ctypes.POINTER(wintypes.UINT)]
_gdi32.CreateCompatibleDC.argtypes, _gdi32.CreateCompatibleDC.restype = [wintypes.HDC], wintypes.HDC
_gdi32.CreateDIBSection.argtypes = [wintypes.HDC, ctypes.POINTER(_BitmapInfo), wintypes.UINT,
                                    ctypes.POINTER(ctypes.c_void_p), wintypes.HANDLE, wintypes.DWORD]
_gdi32.CreateDIBSection.restype = wintypes.HBITMAP
_gdi32.SelectObject.argtypes, _gdi32.SelectObject.restype = [wintypes.HDC, wintypes.HGDIOBJ], wintypes.HGDIOBJ
_gdi32.BitBlt.argtypes = [wintypes.HDC] + [ctypes.c_int] * 4 + [wintypes.HDC, ctypes.c_int, ctypes.c_int,
                                                                wintypes.DWORD]
_gdi32.DeleteObject.argtypes = [wintypes.HGDIOBJ]
_gdi32.DeleteDC.argtypes = [wintypes.HDC]


def displays() -> list[tuple[tuple[int, int, float], Rect]]:
    """((trái, trên, mức phóng to), khung theo toạ độ Qt) của từng màn hình."""
    found = []

    def add(monitor, _dc, rect, _data):
        r, across, down = rect.contents, wintypes.UINT(96), wintypes.UINT(96)
        _shcore.GetDpiForMonitor(monitor, 0, ctypes.byref(across), ctypes.byref(down))
        scale = across.value / 96
        found.append(((r.left, r.top, scale),
                      Rect(r.left, r.top, (r.right - r.left) / scale, (r.bottom - r.top) / scale)))
        return True

    _user32.EnumDisplayMonitors(None, None, _MonitorProc(add), 0)
    return found


def grab_pixels(x: int, y: int, w: int, h: int) -> np.ndarray:
    """Ảnh BGR của một vùng, tính bằng điểm ảnh thật."""
    info = _BitmapInfo(size=40, width=w, height=-h, planes=1, bits=32)  # cao âm: dòng đầu là dòng trên cùng
    screen = _user32.GetDC(None)
    memory, bits = _gdi32.CreateCompatibleDC(screen), ctypes.c_void_p()
    bitmap = _gdi32.CreateDIBSection(screen, ctypes.byref(info), 0, ctypes.byref(bits), None, 0)
    try:
        if not bitmap:
            raise CaptureError("Không chụp được màn hình: thiếu bộ nhớ.")
        old = _gdi32.SelectObject(memory, bitmap)
        done = _gdi32.BitBlt(memory, 0, 0, w, h, screen, x, y, _SRCCOPY)
        _gdi32.GdiFlush()
        _gdi32.SelectObject(memory, old)
        if not done:  # ví dụ máy đang khoá
            raise CaptureError("Không chụp được màn hình.")
        image = np.ctypeslib.as_array(ctypes.cast(bits, ctypes.POINTER(ctypes.c_uint8)), (h, w, 4))
        return image[:, :, :3].copy()
    finally:
        _gdi32.DeleteObject(bitmap)
        _gdi32.DeleteDC(memory)
        _user32.ReleaseDC(None, screen)


def hide_own_windows() -> None:
    """Bỏ mọi cửa sổ đang hiện của app ra khỏi ảnh chụp."""
    me, changed = os.getpid(), []

    def check(window, _data):
        owner, now = wintypes.DWORD(), wintypes.DWORD()
        _user32.GetWindowThreadProcessId(window, ctypes.byref(owner))
        if owner.value == me and _user32.IsWindowVisible(window):
            _user32.GetWindowDisplayAffinity(window, ctypes.byref(now))
            if now.value != _EXCLUDE_FROM_CAPTURE:
                changed.append(_user32.SetWindowDisplayAffinity(window, _EXCLUDE_FROM_CAPTURE))
        return True

    _user32.EnumWindows(_WindowProc(check), 0)
    if any(changed):  # chờ màn hình được vẽ lại mà không có các cửa sổ này
        _dwmapi.DwmFlush()
        _dwmapi.DwmFlush()


class ScreenCapturer:
    def grab(self, region: Rect) -> np.ndarray:
        (left, top, scale), local = locate(region, displays())
        hide_own_windows()
        return grab_pixels(left + round(local.x * scale), top + round(local.y * scale),
                           max(1, round(local.w * scale)), max(1, round(local.h * scale)))
