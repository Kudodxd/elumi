"""Thử với Windows thật: màn hình, phím tắt, loa và app đã đóng gói. Cần màn hình đang mở khoá.

  set QT_QPA_PLATFORM=windows
  python -m pytest tests/test_windows.py

MANDICH_REAL_MODELS: thư mục model để dịch và nghe thật. MANDICH_APP: thư mục app đã đóng gói.
MANDICH_SHOTS: nơi lưu ảnh để xem bằng mắt.
"""
import ctypes
import os
import subprocess
import sys
import time
import wave
from pathlib import Path

import numpy as np
import pytest
from PySide6.QtCore import QRect, Qt
from PySide6.QtGui import QColor, QGuiApplication, QPainter
from PySide6.QtWidgets import QWidget

from conftest import wait_until
from man_dich.app import Controller
from man_dich.capture import Rect
from man_dich.config import Settings
from man_dich.overlay import _Floating
from man_dich.speech.whisper import WhisperModel
from man_dich.windows import capture
from man_dich.windows.audio import SystemAudio
from man_dich.windows.hotkeys import HotKeys

pytestmark = pytest.mark.skipif(os.environ.get("QT_QPA_PLATFORM") != "windows", reason="cần màn hình thật")
MODELS, APP = os.environ.get("MANDICH_REAL_MODELS"), os.environ.get("MANDICH_APP")
user32 = ctypes.WinDLL("user32")

# Trình phát giả ở tiến trình khác: nửa trái đỏ, nửa phải xanh dương, chữ trắng ở giữa
PLAYER = """
import sys
from PySide6.QtCore import QRect, Qt
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import QApplication, QWidget
class Player(QWidget):
    def paintEvent(self, _):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(0, 0, 255))
        p.fillRect(0, 0, self.width() // 2, self.height(), QColor(255, 0, 0))
        font = p.font(); font.setPixelSize(44); p.setFont(font); p.setPen(QColor("white"))
        p.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, sys.argv[1])
app = QApplication([])
w = Player(None, Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint)
w.setGeometry(QRect(*map(int, sys.argv[2:])))
w.show()
app.exec()
"""
PLACE = QRect(100, 200, 800, 120)


@pytest.fixture
def player():
    started = []

    def play(text=""):
        env = {**os.environ, "QT_QPA_PLATFORM": "windows"}
        place = map(str, (PLACE.x(), PLACE.y(), PLACE.width(), PLACE.height()))
        started.append(subprocess.Popen([sys.executable, "-c", PLAYER, text, *place], env=env))

    yield play
    for p in started:
        p.kill()


def region(rect: QRect) -> Rect:
    return Rect(rect.x(), rect.y(), rect.width(), rect.height())


def colours(image) -> list:
    """Màu (đỏ, lục, lam) ở gần bốn góc."""
    h, w = image.shape[:2]
    return [tuple(int(v) for v in image[y, x, ::-1]) for y in (5, h - 6) for x in (5, w - 6)]


def shoot(name: str):
    """Chụp cả màn hình, kể cả cửa sổ của app, để xem bằng mắt."""
    if folder := os.environ.get("MANDICH_SHOTS"):
        for window in QGuiApplication.topLevelWindows():
            user32.SetWindowDisplayAffinity(ctypes.c_void_p(int(window.winId())), 0)
        time.sleep(0.3)
        import cv2

        size = QGuiApplication.primaryScreen().size() * QGuiApplication.primaryScreen().devicePixelRatio()
        cv2.imencode(".png", capture.grab_pixels(0, 0, size.width(), size.height()))[1].tofile(f"{folder}/{name}.png")


SPLIT = [(255, 0, 0), (0, 0, 255)] * 2


def test_displays_are_measured_like_qt(qapp):
    found = {(d.x, d.y, round(d.w), round(d.h)) for _, d in capture.displays()}
    assert found == {(g.x(), g.y(), g.width(), g.height()) for g in (s.geometry() for s in QGuiApplication.screens())}


def test_region_is_scaled_from_the_corner_of_its_own_display(monkeypatch):
    asked = []
    monkeypatch.setattr(capture, "displays", lambda: [((0, 0, 1.0), Rect(0, 0, 1920, 1080)),
                                                      ((1920, -100, 1.5), Rect(1920, -100, 1707, 960))])
    monkeypatch.setattr(capture, "hide_own_windows", lambda: None)
    monkeypatch.setattr(capture, "grab_pixels", lambda *a: asked.append(a))
    capture.ScreenCapturer().grab(Rect(10, 20, 300, 40))
    capture.ScreenCapturer().grab(Rect(2020, 100, 300, 40))
    assert asked == [(10, 20, 300, 40), (1920 + 150, -100 + 300, 450, 60)]


def test_capture_sees_other_apps_through_our_own_windows(qapp, player):
    player()
    grab = lambda: colours(capture.ScreenCapturer().grab(region(PLACE)))  # noqa: E731
    assert wait_until(qapp, lambda: grab() == SPLIT, 20), grab()

    class Veil(_Floating):  # như khung phụ đề: nền trong suốt, tự vẽ
        def paintEvent(self, _):
            QPainter(self).fillRect(self.rect(), QColor(0, 255, 0))

    plain = QWidget(None, Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint)
    plain.setStyleSheet("background: #00ff00")
    for ours in (Veil(), plain):
        ours.setGeometry(PLACE)
        ours.show()
        ours.raise_()
        wait_until(qapp, lambda: False, 0.7)
        raw = colours(capture.grab_pixels(PLACE.x(), PLACE.y(), PLACE.width(), PLACE.height()))
        assert raw == [(0, 255, 0)] * 4, "cửa sổ của app phải đang che trình phát"
        started = time.perf_counter()
        assert grab() == SPLIT
        print("lần đầu", round(time.perf_counter() - started, 3), "s")
        started = time.perf_counter()
        assert all(grab() == SPLIT for _ in range(10))
        print("mỗi lần sau", round((time.perf_counter() - started) / 10, 4), "s")
        ours.close()


def press(*keys):
    for key in keys:
        user32.keybd_event(key, 0, 0, 0)
    for key in reversed(keys):
        user32.keybd_event(key, 0, 2, 0)


def test_hotkeys_reach_the_app_and_a_taken_one_is_reported(qapp):
    pressed = []
    keys = HotKeys({"D": lambda: pressed.append("D"), "P": lambda: pressed.append("P")})
    try:
        assert keys.failed == []
        press(0x11, 0x12, ord("P"))
        assert wait_until(qapp, lambda: pressed == ["P"], 3)
        press(0x11, 0x12, ord("D"))
        assert wait_until(qapp, lambda: pressed == ["P", "D"], 3)
        assert HotKeys({"D": lambda: None}).failed == ["D"]
    finally:
        keys.close()
    again = HotKeys({"D": lambda: None})
    assert again.failed == []
    again.close()


TONE = """
import numpy as np, soundcard
t = np.arange(48000 * 6) / 48000
soundcard.default_speaker().play(0.3 * np.sin(2 * np.pi * 440 * t), samplerate=48000)
"""


def test_sound_of_other_apps_is_heard_twice_in_a_row():
    for _ in range(2):  # mỗi phiên một luồng mới, COM phải mở lại
        source, playing = SystemAudio(), subprocess.Popen([sys.executable, "-c", TONE])
        source.start()
        try:
            heard, end = [], time.monotonic() + 5
            while time.monotonic() < end:
                heard.append(source.read())
        finally:
            source.stop()
            playing.kill()
        sound = np.concatenate(heard)
        assert sound.dtype == np.float32 and 4 * 16000 < len(sound) < 6 * 16000
        spectrum = np.abs(np.fft.rfft(sound[-32000:]))
        assert abs(spectrum.argmax() / 2 - 440) < 3 and np.abs(sound).max() > 0.05


@pytest.fixture
def real(qapp, monkeypatch):
    if not MODELS:
        pytest.skip("chưa có model")
    monkeypatch.setenv("MANDICH_MODELS", MODELS)
    made = []

    def build(**settings):
        made.append(Controller(Settings(**settings)))
        return made[-1]

    yield build
    for c in made:
        c.shutdown()


def test_subtitle_is_read_and_translated(qapp, player, real):
    player("We should leave right now.")
    c, notes = real(), []
    c.window.show()
    assert "Apple" not in " ".join(c.window.engine.itemText(i) for i in range(c.window.engine.count()))
    c.start_live(PLACE, c._get_translator())
    c.session.translated.connect(lambda source, text: notes.append((source, text)))
    c.session.untranslated.connect(lambda source, why: notes.append((source, "LỖI " + why)))
    assert wait_until(qapp, lambda: notes, 120)
    print(notes)
    shoot("phu-de")
    assert "leave right now" in notes[0][0] and "LỖI" not in notes[0][1] and notes[0][1] != notes[0][0]
    wait_until(qapp, lambda: False, 3)  # khung dịch và viền không được làm app đọc lại chính mình
    assert len(notes) == 1


SAY = """Add-Type -AssemblyName System.Speech
$s = New-Object System.Speech.Synthesis.SpeechSynthesizer
$s.SetOutputToWaveFile('{path}', (New-Object System.Speech.AudioFormat.SpeechAudioFormatInfo(16000, 'Sixteen', 'Mono')))
$s.Speak('Good morning everyone. The meeting starts at nine, so please take a seat near the window.')
$s.Dispose()"""


def test_speech_from_the_speakers_is_written_and_translated(qapp, real, tmp_path):
    import winsound

    wav = tmp_path / "noi.wav"
    subprocess.run(["powershell", "-NoProfile", "-Command", SAY.format(path=wav)], check=True)
    c = real(speech_language="English")
    c.start_speech()
    said, texts, problems = [], [], []
    ready = []
    c.session.ready.connect(lambda: ready.append(1))
    c.session.heard.connect(lambda n, text, final: said.append((n, text, final)))
    c.session.translated.connect(lambda n, text, final: texts.append((n, text, final)))
    c.session.failed.connect(lambda why, fatal: problems.append(why))
    assert wait_until(qapp, lambda: ready or problems, 120) and not problems, problems
    winsound.PlaySound(str(wav), winsound.SND_FILENAME | winsound.SND_ASYNC)
    done = wait_until(qapp, lambda: any(final and "window" in text for _, text, final in said)
                      and any(final for *_, final in texts), 240)
    print([s for s in said if s[2]], [t for t in texts if t[2]], problems)
    shoot("giong-noi")
    assert done


def test_whisper_runs_in_its_own_process(real, tmp_path):
    """Chỉ thử chép một đoạn: vừa nghe vừa dịch cùng bằng CPU thì máy của GitHub không kịp."""
    wav = tmp_path / "noi.wav"
    subprocess.run(["powershell", "-NoProfile", "-Command", SAY.format(path=wav)], check=True)
    with wave.open(str(wav)) as f:
        audio = np.frombuffer(f.readframes(f.getnframes()), np.int16).astype(np.float32) / 32768
    model = WhisperModel()
    try:
        model.load()
        started = time.perf_counter()
        heard = model.transcribe(audio, "English")
        print(heard.text, round(time.perf_counter() - started, 1), "s cho", round(len(audio) / 16000, 1), "s tiếng")
        assert "window" in heard.text
    finally:
        model.unload()


@pytest.mark.skipif(not APP, reason="chưa đóng gói")
def test_packaged_app_opens_once(tmp_path):
    find = lambda name: user32.FindWindowW(name, "Elumi")  # noqa: E731
    env = {k: v for k, v in os.environ.items() if k not in ("QT_QPA_PLATFORM", "PYTHONPATH")} | {"MANDICH_HOME": str(tmp_path)}
    exe, log = Path(APP) / "Elumi.exe", tmp_path / "elumi.log"
    subprocess.run([str(exe)], env=env, check=True)
    end = time.monotonic() + 60
    while time.monotonic() < end and not (log.exists() and "đã mở" in log.read_text("utf-8")):
        time.sleep(0.5)
    text = log.read_text("utf-8")
    print(text)
    pid = int(text.split("(pid ")[1].split(")")[0])
    try:
        time.sleep(3)
        shoot("cua-so-app")
        assert find(None)
        subprocess.run([str(exe)], env=env, check=True)
        end = time.monotonic() + 20
        while time.monotonic() < end and not find("#32770"):  # hộp thoại "đang chạy rồi"
            time.sleep(0.3)
        assert find("#32770")
        user32.PostMessageW(ctypes.c_void_p(find("#32770")), 0x0010, 0, 0)
    finally:
        subprocess.run(["taskkill", "/F", "/PID", str(pid)])
    assert "Traceback" not in log.read_text("utf-8")
