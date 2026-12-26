"""Tùy chọn phụ đề: phông, cỡ, màu, nền, cửa sổ, độ mờ, cạnh ký tự."""
import pytest
from PySide6.QtCore import QRect, QSize, Qt
from PySide6.QtGui import QColor, QImage
from PySide6.QtTest import QTest

from conftest import wait_until
from man_dich import config
from man_dich.app import Controller
from man_dich.caption import EDGES, CaptionLabel, caption_font
from man_dich.config import Settings
from man_dich.options import LETTERS, OPTIONS, OptionsPanel, fonts, label_of, place_panel
from man_dich.overlay import SpeechOverlay, SubtitleOverlay

SCREEN = QRect(0, 0, 1470, 956)


@pytest.fixture
def control(qapp):
    made = []

    def build(**settings):
        c = Controller(Settings(**settings), None, lambda: True, lambda s: None)
        made.append(c)
        return c

    yield build
    for c in made:
        c.shutdown()


def click(row):
    QTest.mouseClick(row, Qt.MouseButton.LeftButton)


def pixels(widget) -> set:
    img = widget.grab().toImage().convertToFormat(QImage.Format.Format_ARGB32)
    return {img.pixelColor(x, y).name(QColor.NameFormat.HexArgb) for x in range(img.width()) for y in range(img.height())}


def label(text="Xin chào", edge="none", back="#00000000", color="#ffffff"):
    w = CaptionLabel(text)
    w.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
    w.set_look(caption_font(Settings(font_size=40)), QColor(color), QColor(back), edge)
    w.resize(400, w.heightForWidth(400))
    return w


def test_every_option_is_a_setting_with_its_default_listed(qapp):
    for name, _, choices in OPTIONS:
        assert getattr(Settings(), name) in dict(choices or fonts()), name
        for value, _ in choices or ():
            assert getattr(Settings(**{name: value}), name) == value  # lưu rồi mở lại không bị bỏ


@pytest.mark.parametrize("bad", [{"text_color": "red"}, {"back_color": 5}, {"window_opacity": 101}, {"text_opacity": True},
                                 {"edge": "x"}, {"font_family": None}, {"font_size": 200}])
def test_broken_look_falls_back(bad):
    assert Settings(**bad) == Settings()


def test_picking_in_the_panel_changes_the_caption_at_once_and_is_remembered(qapp, control):
    c = control()
    c.toggle_options()
    before = c.sample.height()
    click(c.panel.rows["font_size"])
    click(c.panel.rows[48])
    assert c.settings.font_size == 48 and c.sample.height() > before and c.panel.rows[48].checked
    c.panel.back.click()
    assert c.panel.rows["font_size"].value == "200%"
    click(c.panel.rows["text_color"])
    click(c.panel.rows["#00ffff"])
    assert c.sample.label.color.name() == "#00ffff"
    saved = config.load_settings()
    assert (saved.font_size, saved.text_color) == (48, "#00ffff")
    c.panel.back.click()
    click(c.panel.rows["reset"])
    assert config.load_settings() == Settings() and c.sample.height() == before


def test_reset_keeps_settings_that_are_not_about_the_look(qapp):
    p = OptionsPanel(Settings(names="白月 = Bạch Nguyệt", target="ja", edge="outline"))
    click(p.rows["reset"])
    assert p.settings == Settings(names="白月 = Bạch Nguyệt", target="ja")
    p.close()


def test_gear_opens_next_to_the_live_caption_and_stopping_closes_it(qapp, control, monkeypatch):
    c = control()
    c.overlay = SpeechOverlay(SCREEN, c.settings)
    c._connect_overlay()
    c.overlay.options_button.click()
    assert c.panel.isVisible() and c.sample is None and not c.panel.geometry().intersects(c.overlay.geometry())
    c.overlay.options_button.click()
    assert c.panel is None
    c.overlay.options_button.click()
    c.stop_live()
    assert c.panel is None and c.overlay is None


def test_window_button_shows_a_sample_when_nothing_is_running(qapp, control):
    c = control()
    c.window.options_button.click()
    assert c.sample.label.text() == SpeechOverlay.SAMPLE and not c.sample.source.isHidden()
    assert c.sample.pause_button.isHidden() and c.sample.options_button.isHidden()
    c.sample.close_button.click()
    assert c.panel is None and c.sample is None and c.window.options_button.isEnabled()


def test_caption_keeps_a_sample_while_the_panel_is_open(qapp, monkeypatch):
    monkeypatch.setattr(SubtitleOverlay, "reading_time", staticmethod(lambda text: 10))
    o = SubtitleOverlay(QRect(100, 100, 600, 60), Settings())
    o.show_sample(True)
    assert "chờ" in o.label.text()  # đang có chữ thì để nguyên
    o.source_cleared()
    assert wait_until(qapp, lambda: o.label.text() == o.SAMPLE, 2)
    o.show_translation("Câu thật")
    assert o.label.text() == "Câu thật"
    o.show_sample(False)
    assert o.label.text() == "Câu thật"
    o.show_sample(True)
    o._clear()
    o.show_sample(False)
    assert o.label.text() == ""
    o.close()


def test_background_hugs_each_line_and_edges_are_drawn(qapp):
    assert pixels(label("")) <= {"#00000000"}
    assert not any(p.startswith("#ff00") for p in pixels(label()))
    w = label(back="#ff0000ff")
    img = w.grab().toImage()
    assert QColor(img.pixel(img.width() // 2, 1)).name() == "#0000ff"   # sát mép trên của dòng
    assert QColor(img.pixelColor(2, img.height() // 2)).alpha() == 0    # ngoài chữ thì trong suốt
    dark = lambda edge: sum(QColor(p).lightness() < 60 and QColor(p).alpha() > 200 for p in pixels(label(edge=edge)))  # noqa: E731
    assert dark("none") == 0 and all(dark(e) for e in EDGES if e != "none")


@pytest.mark.parametrize("edge", [e for e in EDGES if e != "none"])
def test_edges_are_not_cut_off(qapp, edge):
    img = label("gyợÂ", edge=edge).grab().toImage()
    for y in (0, img.height() - 1):
        assert max(img.pixelColor(x, y).alpha() for x in range(img.width())) < 40


def test_outline_goes_around_the_ends_of_a_line(qapp):
    def left(edge):
        img = label("V", edge=edge).grab().toImage()
        return min(x for x in range(img.width()) for y in range(img.height()) if img.pixelColor(x, y).alpha() > 128)

    assert left("none") - left("outline") >= 3


def test_listed_fonts_can_write_vietnamese(qapp):
    names = [n for n, _ in fonts()]
    assert names[0] == "" and len(names) > 1 and len(set(LETTERS)) == len(LETTERS)
    assert not {"Apple Color Emoji", "Symbol", "Noto Color Emoji"} & set(names)


def test_long_text_and_line_breaks_fit(qapp):
    one, many = label("Một"), label("Một câu dài để phải xuống dòng nhiều lần. " * 4)
    assert many.heightForWidth(400) > 3 * one.heightForWidth(400)
    assert label("a\nb").heightForWidth(400) == 2 * one.heightForWidth(400)
    assert label("字" * 60).heightForWidth(400) > 2 * one.heightForWidth(400)  # không có dấu cách


def test_invisible_window_still_takes_the_mouse(qapp):
    o = SpeechOverlay(SCREEN, Settings(window_opacity=0))
    o.show_speech(1, "Chào", False)
    assert o.grab().toImage().pixelColor(o.width() // 2, 3).alpha() >= 1
    o.close()


@pytest.mark.parametrize("avoid", [QRect(293, 780, 882, 110), QRect(100, 800, 1300, 140), QRect(100, 20, 1300, 140),
                                   QRect(900, 700, 500, 80)], ids=["giữa", "dưới", "trên", "phải"])
def test_panel_does_not_cover_the_caption(avoid):
    size = QSize(OptionsPanel.WIDTH, 447)
    placed = QRect(place_panel(avoid, size, SCREEN), size)
    assert SCREEN.contains(placed) and not placed.intersects(avoid)


def test_values_outside_the_lists_still_have_a_name():
    assert label_of("font_size", 28, ()) == "117%" and label_of("window_opacity", 88, ()) == "88%"
    assert label_of("text_color", "#123456", (("#ffffff", "Trắng"),)) == "#123456"


@pytest.mark.parametrize("width, height", [(1440, 932), (1470, 956), (1710, 1107), (1920, 1080)])
def test_panel_stands_beside_the_speech_caption_on_common_screens(qapp, width, height):
    """Đứng cạnh thì khung phụ đề cao lên khi tăng cỡ chữ cũng không chui xuống dưới bảng."""
    screen = QRect(0, 0, width, height)
    o = SpeechOverlay(screen, Settings())
    size = QSize(OptionsPanel.WIDTH, 447)
    assert place_panel(o.keep_clear(), size, screen).x() > o.geometry().right()
    o.close()
