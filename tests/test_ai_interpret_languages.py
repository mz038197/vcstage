"""The settings of 即時口譯 (VC-600): the language, the sound, the original words, and the characters of Taiwan.

As in test_ai_interpret.py, the test is the page and the router is a local fake. The rules of the characters and the words are
in shell/taiwan.py, and test_ai_captions_taiwan.py has a row for each word. Here are the rows that the spec names.
"""

import shutil
import subprocess
import sys
from pathlib import Path

import pytest
from fake_router import router  # noqa: F401 (a fixture)
from test_ai_captions import page as browser_page, vcstage  # noqa: F401 (two fixtures)
from test_ai_captions_taiwan import no_opencc  # noqa: F401 (a fixture)
from test_ai_interpret import STOPPED, page  # noqa: F401 (a fixture)
from window_project import folder  # noqa: F401 (a fixture)

from shell import server

REPO = Path(__file__).resolve().parent.parent

LANGUAGES = ["en", "ja", "ko", "zh", "es", "fr", "de", "pt", "it", "ru", "hi", "id", "vi"]


def starts(router, page, **options):  # noqa: F811
    """The page and the router after the start with these settings."""
    one = page()
    one.send(type="start", **options)
    assert one.gets() == {"type": "started"}
    return one, router.realtime.connection()


def settings(there):
    there.wait_for(lambda: there.sent("session.update"))   # the start can come first: the router answers its own settings too
    update, = there.sent("session.update")
    return update["session"]["audio"]


def refused(router, page, **options):  # noqa: F811
    """A start that VCStage refuses: its end. The router got no connection."""
    one = page()
    one.send(type="start", **options)
    texts, end = one.ends()
    assert texts == [] and router.realtime.connections == []
    return end


# --- the language


@pytest.mark.parametrize("to, language", [*((language, language) for language in LANGUAGES), ("zh-tw", "zh"), (None, "en")])
def test_the_router_gets_the_language_of_the_page(router, page, to, language):  # noqa: F811
    _, there = starts(router, page, to=to)
    assert settings(there)["output"] == {"language": language}


@pytest.mark.parametrize("to", ["th", "zh-TW", "zh-hant", "", 5, ["en"], {"to": "en"}, True], ids=str)
def test_another_language_gets_the_list_and_no_connection(router, page, to):  # noqa: F811
    end = refused(router, page, to=to)
    assert end["code"] == "unknown_language" and "語言" in end["message"]
    assert all(f"{language}（" in end["message"] for language in LANGUAGES)


@pytest.mark.parametrize("options", [{"to": "ja"}, {"original": True}, {"to": "ja", "original": True}], ids=str)
def test_it_starts_only_when_the_ai_service_has_the_settings_of_the_page(router, page, options):  # noqa: F811
    """The router first says its own settings: English without the original words."""
    router.realtime.starts = False
    one = page()
    one.send(type="start", **options)
    there = router.realtime.connection()
    there.wait_for(lambda: there.sent("session.update"))
    with pytest.raises(TimeoutError):   # the answer to the router itself is not the answer to VCStage
        one.gets(0.5)
    there.says("session.updated", session=there.sent("session.update")[0]["session"])
    assert one.gets() == {"type": "started"}


# --- the original words


def test_the_page_gets_all_the_original_words_so_far(router, page):  # noqa: F811
    one, there = starts(router, page, original=True)
    assert isinstance(settings(there)["input"]["transcription"], dict)   # the router: an object turns them on
    there.says("session.input_transcript.delta", delta="歡迎")
    assert one.words() == {"text": "", "original": "歡迎"}
    there.translates_text("Welcome")
    assert one.words() == {"text": "Welcome", "original": "歡迎"}
    there.says("session.input_transcript.delta", delta="來九份。")
    assert one.words() == {"text": "Welcome", "original": "歡迎來九份。"}


@pytest.mark.parametrize("options", [{}, {"original": False}, {"original": None}], ids=str)
def test_without_the_original_words_nothing_turns_them_on(router, page, options):  # noqa: F811
    one, there = starts(router, page, to="zh", **options)
    assert settings(there) == {"input": {"transcription": None}, "output": {"language": "zh"}}
    there.says("session.input_transcript.delta", delta="Hello")   # also when the router gives them
    there.translates_text("你好")
    assert one.words() == {"text": "你好", "original": ""}
    one.send(type="stop")
    assert one.ends() == ([], STOPPED)
    assert len(there.sent("session.update")) == 1


# --- the sound


@pytest.mark.parametrize("options", [{}, {"sound": True}, {"sound": None}], ids=str)
def test_the_page_gets_the_sound(router, page, options):  # noqa: F811
    one, there = starts(router, page, **options)
    there.translates_sound(b"\x01\x00")
    assert one.sound() == b"\x01\x00"


def test_with_the_sound_off_the_page_gets_only_the_words(router, page):  # noqa: F811
    one, there = starts(router, page, sound=False)
    there.translates_sound(b"\x01\x00")
    there.translates_text("Hi")
    assert one.words() == {"text": "Hi", "original": ""}   # it fails when a sound comes first
    there.translates_sound(b"\x02\x00")
    one.send(type="stop")
    assert one.gets() == STOPPED


@pytest.mark.parametrize("name", ["sound", "original"])
@pytest.mark.parametrize("value", ["false", 0, 1, [], {}], ids=str)
def test_a_switch_is_true_or_false(router, page, name, value):  # noqa: F811
    end = refused(router, page, **{name: value})
    assert end["code"] == "bad_request"
    assert end["message"].startswith(f"{name} 只能是 true（") and "false（" in end["message"]


# --- the characters and the words of Taiwan


def translates(router, page, *parts, **options):  # noqa: F811
    """What is on the page after the router gave these parts of the translation."""
    one, there = starts(router, page, **options)
    for part in parts:
        there.translates_text(part)
        words = one.words()
    return words["text"]


@pytest.mark.parametrize("to", ["zh", "zh-tw"])
def test_a_character_in_two_parts_is_converted_with_the_whole_translation(router, page, to):  # noqa: F811
    one, there = starts(router, page, to=to)
    there.translates_text("我的头")
    assert one.words()["text"] == "我的頭"
    there.translates_text("发很长。")
    assert one.words()["text"] == "我的頭髮很長。"
    there.translates_text("后来剪短了")
    assert one.words()["text"] == "我的頭髮很長。後來剪短了"


# test_the_words_of_taiwan in test_ai_captions_taiwan.py has more rows of the same list.
@pytest.mark.parametrize("given, text", [
    ("视频通话、看视频、软件、网络、土豆、头发干了、臺灣", "視訊通話、看影片、軟體、網路、馬鈴薯、頭髮乾了、台灣"),
    ("电视频道、柔软、联络、本土豆腐、头发干嘛、颱風", "電視頻道、柔軟、聯絡、本土豆腐、頭髮幹嘛、颱風"),
    ("简短信件、提出租车", "簡短信件、提出租車"),
    ("文件、对象、项目", "文件、對象、項目"),
])
def test_the_words_that_change_and_the_words_that_stay(router, page, given, text):  # noqa: F811
    assert translates(router, page, given, to="zh") == text


@pytest.mark.parametrize("to", ["ja", "en"])
def test_another_language_is_not_converted(router, page, to):  # noqa: F811
    assert translates(router, page, "学校の软件", to=to) == "学校の软件"


def test_the_original_words_are_not_converted(router, page):  # noqa: F811
    one, there = starts(router, page, to="zh", original=True)
    there.says("session.input_transcript.delta", delta="学校の软件")
    there.translates_text("学校的软件")
    one.words()
    assert one.words() == {"text": "學校的軟體", "original": "学校の软件"}


def test_without_opencc_the_translation_is_as_the_router_gives_it(router, page, no_opencc):  # noqa: F811
    one, there = starts(router, page, to="zh")
    there.translates_sound(b"\x01\x00")
    there.translates_text("学校的软件")
    assert (one.sound(), one.words()["text"]) == (b"\x01\x00", "学校的软件")
    one.send(type="stop")
    assert one.ends() == ([], STOPPED)


def test_without_opencc_vcstage_opens(tmp_path):
    """In a copy, so it does not read the .env of this project."""
    for name in ("shell", "stage"):
        shutil.copytree(REPO / name, tmp_path / name, ignore=shutil.ignore_patterns("__pycache__"))
    code = ("import sys; sys.modules['opencc'] = None; sys.path.insert(0, '.')\n"
            "from fastapi.testclient import TestClient; from shell import server\n"
            "assert server.ROOT.samefile('.')\n"
            "print(TestClient(server.app, base_url='http://127.0.0.1:8790', client=('127.0.0.1', 1)).get('/').status_code)")
    done = subprocess.run([sys.executable, "-c", code], cwd=tmp_path, capture_output=True, encoding="utf-8", timeout=60)
    assert done.stdout.strip() == "200", done.stderr


# --- 模擬模式


def test_the_mock_mode_also_shows_original_words_when_they_are_on(router, page, monkeypatch):  # noqa: F811
    monkeypatch.setattr(server, "MOCK", True)
    one = page()
    one.send(type="start", original=True)
    assert one.gets() == {"type": "started"}
    one.speaks(0.3)
    one.send(type="stop")
    shown = one.words()
    while (message := one.gets())["type"] == "words":
        shown = message
    assert shown["text"] and shown["original"] and message == STOPPED
    assert router.realtime.connections == []
