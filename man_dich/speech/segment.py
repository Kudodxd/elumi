"""Cắt dòng tiếng liên tục thành từng câu nói, dựa vào Silero VAD."""
from collections import deque
from dataclasses import dataclass
from pathlib import Path

import numpy as np

RATE = 16000
FRAME = 512  # 32 ms, kích thước cố định của Silero VAD
MODEL = Path(__file__).with_name("silero_vad.onnx")


class Vad:
    """Xác suất có tiếng người trong từng khung 32 ms. Nhạc và tiếng động cho điểm thấp."""

    CONTEXT = 64

    def __init__(self):
        import onnxruntime

        options = onnxruntime.SessionOptions()
        options.inter_op_num_threads = options.intra_op_num_threads = 1
        self._session = onnxruntime.InferenceSession(str(MODEL), options, providers=["CPUExecutionProvider"])
        self.reset()

    def reset(self):
        self._state = np.zeros((2, 1, 128), np.float32)
        self._tail = np.zeros(self.CONTEXT, np.float32)

    def __call__(self, frame: np.ndarray) -> float:
        x = np.concatenate([self._tail, frame])[None]
        out, self._state = self._session.run(None, {"input": x, "state": self._state, "sr": np.array(RATE, np.int64)})
        self._tail = frame[-self.CONTEXT:]
        return float(out[0, 0])


@dataclass
class Utterance:
    audio: np.ndarray
    ended: float  # giây tính từ lúc bắt đầu nghe, lúc tiếng nói vừa dứt
    pause: float  # người nói đã nghỉ bao lâu ở chỗ cắt; 0 là bị cắt khi đang nói

    @property
    def seconds(self) -> float:
        return len(self.audio) / RATE


class Segmenter:
    """feed() nhận tiếng, trả về các câu vừa nói xong. `current()` là câu đang nói dở.

    Câu kết thúc khi người nói nghỉ một chút. Câu kéo dài thì chỉ cần nghỉ rất
    ngắn cũng cắt; dài quá mức thì cắt ở chỗ ít tiếng người nhất gần cuối, để
    bản dịch không phải chờ mãi.
    """

    START, KEEP = 0.5, 0.35    # ngưỡng bắt đầu nói, ngưỡng còn đang nói
    PAUSE = 0.45               # nghỉ chừng này giây là hết câu
    SHORT_PAUSE = 0.2          # khi câu đã dài hơn LONG
    LONG, LIMIT = 5.0, 9.0
    LOOK_BACK = 2.0            # tìm chỗ cắt trong chừng này giây cuối
    PAD = 0.25                 # lấy thêm trước tiếng đầu tiên, khỏi mất phụ âm đầu
    TAIL = 0.15                # giữ lại sau tiếng cuối cùng
    MIN_SPEECH = 0.2           # ngắn hơn là tiếng động

    def __init__(self, vad=None):
        self.vad = vad or Vad()
        self._rest = np.zeros(0, np.float32)
        self._before: deque = deque(maxlen=round(self.PAD * RATE / FRAME))
        self._frames: list[np.ndarray] = []
        self._scores: list[float] = []
        self._count = 0

    @property
    def now(self) -> float:
        return self._count * FRAME / RATE

    @property
    def speaking(self) -> bool:
        return bool(self._frames)

    @property
    def quiet(self) -> float:
        """Người nói đã ngừng bao nhiêu giây."""
        return self._seconds(self._quiet())

    def current(self) -> np.ndarray:
        return np.concatenate(self._frames) if self._frames else np.zeros(0, np.float32)

    def feed(self, samples: np.ndarray) -> list[Utterance]:
        data = np.concatenate([self._rest, samples])
        whole = len(data) - len(data) % FRAME
        self._rest = data[whole:]
        done = []
        for i in range(0, whole, FRAME):
            if found := self._feed_frame(data[i:i + FRAME]):
                done.append(found)
        return done

    def finish(self) -> list[Utterance]:
        found = self._cut(len(self._frames), self.PAUSE) if self._frames else None
        return [found] if found else []

    def _feed_frame(self, frame) -> Utterance | None:
        score = self.vad(frame)
        self._count += 1
        if not self._frames:
            if score < self.START:
                self._before.append(frame)
                return None
            self._frames = [*self._before, frame]
            self._scores = [0.0] * len(self._before) + [score]
            self._before.clear()
            return None
        self._frames.append(frame)
        self._scores.append(score)
        length, quiet = self._seconds(len(self._frames)), self.quiet
        if quiet >= self.PAUSE or quiet >= self.SHORT_PAUSE and length >= self.LONG:
            return self._cut(len(self._frames), quiet)
        if length >= self.LIMIT:
            recent = self._scores[-round(self.LOOK_BACK * RATE / FRAME):]
            return self._cut(len(self._scores) - int(np.argmin(recent[::-1])), 0.0)
        return None

    @staticmethod
    def _seconds(frames: int) -> float:
        return frames * FRAME / RATE

    def _quiet(self) -> int:
        """Số khung lặng liền nhau ở cuối."""
        n = 0
        for s in reversed(self._scores):
            if s >= self.KEEP:
                break
            n += 1
        return n

    def _cut(self, end: int, pause: float) -> Utterance | None:
        frames, scores = self._frames[:end], self._scores[:end]
        left, left_scores = self._frames[end:], self._scores[end:]
        spoken = [i for i, s in enumerate(scores) if s >= self.KEEP]
        ended = self.now - self._seconds(len(self._frames) - (spoken[-1] + 1 if spoken else 0))
        if any(s >= self.KEEP for s in left_scores):
            self._frames, self._scores = left, left_scores
        else:
            self._frames, self._scores = [], []
            self._before.extend((frames + left)[-self._before.maxlen:])
        if self._seconds(len(spoken)) < self.MIN_SPEECH:
            return None
        keep = spoken[-1] + 1 + round(self.TAIL * RATE / FRAME)
        return Utterance(np.concatenate(frames[:keep]), ended, pause)
