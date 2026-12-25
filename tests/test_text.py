import pytest

from man_dich.textutil import Line, SubtitleTracker, compare, group_blocks, join_text, lines_to_text, normalize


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


@pytest.mark.parametrize("old,new,kind", [
    ("Hello, world", "hello world!", "same"),
    ("今日は 雨です。", "今日は雨です", "same"),
    ("I will be there at eight", "I wi1l be there at eight".replace("1", "i"), "wobble"),
    ("如果明天下雨的话我们就不去公园了吧", "如果明天下雨的活我们就不去公园了吧", "wobble"),
    # Số khác nhau luôn là câu khác, dù câu dài và chỉ lệch một ký tự.
    ("We sold 100 tickets yesterday evening", "We sold 10 tickets yesterday evening", "change"),
    ("The price went up to 1.5 last month", "The price went up to 15 last month", "change"),
    ("他昨天在那家商店里花了１００块钱买东西", "他昨天在那家商店里花了10块钱买东西", "change"),
    # Câu ngắn khác một chữ là câu khác.
    ("我爱你", "我恨你", "change"), ("Go", "No", "change"), ("Emo", "Emo?", "change"),
    # Từ phủ định và dấu hỏi đổi nghĩa.
    ("You can do this on your own tonight", "You can't do this on your own tonight", "change"),
    ("明日の会議には必ず行くつもりです", "明日の会議には必ず行かないつもりです", "change"),
    ("You are coming with us tonight.", "You are coming with us tonight?", "change"),
    ("so today we are going", "so today we are going to talk", "change"),
    ("We should leave right now", "Where have you been all day", "change"),
    # Câu dài đổi đúng một từ thật: không được coi là OCR đọc chập chờn.
    ("We should meet him at the station tomorrow", "We should meet her at the station tomorrow", "near"),
    ("The old gate behind the house is locked now", "The old gate behind the house is open now", "near"),
    ("我昨天晚上在车站等了他很久都没有来", "我昨天晚上在车站等了她很久都没有来", "change"),
    ("这件事情我们已经等了三个月才有结果", "这件事情我们已经等了五个月才有结果", "change"),
    ("昨日の夜は友達と一緒に映画を見ました", "昨日の夜は友達と一緒に映画を見ます", "near"),
    # Chữ nhìn giống nhau, dấu Latin và chỗ cách từ thì đúng là OCR.
    ("昨日の夜はずっと一緒にいってくれた", "昨日の夜はずっと一緒にいつてくれた", "wobble"),
    ("Il a mangé dans la cuisine hier soir", "Il a mange dans la cuisine hier soir", "wobble"),
    ("They will come back to the modern house", "They wi1l".replace("1", "l") + " comeback to the modem house", "wobble"),
])
def test_compare(old, new, kind):
    assert compare(old, new) == kind


def test_wobble_never_retranslates_but_digits_do():
    a, b = "We should leave the building before noon", "We should leave the buiIding betore noon"
    assert feed_all(SubtitleTracker(), [a] * 3 + [b] * 10 + [a] * 3) == [a]
    a, b = "The train leaves at 10 from platform four", "The train leaves at 100 from platform four"
    assert feed_all(SubtitleTracker(), [a] * 3 + [b] * 4) == [a, b]


def test_short_line_changes_by_one_character():
    assert feed_all(SubtitleTracker(), ["我爱你"] * 3 + ["我恨你"] * 4) == ["我爱你", "我恨你"]


def test_sure_line_is_taken_at_once_but_near_line_is_not():
    t = SubtitleTracker()
    assert t.feed("We should leave right now.", True) == "We should leave right now."
    assert t.feed("We should leave right now, sir.", True) is None
    assert t.feed("Where is everybody?", True) == "Where is everybody?"


def test_settling_only_while_waiting_for_confirmation():
    t = SubtitleTracker()
    seen = []
    for text in ["Hello there"] * 3 + [""] * 3:
        t.feed(text)
        seen.append(t.settling)
    assert seen == [True, False, False, True, False, False]


def test_part_of_current_line_needs_longer_proof():
    """OCR đọc sót dòng dưới trong một khung hình: không dịch nửa câu."""
    t = SubtitleTracker()
    full = "関数は知識であり、知識は力です。実際、関数はスーパーパワーなのです。"
    assert t.feed(full, True) == full
    assert t.feed("関数は知識であり、知識は力です。", True) is None and t.settling
    assert t.feed(full, True) is None and not t.settling
    # Phụ đề thật sự ngắn lại thì vẫn được nhận, chỉ chậm hơn chút.
    assert [t.feed("関数は知識であり、知識は力です。", True) for _ in range(6)][-1] == "関数は知識であり、知識は力です。"
