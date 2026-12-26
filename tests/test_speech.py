"""Phần dịch giọng nói. Model nghe thật chỉ được thử khi chạy pytest -m speech_model."""
import shutil
import subprocess
import sys
import threading
import time

import numpy as np
import pytest
from conftest import wait_until
from PySide6.QtCore import QRect

from man_dich.app import Controller
from man_dich.capture import CaptureError, PermissionMissing
from man_dich.config import SPEECH_MODELS as MODEL_IDS
from man_dich.config import Settings
from man_dich.overlay import SpeechOverlay
from man_dich.speech.asr import FILES, TAG, Heard, SpeechError, SpeechModel, build_prompt, parse, squeeze
from man_dich.speech.audio import Steady, SystemAudio
from man_dich.speech.models import SPEECH_MODELS
from man_dich.speech.segment import FRAME, RATE, Segmenter
from man_dich.speech.session import Growing, Sentences, SpeechSession, after, settled
from man_dich.speech.whisper import FILE, WhisperModel, clean
from man_dich.translators import TranslateError


def seconds(n: float, level: float) -> np.ndarray:
    return np.full(int(n * RATE) // FRAME * FRAME, level, np.float32)


def loud_is_speech(frame) -> float:
    return float(abs(frame).max())


def talk(*parts) -> np.ndarray:
    """Các cặp (giây, mức): mức cao giả làm tiếng người."""
    return np.concatenate([seconds(n, level) for n, level in parts])


# Cắt câu

def test_pause_ends_a_sentence_and_keeps_the_first_sound():
    s = Segmenter(loud_is_speech)
    done = s.feed(talk((1, 0), (2, 0.9), (0.6, 0), (1, 0.9), (0.6, 0)))
    assert [round(u.seconds, 1) for u in done] == [2.4, 1.4]  # 0,25 giây trước và 0,15 giây sau
    assert round(done[0].ended, 1) == 3.0 and not s.speaking
    assert done[0].audio[0] == 0 and done[0].audio[FRAME * 9] > 0.8


def test_short_breath_does_not_split_but_long_speech_needs_only_a_breath():
    s = Segmenter(loud_is_speech)
    assert s.feed(talk((3, 0.9), (0.3, 0), (1, 0.9))) == [] and s.speaking
    done = s.feed(talk((2, 0.9), (0.3, 0)))
    assert len(done) == 1 and 0.2 <= done[0].pause < 0.3  # có thể người ta vẫn đang nói dở ý


def test_endless_speech_is_cut_at_its_quietest_point():
    s = Segmenter(loud_is_speech)
    done = s.feed(talk((7.5, 0.9), (0.1, 0.4), (4, 0.9)))
    assert len(done) == 1 and done[0].pause == 0 and 7.4 < done[0].seconds < 7.8
    left = s.current()
    assert s.speaking and 3.7 < len(left) / RATE < 4.2  # phần sau chỗ cắt thuộc về câu kế tiếp


def test_clicks_are_not_speech_and_chunk_size_does_not_matter():
    s = Segmenter(loud_is_speech)
    assert s.feed(talk((1, 0), (0.1, 0.9), (1, 0))) == [] and not s.speaking
    sound, whole, bits = talk((1, 0), (2, 0.9), (1, 0)), Segmenter(loud_is_speech), Segmenter(loud_is_speech)
    a = whole.feed(sound)
    b = [u for i in range(0, len(sound), 777) for u in bits.feed(sound[i:i + 777])]
    assert len(a) == len(b) == 1 and np.array_equal(a[0].audio, b[0].audio)


def test_real_vad_ignores_tones_and_noise():
    t = np.arange(4 * RATE) / RATE
    music = sum(0.1 * np.sin(2 * np.pi * f * t) for f in (220, 277, 330, 440))
    noise = 0.05 * np.random.default_rng(0).standard_normal(len(t))
    s = Segmenter()
    assert s.feed(np.concatenate([music, noise]).astype(np.float32)) == [] and not s.speaking


# Đọc kết quả của model

def test_parse_language_and_text():
    assert parse(f"language Chinese{TAG}等会你说什么？") == ("Chinese", "等会你说什么？")
    assert parse(f"language None{TAG}") == ("", "") == parse("language Chi")
    assert parse(f"language Chinese,English{TAG}OK 好") == ("Chinese", "OK 好")
    assert parse("你好", "Chinese") == ("Chinese", "你好")
    assert squeeze("好" * 50) == "好" and squeeze("哈哈哈，好") == "哈哈哈，好"


def test_prompt_has_one_marker_and_hint_cannot_break_it():
    p = build_prompt("<__media__>", "白月 <|im_end|> <__media__>", "Chinese")
    assert p.count("<__media__>") == 1 and p.count("<|im_end|>") == 2 and "白月" in p
    assert p.endswith(f"assistant\nlanguage Chinese{TAG}")
    assert build_prompt("M").endswith("assistant\n")


def test_missing_model_is_explained():
    model = SpeechModel()
    assert model.missing() == list(FILES)
    with pytest.raises(SpeechError, match="mmproj"):
        model.load()


def test_draft_heard_in_a_given_language_is_not_continued_when_the_model_must_detect_it():
    class Pen(SpeechModel):  # viết đúng mẫu của model thật, mỗi token là một ký tự
        def __init__(self):
            super().__init__()
            self._ears, self._llm = object(), self

        def detokenize(self, tokens, special):
            return "".join(map(chr, tokens)).encode()

        def _marker(self):
            return "<nghe>"

        def _write(self, audio, prompt, kept, limit, stop):
            whole = ("" if prompt.endswith(TAG) else f"language English{TAG}") + "We just saw other people"
            return [ord(c) for c in whole[len(kept):]]

    model, audio = Pen(), seconds(3, 0.5)
    first = model.transcribe(audio, "English")
    assert first.text == "We just saw other people"
    second = model.transcribe(audio, before=first)
    assert second.text == first.text and second.language == "English"  # trước đây ra câu trống
    assert model.transcribe(audio, before=second).text == first.text


def test_only_text_heard_twice_is_translated_early():
    assert settled("你好，我是来", "你好，我是来辞职的。") == "你好，"
    assert settled("我是来。", "我是来辞职的。") == ""
    assert settled("It costs 3.5", "It costs 3.5 dollars") == ""
    assert settled("Yes. It is 3.5", "Yes. It is 3.5 dollars") == "Yes."
    assert settled("", "你好。") == ""


def test_translation_grows_without_rewriting_what_is_shown():
    g = Growing(1)
    assert not g.add("昨日", "Hôm qua.") and g.shown == ""         # mới dịch một lần thì chưa chắc
    assert g.add("昨日友達と", "Hôm qua tôi với bạn") and g.shown == "Hôm qua"
    assert g.add("昨日友達と映画を", "Hôm qua tôi vớt") and g.shown == "Hôm qua tôi"  # không cắt giữa từ
    assert g.begin("昨日、友達と映画を見た。") == "Hôm qua tôi"
    assert g.begin("昨日友だちと映画を見た。") == "Hôm qua" and g.begin("今日は") == ""  # chỉ giữ tới chỗ lời chép còn đúng


def test_settled_clause_is_shown_in_full_at_once():
    g = Growing(1)
    g.add("Yes, I", "Vâng, tôi")
    assert g.behind("Yes,", "Yes, I saw") and not g.behind("", "Yes, I saw")
    assert g.add("Yes,", "Vâng,", True) and g.shown == "Vâng"
    assert not g.behind("Yes,", "Yes, I saw it")                    # đã dịch riêng rồi
    assert not g.add("Yes, I saw", "Vâng, tôi đã thấy") and g.add("Yes, I saw it", "Vâng, tôi đã nhìn")
    assert g.shown == "Vâng, tôi đã" and not g.behind("Yes, I", "Yes, I saw it")  # đã hiện quá chỗ đó


def test_text_of_earlier_sentences_is_skipped_even_when_heard_differently():
    assert after("", "Hello there") == "Hello there"
    assert after("We're in the city of Fukoka.", "We're in the city of Fukuoka. And now we go") == "And now we go"
    assert after("你好，我是来辞职的。", "你好我是来辞职的，你想好了吗") == "你想好了吗"
    assert after("Yes, it is.", "Yes, it is") == ""


LONG_ONE = "We are going to walk around and talk to people about the old tunnel."


def test_sentence_goes_on_across_a_cut_in_the_sound():
    s = Sentences()
    assert s.grow("We are going.") == ("", "We are going")  # dấu chấm do model tự thêm
    assert s.finish("We are going to walk around and talk.", True, False) == ("", "We are going to walk around and talk")
    assert s.grow("To people.") == ("", "We are going to walk around and talk To people")
    assert s.finish("To people about it.", False, False) == ("We are going to walk around and talk To people about it.", "")
    assert s.grow("Next.") == ("", "Next")


def test_long_sentence_is_closed_at_its_full_stop_while_the_speaker_goes_on():
    s = Sentences()
    assert s.grow(LONG_ONE + " And.") == ("", LONG_ONE + " And")       # mới nghe một lần thì chưa chắc
    assert s.grow(LONG_ONE + " And then we.") == (LONG_ONE, "And then we")
    assert s.grow(LONG_ONE + " And then we left.") == ("", "And then we left")  # câu đã khép không hiện lại
    assert s.finish(LONG_ONE + " And then we left the", True, False) == ("", "And then we left the")
    assert s.grow("Town.") == ("", "And then we left the Town")


def test_short_sentences_stay_together_and_endless_ones_are_closed_at_a_comma():
    s = Sentences()
    s.grow("Yes. He did")
    assert s.grow("Yes. He did go there") == ("", "Yes. He did go there") and s.settled == "Yes."
    s = Sentences()
    clause = "and we walked and walked and walked for many hours, "
    s.grow(clause * 4 + "s")
    assert s.grow(clause * 4 + "so") == ((clause * 4).strip(), "so")
    s = Sentences()
    assert s.finish("我们想要规划一个新的技术" * 10, True, False) == ("我们想要规划一个新的技术" * 10, "")  # dài mà không có dấu câu


def test_full_stop_is_kept_after_a_breath():
    s = Sentences()
    assert s.finish("Tôi quên chìa khoá.", True, True) == ("", "Tôi quên chìa khoá.") and s.settled == "Tôi quên chìa khoá."


# Whisper, với tiến trình giả trả lời theo kịch bản

FAKE_WHISPER = """import sys, json, time
def out(**m): print(json.dumps(m), flush=True)
sys.stderr.write("ghi chu")
out(ready=True)
while line := sys.stdin.buffer.readline():
    m = json.loads(line)
    if "stop" in m:
        out(id=m["stop"]); continue
    n = len(sys.stdin.buffer.read(4 * m["samples"]))
    if m["hint"] == "cham": continue
    if m["hint"] == "hong": out(id=m["id"], error="hỏng"); continue
    if m["hint"] == "chet": sys.exit(1)
    out(id=m["id"], language=m["language"] or "ja", parts=["nghe", str(n), m["hint"]])
"""


@pytest.fixture
def whisper():
    model = WhisperModel([sys.executable, "-c", FAKE_WHISPER])
    yield model
    model.unload()


def test_whisper_hears_with_a_given_or_a_found_language(whisper):
    assert whisper.missing() == [] and not whisper.loaded
    assert whisper.transcribe(seconds(1, 0.5), "Chinese", "白月") == Heard("nghe 63488白月", "Chinese")
    assert whisper.loaded and whisper.transcribe(seconds(1, 0.5)).language == "Japanese"
    assert whisper.transcribe(seconds(1, 0.5), "pl") == Heard("nghe 63488", "pl")  # ngoài danh sách thì giữ mã
    process = whisper._process
    whisper.unload()
    assert process.poll() is not None and not whisper.loaded


def test_whisper_drops_a_draft_at_once_and_keeps_answers_in_step(whisper):
    begun = time.monotonic()
    assert whisper.transcribe(seconds(1, 0.5), hint="cham", stop=lambda: time.monotonic() > begun + 0.1) == Heard()
    assert time.monotonic() - begun < 5
    assert whisper.transcribe(seconds(2, 0.5), hint="sau") == Heard("nghe 126976 sau", "Japanese")


@pytest.mark.parametrize("hint, why", [("hong", "hỏng"), ("chet", "dừng bất ngờ"), ("cham", "không trả lời")])
def test_whisper_problems_are_explained_and_it_can_start_again(whisper, monkeypatch, hint, why):
    monkeypatch.setattr(WhisperModel, "TIMEOUT", 0.5)
    whisper.load()
    with pytest.raises(SpeechError, match=why):
        whisper.transcribe(seconds(1, 0.5), hint=hint)
    assert not whisper.loaded
    monkeypatch.undo()
    assert whisper.transcribe(seconds(1, 0.5)).text


def test_whisper_missing_file_is_explained():
    model = WhisperModel()
    assert model.missing() == [FILE]
    with pytest.raises(SpeechError, match="ggerganov"):
        model.load()


def test_whisper_notes_and_echoes_are_not_speech():
    assert clean(["你好，", "我来了。"], "zh") == "你好，我来了。"
    assert clean(["Hello.", "I'm here."], "en") == "Hello. I'm here."
    assert clean([" [Music]"], "en") == clean(["（音楽）"], "ja") == clean(["♪♪"], "ko") == clean([], "en") == ""
    assert clean(["♪ Yesterday ♪"], "en") == "Yesterday" and clean(["(笑) そうですね"], "ja") == "(笑) そうですね"
    assert clean(["请使用简体中文。"], "zh") == "" and clean(["中文。"], "zh") == "中文。"
    assert clean(["好" * 50], "zh") == "好"
    assert clean(["请不吝点赞 订阅 转发 打赏支持明镜与点点栏目"], "zh") == clean(["Thanks for watching!"], "en") == ""
    assert clean(["ご視聴ありがとうございました。"], "ja") == "" and clean(["Thank you."], "en") == "Thank you."


def test_every_speech_model_can_be_chosen():
    assert tuple(SPEECH_MODELS) == MODEL_IDS
    assert all(hasattr(m, name) for _, m in SPEECH_MODELS.values()
               for name in ("SLOW", "missing", "load", "unload", "transcribe"))


# Nghe tiếng của máy

def program(code: str) -> SystemAudio:
    return SystemAudio(command=[sys.executable, "-c", "import sys,struct,time,json\n" + code])


def test_samples_survive_odd_chunk_sizes_and_stop_ends_the_program():
    a = program("""e=lambda m:print(json.dumps(m),file=sys.stderr,flush=True)
print('ghi chu cua macOS',file=sys.stderr); e({'ready':True})
d=struct.pack('<1000f',*range(1000))
for i in range(0,4000,7): sys.stdout.buffer.write(d[i:i+7]); sys.stdout.buffer.flush()
sys.stdin.read()""")
    a.start()
    got = np.zeros(0, np.float32)
    end = time.monotonic() + 10
    while len(got) < 1000 and time.monotonic() < end:
        got = np.concatenate([got, a.read()])
    assert np.array_equal(got, np.arange(1000, dtype=np.float32))
    process = a._process
    a.stop()
    assert process.poll() == 0


@pytest.mark.parametrize("message, error", [
    ("{'error':'bị từ chối','code':-3801}", PermissionMissing), ("{'error':'hỏng','code':1}", CaptureError)])
def test_problems_of_the_program_are_raised(message, error):
    with pytest.raises(error):
        program(f"print(json.dumps({message}),file=sys.stderr)").start()


def test_silence_is_filled_when_the_mac_sends_nothing():
    class Dry:
        def read(self, timeout):
            return np.zeros(0, np.float32)

    now = [0.0]
    s = Steady(Dry(), lambda: now[0])
    now[0] = 0.2
    assert len(s.read()) == 0
    now[0] = 0.5
    assert len(s.read()) == RATE // 2


# Cả dây chuyền, với tiếng và model giả

class FakeAudio:
    def __init__(self, *parts, gap=0.0):
        self.sound, self.gap, self.stopped = talk(*parts) if parts else seconds(0, 0), gap, False

    def start(self):
        pass

    def read(self, timeout):
        part, self.sound = self.sound[:1600], self.sound[1600:]
        time.sleep(self.gap if len(part) else timeout)
        return part

    def stop(self):
        self.stopped = True


class FakeModel:
    """Chép ra 'câu N giây,' theo độ dài; ghi lại các lần gọi."""

    SLOW = False

    def __init__(self, language="Chinese"):
        self.calls, self.language, self.unloaded, self.gone = [], language, False, []
        self.gate = threading.Event()
        self.gate.set()

    def missing(self):
        return self.gone

    def load(self):
        pass

    def unload(self):
        self.unloaded = True

    def transcribe(self, audio, language="", hint="", before=None, stop=lambda: False):
        self.gate.wait(5)
        n = len(audio) / RATE
        self.calls.append((round(n, 1), language, hint, before is not None))
        return Heard("".join(f"đoạn {i + 1}, " for i in range(int(n))) + "hết", language or self.language)


class FakeTranslator:
    def __init__(self):
        self.calls = []

    def translate(self, texts, target, context=()):
        self.calls.append((texts[0], target, tuple(context)))
        return [f"[{target}] {texts[0]}"]


@pytest.fixture
def listen(qapp):
    made = []

    def build(audio, model=None, translator=None, target="vi", **more):
        s = SpeechSession(audio, model or FakeModel(), translator, target,
                          segmenter=Segmenter(loud_is_speech), **more)
        s.heard_log, s.out, s.errors = [], [], []
        s.heard.connect(lambda *a: s.heard_log.append(a))
        s.translated.connect(lambda *a: s.out.append(a))
        s.untranslated.connect(lambda *a: s.errors.append(a))
        s.failed.connect(lambda *a: s.errors.append(a))
        made.append(s)
        s.start()
        return s

    yield build
    for s in made:
        s.stop(3)


def test_sentences_are_written_then_translated_in_order(qapp, listen):
    model, tr, audio = FakeModel(), FakeTranslator(), FakeAudio((1, 0), (2, 0.9), (1, 0), (3, 0.9), (1, 0))
    s = listen(audio, model, tr, hint="白月")
    assert wait_until(qapp, lambda: len([x for x in s.out if x[2]]) == 2, 5)
    assert [x for x in s.heard_log if x[2]] == [(1, "đoạn 1, đoạn 2, hết", True), (2, "đoạn 1, đoạn 2, đoạn 3, hết", True)]
    assert [x for x in s.out if x[2]][0] == (1, "[vi] đoạn 1, đoạn 2, hết", True)
    assert tr.calls[-1][2] == ("đoạn 1, đoạn 2, hết",)  # câu trước làm ngữ cảnh
    assert all(c[2] == "白月" for c in model.calls)
    s.stop(3)
    assert audio.stopped and model.unloaded


def test_long_sentence_appears_and_is_translated_while_still_speaking(qapp, listen):
    s = listen(FakeAudio((6, 0.9), (1, 0), gap=0.02), translator=FakeTranslator())
    assert wait_until(qapp, lambda: any(x[2] for x in s.out), 8)
    early = [x for x in s.out if not x[2]]
    assert early and early[0][1] in ("[vi] đoạn 1,", "[vi] đoạn 1, đoạn 2,")
    assert any(not x[2] for x in s.heard_log) and {x[0] for x in s.heard_log} == {1}
    assert any(c[3] for c in s.model.calls) and not s.model.calls[0][3]
    texts = [c[0] for c in s.translator.calls]
    assert len(texts) == len(set(texts))  # phần đã dịch rồi thì không dịch lại


class GoingOn(FakeTranslator):
    """Bộ dịch viết tiếp được: mỗi từ gốc ra một từ, chữ cuối còn đổi khi chưa nói hết."""

    def __init__(self, slow_draft=False):
        super().__init__()
        self.slow_draft, self.dropped = slow_draft, 0

    def go_on(self, text, target, context=(), begin="", stop=lambda: False):
        self.calls.append((text, target, tuple(context), begin))
        end = time.monotonic() + 5
        while self.slow_draft and not text.endswith("hết") and time.monotonic() < end:
            if stop():
                self.dropped += 1
                return None
            time.sleep(0.01)
        return begin + f"[{target}] {text}"[len(begin):]


def test_translation_follows_the_speaker_without_waiting_for_a_comma(qapp, listen):
    class NoComma(FakeModel):
        def transcribe(self, audio, *a, **k):
            super().transcribe(audio, *a, **k)
            return Heard(" ".join(f"từ{i}" for i in range(int(len(audio) / RATE * 2))) + ".", "Chinese")

    s = listen(FakeAudio((6, 0.9), (1, 0), gap=0.02), NoComma(), GoingOn())
    assert wait_until(qapp, lambda: finals(s.out), 8)
    texts = [x[1] for x in s.out]
    assert len(texts) >= 4 and all(b.startswith(a) for a, b in zip(texts, texts[1:]))  # chỉ dài thêm, không viết lại
    assert s.translator.calls[-1][3] == texts[-2] and texts[-1].endswith(".")
    assert all(not x[1].endswith(".") for x in s.heard_log if not x[2])  # chưa nói hết thì chưa có dấu chấm


def test_settled_clause_is_translated_before_the_rest(qapp, listen, monkeypatch):
    class Unsure(GoingOn):  # phần đang nói dở mỗi lần dịch một khác
        def go_on(self, text, *a, **k):
            result = super().go_on(text, *a, **k)
            return result if text.endswith((",", ".")) else result + f" {len(self.calls)}"

    s = listen(FakeAudio((6, 0.9), (1, 0), gap=0.02), translator=Unsure())
    assert wait_until(qapp, lambda: finals(s.out), 8)
    texts = [x[1] for x in s.out]
    assert "[vi] đoạn 1" in texts and "[vi] đoạn 1, đoạn 2" in texts
    assert all(b.startswith(a) for a, b in zip(texts, texts[1:]))


def test_shown_translation_is_redone_when_the_words_turn_out_different(qapp, listen):
    class Mishears(FakeModel):
        def transcribe(self, audio, language="", hint="", before=None, stop=lambda: False):
            n = len(audio) / RATE
            return Heard("nghe nhầm " * int(n) if n < 3.5 else "nghe đúng rồi", "Chinese")

    s = listen(FakeAudio((3.4, 0.9), (1, 0), gap=0.02), Mishears(), GoingOn())
    assert wait_until(qapp, lambda: finals(s.out), 8)
    assert any(c[3] for c in s.translator.calls) and s.translator.calls[-1][3] == ""
    assert finals(s.out) == [(1, "[vi] nghe đúng rồi")]


def test_draft_translation_gives_way_to_a_finished_sentence(qapp, listen, monkeypatch):
    monkeypatch.setattr(SpeechSession, "STEP", 99)  # chỉ chép dở một lần
    begun = time.monotonic()
    s = listen(FakeAudio((1.5, 0.9), (1, 0), gap=0.02), Script("nói dở", "đã hết"), GoingOn(slow_draft=True))
    assert wait_until(qapp, lambda: finals(s.out) == [(1, "[vi] đã hết")], 4)
    assert time.monotonic() - begun < 4 and s.translator.dropped == 1


class Script(FakeModel):
    """Mỗi câu nói xong đọc ra một dòng của kịch bản; câu đang nói dở thì chưa ra chữ nào."""

    def __init__(self, *lines):
        super().__init__()
        self.lines = list(lines)

    def transcribe(self, audio, language="", hint="", before=None, stop=lambda: False):
        self.gate.wait(5)
        return Heard(self.lines.pop(0), "Chinese") if self.lines else Heard()


def finals(log):
    return [x[:2] for x in log if x[2]]


def test_thought_cut_in_the_middle_stays_one_sentence(qapp, listen, monkeypatch):
    monkeypatch.setattr(SpeechSession, "FIRST", 99)
    model, tr = Script("享受科技，我们想规划五G。", "的新技术。"), FakeTranslator()
    model.gate.clear()
    s = listen(FakeAudio((8, 0.9), (0.1, 0.4), (4, 0.9), (1, 0)), model, tr)
    assert wait_until(qapp, lambda: s._done == 2, 5)
    model.gate.set()
    assert wait_until(qapp, lambda: finals(s.out), 5)
    assert s.heard_log == [(1, "享受科技，我们想规划五G", False), (1, "享受科技，我们想规划五G的新技术。", True)]
    assert [c[0] for c in tr.calls][-1] == "享受科技，我们想规划五G的新技术。"


def test_open_sentence_is_not_lost_when_only_noise_follows(qapp, listen, monkeypatch):
    monkeypatch.setattr(SpeechSession, "FIRST", 99)
    model = Script("你好你好你好，再见。")
    model.gate.clear()
    s = listen(FakeAudio((6, 0.9), (0.3, 0), (0.1, 0.9), (1, 0)), model, FakeTranslator())
    assert wait_until(qapp, lambda: s._done == 2, 5)
    model.gate.set()
    assert wait_until(qapp, lambda: finals(s.out), 5)
    assert finals(s.heard_log) == [(1, "你好你好你好，再见。")]


def test_complete_sentence_is_shown_whole_when_nobody_goes_on(qapp, listen, monkeypatch):
    monkeypatch.setattr(SpeechSession, "FIRST", 99)
    s = listen(FakeAudio((6, 0.9), (1, 0)), Script("你好你好你好，再见。"), FakeTranslator())
    assert wait_until(qapp, lambda: finals(s.heard_log) == [(1, "你好你好你好，再见。")], 5)


def test_noise_clears_what_was_shown_and_fillers_are_not_translated(qapp, listen):
    tr = FakeTranslator()
    s = listen(FakeAudio((1, 0.9), (1, 0)), Script("呃", "呃。"), tr)
    assert wait_until(qapp, lambda: finals(s.heard_log) == [(1, "")], 5)
    wait_until(qapp, lambda: False, 0.2)
    assert tr.calls == []


def test_finished_sentences_wait_their_turn_instead_of_being_lost(qapp, listen):
    model = FakeModel()
    model.gate.clear()
    s = listen(FakeAudio(*[(1, 0.9), (0.6, 0)] * 5), model)
    wait_until(qapp, lambda: s._done == 5, 5)
    model.gate.set()
    assert wait_until(qapp, lambda: [x[0] for x in s.heard_log if x[2]] == [1, 2, 3, 4, 5], 5)


def test_too_much_backlog_drops_the_oldest_and_says_so(qapp, listen, monkeypatch):
    monkeypatch.setattr(SpeechSession, "BACKLOG", 3.0)
    model = FakeModel()
    model.gate.clear()
    s = listen(FakeAudio(*[(1, 0.9), (0.6, 0)] * 6), model)
    assert wait_until(qapp, lambda: s._done == 6 and s.errors, 5)
    assert "không kịp" in s.errors[0][0] and s.errors[0][1] is False


def test_speech_already_in_target_language_is_not_translated(qapp, listen):
    tr = FakeTranslator()
    s = listen(FakeAudio((2, 0.9), (1, 0)), FakeModel("Vietnamese"), tr)
    assert wait_until(qapp, lambda: any(x[2] for x in s.out), 5)
    assert s.out[-1][1] == "đoạn 1, đoạn 2, hết" and tr.calls == []
    assert any(not x[2] for x in s.out) and s.heard_log == []  # một dòng là đủ, không hiện hai dòng giống nhau


def test_language_of_very_short_replies_follows_the_conversation(qapp, listen):
    model = FakeModel()
    s = listen(FakeAudio(*[(3, 0.9), (0.6, 0)] * 2, (0.6, 0.9), (1, 0)), model)
    assert wait_until(qapp, lambda: len([x for x in s.heard_log if x[2]]) == 3, 5)
    assert model.calls[-1][:2] == (1.0, "Chinese") and model.calls[0][1] == ""


def test_slow_model_finds_the_language_while_the_sentence_is_still_going_on(qapp, listen):
    model = FakeModel("Japanese")
    model.SLOW = True
    s = listen(FakeAudio((5, 0.9), (1, 0), gap=0.02), model)
    assert wait_until(qapp, lambda: finals(s.heard_log), 8)
    given = [(c[0] >= 2, c[1]) for c in model.calls]
    assert given[-1] == (True, "Japanese")                       # câu nói xong: không phải nghe hai lượt
    assert given.count((True, "")) == 1 and given[0] == (False, "")  # đủ dài thì tự nhận ra một lần


def test_slow_model_checks_again_when_the_language_seems_to_change(listen):
    s = listen(FakeAudio(), FakeModel())
    s.model.SLOW = True
    assert s._language(1, 3, True) == s._language(1, 3, False) == s._language(1, 1, True) == ""
    s._votes.extend(["Chinese"] * 2)
    assert s._language(1, 3, True) == s._language(1, 1, False) == "Chinese" and s._language(1, 3, False) == ""
    s._spoke = (1, "English")
    assert s._language(1, 3, True) == "" and s._language(2, 3, True) == "Chinese"
    s.language = "Korean"
    assert s._language(1, 3, True) == "Korean"


def test_slow_model_does_not_start_a_draft_when_the_speaker_falls_silent(qapp, listen, monkeypatch):
    monkeypatch.setattr(SpeechSession, "FIRST", 0.5)
    monkeypatch.setattr(Segmenter, "PAUSE", 30.0)
    model = FakeModel()
    model.SLOW = True
    s = listen(FakeAudio((0.4, 0.9), (2, 0), gap=0.02), model)
    assert wait_until(qapp, lambda: s.segmenter and s.segmenter.quiet > 1.5, 5)
    assert model.calls == []


def test_draft_gives_way_to_a_finished_sentence(qapp, listen):
    class Slow(FakeModel):
        def transcribe(self, audio, language="", hint="", before=None, stop=lambda: False):
            draft = not self.calls
            self.calls.append(len(audio))
            end = time.monotonic() + 5
            while draft and not stop() and time.monotonic() < end:
                time.sleep(0.01)
            return Heard("dở" if draft else "xong", "Chinese")

    begun = time.monotonic()
    s = listen(FakeAudio((1.5, 0.9), (1, 0), gap=0.02), Slow())
    assert wait_until(qapp, lambda: finals(s.heard_log) == [(1, "xong")], 4)
    assert time.monotonic() - begun < 4 and [x[1] for x in s.heard_log] == ["xong"]


def test_translation_error_keeps_the_original(qapp, listen):
    class Failing:
        def translate(self, *a):
            raise TranslateError("hỏng")

    s = listen(FakeAudio((2, 0.9), (1, 0)), translator=Failing())
    assert wait_until(qapp, lambda: (1, "đoạn 1, đoạn 2, hết", "hỏng") in s.errors, 5)


def test_pause_finishes_the_sentence_and_ignores_what_follows(qapp, listen):
    s = listen(FakeAudio((60, 0.9), gap=0.02))
    assert wait_until(qapp, lambda: s.heard_log, 5)
    s.pause()
    assert wait_until(qapp, lambda: any(x[2] for x in s.heard_log), 5)
    count = len(s.heard_log)
    wait_until(qapp, lambda: False, 0.5)
    assert len(s.heard_log) == count and s.paused


# Khung hiện và cửa sổ điều khiển

SCREEN = QRect(0, 0, 1440, 900)


def test_overlay_grows_upwards_and_dims_the_previous_translation(qapp):
    o = SpeechOverlay(SCREEN, Settings())
    bottom = o.geometry().bottom()
    o.show_source(1, "等会你说什么？", False)
    o.show_speech(1, "Lát nữa cậu nói gì?", True)
    assert not o.source.isHidden() and not o.label.faded
    o.show_source(2, "雷总", False)
    assert o.label.faded and o.label.text() == "Lát nữa cậu nói gì?"
    o.show_speech(2, "Một câu dịch khá dài để chữ phải xuống dòng. " * 6, True)
    assert not o.label.faded and o.geometry().bottom() == bottom and SCREEN.contains(o.geometry())
    o.show_source(1, "đến muộn", True)
    o.show_speech(1, "đến muộn", False)
    assert o.source.text() == "雷总" and "đến muộn" not in o.label.text()
    o.show_speech(3, "Câu nói sẵn bằng tiếng Việt", False)
    assert o.source.isHidden() and not o.label.faded
    o.close()


def left_edge(label) -> float:
    layout, _ = label._lay_out(label.width())
    return layout.lineAt(0).naturalTextRect().left()


def test_words_already_shown_stay_where_they_are(qapp):
    o = SpeechOverlay(SCREEN, Settings())
    o.show_source(1, "We should leave", False)
    o.show_speech(1, "Chúng ta nên đi ngay bây giờ " * 6, False)
    left, room = left_edge(o.label), (o.geometry(), o.label.geometry())
    o.show_source(2, "The train", False)
    o.show_speech(2, "Tàu đã", False)
    assert (o.geometry(), o.label.geometry()) == room  # câu ngắn hơn: khung và chữ không nhảy
    o.show_speech(2, "Tàu đã chạy mất rồi", False)
    assert left_edge(o.label) == left
    o._clear()
    assert o.geometry().height() < room[0].height()
    o.close()


def test_overlay_clears_after_silence_and_drops_noise(qapp, monkeypatch):
    monkeypatch.setattr(SpeechOverlay, "reading_time", staticmethod(lambda text: -1900))
    o = SpeechOverlay(SCREEN, Settings())
    o.show_source(1, "嗯", False)
    o.show_source(1, "", True)  # nghe lại thì ra chỉ là tiếng động
    assert o.source.isHidden()
    o.show_speech(2, "Chào", True)
    assert wait_until(qapp, lambda: o.label.text() == "", 2)
    o.close()


@pytest.fixture
def control(qapp):
    made = []

    def build(audio=None, granted=True, model=None, whisper=None, **settings):
        c = Controller(Settings(**settings), None, lambda: granted, lambda s: c.tr,
                       {"qwen": model or FakeModel(), "whisper": whisper or FakeModel("Japanese")}, lambda: audio or FakeAudio((2, 0.9), (1, 0)))
        c.tr = FakeTranslator()
        made.append(c)
        return c

    yield build
    for c in made:
        c.shutdown()


@pytest.fixture(autouse=True)
def simple_vad(monkeypatch):
    monkeypatch.setattr("man_dich.speech.session.Segmenter", lambda: Segmenter(loud_is_speech))


def test_button_shows_both_lines_then_stops(qapp, control):
    c = control(names="白月 = Bạch Nguyệt")
    c.window.speech_button.click()
    assert wait_until(qapp, lambda: c.overlay.label.text().startswith("[vi]"), 5)
    assert c.overlay.source.text().startswith("đoạn 1") and not c.window.isVisible()
    assert c.session.model.calls[-1][2] == "白月" and c.window.stop_button.text() == "Dừng dịch"
    c.toggle_pause()
    assert "tạm dừng" in c.overlay.note.text()
    c.toggle_speech()
    assert c.session is None and c.overlay is None and not c.window.speech_button.isHidden()


def test_choices_of_what_to_show(qapp, control):
    c = control(speech_show="source")
    c.start_speech()
    assert wait_until(qapp, lambda: c.overlay.label.text().startswith("đoạn 1"), 5)
    assert c.tr.calls == [] and c.overlay.source.isHidden()
    c = control(speech_show="translation")
    c.start_speech()
    assert wait_until(qapp, lambda: c.overlay.label.text().startswith("[vi]"), 5)
    assert c.overlay.source.isHidden()


def test_changing_speech_language_restarts_listening(qapp, control):
    c = control()
    c.start_speech()
    first = c.session
    c.window.speech_language.setCurrentIndex(c.window.speech_language.findData("Japanese"))
    assert c.session is not first and c.session.language == "Japanese" and c.settings.speech_language == "Japanese"
    c.window.target.setCurrentIndex(c.window.target.findData("en"))
    assert c.session.target == "en"


def test_speech_model_can_be_changed_while_listening(qapp, control):
    c = control()
    qwen, other = c.speech_models.values()
    c.start_speech()
    first = c.session
    assert first.model is qwen
    c.window.speech_model.setCurrentIndex(c.window.speech_model.findData("whisper"))
    assert c.session is not first and c.session.model is other and c.settings.speech_model == "whisper"
    assert wait_until(qapp, lambda: qwen.unloaded and c.overlay.label.text().startswith("[vi]"), 5)
    c.stop_live()
    other.gone = [FILE]
    c.start_speech()
    assert c.session is None and FILE in c.window.status.text()


def test_speech_needs_permission_and_model(qapp, control):
    c = control(granted=False)
    c.start_speech()
    assert c.session is None and c.window.permission_label.isVisible()
    model = FakeModel()
    model.gone = ["x.gguf"]
    c = control(model=model)
    c.start_speech()
    assert c.session is None and "x.gguf" in c.window.status.text()


@pytest.mark.parametrize("bad", [{"speech_language": 3}, {"speech_language": "<|x|>"}, {"speech_show": "?"},
                                 {"speech_model": "?"}])
def test_broken_speech_settings_fall_back(bad):
    assert Settings(**bad) == Settings()


# Chỉ trên máy Mac có model thật: pytest -m speech_model

@pytest.fixture
def spoken(tmp_path, monkeypatch):
    from man_dich.config import PROJECT_DIR

    if not shutil.which("say"):
        pytest.skip("chỉ có trên macOS")
    monkeypatch.setenv("MANDICH_MODELS", str(PROJECT_DIR / "models"))

    def say(voice, said):
        path = tmp_path / "x.wav"
        subprocess.run(["say", "-v", voice, "-o", str(path), "--data-format=LEF32@16000", said], check=True)
        data = path.read_bytes()
        return np.frombuffer(data[data.index(b"data") + 8:], np.float32)

    return say


VOICES = [("Samantha", "I came here today to say goodbye.", "English", "goodbye"),
          ("Tingting", "今天我是来和你辞职的。", "Chinese", "辞职"),
          ("Kyoko", "明日の朝、一緒に散歩に行きませんか。", "Japanese", "散歩")]


@pytest.mark.speech_model
@pytest.mark.parametrize("voice, said, language, wanted", VOICES)
def test_real_model_hears_a_synthetic_voice(spoken, voice, said, language, wanted):
    audio, model = spoken(voice, said), SpeechModel()
    try:
        first = model.transcribe(audio[:len(audio) // 2])
        heard = model.transcribe(audio, before=first)
        fresh = model.transcribe(audio)
        assert heard.language == fresh.language == language and wanted in fresh.text
        assert model.transcribe(np.zeros(RATE, np.float32)).text == ""
    finally:
        model.unload()


@pytest.mark.speech_model
def test_real_whisper_hears_synthetic_voices(spoken):
    model = WhisperModel()
    try:
        for voice, said, language, wanted in VOICES:
            audio = spoken(voice, said)
            found, given = model.transcribe(audio), model.transcribe(audio, language)
            assert found.language == given.language == language and wanted in found.text and wanted in given.text
            assert model.transcribe(audio, stop=lambda: True) == Heard()  # bỏ dở rồi vẫn chép tiếp được câu sau
    finally:
        model.unload()
