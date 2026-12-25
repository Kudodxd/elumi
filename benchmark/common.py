"""Phần dùng chung: đọc phụ đề, so chữ, chrF."""
import re
import sys
import unicodedata
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
CLIPS, DATA, RUNS = HERE / "clips.json", HERE / "data", HERE / "data" / "runs"

from man_dich.textutil import join_text, normalize, similarity  # noqa: E402


@dataclass
class Cue:
    start: float
    end: float
    text: str  # có thể có nhiều dòng


def parse_srt(data: bytes) -> list[Cue]:
    text = data.decode("utf-8-sig", "replace").replace("\r", "")
    stamp = r"(\d+):(\d+):(\d+)[,.](\d+)"
    cues = []
    for m in re.finditer(stamp + r"\s*-->\s*" + stamp + r"[^\n]*\n(.*?)(?=\n\s*\n|\Z)", text, re.S):
        g = m.groups()
        a, b = (int(h) * 3600 + int(mi) * 60 + int(s) + int(ms.ljust(3, "0")[:3]) / 1000
                for h, mi, s, ms in (g[:4], g[4:8]))
        lines = [re.sub(r"<[^>]+>|\{[^}]+\}", "", ln).strip() for ln in g[8].split("\n")]
        body = "\n".join(ln for ln in lines if ln)
        if body and b > a:
            cues.append(Cue(a, b, body))
    return sorted(cues, key=lambda c: c.start)


def window(cues: list[Cue], start: float, length: float) -> list[Cue]:
    return [c for c in cues if c.start >= start and c.end <= start + length]


def one_line(text: str) -> str:
    return join_text(text.split("\n"))


def strict(text: str) -> str:
    """Dạng dùng để tính lỗi đọc: gộp độ rộng ký tự và dấu cách thừa, giữ dấu câu,
    chữ hoa và dấu cách giữa các từ Latin. Dấu cách cạnh chữ Hán/kana bị bỏ."""
    text = unicodedata.normalize("NFKC", text)
    for a, b in (("‘", "'"), ("’", "'"), ("“", '"'), ("”", '"'), ("—", "-"), ("–", "-"), ("…", "...")):
        text = text.replace(a, b)
    cjk = r"[\u3000-\u30ff\u3400-\u9fff\uf900-\ufaff]"
    text = re.sub(r"\s+", " ", text).strip()
    return re.sub(rf"(?<={cjk}) | (?={cjk})", "", text)


def edits(a: str, b: str) -> int:
    row = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        prev, row[0] = row[0], i
        for j, y in enumerate(b, 1):
            prev, row[j] = row[j], min(row[j] + 1, row[j - 1] + 1, prev + (x != y))
    return row[-1]


def chrf(pairs, order: int = 6, beta: float = 2.0) -> float:
    """chrF2 trên cả tập (0–100): cộng số n-gram ký tự của mọi câu rồi mới chia."""
    precision, recall = [], []
    for n in range(1, order + 1):
        hit = out = ref = 0
        for hypothesis, reference in pairs:
            h, r = ("".join(x.split()) for x in (hypothesis, reference))
            hc, rc = (Counter(x[i:i + n] for i in range(len(x) - n + 1)) for x in (h, r))
            hit, out, ref = hit + sum((hc & rc).values()), out + sum(hc.values()), ref + sum(rc.values())
        if out and ref:
            precision.append(hit / out)
            recall.append(hit / ref)
    if not precision:
        return 0.0
    p, r = sum(precision) / len(precision), sum(recall) / len(recall)
    return 100 * (1 + beta ** 2) * p * r / (beta ** 2 * p + r) if p + r else 0.0


def percentile(values, q: float) -> float:
    """Nội suy tuyến tính, q từ 0 tới 1."""
    v = sorted(values)
    if not v:
        return float("nan")
    k = (len(v) - 1) * q
    lo = int(k)
    return v[lo] + (v[min(lo + 1, len(v) - 1)] - v[lo]) * (k - lo)
