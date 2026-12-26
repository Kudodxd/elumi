"""Nghe, chép lời và dịch liên tục, chạy ngoài luồng giao diện.

Ba luồng: nghe và cắt câu, chép lời, dịch. Câu đang nói dở được chép và dịch dần;
nói xong thì chép lại lần cuối rồi dịch cho trọn câu. Câu đã nói xong luôn được làm trước
câu đang nói dở, nên khi máy bận thì chỉ mất phần hiện dần chứ không mất câu.
"""
import threading
import time
import unicodedata
from collections import deque
from os.path import commonprefix

from PySide6.QtCore import QObject, Signal

from ..capture import CaptureError, PermissionMissing
from ..textutil import join_text, normalize
from ..translators import TranslateError
from .asr import Heard, SpeechError
from .audio import Steady
from .segment import RATE, Segmenter

_STOPS = "。！？!?…，、；;：:,."
_ENDS = "。！？!?."
_FILLERS = {"呃", "um", "uh", "uhm", "er", "えー", "えーと", "ええと", "음", "ờm"}  # đứng một mình thì không cần dịch


def _last_stop(text: str, end: int, stops=_STOPS) -> int:
    """Vị trí ngay sau dấu câu cuối cùng trong text[:end]; 0 nếu không có."""
    for i in range(end, 0, -1):
        inside = text[i - 1] in ".,:" and i < len(text) and not text[i].isspace()  # như 3.5 hay 10:30
        if text[i - 1] in stops and not inside:
            return i
    return 0


def settled(old: str, new: str) -> str:
    """Phần đầu câu mà hai lần chép liền nhau đều giống nhau, cắt tại dấu câu.

    Với bộ dịch không viết tiếp được thì chỉ dịch phần này khi người ta còn đang nói, để bản dịch
    không nhảy liên tục.
    """
    return new[:_last_stop(new, len(commonprefix([old, new])))].strip()


def after(said: str, text: str) -> str:
    """Phần của text nằm sau said. Chép lại thì chữ có thể hơi khác, nên tìm chỗ khớp nhất."""
    row = list(range(len(text) + 1))
    for i, a in enumerate(said, 1):
        last, row = row, [i]
        for j, b in enumerate(text, 1):
            row.append(min(last[j] + 1, row[-1] + 1, last[j - 1] + (a != b)))
    return text[row.index(min(row)):].lstrip(_STOPS + " ")


def width(text: str) -> int:
    """Bề rộng khi hiện ra: chữ Hán, kana và hangul rộng gấp đôi chữ Latin."""
    return sum(2 if unicodedata.east_asian_width(c) in "WF" else 1 for c in text)


class Sentences:
    """Chia lời chép được thành từng câu để hiện.

    Tiếng được chép theo từng đoạn vài giây, mà chỗ cắt đoạn thường rơi vào giữa ý. Vì thế câu đang hiện
    được nối qua các đoạn. Nó chỉ khép lại khi người nói ngừng hẳn, hoặc ở dấu câu khi đã đủ dài.
    """

    LONG, TOO_LONG = 60, 160  # đủ dài để khép ở dấu hết câu, ở dấu câu bất kỳ

    def __init__(self):
        self.number = 1    # số thứ tự của câu đang hiện
        self.open = ""     # phần của câu này nằm ở các đoạn trước
        self._said = ""    # phần của đoạn này đã thuộc về các câu trước
        self._last = ""    # câu đang hiện ở lần chép trước
        self.settled = ""  # phần đầu câu đã chắc, cắt tại dấu câu

    def grow(self, text: str) -> tuple[str, str]:
        """Đoạn đang nói vừa được chép lại: (câu vừa khép, phần còn lại đang nói dở)."""
        text = text.rstrip(_STOPS + " ")  # model luôn thêm dấu chấm dù chưa nói hết
        now = join_text([self.open, after(self._said, text)])
        end = self._end(now, len(commonprefix([self._last, now])))
        self.settled = "" if end else settled(self._last, now)
        self._last = now[end:].strip()
        if end >= max(1, len(self.open)):
            self.open, self._said = "", text[:len(text) - len(self._last)]
        else:
            self.open = self.open[end:].strip()
        return now[:end].strip(), self._last

    def finish(self, text: str, goes_on: bool, breath: bool) -> tuple[str, str]:
        """Đoạn này đã nói xong. goes_on: người ta vẫn đang nói tiếp; breath: có nghỉ lấy hơi ở chỗ cắt."""
        text, self._said = after(self._said, text), ""
        if goes_on and not breath:
            text = text.rstrip(_STOPS + " ")  # cắt giữa chừng thì dấu chấm cuối là do model tự thêm
        now = join_text([self.open, text])
        end = self._end(now, len(now)) if goes_on else len(now)
        if not end and width(now) >= self.TOO_LONG:
            end = len(now)
        self.open = self._last = now[end:].strip()
        self.settled = settled(self.open, self.open)
        return now[:end].strip(), self.open

    def _end(self, now: str, sure: int) -> int:
        """Chỗ khép câu trong phần đã chắc; 0 là chưa khép."""
        end = _last_stop(now, sure, _ENDS)
        if width(now[:end]) >= self.LONG:
            return end
        return _last_stop(now, sure) if width(now[:sure]) >= self.TOO_LONG else 0


class Growing:
    """Bản dịch dài dần của một câu đang nói.

    Ý nào lời gốc đã chắc thì hiện ngay cả bản dịch; phần sau đó chỉ hiện chỗ mà hai lần dịch liền
    nhau đều giống nhau. Phần đã hiện thì lần dịch sau viết tiếp chứ không viết lại, nên chữ không nhảy.
    """

    def __init__(self, number: int = 0):
        self.number, self.source, self.result = number, "", ""  # lần dịch gần nhất
        self.shown, self._steps = "", [("", "")]  # đang hiện, và từng bước hiện thêm: (lời gốc, bản dịch)
        self.settled = ""  # phần lời gốc đã chắc được dịch riêng gần nhất

    def add(self, source: str, result: str, settled: bool = False) -> bool:
        """Ghi lại một lần dịch; trả về có thêm chữ để hiện hay không. settled: lời gốc đã chắc, hiện hết."""
        if settled:
            self.settled = self.source = source
            self.result = result
        same = len(commonprefix([self.result, result]))
        while same and any(t[same - 1:same].isalnum() and t[same:same + 1].isalnum() for t in (self.result, result)):
            same -= 1  # đừng cắt giữa một từ
        sure = result[:same].rstrip(_STOPS + " ")
        longer = len(sure) > len(self.shown)
        if longer:
            self.shown = sure
            self._steps.append((commonprefix([self.source, source]), sure))
        self.source, self.result = source, result
        return longer

    def begin(self, source: str) -> str:
        """Phần đã hiện còn dùng được cho câu này. Lời chép đổi ở giữa thì chỉ giữ tới chỗ đó."""
        text = normalize(source)
        return next(shown for said, shown in reversed(self._steps) if text.startswith(normalize(said)))

    def behind(self, settled: str, source: str) -> bool:
        """Phần đầu đã chắc của câu này có cần dịch riêng để hiện ngay không."""
        return settled not in ("", self.settled) and self.begin(settled) == self.begin(source)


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
        self._stop, self._paused = threading.Event(), threading.Event()
        self._cond = threading.Condition()
        self._done = 0                    # số đoạn tiếng đã nói xong
        self._spoken: deque = deque()     # (số thứ tự, đoạn, lúc nói xong) chờ chép
        self._live = None                 # (số thứ tự, tiếng) của đoạn đang nói
        self._sentences = Sentences()
        self._finals: deque = deque(maxlen=self.WAITING)
        self._draft = None                # (số thứ tự, câu đang nói, phần đầu đã chắc)
        self._history: deque[str] = deque(maxlen=3)
        self._votes: deque[str] = deque(maxlen=3)
        self._spoke = (0, "")             # (số thứ tự, ngôn ngữ) nhận ra ở lần chép gần nhất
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
            if job:
                n, utterance, _ = job
                heard = self._transcribe(n, utterance.audio, True) if utterance else Heard()
                if self._stop.is_set():
                    return
                if heard.language and utterance.seconds >= self.SHORT:
                    self._votes.append(heard.language)
                if heard.text.strip(_STOPS + " ").casefold() in _FILLERS:
                    heard = Heard()
                with self._cond:
                    goes_on = bool(utterance and utterance.pause < self.segmenter.PAUSE and (self._live or self._spoken))
                breath = goes_on and utterance.pause >= self.segmenter.SHORT_PAUSE
                self._show(heard, *self._sentences.finish(heard.text, goes_on, breath), over=not goes_on)
                continue
            n, audio = live
            if n != number:
                number, passes, last = n, 0, Heard()
            started = time.monotonic()
            # Vài lần đầu chép lại từ đầu, vì lúc mới nghe một hai tiếng model hay đoán sai.
            heard = self._transcribe(n, audio, False, last if passes >= 2 else None)
            if self._spoken:
                continue  # có đoạn vừa nói xong: bỏ lần chép dở này để làm đoạn đó ngay
            cost = time.monotonic() - started
            length, passes, rest_until = len(audio), passes + 1, time.monotonic() + cost * self.REST
            if heard.text and not self._stop.is_set():
                self._show(heard, *self._sentences.grow(heard.text))
            last = heard

    def _show(self, heard: Heard, closed: str, live: str, over: bool = False):
        """Hiện câu vừa khép và câu đang nói dở. over: người nói đã ngừng, nên câu này khép lại dù không có chữ nào."""
        language = heard.language or self._spoke[1]
        if closed or over:
            self._show_line(Heard(closed, language), True)
            self._sentences.number += 1
        if live:
            self._show_line(Heard(live, language), False)

    def _show_line(self, heard: Heard, final: bool):
        """Hiện lời gốc rồi gửi đi dịch. Bộ dịch không viết tiếp được thì chỉ dịch phần đã chắc của câu nói dở."""
        number = self._sentences.number
        if self.translator is not None and heard.code == self.target.split("-")[0]:
            self._emit(self.translated, number, heard.text, final)  # đã đúng ngôn ngữ cần: hiện một dòng là đủ
            return
        self._emit(self.heard, number, heard.text, final)
        settled = self._sentences.settled
        if not final and not getattr(self.translator, "go_on", None):
            heard = Heard(settled, heard.language)
        self._send(number, heard, final, settled)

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

    def _send(self, number: int, heard: Heard, final: bool, settled: str = ""):
        if self.translator is None or not heard.text:
            return
        with self._cond:
            if final:
                self._finals.append((number, heard))
                if self._draft and self._draft[0] <= number:
                    self._draft = None
            else:
                self._draft = (number, heard, settled)
            self._cond.notify_all()

    def _translate(self):
        now = Growing()
        while True:
            with self._cond:
                self._cond.wait_for(lambda: self._stop.is_set() or self._finals or self._draft)
                if self._stop.is_set():
                    return
                final = bool(self._finals)
                if final:
                    (number, heard), settled = self._finals.popleft(), ""
                else:
                    (number, heard, settled), self._draft = self._draft, None
                translator, target = self.translator, self.target
            if number != now.number:
                now = Growing(number)
            go_on = getattr(translator, "go_on", None)
            if translator is None or now.source == heard.text and not final and not go_on:
                continue
            context = tuple(h for h in self._history if h != heard.text)

            def busy() -> bool:
                return self._stop.is_set() or not final and bool(self._finals)

            try:
                if go_on and now.behind(settled, heard.text):
                    result = go_on(settled, target, context, now.begin(settled), busy)
                    if result is None:
                        continue
                    if now.add(settled, result, True):
                        self._emit(self.translated, number, now.shown, False)
                    if self._draft or self._finals:
                        continue  # đã có lời mới hơn
                same = now.source == heard.text  # khỏi dịch lại y hệt
                if same:
                    result = now.result
                elif go_on:
                    result = go_on(heard.text, target, context, now.begin(heard.text), busy)
                    if result is None:
                        continue  # có câu vừa nói xong: bỏ lần dịch dở này để dịch câu đó ngay
                else:
                    result = translator.translate([heard.text], target, context)[0]
                if now.add(heard.text, result) or final or not go_on:
                    self._emit(self.translated, number, now.shown if go_on and not final else result, final)
            except TranslateError as e:
                self._emit(self.untranslated, number, heard.text, str(e))
            except Exception as e:
                self._emit(self.untranslated, number, heard.text, f"Lỗi khi dịch: {e}")
            if final:
                self._history.append(heard.text)
