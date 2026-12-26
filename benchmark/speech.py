"""Đo phần nghe giọng nói: phát video có tiếng rồi so lời chép với phụ đề cùng ngôn ngữ.

    .venv/bin/python benchmark/speech.py TEN_LUOT [--clips en-phim,kiem-ja] [--model whisper]
        [--language Chinese] [--again]

--model: model nghe dùng trong app lúc phát video.
--again: chép lại đúng các câu đó bằng cả hai model nghe lúc máy rảnh để so với nhau.
Loa của máy được tắt tiếng trong lúc đo rồi trả lại như cũ; thêm --loud để nghe thấy.
Tính theo chữ (CER) với tiếng Trung, Nhật, Quảng Đông, Thái; theo từ (WER) với tiếng khác. Phụ đề
không phải lúc nào cũng khớp từng chữ với lời nói, nên tỉ lệ sai gồm cả chỗ khác nhau đó.
Video có phụ đề là bản dịch từ tiếng khác thì không dùng để đo ở đây.
"""
import argparse
import json
import subprocess
import time
import unicodedata
from pathlib import Path

import run
from chrome import Chrome
from common import CLIPS, DATA, HERE, RUNS, one_line, parse_srt, percentile, window
from run import App, locked, serve
from youtube import open_video, seek


BY_CHARACTER = ("zh", "ja", "yue", "th")


def units(text: str, lang: str) -> list[str]:
    """Các chữ hoặc các từ để đem so: bỏ dấu câu, chữ phồn thể đổi sang giản thể."""
    text = unicodedata.normalize("NFKC", text).casefold()
    if lang in ("zh", "yue"):
        try:
            from Foundation import NSString

            text = str(NSString.stringWithString_(text).stringByApplyingTransform_reverse_("Hant-Hans", False) or text)
        except ImportError:
            pass
    if lang in BY_CHARACTER:
        return [c for c in text if c.isalnum()]
    words = "".join(c if c.isalnum() else "" if c in "'’" else " " for c in text)
    return words.split()


def align(truth: list, heard) -> list[dict]:
    """Số chữ sai của từng câu đáp án. Phần thừa trước câu đầu và sau câu cuối không tính."""
    ref = [x for line in truth for x in line]
    owner = [n for n, line in enumerate(truth) for _ in line]
    rows = [[0] * (len(heard) + 1)]
    for i, x in enumerate(ref, 1):
        last, row = rows[-1], [i]
        for j, y in enumerate(heard, 1):
            row.append(min(last[j] + 1, row[-1] + 1, last[j - 1] + (x != y)))
        rows.append(row)
    result = [{"text": list(t), "heard": [], "errors": 0} for t in truth]
    i, j = len(ref), min(range(len(heard) + 1), key=lambda k: rows[-1][k])
    while i:
        line = result[owner[i - 1]]
        if j and rows[i][j] == rows[i - 1][j - 1] + (ref[i - 1] != heard[j - 1]):
            line["errors"] += ref[i - 1] != heard[j - 1]
            line["heard"].insert(0, heard[j - 1])
            i, j = i - 1, j - 1
        elif rows[i][j] == rows[i - 1][j] + 1:
            line["errors"] += 1
            i -= 1
        else:
            line["errors"] += 1
            line["heard"].insert(0, heard[j - 1])
            j -= 1
    return result


def score(truth: list[str], texts: list[str], lang: str) -> dict:
    lines = align([units(t, lang) for t in truth], units(" ".join(texts), lang))
    gap = "" if lang in BY_CHARACTER else " "
    return {"errors": sum(ln["errors"] for ln in lines), "total": sum(len(ln["text"]) for ln in lines),
            "lines": [{"text": gap.join(ln["text"]), "heard": gap.join(ln["heard"]), "errors": ln["errors"]}
                      for ln in lines]}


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


def open_clip(chrome, clip) -> list[str]:
    """Mở video, dừng ở đầu đoạn; trả về các câu đáp án."""
    if clip["set"] == "B":
        open_video(chrome, clip["file"])
        seek(chrome, clip["start"])
        return [t for _, _, t in json.loads((DATA / "truth" / f"{clip['id']}.json").read_text())]
    srt = (DATA / "subs" / f"{clip['file']}.{clip['subtitle']}.srt").read_bytes()
    cues = window(parse_srt(srt), clip["start"], clip["length"])
    chrome.call("Page.navigate", url=serve())
    time.sleep(1.5)
    style = {"size": 32, "color": "#ffffff", "effect": "outline"}
    url = json.loads((DATA / "videos.json").read_text())[clip["file"]]
    chrome.js(f"load({json.dumps({'style': style, **clip, 'url': url, 'cues': []})})")
    for _ in range(120):
        state = chrome.js("state()")
        if state["error"]:
            raise RuntimeError(state["error"])
        if state["ready"] >= 4:
            return [one_line(c.text) for c in cues]
        time.sleep(0.5)
    raise TimeoutError("video chưa tải xong")


def listen(app, chrome, clip, args) -> dict:
    chrome.js("window.film=document.querySelector('video');film.muted=false;film.volume=1;1")
    app.ask("speech", wait=60, engine=args.engine, model=args.model, language=args.language, names=args.names)
    for _ in range(120):
        state = app.ask("speech_state")
        if state["failed"]:
            raise SystemExit(state["failed"])
        if "ready" in state["kinds"]:
            break
        time.sleep(0.25)
    chrome.js("film.play().then(()=>1)")
    end = time.time() + clip["length"] + 20
    while time.time() < end and chrome.js("film.currentTime") < clip["start"] + clip["length"]:
        time.sleep(0.3)
    chrome.js("film.pause()")
    time.sleep(4)
    return app.ask("speech_stop")


def report(clip, truth, result, again) -> dict:
    finals = [e[2] for e in result["events"] if e[1] == "final"]
    d = delays(result["events"])
    kind = "CER" if clip["lang"] in BY_CHARACTER else "WER"
    print(f"\n## {clip['id']} ({clip['lang']})\nTiếng to nhất {result['loudest']:.3f}, {d['câu']} câu, bộ nhớ cao nhất "
          f"{result['memory'] / 1e9:.1f} GB, CPU {result['cpu'] / result['wall']:.0%}, "
          f"{d['câu có bản dịch sớm']} câu có bản dịch sớm, {len(d['dịch xong'])} câu có bản dịch cả câu")
    for key in ("chữ đầu tiên", "chép xong", "dịch xong", "một lần chép dở"):
        print(f"{key}: {pair(d[key])} giây (p50 / p95)")
    scores = {}
    for name, items in {"trực tiếp": finals, **again}.items():
        scores[name] = s = score(truth, [x["text"] for x in items], clip["lang"])
        speed = sum(x["seconds"] for x in items) / max(1e-6, sum(x["cost"] for x in items))
        print(f"{name}: {kind} {s['errors']}/{s['total']} = {s['errors'] / s['total']:.1%}, nhanh gấp {speed:.1f} lần "
              f"tiếng nói, mỗi câu {pair([x['cost'] for x in items])}", flush=True)
    return {"clip": clip, "run": result, "again": again, "scores": scores}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("name")
    parser.add_argument("--clips", default="en-phim,en-hoathinh,moi-en,kiem-ja")
    parser.add_argument("--start", type=float, help="thay cho giờ bắt đầu ghi trong clips.json")
    parser.add_argument("--length", type=float)
    parser.add_argument("--model", default="qwen", choices=("qwen", "whisper"))
    parser.add_argument("--language", default="", help='tên theo model, ví dụ "Chinese"; bỏ trống là tự nhận ra')
    parser.add_argument("--names", default="")
    parser.add_argument("--engine", default="local")
    parser.add_argument("--again", action="store_true")
    parser.add_argument("--loud", action="store_true")
    parser.add_argument("--app", default="", help="Màn Dịch.app của thư mục chính, khi chạy từ một git worktree")
    args = parser.parse_args()
    if locked():
        raise SystemExit("Màn hình đang khoá hoặc tắt nên không phát video được. Mở khoá máy rồi chạy lại.")
    known = {c["id"]: c for c in json.loads(CLIPS.read_text())["clips"]}
    clips = [{"start": 0, "length": 120, **known[i],
              **{k: v for k in ("start", "length") if (v := getattr(args, k)) is not None}}
             for i in args.clips.split(",")]
    was_muted = volume()
    app, chrome, reports = open_app(args.app), Chrome("about:blank", sound=True), []
    try:
        for clip in clips:
            truth = open_clip(chrome, clip)
            if not args.loud:
                volume(True)
            result = listen(app, chrome, clip, args)
            volume(was_muted)
            heard = any(e[1] == "final" for e in result["events"])
            again = {model: app.ask("again", wait=300, model=model, language=args.language)["results"]
                     for model in ("qwen", "whisper") if args.again and heard}
            reports.append(report(clip, truth, result, again))
    finally:
        volume(was_muted)
        chrome.close()
        app.close()
    RUNS.mkdir(parents=True, exist_ok=True)
    (RUNS / f"speech-{args.name}.json").write_text(json.dumps(reports, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
