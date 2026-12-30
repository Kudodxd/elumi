"""Chép lời nói thành chữ bằng Whisper large-v3-turbo, chạy trên máy qua whisper.cpp."""
import json
import queue
import re
import subprocess
import sys
import threading
import time

import numpy as np

from ..config import PROJECT_DIR
from ..textutil import join_text
from ..translators.local import model_path
from .asr import LANGUAGES, Heard, SpeechError, squeeze
from .whisper_worker import HINTS

FILE = "ggml-large-v3-turbo-q8_0.bin"
PAGE = "huggingface.co/ggerganov/whisper.cpp"
NAMES = {code: name for name, (_, code) in LANGUAGES.items()}
# Chú thích Whisper tự thêm khi chỉ có nhạc hoặc tiếng động, như [Music] hay （音楽）
_NOTE = re.compile(r"\[[^]]*\]|\([^)]*\)|（[^）]*）|【[^】]*】|[♪♫]+")
_MARKS = " 。！？!?…，、；;：:,."
# Câu Whisper hay bịa ra khi không có ai nói, học từ phụ đề trên mạng
_INVENTED = {"请不吝点赞订阅转发打赏支持明镜与点点栏目", "字幕由amaraorg社区提供", "ご視聴ありがとうございました",
             "次の動画でお会いしましょう", "시청해주셔서감사합니다", "thanksforwatching", "thankyouforwatching"}


def clean(parts: list[str], code: str) -> str:
    """Lời nói thật trong các khúc Whisper viết ra; rỗng nếu chỉ là chú thích, câu bịa hoặc câu mẫu nó lặp lại."""
    text = squeeze(join_text(p.replace("\ufffd", "").replace("♪", "") for p in parts))
    said = _NOTE.sub("", text).strip(_MARKS)
    echoed = len(said) >= 4 and said in HINTS.get(code, "")
    invented = "".join(c for c in said if c not in _MARKS).casefold() in _INVENTED
    return "" if echoed or invented or not said else text


class WhisperModel:
    """Cùng cách dùng với SpeechModel. Whisper nằm ở tiến trình riêng (whisper_worker.py)."""

    SLOW = True
    START_TIMEOUT = 180.0 if sys.platform == "win32" else 90.0
    TIMEOUT = 60.0 if sys.platform == "win32" else 30.0

    def __init__(self, command=None, file=FILE):
        self._command = command
        self.file = file
        self._process = None
        self._number = 0
        self._lock = threading.Lock()

    @property
    def loaded(self) -> bool:
        return self._process is not None

    def missing(self) -> list[str]:
        path = self._path()
        return [] if self._command or path.exists() else [path.name]

    def _path(self):
        from pathlib import Path
        path = Path(self.file).expanduser()
        return path if path.is_absolute() else model_path(self.file)

    def load(self):
        with self._lock:
            if self._process is None:
                self._load()

    def _load(self):
        if self.missing():
            source = f", tải từ {PAGE}" if self.file == FILE else " hoặc nhập đường dẫn đầy đủ"
            raise SpeechError(f"Chưa có model nghe. Cần {self.file} trong thư mục models{source}.")
        command = self._command or [sys.executable, "-m", "man_dich.speech.whisper_worker", str(self._path())]
        self._process = p = subprocess.Popen(command, cwd=PROJECT_DIR, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                             stderr=subprocess.DEVNULL)
        self._replies: queue.Queue = queue.Queue()
        threading.Thread(target=self._listen, args=(p, self._replies), daemon=True).start()
        self._wait(lambda reply: "ready" in reply, self.START_TIMEOUT)

    @staticmethod
    def _listen(process, replies):
        for line in process.stdout:
            replies.put(json.loads(line))
        replies.put({"error": "đã dừng bất ngờ", "gone": True})

    def _wait(self, wanted, timeout: float, stop=lambda: False) -> dict | None:
        """Câu trả lời đang chờ, hoặc None nếu stop() báo thôi."""
        end = time.monotonic() + timeout
        while not stop():
            try:
                reply = self._replies.get(timeout=0.02)
            except queue.Empty:
                if time.monotonic() < end:
                    continue
                reply = {"error": "không trả lời kịp. Máy chậm thì nên nghe bằng Qwen3-ASR", "gone": True}
            if "error" in reply and ("id" not in reply or wanted(reply)):
                self._close()
                raise SpeechError(f"Không dùng được Whisper: {reply['error']}.")
            if wanted(reply):
                return reply
        return None

    def _send(self, message: dict, data: bytes = b""):
        try:
            self._process.stdin.write(json.dumps(message, ensure_ascii=False).encode() + b"\n" + data)
            self._process.stdin.flush()
        except OSError as e:
            self._close()
            raise SpeechError("Không dùng được Whisper: đã dừng bất ngờ.") from e

    def _close(self):
        p, self._process = self._process, None
        if p is not None:
            p.kill()
            p.wait()

    def unload(self):
        with self._lock:
            self._close()

    def transcribe(self, audio: np.ndarray, language: str = "", hint: str = "", before: Heard | None = None,
                   stop=lambda: False) -> Heard:
        """before không dùng tới: Whisper luôn nghe lại cả câu."""
        with self._lock:
            if self._process is None:
                self._load()
            self._number += 1
            number = self._number
            code = LANGUAGES[language][1] if language in LANGUAGES else language
            self._send({"id": number, "language": code, "hint": hint, "samples": len(audio)},
                       np.asarray(audio, np.float32).tobytes())
            reply = self._wait(lambda r: r.get("id") == number, self.TIMEOUT, stop)
            if reply is None:
                self._send({"stop": number})
        if not reply or "parts" not in reply:
            return Heard()
        text, code = clean(reply["parts"], reply["language"]), reply["language"]
        return Heard(text, NAMES.get(code, code) if text else "")
