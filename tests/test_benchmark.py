import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "benchmark"))
from common import chrf, edits, parse_srt, percentile, strict, window  # noqa: E402
from score import half_lines  # noqa: E402


def test_srt():
    data = "\ufeff1\r\n00:00:01,500 --> 00:00:02,000\r\n<i>Hi</i>\r\nyou\r\n\r\n2\r\n0:01:00.5 --> 0:01:02,000\r\nBye\r\n".encode()
    cues = parse_srt(data)
    assert [(c.start, c.end, c.text) for c in cues] == [(1.5, 2.0, "Hi\nyou"), (60.5, 62.0, "Bye")]
    assert [c.text for c in window(cues, 50, 20)] == ["Bye"]


@pytest.mark.parametrize("a,b,same", [
    ("你好，世界", "你好, 世界", True), ("It’s  OK", "It's OK", True), ("We go", "Wego", False),
    ("Go", "go", False), ("100", "10", False),
])
def test_strict(a, b, same):
    assert (strict(a) == strict(b)) is same


def test_numbers():
    assert edits("kitten", "sitting") == 3 and edits("", "ab") == 2
    assert percentile([1, 2, 3, 4], 0.5) == 2.5 and percentile([5], 0.95) == 5


def test_chrf_known_values():
    assert chrf([("Xin chào", "Xin chào")]) == pytest.approx(100)
    assert chrf([("abc", "xyz")]) == 0
    # Tính tay: 1-gram 2/3 và 2-gram 1/2, bằng nhau ở hai phía, 3-gram 0.
    assert chrf([("abc", "abd")]) == pytest.approx(100 * (2 / 3 + 1 / 2 + 0) / 3)


def test_speech_errors_are_counted_per_line_and_ignore_talk_outside_the_truth():
    pytest.importorskip("Quartz")  # bộ chấm điểm chỉ chạy trên macOS
    from speech import score

    zh = score(["你好吗？", "我辞职", "再见"], ["前面，你好马", "我要辞职。再见后面"], "zh")
    assert [ln["errors"] for ln in zh["lines"]] == [1, 1, 0] and zh["total"] == 8
    assert zh["lines"][2]["heard"] == "再见"
    en = score(["It’s OK, go.", "Bye"], ["Its okay, go! Bye now"], "en")
    assert (en["errors"], en["total"]) == (1, 4)


def test_half_lines_are_counted_with_and_without_a_shown_translation():
    cues = [[0, 4, "We never found out\nwho had sent the letter."], [5, 8, "Good night."]]
    events = [[100.2, "commit", "We never found out who had sent the letter."],
              [101.0, "commit", "who had sent the letter."], [101.3, "translated", "who had sent the letter.", "…"],
              [102.0, "commit", "We never found out"], [105.2, "commit", "Good night."]]
    run = {"cues": cues, "shown": [[0, 100.0, 0], [-1, 104.0, 4], [1, 105.0, 5]], "events": events}
    whole = "We never found out who had sent the letter."
    assert half_lines(run) == [["who had sent the letter.", whole, True], ["We never found out", whole, False]]
