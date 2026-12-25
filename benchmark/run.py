"""Phát từng đoạn video, cho Màn Dịch dịch trực tiếp và ghi lại mọi sự kiện.

    .venv/bin/python benchmark/run.py TEN_LUOT [--engine local] [--only id,id]

Kết quả thô nằm ở benchmark/data/runs/TEN_LUOT/<đoạn>.json. Các đoạn chạy lần
lượt vì dùng chung một màn hình.
"""
import argparse
import http.server
import json
import subprocess
import threading
import time
from functools import partial

from chrome import Chrome
from common import CLIPS, DATA, HERE, RUNS, parse_srt, window

APP = HERE.parent / "Màn Dịch.app"
STRIP = (0.70, 0.29)  # dải phụ đề: bắt đầu ở 70% chiều cao khung hình, cao 29%


class App:
    """Nói chuyện với phần live.py trong app qua hai file."""

    def __init__(self):
        if subprocess.run(["pgrep", "-f", "--", "-m man_dich"], capture_output=True).stdout:
            raise SystemExit("Hãy thoát Màn Dịch trước khi chấm điểm.")
        subprocess.run(["open", "-g", "--env", "MANDICH_BENCH=1", str(APP)], check=True)
        time.sleep(4)

    def ask(self, op: str, wait: float = 20, **data):
        me = str(time.time())
        RUNS.mkdir(parents=True, exist_ok=True)
        tmp = RUNS / "cmd.tmp"
        tmp.write_text(json.dumps({"id": me, "op": op, **data}))
        tmp.replace(RUNS / "cmd.json")
        end = time.time() + wait
        while time.time() < end:
            time.sleep(0.05)
            try:
                reply = json.loads((RUNS / "reply.json").read_text())
            except (OSError, ValueError):
                continue
            if reply["id"] == me:
                if "error" in reply:
                    raise RuntimeError(reply["error"])
                return reply
        raise TimeoutError(op)

    def close(self):
        subprocess.run(["pkill", "-TERM", "-f", "--", "-m man_dich"])


def serve():
    class Quiet(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *args):
            pass

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), partial(Quiet, directory=str(HERE)))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return f"http://127.0.0.1:{server.server_port}/player.html"


def play(clip, chrome, app, engine):
    start, length = clip["start"], clip["length"]
    cues = window(parse_srt((DATA / "subs" / f"{clip['file']}.{clip['subtitle']}.srt").read_bytes()), start, length)
    url = json.loads((DATA / "videos.json").read_text())[clip["file"]]
    data = {**clip, "url": url, "cues": [[c.start, c.end, c.text] for c in cues]}
    chrome.js(f"load({json.dumps(data)})")
    for _ in range(120):
        s = chrome.js("state()")
        if s["error"]:
            raise RuntimeError(s["error"])
        if s["ready"] >= 4:
            break
        time.sleep(0.5)
    else:
        raise TimeoutError("video chưa tải xong")
    x, y = s["origin"][0] + s["stage"][0], s["origin"][1] + s["stage"][1]
    w, h = s["stage"][2:]
    rect = [round(x), round(y + h * STRIP[0]), round(w), round(h * STRIP[1])]
    app.ask("start", rect=rect, chrome=chrome.process.pid, engine=engine)
    time.sleep(0.7)
    chrome.js("v.play().then(()=>1)")
    end = time.time() + length * 2 + 30
    while time.time() < end and chrome.js("v.currentTime") < start + length + 1:
        time.sleep(0.3)
    time.sleep(3)  # để câu cuối kịp dịch xong
    chrome.js("v.pause()")
    result = app.ask("stop")
    return {"clip": clip["id"], "engine": engine, "rect": rect, "cues": data["cues"], "shown": chrome.js("log"),
            **result}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("name")
    parser.add_argument("--engine", default="local")
    parser.add_argument("--only", default="")
    args = parser.parse_args()
    only = set(filter(None, args.only.split(",")))
    clips = [c for c in json.loads(CLIPS.read_text())["clips"]
             if (c["id"] in only if only else c["set"] == "A")]
    out = RUNS / args.name
    out.mkdir(parents=True, exist_ok=True)
    app, chrome = App(), Chrome(serve())
    try:
        time.sleep(1)
        for clip in clips:
            try:
                r = play(clip, chrome, app, args.engine)
            except (RuntimeError, TimeoutError) as e:
                print(clip["id"], "HỎNG", e, flush=True)
                continue
            (out / f"{clip['id']}.json").write_text(json.dumps(r, ensure_ascii=False))
            kinds = [e[1] for e in r["events"]]
            print(clip["id"], len(r["cues"]), "câu,", {k: kinds.count(k) for k in sorted(set(kinds))},
                  f"CPU {r['cpu'] / r['wall']:.0%}", flush=True)
    finally:
        chrome.close()
        app.close()


if __name__ == "__main__":
    main()
