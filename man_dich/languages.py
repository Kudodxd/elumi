"""Ngôn ngữ đích. Thêm một ngôn ngữ mới chỉ cần thêm một dòng vào TARGETS."""
from dataclasses import dataclass


@dataclass(frozen=True)
class Language:
    code: str      # mã dùng cho Google Translate
    name: str      # tên hiện trong giao diện
    english: str   # tên dùng trong lời nhắc gửi Claude


TARGETS = {
    lang.code: lang
    for lang in (
        Language("vi", "Tiếng Việt", "Vietnamese"),
        Language("en", "Tiếng Anh", "English"),
        Language("ja", "Tiếng Nhật", "Japanese"),
        Language("zh-CN", "Tiếng Trung (giản thể)", "Simplified Chinese"),
        Language("zh-TW", "Tiếng Trung (phồn thể)", "Traditional Chinese"),
        Language("ko", "Tiếng Hàn", "Korean"),
        Language("fr", "Tiếng Pháp", "French"),
        Language("de", "Tiếng Đức", "German"),
        Language("es", "Tiếng Tây Ban Nha", "Spanish"),
    )
}
DEFAULT_TARGET = "vi"
