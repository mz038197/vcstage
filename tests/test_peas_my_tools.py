"""我的工具 of a PEAS agent (docs/adr/0014): VCStage gives it the address and the code of the tool port with each message. The
tests go through the HTTP entries of VCStage and the 確認視窗. The tool port is the real one, and fake_peas.py calls it."""

import json
import subprocess
from pathlib import Path

import pytest
from fake_router import router  # noqa: F401 (a fixture)
from peas_project import peas  # noqa: F401 (a fixture)
from test_agent_list import project  # noqa: F401 (a fixture)
from test_agent_source import CAPTAIN, classroom, real, words  # noqa: F401 (fixtures)
from window_project import Project

from shell import server

REPO = Path(__file__).resolve().parent.parent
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


# --- the switch in the window of an agent


@pytest.fixture
def window(tools, monkeypatch):
    for name in ("agents", "peas_agents", "commands", "agent_window"):
        monkeypatch.setattr(server.STATE, name, None)
    port = server.start_agent_window(8790)
    assert port, server.STATE.agent_window_problem
    yield Project(tools.root, port)
    port.stop()


def switch(window, file):
    group = window.plan("agent", file)["agent"]["tools"]["groups"][0]
    [tick] = group["ticks"]
    assert (group["name"], tick["id"]) == ("我的工具", "my_tools")
    return tick["on"]


def turn(window, file, on):
    return window.answer(window.plan("agent", file), "save", changes={"tools": {"my_tools": on}})


def choices(project, file="captain"):  # noqa: F811
    return project.root / "agents" / f"{file}.peas.json"


def test_the_switch_counts_from_the_next_message_and_only_for_its_agent(tools, window):
    assert switch(window, "captain") is True and not choices(tools).exists()
    tools.say("清單")
    assert turn(window, "captain", False)["ok"]
    assert (switch(window, "captain"), switch(window, "cook")) == (False, True)
    assert words(tools.say("清單")) == "沒有 list_my_tools"
    assert server.STATE.tool_port.code not in str(tools.starts()[-1])
    tools.talk_to("廚師")
    assert "登記點心" in words(tools.say("清單"))
    tools.talk_to("船長")
    assert turn(window, "captain", True)["ok"]
    assert "登記點心" in words(tools.say("清單"))


def test_the_choice_is_in_git_next_to_the_agent_and_other_choices_stay(tools, window):
    choices(tools).write_text('{"model": "a-model", "later": [1]}', encoding="utf-8")
    assert turn(window, "captain", False)["ok"]
    assert json.loads(choices(tools).read_text(encoding="utf-8")) == {"model": "a-model", "later": [1], "my_tools": False}
    ignored = subprocess.run(["git", "check-ignore", "--no-index", "agents/captain.peas.json"], cwd=REPO, capture_output=True)
    assert ignored.returncode == 1


@pytest.mark.parametrize("text", ["{broken", "[]", '{"my_tools": "no"}', "<<<<<<< HEAD\n{}"])
def test_choices_that_nobody_can_read_give_no_tools_and_stay_as_they_are(tools, window, text):
    choices(tools).write_text(text, encoding="utf-8")
    events = tools.say("清單")
    if "my_tools" in text:   # only this choice is wrong
        assert "agents/captain.peas.json" in events[0]["notice"] and "Coding Agent" in events[0]["notice"]
        assert words(events) == "沒有 list_my_tools"
    else:   # the model is not known either, so there is no answer (test_peas_model.py)
        assert "agents/captain.peas.json" in events[0]["error"] and tools.starts() == []
    shown = window.plan("agent", "captain")["agent"]["tools"]
    assert shown["groups"] is None and "agents/captain.peas.json" in shown["note"]
    result = turn(window, "captain", True)
    assert not result["ok"] and "agents/captain.peas.json" in result["message"]
    assert choices(tools).read_text(encoding="utf-8") == text


@pytest.mark.parametrize("changes", [None, {}, {"tools": {}}, {"tools": {"my_tools": 1}}, {"tools": {"other": True}},
                                     {"other": 1}, {"tools": []}])
def test_a_choice_that_the_window_does_not_have_changes_nothing(tools, window, changes):
    result = window.answer(window.plan("agent", "captain"), "save", changes=changes)
    assert not result["ok"] and not choices(tools).exists()


def test_the_model_and_the_tools_of_one_agent_are_saved_together(tools, window, router):  # noqa: F811
    router.picked = True
    [_first, second] = window.plan("agent", "captain")["agent"]["model"]["open"]
    changes = {"model": {"id": second["id"]}, "tools": {"my_tools": False}}
    assert window.answer(window.plan("agent", "captain"), "save", changes=changes)["ok"]
    assert json.loads(choices(tools).read_text(encoding="utf-8")) == {"model": second["id"], "my_tools": False}
    assert words(tools.say("清單")) == "沒有 list_my_tools" and tools.starts()[-1]["model"]["name"] == second["id"]
    wrong = {"model": {"id": "openai@not-open"}, "tools": {"my_tools": True}}
    assert not window.answer(window.plan("agent", "captain"), "save", changes=wrong)["ok"]   # all or nothing
    assert switch(window, "captain") is False


@pytest.mark.parametrize("trouble", ["no list", "closed", "changed since then", "not a name"])
def test_the_switch_works_when_the_model_does_not(tools, window, router, trouble):  # noqa: F811
    router.picked, model = True, 5 if trouble == "not a name" else "openai@closed"
    if trouble == "no list":
        router.list_answer = 500, {}
    if trouble != "changed since then":
        choices(tools).write_text(json.dumps({"model": model}), encoding="utf-8")
    plan = window.plan("agent", "captain")
    choices(tools).write_text(json.dumps({"model": model}), encoding="utf-8")
    assert window.answer(plan, "save", changes={"tools": {"my_tools": False}})["ok"]
    assert json.loads(choices(tools).read_text(encoding="utf-8")) == {"model": model, "my_tools": False}


def test_a_deleted_agent_gets_no_choices(tools, window):
    plan = window.plan("agent", "captain")
    (tools.root / "agents" / "captain.md").unlink()
    assert not window.answer(plan, "save", changes={"tools": {"my_tools": False}})["ok"]
    assert not choices(tools).exists()


def test_the_window_says_when_the_tools_do_not_connect(tools, window, monkeypatch):
    port = server.STATE.tool_port
    monkeypatch.setattr(server.STATE, "tool_port", None)
    monkeypatch.setattr(server.STATE, "tool_port_problem", "連接埠沒有回應。")
    group = window.plan("agent", "captain")["agent"]["tools"]["groups"][0]
    assert "連接埠沒有回應。" in group["note"] and "uv run app" in group["note"]
    assert turn(window, "captain", False)["ok"]
    assert "notice" not in str(tools.say("清單"))   # nothing is missing for an agent that does not use them
    port.stop()


def test_the_practice_agent_of_the_mock_mode_has_the_switch_too(classroom):  # noqa: F811
    classroom.write_agent("captain", CAPTAIN)
    classroom.choose("peas")
    uses = {"activity": "tool", "tool": "list_my_tools", "text": "正在看我的工具"}
    assert uses in classroom.say("你好")
    choices(classroom).write_text('{"my_tools": false}', encoding="utf-8")
    assert uses not in classroom.say("你好")
