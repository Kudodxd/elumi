"""Ghép dòng, gom đoạn và so sánh văn bản đọc được từ OCR."""
import difflib
import re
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


SAME, WOBBLE, NEAR, CHANGE = "same", "wobble", "near", "change"
SHORT = 10  # câu ngắn hơn chừng này ký tự: khác một chữ cũng là câu khác

_NEGATION = re.compile(
    r"\b(?:not|no|never|none|cannot|non|ne|pas|jamais|nunca|nein|nicht|kein\w*|không|chưa|chẳng|đừng)\b|n't\b"
    r"|[不没沒別别无無未非勿]|ない|なく|なか|ません|ずに|안|않|못|없")


# Chữ Hán chỉ số, ngôi xưng và phương hướng: đổi một chữ là đổi nghĩa.
_KEY_HAN = re.compile("[一二两三四五六七八九十百千万億亿半我你您他她它咱私僕俺君彼上下左右前后後来來去男女父母]")


def meaning_marks(text: str) -> tuple:
    """Những thứ nhỏ nhưng đổi nghĩa: con số, dấu hỏi, từ phủ định, ngôi xưng."""
    text = unicodedata.normalize("NFKC", text).casefold().replace("’", "'")
    return (tuple(re.findall(r"\d+", text)), "?" in text, len(_NEGATION.findall(text)),
            tuple(_KEY_HAN.findall(text)))


# Các chữ OCR hay đọc lẫn vì hình gần như nhau.
_LOOKALIKE = str.maketrans("ilj|!oヘベペリぁぃぅぇぉっゃゅょァィゥェォッャュョぱぴぷぺぽパピプポ",
                           "11111oへべべりあいうえおつやゆよアイウエオツヤユヨばびぶべぼバビブボ")


def _fold(text: str) -> str:
    text = "".join(c for c in unicodedata.normalize("NFD", text) if not "\u0300" <= c <= "\u036f")
    text = unicodedata.normalize("NFC", text).translate(_LOOKALIKE)
    return text.replace("rn", "m").replace("vv", "w").replace("c1", "d")


def _is_han(text: str) -> bool:
    return all("\u3400" <= c <= "\u9fff" for c in text)


def _only_misreads(old: str, new: str) -> bool:
    """Mọi chỗ khác nhau đều giống lỗi đọc chữ, không phải từ khác.

    Từ Latin phải gần như cùng cách viết ("him" và "her" là hai từ khác). Chữ
    Hán được lệch một chữ; kana và hangul chỉ được lệch các chữ nhìn giống nhau.
    """
    split = lambda t: re.findall(r"[^\W\u3040-\u30ff\u3400-\u9fff\uac00-\ud7a3]+|[^\W]", _fold(  # noqa: E731
        unicodedata.normalize("NFKC", t).casefold()))
    a, b = split(old), split(new)
    for op, i1, i2, j1, j2 in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if op == "equal":
            continue
        x, y = "".join(a[i1:i2]), "".join(b[j1:j2])
        if x == y:  # chỉ khác chỗ cách từ
            continue
        if x and y and _is_han(x + y) and len(x) == len(y) == 1:
            continue
        if min(len(x), len(y)) < 6 or not (x + y).isascii() or similarity(x, y) < 0.8:
            return False
    return True


def compare(old: str, new: str) -> str:
    """So hai lần đọc.

    SAME: chỉ khác dấu câu, dấu cách. WOBBLE: OCR đọc chập chờn cùng một câu,
    không dịch lại. NEAR: khác một ít, chưa chắc là câu mới. CHANGE: câu khác.
    """
    a, b = normalize(old), normalize(new)
    if a == b and re.findall(r"\d+", old) == re.findall(r"\d+", new):
        return SAME
    if min(len(a), len(b)) < SHORT or meaning_marks(old) != meaning_marks(new):
        return CHANGE
    if b.startswith(a) and len(b) - len(a) >= 2:
        return CHANGE  # phụ đề tự động đang dài thêm
    ratio = similarity(a, b)
    if ratio >= 0.9 and _only_misreads(old, new):
        return WOBBLE
    return NEAR if ratio >= 0.8 else CHANGE


def looks_complete(text: str) -> bool:
    return text.rstrip("\"'”’」』）) ").endswith((".", "!", "?", "。", "！", "？"))


class SubtitleTracker:
    """Quyết định khi nào phụ đề thật sự đã đổi.

    feed() trả về câu mới cần dịch, "" khi phụ đề biến mất, hoặc None khi
    không có gì đổi. Câu mới phải đọc ra giống nhau vài lần liền mới được
    nhận, nên lúc chữ đang mờ dần hiện ra thì chưa gọi dịch. Câu gần giống câu
    đang hiện cần nhiều lần khớp tuyệt đối hơn, còn OCR đọc chập chờn cùng một
    câu dài thì bỏ qua hẳn (xem compare).
    """

    def __init__(self, stable=2, near_stable=3, blank=2, max_wait=8, part_stable=6):
        self.stable, self.near_stable, self.part_stable = stable, near_stable, part_stable
        self.blank, self.max_wait = blank, max_wait
        self._current = ""
        self._blank_count = 0
        self._reset_candidate()

    @property
    def settling(self) -> bool:
        """Vừa thấy dấu hiệu đổi và đang chờ xác nhận: nên đọc lại sớm."""
        return self._count > 0 or self._blank_count > 0

    def _reset_candidate(self):
        self._candidate = ""
        self._count = 0
        self._waited = 0

    def feed(self, text: str, sure: bool = False) -> str | None:
        """sure: OCR đọc chắc chắn và câu đã trọn, không cần đọc lại lần nữa."""
        if not normalize(text).strip("?"):
            self._reset_candidate()
            if not self._current:
                return None
            self._blank_count += 1
            if self._blank_count < self.blank:
                return None
            self._current, self._blank_count = "", 0
            return ""

        self._blank_count = 0
        kind = compare(self._current, text) if self._current else CHANGE
        if kind in (SAME, WOBBLE):
            self._reset_candidate()
            return None

        # Câu ngắn khác một chữ vẫn là câu mới, chỉ cần đọc lại cho chắc hơn.
        close = kind == NEAR or bool(self._current) and similarity(
            normalize(self._current), normalize(text)) >= 0.8
        again = compare(self._candidate, text) if self._candidate else CHANGE
        if again == SAME or (again == WOBBLE and not close):
            self._count += 1
        else:
            self._count = 1
        self._candidate = text
        self._waited = 0 if close else self._waited + 1

        # Chỉ còn một phần của câu đang hiện: thường là máy đọc sót một dòng hoặc một
        # khúc trong chốc lát, nên phải thấy lâu hơn mới tin là phụ đề đã đổi.
        part = bool(self._current) and normalize(text) in normalize(self._current)
        needed = self.part_stable if part else self.near_stable if close else 1 if sure else self.stable
        if self._count >= needed or self._waited >= self.max_wait:
            self._current = text
            self._reset_candidate()
            return text.strip()
        return None
