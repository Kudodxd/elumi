"""Các bộ dịch. Thêm bộ mới: viết lớp có hàm translate() rồi thêm vào ENGINES."""
from collections.abc import Callable
from dataclasses import dataclass

from ..config import Settings, load_api_key
from .base import Backoff, CachedTranslator, PoliteTranslator, RateLimited, TranslateError
from .claude import ClaudeTranslator
from .deepl import DeepLTranslator
from .google import GoogleTranslator


@dataclass(frozen=True)
class Engine:
    id: str
    name: str        # tên hiện trong thông báo
    label: str       # dòng trong danh sách chọn
    needs_key: bool
    build: Callable[[Settings], object]


ENGINES = {e.id: e for e in (
    Engine("google", "Google Translate", "Google Translate (không cần khoá)", False,
           lambda s: GoogleTranslator()),
    Engine("deepl", "DeepL", "DeepL (cần khoá API)", True,
           lambda s: DeepLTranslator(load_api_key("deepl"))),
    Engine("claude", "Claude", "Claude (cần khoá API)", True,
           lambda s: ClaudeTranslator(load_api_key("claude"), s.claude_model)),
)}

# Giữ theo dịch vụ, không theo phiên: đổi cài đặt qua lại không làm mất thời gian chờ.
_backoffs = {engine_id: Backoff() for engine_id in ENGINES}


def make_translator(settings: Settings):
    engine = ENGINES[settings.engine]
    return CachedTranslator(PoliteTranslator(engine.build(settings), engine.name, _backoffs[engine.id]))
