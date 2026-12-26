"""Phần riêng của macOS: cho cửa sổ nổi trên app khác và trên video toàn màn hình."""
import ctypes
import sys

# Hằng số AppKit
_CAN_JOIN_ALL_SPACES = 1 << 0
_STATIONARY = 1 << 4
_IGNORES_CYCLE = 1 << 6
_FULL_SCREEN_AUXILIARY = 1 << 8
_STYLE_RESIZABLE = 1 << 3
_STYLE_NONACTIVATING_PANEL = 1 << 7
FLOAT_BEHAVIOR = _CAN_JOIN_ALL_SPACES | _STATIONARY | _IGNORES_CYCLE | _FULL_SCREEN_AUXILIARY
FLOAT_LEVEL = 101  # ngang menu bật lên, cao hơn cửa sổ toàn màn hình


def _on_cocoa() -> bool:
    from PySide6.QtGui import QGuiApplication

    return sys.platform == "darwin" and QGuiApplication.platformName() == "cocoa"


def ns_window(widget):
    import objc

    view = objc.objc_object(c_void_p=ctypes.c_void_p(int(widget.winId())))
    return view.window()


def use_accessory_mode() -> None:
    """App chạy trên thanh menu, không có biểu tượng Dock.

    macOS chỉ cho app loại này đặt cửa sổ lên trên video toàn màn hình của
    app khác."""
    if _on_cocoa():
        from AppKit import NSApp, NSApplicationActivationPolicyAccessory

        NSApp.setActivationPolicy_(NSApplicationActivationPolicyAccessory)


def float_everywhere(widget) -> None:
    if not _on_cocoa():
        return
    window = ns_window(widget)
    window.setLevel_(FLOAT_LEVEL)
    window.setCollectionBehavior_(FLOAT_BEHAVIOR)
    window.setHidesOnDeactivate_(False)
    if window.isKindOfClass_(_panel_class()):
        # Bấm vào khung dịch không cướp tiêu điểm của trình phát video. Kéo mép khung thì
        # app tự đổi kích cỡ, không để macOS làm thay.
        window.setStyleMask_((window.styleMask() | _STYLE_NONACTIVATING_PANEL) & ~_STYLE_RESIZABLE)


def _panel_class():
    from AppKit import NSPanel

    return NSPanel


def activate_app() -> None:
    if _on_cocoa():
        from AppKit import NSApp

        NSApp.activateIgnoringOtherApps_(True)
