"""Vòng lặp dịch phụ đề và lượt dịch một vùng, chạy ngoài luồng giao diện."""
import threading
import time
from collections import deque
from dataclasses import dataclass

import cv2
import numpy as np
from PySide6.QtCore import QObject, Signal

from .capture import CaptureError, PermissionMissing, Rect
from .style import SubtitleStyle
from .textutil import Block, SubtitleTracker, group_blocks, lines_to_text, looks_complete
from .translators import TranslateError


def frame_signature(bgr: np.ndarray) -> np.ndarray:
    small = cv2.resize(bgr, (160, 40), interpolation=cv2.INTER_AREA)
    return cv2.cvtColor(small, cv2.COLOR_BGR2GRAY).astype(np.int16)


def frame_changed(a, b, threshold: int = 10) -> bool:
    return a is None or int(np.abs(a - b).max()) > threshold


def text_crops(bgr: np.ndarray, lines) -> list:
    """Ảnh nhỏ của từng dòng chữ vừa đọc, để biết chữ đổi mà chưa cần đọc lại."""
    crops = []
    for l in lines:
        x0, y0, x1, y1 = max(0, int(l.x0)), max(0, int(l.y0)), int(l.x1), int(l.y1)
        crop = bgr[y0:y1, x0:x1]
        if crop.shape[0] < 4 or crop.shape[1] < 4:
            continue
        size = max(8, round(crop.shape[1] * 24 / crop.shape[0])), 24
        small = cv2.cvtColor(cv2.resize(crop, size, interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2GRAY)
        crops.append(small.astype(np.float32) - small.mean())
    return crops


def text_changed(old: list, new: list, alike: float = 0.7) -> bool:
    """Chữ có viền nên nổi hơn nền: nền chạy phía sau thì hai ảnh vẫn khớp, chữ đổi thì không."""
    return any(float((a * b).sum()) < alike * float(np.sqrt((a * a).sum() * (b * b).sum()) + 1e-6)
               for a, b in zip(old, new))


class LiveSession(QObject):
    """Một luồng đọc chữ, vài luồng dịch: mạng chậm không làm lỡ phụ đề.

    Google thường mất 0,5–2,5 giây cho một câu mới, có khi lâu hơn thời gian
    phụ đề đứng trên màn hình. Vì vậy các câu được dịch song song, và bản dịch
    đến muộn vẫn được hiện, trừ khi đã hiện bản dịch của câu mới hơn. Model trên
    máy chỉ làm được một câu mỗi lúc: chỉ câu mới nhất được chờ, câu cũ hơn bị bỏ,
    nên dịch chậm cũng không tụt lại ngày càng xa.
    """

    changed = Signal()              # phụ đề vừa sang câu mới, bản dịch chưa có
    translated = Signal(str, str)   # câu gốc, bản dịch
    untranslated = Signal(str, str) # câu gốc, lý do chưa dịch được
    noted = Signal(str, str)        # câu gốc, bản dịch (rỗng khi mới đọc): cho phần xem lại, không bỏ câu nào
    cleared = Signal()              # phụ đề gốc đã biến mất
    failed = Signal(str, bool)      # thông báo, có phải dừng hẳn không

    WORKERS = 3
    SURE_SCORE = 0.95              # câu trọn vẹn đọc chắc từ mức này thì nhận ngay
    FAST_INTERVAL = 0.12           # đang chờ xác nhận câu mới
    # Chữ đứng yên đã lâu chừng này giây thì đọc lại thưa ra. Vẫn nhìn vùng chữ đều
    # đặn (rẻ hơn đọc nhiều), thấy chữ đổi là đọc ngay nên câu mới không bị chậm.
    SLOWER = ((10.0, 0.6), (1.5, 0.4))
    SLOWER_EMPTY = ((10.0, 0.4),)  # vùng trống thì không có gì để nhìn, chỉ thưa ra chút ít

    def __init__(self, capturer, ocr, translator, region: Rect, target: str, interval: float = 0.25):
        super().__init__()
        self.capturer, self.ocr, self.translator = capturer, ocr, translator
        self.region, self.target, self.interval = region, target, interval
        self._stop = threading.Event()
        self._paused = threading.Event()
        self._cond = threading.Condition()
        self._queue: deque[tuple[int, str, tuple]] = deque()
        self._seq = self._shown = self._busy = 0
        self._history: deque[str] = deque(maxlen=3)
        self._reader = threading.Thread(target=self._read_loop, name="doc-phu-de", daemon=True)
        self._workers = [
            threading.Thread(target=self._translate_loop, name=f"dich-phu-de-{i}", daemon=True)
            for i in range(self.WORKERS)
        ]

    def start(self):
        self._reader.start()
        self.start_workers()

    def start_workers(self):
        for t in self._workers:
            t.start()

    def stop(self, timeout: float = 0.0):
        self._stop.set()
        with self._cond:
            self._cond.notify_all()
        for t in (self._reader, *self._workers):
            if timeout and t.is_alive():
                t.join(timeout)

    @property
    def paused(self) -> bool:
        return self._paused.is_set()

    def use(self, translator, target: str):
        """Đổi bộ dịch hoặc ngôn ngữ ngay giữa chừng, từ câu kế tiếp."""
        with self._cond:
            self.translator, self.target = translator, target
            self._cond.notify_all()

    def pause(self):
        """Ngừng chụp và đọc, giữ nguyên vùng đã chọn."""
        self._paused.set()

    def resume(self):
        self._emit(self.cleared)  # câu cũ có thể đã tắt trong lúc dừng; còn thì sẽ hiện lại ngay
        self._paused.clear()

    def _pace(self, quiet: float, empty: bool) -> float:
        steps = self.SLOWER_EMPTY if empty else self.SLOWER
        return next((wait for after, wait in steps if quiet >= after), self.interval)

    def _read_loop(self):
        tracker, last_sig, text, sure = SubtitleTracker(), None, "", False
        region, style, lines, crops = self.region, SubtitleStyle(), [], []
        quiet_since, last_read = time.monotonic(), 0.0
        while not self._stop.is_set():
            paused, resized = self._paused.is_set(), region != self.region
            if paused or resized:
                # Lúc chạy tiếp hoặc đổi vùng thì đọc lại từ đầu, câu cũ đã có trong bộ nhớ đệm.
                tracker, last_sig, text, sure = SubtitleTracker(), None, "", False
                lines, crops, last_read = [], [], 0.0
                quiet_since = time.monotonic()
                if resized:  # chỗ phụ đề hay hiện đã học được là tính theo vùng cũ
                    region, style = self.region, SubtitleStyle()
                if paused:
                    self._stop.wait(0.1)
                    continue
                self._emit(self.cleared)  # câu cũ có thể nằm ngoài vùng mới; còn thì sẽ hiện lại ngay
            started = time.monotonic()
            pace = self._pace(started - quiet_since, not lines)
            pause = min(pace, self.interval) if lines else pace
            try:
                frame = self.capturer.grab(region)
                sig = frame_signature(frame)
                if frame_changed(last_sig, sig):
                    waiting = tracker.settling or started - last_read >= pace - 0.02
                    if not waiting and not text_changed(crops, text_crops(frame, lines)):
                        self._stop.wait(max(0.02, pause - (time.monotonic() - started)))
                        continue
                    lines, last_sig, last_read = self.ocr.read(frame, style), sig, started
                    crops = text_crops(frame, lines)
                    text = lines_to_text(lines)
                    sure = looks_complete(text) and min(l.score for l in lines) >= self.SURE_SCORE
                event = tracker.feed(text, sure)
                if event is not None:
                    if event:
                        style.learn()
                    self._submit(event)
                    pause = self.interval
                if tracker.settling:
                    pause = self.FAST_INTERVAL
                if event is not None or tracker.settling:
                    quiet_since = started
            except PermissionMissing as e:
                self._emit(self.failed, str(e), True)
                return
            except CaptureError as e:
                self._emit(self.failed, str(e), False)
                pause = 1.0
            except Exception as e:
                self._emit(self.failed, f"Lỗi khi đọc chữ: {e}", False)
                pause = 1.0
            self._stop.wait(max(0.02, pause - (time.monotonic() - started)))

    def _parallel(self) -> int:
        return min(self.WORKERS, getattr(self.translator, "parallel", self.WORKERS))

    def _submit(self, text: str):
        if not text:
            self._emit(self.cleared)
            return
        self._emit(self.changed)
        self._emit(self.noted, text, "")
        with self._cond:
            self._seq += 1
            self._queue.append((self._seq, text, tuple(h for h in self._history if h != text)))
            while len(self._queue) > self._parallel():
                self._queue.popleft()
            if not self._history or self._history[-1] != text:
                self._history.append(text)
            self._cond.notify()

    def _translate_loop(self):
        while True:
            with self._cond:
                self._cond.wait_for(
                    lambda: self._stop.is_set() or self._queue and self._busy < self._parallel())
                if self._stop.is_set():
                    return
                seq, text, context = self._queue.popleft()
                translator, target = self.translator, self.target
                self._busy += 1
            try:
                result = translator.translate([text], target, context)[0]
                signal = self.translated
                self._emit(self.noted, text, result)
            except TranslateError as e:
                signal, result = self.untranslated, str(e)
            except Exception as e:
                signal, result = self.untranslated, f"Lỗi khi dịch: {e}"
            with self._cond:
                self._busy -= 1
                self._cond.notify()
                if seq > self._shown:
                    self._shown = seq
                    self._emit(signal, text, result)

    def _emit(self, signal, *args):
        if not self._stop.is_set():
            signal.emit(*args)


@dataclass
class PlacedText:
    """Bản dịch kèm vị trí, tính bằng điểm và tương đối với góc vùng đã chọn."""
    text: str
    x: float
    y: float
    w: float
    h: float
    line_height: float
    background: tuple[int, int, int]


def background_color(bgr: np.ndarray, b: Block) -> tuple[int, int, int]:
    """Màu nền quanh đoạn chữ, lấy trung vị của viền khung."""
    y0, y1 = max(0, int(b.y0) - 2), min(bgr.shape[0], int(b.y1) + 3)
    x0, x1 = max(0, int(b.x0) - 2), min(bgr.shape[1], int(b.x1) + 3)
    area = bgr[y0:y1, x0:x1]
    edge = np.concatenate([area[0], area[-1], area[:, 0], area[:, -1]])
    blue, green, red = np.median(edge, axis=0)
    return int(red), int(green), int(blue)


def translate_region(capturer, ocr, translator, region: Rect, target: str) -> list[PlacedText]:
    frame = capturer.grab(region)
    blocks = group_blocks(ocr.read(frame))
    if not blocks:
        return []
    texts = translator.translate([b.text for b in blocks], target)
    sx, sy = frame.shape[1] / region.w, frame.shape[0] / region.h
    return [
        PlacedText(t, b.x0 / sx, b.y0 / sy, (b.x1 - b.x0) / sx, (b.y1 - b.y0) / sy,
                   b.line_height / sy, background_color(frame, b))
        for t, b in zip(texts, blocks, strict=True)
    ]


class RegionJob(QObject):
    """Dịch một vùng đúng một lần."""

    done = Signal(list)
    failed = Signal(str, bool)  # thông báo, có phải lỗi của bộ dịch không

    def __init__(self, capturer, ocr, translator, region: Rect, target: str):
        super().__init__()
        self._args = (capturer, ocr, translator, region, target)
        self._thread = threading.Thread(target=self._run, name="dich-vung", daemon=True)

    def start(self):
        self._thread.start()

    def _run(self):
        try:
            self.done.emit(translate_region(*self._args))
        except (CaptureError, TranslateError) as e:
            self.failed.emit(str(e), isinstance(e, TranslateError))
        except Exception as e:
            self.failed.emit(f"Lỗi khi dịch vùng: {e}", False)
