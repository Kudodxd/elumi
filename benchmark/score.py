"""Tính điểm một lượt chạy. Cách tính nằm trong README.md.

    .venv/bin/python benchmark/score.py TEN_LUOT [TEN_LUOT_2]
"""
import json
import sys
from collections import defaultdict
from difflib import SequenceMatcher

from common import DATA, RUNS, edits, normalize, one_line, percentile, similarity, strict

LATE = 1.5       # giây được phép trễ sau khi câu đã tắt
ALIKE = 0.6      # mức giống tối thiểu để coi là cùng một câu


def truth_lines(run) -> list[dict]:
    """Các câu gốc kèm giờ hiện và giờ tắt trên màn hình."""
    lines = []
    shown = run["shown"]
    for n, (index, at, _) in enumerate(shown):
        if index < 0:
            continue
        until = shown[n + 1][1] if n + 1 < len(shown) else at + run["cues"][index][1] - run["cues"][index][0]
        text = one_line(run["cues"][index][2])
        if not normalize(text).strip("?"):
            continue  # chỉ có dấu, ví dụ "..." hoặc "♪"
        if lines and normalize(lines[-1]["text"]) == normalize(text) and at - lines[-1]["until"] < 0.3:
            lines[-1]["until"] = until
            continue
        lines.append({"text": text, "at": at, "until": until, "reads": []})
    return lines


def alike(a: str, b: str) -> float:
    return similarity(normalize(a), normalize(b))


def half_lines(run) -> list[list]:
    """Lần app nhận một câu chỉ là một phần của câu đang hiện: [câu nhận, câu gốc, đã hiện bản dịch thiếu]."""
    found = []
    for t, kind, *rest in run["events"]:
        got = normalize(rest[0]) if kind == "commit" else ""
        for ln in truth_lines(run) if len(got) >= 3 else ():
            whole = normalize(ln["text"])
            if not ln["at"] - 0.05 <= t <= ln["until"] + 0.3 or len(got) > 0.8 * len(whole):
                continue
            same = SequenceMatcher(None, got, whole, autojunk=False).get_matching_blocks()
            if sum(m.size for m in same if m.size > 1) >= 0.85 * len(got):
                shown = any(e[1] == "translated" and e[2] == rest[0] and e[0] >= t for e in run["events"])
                found.append([rest[0], ln["text"], shown])
                break
    return found


def score_clip(run) -> dict:
    lines = truth_lines(run)
    extra = []
    commits = [[t, *rest] for t, kind, *rest in run["events"] if kind == "commit"]
    first_shown = {}
    for t, kind, *rest in run["events"]:
        if kind == "translated":
            first_shown.setdefault(rest[0], []).append((t, rest[1]))
    for t, text in commits:
        options = [ln for ln in lines if ln["at"] - 0.05 <= t <= ln["until"] + LATE]
        best = max(options, key=lambda ln: alike(ln["text"], text), default=None)
        if best is None or alike(best["text"], text) < ALIKE:
            extra.append(text)
            continue
        after = [x for x in first_shown.get(text, []) if x[0] >= t]
        best["reads"].append({"text": text, "delay": t - best["at"],
                              "shown": after[0][0] - best["at"] if after else None})
    for ln in lines:
        if ln["reads"]:
            a, b = strict(ln["text"]), strict(ln["reads"][-1]["text"])
            ln["errors"], ln["length"] = edits(a, b), len(a)
    ocr = [rest[1] for _, kind, *rest in run["events"] if kind == "ocr"]
    return {"lines": lines, "extra": extra, "half": half_lines(run), "ocr": len(ocr), "ocr_ms": sum(ocr), "wall": run["wall"], "cpu": run["cpu"],
            "blocked": sum(e[1] == "blocked" for e in run["events"])}


def summary(clips: list[dict]) -> dict:
    lines = [ln for c in clips for ln in c["lines"]]
    caught = [ln for ln in lines if ln["reads"]]
    delay = [ln["reads"][0]["delay"] for ln in caught]
    shown = [s for ln in caught if (s := next((r["shown"] for r in ln["reads"] if r["shown"] is not None), None)) is not None]
    wall = sum(c["wall"] for c in clips)
    return {
        "câu": len(lines), "bắt": len(caught), "sót": len(lines) - len(caught),
        "trùng": sum(len(ln["reads"]) - 1 for ln in caught), "thừa": sum(len(c["extra"]) for c in clips),
        "nửa": sum(len(c["half"]) for c in clips),
        "CER": sum(ln["errors"] for ln in caught) / max(1, sum(ln["length"] for ln in caught)),
        "đúng hết": sum(ln["errors"] == 0 for ln in caught),
        "nhận p50": percentile(delay, 0.5), "nhận p95": percentile(delay, 0.95),
        "hiện": len(shown), "hiện p50": percentile(shown, 0.5), "hiện p95": percentile(shown, 0.95),
        "OCR/phút": 60 * sum(c["ocr"] for c in clips) / wall, "CPU": sum(c["cpu"] for c in clips) / wall,
        "bị che": sum(c["blocked"] for c in clips),
    }


def row(name, s) -> str:
    share = lambda n, d: f"{n}/{d} ({n / d:.0%})" if d else "-"  # noqa: E731
    return (f"| {name} | {share(s['bắt'], s['câu'])} | {s['trùng']} | {s['thừa']} | {s['nửa']} | {s['CER']:.1%} | "
            f"{share(s['đúng hết'], s['bắt'])} | {s['nhận p50']:.2f} / {s['nhận p95']:.2f} | "
            f"{s['hiện p50']:.2f} / {s['hiện p95']:.2f} | {s['hiện']} | {s['OCR/phút']:.0f} | {s['CPU']:.0%} |")


HEAD = ("| | Bắt được | Trùng | Thừa | Nửa câu | CER | Đọc đúng hết | Nhận câu (giây, p50 / p95) | "
        "Hiện bản dịch (giây, p50 / p95) | Số câu có bản dịch | OCR mỗi phút | CPU |\n" + "|---" * 12 + "|")


def load(name: str) -> dict:
    return {p.stem: score_clip(json.loads(p.read_text())) for p in sorted((RUNS / name).glob("*.json"))}


def main():
    for name in sys.argv[1:]:
        clips = load(name)
        if not clips:
            print(f"{name}: chưa có kết quả")
            continue
        groups = defaultdict(list)
        for clip, s in clips.items():
            groups[clip.split("-")[0]].append(s)
        print(f"\n## {name}\n\n{HEAD}")
        for clip, s in clips.items():
            print(row(clip, summary([s])))
        for lang, items in groups.items():
            print(row(f"**{lang}**", summary(items)))
        print(row("**Tổng**", summary(list(clips.values()))))
        details = {c: {"sót": [ln["text"] for ln in s["lines"] if not ln["reads"]], "thừa": s["extra"], "nửa": s["half"],
                       "trùng": [[ln["text"], *(r["text"] for r in ln["reads"])] for ln in s["lines"] if len(ln["reads"]) > 1],
                       "đọc sai": [[ln["text"], ln["reads"][-1]["text"]] for ln in s["lines"] if ln.get("errors")]}
                   for c, s in clips.items()}
        (DATA / f"chi-tiet-{name}.json").write_text(json.dumps(details, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
