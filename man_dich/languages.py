"""Ngôn ngữ đích. Thêm một ngôn ngữ mới chỉ cần thêm một dòng vào TARGETS."""
from dataclasses import dataclass


@dataclass(frozen=True)
class Language:
    code: str      # mã dùng cho Google Translate
    name: str      # tên hiện trong giao diện
    english: str   # tên dùng trong lời nhắc gửi Claude
    chinese: str   # tên dùng trong lời nhắc cho model trên máy


TARGETS = {
    lang.code: lang
    for lang in (
        Language("vi", "Tiếng Việt", "Vietnamese", "越南语"),
        Language("en", "Tiếng Anh", "English", "英语"),
        Language("ja", "Tiếng Nhật", "Japanese", "日语"),
        Language("zh-CN", "Tiếng Trung (giản thể)", "Simplified Chinese", "简体中文"),
        Language("zh-TW", "Tiếng Trung (phồn thể)", "Traditional Chinese", "繁体中文"),
        Language("ko", "Tiếng Hàn", "Korean", "韩语"),
        Language("fr", "Tiếng Pháp", "French", "法语"),
        Language("de", "Tiếng Đức", "German", "德语"),
        Language("es", "Tiếng Tây Ban Nha", "Spanish", "西班牙语"),
    )
}
DEFAULT_TARGET = "vi"
