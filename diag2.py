"""Rê và bấm chuột thật lên dòng lời gốc."""
import ctypes, sys, time
from pathlib import Path
sys.path[:0] = [str(Path(__file__).resolve().parent), str(Path(__file__).resolve().parent / "tests")]
from PySide6.QtCore import QObject, QEvent, QPoint
from PySide6.QtGui import QCursor
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication
from man_dich import words
from man_dich.config import Settings
from man_dich.overlay import SpeechOverlay
app = QApplication([])
u = ctypes.WinDLL("user32"); u.WindowFromPoint.restype = ctypes.c_void_p
class P(ctypes.Structure): _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]
u.WindowFromPoint.argtypes = [P]
def run(s):
    end = time.monotonic() + s
    while time.monotonic() < end: app.processEvents(); time.sleep(0.01)
class See(QObject):
    def eventFilter(self, o, e):
        if e.type() in (QEvent.Type.MouseMove, QEvent.Type.Enter, QEvent.Type.Leave, QEvent.Type.MouseButtonPress, QEvent.Type.MouseButtonRelease):
            print("  sự kiện", type(o).__name__, e.type().name, flush=True)
        return False
see = See(); app.installEventFilter(see)
SpeechOverlay.HOLD = 3000
o = SpeechOverlay(app.primaryScreen().geometry(), Settings())
o.source.pointed.connect(lambda: print("  POINTED")); o.source.picked.connect(lambda *a: print("  PICKED", a[1]))
o.show(); o.show_source(1, "going to the library now", True); run(0.5)
print("màn hình", app.primaryScreen().geometry(), "khung", o.geometry(), "dòng", o.source.geometry(), "ẩn", o.source.isHidden(), flush=True)
at = o.source.mapToGlobal(QPoint(120, o.source.height() // 2))
def where(name): 
    p = P(); u.GetCursorPos(ctypes.byref(p)); print(name, "đích", at, "chuột", p.x, p.y, "cửa sổ dưới chuột là của mình:", u.WindowFromPoint(p) == int(o.winId()), "giữ:", o._hold_timer.isActive(), flush=True)
where("trước")
QTest.mouseMove(o.source, QPoint(120, o.source.height() // 2)); where("QTest.mouseMove"); run(0.5); where("sau 0,5 s")
QCursor.setPos(at + QPoint(10, 0)); run(0.5); where("QCursor.setPos")
u.SetCursorPos(at.x(), at.y()); run(0.3); u.mouse_event(1, 2, 0, 0, 0); run(0.5); where("mouse_event")
u.mouse_event(2, 0, 0, 0, 0); u.mouse_event(4, 0, 0, 0, 0); run(0.5); where("bấm")
