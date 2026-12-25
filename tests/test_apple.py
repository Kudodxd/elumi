import json
import sys

import pytest

from man_dich.config import Settings
from man_dich.translators import ENGINES, TranslateError
from man_dich.translators.apple import SOURCE, AppleTranslator, Helper

FAKE = """import json,sys,time
for line in sys.stdin:
    r=json.loads(line); t=r["texts"][0]
    if t=="treo": time.sleep(9)
    if t=="chết": sys.exit()
    print(json.dumps({"missing":"es","error":"x"} if t=="es" else {"error":"hỏng"} if t=="lỗi" else
          {"texts":[r["target"]+":"+x+"|"+"/".join(r["context"]) for x in r["texts"]]}),flush=True)
"""


@pytest.fixture
def helper():
    h = Helper(command=[sys.executable, "-c", FAKE])
    h.TIMEOUT = 0.6
    yield h
    h.unload()
    assert not h.running


def test_keeps_one_process_and_passes_context(helper):
    t = AppleTranslator(helper)
    helper.TIMEOUT = 10
    assert t.translate(["a", "b"], "zh-CN", ("trước",)) == ["zh-Hans:a|trước", "zh-Hans:b|trước"]
    first = helper._process
    assert t.translate(["c"], "vi") == ["vi:c|"] and helper._process is first


def test_missing_language_and_errors_are_explained(helper):
    helper.TIMEOUT = 10
    with pytest.raises(TranslateError, match="Tiếng Tây Ban Nha"):
        AppleTranslator(helper).translate(["es"], "vi")
    with pytest.raises(TranslateError, match="hỏng"):
        AppleTranslator(helper).translate(["lỗi"], "vi")


@pytest.mark.parametrize("word", ["treo", "chết"])
def test_restarts_after_no_answer(helper, word):
    t = AppleTranslator(helper)
    with pytest.raises(TranslateError, match="không trả lời"):
        t.translate([word], "vi")
    helper.TIMEOUT = 10
    assert t.translate(["a"], "vi") == ["vi:a|"]


def test_engine_is_optional_and_never_downloads():
    assert Settings().engine == "google" and ENGINES["apple"].on_device and not ENGINES["apple"].uses_names
    code = SOURCE.read_text()
    assert "prepareTranslation" not in code and json.dumps("missing") in code
