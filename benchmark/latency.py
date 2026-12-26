"""Đo phần dịch giọng nói chậm hơn lời nói bao nhiêu, và chữ đã hiện có bị viết lại không.

watch() ghi lại mọi sự kiện của một phiên nghe, delays() tính ra các số đo. Lúc nói tới từng chữ được
suy ra từ đoạn tiếng chứa chữ đó, coi như người nói đều giọng trong đoạn.
"""
import time
from difflib import SequenceMatcher
from os.path import commonprefix

from PySide6.QtCore import Qt

from benchmark.common import percentile

RATE = 16000


class Timed:
    """Bộ dịch có ghi lại thời gian mỗi lần dịch."""

    def __init__(self, inner, log):
        self.inner, self.log = inner, log
        if getattr(inner, "go_on", None):
            self.go_on = lambda *args: self._time(inner.go_on, *args)

    def translate(self, *args):
        return self._time(self.inner.translate, *args)

    def _time(self, work, *args):
        begun = time.time()
        try:
            return work(*args)
        finally:
            self.log("dịch", {"cost": time.time() - begun})


def watch(session, log):
    """Gắn vào một phiên vừa tạo hoặc vừa chạy; log(tên, dữ liệu) được gọi từ nhiều luồng."""
    take, transcribe, ends = session._take, session._transcribe, {}

    def logged_take(utterances):
        now, done = time.time(), session._done
        for i, u in enumerate(utterances, 1):
            ended = now - (session.segmenter.now - u.ended)
            ends[done + i] = (ended - max(0.2, u.seconds - 0.4), ended)  # bỏ phần lấy thêm ở hai đầu
        take(utterances)

    def logged_transcribe(number, audio, final, before=None):
        begun, heard = time.time(), None
        try:
            heard = transcribe(number, audio, final, before)
            return heard
        finally:  # gồm cả lượt chép dở bị bỏ giữa chừng
            log("chép", {"number": number, "final": final, "seconds": len(audio) / RATE, "cost": time.time() - begun,
                         "text": heard.text if heard else "", "language": heard.language if heard else "",
                         "spoken": ends.get(number)})

    session._take, session._transcribe = logged_take, logged_transcribe
    if session.translator is not None:
        session.translator = Timed(session.translator, log)
    for name in ("heard", "translated"):
        getattr(session, name).connect(
            lambda n, text, final, name=name: log(name, {"number": n, "text": text, "final": final}),
            Qt.ConnectionType.DirectConnection)
    session.untranslated.connect(lambda n, _, why: log("không dịch được", {"number": n, "why": why}),
                                 Qt.ConnectionType.DirectConnection)


def letters(text: str) -> str:
    return "".join(c for c in text.casefold() if c.isalnum())


def spoken_times(passes, lines) -> dict:
    """Lúc nói tới từng chữ của mỗi câu đã hiện. lines: {số câu: lời gốc cuối cùng}."""
    said, times = "", []
    for p in passes:
        if p["final"] and p["spoken"] and (text := letters(p["text"])):
            begun, ended = p["spoken"]
            said += text
            times += [begun + (i + 1) / len(text) * (ended - begun) for i in range(len(text))]
    shown = "".join(letters(t) for t in lines.values())
    found = [None] * len(shown)
    for a, b, size in SequenceMatcher(None, said, shown, autojunk=False).get_matching_blocks():
        found[b:b + size] = times[a:a + size]
    last = next((t for t in found if t is not None), 0.0)
    for i, t in enumerate(found):
        last = found[i] = last if t is None else t
    result, at = {}, 0
    for n, text in lines.items():
        result[n] = found[at:at + len(letters(text))]
        at += len(result[n])
    return result


def lateness(history, spoken) -> tuple[list, list]:
    """Với từng chữ của câu cuối cùng: bao lâu mới thấy, và bao lâu mới đứng yên hẳn."""
    whole, seen, still = history[-1][1], [], []
    for j in range(1, len(whole) + 1):
        said = spoken[max(0, -(-j * len(spoken) // len(whole)) - 1)]
        seen.append(max(0.0, next(t for t, x in history if len(x) >= j) - said))
        steady = history[-1][0]
        for t, x in reversed(history):
            if x[:j] != whole[:j]:
                break
            steady = t
        still.append(max(0.0, steady - said))
    return seen, still


def spread(values) -> dict:
    return {"p50": round(percentile(values, .5), 2), "p95": round(percentile(values, .95), 2)}


def delays(events) -> dict:
    """events: các dòng [lúc, tên, dữ liệu] do watch() ghi."""
    of = lambda kind: [(e[0], e[2]) for e in events if e[1] == kind]  # noqa: E731
    passes, costs = [d for _, d in of("chép")], [d["cost"] for _, d in of("dịch")]
    speech = max(1e-6, sum(d["seconds"] for d in passes if d["final"]))
    lines = {d["number"]: d["text"] for _, d in of("heard") if d["final"] and letters(d["text"])}
    spoken, result = spoken_times(passes, lines), {}
    whole = []
    for kind, name in (("heard", "lời gốc"), ("translated", "bản dịch")):
        seen, still, gone, size, jumps = [], [], 0, 0, 0
        for n in lines:
            history = [(t, letters(d["text"])) for t, d in of(kind) if d["number"] == n]
            if not history or not history[-1][1] or not spoken[n]:
                continue
            a, b = lateness(history, spoken[n])
            seen, still, size = seen + a, still + b, size + len(history[-1][1])
            for (_, old), (_, new) in zip(history, history[1:]):
                lost = len(old) - len(commonprefix([old, new]))
                gone, jumps = gone + lost, jumps + (lost > 1)
            if kind == "translated":
                whole.append(history[-1][0] - spoken[n][-1])
        result |= {f"{name}: thấy": spread(seen), f"{name}: đứng yên": spread(still),
                   f"{name}: chữ bị viết lại": round(gone / max(1, size), 2),
                   f"{name}: số lần viết lại mỗi phút": round(jumps / speech * 60, 1)}
    last = [d for d in passes if d["final"]]
    return {"lời nói": round(speech, 1), "đoạn": len(last), "câu": len(lines),
            "RTF một lượt": round(sum(d["cost"] for d in last) / speech, 3),
            "RTF gộp": round(sum(d["cost"] for d in passes) / speech, 3),
            "dịch / lời nói": round(sum(costs) / speech, 3), "một lượt dịch": spread(costs), **result,
            "bản dịch trọn câu sau khi dứt lời": spread(whole)}
