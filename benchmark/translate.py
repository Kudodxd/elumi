"""Dịch các câu gốc của bộ chấm bằng một bộ dịch, mỗi câu khác nhau đúng một lần.

    .venv/bin/python benchmark/translate.py google --gap 5
    .venv/bin/python benchmark/translate.py local

Kết quả được nhớ lại trong data/translations, chạy lại chỉ dịch câu còn thiếu.
Google không có khoá nên gọi thật chậm và dừng ngay khi bị chặn.
"""
import argparse
import json
import time

from common import CLIPS, DATA, one_line, parse_srt, window

from man_dich.config import Settings
from man_dich.translators import ENGINES, RateLimited, TranslateError

FOLDER = DATA / "translations"
KEEP = 3  # số câu trước đưa kèm làm ngữ cảnh, giống lúc dịch trực tiếp


def source_lines():
    """(mã đoạn, thứ tự, câu, các câu trước) của mọi đoạn được chấm dịch."""
    truth = DATA / "truth"
    for clip in json.loads(CLIPS.read_text())["clips"]:
        if not clip["translate"]:
            continue
        if clip["set"] == "B":
            path = truth / f"{clip['id']}.json"
            if not path.exists():
                continue
            texts = [c[2] for c in json.loads(path.read_text())]
        else:
            data = (DATA / "subs" / f"{clip['file']}.{clip['subtitle']}.srt").read_bytes()
            texts = [c.text for c in window(parse_srt(data), clip["start"], clip["length"])]
        texts = [one_line(t) for t in texts]
        for i, text in enumerate(texts):
            if "-->" in text:  # file phụ đề gốc bị lỗi, câu dính cả mã thời gian
                continue
            yield clip["id"], i, text, tuple(texts[max(0, i - KEEP):i])


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("engine")
    parser.add_argument("--gap", type=float, default=0.0)
    args = parser.parse_args()
    FOLDER.mkdir(parents=True, exist_ok=True)
    path = FOLDER / f"{args.engine}.json"
    done = json.loads(path.read_text()) if path.exists() else {}
    engine = ENGINES[args.engine]
    if engine.prepare:
        engine.prepare()
    translator = engine.build(Settings(engine=args.engine))
    lines = list(source_lines())
    for clip, i, text, context in lines:
        key = f"{clip}/{i}"
        same = next((v for v in done.values() if v["source"] == text), None) if args.engine == "google" else None
        if key in done:
            continue
        if same:
            done[key] = {**same, "seconds": None}
            continue
        t = time.perf_counter()
        try:
            result = translator.translate([text], "vi", context)[0]
        except RateLimited as e:
            print("BỊ CHẶN, dừng:", e, flush=True)
            break
        except TranslateError as e:
            print(key, "lỗi:", e, flush=True)
            continue
        done[key] = {"source": text, "result": result, "seconds": round(time.perf_counter() - t, 3)}
        path.write_text(json.dumps(done, ensure_ascii=False, indent=1))
        time.sleep(args.gap)
    path.write_text(json.dumps(done, ensure_ascii=False, indent=1))
    print(f"{args.engine}: {len(done)}/{len(lines)} câu", flush=True)


if __name__ == "__main__":
    main()
