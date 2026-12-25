import os
from pathlib import Path

import pytest
from conftest import subtitle_image, wait_until
from PySide6.QtWidgets import QInputDialog

from man_dich.config import Settings, load_settings
from man_dich.languages import TARGETS
from man_dich.translators import TranslateError, make_translator
from man_dich.translators.local import (
    BIG_FILE_NAME, BIG_MODEL, FILE_NAME, MODEL, LocalModel, LocalTranslator, build_prompt, parse_names, too_long)
from test_app import make  # noqa: F401

REAL = Path(__file__).resolve().parent.parent / "models" / FILE_NAME


class FakeModel:
    def __init__(self, *replies):
        self.replies, self.prompts = list(replies), []

    def ask(self, prompt):
        self.prompts.append(prompt)
        return self.replies.pop(0)


def test_names_table():
    assert parse_names("白月 = Bạch Nguyệt\n\nsai mẫu\n= x\nAnna=An Na = chị") == [
        ("白月", "Bạch Nguyệt"), ("Anna", "An Na = chị")]


def test_prompt_has_only_names_that_appear():
    names = [("白月", "Bạch Nguyệt"), ("anna", "An Na")]
    p = build_prompt("白月睡了吗", "vi", ("谢谢爸",), names)
    assert "白月 翻译成 Bạch Nguyệt" in p and "An Na" not in p and "谢谢爸" in p and p.endswith("白月睡了吗")
    assert "翻译成 An Na" in build_prompt("Anna!", "vi", (), names)
    assert "背景信息" not in build_prompt("x", "vi") and "日语" in build_prompt("x", "ja")
    assert all(lang.chinese for lang in TARGETS.values())


def test_retries_without_context_when_previous_lines_leak():
    leaked = "Bạch Nguyệt: Xin lỗi, tôi chỉ có thể ở bên bạn đến đây thôi. Nếu có kiếp sau thì tôi không muốn gặp lại."
    m = FakeModel(leaked, "Bạch Nguyệt")
    assert LocalTranslator((), m).translate(["白月"], "vi", ("对不起",)) == ["Bạch Nguyệt"]
    assert "对不起" in m.prompts[0] and "对不起" not in m.prompts[1]
    assert not too_long("Hi", "Xin chào bạn nhé") and too_long("白月", leaked)


def test_numbers_are_kept_and_empty_reply_is_an_error():
    m = FakeModel("")
    assert LocalTranslator((), m).translate(["2026", "10 : 30"], "vi") == ["2026", "10 : 30"] and not m.prompts
    with pytest.raises(TranslateError, match="không trả về"):
        LocalTranslator((), m).translate(["a"], "vi")


@pytest.mark.parametrize("engine, name", [("local", FILE_NAME), ("local7b", BIG_FILE_NAME)])
def test_missing_model_is_explained_and_never_falls_back(monkeypatch, engine, name):
    import requests

    monkeypatch.setattr(requests.Session, "request", lambda *a, **k: pytest.fail("không được gửi chữ ra ngoài"))
    with pytest.raises(TranslateError, match=name):
        make_translator(Settings(engine=engine)).translate(["hello"], "vi")


def test_window_reports_loading_and_error(qapp, make, monkeypatch):  # noqa: F811
    c = make([subtitle_image([])])
    w = c.window
    w.engine.setCurrentIndex(w.engine.findData("local"))
    assert "Đang mở" in w.status.text() and "không gửi đi đâu" in w.privacy.text()
    assert wait_until(qapp, lambda: FILE_NAME in w.status.text(), 5)
    monkeypatch.setattr(QInputDialog, "getMultiLineText", lambda *a: ("白月 = Bạch Nguyệt", True))
    assert w.form.isRowVisible(w.names_button)
    w.names_button.click()
    assert load_settings().names == "白月 = Bạch Nguyệt" and load_settings().engine == "local"
    w.engine.setCurrentIndex(w.engine.findData("local7b"))
    assert w.form.isRowVisible(w.names_button) and "không gửi đi đâu" in w.privacy.text()
    assert wait_until(qapp, lambda: BIG_FILE_NAME in w.status.text(), 5)
    w.engine.setCurrentIndex(w.engine.findData("google"))
    assert not w.form.isRowVisible(w.names_button) and w.status.text() == ""


def test_default_engine_is_unchanged():
    assert Settings().engine == "google"


@pytest.mark.skipif(not REAL.exists(), reason="chưa tải model")
def test_real_model(monkeypatch):
    monkeypatch.setenv("MANDICH_MODELS", str(REAL.parent))
    t = make_translator(Settings(engine="local", names="白月 = Bạch Nguyệt"))
    assert not MODEL.loaded
    out = t.translate(["白月睡了吗", "I have 10 minutes."], "vi", ("谢谢爸",))
    assert "Bạch Nguyệt" in out[0] and "10" in out[1]
    MODEL.unload()
    assert not MODEL.loaded


@pytest.mark.skipif(not (REAL.parent / BIG_FILE_NAME).exists(), reason="chưa tải model 7B")
def test_real_big_model(monkeypatch):
    monkeypatch.setenv("MANDICH_MODELS", str(REAL.parent))
    out = make_translator(Settings(engine="local7b", names="白月 = Bạch Nguyệt")).translate(["白月睡了吗"], "vi", ("谢谢爸",))
    assert "Bạch Nguyệt" in out[0] and not MODEL.loaded
    BIG_MODEL.unload()
    assert not BIG_MODEL.loaded
