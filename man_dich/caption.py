"""Dòng phụ đề tự vẽ: nền ôm sát từng dòng chữ và cạnh ký tự, giống phụ đề YouTube."""
from math import ceil

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QTextLayout, QTextOption
from PySide6.QtWidgets import QSizePolicy, QWidget

_DARK, _LIGHT = "#101010", "#d0d0d0"
# Kiểu cạnh -> các lớp chữ vẽ lót bên dưới: (dời ngang, dời dọc, màu), đơn vị là 1/16 cỡ chữ
EDGES = {
    "none": (),
    "shadow": ((1.8, 1.8, _DARK),),
    "raised": tuple((d, d, _DARK) for d in (1.8, 1.2, 0.6)),
    "depressed": ((0.7, 0.7, _LIGHT), (-0.7, -0.7, _DARK)),
    "outline": tuple((x, y, _DARK) for x in (-1.2, 0, 1.2) for y in (-1.2, 0, 1.2) if x or y),
}


def with_opacity(color: str, percent: float) -> QColor:
    c = QColor(color)
    c.setAlphaF(max(0.0, min(1.0, percent / 100)))
    return c


def caption_font(settings, scale: float = 1, weight=QFont.Weight.DemiBold) -> QFont:
    font = QFont(settings.font_family) if settings.font_family else QFont()
    font.setPixelSize(max(10, round(settings.font_size * scale)))
    font.setWeight(weight)
    return font


class CaptionLabel(QWidget):
    """Thay cho QLabel vì QLabel không vẽ được nền theo từng dòng và cạnh ký tự."""

    FADED = 0.6  # câu cũ hiện mờ bớt trong lúc chờ câu mới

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
        """Lề hai bên chữ, cũng là chỗ cho cạnh ký tự."""
        return ceil(self._font.pixelSize() / 4)

    def _lay_out(self, width: int):
        layout = QTextLayout(self._text.replace("\n", "\u2028"), self._font)
        option = QTextOption(Qt.AlignmentFlag.AlignHCenter)
        option.setWrapMode(QTextOption.WrapMode.WrapAtWordBoundaryOrAnywhere)
        layout.setTextOption(option)
        pad, y = self._pad(), 0
        layout.beginLayout()
        while (line := layout.createLine()).isValid():
            line.setLineWidth(max(1, width - 2 * pad))
            line.setPosition(QPointF(pad, y))
            y += ceil(line.height())
        layout.endLayout()
        return layout, y

    def heightForWidth(self, width: int) -> int:
        return self._lay_out(width)[1] if self._text else 0

    def paintEvent(self, _):
        if not self._text:
            return
        layout, _ = self._lay_out(self.width())
        p = QPainter(self)
        if self.back.alpha():
            for n in range(layout.lineCount()):
                line, pad = layout.lineAt(n), self._pad()
                if line.naturalTextWidth():
                    box = line.naturalTextRect()
                    p.fillRect(QRectF(box.x() - pad, line.y(), box.width() + 2 * pad, ceil(line.height())), self.back)
        p.setOpacity(self.color.alphaF() * (self.FADED if self.faded else 1))
        unit = self._font.pixelSize() / 16
        for dx, dy, color in EDGES[self.edge]:
            p.setPen(QColor(color))
            layout.draw(p, QPointF(dx * unit, dy * unit))
        p.setPen(QColor(self.color.name()))
        layout.draw(p, QPointF(0, 0))
