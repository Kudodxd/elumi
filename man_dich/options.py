"""Bảng tùy chọn phụ đề, xếp như bảng Tùy chọn của phụ đề YouTube. Chọn là áp dụng ngay."""
from functools import lru_cache

from PySide6.QtCore import QPoint, QRect, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QFontDatabase, QPainter, QPen, QRawFont
from PySide6.QtWidgets import QAbstractButton, QScrollArea, QToolButton, QVBoxLayout, QWidget

from . import config
from .config import Settings
from .overlay import GAP, Draggable

COLORS = (("#ffffff", "Trắng"), ("#ffff00", "Vàng"), ("#ffe08a", "Vàng nhạt"), ("#00ff00", "Lục"),
          ("#00ffff", "Lục lam"), ("#0000ff", "Lam"), ("#ff00ff", "Hồng tím"), ("#ff0000", "Đỏ"), ("#080808", "Đen"))
OPACITIES = tuple((n, f"{n}%") for n in (0, 25, 50, 75, 90, 100))
SIZES = tuple((round(Settings.font_size * n / 100), f"{n}%") for n in (50, 75, 100, 125, 150, 200, 300))
EDGES = (("none", "Không có"), ("shadow", "Bóng đổ"), ("raised", "Nổi"), ("depressed", "Chìm"), ("outline", "Đường viền"))
ROOM = 60  # chừa chỗ cho khung phụ đề cao lên khi tăng cỡ chữ
# Tên trong cài đặt, tên hiện ra, các lựa chọn (giá trị, tên)
OPTIONS = (
    ("font_family", "Họ phông chữ", None),  # danh sách phông lấy từ máy
    ("text_color", "Màu phông chữ", COLORS),
    ("source_color", "Màu dòng lời gốc", COLORS),
    ("font_size", "Cỡ chữ", SIZES),
    ("back_color", "Màu nền", COLORS),
    ("back_opacity", "Độ mờ của nền", OPACITIES),
    ("window_color", "Màu cửa sổ", COLORS),
    ("window_opacity", "Độ mờ của cửa sổ", OPACITIES),
    ("edge", "Kiểu cạnh ký tự", EDGES),
    ("text_opacity", "Độ mờ của phông chữ", OPACITIES[1:]),
)


LETTERS = "ăâđêôơưĂÂĐÊÔƠƯàảãáạằẳẵắặầẩẫấậèẻẽéẹềểễếệìỉĩíịòỏõóọồổỗốộờởỡớợùủũúụừửữứựỳỷỹýỵ"


@lru_cache(maxsize=1)
def fonts() -> tuple:
    """Các phông trên máy có đủ chữ tiếng Việt.

    Phải tự xem từng chữ: trên macOS, bộ lọc tiếng Việt của Qt để lọt cả phông biểu tượng."""
    def complete(name):
        raw = QRawFont.fromFont(QFont(name))
        return raw.isValid() and all(raw.supportsCharacter(ord(c)) for c in LETTERS)

    names = QFontDatabase.families(QFontDatabase.WritingSystem.Vietnamese)
    return (("", "Mặc định"),) + tuple(
        (n, n) for n in names if not n.startswith(".") and not QFontDatabase.isPrivateFamily(n) and complete(n))


def label_of(name: str, value, choices) -> str:
    """Tên của giá trị đang dùng, kể cả giá trị không có trong danh sách."""
    if name == "font_size":
        return f"{round(value / Settings.font_size * 100)}%"
    if name.endswith("opacity"):
        return f"{value}%"
    return dict(choices).get(value, str(value))


def place_panel(avoid: QRect, size: QSize, screen: QRect) -> QPoint:
    """Đặt bảng cạnh khung phụ đề; hai bên hết chỗ thì đặt lên trên hoặc xuống dưới."""
    w, h = size.width(), size.height()
    right, left = avoid.right() + 1 + GAP, avoid.left() - GAP - w
    top, bottom = screen.top(), screen.bottom() + 1 - h
    if right + w <= screen.right() + 1 or left >= screen.left():
        x = right if right + w <= screen.right() + 1 else left
        y = avoid.bottom() + 1 - h
    else:
        x = min(avoid.right() + 1, screen.right() + 1) - w
        above = avoid.top() - GAP - h
        y = max(top, above - ROOM) if above >= top else avoid.bottom() + 1 + GAP
    return QPoint(max(screen.left(), x), max(top, min(y, bottom)))


class Row(QAbstractButton):
    """Một dòng của bảng. Mục: tên, giá trị và mũi tên. Lựa chọn: dấu ✓ nếu đang dùng, rồi tới tên."""

    HEIGHT = 36

    def __init__(self, text: str, value: str = "", arrow: bool = False, checked: bool | None = None,
                 color: str = "", family: str = ""):
        super().__init__()
        self.setText(text)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover)
        self.setFixedHeight(self.HEIGHT)
        self.value, self.arrow, self.checked, self.color, self.family = value, arrow, checked, color, family

    def sizeHint(self) -> QSize:
        return QSize(200, self.HEIGHT)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        if self.underMouse():
            p.fillRect(self.rect(), QColor(255, 255, 255, 26))
        area = self.rect().adjusted(16, 0, -16, 0)
        left = Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
        right = Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        font = QFont()
        font.setPixelSize(14)
        p.setFont(font)
        p.setPen(QColor("#f1f1f1"))
        if self.checked:
            p.drawText(area, left, "✓")
        if self.checked is not None:
            area.setLeft(area.left() + 24)
        if self.arrow:
            p.drawText(area, right, "›")
            area.setRight(area.right() - 16)
        if self.color:  # chấm màu: trước tên của lựa chọn, sau giá trị của mục
            x = area.right() - 12 if self.arrow else area.left()
            p.save()
            p.setPen(QPen(QColor("#8a8a8a"), 1))
            p.setBrush(QColor(self.color))
            p.drawEllipse(QRectF(x, area.center().y() - 5, 12, 12))
            p.restore()
            area.adjust(0 if self.arrow else 22, 0, -20 if self.arrow else 0, 0)
        if self.family:
            font.setFamily(self.family)
            p.setFont(font)
        metrics, dots = p.fontMetrics(), Qt.TextElideMode.ElideRight
        p.drawText(area, left, metrics.elidedText(self.text(), dots, area.width()))
        if self.value:
            p.setPen(QColor("#aaaaaa"))
            room = area.width() - metrics.horizontalAdvance(self.text()) - 12
            p.drawText(area, right, metrics.elidedText(self.value, dots, room))


class OptionsPanel(Draggable):
    """Bảng nổi: trang đầu liệt kê các mục, bấm một mục thì mở trang lựa chọn của mục đó."""

    changed = Signal()
    closed = Signal()
    TITLE = "Tùy chọn phụ đề"
    WIDTH, HEADER = 270, 42

    def __init__(self, settings: Settings):
        super().__init__()
        self.settings = settings
        self.rows = {}  # trang đầu: tên mục -> dòng; trang lựa chọn: giá trị -> dòng
        self.back, self.close_button = QToolButton(self), QToolButton(self)
        self.back.clicked.connect(lambda: self.open_page(None))
        self.close_button.setText("✕")
        self.close_button.setToolTip("Đóng")
        self.close_button.clicked.connect(self.closed)
        self.scroll = QScrollArea(self)
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.scroll.viewport().setAutoFillBackground(False)
        self.setStyleSheet("QToolButton { color: #f1f1f1; border: none; font-size: 14px; font-weight: 600; padding: 0 6px; }"
                           "QScrollArea { background: transparent; }"
                           "QScrollBar { background: transparent; width: 10px; }"
                           "QScrollBar::handle { background: rgba(255, 255, 255, 0.35); border-radius: 3px;"
                           " min-height: 30px; margin: 2px; }"
                           "QScrollBar::add-line, QScrollBar::sub-line { height: 0; }"
                           "QScrollBar::add-page, QScrollBar::sub-page { background: transparent; }")
        self.resize(self.WIDTH, self.HEADER + Row.HEIGHT * (len(OPTIONS) + 1) + 9)
        self.back.move(0, 0)
        self.close_button.setGeometry(self.WIDTH - 42, 0, 34, self.HEADER)
        self.scroll.setGeometry(0, self.HEADER + 1, self.WIDTH, self.height() - self.HEADER - 9)
        self.open_page(None)

    def open_page(self, name: str | None):
        """None là trang đầu; còn lại là trang lựa chọn của một mục."""
        s, title, self.rows = self.settings, self.TITLE, {}
        if name is None:
            for key, text, choices in OPTIONS:
                value = getattr(s, key)
                row = Row(text, label_of(key, value, choices or fonts()), arrow=True,
                          color=value if key.endswith("color") else "")
                row.clicked.connect(lambda _=False, k=key: self.open_page(k))
                self.rows[key] = row
            reset = Row("Đặt lại")
            reset.clicked.connect(self._reset)
            self.rows["reset"] = reset
        else:
            title, choices = next((text, choices or fonts()) for key, text, choices in OPTIONS if key == name)
            for value, text in choices:
                row = Row(text, checked=value == getattr(s, name), color=value if name.endswith("color") else "",
                          family=value if name == "font_family" else "")
                row.clicked.connect(lambda _=False, v=value: self._choose(name, v))
                self.rows[value] = row
        self.back.setText(title if name is None else f"‹   {title}")
        self.back.setEnabled(name is not None)
        self.back.setFixedSize(self.back.sizeHint().width() + 8, self.HEADER)
        page = QWidget()
        page.setAutoFillBackground(False)
        column = QVBoxLayout(page)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(0)
        for row in self.rows.values():
            column.addWidget(row)
        column.addStretch(1)
        if old := self.scroll.takeWidget():
            old.deleteLater()  # dòng vừa bấm nằm trong trang cũ nên chưa xoá ngay được
        self.scroll.setWidget(page)
        page.setAutoFillBackground(False)
        current = next((r for r in self.rows.values() if r.checked), None)
        if current:
            column.activate()
            self.scroll.ensureWidgetVisible(current, 0, 3 * Row.HEIGHT)

    def _choose(self, name: str, value):
        setattr(self.settings, name, value)
        for v, row in self.rows.items():
            row.checked = v == value
            row.update()
        self.changed.emit()

    def _reset(self):
        for name in (*(key for key, _, _ in OPTIONS), *config.SIZES):
            setattr(self.settings, name, getattr(Settings, name))
        self.open_page(None)
        self.changed.emit()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(QPen(QColor(255, 255, 255, 40), 1))
        p.setBrush(QColor(12, 12, 16, 245))
        p.drawRoundedRect(QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5), 12, 12)
        p.fillRect(0, self.HEADER, self.width(), 1, QColor(255, 255, 255, 40))
