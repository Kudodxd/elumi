"""Các model nghe. Thêm model mới: viết lớp có các hàm như SpeechModel rồi thêm vào SPEECH_MODELS."""
from .asr import SpeechModel
from .whisper import WhisperModel
from .quan import QuanModel

# mã trong cài đặt -> (dòng trong danh sách chọn, model)
SPEECH_MODELS = {
    "qwen": ("Qwen3-ASR 1.7B (mặc định, nhanh hơn)", SpeechModel()),
    "whisper": ("Whisper large-v3-turbo (chậm hơn)", WhisperModel()),
    "quan": ("QUAN-Transcribe 1.0 (tiếng Việt)", QuanModel()),
}
