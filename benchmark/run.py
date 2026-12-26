"""Phát từng đoạn video, cho Màn Dịch dịch trực tiếp và ghi lại mọi sự kiện.

    .venv/bin/python benchmark/run.py TEN_LUOT [--engine local] [--only id,id] [--code COMMIT]

Kết quả thô nằm ở benchmark/data/runs/TEN_LUOT/<đoạn>.json. Các đoạn chạy lần
lượt vì dùng chung một màn hình. Màn Dịch đang mở để dùng vẫn cứ để mở: phần chấm
điểm là một bản chạy riêng. --code chạy app theo một commit cũ mà không đụng tới
thư mục man_dich hiện tại.
"""
import argparse
import http.server
import json
import os
import signal
import subprocess
import tarfile
import threading
import time
from functools import partial
from io import BytesIO

import Quartz
from chrome import Chrome
from common import CLIPS, DATA, HERE, RUNS, parse_srt, window
from youtube import open_video, seek, strip_box

APP = HERE.parent / "Màn Dịch.app"
STRIP = (0.70, 0.29)  # dải phụ đề: bắt đầu ở 70% chiều cao khung hình, cao 29%


def app_pids() -> set[int]:
    found = subprocess.run(["pgrep", "-f", "--", "-m man_dich"], capture_output=True, text=True).stdout
    return {int(p) for p in found.split()}


def code_at(commit: str):
    """Chép man_dich của một commit ra thư mục riêng trong benchmark/data."""
    folder = DATA / "code" / commit
    if not (folder / "man_dich").exists():
        packed = subprocess.run(["git", "-C", str(HERE.parent), "archive", commit, "man_dich"],
                                capture_output=True, check=True).stdout
        with tarfile.open(fileobj=BytesIO(packed)) as tar:
            tar.extractall(folder, filter="data")
    return folder


class App:
    """Nói chuyện với phần live.py trong app qua hai file."""

    def __init__(self, commit: str = ""):
        home = DATA / "home"  # cài đặt riêng, không đụng tới cài đặt người dùng
        home.mkdir(parents=True, exist_ok=True)
        env = {"MANDICH_BENCH": "1", "MANDICH_HOME": home}
        self.code = code_at(commit) if commit else HERE.parent
        if commit:
            env |= {"PYTHONSAFEPATH": "1", "PYTHONPATH": f"{self.code}:{HERE.parent}",
                    "MANDICH_MODELS": HERE.parent / "models"}
        before = app_pids()
        subprocess.run(["open", "-n", "-g", *(x for k, v in env.items() for x in ("--env", f"{k}={v}")), str(APP)],
                       check=True)
        time.sleep(4)
        self.pids = app_pids() - before
        if len(self.pids) != 1:
            raise SystemExit(f"Không mở được bản Màn Dịch để chấm điểm: {self.pids}")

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
        for pid in self.pids & app_pids():  # chỉ tắt bản do mình mở
            os.kill(pid, signal.SIGTERM)


def serve():
    class Quiet(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *args):
            pass

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), partial(Quiet, directory=str(HERE)))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return f"http://127.0.0.1:{server.server_port}/player.html"


def start_app(app, rect, chrome, engine):
    running = app.ask("start", rect=rect, chrome=chrome.process.pid, engine=engine)["code"]
    if running != str(app.code):
        raise SystemExit(f"App đang chạy mã ở {running}, không phải {app.code}")
    time.sleep(0.7)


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
    start_app(app, rect, chrome, engine)
    chrome.js("v.play().then(()=>1)")
    end = time.time() + length * 2 + 30
    while time.time() < end and chrome.js("v.currentTime") < start + length + 1:
        time.sleep(0.3)
    time.sleep(3)  # để câu cuối kịp dịch xong
    chrome.js("v.pause()")
    result = app.ask("stop")
    return {"clip": clip["id"], "engine": engine, "rect": rect, "cues": data["cues"], "shown": chrome.js("log"),
            **result}


def play_youtube(clip, chrome, app, engine):
    """Như play(), nhưng giờ hiện của từng câu suy ra từ đồng hồ của video."""
    start, length = clip["start"], clip["length"]
    cues = json.loads((DATA / "truth" / f"{clip['id']}.json").read_text())
    info = open_video(chrome, clip["file"])
    seek(chrome, start)
    time.sleep(3)  # chờ các nút của trình phát tự ẩn
    box = strip_box(info["box"], clip["strip"])
    rect = [round(info["origin"][0] + box[0]), round(info["origin"][1] + box[1]), round(box[2]), round(box[3])]
    chrome.js("""window.clock=[];window.clockTimer=setInterval(()=>{
      clock.push([Date.now()/1000,document.querySelector('video').currentTime])},50);1""")
    start_app(app, rect, chrome, engine)
    chrome.js("document.querySelector('video').play().then(()=>1)")
    end = time.time() + length * 2 + 30
    while time.time() < end and chrome.js("document.querySelector('video').currentTime") < start + length:
        time.sleep(0.3)
    chrome.js("document.querySelector('video').pause()")
    time.sleep(2)
    result = app.ask("stop")
    clock = chrome.js("clearInterval(clockTimer),clock")
    when = lambda t: next((w for w, v in clock if v >= t), None)  # noqa: E731
    shown = []
    for i, (a, b, _) in enumerate(cues):
        if when(a) is not None:
            shown += [[i, when(a), a]] + ([[-1, when(b), b]] if when(b) is not None else [])
    return {"clip": clip["id"], "engine": engine, "rect": rect, "cues": cues, "shown": shown, **result}


def locked() -> bool:
    session = Quartz.CGSessionCopyCurrentDictionary() or {}
    return bool(session.get("CGSSessionScreenIsLocked")) or bool(Quartz.CGDisplayIsAsleep(Quartz.CGMainDisplayID()))


def idle() -> float:
    """Số giây từ lần cuối có người chạm bàn phím hoặc chuột."""
    return Quartz.CGEventSourceSecondsSinceLastEventType(
        Quartz.kCGEventSourceStateHIDSystemState, Quartz.kCGAnyInputEventType)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("name")
    parser.add_argument("--engine", default="local")
    parser.add_argument("--only", default="")
    parser.add_argument("--code", default="", help="chạy app theo mã của commit này")
    args = parser.parse_args()
    only = set(filter(None, args.only.split(",")))
    clips = [c for c in json.loads(CLIPS.read_text())["clips"]
             if (c["id"] in only if only else c["set"] in "AB" and c.get("start") is not None)]
    out = RUNS / args.name
    out.mkdir(parents=True, exist_ok=True)
    if locked():
        raise SystemExit("Màn hình đang khoá hoặc tắt nên không phát video được. Mở khoá máy rồi chạy lại.")
    awake = subprocess.Popen(["caffeinate", "-d", "-w", str(os.getpid())])  # giữ màn hình sáng tới khi chạy xong
    app, page = App(args.code), serve()
    chrome = Chrome(page)
    try:
        time.sleep(1)
        todo = [(clip, 1) for clip in clips]
        while todo:
            clip, attempt = todo.pop(0)
            began = time.time()
            try:
                if clip["set"] == "B":
                    r = play_youtube(clip, chrome, app, args.engine)
                else:
                    if chrome.js("location.href") != page:
                        chrome.call("Page.navigate", url=page)
                        time.sleep(1.5)
                    r = play(clip, chrome, app, args.engine)
            except (RuntimeError, TimeoutError) as e:
                print(clip["id"], "HỎNG", e, flush=True)
                continue
            kinds = [e[1] for e in r["events"]]
            r["touched"] = idle() < time.time() - began  # có người dùng máy trong lúc đo
            if "blocked" in kinds and attempt < 4:
                print(clip["id"], "bị che bởi", {e[2] for e in r["events"] if e[1] == "blocked"},
                      "nên bỏ lượt này và chạy lại sau", flush=True)
                time.sleep(20)
                todo.append((clip, attempt + 1))
                continue
            (out / f"{clip['id']}.json").write_text(json.dumps(r, ensure_ascii=False))
            print(clip["id"], len(r["cues"]), "câu,", {k: kinds.count(k) for k in sorted(set(kinds))},
                  f"CPU {r['cpu'] / r['wall']:.0%}", "có người dùng máy" if r["touched"] else "", flush=True)
    finally:
        chrome.close()
        app.close()
        awake.terminate()


if __name__ == "__main__":
    main()
