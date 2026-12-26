"""Whisper large-v3-turbo để so với Qwen3-ASR. Chạy bằng data/whisper-venv, do live.py mở.

stdin: từng câu, số mẫu (uint32) rồi các mẫu Float32 16 kHz. stdout: mỗi câu một dòng JSON.
"""
import json
import os
import struct
import sys
import time
from pathlib import Path

import numpy as np

out = os.fdopen(os.dup(1), "w")
os.dup2(2, 1)  # whisper.cpp in thông tin ra stdout: dồn sang stderr
from pywhispercpp.model import Model  # noqa: E402

MODEL = Path(__file__).resolve().parent.parent / "models" / "ggml-large-v3-turbo-q8_0.bin"
CODES = {"Chinese": "zh", "Japanese": "ja", "Korean": "ko", "English": "en"}
# Gợi ý quen dùng để Whisper viết chữ giản thể và có dấu câu.
HINTS = {"zh": "以下是普通话的句子，请使用简体中文。"}


def main():
    language = CODES.get(sys.argv[1] if len(sys.argv) > 1 else "", "auto")
    short = sys.argv[2:3] == ["gon"]  # chỉ xử lý phần có tiếng thay vì đủ 30 giây
    model = Model(str(MODEL), print_progress=False, print_realtime=False, print_timestamps=False)
    while len(head := sys.stdin.buffer.read(4)) == 4:
        audio = np.frombuffer(sys.stdin.buffer.read(4 * struct.unpack("<I", head)[0]), np.float32)
        t = time.time()
        # Dưới 768 thì model viết ra chữ vô nghĩa (đã đo).
        size = {"audio_ctx": min(1500, max(768, int(len(audio) / 16000 * 50) + 128))} if short else {}
        parts = model.transcribe(audio, language=language, initial_prompt=HINTS.get(language, ""), no_context=True,
                                 **size)
        text = " ".join(p.text.strip() for p in parts).strip()  # thư viện đã bỏ dấu cách đầu khúc
        print(json.dumps({"text": text, "cost": time.time() - t}, ensure_ascii=False), file=out, flush=True)


if __name__ == "__main__":
    main()
