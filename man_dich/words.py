"""Từ trong câu và cách đọc của nó, nhờ bộ tách từ và từ điển có sẵn trong macOS.

Windows không có sẵn nên dùng windows/words.py.

Vị trí và độ dài đếm theo UTF-16, giống Qt.
"""
import ctypes
import re
import sys
from dataclasses import dataclass
from functools import lru_cache

_DICTIONARY = ("/System/Library/Frameworks/CoreServices.framework/Frameworks/"
               "DictionaryServices.framework/DictionaryServices")


@dataclass(frozen=True)
class Word:
    text: str
    start: int
    length: int
    reading: str = ""  # pinyin của chữ Hán, kana của chữ Nhật


def language_of(text: str) -> str:
    """Có kana là tiếng Nhật, chỉ có chữ Hán là tiếng Trung; còn lại để macOS tự nhận ra."""
    if re.search("[\u3041-\u30ff]", text):
        return "ja"
    return "zh-Hans" if re.search("[\u3400-\u9fff]", text) else ""


def word_at(text: str, index: int) -> Word | None:
    """Từ chứa chữ ở vị trí này; None nếu là dấu câu, khoảng trắng hay ngoài câu."""
    if index < 0:
        return None
    return next((w for w in words(text) if w.start <= index < w.start + w.length), None)


@lru_cache(maxsize=64)
def words(text: str) -> tuple[Word, ...]:
    if sys.platform != "darwin":
        from .windows.words import split

        return split(text)
    language, units = language_of(text), text.encode("utf-16-le")
    tokens = _tokens(text, language)
    if language == "ja":
        tokens = _joined(tokens, _dictionary_ends(text, [start for start, _, _ in tokens]))
    found = []
    for start, end, latin in tokens:
        part = units[2 * start:2 * end].decode("utf-16-le")
        reading = latin if language and re.search("[\u3400-\u9fff]", part) else ""
        found.append(Word(part, start, end - start, _kana(reading) if reading and language == "ja" else reading))
    return tuple(found)


def _tokens(text: str, language: str) -> list[tuple[int, int, str]]:
    """(chỗ bắt đầu, chỗ kết thúc, phiên âm Latin) của từng từ."""
    import CoreFoundation as cf

    tokenizer = cf.CFStringTokenizerCreate(None, text, (0, len(text.encode("utf-16-le")) // 2),
                                           cf.kCFStringTokenizerUnitWord,
                                           cf.CFLocaleCreate(None, language) if language else None)
    found = []
    while cf.CFStringTokenizerAdvanceToNextToken(tokenizer):
        start, length = cf.CFStringTokenizerGetCurrentTokenRange(tokenizer)
        latin = cf.CFStringTokenizerCopyCurrentTokenAttribute(
            tokenizer, cf.kCFStringTokenizerAttributeLatinTranscription)
        found.append((start, start + length, str(latin or "")))
    return found


def _joined(tokens, ends: dict[int, int]) -> list[tuple[int, int, str]]:
    """Bộ tách từ cắt vụn tiếng Nhật (借り/まし/た): ghép lại theo từ điển, nếu khớp đúng ranh giới từ."""
    stops, found = {end for _, end, _ in tokens}, []
    for start, end, latin in tokens:
        if found and start < found[-1][1]:
            found[-1] = (*found[-1][:2], found[-1][2] + latin)
        else:
            found.append((start, max(end, ends[start]) if ends.get(start) in stops else end, latin))
    return found


class _Range(ctypes.Structure):
    _fields_ = [("location", ctypes.c_long), ("length", ctypes.c_long)]


def _dictionary_ends(text: str, starts) -> dict[int, int]:
    """Chỗ kết thúc của từ dài nhất trong từ điển macOS bắt đầu đúng ở từng vị trí."""
    import objc
    from Foundation import NSString

    find = ctypes.CDLL(_DICTIONARY).DCSGetTermRangeInString
    find.argtypes, find.restype = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_long], _Range
    string = NSString.stringWithString_(text).nsstring()
    ends = {}
    for start in starts:
        r = find(None, objc.pyobjc_id(string), start)
        if r.location == start:
            ends[start] = start + r.length
    return ends


def _kana(latin: str) -> str:
    from Foundation import NSString, NSStringTransformLatinToHiragana

    return str(NSString.stringWithString_(latin).stringByApplyingTransform_reverse_(
        NSStringTransformLatinToHiragana, False) or "")
