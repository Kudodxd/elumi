import pytest

from man_dich.textutil import (Line, SubtitleTracker, group_blocks, join_text, lines_to_text, normalize)


def feed_all(tracker, texts):
    return [e for e in (tracker.feed(t) for t in texts) if e is not None]


def test_join_respects_script():
    assert join_text(["I never said", "that."]) == "I never said that."
    assert join_text(["今日は天気が", "いいですね。"]) == "今日は天気がいいですね。"
    assert join_text(["안녕하세요", "여러분"]) == "안녕하세요 여러분"
    assert join_text(["", " a ", ""]) == "a"


def test_reading_order_rows_then_columns():
    lines = [Line("world", 200, 11, 300, 40), Line("second", 0, 60, 90, 90), Line("hello", 0, 10, 90, 40)]
    assert lines_to_text(lines) == "hello world second"


def test_group_blocks_keeps_paragraph_and_splits_others():
    lines = [Line("one", 0, 0, 200, 30), Line("two", 0, 36, 180, 66),      # một đoạn
             Line("far", 0, 160, 200, 190),                               # cách xa
             Line("side", 500, 0, 700, 30),                               # cột khác
             Line("BIG", 0, 196, 200, 270)]                               # cỡ chữ khác
    assert sorted(b.text for b in group_blocks(lines)) == ["BIG", "far", "one two", "side"]


def test_normalize():
    assert normalize("Hello,  World.") == normalize("hello world")
    assert normalize("行く？") != normalize("行く。")


def test_new_line_reported_once():
    assert feed_all(SubtitleTracker(), ["Hello there"] * 6) == ["Hello there"]


def test_one_off_garbage_is_ignored():
    t = SubtitleTracker()
    assert feed_all(t, ["Hello there"] * 3 + ["zzkq vv"] + ["Hello there"] * 3) == ["Hello there"]


def test_ocr_jitter_does_not_retranslate():
    reads = ["I'll be there at eight"] * 2 + ["Ill be there at eight", "I'l be there at eight",
                                              "I'll be there at elght", "I'll be there at eight"] * 5
    assert feed_all(SubtitleTracker(), reads) == ["I'll be there at eight"]


def test_small_real_change_is_detected():
    t = SubtitleTracker()
    assert feed_all(t, ["I do know him well"] * 3 + ["I don't know him well"] * 4) == [
        "I do know him well", "I don't know him well"]


def test_blank_clears_and_same_line_can_return():
    t = SubtitleTracker()
    assert feed_all(t, ["はい"] * 2 + [""] * 3 + ["はい"] * 2) == ["はい", "", "はい"]


def test_single_blank_frame_is_ignored():
    assert feed_all(SubtitleTracker(), ["Hello there"] * 2 + [""] + ["Hello there"] * 3) == ["Hello there"]


def test_constantly_growing_caption_is_not_starved():
    words = "so today we are going to talk about how the ocean moves around the whole planet".split()
    events = feed_all(SubtitleTracker(), [" ".join(words[:i]) for i in range(1, len(words) + 1)] + [" ".join(words)] * 3)
    assert events[-1] == " ".join(words)
    assert len(events) >= 2


@pytest.mark.parametrize("text", ["", "   ", "...", "?"])
def test_nothing_readable_gives_no_event(text):
    assert feed_all(SubtitleTracker(), [text] * 5) == []
