"""Nhận dạng bằng các model Hugging Face tương thích Transformers ASR pipeline."""
import threading

import numpy as np

from .asr import Heard, SpeechError


class HuggingFaceASR:
    SLOW = True

    def __init__(self, repo="openai/whisper-small"):
        self.repo = repo.strip()
        self._pipe = None
        self._lock = threading.Lock()

    @property
    def loaded(self):
        return self._pipe is not None

    def missing(self):
        try:
            import transformers  # noqa: F401
            import torch  # noqa: F401
        except ImportError:
            return ["torch và transformers"]
        return []

    def load(self):
        with self._lock:
            if self._pipe is not None:
                return
            try:
                from transformers import pipeline
                self._pipe = pipeline("automatic-speech-recognition", model=self.repo, device="auto")
            except Exception as e:
                raise SpeechError(f"Không mở được model Hugging Face {self.repo}: {e}") from e

    def unload(self):
        with self._lock:
            self._pipe = None

    def transcribe(self, audio: np.ndarray, language="", hint="", before=None, stop=lambda: False):
        if self._pipe is None:
            self.load()
        if stop():
            return Heard()
        try:
            result = self._pipe({"raw": np.asarray(audio, np.float32), "sampling_rate": 16000})
        except Exception as e:
            raise SpeechError(f"Model Hugging Face {self.repo} gặp lỗi: {e}") from e
        text = str(result.get("text", "")).strip()
        return Heard(text, language if text else "")
