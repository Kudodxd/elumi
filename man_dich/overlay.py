"""Các cửa sổ nổi: chọn vùng, khung phụ đề dịch, bản dịch đè lên chữ gốc."""
from PySide6.QtCore import QElapsedTimer, QPoint, QRect, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QFontMetricsF, QGuiApplication, QPainter, QPen
from PySide6.QtWidgets import QHBoxLayout, QLabel, QToolButton, QVBoxLayout, QWidget

from .caption import CaptionLabel, WordLabel, caption_font, with_opacity
from .macos import activate_app, float_everywhere
from .words import Word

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


class Draggable(_Floating):
    """Cửa sổ nổi kéo đi được."""

    def __init__(self):
        super().__init__()
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self._moved = False
        self._drag = None

    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            self._drag = e.globalPosition().toPoint() - self.pos()

    def mouseMoveEvent(self, e):
        if self._drag is not None:
            self._moved = True
            self.move(e.globalPosition().toPoint() - self._drag)

    def mouseReleaseEvent(self, _):
        self._drag = None


class Card(Draggable):
    """Bảng nổi nền tối, dùng cho thẻ nghĩa của từ và các câu đã qua."""

    closed = Signal()

    def __init__(self):
        super().__init__()
        self.close_button = QToolButton()
        self.close_button.setText("✕")
        self.close_button.setToolTip("Đóng")
        self.close_button.setStyleSheet("color: #f1f1f1; border: none; font-size: 13px;")
        self.close_button.clicked.connect(self.closed)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(QPen(QColor(255, 255, 255, 40), 1))
        p.setBrush(QColor(12, 12, 16, 245))
        p.drawRoundedRect(QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5), 12, 12)


class WordCard(Card):
    """Thẻ nhỏ cạnh từ vừa bấm: từ, cách đọc và nghĩa của nó trong câu."""

    WIDTH = 300

    def __init__(self, word: Word, avoid: QRect, screen: QRect):
        super().__init__()
        self._avoid, self._screen = avoid, screen
        self.word, self.reading, self.meaning = QLabel(word.text), QLabel(word.reading), QLabel("Đang tra…")
        self.usual = QLabel()  # nghĩa thường gặp, khi khác nghĩa trong câu
        for label, style in ((self.word, "color: #ffe08a; font-size: 22px; font-weight: 600;"),
                             (self.reading, "color: #aaaaaa; font-size: 14px;"),
                             (self.meaning, "color: #f1f1f1; font-size: 16px;"),
                             (self.usual, "color: #aaaaaa; font-size: 13px;")):
            label.setTextFormat(Qt.TextFormat.PlainText)
            label.setWordWrap(True)
            label.setStyleSheet(style)
        self.reading.setVisible(bool(word.reading))
        self.usual.hide()
        top = QHBoxLayout()
        top.addWidget(self.word, 1)
        top.addWidget(self.close_button, 0, Qt.AlignmentFlag.AlignTop)
        column = QVBoxLayout(self)
        column.setContentsMargins(16, 10, 10, 14)
        column.setSpacing(4)
        column.addLayout(top)
        column.addWidget(self.reading)
        column.addWidget(self.meaning)
        column.addWidget(self.usual)
        self._relayout()

    def show_meaning(self, meanings: list[str]):
        self.meaning.setText(meanings[0])
        self.usual.setText("Khi đứng riêng: " + " / ".join(meanings[1:]))
        self.usual.setVisible(len(meanings) > 1)
        self._relayout()

    def _relayout(self):
        self.layout().activate()
        self.setFixedSize(self.WIDTH, self.layout().heightForWidth(self.WIDTH))
        if not self._moved:
            self.move(place_beside(self._avoid, self.size(), self._screen))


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


class SubtitleOverlay(Draggable):
    """Khung hiện bản dịch cạnh vùng phụ đề. Kéo để dời chỗ."""

    closed = Signal()
    pause_toggled = Signal()
    options_clicked = Signal()
    history_clicked = Signal()
    word_clicked = Signal(str, object, QPoint)  # lời gốc, từ được bấm, chỗ bấm trên màn hình
    SAMPLE = "Phụ đề sẽ trông như thế này"

    def __init__(self, region: QRect, settings):
        super().__init__()
        self.region, self.settings = region, settings
        self._sampling = False  # đang mở bảng tùy chọn: khung trống thì hiện câu mẫu
        self._source_gone = False
        self._shown_for = QElapsedTimer()
        self._hide_timer = QTimer(self)
        self._hide_timer.setSingleShot(True)
        self._hide_timer.timeout.connect(self._clear)

        self.label = CaptionLabel("Đang chờ phụ đề…")
        self.note = QLabel()
        self.note.setWordWrap(True)
        self.note.setTextFormat(Qt.TextFormat.PlainText)
        self.note.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.note.hide()
        self.options_button, self.pause_button, self.close_button = QToolButton(), QToolButton(), QToolButton()
        self.history_button = QToolButton()
        self.history_button.setText("☰")
        self.history_button.setToolTip("Các câu đã qua")
        self.history_button.clicked.connect(self.history_clicked)
        self.options_button.setText("⚙\ufe0e")  # \ufe0e: vẽ như chữ, không thành hình màu
        self.options_button.setStyleSheet("font-size: 18px;")  # bánh răng của macOS nhỏ hơn hai dấu kia
        self.options_button.setToolTip("Tùy chọn phụ đề")
        self.options_button.clicked.connect(self.options_clicked)
        self.pause_button.clicked.connect(self.pause_toggled)
        self.set_paused(False)
        self.close_button.setText("✕")
        self.close_button.setToolTip("Dừng dịch")
        self.close_button.clicked.connect(self.closed)

        self.texts = texts = QVBoxLayout()
        texts.setSpacing(4)
        texts.addWidget(self.label)
        texts.addWidget(self.note)
        row = QHBoxLayout(self)
        row.setContentsMargins(14, 10, 8, 10)
        row.setSpacing(4)
        row.addLayout(texts, 1)
        for button in (self.history_button, self.options_button, self.pause_button, self.close_button):
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.setFixedSize(24, 22)
            row.addWidget(button, 0, Qt.AlignmentFlag.AlignTop)
        # Nút và dòng nhắc có nền tối riêng để vẫn thấy khi khung trong suốt hoặc sáng màu.
        self.setStyleSheet(
            "QToolButton { color: #d6d6de; background: rgba(8, 8, 8, 0.6); border: none; border-radius: 5px;"
            " font-size: 13px; padding: 0; }"
            "QToolButton:hover { color: white; }")
        self.note.setStyleSheet("color: #ffd54a; background: rgba(8, 8, 8, 0.6); border-radius: 5px;"
                                " font-size: 13px; padding: 1px 6px;")
        self.apply_look()

    def apply_look(self):
        """Vẽ lại theo phông, cỡ, màu, độ mờ và cạnh ký tự trong cài đặt."""
        s = self.settings
        self.label.set_look(caption_font(s), with_opacity(s.text_color, s.text_opacity),
                            with_opacity(s.back_color, s.back_opacity), s.edge)
        self.update()
        self._relayout()

    def show_sample(self, on: bool):
        """Trong lúc chỉnh kiểu chữ, khung luôn có chữ để thấy ngay thay đổi."""
        self._sampling = on
        if on and not self.label.text():
            self._fill_sample()
        elif not on and self.label.text() == self.SAMPLE:
            self._clear()

    def _fill_sample(self):
        self.label.setText(self.SAMPLE)
        self._relayout()

    def keep_clear(self) -> QRect:
        """Phần màn hình mà bảng tùy chọn không nên che."""
        return self.geometry().united(self.region)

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
        if self._sampling:
            self._fill_sample()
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
        color = with_opacity(self.settings.window_color, self.settings.window_opacity)
        color.setAlpha(max(1, color.alpha()))  # gần trong suốt nhưng vẫn nhận chuột
        p.setBrush(color)
        p.drawRoundedRect(self.rect(), 12, 12)


class SpeechOverlay(SubtitleOverlay):
    """Lời gốc và bản dịch của giọng nói, nằm gần đáy màn hình, dài ra thì cao lên."""

    BOTTOM = 0.07  # khoảng cách tới đáy, tính theo chiều cao màn hình
    HOLD = 2500  # chuột vừa di trên dòng lời gốc: giữ yên câu chừng này ms để kịp bấm
    SAMPLE_SOURCE = "字幕はこのように表示されます"

    def __init__(self, screen: QRect, settings):
        self._number = 0       # câu đang hiện lời gốc
        self._waiting = []     # những thay đổi đến trong lúc giữ yên câu
        self.source = WordLabel()
        self.source.hide()
        super().__init__(screen, settings)
        self._hold_timer = QTimer(self)
        self._hold_timer.setSingleShot(True)
        self._hold_timer.timeout.connect(self._release)
        self.source.pointed.connect(lambda: self._hold_timer.start(self.HOLD))
        self.source.left.connect(self._release)
        self.source.picked.connect(self.word_clicked)
        self.texts.insertWidget(0, self.source)
        self.label.setText("Đang mở model nghe…")
        self._relayout()

    def apply_look(self):
        s = self.settings
        self.source.set_look(caption_font(s, 0.7, QFont.Weight.Normal), with_opacity(s.source_color, s.text_opacity),
                             with_opacity(s.back_color, s.back_opacity), s.edge)
        super().apply_look()

    def show_sample(self, on: bool):
        if not on and self.source.text() == self.SAMPLE_SOURCE:
            self.source.hide()
            self._relayout()
        super().show_sample(on)

    def _fill_sample(self):
        if self.settings.speech_show == "both":
            self.source.setText(self.SAMPLE_SOURCE)
            self.source.show()
        self.label.set_faded(False)
        super()._fill_sample()

    def keep_clear(self) -> QRect:
        return self.geometry()

    def be_sample(self):
        """Khung mẫu để xem kiểu chữ khi chưa dịch gì: chỉ có câu mẫu và nút đóng."""
        self.history_button.hide()
        self.options_button.hide()
        self.pause_button.hide()
        self.close_button.setToolTip("Đóng")
        self.label.setText("")

    def show_listening(self):
        if not self._number:
            self.label.setText("Đang nghe…")
            self._relayout()

    def _held(self, show, *args) -> bool:
        """Đang giữ yên câu thì để dành thay đổi này."""
        if self._hold_timer.isActive():
            self._waiting.append((show, args))
        return self._hold_timer.isActive()

    def _release(self):
        self._hold_timer.stop()
        waiting, self._waiting = self._waiting, []
        for show, args in waiting:
            show(*args)

    def show_source(self, number: int, text: str, final: bool):
        if self._held(self.show_source, number, text, final) or number < self._number:
            return
        if number > self._number and text:
            self.label.set_faded(True)  # bản dịch đang hiện là của câu trước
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
        if self._held(self.show_speech, number, text, final) or number < self._number and not final:
            return
        if number > self._number:  # câu này không có dòng lời gốc: đừng để lại lời của câu trước
            self._number = number
            self.source.hide()
        self.label.set_faded(number != self._number)
        self.show_translation(text)
        if final and number == self._number:
            self._leave_soon(text)

    def _leave_soon(self, text: str):
        """Không ai nói gì thêm thì tắt sau khi đủ thời gian đọc."""
        self._hide_timer.start(self.reading_time(text) + 2000)

    def _clear(self):
        if self._hold_timer.isActive():
            self._hide_timer.start(self.HOLD)  # đang giữ yên câu: để lát nữa
            return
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
