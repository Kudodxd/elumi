"""Chép lời nói thành chữ bằng Qwen3-ASR, chạy trên máy qua llama.cpp.

Model tự nhận ra ngôn ngữ và trả lời theo mẫu "language Chinese<asr_text>lời nói".
Mẫu lời nhắc và cách chép dần theo mã nguồn gốc (github.com/QwenLM/Qwen3-ASR):
mỗi lần nghe lại cả câu, nhưng giữ những chữ đã chắc và chỉ viết lại vài chữ cuối.
llama-cpp-python chưa có sẵn phần nghe nên lớp này gọi thẳng mtmd.
"""
import ctypes
import re
import threading
from dataclasses import dataclass

import numpy as np

from ..translators.local import model_path

RATE = 16000
FILES = ("Qwen3-ASR-1.7B-Q8_0.gguf", "mmproj-Qwen3-ASR-1.7B-Q8_0.gguf")
PAGE = "huggingface.co/ggml-org/Qwen3-ASR-1.7B-GGUF"
TAG = "<asr_text>"

# Tên ngôn ngữ của model -> (tên hiện trong app, mã ngôn ngữ)
LANGUAGES = {
    "Chinese": ("Tiếng Trung", "zh"), "Cantonese": ("Tiếng Quảng Đông", "yue"), "Japanese": ("Tiếng Nhật", "ja"),
    "Korean": ("Tiếng Hàn", "ko"), "English": ("Tiếng Anh", "en"), "French": ("Tiếng Pháp", "fr"),
    "German": ("Tiếng Đức", "de"), "Spanish": ("Tiếng Tây Ban Nha", "es"), "Portuguese": ("Tiếng Bồ Đào Nha", "pt"),
    "Italian": ("Tiếng Ý", "it"), "Russian": ("Tiếng Nga", "ru"), "Thai": ("Tiếng Thái", "th"),
    "Indonesian": ("Tiếng Indonesia", "id"), "Hindi": ("Tiếng Hindi", "hi"), "Arabic": ("Tiếng Ả Rập", "ar"),
    "Turkish": ("Tiếng Thổ Nhĩ Kỳ", "tr"), "Vietnamese": ("Tiếng Việt", "vi"),
}


class SpeechError(Exception):
    """Lỗi nhận dạng kèm câu giải thích hiện thẳng cho người dùng."""


@dataclass(frozen=True)
class Heard:
    text: str = ""
    language: str = ""            # tên theo model, ví dụ "Chinese"; rỗng nếu không rõ
    tokens: tuple[int, ...] = ()  # để lần nghe sau viết tiếp
    asked: str = ""               # ngôn ngữ đã báo trước cho model

    @property
    def code(self) -> str:
        return LANGUAGES.get(self.language, ("", ""))[1]


def build_prompt(marker: str, hint: str = "", language: str = "") -> str:
    clean = hint.replace("<|", "").replace("|>", "").replace(marker, "")
    start = f"language {language}{TAG}" if language else ""
    return (f"<|im_start|>system\n{clean}<|im_end|>\n<|im_start|>user\n{marker}<|im_end|>\n"
            f"<|im_start|>assistant\n{start}")


def squeeze(text: str) -> str:
    """Model đôi khi kẹt và lặp mãi một khúc: giữ lại một lần."""
    return re.sub(r"(.{1,20}?)\1{9,}", r"\1", text, flags=re.S)


def parse(raw: str, language: str = "") -> tuple[str, str]:
    """(ngôn ngữ, lời nói). Không có tiếng người thì model viết "language None"."""
    head, tag, text = raw.partition(TAG)
    if not tag:
        # Chưa viết tới phần lời nói thì chưa có gì để hiện.
        return (language, squeeze(raw).strip()) if language else ("", "")
    name = head.strip().removeprefix("language").strip().split(",")[0].strip()
    return ("" if name in ("", "None") else name.capitalize()), squeeze(text).strip()


class SpeechModel:
    """Chỉ dùng từ một luồng; khoá chỉ để unload() không chen vào giữa chừng."""

    SLOW = False  # True: một lượt nghe tốn khoảng một giây và không ngắt giữa chừng được
    CONTEXT = 2048
    REDO = 5  # số token cuối được viết lại khi nghe thêm

    def __init__(self, files=FILES):
        self.files = files
        self._llm = self._ears = None
        self._lock = threading.Lock()

    @property
    def loaded(self) -> bool:
        return self._ears is not None

    def missing(self) -> list[str]:
        return [f for f in self.files if not model_path(f).exists()]

    def load(self):
        with self._lock:
            if self._ears is None:
                self._load()

    def _load(self):
        if missing := self.missing():
            raise SpeechError(f"Chưa có model nghe. Cần {' và '.join(missing)} trong thư mục "
                              f"{model_path(missing[0]).parent}, tải từ {PAGE}.")
        try:
            from llama_cpp import Llama, llama_cpp, mtmd_cpp
        except ImportError as e:
            raise SpeechError("Thiếu thư viện llama-cpp-python để chạy model nghe.") from e
        self._c, self._m = llama_cpp, mtmd_cpp
        self._quiet = llama_cpp.llama_log_callback(lambda *_: None)
        mtmd_cpp.mtmd_log_set(self._quiet, None)
        mtmd_cpp.mtmd_helper_log_set(self._quiet, None)
        text, ears = (str(model_path(f)) for f in self.files)
        try:
            llm = Llama(text, n_gpu_layers=-1, n_ctx=self.CONTEXT, verbose=False)
        except Exception as e:
            raise SpeechError(f"Không mở được model nghe: {e}") from e
        params = mtmd_cpp.mtmd_context_params_default()
        params.use_gpu, params.print_timings = True, False
        found = mtmd_cpp.mtmd_init_from_file(ears.encode(), llm.model, params)
        if not found or not mtmd_cpp.mtmd_support_audio(found):
            if found:
                mtmd_cpp.mtmd_free(found)
            llm.close()
            raise SpeechError("Không mở được phần nghe của model. File tải về có thể bị hỏng.")
        self._llm, self._ears = llm, found
        self._batch = llama_cpp.llama_batch_init(self.CONTEXT, 0, 1)

    def unload(self):
        with self._lock:
            if self._ears is not None:
                self._c.llama_batch_free(self._batch)
                self._m.mtmd_free(self._ears)
                self._llm.close()
                self._llm = self._ears = None

    def transcribe(self, audio: np.ndarray, language: str = "", hint: str = "", before: Heard | None = None,
                   stop=lambda: False) -> Heard:
        """before: kết quả nghe phần đầu của cùng câu này; các chữ đã chắc được giữ lại."""
        with self._lock:
            if self._ears is None:
                self._load()
            # Có báo trước ngôn ngữ thì model bỏ phần "language …", nên hai kiểu không viết tiếp nhau được.
            kept = list(before.tokens[:-self.REDO]) if before and before.asked == language else []
            tokens = kept + self._write(audio, build_prompt(self._marker(), hint, language), kept,
                                        int(len(audio) / RATE * 12) + 32, stop)
            raw = self._llm.detokenize(tokens, special=True).decode("utf-8", "ignore") if tokens else ""
        name, text = parse(raw, language)
        return Heard(text, name, tuple(tokens), language)

    def _marker(self) -> str:
        return self._m.mtmd_default_marker().decode()

    def _write(self, audio, prompt: str, kept: list[int], limit: int, stop) -> list[int]:
        c, m, ctx = self._c, self._m, self._llm.ctx
        audio = np.ascontiguousarray(audio, np.float32)
        text = prompt.encode()
        bitmap = m.mtmd_bitmap_init_from_audio(len(audio), audio.ctypes.data_as(ctypes.POINTER(ctypes.c_float)))
        chunks = m.mtmd_input_chunks_init()
        try:
            wanted = m.mtmd_input_text(text, len(text), False, True)
            bitmaps = (m.mtmd_bitmap_p_ctypes * 1)(bitmap)
            if m.mtmd_tokenize(self._ears, chunks, ctypes.byref(wanted), bitmaps, 1):
                raise SpeechError("Model nghe không nhận đoạn tiếng này.")
            c.llama_memory_clear(c.llama_get_memory(ctx), True)
            past = c.llama_pos(0)
            if m.mtmd_helper_eval_chunks(self._ears, ctx, chunks, 0, 0, 512, True, ctypes.byref(past)):
                raise SpeechError("Model nghe gặp lỗi khi xử lý tiếng.")
        finally:
            m.mtmd_input_chunks_free(chunks)
            m.mtmd_bitmap_free(bitmap)
        position = self._feed(kept, past.value)
        vocab = c.llama_model_get_vocab(self._llm.model)
        size, written = c.llama_vocab_n_tokens(vocab), []
        while len(written) < limit and position < self.CONTEXT - 1 and not stop():
            scores = np.ctypeslib.as_array(c.llama_get_logits_ith(ctx, -1), (size,))
            token = int(scores.argmax())  # luôn chọn chữ chắc nhất: nghe lại thì ra cùng kết quả
            if c.llama_vocab_is_eog(vocab, token):
                break
            written.append(token)
            position = self._feed([token], position)
        return written

    def _feed(self, tokens: list[int], position: int) -> int:
        """Đưa các chữ đã viết vào model; trả về vị trí kế tiếp."""
        if not tokens:
            return position
        b = self._batch
        b.n_tokens = len(tokens)
        for i, token in enumerate(tokens):
            b.token[i], b.pos[i], b.n_seq_id[i], b.seq_id[i][0] = token, position + i, 1, 0
            b.logits[i] = i == len(tokens) - 1
        if self._c.llama_decode(self._llm.ctx, b):
            raise SpeechError("Model nghe gặp lỗi khi viết lời.")
        return position + len(tokens)

