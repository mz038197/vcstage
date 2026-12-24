"""list_my_tools through the tool port: which 我的工具 this project has (docs/adr/0006)."""

import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
import requests

from shell import db, tool_port

REPO = Path(__file__).resolve().parent.parent

ORDER_SNACK = '''\
from shell import db, tool


@tool("登記點心")
def order_snack(name: str, snack: str) -> str:
    """幫一位同學登記一份點心。

    name: 名字
    snack: 點心
    """
    db.run("INSERT INTO orders (name, snack) VALUES (?, ?)", [name, snack])
    return f"已登記：{name}，{snack}"
'''


@pytest.fixture
def project(tmp_path):
    """A temporary project with an empty tools/ folder. project(file=text, ...) writes tools and asks for the list."""
    (tmp_path / "tools").mkdir()
    port = tool_port.start(tmp_path)

    def list_with(**files):
        for name, text in files.items():
            (tmp_path / "tools" / f"{name}.py").write_text(text, encoding="utf-8")
        return list_my_tools(port)

    list_with.root = tmp_path
    yield list_with
    port.stop()


def list_my_tools(port) -> dict:
    """The answer object as VansPod reads it: the JSON text of the first content item."""
    return json.loads(call_list_my_tools(port)["content"][0]["text"])


def call_list_my_tools(port) -> dict:
    """One POST, with no initialize before it, as VansPod does."""
    response = requests.post(
        f"http://127.0.0.1:{port.number}/mcp", timeout=10,
        headers={"X-VCStage-Code": port.code, "Accept": "application/json, text/event-stream"},
        json={"jsonrpc": "2.0", "id": 1, "method": "tools/call",
              "params": {"name": "list_my_tools", "arguments": {}}})
    assert response.status_code == 200, response.text
    return response.json()["result"]


def test_a_tool_is_listed_with_its_names_purpose_and_values(project):
    assert project(order_snack=ORDER_SNACK) == {"ok": True, "tools": [{
        "tool_name": "order_snack",
        "title": "登記點心",
        "purpose": "幫一位同學登記一份點心。",
        "values": [
            {"name": "name", "label": "名字", "type": "text", "required": True},
            {"name": "snack", "label": "點心", "type": "text", "required": True},
        ],
        "usable": True,
    }]}


def test_the_answer_is_exactly_one_item_of_json_text(tmp_path):
    """VansPod reads only result.content[0].text (VC-362)."""
    (tmp_path / "tools").mkdir()
    (tmp_path / "tools" / "order_snack.py").write_text(ORDER_SNACK, encoding="utf-8")
    port = tool_port.start(tmp_path)
    try:
        result = call_list_my_tools(port)
    finally:
        port.stop()
    item, = result["content"]
    assert item["type"] == "text"
    answer = json.loads(item["text"])
    assert answer["ok"] is True
    assert answer["tools"][0]["title"] == "登記點心"
    assert result["structuredContent"] == answer   # for an agent that reads the object


def test_a_name_that_is_not_explained_in_chinese_shows_its_english_name(project):
    tool, = project(add="def add(a, b):\n    '''把兩個數字相加。\n\n    a: 第一個數字\n    '''\n")["tools"]
    assert tool["title"] == "add"
    assert [value["label"] for value in tool["values"]] == ["第一個數字", "b"]


def test_a_label_can_have_a_full_width_colon(project):
    tool, = project(add="def add(a):\n    '''加一。\n\n    a：數字\n    '''\n")["tools"]
    assert tool["purpose"] == "加一。"
    assert tool["values"][0]["label"] == "數字"


def test_a_line_about_another_word_is_not_a_label(project):
    tool, = project(add="def add(a):\n    '''加一。\n    注意: 只用整數。\n    a: 數字\n    '''\n")["tools"]
    assert tool["purpose"] == "加一。\n注意: 只用整數。"


def test_a_tool_without_a_docstring_has_an_empty_purpose(project):
    tool, = project(add="def add(a): pass\n")["tools"]
    assert (tool["purpose"], tool["usable"]) == ("", True)


def test_the_types_and_the_required_values_come_from_the_parameters(project):
    tool, = project(t="def t(a, b: int, c: float = 1.5, *, d: bool, e: str = '無'): pass\n")["tools"]
    assert [(v["name"], v["type"], v["required"]) for v in tool["values"]] == [
        ("a", "text", True), ("b", "integer", True), ("c", "decimal", False), ("d", "yes_no", True),
        ("e", "text", False)]


def test_the_list_does_not_run_a_tool(project):
    marker = project.root / "ran.txt"
    tool, = project(t=f"open({str(marker)!r}, 'w').close()\ndef t(): pass\n")["tools"]
    assert tool["usable"]
    assert not marker.exists()


def test_a_file_that_starts_with_an_underscore_is_not_a_tool(project):
    tools = project(_shared="def _shared(): pass\n", my_shared="def my_shared(): pass\n")["tools"]
    assert [tool["tool_name"] for tool in tools] == ["my_shared"]


def test_a_changed_tool_shows_at_the_next_list(project):
    project(t="@tool('舊的')\ndef t(): pass\n")
    assert project(t="@tool('新的')\ndef t(): pass\n")["tools"][0]["title"] == "新的"


# Each refused file, with the line and a word of the reason, and a similar file that is allowed.
BROKEN = {
    "a typing error": ("def t():\n    return 1 +\n", 2, "語法", "def t():\n    return 1 + 1\n"),
    "an error that only the compiler finds": ("def t(): pass\n\nreturn 1\n", 3, "語法", "def t():\n\n    return 1\n"),
    "a variable in @tool": ("NAME = '登記'\n@tool(NAME)\ndef t(): pass\n", 2, "@tool",
                            "NAME = '登記'\n@tool('登記')\ndef t(): pass\n"),
    "an f-string in @tool": ("\n@tool(f'登記')\ndef t(): pass\n", 2, "@tool", "\n@tool('登記')\ndef t(): pass\n"),
    "no text in @tool": ("@tool()\ndef t(): pass\n", 1, "@tool", "@tool('無')\ndef t(): pass\n"),
    "no brackets after @tool": ("@tool\ndef t(): pass\n", 1, "@tool", "def t(): pass\n"),
    "a blank text in @tool": ("@tool(' ')\ndef t(): pass\n", 1, "@tool", "@tool(' 甲 ')\ndef t(): pass\n"),
    "two texts in @tool": ("@tool('甲', '乙')\ndef t(): pass\n", 1, "@tool", "@tool('甲、乙')\ndef t(): pass\n"),
    "a function with another name": ("\ndef other(): pass\n", 2, "名字", "def other(): pass\ndef t(): pass\n"),
    "no function": ("x = 1\n", 1, "名字", "x = 1\ndef t(): pass\n"),
    "an async function": ("\nasync def t(): pass\n", 2, "async", "\ndef t(): pass\n"),
    "a yield": ("def t():\n    a = 1\n    yield a\n", 3, "yield",
                "def t():\n    def each(): yield 1\n    return list(each())\n"),
    "a yield in a default of an inner function": ("def t():\n    def g(a=(yield 1)): pass\n", 2, "yield",
                                                  "def t():\n    def g(a=1): yield a\n"),
    "another type": ("def t(a,\n      b: list): pass\n", 2, "型別", "def t(a,\n      b: str): pass\n"),
    "any number of values": ("def t(*a): pass\n", 1, "*", "def t(*, a): pass\n"),
    "any named values": ("def t(**a): pass\n", 1, "*", "def t(a): pass\n"),
    "a value with no name at the call": ("def t(a, /): pass\n", 1, "/", "def t(a): pass\n"),
}


@pytest.mark.parametrize("text, line, word, allowed", BROKEN.values(), ids=BROKEN)
def test_a_broken_tool_is_listed_with_its_file_line_and_reason(project, text, line, word, allowed):
    good, tool = project(t=text, good="def good(): pass\n")["tools"]
    assert good["usable"]   # the other tools stay in the list
    assert (tool["tool_name"], tool["usable"]) == ("t", False)
    assert (tool["file"], tool["line"]) == ("tools/t.py", line)
    assert word in tool["reason"]
    assert project(t=allowed)["tools"][1]["usable"]


LONG_SUM = "+".join("1" * 1100)


@pytest.mark.parametrize("text", [f"def t():\n    return {LONG_SUM}\n", f"def t(a: {LONG_SUM}): pass\n",
                                  f"def t(a: 0x{'f' * 6000}): pass\n"], ids=["a long sum", "as a type", "a long number"])
def test_a_file_that_is_hard_to_read_does_not_stop_the_list(project, text):
    tools = project(good="def good(): pass\n", t=text)["tools"]
    assert [tool["tool_name"] for tool in tools] == ["good", "t"]
    assert tools[0]["usable"]


def test_a_type_that_python_cannot_read_makes_the_tool_unusable(project):
    tool, = project(t=f"def t(a: 0x{'f' * 6000}): pass\n")["tools"]
    assert not tool["usable"]
    assert "讀不懂" in tool["reason"]


@pytest.mark.parametrize("text", ["@tool('甲\\ud800')\ndef t(): pass\n", "def t():\n    '乙\\ud800'\n"],
                         ids=["in @tool", "in the docstring"])
def test_half_a_character_does_not_stop_the_list(project, text):
    tools = project(good="def good(): pass\n", t=text)["tools"]
    assert [tool["tool_name"] for tool in tools] == ["good", "t"]


def test_a_file_that_is_not_utf8_is_broken(project):
    (project.root / "tools" / "t.py").write_bytes("@tool('登記')\ndef t(): pass\n".encode("big5"))
    tool, = project()["tools"]
    assert not tool["usable"]
    assert "UTF-8" in tool["reason"]


def test_a_chinese_file_name_is_broken_and_an_english_one_is_not(project):
    english, chinese = project(note="def note(): pass\n", 筆記="def 筆記(): pass\n")["tools"]
    assert english["usable"]
    assert not chinese["usable"]
    assert "英文" in chinese["reason"]


def test_a_broken_tool_still_shows_the_chinese_name_that_the_text_gives(project):
    tool, = project(t="@tool('登記')\ndef t(a: list): pass\n")["tools"]
    assert tool["title"] == "登記"


def test_an_empty_list_says_how_to_ask_for_the_first_tool(project):
    answer = project()
    assert (answer["ok"], answer["tools"]) == (True, [])
    assert "Coding Agent" in answer["message"] and "vcstage skill" in answer["message"]


def test_a_project_with_no_tools_folder_has_an_empty_list(project):
    (project.root / "tools").rmdir()
    assert project()["tools"] == []


# --- the template
def test_the_template_has_the_example_add_note(project):
    shutil.copytree(REPO / "tools", project.root / "tools", dirs_exist_ok=True)
    assert project() == {"ok": True, "tools": [{
        "tool_name": "add_note", "title": "新增筆記", "purpose": "在 notes 資料表新增一則筆記。",
        "values": [{"name": "text", "label": "筆記內容", "type": "text", "required": True}], "usable": True}]}


def test_add_note_adds_a_row_to_the_notes_table(tmp_path):
    for folder in ("shell", "tools", "stage"):
        shutil.copytree(REPO / folder, tmp_path / folder, ignore=shutil.ignore_patterns("__pycache__", "app.db*"))
    run = subprocess.run([sys.executable, "-c", "from tools.add_note import add_note; add_note(text='買牛奶')"],
                         cwd=tmp_path, capture_output=True, timeout=30)
    assert run.returncode == 0, run.stderr.decode(errors="replace")
    assert db.run("SELECT text FROM notes ORDER BY id DESC LIMIT 1", stage=tmp_path / "stage")["rows"] == [
        {"text": "買牛奶"}]
