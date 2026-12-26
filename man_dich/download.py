"""Tải các model còn thiếu từ Hugging Face, chỉ khi người dùng bấm nút. Đứt mạng thì tải tiếp phần dở."""
import hashlib
import shutil
import threading
from dataclasses import dataclass

import requests
from PySide6.QtCore import QObject, Signal

from .speech.asr import FILES as QWEN
from .speech.whisper import FILE as WHISPER
from .translators.local import BIG_FILE_NAME, FILE_NAME, model_path


@dataclass(frozen=True)
class Source:
    repo: str
    size: int
    sha256: str


SOURCES = {
    FILE_NAME: Source("tencent/Hy-MT3-1.8B-GGUF", 1348432160,
                      "bae6e591103654ff43ef0de7d1492f6e6df1f955505f6bb2cc52e86fc399a942"),
    BIG_FILE_NAME: Source("tencent/Hy-MT3-7B-GGUF", 5145531232,
                          "e08a5098918c6615e1a84fbe714637237bfdc832e17761bdde4bb65878eb17c9"),
    QWEN[0]: Source("ggml-org/Qwen3-ASR-1.7B-GGUF", 2165035232,
                    "cd5f5ce9d7c9c03ff47d54d7f2726e63a39e61e3001640c5d08b6e4d3aed1e6d"),
    QWEN[1]: Source("ggml-org/Qwen3-ASR-1.7B-GGUF", 355709376,
                    "24eaf9a96fa94fe36ed0c1de68d44cccdb3f2229ee614e5b1b5bab951bc37883"),
    WHISPER: Source("ggerganov/whisper.cpp", 874188075,
                    "317eb69c11673c9de1e1f0d459b253999804ec71ac4c23c17ecf5fbe24e259a1"),
}


BUTTON = "Tải model còn thiếu"


def missing(engine: str, speech_model: str) -> list[str]:
    """Các file model còn thiếu cho bộ dịch và model nghe đang chọn."""
    wanted = {"local": [FILE_NAME], "local7b": [BIG_FILE_NAME]}.get(engine, [])
    wanted += [WHISPER] if speech_model == "whisper" else QWEN
    return [name for name in wanted if not model_path(name).exists()]


def gigabytes(size: float) -> str:
    return f"{size / 1e9:.1f}".replace(".", ",")


class DownloadError(Exception):
    pass


class Downloader(QObject):
    progressed = Signal(object, object)  # số byte đã có, tổng số byte
    finished = Signal(str)               # lỗi, rỗng nếu đã đủ hoặc người dùng bấm dừng
    HOST = "https://huggingface.co"
    TRIES = 5
    WAIT = 2.0  # giây chờ trước khi nối lại

    def __init__(self, names: list[str]):
        super().__init__()
        self.names = names
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, name="tai-model", daemon=True)

    def start(self):
        self._thread.start()

    def stop(self):
        self._stop.set()

    def _run(self):
        error = ""
        try:
            left = sum(SOURCES[n].size - self._have(n) for n in self.names)
            folder = model_path().parent
            folder.mkdir(parents=True, exist_ok=True)
            if shutil.disk_usage(folder).free < left + 5e8:
                raise DownloadError(f"Ổ đĩa không đủ chỗ: cần trống {gigabytes(left + 5e8)} GB.")
            for name in self.names:
                self._get(name)
        except DownloadError as e:
            error = str(e)
        except OSError as e:
            error = f"Không ghi được model: {e}"
        self.finished.emit("" if self._stop.is_set() else error)

    @staticmethod
    def _part(name: str):
        path = model_path(name)
        return path.with_name(path.name + ".part")

    def _have(self, name: str) -> int:
        """Số byte đã tải của một file."""
        if model_path(name).exists():
            return SOURCES[name].size
        part = self._part(name)
        return part.stat().st_size if part.exists() else 0

    def _get(self, name: str):
        failures = 0
        while (before := self._have(name)) < SOURCES[name].size:
            try:
                self._fetch(name, before)
            except requests.RequestException as e:
                failures = 1 if self._have(name) > before else failures + 1
                if failures >= self.TRIES:
                    raise DownloadError("Chưa tải xong model. Kiểm tra mạng rồi bấm tải lại, app sẽ tải tiếp "
                                        f"phần dở. ({type(e).__name__})") from e
                self._stop.wait(self.WAIT)
            if self._stop.is_set():
                return
        if model_path(name).exists():
            return
        part = self._part(name)
        with part.open("rb") as f:
            right = hashlib.file_digest(f, "sha256").hexdigest() == SOURCES[name].sha256
        if not right:
            part.unlink()
            raise DownloadError(f"File {name} tải về bị sai nên đã xoá. Bấm tải lại.")
        part.replace(model_path(name))

    def _fetch(self, name: str, start: int):
        url, size = f"{self.HOST}/{SOURCES[name].repo}/resolve/main/{name}", SOURCES[name].size
        headers = {"Range": f"bytes={start}-", "Accept-Encoding": "identity"}
        with requests.get(url, headers=headers, stream=True, timeout=30) as reply:
            reply.raise_for_status()
            going_on = reply.status_code == 206  # 200 là máy chủ gửi lại từ đầu
            if int(reply.headers.get("Content-Length", 0)) != size - (start if going_on else 0):
                raise requests.ConnectionError("không phải file model")  # như trang đăng nhập của Wi-Fi công cộng
            with self._part(name).open("ab" if going_on else "wb") as f:
                for chunk in reply.iter_content(1 << 20):
                    f.write(chunk)
                    self.progressed.emit(sum(self._have(n) for n in self.names if n != name) + f.tell(),
                                         sum(SOURCES[n].size for n in self.names))
                    if self._stop.is_set():
                        return
