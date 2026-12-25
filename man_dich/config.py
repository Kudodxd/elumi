"""Cài đặt của app. Khoá API chỉ nằm trong Keychain, không bao giờ ghi ra file."""
import json
import os
from dataclasses import asdict, dataclass, fields
from pathlib import Path

from .languages import DEFAULT_TARGET, TARGETS

PROJECT_DIR = Path(__file__).resolve().parent.parent
KEYCHAIN_SERVICE = "man-dich"
KEYCHAIN_USER = "anthropic-api-key"
DEFAULT_CLAUDE_MODEL = "claude-opus-5-6"
ENGINES = ("google", "claude")


@dataclass
class Settings:
    engine: str = "google"
    target: str = DEFAULT_TARGET
    claude_model: str = DEFAULT_CLAUDE_MODEL
    font_size: int = 24

    def __post_init__(self):
        if self.engine not in ENGINES:
            self.engine = "google"
        if self.target not in TARGETS:
            self.target = DEFAULT_TARGET
        if not isinstance(self.claude_model, str) or not self.claude_model.strip():
            self.claude_model = DEFAULT_CLAUDE_MODEL
        if not isinstance(self.font_size, int) or not 10 <= self.font_size <= 72:
            self.font_size = 24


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


def load_api_key() -> str | None:
    """Biến môi trường được ưu tiên, sau đó tới Keychain."""
    if os.environ.get("ANTHROPIC_API_KEY"):
        return os.environ["ANTHROPIC_API_KEY"]
    try:
        import keyring

        return keyring.get_password(KEYCHAIN_SERVICE, KEYCHAIN_USER)
    except Exception:  # Keychain bị khoá hoặc người dùng từ chối
        return None


def save_api_key(key: str) -> None:
    import keyring

    keyring.set_password(KEYCHAIN_SERVICE, KEYCHAIN_USER, key.strip())
