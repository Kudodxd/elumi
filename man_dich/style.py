"""Học kiểu phụ đề để bỏ chữ có sẵn trong cảnh phim (trang báo, biển hiệu, tên người).

Phụ đề của một video có cùng cỡ chữ, cùng trục giữa và cùng độ cao, còn bề rộng
thì đổi theo từng câu. Chữ trong cảnh không có đủ các dấu hiệu đó; nhãn đứng yên
thì bề rộng không đổi. Chữ của cảnh nằm sát ngay cạnh phụ đề, bị bộ dò gộp chung
một khung, thì cách này không tách được. Vùng do người dùng kéo tay nên trục giữa phải học, không
thể coi là giữa vùng. Chưa học được thì giữ nguyên mọi chữ.
"""
import time
from collections import deque

from .textutil import merge_rows, v_overlap


def _height(b):
    return b[3] - b[1]


def _middle(b):
    return (b[0] + b[2]) / 2


def _union(boxes):
    return (min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes), max(b[3] for b in boxes))


class SubtitleStyle:
    SAMPLES, ENOUGH = 12, 3
    FORGET = 12.0  # giây có chữ mà không chữ nào đúng kiểu: chắc đã đổi video

    def __init__(self, clock=time.monotonic):
        self._clock = clock
        self._samples = deque(maxlen=self.SAMPLES)
        self._frame, self._lost_since = [], None
        self.known = None  # (trục giữa, cỡ chữ, đáy dòng dưới cùng)

    def select(self, boxes, gap: float):
        """Chọn các khung thuộc phụ đề trong những khung chữ dò được."""
        self._frame = merge_rows(boxes, gap)
        if self.known is None or not self._frame:
            return self._frame
        chosen = self._match(self._frame)
        now = self._clock()
        if chosen:
            self._lost_since = None
        elif self._lost_since is None:
            self._lost_since = now
        elif now - self._lost_since > self.FORGET:
            self._samples.clear()
            self.known = self._lost_since = None
            return self._frame
        return merge_rows(chosen, gap)

    def learn(self):
        """Gọi khi vừa nhận một câu mới; dùng các khung của lần đọc gần nhất."""
        if not self._frame:
            return
        self._samples.append(self._frame)
        best, votes = None, 0
        for ref in (b for frame in self._samples for b in frame):
            h = _height(ref)
            alike = []
            for frame in self._samples:
                same = [b for b in frame if abs(_middle(b) - _middle(ref)) < 0.5 * h
                        and abs(b[3] - ref[3]) < 0.5 * h and 0.75 < _height(b) / h < 1.33]
                if same:
                    alike.append(max(same, key=lambda b: b[2] - b[0]))
            widths = {round((b[2] - b[0]) / h) for b in alike}
            if len(widths) >= self.ENOUGH and len(alike) > votes:
                best, votes = alike, len(alike)
        if best and votes * 2 >= len(self._samples):
            mid = lambda values: sorted(values)[len(best) // 2]  # noqa: E731
            self.known = mid(map(_middle, best)), mid(map(_height, best)), mid(b[3] for b in best)

    def _match(self, boxes):
        centre, size, bottom = self.known
        rows = []
        for b in sorted((b for b in boxes if 0.65 < _height(b) / size < 1.5), key=lambda b: b[1] + b[3]):
            if rows and v_overlap(_union(rows[-1]), b) > 0.6:
                rows[-1].append(b)
            else:
                rows.append([b])
        centred = lambda bs: abs(_middle(_union(bs)) - centre) < 0.7 * size  # noqa: E731
        kept, aside = [], []
        for row in rows:
            row.sort()
            runs = [row[i:j] for i in range(len(row)) for j in range(i + 1, len(row) + 1)
                    if all(b[0] - a[2] < 6 * size for a, b in zip(row[i:j], row[i + 1:j]))]
            good = [r for r in runs if centred(r)]
            if good:
                # Cụm nhỏ nhất đã cân giữa: nhãn đối xứng hai bên không bị tính chung.
                kept.append(min(good, key=len))
            else:
                aside.append(row)
        # Hai người nói, mỗi người một dòng căn trái: dòng dài cân giữa, dòng ngắn thẳng lề với nó.
        kept += [a for a in aside for k in kept if abs(a[0][0] - k[0][0]) < 0.5 * size
                 and max(_union(a)[1] - _union(k)[3], _union(k)[1] - _union(a)[3]) < 0.9 * size]
        # Các dòng liền nhau thành một khối; lấy khối nằm gần chỗ phụ đề hay hiện nhất.
        blocks = []
        for row in sorted(kept, key=lambda r: _union(r)[1]):
            if blocks and _union(row)[1] - _union(blocks[-1])[3] < 0.9 * size:
                blocks[-1] += row
            else:
                blocks.append(list(row))
        return min(blocks, key=lambda b: abs(_union(b)[3] - bottom), default=[])
