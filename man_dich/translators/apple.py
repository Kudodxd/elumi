"""Apple Translation có sẵn trong macOS, dịch ngay trên máy. Chữ không gửi đi đâu.

Thư viện này chỉ gọi được từ Swift, nên app chạy kèm một chương trình nhỏ
(helpers/apple_translate.swift), biên dịch một lần rồi giữ mở. Hai bên nói
chuyện bằng từng dòng JSON. App không tự tải gói ngôn ngữ: thiếu thì báo tên.
"""
import json
import queue
import shutil
import subprocess
import threading
from pathlib import Path

from ..config import PROJECT_DIR
from .base import TranslateError

SOURCE = PROJECT_DIR / "helpers" / "apple_translate.swift"
CODES = {"zh-CN": "zh-Hans", "zh-TW": "zh-Hant"}
NAMES = {"zh-Hans": "Tiếng Trung (giản thể)", "zh-Hant": "Tiếng Trung (phồn thể)", "ja": "Tiếng Nhật",
         "ko": "Tiếng Hàn", "en": "Tiếng Anh", "fr": "Tiếng Pháp", "es": "Tiếng Tây Ban Nha", "de": "Tiếng Đức"}


class Helper:
    """Chương trình kèm theo, trả lời lần lượt từng yêu cầu."""

    TIMEOUT = 15.0

    def __init__(self, source: Path = SOURCE, command=None):
        self.source, self.binary, self._command = source, source.parent / "build" / source.stem, command
        self._process = None
        self._lock = threading.Lock()

    @property
    def running(self) -> bool:
        return self._process is not None and self._process.poll() is None

    def load(self):
        with self._lock:
            self._start()

    def _build(self):
        if self.binary.exists() and self.binary.stat().st_mtime >= self.source.stat().st_mtime:
            return
        if not shutil.which("swiftc"):
            raise TranslateError("Thiếu công cụ Swift để dùng Apple Translation.")
        self.binary.parent.mkdir(exist_ok=True)
        done = subprocess.run(["swiftc", "-O", "-parse-as-library", str(self.source), "-o", str(self.binary)],
                              capture_output=True, text=True)
        if done.returncode:
            raise TranslateError("Không biên dịch được phần nối tới Apple Translation. Cần macOS 26.4 trở lên.")

    def _start(self):
        if self.running:
            return
        if self._command is None:
            self._build()
        self._process = subprocess.Popen(self._command or [str(self.binary)], stdin=subprocess.PIPE,
                                         stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, encoding="utf-8")
        self._replies = queue.Queue()
        threading.Thread(target=self._listen, args=(self._process, self._replies), daemon=True).start()

    @staticmethod
    def _listen(process, replies):
        for line in process.stdout:
            replies.put(line)
        replies.put("")

    def ask(self, **request) -> dict:
        with self._lock:
            self._start()
            try:
                self._process.stdin.write(json.dumps(request, ensure_ascii=False) + "\n")
                self._process.stdin.flush()
                return json.loads(self._replies.get(timeout=self.TIMEOUT))
            except (OSError, ValueError, queue.Empty) as e:
                self._stop()  # câu trả lời đến muộn sẽ lệch câu, nên mở lại từ đầu
                raise TranslateError("Apple Translation không trả lời.") from e

    def _stop(self):
        if self._process is not None:
            self._process.kill()
            self._process.wait()
            self._process = None

    def unload(self):
        with self._lock:
            self._stop()


HELPER = Helper()


class AppleTranslator:
    def __init__(self, helper: Helper = HELPER):
        self.helper = helper

    def translate(self, texts, target, context=()):
        texts = list(texts)
        reply = self.helper.ask(op="translate", target=CODES.get(target, target), texts=texts, context=list(context))
        if missing := reply.get("missing"):
            raise TranslateError(
                f"Máy chưa có gói {NAMES.get(missing, missing)} của Apple. Thêm trong Cài đặt hệ thống › "
                "Cài đặt chung › Ngôn ngữ & Vùng › Ngôn ngữ dịch.")
        if "error" in reply:
            raise TranslateError(f"Apple Translation gặp lỗi: {reply['error'][:120]}")
        result = [t.strip() for t in reply["texts"]]
        if len(result) != len(texts) or not all(result):
            raise TranslateError("Apple Translation không trả về đủ bản dịch.")
        return result
