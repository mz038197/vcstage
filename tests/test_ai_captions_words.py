"""即時字幕: the languages and the hard names that a page gives, and the example at the top of stage/ai.js (docs/adr/0015).

As in test_ai_captions.py, the test is the page and the router is a local fake. captions_words_page.js has the tests of
ai.js. They run in Node with the fake browser of captions_page.js, and they run the example as it is written.
"""

import re
import subprocess
from pathlib import Path

import pytest
from fake_router import router, write_key  # noqa: F401 (router is a fixture)
from test_ai_captions import page, vcstage  # noqa: F401 (fixtures)
from window_project import folder  # noqa: F401 (a fixture)

from shell import server

TESTS = Path(__file__).resolve().parent
AI_JS = TESTS.parent / "stage" / "ai.js"
LIST = (TESTS / "captions_words_page.js").read_text(encoding="utf-8").split("const tests = {")[1]


def transcription(router, number=0):  # noqa: F811
    """What the router gets about the words."""
    update, = router.realtime.connection(number).sent("session.update")
    return update["session"]["audio"]["input"]["transcription"]


def starts(page, **options):  # noqa: F811
    one = page()
    one.send(type="start", **options)
    assert one.gets() == {"type": "started"}


# --- what the router gets


def test_the_languages_and_the_keywords_go_to_the_router_as_they_are(router, page):  # noqa: F811
    keywords = ["九份", "Vans Tsai", " 芋圓 "]
    starts(page, languages=["ja", "yue", "zh-hk"], keywords=keywords)
    assert transcription(router) == {"languages": ["ja", "yue", "zh-hk"], "keywords": keywords}


@pytest.mark.parametrize("options", [{}, {"languages": None, "keywords": None}, {"keywords": []}],
                         ids=["nothing", "null", "no keywords"])
def test_without_them_the_languages_are_chinese_and_english(router, page, options):  # noqa: F811
    starts(page, **options)
    assert transcription(router) == {"languages": ["zh-tw", "en"]}


def test_the_most_that_a_page_can_give(router, page):  # noqa: F811
    keywords = [f"{number:050}" for number in range(100)]
    starts(page, languages=["en"] * 10, keywords=keywords)
    assert transcription(router) == {"languages": ["en"] * 10, "keywords": keywords}


# --- what VCStage refuses


@pytest.mark.parametrize("mock", [False, True], ids=["router", "mock"])
@pytest.mark.parametrize("options, code, says", [
    ({"languages": "ja"}, "wrong_languages", "清單"),
    ({"languages": {"ja": True}}, "wrong_languages", "清單"),
    ({"languages": ["ja", 1]}, "wrong_languages", "清單"),
    ({"languages": []}, "wrong_languages", "至少"),
    ({"languages": ["ja", " "]}, "wrong_languages", "代碼"),
    ({"languages": ["日文"]}, "wrong_languages", "代碼"),
    ({"languages": ["ja\n"]}, "wrong_languages", "代碼"),
    ({"languages": ["zh-TW"]}, "wrong_languages", "小寫"),
    ({"languages": ["en-us"]}, "wrong_languages", "代碼"),
    ({"languages": ["en"] * 11}, "wrong_languages", "最多 10 個"),
    ({"keywords": "九份"}, "wrong_keywords", "清單"),
    ({"keywords": ["九份", None]}, "wrong_keywords", "清單"),
    ({"keywords": ["九份", " "]}, "wrong_keywords", "空白"),
    ({"keywords": ["九份\n金瓜石"]}, "wrong_keywords", "換行"),
    ({"keywords": ["九份\r"]}, "wrong_keywords", "換行"),
    ({"keywords": ["<b>九份"]}, "wrong_keywords", "<"),
    ({"keywords": ["九份>"]}, "wrong_keywords", ">"),
    ({"keywords": ["九份"] * 101}, "wrong_keywords", "最多 100 個"),
    ({"keywords": ["九" * 51]}, "wrong_keywords", "最多 50 字"),
], ids=lambda value: str(value)[:40] if isinstance(value, dict) else "")
def test_a_wrong_form_is_refused_in_chinese_and_the_router_gets_no_connection(router, page, monkeypatch, mock, options, code, says):  # noqa: F811
    monkeypatch.setattr(server, "MOCK", mock)
    one = page()
    one.send(type="start", **options)
    words, end = one.ends()
    assert words == [] and end["code"] == code and says in end["message"]
    assert router.realtime.connections == []
    starts(page)   # the microphone is free again


# --- stage/ai.js


@pytest.mark.parametrize("name", re.findall(r"^  async (\w+)\(\)", LIST, re.MULTILINE))
def test_captions(name):
    done = subprocess.run(["node", str(TESTS / "captions_words_page.js"), str(AI_JS), name],
                          capture_output=True, encoding="utf-8", timeout=30)
    assert done.returncode == 0, done.stderr
