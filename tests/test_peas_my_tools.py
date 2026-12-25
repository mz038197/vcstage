"""我的工具 of a PEAS agent (docs/adr/0014): VCStage gives it the address and the code of the tool port with each message. The
tests go through the HTTP entries of VCStage and the 確認視窗. The tool port is the real one, and fake_peas.py calls it."""

import json

import pytest
from fake_router import router  # noqa: F401 (a fixture)
from peas_project import peas  # noqa: F401 (a fixture)
from test_agent_source import words

from shell import server

SNACK = '''from shell import tool


@tool("登記點心")
def order_snack(name: str):
    """登記一份點心。

    name: 點心"""
    return f"登記了{name}"
'''
USE = ["use", "my-tools", "use_my_tool", {"tool_name": "order_snack", "values": {"name": "布丁"}}]


@pytest.fixture
def tools(peas):  # noqa: F811
    """The project has a tool, and VCStage opened its tool port."""
    (peas.root / "tools").mkdir()
    (peas.root / "tools" / "order_snack.py").write_text(SNACK, encoding="utf-8")
    server.start_tool_port()
    peas.script(清單=[["use", "my-tools", "list_my_tools", {}]], 點心=[USE])
    yield peas
    if server.STATE.tool_port:
        server.STATE.tool_port.stop()


def test_a_new_agent_uses_the_tools_of_the_student(tools):
    listed = json.loads(words(tools.say("清單")))
    assert [one["title"] for one in listed["tools"]] == ["登記點心"]
    events = tools.say("點心")
    assert "登記了布丁" in words(events)
    assert {"activity": "tool", "tool": "use_my_tool", "text": "正在使用：登記點心"} in events


# --- when it does not connect


def test_the_student_reads_why_it_does_not_connect_and_the_agent_still_answers(tools):
    tools.script(壞=[["no_server", "my-tools", "連不上（ConnectError）"], ["text", "我還在"]])
    notice, answer, done = tools.say("壞")
    assert "「我的工具」" in notice["notice"] and "連不上（ConnectError）" in notice["notice"] and "uv run app" in notice["notice"]
    assert (answer, done) == ({"delta": "我還在"}, {"done": True})
    assert tools.history("壞") == [("user", "壞"), ("agent", "我還在")]   # only on the screen


def test_a_tool_port_that_did_not_open_says_why(tools):
    port = server.STATE.tool_port
    server.start_tool_port()   # the folder is open in another VCStage
    try:
        events = tools.say("清單")
    finally:
        port.stop()
    assert "另一個 VCStage" in events[0]["notice"] and "uv run app" in events[0]["notice"]
    assert words(events) == "沒有 list_my_tools"
    server.start_tool_port()
    assert "notice" not in str(tools.say("清單"))


# --- the address and the code


def test_after_a_new_start_the_same_program_gets_the_new_address_and_code(tools):
    before = tools.say("清單")
    old = server.STATE.tool_port
    old.stop()
    server.start_tool_port()
    assert server.STATE.tool_port.code != old.code
    assert words(tools.say("清單")) == words(before)
    assert len(tools.programs()) == 1


def test_the_code_goes_only_through_stdin(tools, caplog, capfd):
    caplog.set_level("DEBUG")
    code = server.STATE.tool_port.code
    said = str([tools.say("清單"), tools.say("點心"), tools.history("清單"), tools.status()])
    [program] = tools.programs()
    assert code in str(tools.starts()[-1]["mcp_servers"])
    assert code not in said + str(program) + caplog.text + "".join(capfd.readouterr())
    files = [path for path in tools.root.rglob("*") if path.is_file() and path.name != "tools.lock"]   # nobody can read the lock
    assert [path.name for path in files if code.encode() in path.read_bytes()] == ["connection.key"]   # for VansPod, as before


def test_the_light_of_vanspod_does_not_count_a_peas_agent(tools):
    tools.say("清單")
    assert server.STATE.tool_port.reached is False
