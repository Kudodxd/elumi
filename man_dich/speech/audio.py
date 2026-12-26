"""Tiếng đang phát trên máy, lấy qua chương trình helpers/system_audio.swift."""
import json
import queue
import subprocess
import threading
import time
from pathlib import Path

import numpy as np

from ..capture import CaptureError, PermissionMissing
from ..config import PROJECT_DIR
from ..swift import BuildError, built

SOURCE = PROJECT_DIR / "helpers" / "system_audio.swift"
RATE = 16000
_DENIED = -3801  # SCStreamError.userDeclined


class SystemAudio:
    """Nghe mọi app trên máy, không dùng micro. Tiếng chỉ nằm trong bộ nhớ, không ghi ra file."""

    START_TIMEOUT = 10.0

    def __init__(self, source: Path = SOURCE, command=None):
        self.source, self._command = source, command
        self._process = None

    def start(self):
        try:
            command = self._command or [str(built(self.source))]
        except BuildError as e:
            raise CaptureError(f"Không biên dịch được phần nghe tiếng: {e}") from e
        self._process = p = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                             stderr=subprocess.PIPE)
        self._chunks: queue.Queue = queue.Queue()
        self._problem, self._ready = None, threading.Event()
        threading.Thread(target=self._read_messages, args=(p,), daemon=True).start()
        threading.Thread(target=self._read_samples, args=(p, self._chunks), daemon=True).start()
        if not self._ready.wait(self.START_TIMEOUT):
            self.stop()
            raise CaptureError("macOS không cho nghe tiếng của máy kịp thời.")
        self._check()

    def _read_messages(self, process):
        for line in process.stderr:
            try:
                message = json.loads(line)
            except ValueError:
                continue  # dòng ghi chú của chính macOS
            if "error" in message:
                self._problem = message
            self._ready.set()
        self._problem = self._problem or {"error": "phần nghe tiếng đã dừng"}
        self._ready.set()

    @staticmethod
    def _read_samples(process, chunks):
        rest = b""
        while data := process.stdout.read1(65536):
            data = rest + data
            whole = len(data) - len(data) % 4
            rest = data[whole:]
            if whole:
                chunks.put(np.frombuffer(data[:whole], np.float32))

    def _check(self):
        if self._problem:
            if self._problem.get("code") == _DENIED:
                raise PermissionMissing()
            raise CaptureError(f"Không nghe được tiếng của máy: {self._problem['error']}")

    def read(self, timeout: float = 0.2) -> np.ndarray:
        """Các mẫu mới; mảng rỗng nếu hết giờ chờ mà máy chưa đưa gì."""
        try:
            parts = [self._chunks.get(timeout=timeout)]
        except queue.Empty:
            self._check()
            return np.zeros(0, np.float32)
        while not self._chunks.empty():
            parts.append(self._chunks.get())
        return np.concatenate(parts)

    def stop(self):
        p, self._process = self._process, None
        if p is None:
            return
        p.stdin.close()  # chương trình tự thoát khi stdin đóng
        try:
            p.wait(1)
        except subprocess.TimeoutExpired:
            p.kill()
            p.wait()


class Steady:
    """Bù khoảng lặng khi máy ngừng đưa tiếng (tạm dừng video), để câu dở được kết thúc."""

    GAP = 0.3

    def __init__(self, source, clock=time.monotonic):
        self.source, self._clock = source, clock
        self._last = clock()

    def read(self, timeout: float = 0.1) -> np.ndarray:
        samples = self.source.read(timeout)
        now = self._clock()
        if len(samples) == 0:
            if now - self._last < self.GAP:
                return samples
            samples = np.zeros(int((now - self._last) * RATE), np.float32)
        self._last = now
        return samples
