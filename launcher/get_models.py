"""Tải model (trừ bản 7B) không cần cửa sổ, dùng khi thử bản đóng gói: python launcher/get_models.py"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from man_dich.download import SOURCES, Downloader  # noqa: E402
from man_dich.translators.local import BIG_FILE_NAME  # noqa: E402

errors = []
downloader = Downloader([name for name in SOURCES if name != BIG_FILE_NAME])
downloader.finished.connect(errors.append)
downloader._run()
sys.exit(errors[0] or None)
