"""Chụp một vùng màn hình bằng ScreenCaptureKit, sau khi đã kiểm tra quyền.

Toạ độ vùng tính bằng điểm (point), gốc ở góc trên trái màn hình chính,
trùng với toạ độ toàn cục của Qt. Cửa sổ của chính app bị loại khỏi ảnh
chụp, nên bản dịch không bị đọc ngược lại.
"""
import os
import sys
import threading
from dataclasses import dataclass

import numpy as np

PERMISSION_URL = "x-apple.systempreferences:com.apple.preference.security?Privacy_ScreenCapture"

# Quyền Ghi màn hình được macOS gắn cho app đã khởi chạy tiến trình này.
_HOSTS = {
    "com.apple.Terminal": "Terminal",
    "com.googlecode.iterm2": "iTerm",
    "com.microsoft.VSCode": "Visual Studio Code",
    "com.anthropic.claudefordesktop": "Claude",
}


class CaptureError(Exception):
    pass


class PermissionMissing(CaptureError):
    def __init__(self):
        super().__init__(permission_message())


@dataclass(frozen=True)
class Rect:
    x: float
    y: float
    w: float
    h: float


def host_app_name() -> str:
    """Tên app mà người dùng phải bật trong Cài đặt hệ thống."""
    if os.environ.get("MANDICH_HOST_APP"):
        return os.environ["MANDICH_HOST_APP"]
    return _HOSTS.get(os.environ.get("__CFBundleIdentifier", ""), "ứng dụng đã dùng để chạy run.sh")


def permission_message() -> str:
    return (
        f"Chưa có quyền Ghi màn hình nên chưa đọc được chữ. Mở Cài đặt hệ thống → "
        f"Quyền riêng tư & Bảo mật → Ghi màn hình, bật “{host_app_name()}”, "
        f"rồi thoát và mở lại Màn Dịch."
    )


def has_permission() -> bool:
    if sys.platform != "darwin":
        return True  # chỉ macOS mới đòi quyền này
    import Quartz

    return bool(Quartz.CGPreflightScreenCaptureAccess())


def request_permission() -> bool:
    """Để macOS tự hiện hộp thoại xin quyền. Không tự thay đổi gì."""
    import Quartz

    return bool(Quartz.CGRequestScreenCaptureAccess())


def cgimage_to_bgr(image) -> np.ndarray:
    """Vẽ lại vào vùng nhớ có định dạng cố định, khỏi phụ thuộc định dạng gốc."""
    import Quartz

    w, h = Quartz.CGImageGetWidth(image), Quartz.CGImageGetHeight(image)
    if not w or not h:
        raise CaptureError("Ảnh chụp rỗng.")
    buf = bytearray(w * h * 4)
    ctx = Quartz.CGBitmapContextCreate(
        buf, w, h, 8, w * 4, Quartz.CGColorSpaceCreateWithName(Quartz.kCGColorSpaceSRGB),
        Quartz.kCGImageAlphaPremultipliedFirst | Quartz.kCGBitmapByteOrder32Little,
    )
    Quartz.CGContextDrawImage(ctx, Quartz.CGRectMake(0, 0, w, h), image)
    Quartz.CGContextFlush(ctx)
    return np.frombuffer(bytes(buf), np.uint8).reshape(h, w, 4)[:, :, :3].copy()


def displays() -> list[tuple[int, Rect]]:
    import Quartz

    _, ids, count = Quartz.CGGetActiveDisplayList(16, None, None)
    out = []
    for did in ids[:count]:
        b = Quartz.CGDisplayBounds(did)
        out.append((int(did), Rect(b.origin.x, b.origin.y, b.size.width, b.size.height)))
    return out


def locate(region: Rect, screens) -> tuple[int, Rect]:
    """Tìm màn hình chứa nhiều phần của vùng nhất; trả về phần đó theo toạ độ màn hình ấy."""
    best = None
    for did, s in screens:
        x0, y0 = max(region.x, s.x), max(region.y, s.y)
        x1, y1 = min(region.x + region.w, s.x + s.w), min(region.y + region.h, s.y + s.h)
        area = max(0.0, x1 - x0) * max(0.0, y1 - y0)
        if area > 0 and (best is None or area > best[0]):
            best = (area, did, Rect(x0 - s.x, y0 - s.y, x1 - x0, y1 - y0))
    if best is None:
        raise CaptureError("Vùng đã chọn không còn nằm trên màn hình nào.")
    return best[1], best[2]


_sck_ready = False


def _load_sck():
    global _sck_ready
    import objc

    if not _sck_ready:
        def handler(result_type):
            return {"callable": {"retval": {"type": b"v"}, "arguments": {
                0: {"type": b"^v"}, 1: {"type": result_type}, 2: {"type": b"@"}}}}

        objc.loadBundle("ScreenCaptureKit", {}, scan_classes=False,
                        bundle_path="/System/Library/Frameworks/ScreenCaptureKit.framework")
        objc.registerMetaDataForSelector(
            b"SCShareableContent",
            b"getShareableContentExcludingDesktopWindows:onScreenWindowsOnly:completionHandler:",
            {"arguments": {4: handler(b"@")}})
        objc.registerMetaDataForSelector(
            b"SCScreenshotManager",
            b"captureImageWithFilter:configuration:completionHandler:",
            {"arguments": {4: handler(b"^{CGImage=}")}})
        _sck_ready = True
    return objc


def _wait(start, convert=lambda r: r, timeout=5.0):
    """Gọi API bất đồng bộ của Apple rồi chờ kết quả."""
    done, box = threading.Event(), {}

    def on_done(result, error):
        try:
            if error is not None or result is None:
                box["error"] = str(error.localizedDescription()) if error else "không có dữ liệu"
            else:
                box["value"] = convert(result)
        except Exception as e:
            box["error"] = str(e)
        finally:
            done.set()

    start(on_done)
    if not done.wait(timeout):
        raise CaptureError("macOS không trả ảnh chụp kịp thời.")
    if "error" in box:
        raise CaptureError(f"Không chụp được màn hình: {box['error']}")
    return box["value"]


def own_window_ids() -> frozenset[int]:
    """Mọi cửa sổ của chính app, kể cả cửa sổ đang ẩn."""
    import Quartz

    me = os.getpid()
    return frozenset(
        int(w["kCGWindowNumber"])
        for w in Quartz.CGWindowListCopyWindowInfo(Quartz.kCGWindowListOptionAll, Quartz.kCGNullWindowID) or ()
        if w["kCGWindowOwnerPID"] == me)


class ScreenCapturer:
    """Chụp màn hình nhưng bỏ qua cửa sổ của chính app.

    Loại theo từng cửa sổ chứ không theo ứng dụng: đo trên macOS 27, bộ lọc
    excludingApplications vẫn để lọt khung dịch vào ảnh. Bộ lọc được giữ lại
    và chỉ dựng lại khi app mở thêm cửa sổ.
    """

    MAX_RETRIES = 5

    def __init__(self):
        self._filters = {}  # mã màn hình -> (bộ lọc, cửa sổ đã xét, số lần dựng lại vì còn thiếu)

    def _filter(self, display_id):
        own = own_window_ids()
        flt, known, tries = self._filters.get(display_id, (None, frozenset(), 0))
        if flt is not None and own <= known:
            return flt
        flt, excluded = self._build_filter(display_id)
        missing = own - excluded
        if missing and missing == own - known:
            tries += 1
        # Cửa sổ vừa mở có thể chưa kịp vào danh sách của ScreenCaptureKit: thử
        # lại ở các lần chụp sau, nhưng không thử mãi với cửa sổ nó không quản.
        known = excluded | own if not missing or tries >= self.MAX_RETRIES else excluded
        self._filters[display_id] = (flt, known, 0 if own <= known else tries)
        return flt

    @staticmethod
    def _build_filter(display_id):
        objc = _load_sck()
        content = _wait(lambda cb: objc.lookUpClass("SCShareableContent")
                        .getShareableContentExcludingDesktopWindows_onScreenWindowsOnly_completionHandler_(
                            False, False, cb))
        display = next((d for d in content.displays() if d.displayID() == display_id), None)
        if display is None:
            raise CaptureError("Không tìm thấy màn hình cần chụp.")
        me = os.getpid()
        own = [w for w in content.windows()
               if w.owningApplication() is not None and w.owningApplication().processID() == me]
        flt = objc.lookUpClass("SCContentFilter").alloc().initWithDisplay_excludingWindows_(display, own)
        return flt, frozenset(int(w.windowID()) for w in own)

    def grab(self, region: Rect) -> np.ndarray:
        if not has_permission():
            raise PermissionMissing()
        display_id, local = locate(region, displays())
        flt = self._filter(display_id)
        objc = _load_sck()
        scale = float(flt.pointPixelScale()) or 1.0
        cfg = objc.lookUpClass("SCStreamConfiguration").alloc().init()
        cfg.setSourceRect_(((local.x, local.y), (local.w, local.h)))
        cfg.setWidth_(max(1, round(local.w * scale)))
        cfg.setHeight_(max(1, round(local.h * scale)))
        cfg.setShowsCursor_(False)
        try:
            return _wait(lambda cb: objc.lookUpClass("SCScreenshotManager")
                         .captureImageWithFilter_configuration_completionHandler_(flt, cfg, cb),
                         cgimage_to_bgr)
        except CaptureError:
            self._filters.pop(display_id, None)  # màn hình có thể vừa đổi cấu hình
            raise
