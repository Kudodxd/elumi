"""Tách từ và cách đọc trên Windows: janome cho tiếng Nhật, jieba và pypinyin cho tiếng Trung."""
import re
import threading
from functools import lru_cache

from ..words import Word, language_of

# Phần đuôi janome cắt rời khỏi động từ, tính từ (借り/まし/た): ghép lại thành một từ.
_TAILS = ("助動詞", "動詞,接尾", "動詞,非自立")
_HEADS = ("動詞", "形容詞")


@lru_cache(maxsize=1)
def _japanese():
    from janome.tokenizer import Tokenizer

    return Tokenizer()


@lru_cache(maxsize=1)
def _chinese():
    import jieba

    jieba.setLogLevel(60)
    jieba.initialize()
    return jieba


def prepare():
    """Mở sẵn từ điển ở luồng nền: lần đầu mất vài giây."""
    threading.Thread(target=lambda: (_japanese(), _chinese()), name="mo-tu-dien", daemon=True).start()


def split(text: str) -> tuple[Word, ...]:
    """Các từ trong câu, vị trí và độ dài đếm theo UTF-16."""
    language, found, at = language_of(text), [], 0
    parts = {"ja": _split_japanese, "zh-Hans": _split_chinese}.get(language, _split_spaces)(text)
    for part, reading in parts:
        length = len(part.encode("utf-16-le")) // 2
        if any(c.isalnum() for c in part):
            found.append(Word(part, at, length, reading if re.search("[\u3400-\u9fff]", part) else ""))
        at += length
    return tuple(found)


def _split_spaces(text: str) -> list[tuple[str, str]]:
    return [(part, "") for part in re.findall(r"\w+(?:['’.\-]\w+)*|\W+", text)]


def _split_chinese(text: str) -> list[tuple[str, str]]:
    from pypinyin import Style, lazy_pinyin

    return [(part, "".join(lazy_pinyin(part, style=Style.TONE))) for part in _chinese().cut(text)]


def _split_japanese(text: str) -> list[tuple[str, str]]:
    parts, joins, at = [], False, 0  # joins: từ đang ghép là động từ hoặc tính từ
    for token in _japanese().tokenize(text):
        start = text.index(token.surface, at)
        if start > at:  # janome bỏ khoảng trắng
            parts.append((text[at:start], ""))
            joins = False
        at = start + len(token.surface)
        kind, reading = token.part_of_speech, _hiragana(token.reading, token.surface)
        if joins and (kind.startswith(_TAILS) or kind.startswith("助詞,接続助詞") and token.surface in "てで"):
            parts[-1] = parts[-1][0] + token.surface, parts[-1][1] + reading
        else:
            parts.append((token.surface, reading))
            joins = kind.startswith(_HEADS)
    return parts


def _hiragana(reading: str, surface: str) -> str:
    """janome ghi cách đọc bằng katakana, "*" là không biết."""
    reading = surface if reading == "*" else reading
    return "".join(chr(ord(c) - 0x60) if "ァ" <= c <= "ヶ" else c for c in reading)
