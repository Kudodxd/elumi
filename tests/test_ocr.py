import pytest
from conftest import page_image, subtitle_image

from man_dich.ocr import LIVE_SIDE, SCREEN_SIDE, OcrEngine, merge_rows, pad_box
from man_dich.textutil import group_blocks, lines_to_text, normalize


@pytest.fixture(scope="module")
def live():
    return OcrEngine(LIVE_SIDE).load()


SAMPLES = {
    "en": ["I never said that you were wrong,", "but we should leave now."],
    "ja": ["今日は天気がいいですね。", "一緒に散歩に行きませんか？"],
    "zh-CN": ["我们明天早上八点出发，", "请不要迟到。"],
    "zh-TW": ["請問圖書館在哪裡？"],
    "fr": ["Où êtes-vous allés cet été ?"],
    "es": ["¿Cómo estás? Mañana será otro día."],
    "de": ["Die Straße ist größer und schöner."],
}


@pytest.mark.parametrize("lang", SAMPLES)
def test_reads_subtitles(live, lang):
    lines = SAMPLES[lang]
    assert normalize(lines_to_text(live.read(subtitle_image(lines)))) == normalize("".join(lines))


@pytest.mark.parametrize("text", ["一緒に散歩に行きませんか？", "一番好きな食べ物は何ですか", "今日は天気がいいですね。"])
def test_keeps_thin_first_character(live, text):
    assert normalize(lines_to_text(live.read(subtitle_image([text])))) == normalize(text)


@pytest.mark.parametrize("text", ["We should leave right now.", "二人で行こう", "三个人都来了"])
def test_reads_over_busy_video_background(live, text):
    assert normalize(lines_to_text(live.read(subtitle_image([text], busy=True)))) == normalize(text)


def test_blank_image_has_no_text(live):
    assert live.read(subtitle_image([])) == []


def test_screen_page_positions():
    items = [(60, 50, 44, "Settings and privacy"),
             (60, 200, 26, "Your changes are saved automatically every"),
             (60, 236, 26, "few minutes while you are working."),
             (60, 420, 26, "Contact support")]
    blocks = group_blocks(OcrEngine(SCREEN_SIDE, merge_gap=0.8).read(page_image(items)))
    assert [normalize(b.text) for b in sorted(blocks, key=lambda b: b.y0)] == [
        normalize("Settings and privacy"),
        normalize("Your changes are saved automatically every few minutes while you are working."),
        normalize("Contact support")]
    first = min(blocks, key=lambda b: b.y0)
    assert abs(first.x0 - 60) < 15 and 40 < first.y0 < 75


def test_merge_rows_joins_near_boxes_only():
    assert merge_rows([(0, 0, 50, 30), (60, 1, 200, 31), (400, 0, 500, 30)], 1.2) == [
        (0, 0, 200, 31), (400, 0, 500, 30)]


def test_pad_box_stops_at_neighbour_and_edges():
    a, b = (10, 10, 100, 50), (110, 10, 200, 50)
    assert pad_box(a, [a, b], 300, 60, 0.5) == (0, 8, 110, 52)
