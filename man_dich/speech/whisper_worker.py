"""Tiến trình riêng chạy Whisper, do whisper.py mở.

Không chạy chung với app vì pywhispercpp và llama-cpp-python mang theo hai bản ggml khác nhau.
stdin: mỗi câu là một dòng JSON rồi tới các mẫu Float32 16 kHz; {"stop": số} là thôi câu đó.
stdout: mở xong model thì một dòng {"ready": true}, sau đó mỗi câu một dòng JSON.
"""
import json
import os
import queue
import sys
import threading

import numpy as np

RATE = 16000
SHORTEST = int(1.2 * RATE)  # whisper.cpp bỏ qua tiếng ngắn hơn 1 giây
# Chỉ xử lý phần có tiếng thay vì đủ 30 giây (1500). Dưới 768 thì model viết ra chữ vô nghĩa (đã đo).
LEAST, MOST = 768, 1500
# Câu mẫu quen dùng để Whisper viết chữ giản thể và có dấu câu.
HINTS = {"zh": "以下是普通话的句子，请使用简体中文。"}


def read(requests: queue.Queue, stopped: set):
    stream = sys.stdin.buffer
    while line := stream.readline():
        message = json.loads(line)
        if "stop" in message:
            stopped.add(message["stop"])
        else:
            requests.put((message, np.frombuffer(stream.read(4 * message["samples"]), np.float32)))
    os._exit(0)  # app đã đóng: thôi ngay, kể cả khi đang chép


def write(model, message: dict, audio: np.ndarray, stop) -> dict:
    audio = np.pad(audio, (0, max(0, SHORTEST - len(audio))))
    size = min(MOST, max(LEAST, len(audio) * 50 // RATE + 128))
    language = message["language"] or model.auto_detect_language(audio)[0][0]
    if stop():
        return {}
    parts = model.transcribe(audio, language=language, initial_prompt=HINTS.get(language, "") + message["hint"],
                             no_context=True, audio_ctx=size, abort_callback=stop,
                             no_timestamps=True)  # có mốc giờ thì hay viết lặp lại câu (đã đo)
    return {"language": language, "parts": [p.text for p in parts]}


def main(path: str):
    out = os.fdopen(os.dup(1), "w", encoding="utf-8")
    os.dup2(2, 1)  # whisper.cpp in thông tin ra stdout: dồn sang stderr

    def answer(**message):
        print(json.dumps(message, ensure_ascii=False), file=out, flush=True)

    try:
        from pywhispercpp.model import Model
    except ImportError:
        return answer(error="thiếu thư viện pywhispercpp")
    requests, stopped = queue.Queue(), set()
    threading.Thread(target=read, args=(requests, stopped), daemon=True).start()
    try:
        model = Model(path, print_progress=False, print_realtime=False, print_timestamps=False)
        # Lần chép đầu còn phải khởi động GPU, nên làm luôn lúc mở.
        write(model, {"language": "en", "hint": ""}, np.zeros(SHORTEST, np.float32), lambda: False)
        answer(ready=True)
    except Exception as e:
        return answer(error=str(e))
    while True:
        message, audio = requests.get()
        number = message["id"]
        try:
            answer(id=number, **write(model, message, audio, lambda: number in stopped))
        except Exception as e:
            answer(id=number, error=str(e))
        stopped.discard(number)


if __name__ == "__main__":
    main(sys.argv[1])
