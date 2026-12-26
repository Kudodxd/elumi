"""So tiếng gốc với tiếng lấy qua loa trên Windows, và nghe từng bản bằng Qwen3-ASR."""
import subprocess, sys, time, wave, winsound
from pathlib import Path
import numpy as np
sys.path.insert(0, str(Path(__file__).resolve().parent))
from man_dich.speech.asr import SpeechModel
from man_dich.speech.segment import Segmenter
from man_dich.windows.audio import SystemAudio

wav = Path("noi.wav").resolve()
subprocess.run(["powershell", "-NoProfile", "-Command", f"""Add-Type -AssemblyName System.Speech
$s = New-Object System.Speech.Synthesis.SpeechSynthesizer
$f = New-Object System.Speech.AudioFormat.SpeechAudioFormatInfo(16000, 'Sixteen', 'Mono')
$s.SetOutputToWaveFile('{wav}', $f)
$s.Speak('Good morning everyone. The meeting starts at nine, so please take a seat near the window.')
$s.Dispose()"""], check=True)
with wave.open(str(wav)) as f:
    source = np.frombuffer(f.readframes(f.getnframes()), np.int16).astype(np.float32) / 32768

def capture():
    audio, got = SystemAudio(), []
    audio.start()
    winsound.PlaySound(str(wav), winsound.SND_FILENAME | winsound.SND_ASYNC)
    end = time.monotonic() + len(source) / 16000 + 2
    while time.monotonic() < end:
        got.append(audio.read())
    audio.stop()
    return np.concatenate(got)

def span(x):
    loud = np.flatnonzero(np.abs(x) > 0.02)
    return round((loud[-1] - loud[0]) / 16000, 3), round(float(np.sqrt((x[loud[0]:loud[-1]] ** 2).mean())), 4)

def cut(x):
    s = Segmenter()
    found = []
    for i in range(0, len(x), 160):
        found += s.feed(x[i:i + 160])
    return found + s.finish()

model = SpeechModel()
taken = capture()
print("độ dài có tiếng, độ to: gốc", span(source), "qua loa", span(taken), flush=True)
import threading
from man_dich.translators.local import LocalModel
other, busy = LocalModel(), threading.Event()
def load():
    while not busy.is_set():
        other.ask("Viết một bài văn dài về mùa thu ở Hà Nội.")
def hear():
    m = SpeechModel()
    while not busy.is_set():
        m.transcribe(source)
threads = [threading.Thread(target=load), threading.Thread(target=hear)]
other.load()
for t in threads: t.start()
time.sleep(1)
for buffer in (0.5, 2):
    SystemAudio.BUFFER = buffer
    for _ in range(3):
        print("máy bận, bộ đệm", buffer, "gốc", span(source), "qua loa", span(capture()), flush=True)
busy.set()
for t in threads: t.join()
