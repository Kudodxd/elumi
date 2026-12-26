import json
from types import SimpleNamespace as NS

import pytest
import requests

from man_dich.config import Settings
from man_dich.languages import TARGETS
from man_dich import config
from man_dich.translators import (
    ENGINES, Backoff, CachedTranslator, ClaudeTranslator, DeepLTranslator, GoogleTranslator, PoliteTranslator,
    RateLimited, TranslateError, make_translator,
)
from man_dich.translators.deepl import FREE, MAIN
from man_dich.translators.local import LocalTranslator


class FakeSession:
    def __init__(self, reply, status=200):
        self.reply, self.status, self.calls = reply, status, []

    def post(self, url, params, data, timeout):
        self.calls.append((url, params, data["q"]))
        if isinstance(self.reply, Exception):
            raise self.reply
        body = self.reply(data["q"]) if callable(self.reply) else self.reply
        return NS(status_code=self.status, json=lambda: body, headers={})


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


@pytest.mark.parametrize("a,b", [("100 yen", "10 yen"), ("Do it", "Don't"), ("Go?", "Go!"), ("1.5", "15")])
def test_cache_never_mixes_up_different_lines(a, b):
    c = CachedTranslator(NS(translate=lambda texts, target, context=(): [f"<{t}>" for t in texts]))
    assert c.translate([a], "vi") + c.translate([b], "vi") == [f"<{a}>", f"<{b}>"]


# --- Bị giới hạn lượt gọi ---

class Clock:
    now = 1000.0

    def __call__(self):
        return self.now


def polite(outcomes, clock):
    """outcomes: lần lượt là bản dịch hoặc lỗi của từng lần gọi thật."""
    calls = []

    def translate(texts, target, context=()):
        calls.append(texts)
        out = outcomes.pop(0)
        if isinstance(out, Exception):
            raise out
        return [out]

    return PoliteTranslator(NS(translate=translate), "Google Translate", Backoff(clock)), calls


def test_rate_limit_stops_calls_and_waits_longer_each_time():
    clock = Clock()
    t, calls = polite([RateLimited("x"), RateLimited("x"), RateLimited("x"), "chào", RateLimited("x")], clock)
    for wait in (30, 60, 120):
        with pytest.raises(RateLimited, match="đang chặn"):
            t.translate(["a"], "vi")
        sent = len(calls)
        clock.now += wait - 1
        with pytest.raises(RateLimited, match="1 giây"):
            t.translate(["b"], "vi")
        assert len(calls) == sent  # đang chờ thì không gửi gì
        clock.now += 1
    assert t.translate(["c"], "vi") == ["chào"]
    with pytest.raises(RateLimited, match="30 giây"):  # chạy lại được thì đếm lại từ đầu
        t.translate(["d"], "vi")


def test_rate_limit_respects_server_wait_and_has_a_ceiling():
    clock = Clock()
    b = Backoff(clock)
    b.blocked(300)
    assert b.remaining() == 300
    for _ in range(12):
        clock.now += b.remaining()
        b.blocked()
    assert b.remaining() == Backoff.LONGEST_WAIT


def test_only_one_probe_after_waiting_and_parallel_blocks_count_once():
    clock = Clock()
    b = Backoff(clock)
    b.blocked()
    b.blocked()  # câu gửi cùng lúc cũng bị chặn
    assert b.remaining() == 30
    clock.now += 30
    assert b.enter() == 0 and b.enter() > 0
    b.finished_otherwise()  # lần thử hỏng vì mất mạng: cho thử lại
    assert b.enter() == 0


def test_other_errors_do_not_start_a_wait():
    t, calls = polite([TranslateError("mất mạng"), "chào"], Clock())
    with pytest.raises(TranslateError, match="mất mạng"):
        t.translate(["a"], "vi")
    assert t.translate(["a"], "vi") == ["chào"]


def test_google_429_reports_retry_after():
    s = NS(post=lambda *a, **k: NS(status_code=429, headers={"Retry-After": "77"}))
    with pytest.raises(RateLimited) as e:
        GoogleTranslator(s).translate(["a"], "vi")
    assert e.value.retry_after == 77


# --- DeepL ---

LANGS = [{"lang": c, "usable_as_target": t} for c, t in
         (("vi", True), ("en", False), ("en-US", True), ("zh-Hans", True), ("ja", True), ("xx", False))]


class DeepLServer:
    """Máy chủ DeepL giả: chỉ nhận khoá ở một địa chỉ, có thể trả lỗi khi dịch."""

    def __init__(self, host, status=200, headers=None):
        self.host, self.status, self.headers, self.calls = host, status, headers or {}, []

    def request(self, method, url, headers, timeout, json=None, params=None):
        self.calls.append((method, url, headers, json or params))
        if not url.startswith(self.host + "/"):
            return NS(status_code=403, headers={})
        if url.endswith("/v3/languages"):
            return NS(status_code=200, headers={}, json=lambda: LANGS)
        body = {"translations": [{"text": f"<{t}>"} for t in json["text"]]}
        return NS(status_code=self.status, headers=self.headers, json=lambda: body)


@pytest.mark.parametrize("key,host", [("k:fx", FREE), ("k", MAIN)])
def test_deepl_request(key, host):
    s = DeepLServer(host)
    t = DeepLTranslator(key, s)
    assert t.translate(["a", "b"], "vi", ("trước",)) == ["<a>", "<b>"]
    t.translate(["c"], "zh-CN")
    assert [c[1] for c in s.calls] == [host + p for p in ("/v3/languages", "/v2/translate", "/v2/translate")]
    assert s.calls[1][3] == {"text": ["a", "b"], "target_lang": "VI", "context": "trước"}
    assert s.calls[2][3] == {"text": ["c"], "target_lang": "ZH-HANS"}
    assert s.calls[1][2] == {"Authorization": f"DeepL-Auth-Key {key}"} and key not in s.calls[1][1]


def test_deepl_key_that_does_not_follow_the_suffix_rule_still_works():
    s = DeepLServer(FREE)
    t = DeepLTranslator("khoa-kieu-moi", s)
    assert t.translate(["a"], "vi") == ["<a>"]
    before = len(s.calls)
    t.translate(["b"], "vi")
    assert len(s.calls) == before + 1 and s.calls[-1][1].startswith(FREE)


@pytest.mark.parametrize("status,words", [(456, "hết số ký tự"), (400, "400"), (503, "503")])
def test_deepl_errors_are_explained(status, words):
    with pytest.raises(TranslateError, match=words):
        DeepLTranslator("k", DeepLServer(MAIN, status)).translate(["a"], "vi")


def test_deepl_bad_key_unsupported_language_and_limit():
    with pytest.raises(TranslateError, match="từ chối khoá"):
        DeepLTranslator("k", DeepLServer("https://khong-co")).translate(["a"], "vi")
    with pytest.raises(TranslateError, match="chưa hỗ trợ"):
        DeepLTranslator("k", DeepLServer(MAIN)).translate(["a"], "ko")
    with pytest.raises(RateLimited) as e:
        DeepLTranslator("k", DeepLServer(MAIN, 429, {"Retry-After": "5"})).translate(["a"], "vi")
    assert e.value.retry_after == 5


def test_deepl_network_error_never_carries_the_key():
    import traceback

    def request(method, url, headers, timeout, **kw):
        raise requests.ConnectionError(f"lỗi khi gửi {headers}")

    with pytest.raises(TranslateError, match="mạng") as e:
        DeepLTranslator("bi-mat-123", NS(request=request)).translate(["a"], "vi")
    shown = "".join(traceback.format_exception(e.value))
    assert "bi-mat-123" not in str(e.value) and e.value.__cause__ is None and "lỗi khi gửi" not in shown


# --- Chọn bộ dịch ---

def test_factory_follows_settings():
    assert isinstance(make_translator(Settings()).inner.inner, LocalTranslator)
    assert isinstance(make_translator(Settings(engine="google")).inner.inner, GoogleTranslator)
    with pytest.raises(TranslateError, match="Chưa có khoá DeepL"):
        make_translator(Settings(engine="deepl"))
    for engine in ("deepl", "claude"):
        config.save_api_key(engine, f" khoa-{engine} ")
    assert config.load_api_key("deepl") == "khoa-deepl" and config.load_api_key("claude") == "khoa-claude"
    assert isinstance(make_translator(Settings(engine="deepl")).inner.inner, DeepLTranslator)
    assert set(ENGINES) == set(config.ENGINES)


@pytest.mark.network
@pytest.mark.parametrize("target", ["vi", "en", "ja"])
def test_real_google(target):
    out = GoogleTranslator().translate(["今日は天気がいいですね。", "I like green tea."], target)
    print(TARGETS[target].name, out)
    assert len(out) == 2 and all(out)
    if target != "en":
        assert out[1] != "I like green tea."
