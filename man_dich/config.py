"""Cài đặt của app. Khoá API chỉ nằm trong Keychain, không bao giờ ghi ra file."""
import json
import os
import re
import sys
from dataclasses import asdict, dataclass, fields
from pathlib import Path

from .languages import DEFAULT_TARGET, TARGETS

PROJECT_DIR = Path(__file__).resolve().parent.parent
MAC = sys.platform == "darwin"
APP_ICON = PROJECT_DIR / "launcher" / ("AppIcon.icns" if MAC else "AppIcon.ico")
KEYCHAIN_SERVICE = "man-dich"  # tên cũ của app: đổi thì mất các khoá đã lưu
KEYCHAIN = "Keychain" if MAC else "Trình quản lý thông tin xác thực"  # nơi hệ điều hành giữ khoá
# Bộ dịch cần khoá -> (tên trong Keychain, biến môi trường thay thế)
API_KEYS = {
    "claude": ("anthropic-api-key", "ANTHROPIC_API_KEY"),
    "deepl": ("deepl-api-key", "DEEPL_API_KEY"),
}
DEFAULT_CLAUDE_MODEL = "claude-opus-5-6"
DEFAULT_ENGINE = "local"
ENGINES = ("local", "local7b", *(("apple",) if MAC else ()), "google", "deepl", "claude")
SPEECH_MODELS = ("qwen", "whisper", "quan", "whisper_custom", "hf_custom", "sherpa_custom",
                 "tinyasr_custom")
EDGES = ("none", "shadow", "raised", "depressed", "outline")  # cạnh ký tự của phụ đề
SHOWS = ("both", "translation", "source")  # khi dịch giọng nói: hiện cả hai, chỉ bản dịch, chỉ lời gốc

SIZES = ("subtitle_width", "subtitle_height", "speech_width", "speech_height")


@dataclass
class Settings:
    engine: str = DEFAULT_ENGINE
    target: str = DEFAULT_TARGET
    claude_model: str = DEFAULT_CLAUDE_MODEL
    local_model: str = ""  # đường dẫn model GGUF dịch tuỳ chọn; rỗng dùng model mặc định
    # Kiểu chữ phụ đề. Độ mờ tính bằng phần trăm, 0 là trong suốt hẳn.
    font_family: str = ""  # rỗng là phông mặc định của máy
    font_size: int = 24
    text_color: str = "#ffffff"
    text_opacity: int = 100
    source_color: str = "#ffe08a"  # dòng lời gốc khi dịch giọng nói
    back_color: str = "#080808"  # nền ôm sát chữ
    back_opacity: int = 0
    window_color: str = "#080808"  # cả khung phụ đề
    window_opacity: int = 90
    edge: str = "none"
    last_region: list | None = None  # [x, y, rộng, cao] của lần dịch phụ đề gần nhất
    # Kích cỡ khung phụ đề người dùng đã kéo, khi đọc chữ và khi nghe giọng nói. 0 là tự tính.
    subtitle_width: int = 0
    subtitle_height: int = 0
    speech_width: int = 0
    speech_height: int = 0
    speech_model: str = SPEECH_MODELS[0]
    speech_whisper_file: str = ""  # file model whisper.cpp tuỳ chọn
    speech_hf_repo: str = "openai/whisper-small"
    speech_sherpa_repo: str = "Kaisye/VietNote-Zipformer-78M-Streaming"
    speech_tinyasr_repo: str = "csukuangfj/sherpa-onnx-tiny-asr-zapformer-ja-int8"
    speech_language: str = ""  # tên ngôn ngữ theo Qwen3-ASR; rỗng là để máy tự nhận ra
    speech_show: str = "both"
    names: str = ""  # bảng tên riêng cho model trên máy, mỗi dòng “白月 = Bạch Nguyệt”

    def __post_init__(self):
        if self.engine not in ENGINES:
            self.engine = DEFAULT_ENGINE
        if self.target not in TARGETS:
            self.target = DEFAULT_TARGET
        if not isinstance(self.claude_model, str) or not self.claude_model.strip():
            self.claude_model = DEFAULT_CLAUDE_MODEL
        if not isinstance(self.local_model, str):
            self.local_model = ""
        if not isinstance(self.font_size, int) or not 10 <= self.font_size <= 72:
            self.font_size = Settings.font_size
        if not isinstance(self.font_family, str):
            self.font_family = ""
        for name in ("text_color", "source_color", "back_color", "window_color"):
            value = getattr(self, name)
            if not isinstance(value, str) or not re.fullmatch("#[0-9a-fA-F]{6}", value):
                setattr(self, name, getattr(Settings, name))
        for name in ("text_opacity", "back_opacity", "window_opacity"):
            value = getattr(self, name)
            if type(value) is not int or not 0 <= value <= 100:
                setattr(self, name, getattr(Settings, name))
        if self.edge not in EDGES:
            self.edge = "none"
        r = self.last_region
        if not (isinstance(r, list) and len(r) == 4 and all(type(v) is int for v in r) and min(r[2:]) > 0):
            self.last_region = None
        for name in SIZES:
            value = getattr(self, name)
            if type(value) is not int or value < 0:
                setattr(self, name, 0)
        if self.speech_model == "quan_custom":
            self.speech_model = "quan"
        elif self.speech_model not in SPEECH_MODELS:
            self.speech_model = SPEECH_MODELS[0]
        if not isinstance(self.speech_whisper_file, str):
            self.speech_whisper_file = ""
        if not isinstance(self.speech_hf_repo, str) or not self.speech_hf_repo.strip():
            self.speech_hf_repo = "openai/whisper-small"
        if not isinstance(self.speech_sherpa_repo, str) or not self.speech_sherpa_repo.strip():
            self.speech_sherpa_repo = "Kaisye/VietNote-Zipformer-78M-Streaming"
        if not isinstance(self.speech_tinyasr_repo, str) or not self.speech_tinyasr_repo.strip():
            self.speech_tinyasr_repo = "csukuangfj/sherpa-onnx-tiny-asr-zapformer-ja-int8"
        if (self.speech_model == "sherpa_custom" and
                self.speech_sherpa_repo.strip().casefold() == "telegrammessenger/tinyasr"):
            self.speech_model = "tinyasr_custom"
        if not isinstance(self.speech_language, str) or not self.speech_language.isalpha():
            self.speech_language = ""
        if self.speech_show not in SHOWS:
            self.speech_show = "both"
        if not isinstance(self.names, str):
            self.names = ""


def settings_path() -> Path:
    return Path(os.environ.get("MANDICH_HOME", PROJECT_DIR)) / "settings.json"


def load_settings() -> Settings:
    try:
        data = json.loads(settings_path().read_text("utf-8"))
    except (OSError, ValueError):
        return Settings()
    if not isinstance(data, dict):
        return Settings()
    known = {f.name for f in fields(Settings)}
    return Settings(**{k: v for k, v in data.items() if k in known})


def save_settings(settings: Settings) -> None:
    path = settings_path()
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(asdict(settings), ensure_ascii=False, indent=2), "utf-8")
    tmp.replace(path)


def load_api_key(engine: str) -> str | None:
    """Biến môi trường được ưu tiên, sau đó tới Keychain."""
    user, env = API_KEYS[engine]
    if os.environ.get(env):
        return os.environ[env]
    try:
        import keyring

        return keyring.get_password(KEYCHAIN_SERVICE, user)
    except Exception:  # Keychain bị khoá hoặc người dùng từ chối
        return None


def save_api_key(engine: str, key: str) -> None:
    import keyring

    keyring.set_password(KEYCHAIN_SERVICE, API_KEYS[engine][0], key.strip())


def load_hf_token() -> str | None:
    """Token Hugging Face chỉ lưu trong Keychain/Credential Manager."""
    if os.environ.get("HF_TOKEN"):
        return os.environ["HF_TOKEN"]
    try:
        import keyring

        return keyring.get_password(KEYCHAIN_SERVICE, "huggingface-token")
    except Exception:
        return None


def save_hf_token(token: str) -> None:
    import keyring

    keyring.set_password(KEYCHAIN_SERVICE, "huggingface-token", token.strip())
