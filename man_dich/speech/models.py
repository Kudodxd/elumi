"""Các model nghe. Thêm model mới: viết lớp có các hàm như SpeechModel rồi thêm vào SPEECH_MODELS."""
from .asr import SpeechModel
from .whisper import WhisperModel
from .quan import QuanModel
from .huggingface import HuggingFaceASR
from .sherpa import SherpaASR
from .tinyasr import TinyASRONNX

# mã trong cài đặt -> (dòng trong danh sách chọn, model)
SPEECH_MODELS = {
    "qwen": ("Qwen3-ASR 1.7B (mặc định, nhanh hơn)", SpeechModel()),
    "whisper": ("Whisper large-v3-turbo (chậm hơn)", WhisperModel()),
    "quan": ("QUAN-Transcribe 1.0 (tiếng Việt)", QuanModel()),
    "whisper_custom": ("Whisper tuỳ chọn (file model)", WhisperModel()),
    "hf_custom": ("Model Hugging Face (Transformers)", HuggingFaceASR()),
    "sherpa_custom": ("Model Sherpa-ONNX (Zipformer)", SherpaASR()),
    "tinyasr_custom": ("Sherpa-ONNX (transducer offline)", TinyASRONNX()),
}
