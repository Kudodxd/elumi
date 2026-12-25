import json
from types import SimpleNamespace as NS

import pytest
import requests

from man_dich.config import Settings
from man_dich.languages import TARGETS
from man_dich.translate import CachedTranslator, ClaudeTranslator, GoogleTranslator, TranslateError, make_translator


class FakeSession:
    def __init__(self, reply, status=200):
        self.reply, self.status, self.calls = reply, status, []

    def post(self, url, params, data, timeout):
        self.calls.append((url, params, data["q"]))
        if isinstance(self.reply, Exception):
            raise self.reply
        body = self.reply(data["q"]) if callable(self.reply) else self.reply
        return NS(status_code=self.status, json=lambda: body)


def google_reply(q):
    return [[[f"<{line}>" + ("\n" if i < q.count("\n") else ""), line] for i, line in enumerate(q.split("\n"))]]


def test_google_batches_and_keeps_order():
    s = FakeSession(google_reply)
    assert GoogleTranslator(s).translate(["one", "two\nlines"], "vi") == ["<one>", "<two lines>"]
    assert len(s.calls) == 1
    url, params, _ = s.calls[0]
    assert params["tl"] == "vi" and "one" not in url and "q" not in params


def test_google_retries_one_by_one_when_lines_do_not_match():
    s = FakeSession(lambda q: [[["merged", q]]])
    assert GoogleTranslator(s).translate(["a", "b"], "vi") == ["merged", "merged"]
    assert [c[2] for c in s.calls] == ["a\nb", "a", "b"]


def test_google_retranslates_items_left_unchanged_in_mixed_batch():
    def reply(q):
        return [[["chào\nI like tea\n2026", q]]] if "\n" in q else [[["Tôi thích trà", q]]]

    s = FakeSession(reply)
    assert GoogleTranslator(s).translate(["hello", "I like tea", "2026"], "vi") == ["chào", "Tôi thích trà", "2026"]
    assert [c[2] for c in s.calls] == ["hello\nI like tea\n2026", "I like tea"]


def test_google_sends_each_writing_system_separately():
    s = FakeSession(google_reply)
    texts = ["Hello", "请不要迟到。", "今日は雨です", "Bye", "안녕"]
    assert GoogleTranslator(s).translate(texts, "vi") == [f"<{t}>" for t in texts]
    assert [c[2] for c in s.calls] == ["Hello\nBye", "请不要迟到。", "今日は雨です", "안녕"]


@pytest.mark.parametrize("reply,status,words", [
    (None, 429, "giới hạn"), (None, 500, "500"), ({"x": 1}, 200, "lạ"), ([[]], 200, "rỗng"),
    (requests.ConnectionError(), 200, "mạng"),
])
def test_google_errors_are_explained(reply, status, words):
    with pytest.raises(TranslateError, match=words):
        GoogleTranslator(FakeSession(reply, status)).translate(["a"], "vi")


def claude(reply=None, stop="end_turn", error=None, model="claude-opus-5-6"):
    calls = []

    def create(**kw):
        calls.append(kw)
        if error:
            raise error
        return NS(stop_reason=stop, content=[NS(type="thinking", thinking=""), NS(type="text", text=reply)])

    client = NS(beta=NS(messages=NS(create=create)))
    return ClaudeTranslator(model=model, client=client), calls


def test_claude_request_and_reply():
    t, calls = claude(json.dumps({"translations": ["Xin chào", "Tạm biệt"]}))
    assert t.translate(["Hello", "Bye"], "vi", ("Earlier",)) == ["Xin chào", "Tạm biệt"]
    kw = calls[0]
    assert "Vietnamese" in kw["system"]
    assert json.loads(kw["messages"][0]["content"]) == {"previous_lines": ["Earlier"], "texts": ["Hello", "Bye"]}
    assert kw["fallbacks"] == "default"


def test_claude_haiku_has_no_fallback_parameter():
    t, calls = claude(json.dumps({"translations": ["x"]}), model="claude-haiku-5-5")
    t.translate(["a"], "vi")
    assert "fallbacks" not in calls[0] and "betas" not in calls[0]


@pytest.mark.parametrize("reply,stop,words", [
    ('{"translations": []}', "end_turn", "không khớp"), ("not json", "end_turn", "không đọc được"),
    ("", "refusal", "từ chối"), ("{", "max_tokens", "giữa chừng"),
    ("{", "schema_enforcement_failed", "giữa chừng"),
])
def test_claude_bad_replies(reply, stop, words):
    with pytest.raises(TranslateError, match=words):
        claude(reply, stop)[0].translate(["a"], "vi")


def test_claude_bad_key_is_explained():
    import anthropic
    import httpx2

    resp = httpx2.Response(401, request=httpx2.Request("POST", "https://example.invalid"))
    with pytest.raises(TranslateError, match="không đúng"):
        claude(error=anthropic.AuthenticationError("no", response=resp, body=None))[0].translate(["a"], "vi")


def test_cache_avoids_repeat_calls():
    calls = []

    class Inner:
        def translate(self, texts, target, context=()):
            calls.append((tuple(texts), target))
            return [f"{target}:{t}" for t in texts]

    c = CachedTranslator(Inner(), size=2)
    assert c.translate(["a", "a", "b"], "vi") == ["vi:a", "vi:a", "vi:b"]
    assert c.translate(["b"], "vi") == ["vi:b"]
    assert c.translate(["b"], "en") == ["en:b"]
    assert calls == [(("a", "b"), "vi"), (("b",), "en")]


def test_factory_follows_settings():
    assert isinstance(make_translator(Settings()).inner, GoogleTranslator)


@pytest.mark.network
@pytest.mark.parametrize("target", ["vi", "en", "ja"])
def test_real_google(target):
    out = GoogleTranslator().translate(["今日は天気がいいですね。", "I like green tea."], target)
    print(TARGETS[target].name, out)
    assert len(out) == 2 and all(out)
    if target != "en":
        assert out[1] != "I like green tea."
