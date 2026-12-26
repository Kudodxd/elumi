"""Nghe, chép lời và dịch liên tục, chạy ngoài luồng giao diện.

Ba luồng: nghe và cắt câu, chép lời, dịch. Câu đang nói dở được chép và dịch dần;
nói xong thì chép lại lần cuối rồi dịch cả câu. Câu đã nói xong luôn được làm trước
câu đang nói dở, nên khi máy bận thì chỉ mất phần hiện dần chứ không mất câu.
"""
import threading
import time
from collections import deque

from PySide6.QtCore import QObject, Signal

from ..capture import CaptureError, PermissionMissing
from ..textutil import join_text
from ..translators import TranslateError
from .asr import Heard, SpeechError
from .audio import Steady
from .segment import RATE, Segmenter

_STOPS = "。！？!?…，、；;：:,."
_ENDS = tuple("。！？!?.")
_FILLERS = {"呃", "um", "uh", "uhm", "er", "えー", "えーと", "ええと", "음", "ờm"}  # đứng một mình thì không cần dịch


def _last_stop(text: str, end: int) -> int:
    """Vị trí ngay sau dấu câu cuối cùng trong text[:end]; 0 nếu không có."""
    for i in range(end, 0, -1):
        inside = text[i - 1] in ".,:" and i < len(text) and not text[i].isspace()  # như 3.5 hay 10:30
        if text[i - 1] in _STOPS and not inside:
            return i
    return 0


def settled(old: str, new: str) -> str:
    """Phần đầu câu mà hai lần chép liền nhau đều giống nhau, cắt tại dấu câu.

    Chỉ dịch phần này khi người ta còn đang nói, để bản dịch không nhảy liên tục.
    """
    same = next((i for i, (a, b) in enumerate(zip(old, new)) if a != b), min(len(old), len(new)))
    return new[:_last_stop(new, same)].strip()


def split_open(text: str, breath: bool) -> tuple[str, str]:
    """Tách ý cuối của câu bị cắt vì đã dài: "Trời mưa, nên tôi." thành ("Trời mưa,", "nên tôi").

    Model luôn thêm dấu chấm ở cuối. Người nói có nghỉ lấy hơi (breath) thì dấu đó có thể
    đúng nên giữ lại, không nghỉ thì bỏ. Không có dấu câu bên trong, hoặc ý cuối chiếm
    gần hết, thì để nguyên cả câu.
    """
    body = text.rstrip(_STOPS + " ")
    end = _last_stop(body, len(body))
    if end <= 0.3 * len(body):
        return text, ""
    return body[:end].strip(), (text if breath else body)[end:].strip()


class SpeechSession(QObject):
    ready = Signal()                      # đã mở xong model, bắt đầu nghe
    heard = Signal(int, str, bool)        # số thứ tự câu, lời gốc, đã nói xong chưa
    translated = Signal(int, str, bool)   # số thứ tự câu, bản dịch, đã nói xong chưa
    untranslated = Signal(int, str, str)  # số thứ tự câu, lời gốc, lý do
    failed = Signal(str, bool)            # thông báo, có phải dừng hẳn không

    STEP = 0.8        # câu đang nói dài thêm chừng này giây thì chép lại
    FIRST = 0.8       # nói được chừng này giây thì chép lần đầu
    REST = 1.0        # nghỉ giữa hai lần chép dở, tính theo thời gian của lần chép trước
    BACKLOG = 25.0    # giây tiếng chờ chép tối đa, quá thì bỏ câu cũ nhất
    WAITING = 3       # số câu chờ dịch tối đa
    SHORT = 2.0       # câu ngắn hơn thì model dễ nhận nhầm ngôn ngữ
    LULL = 0.15       # ngừng nói chừng này giây là có thể sắp hết câu

    def __init__(self, source, model, translator, target: str, language: str = "", hint: str = "", segmenter=None):
        super().__init__()
        self.source, self.model, self.translator, self.target = source, model, translator, target
        self.language, self.hint = language, hint
        self.segmenter = segmenter
        self.probe = lambda kind, **data: None  # phần chấm điểm gắn vào đây
        self._stop, self._paused = threading.Event(), threading.Event()
        self._cond = threading.Condition()
        self._done = 0                    # số câu đã nói xong
        self._spoken: deque = deque()     # (số thứ tự, câu, lúc nói xong) chờ chép
        self._live = None                 # (số thứ tự, tiếng) của câu đang nói
        self._finals: deque = deque(maxlen=self.WAITING)
        self._draft = None                # (số thứ tự, phần đã chắc) của câu đang nói
        self._history: deque[str] = deque(maxlen=3)
        self._votes: deque[str] = deque(maxlen=3)
        self._spoke = (0, "")             # (số thứ tự, ngôn ngữ) nhận ra ở lần chép gần nhất
        self._open = Heard()              # ý nói dở ở cuối câu trước, ghép vào đầu câu sau
        self._threads = [threading.Thread(target=t, name=n, daemon=True) for t, n in (
            (self._listen, "nghe"), (self._write, "chep-loi"), (self._translate, "dich-loi"))]

    def start(self):
        for t in self._threads:
            t.start()

    def stop(self, timeout: float = 0.0):
        self._stop.set()
        with self._cond:
            self._cond.notify_all()
        for t in self._threads:
            if timeout and t.is_alive():
                t.join(timeout)

    @property
    def paused(self) -> bool:
        return self._paused.is_set()

    def pause(self):
        self._paused.set()

    def resume(self):
        self._paused.clear()

    def use(self, translator, target: str):
        """Đổi bộ dịch hoặc ngôn ngữ đích từ câu kế tiếp."""
        with self._cond:
            self.translator, self.target = translator, target

    def _emit(self, signal, *args):
        if not self._stop.is_set():
            signal.emit(*args)

    # Nghe

    def _listen(self):
        try:
            self.segmenter = self.segmenter or Segmenter()
            self.source.start()
            steady = Steady(self.source)
            while not self._stop.is_set():
                samples = steady.read(0.1)
                if self._paused.is_set():
                    self._finish_sentence()
                elif len(samples):
                    self._take(self.segmenter.feed(samples))
        except PermissionMissing as e:
            self._emit(self.failed, str(e), True)
        except CaptureError as e:
            self._emit(self.failed, str(e), True)
        except Exception as e:
            self._emit(self.failed, f"Lỗi khi nghe tiếng: {e}", True)
        finally:
            self.source.stop()

    def _finish_sentence(self):
        if self.segmenter.speaking:
            self._take(self.segmenter.finish())

    def _take(self, utterances):
        now, dropped = time.monotonic(), 0
        with self._cond:
            for u in utterances:
                self._done += 1
                self._spoken.append((self._done, u, now - (self.segmenter.now - u.ended)))
            if self._live and not utterances and not self.segmenter.speaking:
                self._done += 1  # hoá ra chỉ là tiếng động: vẫn báo để xoá chữ đã hiện
                self._spoken.append((self._done, None, now))
            while len(self._spoken) > 1 and sum(u.seconds for _, u, _ in self._spoken if u) > self.BACKLOG:
                self._spoken.popleft()
                dropped += 1
            self._live = (self._done + 1, self.segmenter.current()) if self.segmenter.speaking else None
            self._cond.notify_all()
        if dropped:
            self._emit(self.failed, "Máy chép lời không kịp nên đã bỏ một câu.", False)

    # Chép lời

    def _write(self):
        try:
            self.model.load()
            self._emit(self.ready)
            self._write_loop()
        except SpeechError as e:
            self._emit(self.failed, str(e), True)
        except Exception as e:
            self._emit(self.failed, f"Lỗi khi chép lời: {e}", True)
        finally:
            self.model.unload()  # trả lại khoảng 3 GB bộ nhớ

    def _write_loop(self):
        number, length, passes, last, rest_until = 0, 0, 0, Heard(), 0.0  # về lần chép dở gần nhất

        def due() -> bool:
            if self._live is None or time.monotonic() < rest_until:
                return False
            n, audio = self._live
            if self.model.SLOW and self.segmenter.quiet >= self.LULL:
                return False  # chép dở lúc này thì câu vừa xong phải chờ
            return len(audio) >= (length + self.STEP * RATE if n == number else self.FIRST * RATE)

        while True:
            with self._cond:
                self._cond.wait_for(lambda: self._stop.is_set() or self._spoken or due())
                if self._stop.is_set():
                    return
                job = self._spoken.popleft() if self._spoken else None
                live = self._live
            started = time.monotonic()
            if job:
                n, utterance, ended = job
                heard = self._transcribe(n, utterance.audio, True) if utterance else Heard()
                if self._stop.is_set():
                    return
                if heard.language and utterance.seconds >= self.SHORT:
                    self._votes.append(heard.language)
                heard = self._close(heard, utterance)
                self._show(n, heard, True)
                if utterance or heard.text:
                    self.probe("final", number=n, text=heard.text, language=heard.language,
                               seconds=utterance.seconds if utterance else 0.0,
                               cost=time.monotonic() - started, lag=time.monotonic() - ended)
                continue
            n, audio = live
            if n != number:
                number, passes, last = n, 0, Heard()
            # Vài lần đầu chép lại từ đầu, vì lúc mới nghe một hai tiếng model hay đoán sai.
            heard = self._transcribe(n, audio, False, last if passes >= 2 else None)
            if self._spoken:
                continue  # có câu vừa nói xong: bỏ lần chép dở này để làm câu đó ngay
            cost = time.monotonic() - started
            length, passes, rest_until = len(audio), passes + 1, time.monotonic() + cost * self.REST
            if heard.text and not self._stop.is_set():
                sure = settled(last.text, heard.text)
                if sure or self._open.text[-1:] in _ENDS:  # ý để dành đã trọn thì dịch ngay
                    sure = self._joined(heard, sure).text
                self._show(n, self._joined(heard, heard.text), False, sure)
                self.probe("partial", number=n, text=heard.text, seconds=len(audio) / RATE, cost=cost)
            last = heard

    def _joined(self, heard: Heard, text: str) -> Heard:
        return Heard(join_text([self._open.text, text]), heard.language or self._open.language)

    def _close(self, heard: Heard, utterance) -> Heard:
        """Lời của câu đã nói xong. Bị cắt giữa chừng thì để dành ý nói dở cho câu sau, dịch mới đúng nghĩa."""
        if heard.text.strip(_STOPS + " ").casefold() in _FILLERS:
            heard = Heard()
        whole, self._open = self._joined(heard, heard.text), Heard()
        with self._cond:
            goes_on = utterance and utterance.pause < self.segmenter.PAUSE and (self._live or self._spoken)
        if goes_on:
            text, rest = split_open(whole.text, utterance.pause >= self.segmenter.SHORT_PAUSE)
            whole, self._open = Heard(text, whole.language), Heard(rest, whole.language)
        return whole

    def _show(self, number: int, heard: Heard, final: bool, sure: str = ""):
        """Hiện lời gốc rồi gửi đi dịch: cả câu nếu đã nói xong, không thì chỉ phần đã chắc."""
        if self.translator is not None and heard.code == self.target.split("-")[0]:
            self._emit(self.translated, number, heard.text, final)  # đã đúng ngôn ngữ cần: hiện một dòng là đủ
            return
        self._emit(self.heard, number, heard.text, final)
        self._send(number, heard if final else Heard(sure, heard.language), final)

    def _transcribe(self, number: int, audio, final: bool, before=None) -> Heard:
        heard = self.model.transcribe(audio, self._language(number, len(audio) / RATE, final), self.hint, before,
                                      lambda: self._stop.is_set() or not final and bool(self._spoken))
        if heard.language and len(audio) >= self.SHORT * RATE:
            self._spoke = (number, heard.language)
        return heard

    def _language(self, number: int, seconds: float, final: bool) -> str:
        """Ngôn ngữ báo trước cho model; rỗng là để model tự nhận ra."""
        if self.language:
            return self.language
        usual = self._votes[0] if len(self._votes) >= 2 and len(set(self._votes)) == 1 else ""
        if seconds < self.SHORT:
            return usual
        if self.model.SLOW:
            # Tự nhận ra thì phải nghe hai lượt: làm lúc câu còn dở, nói xong thì dùng lại.
            known = self._spoke[1] if self._spoke[0] == number else ""
            if known and (not usual or known == usual):
                return known
            if final and not known:
                return usual
        return ""

    # Dịch

    def _send(self, number: int, heard: Heard, final: bool):
        if self.translator is None or not heard.text:
            return
        with self._cond:
            if final:
                self._finals.append((number, heard))
                if self._draft and self._draft[0] <= number:
                    self._draft = None
            else:
                self._draft = (number, heard)
            self._cond.notify_all()

    def _translate(self):
        last, result = (0, ""), ""  # lần dịch gần nhất, để khỏi dịch lại y hệt
        while True:
            with self._cond:
                self._cond.wait_for(lambda: self._stop.is_set() or self._finals or self._draft)
                if self._stop.is_set():
                    return
                final = bool(self._finals)
                if final:
                    number, heard = self._finals.popleft()
                else:
                    (number, heard), self._draft = self._draft, None
                translator, target = self.translator, self.target
            same = last == (number, heard.text)
            if translator is None or same and not final:
                continue
            started = time.monotonic()
            try:
                if not same:
                    context = tuple(h for h in self._history if h != heard.text)
                    result = translator.translate([heard.text], target, context)[0]
                last = (number, heard.text)
                self._emit(self.translated, number, result, final)
                self.probe("translated", number=number, source=heard.text, text=result, final=final,
                           cost=time.monotonic() - started)
            except TranslateError as e:
                self._emit(self.untranslated, number, heard.text, str(e))
            except Exception as e:
                self._emit(self.untranslated, number, heard.text, f"Lỗi khi dịch: {e}")
            if final:
                self._history.append(heard.text)
