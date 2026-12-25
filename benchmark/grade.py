"""Chấm bản dịch mà không biết của bộ nào.

    grade.py make --engines local,google --per-clip 12    tạo phiếu data/grading/phieu.txt
    (điền data/grading/diem.json: {"1a": "2", ...} với 2 đúng, 1 lỗi nhỏ, 0 sai nghĩa;
     thêm "n" nếu sai tên riêng, "x" nếu sai xưng hô, ví dụ "1n")
    grade.py result                                        mở tên và cộng điểm
"""
import argparse
import json
import random
from collections import defaultdict

from common import CLIPS, DATA, chrf, one_line, parse_srt, window
from translate import FOLDER, source_lines

SHEETS = DATA / "grading"


def results(engine: str) -> dict:
    path = FOLDER / f"{engine}.json"
    return json.loads(path.read_text()) if path.exists() else {}


def make(args):
    engines = args.engines.split(",")
    done = {e: results(e) for e in engines}
    groups = defaultdict(list)
    for clip, i, text, context in source_lines():
        if args.only and clip not in args.only.split(","):
            continue
        have = [e for e in engines if f"{clip}/{i}" in done[e]]
        if have:
            groups[clip].append((i, text, context, have))
    rng = random.Random(args.seed)
    picked = []
    for clip, items in groups.items():
        picked += [(clip, *it) for it in rng.sample(items, min(args.per_clip, len(items)))]
    rng.shuffle(picked)
    key, sheet = {}, []
    for n, (clip, i, text, context, have) in enumerate(picked, 1):
        rng.shuffle(have)
        sheet.append(f"{n}. {text}\n     trước đó: {' / '.join(context[-2:]) or '-'}")
        same = defaultdict(list)  # hai bộ dịch giống hệt nhau thì chỉ chấm một lần
        for e in have:
            same[done[e][f"{clip}/{i}"]["result"]].append(e)
        for letter, (result, owners) in zip("abcdef", same.items()):
            sheet.append(f"   {n}{letter}) {result}")
            key[f"{n}{letter}"] = {"clip": clip, "line": i, "source": text, "result": result, "engines": owners}
    SHEETS.mkdir(parents=True, exist_ok=True)
    (SHEETS / f"phieu{args.tag}.txt").write_text("\n".join(sheet))
    (SHEETS / f"dap-an{args.tag}.json").write_text(json.dumps(key, ensure_ascii=False, indent=1))
    print(f"{len(picked)} câu gốc, {len(key)} bản dịch cần chấm")


def result(args):
    key = json.loads((SHEETS / f"dap-an{args.tag}.json").read_text())
    marks = json.loads((SHEETS / f"diem{args.tag}.json").read_text())
    missing = set(key) - set(marks)
    if missing:
        raise SystemExit(f"Còn thiếu điểm: {sorted(missing)[:10]}")
    clips = {c["id"]: c for c in json.loads(CLIPS.read_text())["clips"]}
    total = defaultdict(lambda: defaultdict(int))
    for k, item in key.items():
        for e in item["engines"]:
            group = "phim (đã dùng để chỉnh)" if clips[item["clip"]].get("tuned") else clips[item["clip"]]["lang"]
            for g in {group, "chỉnh" if clips[item["clip"]].get("tuned") else "tổng"}:
                t = total[e, g]
                t["n"] += 1
                t[marks[k][0]] += 1
                t["tên"] += "n" in marks[k]
                t["xưng hô"] += "x" in marks[k]
    print("| Bộ dịch | Nhóm | Số câu | Đúng | Lỗi nhỏ | Sai nghĩa | Sai tên | Sai xưng hô |\n" + "|---" * 8 + "|")
    for (e, g), t in sorted(total.items()):
        if g != "chỉnh":
            n = t["n"]
            print(f"| {e} | {g} | {n} | {t['2']} ({t['2'] / n:.0%}) | {t['1']} ({t['1'] / n:.0%}) | "
                  f"{t['0']} ({t['0'] / n:.0%}) | {t['tên']} | {t['xưng hô']} |")


def references(args):
    """chrF so với phụ đề tiếng Việt, ở các đoạn có bản do người dịch."""
    for engine in args.engines.split(","):
        done, everything = results(engine), []
        for c in json.loads(CLIPS.read_text())["clips"]:
            if not c["reference"] or c["set"] != "A":
                continue
            read = lambda code: parse_srt((DATA / "subs" / f"{c['file']}.{code}.srt").read_bytes())  # noqa: B023, E731
            vi, pairs = read("vi"), []
            for i, cue in enumerate(window(read(c["subtitle"]), c["start"], c["length"])):
                over = [v.text for v in vi if min(cue.end, v.end) - max(cue.start, v.start) > 0.5 * (v.end - v.start)]
                if over and f"{c['id']}/{i}" in done:
                    pairs.append((done[f"{c['id']}/{i}"]["result"], " ".join(one_line(v) for v in over)))
            everything += pairs
            print(f"{engine} | {c['id']} | {len(pairs)} câu | chrF {chrf(pairs):.1f}")
        print(f"{engine} | tất cả | {len(everything)} câu | chrF {chrf(everything):.1f}")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["make", "result", "chrf"])
    parser.add_argument("--engines", default="local")
    parser.add_argument("--per-clip", type=int, default=12)
    parser.add_argument("--only", default="", help="chỉ lấy các đoạn này")
    parser.add_argument("--seed", type=int, default=2026)
    parser.add_argument("--tag", default="")
    args = parser.parse_args()
    {"make": make, "result": result, "chrf": references}[args.action](args)


if __name__ == "__main__":
    main()
