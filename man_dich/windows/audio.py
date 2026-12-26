"""Tiếng đang phát ra loa hoặc tai nghe mặc định của Windows, lấy qua WASAPI."""
import ctypes
import queue
import threading
import time

import numpy as np

from ..capture import CaptureError
from ..speech.audio import RATE


class SystemAudio:
    """Nghe mọi app trên máy, không dùng micro. Tiếng chỉ nằm trong bộ nhớ, không ghi ra file."""

    START_TIMEOUT = 10.0
    CHECK = 1.0  # cứ chừng này giây xem người dùng có đổi loa không
    RETRIES = 5
    BUFFER = 2   # giây tiếng Windows giữ hộ khi app chưa kịp lấy

    def __init__(self):
        self._thread = None

    def start(self):
        self._chunks: queue.Queue = queue.Queue()
        self._stop, self._ready, self._problem = threading.Event(), threading.Event(), None
        self._thread = threading.Thread(target=self._listen, name="lay-tieng", daemon=True)
        self._thread.start()
        if not self._ready.wait(self.START_TIMEOUT):
            self.stop()
            raise CaptureError("Windows không cho nghe tiếng của máy kịp thời.")
        self._check()

    def _listen(self):
        try:
            # Nạp ở luồng này để phần COM của nó không đụng tới luồng giao diện, và trước CoInitializeEx
            # vì soundcard coi COM đã mở sẵn là lỗi.
            import soundcard

            ole32 = ctypes.WinDLL("ole32")
            ole32.CoInitializeEx(None, 0)  # mỗi luồng dùng WASAPI phải tự mở COM
            # Model đang chạy hết CPU thì luồng này vẫn phải kịp lấy tiếng, không thì mất chữ
            kernel32 = ctypes.WinDLL("kernel32")
            kernel32.GetCurrentThread.restype = ctypes.c_void_p
            kernel32.SetThreadPriority(ctypes.c_void_p(kernel32.GetCurrentThread()), 15)
            try:
                self._keep_listening(soundcard)
            finally:
                ole32.CoUninitialize()
        except Exception as e:
            self._problem = str(e) or type(e).__name__
            self._ready.set()

    def _keep_listening(self, soundcard):
        self._failures = 0
        while not self._stop.is_set():
            try:
                self._listen_to(soundcard)
            except RuntimeError:  # vừa rút tai nghe: lát sau Windows mới chuyển sang loa khác
                self._failures += 1
                if not self._ready.is_set() or self._failures > self.RETRIES:
                    raise
                self._stop.wait(0.5)

    def _listen_to(self, soundcard):
        """Nghe một loa tới khi người dùng đổi sang loa khác."""
        speaker = soundcard.default_speaker().id
        microphone = soundcard.get_microphone(speaker, include_loopback=True)
        with microphone.recorder(samplerate=RATE, blocksize=RATE * self.BUFFER) as recorder:
            self._ready.set()
            checked = time.monotonic()
            while not self._stop.is_set():
                samples = recorder.record(None)  # máy im lặng thì trả về toàn số 0
                if len(samples):
                    self._failures = 0
                    self._chunks.put(samples.mean(axis=1, dtype=np.float32))
                if time.monotonic() - checked >= self.CHECK:
                    checked = time.monotonic()
                    if soundcard.default_speaker().id != speaker:
                        return

    def _check(self):
        if self._problem:
            raise CaptureError(f"Không nghe được tiếng của máy: {self._problem}")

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
        thread, self._thread = self._thread, None
        if thread:
            self._stop.set()
            thread.join(1)
