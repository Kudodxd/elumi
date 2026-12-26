"""Các cửa sổ nổi: chọn vùng, khung phụ đề dịch, bản dịch đè lên chữ gốc."""
from PySide6.QtCore import QElapsedTimer, QPoint, QRect, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QFontMetricsF, QGuiApplication, QPainter, QPen
from PySide6.QtWidgets import QHBoxLayout, QLabel, QToolButton, QVBoxLayout, QWidget

from .macos import activate_app, float_everywhere

FLOATING = (Qt.WindowType.Tool | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.NoDropShadowWindowHint)
GAP = 10


def place_beside(region: QRect, size, screen: QRect) -> QPoint:
    """Đặt khung dịch ngay dưới vùng phụ đề; hết chỗ thì đặt lên trên."""
    w, h = size.width(), size.height()
    x = region.center().x() - w // 2
    x = max(screen.left() + 4, min(x, screen.right() - w - 3))
    below, above = region.bottom() + 1 + GAP, region.top() - GAP - h
    if below + h <= screen.bottom() + 1:
        y = below
    elif above >= screen.top():
        y = above
    else:  # vùng chọn cao gần hết màn hình
        y = screen.bottom() + 1 - h - 4
    return QPoint(x, y)


class _Floating(QWidget):
    click_through = False

    def __init__(self):
        super().__init__(None, FLOATING)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_MacAlwaysShowToolWindow)
        if self.click_through:
            self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)

    def showEvent(self, event):
        super().showEvent(event)
        float_everywhere(self, self.click_through)


class RegionSelector(_Floating):
    """Phủ mờ một màn hình để người dùng kéo chọn vùng. Mỗi màn hình một cửa sổ."""

    selected = Signal(QRect)
    cancelled = Signal()
    MIN_SIZE = 12

    def __init__(self, screen, hint: str):
        super().__init__()
        self.hint = hint
        self.setGeometry(screen.geometry())
        self.setCursor(Qt.CursorShape.CrossCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self._start = self._end = None

    def begin(self):
        self.show()
        activate_app()
        self.raise_()
        self.activateWindow()
        self.setFocus()

    def _rect(self) -> QRect:
        if self._start is None:
            return QRect()
        x0, x1 = sorted((self._start.x(), self._end.x()))
        y0, y1 = sorted((self._start.y(), self._end.y()))
        return QRect(x0, y0, x1 - x0, y1 - y0)

    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            self._start = self._end = e.position().toPoint()
            self.update()
        else:
            self.cancelled.emit()

    def mouseMoveEvent(self, e):
        if self._start is not None:
            self._end = e.position().toPoint()
            self.update()

    def mouseReleaseEvent(self, e):
        if self._start is None:
            return
        self._end = e.position().toPoint()
        rect = self._rect().intersected(self.rect())
        self._start = self._end = None
        self.update()
        if rect.width() >= self.MIN_SIZE and rect.height() >= self.MIN_SIZE:
            self.selected.emit(rect.translated(self.geometry().topLeft()))

    def keyPressEvent(self, e):
        if e.key() == Qt.Key.Key_Escape:
            self.cancelled.emit()

    def paintEvent(self, _):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(0, 0, 0, 90))
        rect = self._rect()
        if not rect.isEmpty():
            p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Source)
            p.fillRect(rect, QColor(0, 0, 0, 1))  # gần trong suốt nhưng vẫn nhận chuột
            p.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceOver)
            p.setPen(QPen(QColor("#ffd54a"), 2))
            p.drawRect(rect)
            return
        font = p.font()
        font.setPixelSize(20)
        p.setFont(font)
        box = QFontMetricsF(font).boundingRect(self.hint).adjusted(-20, -12, 20, 12)
        box.moveCenter(QRectF(self.rect()).center())
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(20, 20, 24, 230))
        p.drawRoundedRect(box, 10, 10)
        p.setPen(QColor("white"))
        p.drawText(box, Qt.AlignmentFlag.AlignCenter, self.hint)


class RegionFrame(_Floating):
    """Viền mảnh quanh vùng đang theo dõi, chuột bấm xuyên qua."""

    click_through = True
    MARGIN = 4

    def __init__(self, region: QRect):
        super().__init__()
        m = self.MARGIN
        self.setGeometry(region.adjusted(-m, -m, m, m))

    def paintEvent(self, _):
        p = QPainter(self)
        p.setPen(QPen(QColor(255, 213, 74, 200), 2, Qt.PenStyle.DashLine))
        p.drawRect(self.rect().adjusted(1, 1, -1, -1))


class SubtitleOverlay(_Floating):
    """Khung hiện bản dịch cạnh vùng phụ đề. Kéo để dời chỗ."""

    closed = Signal()
    pause_toggled = Signal()

    def __init__(self, region: QRect, font_size: int):
        super().__init__()
        self.region = region
        self._moved = False
        self._drag = None
        self._source_gone = False
        self._shown_for = QElapsedTimer()
        self._hide_timer = QTimer(self)
        self._hide_timer.setSingleShot(True)
        self._hide_timer.timeout.connect(self._clear)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)

        self.label = QLabel("Đang chờ phụ đề…")
        self.label.setWordWrap(True)
        self.label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.label.setTextFormat(Qt.TextFormat.PlainText)
        self.note = QLabel()
        self.note.setWordWrap(True)
        self.note.setTextFormat(Qt.TextFormat.PlainText)
        self.note.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.note.hide()
        self.pause_button = QToolButton()
        self.pause_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.pause_button.clicked.connect(self.pause_toggled)
        self.set_paused(False)
        close = QToolButton()
        close.setText("✕")
        close.setToolTip("Dừng dịch")
        close.setCursor(Qt.CursorShape.PointingHandCursor)
        close.clicked.connect(self.closed)

        self.texts = texts = QVBoxLayout()
        texts.setSpacing(4)
        texts.addWidget(self.label)
        texts.addWidget(self.note)
        row = QHBoxLayout(self)
        row.setContentsMargins(18, 10, 8, 10)
        row.addLayout(texts, 1)
        row.addWidget(self.pause_button, 0, Qt.AlignmentFlag.AlignTop)
        row.addWidget(close, 0, Qt.AlignmentFlag.AlignTop)
        self.setStyleSheet(
            f"QLabel {{ color: white; font-size: {font_size}px; font-weight: 600; }}"
            "QToolButton { color: #c8c8d0; border: none; font-size: 14px; padding: 2px 6px; }"
            "QToolButton:hover { color: white; }"
        )
        self.note.setStyleSheet("color: #ffd54a; font-size: 13px; font-weight: 400;")
        self._relayout()

    @staticmethod
    def reading_time(text: str) -> int:
        """Thời gian tối thiểu (ms) để kịp đọc một câu."""
        return max(1200, min(3500, len(text) * 55))

    def set_paused(self, paused: bool):
        self.paused = paused
        self.pause_button.setText("▶" if paused else "❙❙")
        self.pause_button.setToolTip("Dịch tiếp" if paused else "Tạm dừng")

    def show_paused(self, paused: bool):
        self.set_paused(paused)
        if paused:
            self._hide_timer.stop()
            self.show_note("Đang tạm dừng")
        else:
            self.note.hide()
            self._relayout()

    def source_changed(self):
        self._source_gone = False

    def show_translation(self, text: str):
        self._hide_timer.stop()
        if not self.paused:
            self.note.hide()
        self.label.setText(text)
        self._relayout()
        self._shown_for.start()
        if self._source_gone:  # bản dịch đến sau khi phụ đề gốc đã tắt
            self._hide_timer.start(self.reading_time(text))

    def show_untranslated(self, source: str, reason: str):
        """Chưa dịch được thì vẫn hiện câu gốc đã đọc, kèm lý do."""
        self.show_translation(source)
        self.show_note(reason)

    def source_cleared(self):
        """Phụ đề gốc đã tắt: giữ bản dịch thêm cho đủ thời gian đọc rồi mới xoá."""
        self._source_gone = True
        shown = self._shown_for.elapsed() if self._shown_for.isValid() else 0
        self._hide_timer.start(max(0, self.reading_time(self.label.text()) - shown))

    def _clear(self):
        self.label.setText("")
        self.note.hide()
        self._relayout()

    def show_note(self, message: str):
        self.note.setText(message)
        self.note.show()
        self._relayout()

    def _screen(self) -> QRect:
        screen = QGuiApplication.screenAt(self.region.center()) or QGuiApplication.primaryScreen()
        return screen.geometry()

    def _relayout(self):
        screen = self._screen()
        width = min(max(self.region.width(), 360), screen.width() - 8)
        self.setFixedWidth(width)
        self.layout().activate()
        height = max(self.layout().heightForWidth(width), self.layout().minimumSize().height())
        self.setFixedHeight(height)
        if not self._moved:
            self.move(place_beside(self.region, self.size(), screen))

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(16, 16, 20, 225))
        p.drawRoundedRect(self.rect(), 12, 12)

    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            self._drag = e.globalPosition().toPoint() - self.pos()

    def mouseMoveEvent(self, e):
        if self._drag is not None:
            self._moved = True
            self.move(e.globalPosition().toPoint() - self._drag)

    def mouseReleaseEvent(self, _):
        self._drag = None


class SpeechOverlay(SubtitleOverlay):
    """Lời gốc và bản dịch của giọng nói, nằm gần đáy màn hình, dài ra thì cao lên."""

    BOTTOM = 0.07  # khoảng cách tới đáy, tính theo chiều cao màn hình
    CURRENT, OLD = "color: white;", "color: #9a9aa6;"

    def __init__(self, screen: QRect, font_size: int):
        super().__init__(screen, font_size)
        self._number = 0       # câu đang hiện lời gốc
        self.source = QLabel()
        self.source.setWordWrap(True)
        self.source.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.source.setTextFormat(Qt.TextFormat.PlainText)
        self.source.setStyleSheet(f"color: #ffe08a; font-size: {max(13, round(font_size * 0.7))}px; font-weight: 400;")
        self.source.hide()
        self.texts.insertWidget(0, self.source)
        self.label.setText("Đang mở model nghe…")
        self._relayout()

    def show_listening(self):
        if not self._number:
            self.label.setText("Đang nghe…")
            self._relayout()

    def show_source(self, number: int, text: str, final: bool):
        if number < self._number:
            return
        if number > self._number and text:
            self.label.setStyleSheet(self.OLD)  # bản dịch đang hiện là của câu trước
        if text:
            self._number = number
            self._hide_timer.stop()
        if text or number == self._number:  # chép lại lần cuối mà không có lời: chỉ là tiếng động
            self.source.setText(text)
            self.source.setVisible(bool(text))
            self._relayout()
        if final:
            self._leave_soon(text)

    def show_speech(self, number: int, text: str, final: bool):
        if number < self._number and not final:
            return
        if number > self._number:  # câu này không có dòng lời gốc: đừng để lại lời của câu trước
            self._number = number
            self.source.hide()
        self.label.setStyleSheet(self.CURRENT if number == self._number else self.OLD)
        self.show_translation(text)
        if final and number == self._number:
            self._leave_soon(text)

    def _leave_soon(self, text: str):
        """Không ai nói gì thêm thì tắt sau khi đủ thời gian đọc."""
        self._hide_timer.start(self.reading_time(text) + 2000)

    def _clear(self):
        self.source.hide()
        super()._clear()

    def _relayout(self):
        screen = self.region
        bottom = self.geometry().bottom() if self._moved else screen.bottom() - round(screen.height() * self.BOTTOM)
        width = min(max(round(screen.width() * 0.6), 480), 1100, screen.width() - 8)
        self.setFixedWidth(width)
        self.layout().activate()
        height = max(self.layout().heightForWidth(width), self.layout().minimumSize().height())
        self.setFixedHeight(height)
        self.move(self.x() if self._moved else screen.center().x() - width // 2, bottom + 1 - height)


def fit_font(text: str, width: float, height: float, line_height: float) -> QFont:
    """Cỡ chữ lớn nhất, không quá cỡ chữ gốc, để bản dịch nằm gọn trong khung."""
    font = QFont()
    size = max(9, round(line_height * 0.78))
    while True:
        font.setPixelSize(size)
        box = QFontMetricsF(font).boundingRect(
            QRectF(0, 0, width, 10000), int(Qt.TextFlag.TextWordWrap), text)
        if size <= 9 or (box.height() <= height and box.width() <= width):
            return font
        size -= 1


class InPlaceOverlay(_Floating):
    """Vẽ bản dịch đè lên đúng chỗ chữ gốc. Bấm chuột hoặc Esc để đóng."""

    closed = Signal()

    def __init__(self, region: QRect, items):
        super().__init__()
        self.items = items
        self.setGeometry(region)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip("Bấm để đóng bản dịch")
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.fillRect(self.rect(), QColor(0, 0, 0, 1))  # để bấm vào chỗ trống cũng đóng được
        for it in self.items:
            box = QRectF(it.x, it.y, it.w, it.h).adjusted(-3, -2, 3, 2)
            font = fit_font(it.text, box.width() - 4, box.height(), it.line_height)
            need = QFontMetricsF(font).boundingRect(
                QRectF(0, 0, box.width() - 4, 10000), int(Qt.TextFlag.TextWordWrap), it.text)
            if need.height() > box.height():
                box.setHeight(need.height() + 2)
            r, g, b = it.background
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(r, g, b))
            p.drawRoundedRect(box, 3, 3)
            p.setPen(QColor("black") if 0.299 * r + 0.587 * g + 0.114 * b > 140 else QColor("white"))
            p.setFont(font)
            p.drawText(box.adjusted(2, 0, -2, 0),
                       int(Qt.TextFlag.TextWordWrap | Qt.AlignmentFlag.AlignVCenter), it.text)

    def mousePressEvent(self, _):
        self.closed.emit()

    def keyPressEvent(self, e):
        if e.key() == Qt.Key.Key_Escape:
            self.closed.emit()
