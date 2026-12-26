"""Dòng phụ đề tự vẽ: nền ôm sát từng dòng chữ và cạnh ký tự, giống phụ đề YouTube."""
from math import ceil

from PySide6.QtCore import QPoint, QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPen, QTextLayout, QTextLine, QTextOption
from PySide6.QtWidgets import QApplication, QSizePolicy, QWidget

from .words import word_at

_DARK, _LIGHT = "#101010", "#d0d0d0"
# Kiểu cạnh -> các lớp chữ vẽ lót bên dưới: (độ dời, màu), đơn vị là 1/16 cỡ chữ
EDGES = {
    "none": (),
    "shadow": ((1.8, _DARK),),
    "raised": ((1.8, _DARK), (1.2, _DARK), (0.6, _DARK)),
    "depressed": ((0.7, _LIGHT), (-0.7, _DARK)),
    "outline": (),  # không dời mà vẽ viền quanh nét chữ
}
OUTLINE = 1.4  # phần viền lộ ra ngoài nét chữ


def with_opacity(color: str, percent: float) -> QColor:
    c = QColor(color)
    c.setAlphaF(max(0.0, min(1.0, percent / 100)))
    return c


def caption_font(settings, scale: float = 1, weight=QFont.Weight.DemiBold) -> QFont:
    font = QFont(settings.font_family) if settings.font_family else QFont()
    font.setPixelSize(max(10, round(settings.font_size * scale)))
    font.setWeight(weight)
    return font


def char_at(layout: QTextLayout, point: QPointF) -> int:
    """Vị trí của chữ nằm dưới điểm này, -1 nếu là chỗ trống. Qt đếm theo UTF-16."""
    for n in range(layout.lineCount()):
        line = layout.lineAt(n)
        if line.naturalTextRect().contains(point):
            return line.xToCursor(point.x(), QTextLine.CursorPosition.CursorOnCharacter)
    return -1


class CaptionLabel(QWidget):
    """Thay cho QLabel vì QLabel không vẽ được nền theo từng dòng và cạnh ký tự."""

    FADED = 0.6  # câu cũ hiện mờ bớt trong lúc chờ câu mới
    align = Qt.AlignmentFlag.AlignHCenter

    def __init__(self, text: str = ""):
        super().__init__()
        policy = QSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)
        policy.setHeightForWidth(True)
        self.setSizePolicy(policy)
        self._text, self._font, self.faded = text, QFont(), False
        self.color, self.back, self.edge = QColor("white"), QColor(0, 0, 0, 0), "none"

    def text(self) -> str:
        return self._text

    def setText(self, text: str):
        if text != self._text:
            self._text = text
            self._changed()

    def set_look(self, font: QFont, color: QColor, back: QColor, edge: str):
        self._font, self.color, self.back, self.edge = font, color, back, edge
        self._changed()

    def set_faded(self, faded: bool):
        self.faded = faded
        self.update()

    def _changed(self):
        self.updateGeometry()
        self.update()

    def _pad(self) -> int:
        """Lề hai bên chữ."""
        return ceil(self._font.pixelSize() / 4)

    def _reach(self) -> int:
        """Chỗ chừa trên và dưới để cạnh ký tự không bị cắt."""
        far = OUTLINE if self.edge == "outline" else max((abs(d) for d, _ in EDGES[self.edge]), default=0)
        return ceil(far * self._font.pixelSize() / 16)

    def _lay_out(self, width: int, formats=()):
        layout = QTextLayout(self._text.replace("\n", "\u2028"), self._font)
        option = QTextOption(self.align)
        option.setWrapMode(QTextOption.WrapMode.WrapAtWordBoundaryOrAnywhere)
        layout.setTextOption(option)
        layout.setFormats(list(formats))
        pad, y = self._pad(), self._reach()
        layout.beginLayout()
        while (line := layout.createLine()).isValid():
            line.setLineWidth(max(1, width - 2 * pad))
            line.setPosition(QPointF(pad, y))
            y += ceil(line.height())
        layout.endLayout()
        return layout, y + self._reach()

    def _marks(self) -> tuple:
        """Định dạng riêng cho vài chữ trong câu."""
        return ()

    def heightForWidth(self, width: int) -> int:
        return self._lay_out(width)[1] if self._text else 0

    def paintEvent(self, _):
        if not self._text:
            return
        layout, _ = self._lay_out(self.width(), self._marks())
        p = QPainter(self)
        if self.back.alpha():
            for n in range(layout.lineCount()):
                line, pad = layout.lineAt(n), self._pad()
                if line.naturalTextWidth():
                    box = line.naturalTextRect()
                    p.fillRect(QRectF(box.x() - pad, line.y(), box.width() + 2 * pad, ceil(line.height())), self.back)
        p.setOpacity(self.color.alphaF() * (self.FADED if self.faded else 1))
        unit = self._font.pixelSize() / 16
        if self.edge == "outline":
            stroke = QTextLayout.FormatRange()
            stroke.start, stroke.length = 0, len(layout.text().encode("utf-16-le")) // 2  # Qt đếm theo UTF-16
            stroke.format.setTextOutline(QPen(QColor(_DARK), 2 * OUTLINE * unit, Qt.PenStyle.SolidLine,
                                              Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
            # Đặt vào chính bố cục: đưa qua draw() thì Qt cắt viền theo khung từng dòng
            self._lay_out(self.width(), [stroke])[0].draw(p, QPointF(0, 0))
        for shift, color in EDGES[self.edge]:
            p.setPen(QColor(color))
            layout.draw(p, QPointF(shift * unit, shift * unit))
        p.setPen(QColor(self.color.name()))
        layout.draw(p, QPointF(0, 0))


class WordLabel(CaptionLabel):
    """Dòng lời gốc: rê chuột thì gạch chân từ bên dưới, bấm thì báo từ đó. Kéo thì vẫn dời cả khung."""

    picked = Signal(str, object, QPoint)  # câu, từ được bấm, chỗ bấm trên màn hình
    pointed = Signal()  # chuột đang di chuyển trên một từ
    left = Signal()     # chuột đã rời khỏi dòng

    def __init__(self):
        super().__init__()
        self.setMouseTracking(True)
        self._word = self._pressed = self._mouse = None

    def _changed(self):
        self._point_at(None)
        super()._changed()

    def _point_at(self, word):
        if word != self._word:
            self._word = word
            self.setCursor(Qt.CursorShape.PointingHandCursor if word else Qt.CursorShape.ArrowCursor)
            self.update()

    def _marks(self) -> tuple:
        if not self._word:
            return ()
        mark = QTextLayout.FormatRange()
        mark.start, mark.length = self._word.start, self._word.length
        mark.format.setFontUnderline(True)
        return (mark,)

    def _word_under(self, e):
        return word_at(self._text, char_at(self._lay_out(self.width())[0], e.position()))

    # Không nhận sự kiện (ignore) để khung bên ngoài vẫn kéo đi được.

    def mousePressEvent(self, e):
        # Câu có thể đổi trong lúc bấm, nên nhớ từ ngay khi nhấn xuống.
        word = self._word_under(e) if e.button() == Qt.MouseButton.LeftButton else None
        self._pressed = word and (self._text, word, e.globalPosition())
        e.ignore()

    def mouseMoveEvent(self, e):
        if not e.buttons():
            self._point_at(self._word_under(e))
            moved, self._mouse = e.globalPosition() != self._mouse, e.globalPosition()
            if self._word and moved:  # khung đổi chỗ dưới con chuột đứng yên thì không tính
                self.pointed.emit()
        e.ignore()

    def mouseReleaseEvent(self, e):
        pressed, self._pressed = self._pressed, None
        if pressed:
            text, word, at = pressed
            if (e.globalPosition() - at).manhattanLength() < QApplication.startDragDistance():
                self.picked.emit(text, word, at.toPoint())
        e.ignore()

    def leaveEvent(self, e):
        self._point_at(None)
        self.left.emit()
        super().leaveEvent(e)
