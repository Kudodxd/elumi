"""Phần chung của mọi bộ dịch.

Một bộ dịch là đối tượng có hàm translate(texts, target, context) trả về danh
sách bản dịch cùng độ dài, hoặc ném TranslateError.
"""
import threading
import time
from collections import OrderedDict

from ..textutil import cache_key


class TranslateError(Exception):
    """Lỗi dịch kèm câu giải thích hiện thẳng cho người dùng."""


class RateLimited(TranslateError):
    """Dịch vụ yêu cầu chờ. retry_after tính bằng giây nếu dịch vụ có cho biết."""

    def __init__(self, message: str, retry_after: float | None = None):
        super().__init__(message)
        self.retry_after = retry_after


def parse_retry_after(value) -> float | None:
    try:
        return max(0.0, float(value))
    except (TypeError, ValueError):
        return None


class Backoff:
    """Khi dịch vụ báo quá giới hạn thì ngừng gọi hẳn, mỗi lần chờ lâu gấp đôi.

    Hết giờ chờ, chỉ một câu được gửi thử. Nếu vẫn bị chặn thì chờ tiếp.
    """

    FIRST_WAIT = 30.0
    LONGEST_WAIT = 900.0

    def __init__(self, clock=time.monotonic):
        self._clock = clock
        self._lock = threading.Lock()
        self._failures = 0
        self._until = 0.0
        self._probing = False

    def remaining(self) -> float:
        with self._lock:
            return max(0.0, self._until - self._clock())

    def enter(self) -> float:
        """Trả về 0 nếu được phép gọi, nếu không thì số giây còn phải chờ."""
        with self._lock:
            left = self._until - self._clock()
            if left > 0:
                return left
            if self._failures:
                if self._probing:
                    return 1.0
                self._probing = True
            return 0.0

    def succeeded(self):
        with self._lock:
            self._failures, self._until, self._probing = 0, 0.0, False

    def finished_otherwise(self):
        """Lỗi khác, không liên quan giới hạn: cho phép thử lại."""
        with self._lock:
            self._probing = False

    def blocked(self, retry_after: float | None = None):
        with self._lock:
            if self._clock() < self._until:
                return  # các câu gửi cùng lúc chỉ tính là một lần bị chặn
            wait = min(self.LONGEST_WAIT, self.FIRST_WAIT * 2 ** self._failures)
            self._failures += 1
            self._until = self._clock() + max(wait, retry_after or 0.0)
            self._probing = False


def wait_text(seconds: float) -> str:
    seconds = max(1, round(seconds))
    return f"{seconds} giây" if seconds < 90 else f"{round(seconds / 60)} phút"


class PoliteTranslator:
    """Tôn trọng giới hạn của dịch vụ: đang bị chặn thì không gửi gì cả."""

    def __init__(self, inner, name: str, backoff: Backoff):
        self.inner, self.name, self.backoff = inner, name, backoff

    def _paused(self, seconds: float) -> RateLimited:
        return RateLimited(f"{self.name} đang chặn vì gọi quá nhiều. Thử lại sau {wait_text(seconds)}.", seconds)

    def translate(self, texts, target, context=()):
        return self._ask(self.inner.translate, texts, target, context)

    def define(self, word, sentence, target) -> list[str]:
        """Nghĩa của từ trong câu, rồi nghĩa thường gặp nếu khác. Bộ dịch không có cách hỏi riêng
        thì dịch từ đó, lấy câu làm ngữ cảnh."""
        if hasattr(self.inner, "define"):
            return self._ask(self.inner.define, word, sentence, target)
        return self.translate([word], target, (sentence,))

    def _ask(self, question, *args):
        left = self.backoff.enter()
        if left > 0:
            raise self._paused(left)
        try:
            result = question(*args)
        except RateLimited as e:
            self.backoff.blocked(e.retry_after)
            raise self._paused(self.backoff.remaining()) from e
        except BaseException:
            self.backoff.finished_otherwise()
            raise
        self.backoff.succeeded()
        return result


class CachedTranslator:
    """Nhớ các câu đã dịch để phụ đề lặp lại không phải gọi dịch vụ lần nữa."""

    parallel = 3  # số câu phụ đề nên dịch cùng lúc
    go_on = None  # hàm viết tiếp bản dịch dở của câu đang nói, nếu bộ dịch làm được

    def __init__(self, inner, size: int = 2000):
        self.inner, self.size = inner, size
        self._cache: OrderedDict = OrderedDict()
        self._lock = threading.Lock()

    def define(self, word, sentence, target) -> list[str]:
        return self.inner.define(word, sentence, target)  # không nhớ: câu khác thì nghĩa có thể khác

    def translate(self, texts, target, context=()):
        keys = [(target, cache_key(t)) for t in texts]
        with self._lock:
            known = {k: self._cache[k] for k in keys if k in self._cache}
            for k in known:
                self._cache.move_to_end(k)
        missing = {k: t for k, t in zip(keys, texts) if k not in known}
        if missing:
            results = self.inner.translate(list(missing.values()), target, context)
            new = dict(zip(missing, results, strict=True))
            known.update(new)
            with self._lock:
                self._cache.update(new)
                while len(self._cache) > self.size:
                    self._cache.popitem(last=False)
        return [known[k] for k in keys]
