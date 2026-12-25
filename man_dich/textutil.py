"""Ghép dòng, gom đoạn và so sánh văn bản đọc được từ OCR."""
import difflib
import unicodedata
from dataclasses import dataclass


@dataclass
class Line:
    text: str
    x0: float
    y0: float
    x1: float
    y1: float
    score: float = 1.0

    @property
    def height(self) -> float:
        return self.y1 - self.y0


@dataclass
class Block:
    """Một đoạn gồm các dòng liền nhau, được dịch chung để giữ ngữ cảnh."""
    text: str
    x0: float
    y0: float
    x1: float
    y1: float
    line_height: float


def _no_space_script(ch: str) -> bool:
    """Chữ Hán, kana và dấu câu toàn bề rộng: ghép dòng không cần dấu cách."""
    o = ord(ch)
    return (0x3000 <= o <= 0x30FF or 0x3400 <= o <= 0x4DBF or 0x4E00 <= o <= 0x9FFF
            or 0xF900 <= o <= 0xFAFF or 0xFF00 <= o <= 0xFFEF or 0x20000 <= o <= 0x3FFFF)


def join_text(parts) -> str:
    out = ""
    for part in (p.strip() for p in parts):
        if not part:
            continue
        if out and not (_no_space_script(out[-1]) or _no_space_script(part[0])):
            out += " "
        out += part
    return out


def v_overlap(a, b) -> float:
    """Tỉ lệ chồng nhau theo chiều dọc, tính trên khung thấp hơn."""
    inter = min(a[3], b[3]) - max(a[1], b[1])
    return max(0.0, inter) / max(1e-6, min(a[3] - a[1], b[3] - b[1]))


def reading_order(lines: list[Line]) -> list[Line]:
    rows: list[list[Line]] = []
    for ln in sorted(lines, key=lambda l: (l.y0 + l.y1) / 2):
        if rows:
            ref = rows[-1][0]
            if v_overlap((ref.x0, ref.y0, ref.x1, ref.y1), (ln.x0, ln.y0, ln.x1, ln.y1)) > 0.5:
                rows[-1].append(ln)
                continue
        rows.append([ln])
    return [ln for row in rows for ln in sorted(row, key=lambda l: l.x0)]


def lines_to_text(lines: list[Line]) -> str:
    return join_text(l.text for l in reading_order(lines))


def group_blocks(lines: list[Line]) -> list[Block]:
    """Gom các dòng xếp chồng sát nhau, cùng cỡ chữ và cùng cột thành một đoạn."""
    groups: list[list[Line]] = []
    for ln in sorted(lines, key=lambda l: (l.y0, l.x0)):
        for g in groups:
            last = g[-1]
            h = (last.height + ln.height) / 2
            same_size = max(last.height, ln.height) <= 1.35 * min(last.height, ln.height)
            gap = ln.y0 - last.y1
            overlap = min(last.x1, ln.x1) - max(last.x0, ln.x0)
            if (same_size and -0.4 * h < gap < 0.5 * h
                    and overlap > 0.3 * min(last.x1 - last.x0, ln.x1 - ln.x0)):
                g.append(ln)
                break
        else:
            groups.append([ln])
    return [
        Block(
            text=join_text(l.text for l in g),
            x0=min(l.x0 for l in g), y0=min(l.y0 for l in g),
            x1=max(l.x1 for l in g), y1=max(l.y1 for l in g),
            line_height=sum(l.height for l in g) / len(g),
        )
        for g in groups
    ]


def normalize(text: str) -> str:
    """Khoá so sánh: bỏ dấu cách và dấu câu vì OCR hay đọc chúng không đều.
    Giữ lại dấu hỏi vì nó đổi nghĩa câu."""
    text = unicodedata.normalize("NFKC", text).casefold()
    return "".join(c for c in text if c.isalnum() or c == "?")


def cache_key(text: str) -> str:
    """Khoá bộ nhớ đệm: chỉ gộp khác biệt về dấu cách, không gộp gì đổi nghĩa."""
    return " ".join(unicodedata.normalize("NFKC", text).split())


def similarity(a: str, b: str) -> float:
    return difflib.SequenceMatcher(None, a, b, autojunk=False).ratio()


class SubtitleTracker:
    """Quyết định khi nào phụ đề thật sự đã đổi.

    feed() trả về câu mới cần dịch, "" khi phụ đề biến mất, hoặc None khi
    không có gì đổi. Câu mới phải đọc ra giống nhau vài lần liền mới được
    nhận, nên lúc chữ đang mờ dần hiện ra hoặc OCR đọc chập chờn thì không
    gọi dịch. Câu chỉ khác câu đang hiện một chút cần nhiều lần khớp tuyệt
    đối hơn: đó thường là nhiễu, nhưng cũng có thể là "do" thành "don't".
    """

    NEAR = 0.8
    SAME_CANDIDATE = 0.9

    def __init__(self, stable=2, near_stable=3, blank=2, max_wait=8):
        self.stable, self.near_stable = stable, near_stable
        self.blank, self.max_wait = blank, max_wait
        self._current = ""
        self._blank_count = 0
        self._reset_candidate()

    @property
    def settling(self) -> bool:
        """Vừa thấy câu khác hẳn và đang chờ xác nhận: nên đọc lại sớm."""
        return self._waited > 0

    def _reset_candidate(self):
        self._candidate = ""
        self._count = 0
        self._waited = 0

    def _is_near_current(self, key: str) -> bool:
        cur = self._current
        if not cur or (key.startswith(cur) and len(key) - len(cur) >= 2):
            return False  # phụ đề tự động đang dài thêm, không phải nhiễu
        return similarity(key, cur) >= self.NEAR

    def feed(self, text: str) -> str | None:
        key = normalize(text)
        if not key.strip("?"):
            self._reset_candidate()
            if not self._current:
                return None
            self._blank_count += 1
            if self._blank_count < self.blank:
                return None
            self._current, self._blank_count = "", 0
            return ""

        self._blank_count = 0
        if key == self._current:
            self._reset_candidate()
            return None

        near = self._is_near_current(key)
        if key == self._candidate or (
            not near and self._candidate
            and similarity(key, self._candidate) >= self.SAME_CANDIDATE
        ):
            self._count += 1
        else:
            self._count = 1
        self._candidate = key
        self._waited = 0 if near else self._waited + 1

        needed = self.near_stable if near else self.stable
        if self._count >= needed or self._waited >= self.max_wait:
            self._current = key
            self._reset_candidate()
            return text.strip()
        return None
