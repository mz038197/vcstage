"""The explanation of 即時通話 at the top of stage/ai.js, and its example (docs/adr/0016).

The names, the numbers and the codes of the explanation are compared with the program. call_words_page.js runs the example
in Node with the fake browser of call_page.js. One test gives what the example sends to VCStage, with a real 我的工具
and a local fake router.
"""

import json
import re
import subprocess
from pathlib import Path

import pytest
from fake_router import router  # noqa: F401 (router is a fixture)
from test_ai_call import call  # noqa: F401 (a fixture)
from test_ai_call_my_tools import project  # noqa: F401 (a fixture)
from test_ai_captions import page, vcstage  # noqa: F401 (fixtures)
from window_project import folder  # noqa: F401 (a fixture)

from shell import ai, ai_call, ai_call_tools, ai_captions, my_tools

TESTS = Path(__file__).resolve().parent
AI_JS = TESTS.parent / "stage" / "ai.js"
LIST = (TESTS / "call_words_page.js").read_text(encoding="utf-8").split("const tests = {")[1]
COMMENT, PROGRAM = AI_JS.read_text(encoding="utf-8").split("\nconst ai =")
TOLD = COMMENT.partition("\n// 即時通話：")[2]
RULES, _, REST = TOLD.partition("結束的 code")
ENDS, _, REST = REST.partition("不能開始的 code")
STARTS, _, REST = REST.partition("// 例子（即時通話）")
EXAMPLE = REST.partition("\n// 即時口譯：")[0]


def in_node(name):
    done = subprocess.run(["node", str(TESTS / "call_words_page.js"), str(AI_JS), name],
                          capture_output=True, encoding="utf-8", timeout=30)
    assert done.returncode == 0, done.stderr
    return done.stdout


def codes(text):
    return set(re.findall(r'"([a-z]+(?:_[a-z]+)*)"', text))


# --- the example


@pytest.mark.parametrize("name", re.findall(r"^  async (\w+)\(\)", LIST, re.MULTILINE))
def test_the_example(name):
    in_node(name)


def test_vcstage_takes_the_example_as_it_is(router, project, call):  # noqa: F811
    message = json.loads(in_node("start_message"))
    one = call()
    one.send(**message)
    assert one.gets() == {"type": "started"}
    update, = router.realtime.connection().sent("session.update")
    assert update["session"]["instructions"].endswith(message["instructions"])
    assert [tool["name"] for tool in update["session"]["tools"]] == ["order_snack", "show_menu"]


def test_the_example_has_no_key():
    assert EXAMPLE and not re.search(r"key|token|authorization|bearer|金鑰", EXAMPLE, re.IGNORECASE)


# --- the codes


def test_each_end_of_a_call_is_in_the_explanation():
    router_ends = {ours if isinstance(ours, str) else ours[0] for ours in ai_call.ENTRY.router_codes.values()}
    assert codes(ENDS) == router_ends | set(ai_call.BROKEN) | {ai_call.STOPPED[0], "microphone_lost"}
    assert '"microphone_lost"' in PROGRAM


def test_each_reason_why_a_call_does_not_start_is_in_the_explanation():
    """A call has no text that can be too long for the router, so too_long is not there."""
    of_a_call = {code for file in (ai_call, ai_call_tools)
                 for code in re.findall(r'AiError\("(\w+)"', Path(file.__file__).read_text(encoding="utf-8"))}
    of_the_page = {"microphone_blocked", "no_microphone", "microphone_failed", "call_failed", "not_this_computer"}
    shared = {"wrong_languages"}   # the check of 即時字幕
    assert codes(STARTS) == set(ai.ERRORS) - {"too_long"} | of_a_call | of_the_page | shared
    assert [code for code in of_the_page if f'"{code}"' not in PROGRAM] == []


# --- the names and the numbers


def test_the_voices_are_the_voices_of_vcstage():
    line, = re.findall(r"^//   - voice：(.*)$", RULES, re.MULTILINE)
    assert tuple(re.findall(r"[a-z]+", line)) == ai_call.VOICES
    assert f"{ai_call.VOICES[0]}（預設）" in line


def minutes(router_code):
    return re.search(r"\d+ 分鐘", ai_call.ENTRY.router_codes[router_code][1])[0]


def test_the_limits_are_the_limits_of_vcstage():
    assert f"一次最多 {minutes('voice_conversation_time_limit')}" in RULES
    assert f"連續 {minutes('voice_conversation_idle')}沒有人說話" in RULES
    assert ai_call_tools.PAGE_SECONDS == my_tools.RUN_SECONDS
    assert f"最多 {my_tools.RUN_SECONDS} 秒" in RULES
    assert f"最多 {ai_call_tools.RESULT_CHARS} 字" in RULES
    assert f"{ai_call.START_SECONDS:.0f} 秒還沒接通" in STARTS


def test_the_explanation_says_which_language_the_ai_speaks():
    """The words are in the rule that the AI gets, and in the explanation."""
    told = RULES.partition("- AI 說的語言：")[2].partition("//   - ")[0]
    for words in ("平常", "台灣中文", "明白寫", "整通電話", "打招呼、複誦和說明失敗", "「你是英文老師」", "不算", "使用者說別的語言", "通話中要求換語言", "跟著換", "寫明可以換"):
        assert words in ai_call.LANGUAGE_RULE and words in told, words
    assert "不是鎖" in told


def test_the_explanation_of_the_languages_is_the_one_of_vcstage():
    told = RULES.partition("- languages：")[2].partition("//   - ")[0]
    assert f"不寫時是 {json.dumps(list(ai_captions.LANGUAGES))}" in told and f"1 到 {ai_captions.MOST_LANGUAGES} 個" in told
    assert all(words in told for words in ("雙方會說的語言", '["ja", "zh-tw"]', "不改變 AI 說的語言", "簡體字", "words 是 false"))
    assert '"wrong_languages"' in STARTS


def test_the_explanation_says_when_the_microphone_is_off():
    told = RULES.partition("- onMicrophoneOff：")[2].partition("//   - ")[0]
    assert all(words in told for words in ("麥克風", "掛斷", "「通話中」", "finished"))
    assert "onMicrophoneOff" in EXAMPLE


# --- the form of a function of the page


FORM = re.search(r"\{ ([\w, ]+), values: \[\{ ([\w, ]+) \}\], run \}", RULES)
VALUE = {"name": "kind", "label": "種類", "type": "text", "required": False}
FUNCTION = {"name": "show_menu", "title": "顯示菜單", "purpose": "顯示菜單。", "values": [VALUE]}


def takes(function, tmp_path):
    try:
        ai_call_tools.read_tools([function], tmp_path, None)
    except ai.AiError as error:
        assert error.code == "wrong_tools"
        return False
    return True


def test_the_form_of_a_function_is_the_one_that_vcstage_takes(tmp_path):
    """Without run: the page keeps it (test_ai_call_tools_of_page.py)."""
    assert FORM[1].split(", ") == [field for field in FUNCTION if field != "values"]
    assert FORM[2].split(", ") == list(VALUE)
    assert takes(FUNCTION, tmp_path)
    needed = [field for field in FUNCTION if not takes({**FUNCTION, field: None}, tmp_path)]
    needed_in_a_value = [field for field in VALUE if not takes({**FUNCTION, "values": [{**VALUE, field: None}]}, tmp_path)]
    assert f"一定要寫的是 {'、'.join(needed)} 和 run" in RULES
    assert f"每一個值一定要寫 {' 和 '.join(needed_in_a_value)}" in RULES


def test_the_types_are_the_types_of_vcstage():
    line, = re.findall(r"^//.* type 是(.*)$", RULES, re.MULTILINE)
    assert re.findall(r'"(\w+)"（(\w+)', line) == [(name, text.split("（")[0]) for name, text in my_tools.TYPE_NAMES.items()]
