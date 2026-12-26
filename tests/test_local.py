import os
import threading
from pathlib import Path

import pytest
from conftest import subtitle_image, wait_until
from PySide6.QtCore import QRect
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


def test_a_translation_already_shown_is_continued_with_the_same_prompt():
    class Model:
        def __init__(self, *replies):
            self.replies, self.asked = list(replies), []

        def go_on(self, prompt, begin, stop):
            self.asked.append((prompt, begin))
            return self.replies.pop(0)

    m = Model("Hôm qua tôi đi chơi", None)
    t = LocalTranslator([("白月", "Bạch Nguyệt")], m)
    assert t.go_on("白月昨天出去玩", "vi", ("谢谢",), "Hôm qua") == "Hôm qua tôi đi chơi"
    assert m.asked == [(build_prompt("白月昨天出去玩", "vi", ("谢谢",), t.names), "Hôm qua")]
    assert t.go_on("2026", "vi") == "2026" and t.go_on("白月昨天", "vi") is None
    assert make_translator(Settings()).go_on and not make_translator(Settings(engine="google")).go_on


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
    w.engine.setCurrentIndex(w.engine.findData("google"))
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


def test_local_model_is_the_default(tmp_path):
    assert Settings().engine == Settings(engine="không có").engine == load_settings().engine == "local"
    (tmp_path / "settings.json").write_text('{"engine": "google"}')
    assert load_settings().engine == "google"  # đã tự chọn bộ khác thì giữ nguyên


def test_default_model_loads_in_background_at_startup(qapp, make, monkeypatch):  # noqa: F811
    loaded, go = [], threading.Event()
    monkeypatch.setattr(MODEL, "_load", lambda: (go.wait(5), loaded.append(threading.current_thread().name)))
    c = make([subtitle_image([])])
    monkeypatch.setattr(c.live_ocr, "load", lambda: None)
    c.run(ask_permission=False)
    assert "Đang mở model Hy-MT3 1.8B" in c.window.status.text() and not loaded  # cửa sổ không phải chờ model
    go.set()
    assert wait_until(qapp, lambda: "sẵn sàng" in c.window.status.text(), 5)
    assert loaded == ["mo-model"] and c.window.switch_button.isHidden()


def test_broken_model_only_offers_google(qapp, make, monkeypatch):  # noqa: F811
    c = make([subtitle_image([])])
    monkeypatch.setattr(c.live_ocr, "load", lambda: None)
    c.run(ask_permission=False)
    w = c.window
    assert wait_until(qapp, lambda: FILE_NAME in w.status.text(), 5)
    assert not w.switch_button.isHidden() and c.settings.engine == "local"
    w.switch_button.click()  # chỉ đổi khi người dùng bấm
    assert c.settings.engine == load_settings().engine == w.engine.currentData() == "google"
    assert w.switch_button.isHidden() and w.status.text() == ""


def test_live_error_offers_google_and_switch_applies_at_once(qapp, make):  # noqa: F811
    class Model:
        def __init__(self, reply):
            self.reply = reply

        def translate(self, texts, target, context=()):
            if self.reply is None:
                raise TranslateError("Model trên máy gặp lỗi.")
            return [f"{self.reply} {target}"] * len(texts)

    c = make([subtitle_image(["We should leave right now."])] * 8 + [subtitle_image(["The train has already left."])])
    c.translator_factory = lambda s: Model(None if s.engine == "local" else s.engine)
    c.start_live(QRect(100, 500, 600, 80), c._get_translator())
    assert wait_until(qapp, lambda: "đổi bộ dịch" in c.overlay.note.text(), 15)
    assert not c.window.switch_button.isHidden() and c.settings.engine == "local"
    c.window.switch_button.click()
    assert wait_until(qapp, lambda: c.overlay.label.text() == "google vi", 15) and c.window.switch_button.isHidden()


def test_switch_to_engine_without_key_stops_live(qapp, make):  # noqa: F811
    c = make([subtitle_image(["We should leave right now."])])
    c.start_live(QRect(100, 500, 600, 80), c._get_translator())
    c.translator_factory = make_translator
    c.window.engine.setCurrentIndex(c.window.engine.findData("deepl"))
    assert c.session is None and "Chưa có khoá DeepL" in c.window.status.text()


def test_region_error_offers_google_only_for_translator(qapp, make):  # noqa: F811
    c = make([])
    c._region_failed("Không đọc thấy chữ nào.")
    assert c.window.switch_button.isHidden()
    c._region_failed("Model trên máy gặp lỗi.", True)
    assert not c.window.switch_button.isHidden()
    c.settings.engine = "google"
    c._region_failed("Không kết nối được.", True)
    assert c.window.switch_button.isHidden()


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
