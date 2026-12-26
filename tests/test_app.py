import threading

import numpy as np
import pytest
from conftest import page_image, subtitle_image, wait_until
from PySide6.QtCore import QPoint, QRect, QSize, Qt
from PySide6.QtTest import QTest

from man_dich import capture, config
from man_dich.app import LIVE, REGION, Controller, tray_icon
from man_dich.capture import CaptureError, PermissionMissing
from man_dich.config import Settings
from man_dich.overlay import RegionSelector, SubtitleOverlay, fit_font, place_beside
from man_dich.session import LiveSession, PlacedText, Rect, translate_region
from man_dich.ocr import SCREEN_SIDE, OcrEngine
from man_dich.translators import RateLimited, TranslateError, make_translator


class FakeCapturer:
    """Trả lần lượt các ảnh tự tạo; ảnh cuối được giữ nguyên."""

    def __init__(self, frames):
        self.frames, self.count = list(frames), 0

    def grab(self, region):
        f = self.frames[min(self.count, len(self.frames) - 1)]
        self.count += 1
        if isinstance(f, Exception):
            raise f
        return f


class FakeTranslator:
    def __init__(self):
        self.calls = []

    def translate(self, texts, target, context=()):
        self.calls.append((list(texts), target, tuple(context)))
        return [f"[{target}] {t}" for t in texts]


@pytest.fixture
def make(qapp):
    made = []

    def build(frames, granted=True, translator=None):
        c = Controller(Settings(), FakeCapturer(frames), lambda: granted, lambda s: translator or FakeTranslator())
        made.append(c)
        return c

    yield build
    for c in made:
        c.shutdown()


def test_tray_icon_is_drawn_from_the_logo_at_retina_size(qapp):
    icon = tray_icon()
    image = icon.pixmap(QSize(18, 18), 2.0).toImage()
    assert icon.isMask() and image.width() == 36
    assert image.pixelColor(18, 4).alpha() > 200 and image.pixelColor(18, 20).alpha() == 0  # dấu mũ, lòng màn hình


def test_live_pipeline_from_pixels_to_overlay(qapp, make):
    a = subtitle_image(["We should leave right now."])
    b = [subtitle_image(["一緒に散歩に行きませんか？"], busy=True, seed=i) for i in range(4)]
    tr = FakeTranslator()
    c = make([a] * 6 + b + [b[-1]] * 6 + [subtitle_image([])], translator=tr)
    c.start_live(QRect(100, 500, 600, 80), tr)
    shown = []
    c.session.translated.connect(lambda src, out: shown.append(out))
    cleared = []
    c.session.cleared.connect(lambda: cleared.append(1))
    assert wait_until(qapp, lambda: cleared, 20)
    assert [s.replace(" ", "") for s in shown] == ["[vi]Weshouldleaverightnow.", "[vi]一緒に散歩に行きませんか？"]
    assert len(tr.calls) == 2 and tr.calls[1][2] == ("We should leave right now.",)
    assert wait_until(qapp, lambda: c.overlay.label.text() == "", 5)
    c.stop_live()
    assert c.overlay is None and c.session is None


class GatedTranslator(FakeTranslator):
    """Giữ lại những câu có trong `gates` cho tới khi được mở."""

    def __init__(self, *words):
        super().__init__()
        self.gates = {w: threading.Event() for w in words}

    def translate(self, texts, target, context=()):
        for word, gate in self.gates.items():
            if word in texts[0]:
                gate.wait(5)
        return super().translate(texts, target, context)


@pytest.fixture
def translating(qapp):
    """Phiên chỉ chạy phần dịch, không đọc màn hình."""
    made = []

    def build(translator):
        s = LiveSession(None, None, translator, Rect(0, 0, 1, 1), "vi")
        s.out = []
        s.translated.connect(lambda src, t: s.out.append(t))
        s.start_workers()
        made.append(s)
        return s

    yield build
    for s in made:
        s.stop(2)


def test_slow_line_does_not_block_or_replace_newer_one(qapp, translating):
    tr = GatedTranslator("first")
    s = translating(tr)
    s._submit("first")
    s._submit("second")
    assert wait_until(qapp, lambda: s.out == ["[vi] second"], 3)
    tr.gates["first"].set()
    assert wait_until(qapp, lambda: len(tr.calls) == 2, 3)
    wait_until(qapp, lambda: False, 0.2)
    assert s.out == ["[vi] second"]


def test_one_at_a_time_model_skips_outdated_lines(qapp, translating):
    """Model trên máy chậm hơn phụ đề: dịch xong câu đang dở thì tới thẳng câu mới nhất."""
    tr = GatedTranslator("first")
    tr.parallel = 1
    s = translating(tr)
    s._submit("first")
    assert wait_until(qapp, lambda: s._busy == 1, 3)
    for line in ("second", "third", "fourth"):
        s._submit(line)
    tr.gates["first"].set()
    assert wait_until(qapp, lambda: s.out == ["[vi] first", "[vi] fourth"], 3)
    s._submit("fifth")
    assert wait_until(qapp, lambda: s.out[-1] == "[vi] fifth", 3)
    assert [c[0][0] for c in tr.calls] == ["first", "fourth", "fifth"] and s._busy == 0


def test_only_on_device_engines_translate_one_at_a_time():
    assert {e: make_translator(Settings(engine=e)).parallel for e in ("local", "local7b", "apple", "google")} == {
        "local": 1, "local7b": 1, "apple": 1, "google": 3}


def test_late_translation_still_shown_until_newer_is_ready(qapp, translating):
    tr = GatedTranslator("first", "second")
    s = translating(tr)
    s._submit("first")
    s._submit("")        # phụ đề gốc đã tắt trước khi dịch xong
    s._submit("second")
    tr.gates["first"].set()
    assert wait_until(qapp, lambda: s.out == ["[vi] first"], 3)
    tr.gates["second"].set()
    assert wait_until(qapp, lambda: s.out == ["[vi] first", "[vi] second"], 3)
    assert {c[0][0]: c[2] for c in tr.calls}["second"] == ("first",)


def test_overlay_keeps_translation_long_enough_to_read(qapp, monkeypatch):
    monkeypatch.setattr(SubtitleOverlay, "reading_time", staticmethod(lambda text: 300))
    o = SubtitleOverlay(QRect(100, 500, 600, 80), Settings())
    o.source_changed()
    o.show_translation("một")
    o.source_cleared()
    wait_until(qapp, lambda: False, 0.1)
    assert o.label.text() == "một"
    assert wait_until(qapp, lambda: o.label.text() == "", 2)
    o.show_translation("đến muộn")   # phụ đề gốc đã tắt
    assert o.label.text() == "đến muộn"
    assert wait_until(qapp, lambda: o.label.text() == "", 2)
    o.source_changed()
    o.show_translation("hai")        # phụ đề gốc còn trên màn hình
    wait_until(qapp, lambda: False, 0.5)
    assert o.label.text() == "hai"
    o.close()


def test_errors_show_in_overlay_and_live_continues(qapp, make):
    class Failing(FakeTranslator):
        def translate(self, *a):
            raise TranslateError("Không kết nối được Google Translate.")

    c = make([subtitle_image(["We should leave right now."])])
    c.start_live(QRect(100, 500, 600, 80), Failing())
    assert wait_until(qapp, lambda: "Google" in c.overlay.note.text(), 15)
    assert c.session is not None


def test_losing_permission_stops_live_with_message(qapp, make):
    c = make([PermissionMissing()])
    c.start_live(QRect(100, 500, 600, 80), FakeTranslator())
    assert wait_until(qapp, lambda: c.session is None, 5)
    assert "Ghi màn hình" in c.window.status.text() and c.window.isVisible()


def test_capture_hiccup_does_not_stop_live(qapp, make):
    c = make([CaptureError("tạm lỗi"), subtitle_image(["We should leave right now."])])
    c.start_live(QRect(100, 500, 600, 80), FakeTranslator())
    assert wait_until(qapp, lambda: "leave" in c.overlay.label.text(), 15)


def test_without_permission_no_selector_opens(qapp, make):
    c = make([], granted=False)
    for mode in (LIVE, REGION):
        c.choose_region(mode)
        assert c.selectors == []
    assert c.window.permission_label.isVisible() and "Ghi màn hình" in c.window.permission_label.text()


def test_startup_requests_permission_only_when_missing(qapp, make, monkeypatch):
    asked = []
    monkeypatch.setattr(capture, "request_permission", lambda: asked.append(1))
    make([], granted=True).run()
    assert asked == []
    make([], granted=False).run(ask_permission=False)
    assert asked == []
    make([], granted=False).run()
    assert asked == [1]


def test_drag_selects_global_region(qapp, make):
    c = make([subtitle_image([])])
    chosen = []
    c._region_chosen = lambda mode, rect: chosen.append((mode, rect))
    c.choose_region(LIVE)
    s = c.selectors[0]
    QTest.mousePress(s, Qt.MouseButton.LeftButton, pos=QPoint(300, 400))
    QTest.mouseMove(s, QPoint(100, 350))
    QTest.mouseRelease(s, Qt.MouseButton.LeftButton, pos=QPoint(100, 350))
    origin = s.geometry().topLeft()
    assert chosen == [(LIVE, QRect(100, 350, 200, 50).translated(origin))]


def test_tiny_drag_ignored_and_escape_cancels(qapp):
    s = RegionSelector(qapp.primaryScreen(), "x")
    got = []
    s.selected.connect(got.append)
    s.cancelled.connect(lambda: got.append("cancel"))
    s.show()
    QTest.mouseClick(s, Qt.MouseButton.LeftButton, pos=QPoint(50, 50))
    QTest.keyClick(s, Qt.Key.Key_Escape)
    assert got == ["cancel"]
    s.close()


def test_overlay_goes_below_or_above_region():
    screen, size = QRect(0, 0, 1440, 900), QSize(600, 80)
    below = place_beside(QRect(400, 500, 600, 80), size, screen)
    assert below.y() >= 580
    bottom = place_beside(QRect(400, 800, 600, 90), size, screen)
    assert bottom.y() + 80 <= 800
    edge = place_beside(QRect(0, 500, 100, 80), size, screen)
    assert edge.x() >= 0


@pytest.mark.parametrize("region", [QRect(100, 700, 600, 70), QRect(100, 100, 600, 70)])
def test_overlay_never_covers_region_even_with_long_text(qapp, region):
    o = SubtitleOverlay(region, Settings())
    o.show_translation("Một câu dịch khá dài để kiểm tra việc xuống dòng trong khung nổi. " * 3)
    assert not o.geometry().intersects(region)
    assert o.label.heightForWidth(o.label.width()) <= o.height()
    o.close()


def test_region_translation_maps_pixels_to_points():
    frame = page_image([(100, 100, 40, "Settings and privacy")], w=1400, h=700)
    items = translate_region(FakeCapturer([frame]), OcrEngine(SCREEN_SIDE), FakeTranslator(),
                             Rect(10, 20, 700, 350), "vi")
    assert len(items) == 1
    it = items[0]
    assert it.text == "[vi] Settings and privacy"
    assert abs(it.x - 50) < 8 and abs(it.y - 52) < 10
    assert all(v > 230 for v in it.background)


def test_region_job_draws_translation_over_original(qapp, make):
    tr = FakeTranslator()
    c = make([page_image([(100, 100, 40, "Settings and privacy")])], translator=tr)
    c.translate_once(QRect(0, 0, 700, 350), tr)
    assert wait_until(qapp, lambda: c.in_place is not None, 20)
    assert c.in_place.geometry() == QRect(0, 0, 700, 350)
    img = c.in_place.grab().toImage()
    it = c.in_place.items[0]
    ratio = img.width() / 700
    dark = sum(img.pixelColor(int((it.x + dx) * ratio), int((it.y + dy) * ratio)).lightness() < 120
               for dx in range(0, int(it.w), 2) for dy in range(0, int(it.h), 2))
    assert dark > 20  # có nét chữ đè đúng chỗ
    QTest.mouseClick(c.in_place, Qt.MouseButton.LeftButton)
    assert c.in_place is None


def test_region_without_text_tells_user(qapp, make):
    c = make([page_image([])])
    c.translate_once(QRect(0, 0, 700, 350), FakeTranslator())
    assert wait_until(qapp, lambda: "Không đọc thấy" in c.window.status.text(), 20)


def test_fit_font_shrinks_long_text(qapp):
    assert fit_font("ngắn", 400, 40, 40).pixelSize() > fit_font("dài " * 60, 400, 40, 40).pixelSize()


def test_settings_round_trip_and_key_not_in_file(qapp, make, isolated):
    c = make([])
    c.window.target.setCurrentIndex(c.window.target.findData("ja"))
    c.window.engine.setCurrentIndex(c.window.engine.findData("claude"))
    c.window.key.setText("test-key-not-real")
    c.window._save_key()
    s = config.load_settings()
    assert (s.target, s.engine) == ("ja", "claude")
    assert "test-key" not in config.settings_path().read_text()
    assert config.load_api_key("claude") == "test-key-not-real" and c.window.key.text() == ""


def test_toggle_live_uses_last_region_then_stops(qapp, make, monkeypatch):
    c = make([subtitle_image([])])
    asked = []
    monkeypatch.setattr(c, "choose_region", asked.append)
    c.toggle_live()
    assert asked == [LIVE] and c.session is None
    c.settings.last_region = [100, 200, 300, 60]
    c.toggle_live()
    assert c.session is not None and c.session.region.y == 200
    c.toggle_live()
    assert c.session is None


def test_scan_slows_down_when_nothing_changes():
    s = LiveSession(None, None, None, Rect(0, 0, 1, 1), "vi")
    assert [s._pace(q, False) for q in (0, 1.4, 1.5, 9, 10, 600)] == [0.25, 0.25, 0.4, 0.4, 0.6, 0.6]
    assert [s._pace(q, True) for q in (0, 9, 10)] == [0.25, 0.25, 0.4]


class MovingScene(FakeCapturer):
    """Phụ đề đứng yên, nền phía sau đổi ở mỗi khung hình."""

    def __init__(self, text):
        self.show(text)

    def show(self, text):
        self.count, self.frames = 0, [subtitle_image([text], busy=True, seed=i) for i in range(6)]

    def grab(self, region):
        self.count += 1
        return self.frames[self.count % len(self.frames)]


def test_still_subtitle_over_moving_scene_is_read_less_but_change_is_caught_at_once(qapp, make, monkeypatch):
    monkeypatch.setattr(LiveSession, "SLOWER", ((0.5, 30.0),))  # nếu chỉ chờ tới lượt đọc thì không kịp
    tr = FakeTranslator()
    c = make([], translator=tr)
    c.capturer = MovingScene("We should leave right now.")
    c.start_live(QRect(100, 500, 600, 80), tr)
    reads, read = [], c.session.ocr.read
    monkeypatch.setattr(c.session.ocr, "read", lambda *a: reads.append(1) or read(*a))
    assert wait_until(qapp, lambda: len(tr.calls) == 1, 10)
    wait_until(qapp, lambda: False, 1.0)
    before, looks = len(reads), c.capturer.count
    wait_until(qapp, lambda: False, 1.5)
    assert len(reads) == before and c.capturer.count - looks >= 4
    c.capturer.show("Wait for me outside.")
    assert wait_until(qapp, lambda: len(tr.calls) == 2, 3)


def test_pause_stops_reading_and_resume_keeps_region(qapp, make, monkeypatch):
    a, b = subtitle_image(["We should leave right now."]), subtitle_image(["Wait for me outside."])
    tr = FakeTranslator()
    c = make([a], translator=tr)
    c.start_live(QRect(100, 500, 600, 80), tr)
    session, region = c.session, c.session.region
    assert wait_until(qapp, lambda: c.overlay.label.text().startswith("[vi]"), 10)
    c.overlay.pause_button.click()
    assert session.paused and "tạm dừng" in c.overlay.note.text() and c.window.pause_button.text() == "Tiếp tục dịch"
    wait_until(qapp, lambda: False, 0.5)
    count, c.capturer.frames = c.capturer.count, [b]
    wait_until(qapp, lambda: False, 0.6)
    assert c.capturer.count == count and len(tr.calls) == 1
    monkeypatch.setattr(SubtitleOverlay, "reading_time", staticmethod(lambda text: 50))
    c.capturer.frames = [subtitle_image([])]
    c.toggle_pause()
    assert wait_until(qapp, lambda: c.overlay.label.text() == "", 3)  # câu cũ đã tắt trong lúc dừng
    c.capturer.frames = [b]
    assert c.overlay.note.isHidden() and c.pause_action.text().startswith("Tạm dừng")
    assert wait_until(qapp, lambda: "outside" in c.overlay.label.text(), 10)
    assert c.session is session and session.region == region


def test_last_region_is_remembered_and_reused(qapp, make, monkeypatch):
    c = make([subtitle_image([])])
    assert c.window.again_button.isHidden() and not c.again_action.isEnabled()
    c.start_live(QRect(100, 200, 300, 60), FakeTranslator())
    c.stop_live()
    assert config.load_settings().last_region == [100, 200, 300, 60]
    assert not c.window.again_button.isHidden() and c.again_action.isEnabled()
    c.live_again()
    assert (c.session.region.x, c.session.region.y, c.session.region.w, c.session.region.h) == (100, 200, 300, 60)
    c.stop_live()
    asked = []
    monkeypatch.setattr(c, "choose_region", asked.append)
    c.settings.last_region = [90000, 200, 300, 60]  # màn hình đó không còn cắm
    c.live_again()
    assert asked == [LIVE] and c.session is None


@pytest.mark.parametrize("bad", ["x", [1, 2, 3], [1, 2, 0, 5], [1, 2, "3", 4], [True, 1, 2, 3], {"x": 1}])
def test_broken_last_region_is_ignored(bad):
    assert Settings(last_region=bad).last_region is None


def test_key_field_follows_engine(qapp, make):
    w = make([subtitle_image([])]).window
    for engine, key, model in (("google", False, False), ("deepl", True, False), ("claude", True, True)):
        w.engine.setCurrentIndex(w.engine.findData(engine))
        assert (w.form.isRowVisible(w.key_row), w.form.isRowVisible(w.model)) == (key, model)
    w.key.setText("nhap-do-dang")
    w.engine.setCurrentIndex(w.engine.findData("deepl"))
    assert w.key.text() == ""  # không để khoá của bộ dịch này rơi sang bộ dịch kia


def test_untranslated_line_shows_source_and_reason(qapp):
    o = SubtitleOverlay(QRect(100, 100, 600, 60), Settings())
    o.show_untranslated("我都记在心里", "Google Translate đang chặn vì gọi quá nhiều. Thử lại sau 30 giây.")
    assert o.label.text() == "我都记在心里" and "30 giây" in o.note.text() and not o.note.isHidden()
    o.show_translation("Tôi ghi nhớ hết")
    assert o.label.text() == "Tôi ghi nhớ hết" and o.note.isHidden()


@pytest.mark.parametrize("content", ["", "[1]", '{"engine": "x", "target": "zz", "font_size": "a", "la": 1}'])
def test_broken_settings_fall_back(content):
    config.settings_path().write_text(content)
    assert config.load_settings() == Settings()
