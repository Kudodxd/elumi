"""Bấm vào từ để xem nghĩa, và các câu đã qua."""
import sys

import pytest
from PySide6.QtCore import QPoint, QPointF, QRect, Qt, QUrl
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from conftest import wait_until
from man_dich import words as words_module
from man_dich.app import Controller
from man_dich.capture import Rect
from man_dich.config import Settings
from man_dich.overlay import SpeechOverlay
from man_dich.session import LiveSession
from man_dich.translators import RateLimited, TranslateError
from man_dich.translators.base import Backoff, CachedTranslator, PoliteTranslator
from man_dich.translators.local import LocalTranslator
from man_dich.words import Word, _joined, word_at, words

SCREEN = QRect(0, 0, 1470, 956)


class Translator:
    def __init__(self, error=None):
        self.error, self.defined = error, []

    def translate(self, texts, target, context=()):
        if self.error:
            raise self.error
        return [f"[{target}] {t}" for t in texts]

    def define(self, word, sentence, target):
        self.defined.append((word, sentence, target))
        if self.error:
            raise self.error
        return ["thư viện", "nhà sách"]


@pytest.fixture
def simple_words(monkeypatch):
    """Tách từ theo dấu cách, để phần giao diện không phụ thuộc bộ tách từ."""
    def split(text):
        found, at = [], 0
        for part in text.split(" "):
            found.append(Word(part, at, len(part)))
            at += len(part) + 1
        return tuple(found)
    monkeypatch.setattr(words_module, "words", split)


@pytest.fixture
def speaking(qapp, simple_words):
    """App đang dịch giọng nói, câu do bài thử đưa vào."""
    made = []

    def build(translator=None, **settings):
        c = Controller(Settings(**settings), None, lambda: True, lambda s: translator or Translator())
        c.overlay = SpeechOverlay(SCREEN, c.settings)
        c._connect_overlay()
        c.overlay.show()
        made.append(c)
        return c

    yield build
    for c in made:
        c.shutdown()


def spot(label, index) -> QPoint:
    """Giữa chữ thứ index của dòng phụ đề."""
    QApplication.processEvents()  # để khung xếp lại chỗ cho dòng chữ
    layout = label._lay_out(label.width())[0]  # phải giữ lại, dòng chữ nằm trong nó
    line = layout.lineAt(0)
    left, right = (line.cursorToX(i) for i in (index, index + 1))
    left, right = (x[0] if isinstance(x, tuple) else x for x in (left, right))
    return QPoint(round((left + right) / 2), round(line.y() + line.height() / 2))


def click(label, index):
    QTest.mouseClick(label, Qt.MouseButton.LeftButton, pos=spot(label, index))


# Tách từ

def has_japanese_dictionary():
    """Máy Mac chưa bật từ điển Nhật trong app Từ điển thì tiếng Nhật bị cắt vụn hơn, đã ghi trong README."""
    return sys.platform != "darwin" or words_module._dictionary_ends("借りました", [0]).get(0) == 5


@pytest.mark.parametrize("text, expected", [
    ("我们明天去图书馆学习吧。", ["我们", "明天", "去", "图书馆", "学习", "吧"]),
    ("彼女は昨日図書館で本を借りました", ["彼女", "は", "昨日", "図書館", "で", "本", "を", "借りました"]),
    ("나는 어제 책을 빌렸어요", ["나는", "어제", "책을", "빌렸어요"]),
    ("I couldn't believe it.", ["I", "couldn't", "believe", "it"])])
def test_sentences_are_cut_into_words(text, expected):
    if "借" in text and not has_japanese_dictionary():
        expected = ["彼女", "は", "昨日", "図書", "館", "で", "本", "を", "借り", "まし", "た"]
    assert [w.text for w in words(text)] == expected
    assert all(text[w.start:w.start + w.length] == w.text for w in words(text))


def test_reading_of_chinese_and_japanese_words():
    reading = lambda text, word: next(w.reading for w in words(text) if w.text == word)  # noqa: E731
    assert reading("他在银行上班", "银行") == "yínháng"
    whole = {"図書館": "としょかん", "借りました": "かりました"} if has_japanese_dictionary() else {"図書": "としょ", "借り": "かり"}
    for word, kana in whole.items():
        assert reading("彼女は図書館で本を借りました", word) == kana
    assert reading("彼女は図書館で本を借りました", "は") == "" and reading("나는 책을", "책을") == ""


def test_positions_count_like_qt_and_gaps_are_not_words():
    text = "😀 图书馆。"
    assert word_at(text, 4) == Word("图书馆", 3, 3, "túshūguǎn")
    assert word_at(text, 2) is None and word_at(text, 6) is None and word_at(text, -1) is None


def test_dictionary_joins_pieces_only_at_word_boundaries():
    tokens = [(0, 2, "kari"), (2, 4, "mashi"), (4, 5, "ta"), (5, 7, "yabu"), (7, 10, "nante")]
    assert _joined(tokens, {0: 5, 5: 8}) == [(0, 5, "karimashita"), (5, 7, "yabu"), (7, 10, "nante")]


# Nghĩa

def test_local_model_is_asked_in_the_sentence_and_alone():
    class Model:
        asked = []

        def ask(self, prompt):
            self.asked.append(prompt)
            return "bờ sông" if "steep" in prompt else "ngân hàng"

    local = LocalTranslator(model=Model())
    assert local.define("bank", "The bank was steep.", "vi") == ["bờ sông", "ngân hàng"]
    assert "“bank”" in Model.asked[0] and "steep" not in Model.asked[1]
    Model.ask = lambda self, prompt: "Bờ" if "steep" in prompt else "bờ"
    assert local.define("bank", "The bank was steep.", "vi") == ["bờ"]


def test_other_engines_get_the_sentence_as_context_and_respect_the_limit():
    class Online:
        calls = []

        def translate(self, texts, target, context=()):
            self.calls.append((texts, target, context))
            if len(self.calls) == 3:
                raise RateLimited("chặn")
            return ["bờ" if "steep" in context[0] else "ngân hàng"]

    tr = CachedTranslator(PoliteTranslator(Online(), "Google", Backoff()))
    assert tr.define("bank", "A steep bank.", "vi") == ["bờ"]
    assert tr.define("bank", "My bank.", "vi") == ["ngân hàng"]  # câu khác thì không lấy lại nghĩa cũ
    for _ in range(2):
        with pytest.raises(TranslateError):
            tr.define("bank", "My bank.", "vi")
    assert len(Online.calls) == 3


# Bấm vào từ

def test_click_on_a_word_of_the_original_line_shows_its_meaning(qapp, speaking):
    tr = Translator()
    c = speaking(tr)
    c._speech_heard(1, "going to the library now", True)
    click(c.overlay.source, 15)
    assert c.card.word.text() == "library" and "Đang tra" in c.card.meaning.text()
    assert wait_until(qapp, lambda: c.card.meaning.text() == "thư viện", 3)
    assert "nhà sách" in c.card.usual.text() and tr.defined == [("library", "going to the library now", "vi")]
    assert not c.card.geometry().intersects(c.overlay.geometry())
    c._speech_heard(2, "another sentence", True)  # câu sau tới thì thẻ vẫn còn
    assert c.card.word.text() == "library"
    c.card.close_button.click()
    assert c.card is None


def test_failed_lookup_says_why_and_a_newer_word_wins(qapp, speaking):
    c = speaking(Translator(TranslateError("Model trên máy gặp lỗi.")))
    c._speech_heard(1, "going to the library now", True)
    click(c.overlay.source, 15)
    first = c.card
    click(c.overlay.source, 1)
    assert c.card is not first and c.card.word.text() == "going"
    assert wait_until(qapp, lambda: "gặp lỗi" in c.card.meaning.text(), 3) and c.card.usual.isHidden()


def test_dragging_the_original_line_moves_the_frame_instead(qapp, speaking):
    c = speaking()
    c._speech_heard(1, "going to the library now", True)
    label, start, before = c.overlay.source, spot(c.overlay.source, 15), c.overlay.pos()
    QTest.mousePress(label, Qt.MouseButton.LeftButton, pos=start)
    QTest.mouseMove(label, start - QPoint(0, 60))
    QTest.mouseRelease(label, Qt.MouseButton.LeftButton, pos=start)
    assert c.overlay.pos().y() < before.y() and c.card is None


def test_line_stands_still_while_the_mouse_is_on_a_word(qapp, simple_words, monkeypatch):
    # Câu tự tắt sau 0,5 giây, trong lúc chuột còn giữ nó 0,9 giây
    monkeypatch.setattr(SpeechOverlay, "HOLD", 900)
    monkeypatch.setattr(SpeechOverlay, "reading_time", staticmethod(lambda text: -1500))
    o = SpeechOverlay(qapp.primaryScreen().geometry(), Settings())  # trên Windows đây là con chuột thật
    o.show()
    o.show_source(1, "going to the library now", True)
    for index in (14, 15):  # trên Windows, bước đầu chỉ là chuột vào khung, bước sau mới là di chuyển
        QTest.mouseMove(o.source, spot(o.source, index))
        qapp.processEvents()
    assert wait_until(qapp, o._hold_timer.isActive, 0.3)
    o.show_source(2, "next one", False)
    o.show_speech(2, "câu sau", False)
    wait_until(qapp, lambda: False, 0.6)
    assert o.source.text() == "going to the library now" and not o.source.isHidden()
    assert wait_until(qapp, lambda: o.source.text() == "next one", 2)  # chuột đứng yên thì chạy tiếp
    assert o.label.text() == "câu sau" and not o.source.isHidden()
    o.close()


# Các câu đã qua

def lines(c) -> list[str]:
    return c.history.view.toPlainText().split("\n")


def test_past_sentences_are_listed_and_follow_the_talk(qapp, speaking):
    c = speaking()
    c._speech_heard(1, "going to", False)
    c._speech_heard(1, "going to the library", True)
    c._speech_translated(1, "đi thư viện", True)
    c.overlay.history_button.click()
    assert [s[10:] if n % 2 == 0 else s for n, s in enumerate(lines(c))] == ["going to the library", "đi thư viện"]
    c._speech_heard(2, "see you", True)
    assert lines(c)[2].endswith("see you") and lines(c)[3] == "Dịch câu này"
    c._speech_translated(2, "gặp lại", True)
    c._speech_translated(3, "Xin chào", True)  # nói sẵn bằng tiếng Việt: một dòng
    assert lines(c)[3] == "gặp lại" and lines(c)[4].endswith("Xin chào") and lines(c)[5] == " "
    c.stop_live()
    assert c.history is not None and len(c.sentences) == 3  # dừng dịch vẫn xem lại được
    c.toggle_history()
    assert c.history is None


def test_list_follows_the_newest_sentence_unless_scrolled_up(qapp, speaking):
    c = speaking()
    c.toggle_history()
    bar = c.history.view.verticalScrollBar()

    def say(numbers):
        for n in numbers:
            c._speech_heard(n, f"sentence number {n}", True)
            c._speech_translated(n, "một bản dịch đủ dài để phải xuống dòng vài lần " * 3, True)
            qapp.processEvents()

    say(range(1, 30))
    assert 0 < bar.value() == bar.maximum()
    bar.setValue(20)
    say(range(30, 35))
    assert bar.value() == 20 < bar.maximum()


def test_missed_sentence_can_be_translated_later(qapp, speaking):
    tr = Translator(TranslateError("Mất mạng."))
    c = speaking(tr)
    c._speech_heard(1, "see you", True)
    c.toggle_history()
    c.history.view.anchorClicked.emit(QUrl("0"))
    assert wait_until(qapp, lambda: lines(c)[1] == "Mất mạng.", 3)
    tr.error = None
    c.history.view.anchorClicked.emit(QUrl("0"))
    assert wait_until(qapp, lambda: lines(c)[1] == "[vi] see you", 3) and c.sentences[0].text == "[vi] see you"


def test_words_in_past_sentences_can_be_looked_up(qapp, speaking):
    c = speaking()
    for n, text in enumerate(("going to the library", "see you"), 1):
        c._speech_heard(n, text, True)
        c._speech_translated(n, "bản dịch", True)
    c.toggle_history()
    view = c.history.view
    block = view.document().findBlockByNumber(2)
    layout = block.layout()
    x = layout.lineAt(0).cursorToX(10)
    at = layout.position() + QPointF((x[0] if isinstance(x, tuple) else x) + 3, layout.lineAt(0).height() / 2)
    at.setY(at.y() - view.verticalScrollBar().value())
    QTest.mouseClick(view.viewport(), Qt.MouseButton.LeftButton, pos=at.toPoint())
    assert c.card.word.text() == "see"
    c.close_card()
    QTest.mouseClick(view.viewport(), Qt.MouseButton.LeftButton, pos=at.toPoint() + QPoint(0, 22))  # dòng bản dịch
    assert c.card is None


def test_subtitles_are_kept_even_when_their_translation_was_skipped(qapp, simple_words):
    s = LiveSession(None, None, Translator(), Rect(0, 0, 1, 1), "vi")
    s.translator.parallel = 1
    c = Controller(Settings(), None, lambda: True, lambda s: Translator())
    s.noted.connect(c._subtitle_noted)
    for text in ("one", "two", "three", "", "three"):
        s._submit(text)
    s.start_workers()
    assert wait_until(qapp, lambda: len(c.sentences) == 3 and c.sentences[-1].text, 3)
    assert [(x.source, x.text) for x in c.sentences] == [("one", ""), ("two", ""), ("three", "[vi] three")]
    s.stop(2)
    c.shutdown()


def test_caption_that_keeps_growing_stays_one_sentence(qapp, speaking):
    c = speaking()
    c.toggle_history()
    for source, text in (("so I", ""), ("so I", "nên tôi"), ("so I said", ""), ("so I", "nên tôi"), ("so I said", "nên tôi nói"),
                         ("So I said.", ""), ("Bye", "")):
        c._subtitle_noted(source, text)
    assert [(s.source, s.text) for s in c.sentences] == [("so I said", "nên tôi nói"), ("Bye", "")]
    assert lines(c)[0].endswith("  so I said") and lines(c)[1:2] + lines(c)[3:] == ["nên tôi nói", "Dịch câu này"]


def test_history_and_look_options_do_not_share_the_same_spot(qapp, speaking):
    c = speaking()
    c.toggle_history()
    c.toggle_options()
    assert c.history is None and c.panel
    c.toggle_history()
    assert c.panel is None and c.history
