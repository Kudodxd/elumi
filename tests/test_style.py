"""Bỏ chữ của cảnh phim, giữ phụ đề. Ảnh tự tạo, không lấy từ các đoạn dùng để chấm."""
import numpy as np
import pytest
from PIL import Image, ImageDraw, ImageFont

from conftest import FONT
from man_dich.ocr import LIVE_SIDE, OcrEngine
from man_dich.style import SubtitleStyle
from man_dich.textutil import lines_to_text, normalize

W, H = 1500, 260
SUBS = ["We left the harbour before sunrise.", "Nobody said a word.", "The captain kept looking at the old map,",
        "as if it could answer him.", "Then the wind changed.", "I had never been so far from home,",
        "and I was not afraid.", "Was that strange?", "Perhaps it was."]
SCENE = [("CITY LIBRARY", 60, 30, 46), ("Opening hours 9:00 - 17:30", 980, 24, 26), ("Anna Weber", 40, 206, 30),
         ("Room 12", 1330, 206, 30), ("Please keep quiet in the reading hall", 90, 100, 28)]


def sub(width, y=200, h=40, centre=750):
    return centre - width / 2, y - h, centre + width / 2, y


def taught(extra=()):
    s = SubtitleStyle()
    for w in (500, 300, 640, 420):
        s.select([sub(w), *extra], 1.2)
        s.learn()
    return s


def test_nothing_is_dropped_before_the_style_is_known():
    s, boxes = SubtitleStyle(), [sub(500), (10, 20, 300, 45)]
    assert len(s.select(boxes, 1.2)) == 2


def test_side_text_scene_text_and_static_label_are_dropped():
    label = (20, 165, 260, 190)
    s = taught(extra=[label])
    assert s.known[0] == 750
    page = [(0, 20, 1500, 45), (0, 60, 1450, 85), (1080, 168, 1500, 192)]
    assert s.select([sub(560), label, *page], 1.2) == [sub(560)]
    assert s.select([label, *page], 1.2) == []


def test_static_label_alone_is_never_learned_as_subtitle():
    s = SubtitleStyle()
    for _ in range(8):
        s.select([(20, 165, 260, 190)], 1.2)
        s.learn()
    assert s.known is None


def test_two_line_subtitle_and_two_speakers_are_kept_whole():
    s = taught()
    two = [sub(700, y=150), sub(380)]
    assert s.select(two, 1.2) == two
    left = [(480, 110, 1020, 150), (480, 160, 800, 200)]  # căn trái, cả khối cân giữa
    assert s.select(left, 1.2) == left
    tags = [(100, 160, 260, 200), (1240, 160, 1400, 200)]  # hai nhãn đối xứng hai bên câu phụ đề
    assert s.select([sub(700), *tags], 1.2) == [sub(700)]
    halves = [(400, 160, 640, 200), (800, 160, 1100, 200)]  # hai câu cách xa trên cùng một dòng
    assert s.select(halves, 1.2) == halves


def test_left_aligned_dialogue_is_not_filtered():
    s = SubtitleStyle()
    for w in (500, 300, 640, 420, 350, 610):
        boxes = [(100, 160, 100 + w, 200)]
        assert s.select(boxes, 1.2) == boxes
        s.learn()


@pytest.mark.parametrize("moved", [(60, 160, 620, 200), (900, 160, 1440, 200), (300, 20, 1200, 90), (600, 30, 900, 52)],
                         ids=["trái", "phải", "to", "nhỏ"])
def test_real_subtitle_that_moves_or_changes_size_is_kept(moved):
    label = (20, 100, 260, 125)
    s = taught(extra=[label])
    s.select([sub(560), label], 1.2)
    assert s.select([label], 1.2) == []
    assert s.select([label, moved], 1.2) == [moved]


def test_scene_text_that_was_never_seen_with_a_subtitle_is_kept():
    s = taught()
    assert s.select([(20, 30, 300, 55)], 1.2) == [(20, 30, 300, 55)]


def test_upper_line_with_a_badly_detected_box_is_kept():
    """Đo từ phim thật: khung dòng trên bị cắt cụt bên trái, hoặc cao gấp rưỡi bình thường."""
    s = taught()
    low = sub(560)
    for upper in ((690, 110, 1000, 152), (500, 90, 1000, 156)):
        assert s.select([upper, low], 1.2) == [upper, low]


def test_scene_text_right_above_subtitles_is_dropped_from_the_second_line_on():
    s, sign = taught(), (690, 110, 1000, 152)
    assert s.select([sign, sub(560)], 1.2) == [sign, sub(560)]  # chưa đủ bằng chứng
    for width in (300, 700, 440):
        assert s.select([sign, sub(width)], 1.2) == [sub(width)]


def frame(text, step, scene=True, x=None, y=196, size=40, fill="white", stroke="black"):
    im = Image.new("RGB", (W, H), (70 + step * 9, 80, 95))
    d = ImageDraw.Draw(im)
    for words, sx, sy, points in SCENE if scene else ():  # cảnh trôi ngang dần
        d.text((sx + step * 6, sy), words, font=ImageFont.truetype(FONT, points), fill=(250, 245, 225))
    f = ImageFont.truetype(FONT, size)
    if text:
        x = (W - d.textlength(text, font=f)) / 2 if x is None else x
        d.text((x, y), text, font=f, fill=fill, stroke_width=4, stroke_fill=stroke)
    return np.array(im)[:, :, ::-1].copy()


@pytest.fixture(scope="module")
def ocr():
    return OcrEngine(LIVE_SIDE)


def test_subtitles_over_signs_and_name_tags(ocr):
    style, right, plain_right = SubtitleStyle(), 0, 0
    for i, text in enumerate(SUBS[:4]):
        ocr.read(frame(text, i, scene=False), style)
        style.learn()
    for i, text in enumerate(SUBS[4:]):
        im = frame(text, i)
        right += normalize(lines_to_text(ocr.read(im, style))) == normalize(text)
        plain_right += normalize(lines_to_text(ocr.read(im))) == normalize(text)
    assert (plain_right, right) == (0, 5)
    assert ocr.read(frame("", 3), style) == []


@pytest.mark.parametrize("look", [dict(fill=(255, 230, 0)), dict(fill="black", stroke="white"), dict(y=8), dict(size=66, y=165),
                                  dict(size=24), dict(x=60), dict(x=760)],
                         ids=["vàng", "chữ đen", "lên trên", "to", "nhỏ", "trái", "phải"])
def test_change_of_look_never_loses_a_subtitle(ocr, look):
    style = SubtitleStyle()
    for i, text in enumerate(SUBS[:5]):
        ocr.read(frame(text, i, scene=False), style)
        style.learn()
    assert style.known
    for text in SUBS[5:]:
        assert normalize(lines_to_text(ocr.read(frame(text, 1, scene=False, **look), style))) == normalize(text)
