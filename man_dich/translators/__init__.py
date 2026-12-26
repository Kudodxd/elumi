"""Các bộ dịch. Thêm bộ mới: viết lớp có hàm translate() rồi thêm vào ENGINES."""
from collections.abc import Callable
from dataclasses import dataclass

from ..config import ENGINES as AVAILABLE, Settings, load_api_key
from .apple import HELPER, AppleTranslator
from .base import Backoff, CachedTranslator, PoliteTranslator, RateLimited, TranslateError
from .claude import ClaudeTranslator
from .deepl import DeepLTranslator
from .google import GoogleTranslator
from .local import BIG_MODEL, MODEL, LocalTranslator, parse_names


@dataclass(frozen=True)
class Engine:
    id: str
    name: str        # tên hiện trong thông báo
    label: str       # dòng trong danh sách chọn
    needs_key: bool
    build: Callable[[Settings], object]
    prepare: Callable[[], None] | None = None  # việc nặng cần làm trước ở luồng nền
    release: Callable[[], None] | None = None  # trả lại bộ nhớ khi không dùng nữa
    on_device: bool = False  # dịch ngay trên máy, chữ không gửi đi đâu
    uses_names: bool = False  # dùng được bảng tên riêng


ENGINES = {e.id: e for e in (
    Engine("local", "Hy-MT3 1.8B", "Hy-MT3 1.8B (mặc định, chạy trên máy)", False,
           lambda s: LocalTranslator(parse_names(s.names)), MODEL.load, MODEL.unload, True, True),
    Engine("local7b", "Hy-MT3 7B", "Hy-MT3 7B (chậm, hợp chữ đứng yên hơn phụ đề)", False,
           lambda s: LocalTranslator(parse_names(s.names), BIG_MODEL), BIG_MODEL.load, BIG_MODEL.unload, True, True),
    Engine("apple", "Apple Translation", "Apple Translation (chạy trên máy, nhanh nhất)", False,
           lambda s: AppleTranslator(), HELPER.load, HELPER.unload, True),
    Engine("google", "Google Translate", "Google Translate (qua mạng, không cần khoá)", False,
           lambda s: GoogleTranslator()),
    Engine("deepl", "DeepL", "DeepL (cần khoá API)", True,
           lambda s: DeepLTranslator(load_api_key("deepl"))),
    Engine("claude", "Claude", "Claude (cần khoá API)", True,
           lambda s: ClaudeTranslator(load_api_key("claude"), s.claude_model)),
) if e.id in AVAILABLE}

# Giữ theo dịch vụ, không theo phiên: đổi cài đặt qua lại không làm mất thời gian chờ.
_backoffs = {engine_id: Backoff() for engine_id in ENGINES}


def make_translator(settings: Settings):
    engine = ENGINES[settings.engine]
    inner = engine.build(settings)
    translator = CachedTranslator(PoliteTranslator(inner, engine.name, _backoffs[engine.id]))
    translator.go_on = getattr(inner, "go_on", None)
    if engine.on_device:
        translator.parallel = 1  # model chỉ làm được một câu mỗi lúc, gửi thêm chỉ tạo hàng chờ
    return translator
