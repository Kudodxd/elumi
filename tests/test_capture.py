"""Không test nào ở đây chụp màn hình: chỉ dùng ảnh tự tạo và đối tượng giả."""
import numpy as np
import pytest

from man_dich import capture
from man_dich.capture import CaptureError, PermissionMissing, Rect, ScreenCapturer, locate


def test_locate_picks_display_and_converts_to_local():
    screens = [(1, Rect(0, 0, 1440, 900)), (2, Rect(1440, -200, 1920, 1080))]
    assert locate(Rect(100, 700, 600, 100), screens) == (1, Rect(100, 700, 600, 100))
    assert locate(Rect(1540, -100, 200, 50), screens) == (2, Rect(100, 100, 200, 50))
    did, local = locate(Rect(1400, 0, 200, 50), screens)  # vắt qua hai màn hình
    assert did == 2 and local == Rect(0, 200, 160, 50)
    with pytest.raises(CaptureError):
        locate(Rect(9000, 0, 10, 10), screens)


def test_grab_without_permission_never_reaches_capture_api(monkeypatch):
    monkeypatch.setattr(capture, "has_permission", lambda: False)
    monkeypatch.setattr(capture, "_load_sck", lambda: pytest.fail("không được gọi API chụp"))
    monkeypatch.setenv("MANDICH_HOST_APP", "Màn Dịch")
    with pytest.raises(PermissionMissing, match="Màn Dịch"):
        ScreenCapturer().grab(Rect(0, 0, 10, 10))


@pytest.mark.parametrize("env,expected", [
    ({"MANDICH_HOST_APP": "Màn Dịch", "__CFBundleIdentifier": "com.apple.Terminal"}, "Màn Dịch"),
    ({"__CFBundleIdentifier": "com.apple.Terminal"}, "Terminal"),
    ({"__CFBundleIdentifier": "org.unknown"}, "ứng dụng đã dùng để chạy run.sh"),
])
def test_host_app_name(monkeypatch, env, expected):
    for k in ("MANDICH_HOST_APP", "__CFBundleIdentifier"):
        monkeypatch.delenv(k, raising=False)
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    assert capture.host_app_name() == expected


def test_cgimage_conversion_keeps_colours_and_orientation():
    Quartz = pytest.importorskip("Quartz")

    src = np.zeros((4, 6, 4), np.uint8)
    src[:, :, 3] = 255
    src[0, 0, :3] = (255, 0, 0)    # góc trên trái: xanh dương (BGR)
    src[3, 5, :3] = (0, 0, 255)    # góc dưới phải: đỏ
    space = Quartz.CGColorSpaceCreateWithName(Quartz.kCGColorSpaceSRGB)
    provider = Quartz.CGDataProviderCreateWithData(None, src.tobytes(), src.nbytes, None)
    image = Quartz.CGImageCreate(
        6, 4, 8, 32, 24, space, Quartz.kCGImageAlphaPremultipliedFirst | Quartz.kCGBitmapByteOrder32Little,
        provider, None, False, Quartz.kCGRenderingIntentDefault)
    assert np.array_equal(capture.cgimage_to_bgr(image), src[:, :, :3])


def test_wait_reports_error_and_timeout():
    class Err:
        def localizedDescription(self):
            return "bị từ chối"

    assert capture._wait(lambda cb: cb(21, None), lambda v: v * 2) == 42
    with pytest.raises(CaptureError, match="bị từ chối"):
        capture._wait(lambda cb: cb(None, Err()))
    with pytest.raises(CaptureError, match="kịp thời"):
        capture._wait(lambda cb: None, timeout=0.05)


@pytest.fixture
def filters(monkeypatch):
    """Giả lập danh sách cửa sổ của hệ thống và của ScreenCaptureKit."""
    from types import SimpleNamespace

    state = SimpleNamespace(own=frozenset({1}), visible_to_sck=frozenset({1}), builds=0)

    def build(display_id):
        state.builds += 1
        return f"filter-{state.builds}", state.visible_to_sck

    monkeypatch.setattr(capture, "own_window_ids", lambda: state.own)
    monkeypatch.setattr(ScreenCapturer, "_build_filter", staticmethod(build))
    state.capturer = ScreenCapturer()
    return state


def test_filter_is_reused_until_app_opens_another_window(filters):
    c = filters.capturer
    assert [c._filter(1) for _ in range(3)] == ["filter-1"] * 3
    filters.own = filters.visible_to_sck = frozenset({1, 2})
    assert [c._filter(1) for _ in range(3)] == ["filter-2"] * 3
    filters.own = frozenset({2})  # đóng bớt cửa sổ thì không cần dựng lại
    assert c._filter(1) == "filter-2"


def test_new_window_missing_from_first_listing_is_excluded_later(filters):
    c = filters.capturer
    filters.own = frozenset({1, 2})
    assert c._filter(1) == "filter-1"
    filters.visible_to_sck = frozenset({1, 2})
    assert c._filter(1) == "filter-2" and c._filter(1) == "filter-2"


def test_unlisted_window_does_not_force_rebuild_forever(filters):
    filters.own = frozenset({1, 99})
    for _ in range(50):
        filters.capturer._filter(1)
    assert filters.builds <= ScreenCapturer.MAX_RETRIES + 1
