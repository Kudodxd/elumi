"""ASR streaming Zipformer từ model Sherpa-ONNX trên Hugging Face."""
import threading
from pathlib import Path

import numpy as np

from ..translators.local import model_path
from .asr import Heard, SpeechError


class SherpaASR:
    SLOW = True

    def __init__(self, repo="Kaisye/VietNote-Zipformer-78M-Streaming"):
        self.repo = repo.strip()
        self._recognizer = None
        self._lock = threading.Lock()

    @property
    def loaded(self):
        return self._recognizer is not None

    def missing(self):
        try:
            import sherpa_onnx  # noqa: F401
            import huggingface_hub  # noqa: F401
        except ImportError:
            return ["sherpa-onnx và huggingface_hub"]
        return []

    def load(self):
        with self._lock:
            if self._recognizer is not None:
                return
            try:
                from huggingface_hub import snapshot_download
                import sherpa_onnx
                folder = Path(snapshot_download(self.repo, allow_patterns=["streaming/int8/*", "tokens.txt"]))
                self._recognizer = sherpa_onnx.OnlineRecognizer.from_transducer(
                    encoder=str(folder / "streaming/int8/encoder.int8.onnx"),
                    decoder=str(folder / "streaming/int8/decoder.int8.onnx"),
                    joiner=str(folder / "streaming/int8/joiner.int8.onnx"),
                    tokens=str(folder / "tokens.txt"), num_threads=2,
                    decoding_method="modified_beam_search", max_active_paths=4)
            except Exception as e:
                raise SpeechError(f"Không mở được model Sherpa-ONNX {self.repo}: {e}") from e

    def unload(self):
        with self._lock:
            self._recognizer = None

    def transcribe(self, audio: np.ndarray, language="", hint="", before=None, stop=lambda: False):
        if self._recognizer is None:
            self.load()
        if stop():
            return Heard()
        try:
            stream = self._recognizer.create_stream()
            stream.accept_waveform(16000, np.asarray(audio, np.float32))
            stream.input_finished()
            while self._recognizer.is_ready(stream) and not stop():
                self._recognizer.decode_stream(stream)
            text = self._recognizer.get_result(stream).strip() if not stop() else ""
        except Exception as e:
            raise SpeechError(f"Sherpa-ONNX gặp lỗi khi chép lời: {e}") from e
        return Heard(text, "Vietnamese" if text else "")
