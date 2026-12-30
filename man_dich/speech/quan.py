"""Nhận dạng tiếng Việt bằng QUAN-Transcribe qua package chính chủ."""
import threading
import os

import numpy as np

from .asr import Heard, SpeechError


class QuanModel:
    SLOW = True

    def __init__(self, repo="qnguyen3/QUAN-Transcribe-1.0", token=None):
        self.repo = repo
        self.token = token
        self._model = None
        self._lock = threading.Lock()

    @property
    def loaded(self):
        return self._model is not None

    def missing(self):
        try:
            import quan_transcribe  # noqa: F401
        except ImportError:
            return ["package quan-transcribe"]
        return []

    def load(self):
        with self._lock:
            if self._model is not None:
                return
            try:
                if self.token and not os.environ.get("HF_TOKEN"):
                    # QUAN loads both its checkpoint and gated EmbeddingGemma base via Hub.
                    os.environ["HF_TOKEN"] = self.token
                from quan_transcribe import QuanTranscribe
                self._model = QuanTranscribe.from_pretrained(self.repo)
            except Exception as e:
                raise SpeechError(f"Không mở được QUAN-Transcribe: {e}. Hãy chấp nhận điều kiện model trên Hugging Face.") from e

    def unload(self):
        with self._lock:
            self._model = None

    def transcribe(self, audio: np.ndarray, language="", hint="", before=None, stop=lambda: False):
        if self._model is None:
            self.load()
        with self._lock:
            if stop():
                return Heard()
            try:
                text = self._model.transcribe(np.asarray(audio, np.float32), sample_rate=16000)
            except Exception as e:
                raise SpeechError(f"QUAN-Transcribe gặp lỗi: {e}") from e
        if isinstance(text, list):
            text = " ".join(map(str, text))
        return Heard(str(text).strip(), "Vietnamese" if text else "")
