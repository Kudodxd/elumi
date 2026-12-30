"""TinyASR exported to ONNX and run with Sherpa-ONNX's offline transducer."""
import threading
from pathlib import Path

import numpy as np

from .asr import Heard, SpeechError
from .hf_cache import configure_hf_cache


DEFAULT_REPO = "csukuangfj/sherpa-onnx-tiny-asr-zapformer-ja-int8"
REPO_LANGUAGES = {"ja": "Japanese", "ko": "Korean", "en": "English", "es": "Spanish",
                  "it": "Italian", "pt": "Portuguese"}


class TinyASRONNX:
    """Load a TinyASR ONNX export from Hugging Face.

    TinyASR exports are language-specific offline transducers. The original
    TelegramMessenger/TinyASR repository contains Rust weights, not ONNX files.
    """

    SLOW = False

    def __init__(self, repo=DEFAULT_REPO):
        self.repo = repo.strip()
        pieces = self.repo.lower().replace("_", "-").split("-")
        self.model_language = next((name for code, name in REPO_LANGUAGES.items() if code in pieces), "")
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
            if self.repo.casefold() == "telegrammessenger/tinyasr":
                raise SpeechError(
                    "Repo TelegramMessenger/TinyASR chứa model Rust .tzf.gz, không phải bản ONNX. "
                    f"Hãy nhập repo TinyASR đã xuất ONNX, ví dụ {DEFAULT_REPO}."
                )
            try:
                cache_dir = configure_hf_cache()
                from huggingface_hub import snapshot_download
                import sherpa_onnx

                folder = Path(snapshot_download(self.repo, cache_dir=cache_dir,
                                                allow_patterns=["*.onnx", "tokens.txt"]))
                encoder = self._find(folder, "encoder")
                decoder = self._find(folder, "decoder")
                joiner = self._find(folder, "joiner")
                tokens = next(iter(folder.rglob("tokens.txt")), None)
                if not all((encoder, decoder, joiner, tokens)):
                    raise FileNotFoundError("repo cần có encoder, decoder, joiner ONNX và tokens.txt")
                self._recognizer = sherpa_onnx.OfflineRecognizer.from_transducer(
                    encoder=str(encoder), decoder=str(decoder), joiner=str(joiner), tokens=str(tokens),
                    num_threads=2, decoding_method="greedy_search")
            except Exception as e:
                raise SpeechError(f"Không mở được TinyASR ONNX {self.repo}: {e}") from e

    @staticmethod
    def _find(folder: Path, part: str):
        return next(iter(folder.rglob(f"*{part}*.onnx")), None)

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
            self._recognizer.decode_stream(stream)
            text = stream.result.text.strip() if not stop() else ""
        except Exception as e:
            raise SpeechError(f"TinyASR ONNX gặp lỗi khi chép lời: {e}") from e
        # Current Sherpa exports are language-specific; the app's language choice
        # remains a display hint because the selected ONNX model fixes the language.
        language = self.model_language or language
        return Heard(text, language if text else "")
