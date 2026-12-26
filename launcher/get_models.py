"""Tải model không cần cửa sổ, dùng khi thử bản đóng gói: python launcher/get_models.py"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from man_dich.download import Downloader, missing  # noqa: E402

errors = []
downloader = Downloader(missing("local", "qwen"))
downloader.finished.connect(errors.append)
downloader._run()
sys.exit(errors[0] or None)
