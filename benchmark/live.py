"""Phần chạy bên trong Màn Dịch khi chấm điểm (mở app với MANDICH_BENCH=1).

Chỉ chụp khi cửa sổ Chrome chấm điểm phủ kín vùng đang đo; có cửa sổ khác đè
lên thì bỏ khung hình đó và ghi lại, không chụp cửa sổ khác.
"""
import json
import os
import resource
import struct
import subprocess
import threading
import time

import cv2
import Quartz
from PySide6.QtCore import QRect, QTimer

from man_dich.capture import CaptureError, Rect
from man_dich.config import PROJECT_DIR, Settings
from man_dich.textutil import lines_to_text
from man_dich.translators import ENGINES, make_translator

from .common import DATA, HERE, RUNS


def blocker(r: Rect, chrome: int) -> str | None:
    """Tên cửa sổ che vùng r, hoặc None khi cửa sổ Chrome chấm điểm nằm trên cùng."""
    windows = Quartz.CGWindowListCopyWindowInfo(Quartz.kCGWindowListOptionOnScreenOnly, 0)
    for w in windows:
        owner = w["kCGWindowOwnerPID"]
        if owner == os.getpid() or w.get("kCGWindowAlpha", 1) == 0 or w["kCGWindowLayer"] > 2 ** 30:
            continue
        b = w["kCGWindowBounds"]
        x, y, x1, y1 = b["X"], b["Y"], b["X"] + b["Width"], b["Y"] + b["Height"]
        if x1 <= r.x or x >= r.x + r.w or y1 <= r.y or y >= r.y + r.h:
            continue
        if owner == chrome and x <= r.x and y <= r.y and x1 >= r.x + r.w and y1 >= r.y + r.h:
            return None
        return str(w.get("kCGWindowOwnerName"))
    return "không thấy cửa sổ chấm điểm"


class Guarded:
    def __init__(self, inner, chrome: int, log):
        self.inner, self.chrome, self.log, self.grabs = inner, chrome, log, 0

    def grab(self, r):
        frame = None
        why = blocker(r, self.chrome)
        if why is None:
            frame = self.inner.grab(r)
            self.grabs += 1
            why = blocker(r, self.chrome)
        if why is not None:
            self.log("blocked", why)
            raise CaptureError(f"Đang chấm điểm, bị che bởi: {why}")
        return frame


class TimedOcr:
    def __init__(self, inner, log):
        self.inner, self.log = inner, log

    def read(self, frame, *style):
        t = time.time()
        lines = self.inner.read(frame, *style)
        self.log("ocr", lines_to_text(lines), round((time.time() - t) * 1000, 1))
        return lines


def cpu_seconds() -> float:
    u = resource.getrusage(resource.RUSAGE_SELF)
    return u.ru_utime + u.ru_stime


class Bench:
    def __init__(self, controller):
        self.c, self.last, self.events = controller, None, []
        self.capturer = controller.capturer
        self.command = RUNS / "cmd.json"
        RUNS.mkdir(parents=True, exist_ok=True)
        if self.command.exists():
            self.last = self.command.read_text()  # lệnh cũ còn sót lại thì bỏ qua
        controller.window.hide()
        self.timer = QTimer(controller)
        self.timer.timeout.connect(self.poll)
        self.timer.start(50)

    def log(self, kind, *data):
        self.events.append([time.time(), kind, *data])

    def reply(self, **data):
        path = RUNS / "reply.json"
        path.with_suffix(".tmp").write_text(json.dumps({"id": self.id, **data}, ensure_ascii=False))
        path.with_suffix(".tmp").replace(path)

    def poll(self):
        try:
            raw = self.command.read_text()
        except OSError:
            return
        if raw == self.last:
            return
        self.last, cmd = raw, json.loads(raw)
        self.id = cmd["id"]
        try:
            getattr(self, "do_" + cmd["op"])(cmd)
        except Exception as e:
            self.reply(error=repr(e))

    def do_start(self, cmd):
        """Dịch trực tiếp như người dùng bấm nút, có ghi giờ từng bước."""
        settings = Settings(engine=cmd["engine"])
        if ENGINES[settings.engine].prepare:
            ENGINES[settings.engine].prepare()
        self.events, c = [], self.c
        c.capturer = self.guarded = Guarded(self.capturer, cmd["chrome"], self.log)
        c.start_live(QRect(*cmd["rect"]), make_translator(settings))
        s = c.session
        s.ocr, submit = TimedOcr(s.ocr, self.log), s._submit

        def logged(text):
            self.log("commit" if text else "blank", text)
            submit(text)

        s._submit = logged
        s.translated.connect(lambda a, b: self.log("translated", a, b))
        s.untranslated.connect(lambda a, why: self.log("untranslated", a, why))
        s.failed.connect(lambda m, fatal: self.log("failed", m, fatal))
        self.started, self.cpu = time.time(), cpu_seconds()
        self.reply(code=str(PROJECT_DIR))

    def do_stop(self, cmd):
        wall, cpu = time.time() - self.started, cpu_seconds() - self.cpu
        self.c.stop_live()
        self.c.capturer = self.capturer
        self.reply(events=self.events, grabs=self.guarded.grabs, wall=wall, cpu=cpu)

    def do_record(self, cmd):
        """Lưu ảnh dải phụ đề đều đặn để đọc bằng mắt, độc lập với phần nhận dạng."""
        folder = RUNS.parent / "frames" / cmd["name"]
        folder.mkdir(parents=True, exist_ok=True)
        self.events = []
        guard, rect, me = Guarded(self.capturer, cmd["chrome"], self.log), Rect(*cmd["rect"]), self.id
        times = []

        def work():
            end, i = time.time() + cmd["seconds"], 0
            while time.time() < end:
                t = time.time()
                try:
                    cv2.imwrite(str(folder / f"{i:04d}.jpg"), guard.grab(rect), [cv2.IMWRITE_JPEG_QUALITY, 90])
                    times.append([i, t])
                except CaptureError:
                    pass
                i += 1
                time.sleep(max(0, t + cmd["every"] - time.time()))
            self.id = me
            self.reply(times=times, events=self.events)

        threading.Thread(target=work, daemon=True).start()


    # Giọng nói

    def do_speech(self, cmd):
        """Dịch giọng nói như người dùng bấm nút. Tiếng chỉ giữ trong bộ nhớ để chép lại bằng model khác."""
        s, c = self.c.settings, self.c
        s.engine, s.speech_language, s.speech_show, s.names = cmd["engine"], cmd["language"], "both", cmd["names"]
        if ENGINES[s.engine].prepare:
            ENGINES[s.engine].prepare()
        self.events, self.spoken, self.loudest, c._translator = [], [], 0.0, None
        c.start_speech()
        session = c.session
        if session is None:
            raise RuntimeError(c.window.status.text())
        take, read = session._take, session.source.read

        def logged_take(utterances):
            self.spoken += [u.audio for u in utterances]
            take(utterances)

        def logged_read(timeout):
            samples = read(timeout)
            if len(samples):
                self.loudest = max(self.loudest, float(abs(samples).max()))
            return samples

        session._take, session.source.read = logged_take, logged_read
        session.probe = lambda kind, **data: self.log(kind, data)
        session.ready.connect(lambda: self.log("ready"))
        session.failed.connect(lambda m, fatal: self.log("failed", m, fatal))
        self.started, self.cpu = time.time(), cpu_seconds()
        self.reply(code=str(PROJECT_DIR))

    def do_speech_state(self, cmd):
        self.reply(kinds=[e[1] for e in self.events], loudest=self.loudest,
                   failed=[e[2] for e in self.events if e[1] == "failed"])

    def do_speech_stop(self, cmd):
        wall, cpu = time.time() - self.started, cpu_seconds() - self.cpu
        self.c.stop_live()
        self.reply(events=self.events, wall=wall, cpu=cpu, loudest=self.loudest,
                   memory=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)

    def do_again(self, cmd):
        """Chép lại đúng các câu vừa nghe, lúc máy rảnh, bằng Qwen3-ASR hoặc Whisper."""
        me, spoken = self.id, self.spoken

        def work():
            try:
                if cmd["model"] == "qwen":
                    results = list(self.qwen(spoken, cmd["language"]))
                else:
                    results = list(whisper(spoken, cmd["language"], cmd["model"] == "whisper-gon"))
                self.id = me
                self.reply(results=results)
            except Exception as e:
                self.id = me
                self.reply(error=repr(e))

        threading.Thread(target=work, daemon=True).start()

    def qwen(self, spoken, language):
        model = self.c.speech_model
        model.load()
        model.transcribe(spoken[0], language)  # lần đầu còn khởi động, không tính giờ
        for audio in spoken:
            t = time.time()
            heard = model.transcribe(audio, language)
            yield {"text": heard.text, "seconds": len(audio) / 16000, "cost": time.time() - t}
        model.unload()


def whisper(spoken, language, short):
    """Whisper chạy ở môi trường Python riêng; tiếng đi qua ống dẫn, không ghi ra file."""
    python = DATA / "whisper-venv" / "bin" / "python"
    p = subprocess.Popen([str(python), str(HERE / "whisper.py"), language, "gon" if short else ""],
                         stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    try:
        for i, audio in enumerate([spoken[0], *spoken]):
            p.stdin.write(struct.pack("<I", len(audio)) + audio.tobytes())
            p.stdin.flush()
            answer = json.loads(p.stdout.readline())
            if i:
                yield {**answer, "seconds": len(audio) / 16000}
    finally:
        p.stdin.close()
        p.wait(20)


def install(controller):
    controller.bench = Bench(controller)
