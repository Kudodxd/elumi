"""Các câu đã qua, để xem lại câu bị lỡ. Chỉ nằm trong bộ nhớ, thoát app là hết."""
from dataclasses import dataclass, field
from datetime import datetime

from PySide6.QtCore import QPoint, QPointF, Qt, Signal
from PySide6.QtGui import QColor, QTextBlockFormat, QTextCharFormat, QTextCursor
from PySide6.QtWidgets import QHBoxLayout, QLabel, QTextBrowser, QTextEdit, QVBoxLayout

from .caption import char_at
from .overlay import Card
from .words import word_at

LIMIT = 2000  # số câu giữ lại, đủ cho một bộ phim dài


@dataclass(eq=False)
class Sentence:
    source: str
    text: str = ""  # bản dịch, rỗng khi chưa có
    time: str = field(default_factory=lambda: f"{datetime.now():%H:%M:%S}")


def _look(color: str, size: int) -> QTextCharFormat:
    look = QTextCharFormat()
    look.setForeground(QColor(color))
    look.setProperty(QTextCharFormat.Property.FontPixelSize, size)
    return look


class SentenceView(QTextBrowser):
    """Mỗi câu hai đoạn: giờ và lời gốc, rồi bản dịch. Bấm vào một từ của lời gốc thì báo từ đó."""

    picked = Signal(str, object, QPoint)  # lời gốc, từ được bấm, chỗ bấm trên màn hình
    wanted = Signal(object)               # câu chưa có bản dịch mà người dùng muốn dịch

    def __init__(self, sentences):
        super().__init__()
        self.sentences = []
        self.setOpenLinks(False)
        self.setUndoRedoEnabled(False)
        self.setFrameShape(QTextBrowser.Shape.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.anchorClicked.connect(lambda url: self.wanted.emit(self.sentences[int(url.toString())]))
        for s in sentences:
            self.add(s)

    def add(self, sentence: Sentence):
        follow = self._at_end()
        cursor = QTextCursor(self.document())
        cursor.movePosition(QTextCursor.MoveOperation.End)
        apart = QTextBlockFormat()
        apart.setTopMargin(10)
        if self.sentences:
            cursor.insertBlock()
        cursor.setBlockFormat(apart)
        cursor.insertBlock(QTextBlockFormat())
        self.sentences.append(sentence)
        self.write(sentence)
        if follow:
            self.go_to_end()

    def _at_end(self) -> bool:
        bar = self.verticalScrollBar()
        return bar.value() == bar.maximum()

    def go_to_end(self):
        self.document().size()  # xếp chữ xong hết thì thanh cuộn mới biết đâu là cuối
        self.verticalScrollBar().setValue(self.verticalScrollBar().maximum())

    def write(self, sentence: Sentence, error: str = ""):
        """Ghi hai đoạn của câu. Chưa có bản dịch thì ghi lỗi hoặc lời mời dịch, bấm vào là dịch."""
        follow = self._at_end()
        number = next(n for n in reversed(range(len(self.sentences))) if self.sentences[n] is sentence)
        source, text = sentence.source.replace("\n", " "), sentence.text.replace("\n", " ")
        look = _look("#f1f1f1", 15)
        if not text:
            look = _look("#aaaaaa", 13)
            look.setAnchor(True)
            look.setAnchorHref(str(number))
            look.setFontUnderline(True)
        elif text == source:  # nói sẵn bằng ngôn ngữ đích thì một dòng là đủ
            text = " "
        self._fill(2 * number, (sentence.time + "  ", _look("#8a8a8a", 12)), (source, _look("#ffe08a", 15)))
        self._fill(2 * number + 1, (text or error or "Dịch câu này", look))
        if follow:
            self.go_to_end()

    def _fill(self, block: int, *parts):
        cursor = QTextCursor(self.document().findBlockByNumber(block))
        cursor.movePosition(QTextCursor.MoveOperation.EndOfBlock, QTextCursor.MoveMode.KeepAnchor)
        cursor.removeSelectedText()
        for text, look in parts:
            cursor.insertText(text, look)

    def _word_under(self, pos: QPointF):
        """(lời gốc, từ, vùng chọn đúng từ đó) dưới con chuột."""
        point = pos + QPointF(0, self.verticalScrollBar().value())
        block = self.cursorForPosition(pos.toPoint()).block()
        if block.blockNumber() % 2:
            return None
        sentence = self.sentences[block.blockNumber() // 2]
        before = len(sentence.time) + 2
        source = block.text()[before:]
        word = word_at(source, char_at(block.layout(), point - block.layout().position()) - before)
        if not word:
            return None
        cursor = QTextCursor(block)
        cursor.setPosition(block.position() + before + word.start)
        cursor.setPosition(cursor.position() + word.length, QTextCursor.MoveMode.KeepAnchor)
        return source, word, cursor

    def mouseMoveEvent(self, e):
        super().mouseMoveEvent(e)
        under = None if e.buttons() else self._word_under(e.position())
        mark = QTextEdit.ExtraSelection()
        if under:
            mark.cursor = under[2]
            mark.format.setFontUnderline(True)
        self.setExtraSelections([mark] if under else [])
        self.viewport().setCursor(Qt.CursorShape.PointingHandCursor if under or self.anchorAt(e.position().toPoint())
                                  else Qt.CursorShape.IBeamCursor)

    def mouseReleaseEvent(self, e):
        super().mouseReleaseEvent(e)
        under = self._word_under(e.position())
        if under and e.button() == Qt.MouseButton.LeftButton and not self.textCursor().hasSelection():
            self.picked.emit(under[0], under[1], e.globalPosition().toPoint())


class HistoryPanel(Card):
    WIDTH = 420

    def __init__(self, sentences, height: int):
        super().__init__()
        self.setWindowFlag(Qt.WindowType.WindowDoesNotAcceptFocus, False)  # để chọn chữ rồi ⌘C được
        title = QLabel("Các câu đã qua")
        title.setStyleSheet("color: #f1f1f1; font-size: 14px; font-weight: 600;")
        hint = QLabel("Bấm vào một từ để xem nghĩa")
        hint.setStyleSheet("color: #aaaaaa; font-size: 12px;")
        self.view = SentenceView(sentences)
        self.view.setPlaceholderText("Chưa có câu nào. Câu nào dịch xong sẽ nằm ở đây.")
        self.view.setStyleSheet("QTextBrowser { background: transparent; color: #aaaaaa; font-size: 13px; }"
                                "QScrollBar { background: transparent; width: 10px; }"
                                "QScrollBar::handle { background: rgba(255, 255, 255, 0.35); border-radius: 3px;"
                                " min-height: 30px; margin: 2px; }"
                                "QScrollBar::add-line, QScrollBar::sub-line { height: 0; }"
                                "QScrollBar::add-page, QScrollBar::sub-page { background: transparent; }")
        top = QHBoxLayout()
        top.setContentsMargins(4, 0, 4, 0)
        top.setSpacing(10)
        top.addWidget(title)
        top.addWidget(hint, 1)
        top.addWidget(self.close_button)
        column = QVBoxLayout(self)
        column.setContentsMargins(12, 10, 8, 10)
        column.addLayout(top)
        column.addWidget(self.view, 1)
        self.setFixedSize(self.WIDTH, height)

    def showEvent(self, event):
        super().showEvent(event)
        self.view.go_to_end()  # câu mới nhất nằm dưới cùng
