import os
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
if sys.platform == "win32":
    os.environ.setdefault("QT_QPA_FONTDIR", "C:/Windows/Fonts")  # "offscreen" không tự tìm ra phông của Windows
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import numpy as np
import pytest
from PIL import Image, ImageDraw, ImageFont

# Phông có cả chữ Việt, Trung, Nhật
FONT = next((f for f in ("/System/Library/Fonts/Supplemental/Arial Unicode.ttf", "C:/Windows/Fonts/msyh.ttc",
                         "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc") if Path(f).exists()), "")
if sys.platform != "darwin":  # thử Carbon, Swift và vỏ .app của macOS
    collect_ignore = ["test_hotkeys.py", "test_apple.py", "test_run_sh.py"]
if sys.platform != "win32":
    collect_ignore = [*globals().get("collect_ignore", ()), "test_windows.py"]


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    """Không đụng tới cài đặt, Keychain hay khoá API thật của người dùng."""
    monkeypatch.setenv("MANDICH_HOME", str(tmp_path))
    monkeypatch.setenv("MANDICH_MODELS", str(tmp_path / "models"))
    for name in ("ANTHROPIC_API_KEY", "DEEPL_API_KEY"):
        monkeypatch.delenv(name, raising=False)
    import keyring

    store = {}
    monkeypatch.setattr(keyring, "get_password", lambda s, u: store.get((s, u)))
    monkeypatch.setattr(keyring, "set_password", lambda s, u, p: store.__setitem__((s, u), p))
    return store


@pytest.fixture(scope="session")
def qapp():
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


def busy_background(w, h, seed=0):
    noise = np.random.default_rng(seed).integers(0, 255, (max(2, h // 25), max(2, w // 25), 3), dtype=np.uint8)
    return Image.fromarray(noise).resize((w, h), Image.BICUBIC)


def subtitle_image(lines, size=52, w=1600, h=220, busy=False, seed=0):
    """Ảnh phụ đề tự tạo, trả về mảng BGR giống ảnh chụp màn hình."""
    im = busy_background(w, h, seed) if busy else Image.new("RGB", (w, h), (30, 40, 60))
    d, f = ImageDraw.Draw(im), ImageFont.truetype(FONT, size)
    y = (h - len(lines) * size * 1.35) / 2
    for line in lines:
        x = (w - d.textlength(line, font=f)) / 2
        d.text((x, y), line, font=f, fill="white", stroke_width=4, stroke_fill="black")
        y += size * 1.35
    return np.array(im)[:, :, ::-1].copy()


def page_image(items, w=1400, h=700, bg=(250, 250, 248)):
    """items: (x, y, cỡ chữ, nội dung)."""
    im = Image.new("RGB", (w, h), bg)
    d = ImageDraw.Draw(im)
    for x, y, size, text in items:
        d.text((x, y), text, font=ImageFont.truetype(FONT, size), fill=(20, 20, 20))
    return np.array(im)[:, :, ::-1].copy()


def wait_until(app, cond, timeout=10.0):
    import time

    end = time.monotonic() + timeout
    while time.monotonic() < end:
        app.processEvents()
        if cond():
            return True
        time.sleep(0.01)
    return False
