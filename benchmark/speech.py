"""Đo phần nghe giọng nói: phát một đoạn YouTube có tiếng rồi so lời chép với phụ đề in sẵn trong hình.

    .venv/bin/python benchmark/speech.py TEN_LUOT [--start 0] [--length 120] [--language Chinese] [--again]

--again: chép lại đúng các câu đó bằng Qwen3-ASR và Whisper lúc máy rảnh để so hai model.
Loa của máy được tắt tiếng trong lúc đo rồi trả lại như cũ; thêm --loud để nghe thấy.
Phụ đề không phải lúc nào cũng khớp từng chữ với lời nói, nên CER ở đây gồm cả chỗ khác nhau đó.
"""
import argparse
import json
import subprocess
import time
from pathlib import Path

import run
from chrome import Chrome
from common import CLIPS, DATA, HERE, RUNS, percentile
from run import App, locked
from youtube import open_video, seek


def letters(text: str) -> str:
    """Chỉ giữ chữ và số, bỏ dấu câu và dấu cách; chữ phồn thể đổi sang giản thể."""
    import unicodedata

    text = unicodedata.normalize("NFKC", text).casefold()
    try:
        from Foundation import NSString

        text = str(NSString.stringWithString_(text).stringByApplyingTransform_reverse_("Hant-Hans", False) or text)
    except ImportError:
        pass
    return "".join(c for c in text if c.isalnum())


def align(truth: list[str], heard: str) -> list[dict]:
    """Số chữ sai của từng câu đáp án. Phần thừa trước câu đầu và sau câu cuối không tính."""
    ref, owner = "", []
    for n, line in enumerate(truth):
        ref, owner = ref + line, owner + [n] * len(line)
    rows = [[0] * (len(heard) + 1)]
    for i, x in enumerate(ref, 1):
        last, row = rows[-1], [i]
        for j, y in enumerate(heard, 1):
            row.append(min(last[j] + 1, row[-1] + 1, last[j - 1] + (x != y)))
        rows.append(row)
    result = [{"text": t, "heard": "", "errors": 0} for t in truth]
    i, j = len(ref), min(range(len(heard) + 1), key=lambda k: rows[-1][k])
    while i:
        line = result[owner[i - 1]]
        if j and rows[i][j] == rows[i - 1][j - 1] + (ref[i - 1] != heard[j - 1]):
            line["errors"] += ref[i - 1] != heard[j - 1]
            line["heard"] = heard[j - 1] + line["heard"]
            i, j = i - 1, j - 1
        elif rows[i][j] == rows[i - 1][j] + 1:
            line["errors"] += 1
            i -= 1
        else:
            line["errors"] += 1
            line["heard"] = heard[j - 1] + line["heard"]
            j -= 1
    return result


def cer(truth, texts) -> tuple[float, list[dict]]:
    lines = align([letters(t) for t in truth], letters("".join(texts)))
    return sum(ln["errors"] for ln in lines) / sum(len(ln["text"]) for ln in lines), lines


def delays(events) -> dict:
    """Giây từ lúc bắt đầu nói tới chữ đầu tiên, và từ lúc nói xong tới bản dịch cả câu."""
    finals = {e["number"]: (t, e) for t, kind, *rest in events if kind == "final" for e in rest}
    first, written, shown, early = [], [], [], 0
    for n, (t, e) in finals.items():
        ended = t - e["lag"]
        begun = ended - max(0.0, e["seconds"] - 0.4)
        partials = [w for w, kind, *r in events if kind == "partial" and r[0]["number"] == n]
        drafts = [w for w, kind, *r in events if kind == "translated" and r[0]["number"] == n]
        whole = [w for w, kind, *r in events if kind == "translated" and r[0]["number"] == n and r[0]["final"]]
        first.append(min([*partials, t]) - begun)
        written.append(e["lag"])
        if whole:
            shown.append(whole[0] - ended)
            early += drafts[0] < whole[0]
    cost = [e["cost"] for t, k, *r in events if k == "partial" for e in r]
    return {"câu": len(finals), "chữ đầu tiên": first, "chép xong": written, "dịch xong": shown,
            "câu có bản dịch sớm": early, "một lần chép dở": cost}


def pair(values) -> str:
    return f"{percentile(values, .5):.2f} / {percentile(values, .95):.2f}" if values else "-"


def volume(muted: bool | None = None) -> bool:
    """Đang tắt tiếng hay không; có tham số thì đặt lại."""
    if muted is not None:
        subprocess.run(["osascript", "-e", f"set volume output muted {str(muted).lower()}"], check=True)
    said = subprocess.run(["osascript", "-e", "output muted of (get volume settings)"], capture_output=True, text=True)
    return said.stdout.strip() == "true"


def open_app(bundle: str) -> App:
    """Mở bản Màn Dịch để đo. bundle: Màn Dịch.app đã có quyền, khi mã đang nằm ở một git worktree khác."""
    if not bundle:
        return App()
    run.APP, run.code_at = Path(bundle), lambda _: HERE.parent
    return App("worktree")


def listen(app, chrome, args) -> dict:
    chrome.js("window.v=document.querySelector('video');v.muted=false;v.volume=1;1")
    seek(chrome, args.start)
    app.ask("speech", wait=60, engine=args.engine, language=args.language, names=args.names)
    for _ in range(120):
        state = app.ask("speech_state")
        if state["failed"]:
            raise SystemExit(state["failed"])
        if "ready" in state["kinds"]:
            break
        time.sleep(0.25)
    chrome.js("v.play().then(()=>1)")
    end = time.time() + args.length + 20
    while time.time() < end and chrome.js("v.currentTime") < args.start + args.length:
        time.sleep(0.3)
    chrome.js("v.pause()")
    time.sleep(4)
    return app.ask("speech_stop")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("name")
    parser.add_argument("--clip", default="phim")
    parser.add_argument("--start", type=float, default=0)
    parser.add_argument("--length", type=float, default=120)
    parser.add_argument("--language", default="", help='tên theo model, ví dụ "Chinese"; bỏ trống là tự nhận ra')
    parser.add_argument("--names", default="")
    parser.add_argument("--engine", default="local")
    parser.add_argument("--again", action="store_true")
    parser.add_argument("--loud", action="store_true")
    parser.add_argument("--app", default="", help="Màn Dịch.app của thư mục chính, khi chạy từ một git worktree")
    args = parser.parse_args()
    if locked():
        raise SystemExit("Màn hình đang khoá hoặc tắt nên không phát video được. Mở khoá máy rồi chạy lại.")
    clip = next(c for c in json.loads(CLIPS.read_text())["clips"] if c["id"] == args.clip)
    truth = [t for _, _, t in json.loads((DATA / "truth" / f"{args.clip}.json").read_text())]
    was_muted = volume()
    app, chrome, results = open_app(args.app), Chrome("about:blank", sound=True), {}
    try:
        open_video(chrome, clip["file"])
        if not args.loud:
            volume(True)
        result = listen(app, chrome, args)
        volume(was_muted)
        chrome.close()
        if args.again and any(e[1] == "final" for e in result["events"]):
            for model, language in (("qwen", ""), ("qwen", "Chinese"), ("whisper", ""), ("whisper", "Chinese")):
                results[f"{model} {language or 'tự nhận ra'}"] = app.ask("again", wait=300, model=model,
                                                                        language=language)["results"]
    finally:
        volume(was_muted)
        if chrome.process.poll() is None:
            chrome.close()
        app.close()
    finals = [e[2] for e in result["events"] if e[1] == "final"]
    d = delays(result["events"])
    print(f"Tiếng to nhất {result['loudest']:.3f}, {d['câu']} câu, bộ nhớ {result['memory'] / 1e9:.1f} GB, "
          f"CPU {result['cpu'] / result['wall']:.0%}")
    for key in ("chữ đầu tiên", "chép xong", "dịch xong", "một lần chép dở"):
        print(f"{key}: {pair(d[key])} giây (p50 / p95)")
    print(f"câu có bản dịch sớm: {d['câu có bản dịch sớm']}")
    results = {"trực tiếp": finals, **results}
    scores = {}
    for name, items in results.items():
        rate, lines = cer(truth, [x["text"] for x in items])
        speed = sum(x["seconds"] for x in items) / max(1e-6, sum(x["cost"] for x in items))
        scores[name] = {"cer": rate, "speed": speed, "lines": lines}
        print(f"{name}: CER {rate:.1%}, nhanh gấp {speed:.1f} lần tiếng nói, mỗi câu {pair([x['cost'] for x in items])}")
    RUNS.mkdir(parents=True, exist_ok=True)
    (RUNS / f"speech-{args.name}.json").write_text(json.dumps(
        {"args": vars(args), "run": result, "results": results, "scores": scores}, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
