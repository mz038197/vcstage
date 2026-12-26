"""The explanation of 即時口譯 at the top of stage/ai.js, and its example (VC-600).

The tests compare the names, the numbers and the codes of the explanation with the program. interpret_words_page.js runs the
example in Node with the fake browser of interpret_page.js. One test gives what the example sends to VCStage, with a
local fake router.
"""

import json
import re
import subprocess
from pathlib import Path

import pytest
from fake_router import router  # noqa: F401 (router is a fixture)
from test_ai_captions import page as browser_page, vcstage  # noqa: F401 (two fixtures)
from test_ai_interpret import page  # noqa: F401 (a fixture)
from window_project import folder  # noqa: F401 (a fixture)

from shell import ai, ai_interpret

TESTS = Path(__file__).resolve().parent
AI_JS = TESTS.parent / "stage" / "ai.js"
LIST = (TESTS / "interpret_words_page.js").read_text(encoding="utf-8").split("const tests = {")[1]
COMMENT, PROGRAM = AI_JS.read_text(encoding="utf-8").split("\nconst ai =")
TOLD = COMMENT.partition("\n// 即時口譯：")[2]
RULES, _, REST = TOLD.partition("結束的 code")
ENDS, _, REST = REST.partition("不能開始的 code")
STARTS, _, EXAMPLE = REST.partition("// 例子（即時口譯）")


def in_node(name):
    done = subprocess.run(["node", str(TESTS / "interpret_words_page.js"), str(AI_JS), name],
                          capture_output=True, encoding="utf-8", timeout=30)
    assert done.returncode == 0, done.stderr
    return done.stdout


def codes(text):
    return set(re.findall(r'"([a-z]+(?:_[a-z]+)*)"', text))


def rule(*words):
    """The one rule with these words, also when it has more than one line."""
    found, = [one for one in re.split(r"\n//   - ", RULES) if all(word in one for word in words)]
    return found


# --- the example


@pytest.mark.parametrize("name", re.findall(r"^  async (\w+)\(\)", LIST, re.MULTILINE))
def test_the_example(name):
    in_node(name)


def test_vcstage_takes_the_two_directions_of_the_example_as_they_are(router, page):  # noqa: F811
    messages = json.loads(in_node("start_messages"))
    for number, (message, language) in enumerate(zip(messages, ["en", "zh"], strict=True)):
        one = page()
        one.send(**message)
        assert one.gets() == {"type": "started"}
        there = router.realtime.connection(number)
        there.wait_for(lambda there=there: there.sent("session.update"))   # the start can come first
        update, = there.sent("session.update")
        assert update["session"] == {"audio": {"input": {"transcription": None}, "output": {"language": language}}}
        one.send(type="stop")
        one.ends()


def test_the_example_has_no_key():
    assert EXAMPLE and not re.search(r"key|token|authorization|bearer|金鑰", EXAMPLE, re.IGNORECASE)


# --- the codes


def test_each_end_of_an_interpretation_is_in_the_explanation():
    router_ends = {ours if isinstance(ours, str) else ours[0] for ours in ai_interpret.ENTRY.router_codes.values()}
    assert codes(ENDS) == router_ends | set(ai_interpret.BROKEN) | {ai_interpret.STOPPED[0], "microphone_lost"}
    assert '"microphone_lost"' in PROGRAM


def test_each_reason_why_an_interpretation_does_not_start_is_in_the_explanation():
    """An interpretation has no text that can be too long for the router, so too_long is not there."""
    of_interpret = set(re.findall(r'AiError\("(\w+)"', Path(ai_interpret.__file__).read_text(encoding="utf-8")))
    of_the_page = {"microphone_blocked", "no_microphone", "microphone_failed", "interpret_failed", "not_this_computer"}
    assert "unknown_language" in of_interpret
    assert codes(STARTS) == set(ai.ERRORS) - {"too_long"} | of_interpret | of_the_page
    assert [code for code in of_the_page if f'"{code}"' not in PROGRAM] == []


# --- the options and the numbers


def test_the_languages_are_the_languages_of_vcstage():
    told = rule("to：")
    assert re.findall(r'"([a-z]+)"（(\w+)）', told) == list(ai_interpret.LANGUAGES.items())
    assert f'不寫時是 "{ai_interpret.read_language(None)}"' in told
    assert '"zh-tw" 和 "zh" 一樣' in told and ai_interpret.read_language("zh-tw") == "zh"


def test_the_defaults_are_the_defaults_of_vcstage():
    assert ai_interpret.read_sound(None) is True and "不寫時是 true" in rule("sound：")
    assert ai_interpret.read_original(None) is False and "不寫時是 false" in rule("original：")


def minutes(router_code):
    return re.search(r"\d+ 分鐘", ai_interpret.ENTRY.router_codes[router_code][1])[0]


def test_the_limits_are_the_limits_of_vcstage():
    ends = rule("會自己停")
    assert f"一次最多 {minutes('realtime_translation_time_limit')}" in ends
    assert f"連續 {minutes('realtime_translation_idle')}沒有新的譯文" in ends and "下課" in ends
    assert "不可以自己再開始" in ends
    assert f"最多等 {ai_interpret.STOP_SECONDS:.0f} 秒" in rule("第一次停止")
    assert f"{ai_interpret.START_SECONDS:.0f} 秒還不能開始" in STARTS


def test_the_explanation_says_what_can_be_missing_after_an_automatic_end():
    """When the router ends it, the last translated text does not come any more (its README)."""
    setup = (TESTS.parent / "SETUP.md").read_text(encoding="utf-8").partition("### 使用即時口譯")[2].partition("\n#")[0]
    for told in (rule("會自己停"), setup):
        assert "自己停的時候，最後一刻說的話可能沒有翻譯。" in told


def test_the_explanation_says_when_the_microphone_is_off():
    told = rule("onMicrophoneOff：")
    assert "麥克風" in told and "自己停" in told and "正在口譯" in told
    assert "onMicrophoneOff" in EXAMPLE
    assert "onMicrophoneOff" in rule("進行中顯示「正在口譯」")


def test_the_explanation_says_what_the_first_and_the_second_stop_do():
    assert all(words in rule("第一次停止") for words in ("麥克風", "最後一句", "播完"))
    assert "馬上安靜" in rule("再停止一次")
