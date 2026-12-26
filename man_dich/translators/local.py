"""Hy-MT3 (bản 1.8B và 7B) chạy ngay trên máy bằng llama.cpp. Chữ không gửi đi đâu.

Mẫu lời nhắc theo trang của model (huggingface.co/tencent/Hy-MT3-1.8B-GGUF).
Dùng bản tiếng Trung vì khi thử, bản tiếng Anh hay dịch lẫn cả câu trước.
"""
import os
import threading
from pathlib import Path

from ..config import PROJECT_DIR
from ..languages import TARGETS
from .base import TranslateError

FILE_NAME = "Hy-MT3-1.8B-Q4_K_M.gguf"
BIG_FILE_NAME = "Hy-MT3-7B-Q4_K_M.gguf"


def model_path(file_name: str = FILE_NAME) -> Path:
    return Path(os.environ.get("MANDICH_MODELS", PROJECT_DIR / "models")) / file_name


class LocalModel:
    """Giữ một bản model dùng chung. llama.cpp chỉ làm được một câu mỗi lúc."""

    CONTEXT = 4096

    def __init__(self, file_name: str = FILE_NAME):
        self.file_name = file_name
        self._llm = None
        self._lock = threading.Lock()

    @property
    def loaded(self) -> bool:
        return self._llm is not None

    def load(self):
        with self._lock:
            self._load()

    def _load(self):
        if self._llm is not None:
            return
        path = model_path(self.file_name)
        if not path.exists():
            raise TranslateError(f"Chưa có model dịch trên máy. Cần file {path.name} trong thư mục {path.parent}.")
        try:
            from llama_cpp import Llama

            self._llm = Llama(str(path), n_gpu_layers=-1, n_ctx=self.CONTEXT, verbose=False)
        except ImportError as e:
            raise TranslateError("Thiếu thư viện llama-cpp-python để chạy model trên máy.") from e
        except Exception as e:
            raise TranslateError(f"Không mở được model dịch trên máy: {e}") from e

    def ask(self, prompt: str) -> str:
        with self._lock:
            self._load()
            try:
                # temperature 0: cùng một câu luôn ra cùng một bản dịch.
                reply = self._llm.create_chat_completion(
                    [{"role": "user", "content": prompt}], temperature=0.0, repeat_penalty=1.05, max_tokens=1024)
            except Exception as e:
                raise TranslateError(f"Model trên máy gặp lỗi: {e}") from e
        return (reply["choices"][0]["message"]["content"] or "").strip()

    def unload(self):
        with self._lock:
            if self._llm is not None:
                self._llm.close()
                self._llm = None


MODEL = LocalModel()
BIG_MODEL = LocalModel(BIG_FILE_NAME)


def parse_names(text: str) -> list[tuple[str, str]]:
    """Mỗi dòng một tên: “白月 = Bạch Nguyệt”. Dòng sai mẫu được bỏ qua."""
    names = []
    for line in text.splitlines():
        source, _, wanted = line.partition("=")
        if source.strip() and wanted.strip():
            names.append((source.strip(), wanted.strip()))
    return names


def build_prompt(text: str, target: str, context=(), names=()) -> str:
    language = TARGETS[target].chinese
    used = [f"{a} 翻译成 {b}" for a, b in names if a.casefold() in text.casefold()]
    parts = []
    if context:
        parts.append("【背景信息】\n" + "\n".join(context))
    if used:
        parts.append("参考下面的翻译：\n" + "\n".join(used))
    if context:
        parts.append(f"请结合背景信息将以下文本翻译为{language}。\n\n【待翻译文本】\n{text}")
    else:
        parts.append(f"将以下文本翻译为{language}，注意只需要输出翻译后的结果，不要额外解释：\n\n{text}")
    return "\n\n".join(parts)


def build_word_prompt(word: str, sentence: str, target: str) -> str:
    return (f"参考句子：{sentence}\n\n将上面句子中的词语“{word}”翻译为{TARGETS[target].chinese}，"
            "注意只需要输出这个词的翻译，不要额外解释：")


def too_long(source: str, result: str) -> bool:
    """Bản dịch dài bất thường: model đã dịch lẫn cả các câu trước."""
    return len(result) > 40 + 7 * len(source)


class LocalTranslator:
    def __init__(self, names=(), model: LocalModel = MODEL):
        self.names, self.model = list(names), model

    def translate(self, texts, target, context=()):
        return [self._one(t, target, tuple(context)) for t in texts]

    def define(self, word, sentence, target) -> list[str]:
        """Model nhỏ hay sai khi chỉ hỏi một cách, nên hỏi cả nghĩa trong câu lẫn nghĩa khi đứng riêng."""
        here = self.model.ask(build_word_prompt(word, sentence, target))
        alone = self._one(word, target, ())
        return [here, alone] if here and here.casefold() != alone.casefold() else [alone]

    def _one(self, text, target, context):
        if not any(c.isalpha() for c in text):
            return text  # chỉ có số và dấu: giữ nguyên
        result = self.model.ask(build_prompt(text, target, context, self.names))
        if context and (not result or too_long(text, result)):
            result = self.model.ask(build_prompt(text, target, (), self.names))
        if not result:
            raise TranslateError("Model trên máy không trả về bản dịch.")
        return result
