"""OCR chạy ngay trên máy bằng RapidOCR (model PP-OCRv6 đa ngôn ngữ)."""
import threading

import numpy as np

from .textutil import Line, v_overlap

LIVE_SIDE = 960      # dải phụ đề: chữ to, cần nhanh
SCREEN_SIDE = 1920   # một vùng màn hình: chữ nhỏ, cần nét


class OcrEngine:
    """Dò dòng chữ, nới khung sang hai bên rồi mới nhận dạng.

    Bộ dò hay cắt sát mép nên mất ký tự mảnh ở đầu dòng, ví dụ 「一緒に」
    thành 「緒に」. Nới khung thêm nửa chiều cao chữ sửa được lỗi này.
    """

    PAD = 0.5
    MIN_SCORE = 0.5

    def __init__(self, side: int = LIVE_SIDE, merge_gap: float = 1.2, threads: int = 4):
        self.side, self.merge_gap, self.threads = side, merge_gap, threads
        self._engine = None
        self._lock = threading.Lock()

    def load(self):
        with self._lock:
            if self._engine is None:
                from rapidocr import RapidOCR

                self._engine = RapidOCR(params={
                    "Global.use_cls": False,
                    "Global.log_level": "error",
                    "Det.limit_type": "max",
                    "Det.limit_side_len": self.side,
                    "EngineConfig.onnxruntime.intra_op_num_threads": self.threads,
                })
        return self

    def read(self, bgr: np.ndarray) -> list[Line]:
        self.load()
        with self._lock:
            found = self._engine(bgr, use_det=True, use_cls=False, use_rec=False)
            if found.boxes is None or len(found.boxes) == 0:
                return []
            boxes = merge_rows(
                [(float(b[:, 0].min()), float(b[:, 1].min()),
                  float(b[:, 0].max()), float(b[:, 1].max())) for b in np.asarray(found.boxes)],
                self.merge_gap,
            )
            lines = []
            for box in boxes:
                x0, y0, x1, y1 = pad_box(box, boxes, bgr.shape[1], bgr.shape[0], self.PAD)
                crop = bgr[y0:y1, x0:x1]
                if crop.shape[0] < 4 or crop.shape[1] < 4:
                    continue
                rec = self._engine(crop, use_det=False, use_cls=False, use_rec=True)
                if not rec.txts:
                    continue
                text, score = rec.txts[0].strip(), float(rec.scores[0])
                if score >= self.MIN_SCORE and any(c.isalnum() for c in text):
                    lines.append(Line(text, *box, score))
            return lines


def merge_rows(boxes, gap: float):
    """Nối các khung nằm trên cùng một hàng và cách nhau ít."""
    merged = []
    for b in sorted(boxes):
        for i, m in enumerate(merged):
            height = min(b[3] - b[1], m[3] - m[1])
            if v_overlap(b, m) > 0.6 and b[0] - m[2] < gap * height:
                merged[i] = (min(m[0], b[0]), min(m[1], b[1]), max(m[2], b[2]), max(m[3], b[3]))
                break
        else:
            merged.append(b)
    return sorted(merged, key=lambda b: (b[1], b[0]))


def pad_box(box, boxes, width: int, height: int, ratio: float):
    """Nới khung theo chiều ngang nhưng không lấn sang khung bên cạnh."""
    x0, y0, x1, y1 = box
    pad = (y1 - y0) * ratio
    left, right = max(0.0, x0 - pad), min(float(width), x1 + pad)
    for other in boxes:
        if other is box or v_overlap(box, other) <= 0.3:
            continue
        if other[2] <= x0:
            left = max(left, other[2])
        elif other[0] >= x1:
            right = min(right, other[0])
    return int(left), int(max(0, y0 - 2)), int(np.ceil(right)), int(min(height, y1 + 2))
