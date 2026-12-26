"""Học kiểu phụ đề để bỏ chữ có sẵn trong cảnh phim (trang báo, biển hiệu, tên người).

Phụ đề của một video có cùng cỡ chữ, cùng trục giữa và cùng độ cao, còn bề rộng
thì đổi theo từng câu. Chữ trong cảnh không có đủ các dấu hiệu đó; nhãn đứng yên
thì bề rộng không đổi. Vùng do người dùng kéo tay nên trục giữa phải học, không
thể coi là giữa vùng. Chưa học được thì giữ nguyên mọi chữ.

Bỏ nhầm phụ đề thật tệ hơn đọc thừa, nên chỉ bỏ những chữ từng hiện cùng lúc với
một câu đúng kiểu. Chữ mới hiện mà không đúng kiểu thì vẫn giữ: đó có thể là phụ
đề dời sang chỗ khác hoặc đổi cỡ. Dòng nằm sát trên hoặc dưới phụ đề cũng được giữ
cho tới khi nó đứng yên qua hai câu khác nhau: bộ dò có lúc cắt cụt hay nới rộng
khung của chính dòng trên phụ đề, làm nó trông lệch hẳn kiểu.

Không tách được chữ của cảnh nằm sát ngay cạnh phụ đề, vì bộ dò gộp cả hai vào
một khung.
"""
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
    REMEMBER = 8  # số lần đọc còn nhớ một chữ của cảnh sau khi không thấy nó nữa

    def __init__(self):
        self._samples = deque(maxlen=self.SAMPLES)
        self._frame = []
        self._scene = []  # [khung, số lần đọc chưa thấy lại]
        self._beside = []  # [khung sát phụ đề, câu phụ đề lúc mới thấy nó, số lần đọc chưa thấy lại]
        self.known = None  # (trục giữa, cỡ chữ, đáy dòng dưới cùng)

    def select(self, boxes, gap: float):
        """Chọn các khung thuộc phụ đề trong những khung chữ dò được."""
        self._frame = merge_rows(boxes, gap)
        if self.known is None or not self._frame:
            return self._frame
        chosen = self._match(self._frame)
        if chosen:
            chosen = chosen + self._other_lines(chosen)
        rest = [b for b in self._frame if b not in chosen]
        if not chosen:
            rest = [b for b in rest if any(self._same(b, old) for old, _ in self._scene)]
        self._scene = [[b, 0] for b in rest] + [
            [old, age + 1] for old, age in self._scene
            if age < self.REMEMBER and not any(self._same(b, old) for b in rest)]
        return [b for b in self._frame if b not in rest]

    def _other_lines(self, chosen) -> list:
        """Những dòng sát phụ đề mà _match bỏ ra, nhưng chưa có bằng chứng là chữ của cảnh."""
        size, block = self.known[1], _union(chosen)
        found = []
        for b in self._frame:
            shared = min(b[2], block[2]) - max(b[0], block[0])
            if (b not in chosen and 0.5 < _height(b) / size < 2
                    and max(b[1] - block[3], block[1] - b[3]) < 0.9 * size and v_overlap(b, block) < 0.4
                    and shared > 0.5 * min(b[2] - b[0], block[2] - block[0])):
                found.append(b)
        for old in self._beside:
            old[2] += 1
        keep = []
        for b in found:
            old = next((o for o in self._beside if self._same(b, o[0])), None)
            if old is None:
                self._beside.append(old := [b, block, 0])
            old[2] = 0
            if self._same(block, old[1], 1.5):  # vẫn là câu phụ đề lúc mới thấy nó
                keep.append(b)
        self._beside = [o for o in self._beside if o[2] <= self.REMEMBER]
        return keep

    @staticmethod
    def _same(a, b, slack: float = 0.5) -> bool:
        """Cùng một chữ của cảnh, cho phép trôi nhẹ. Câu phụ đề khác thì bề rộng khác."""
        return max(abs(x - y) for x, y in zip(a, b)) < slack * _height(b)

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
