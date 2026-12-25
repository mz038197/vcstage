"""The PEAS program itself (docs/adr/0014): when it starts, when it ends, and that nothing of it stays. The tests go through the
HTTP entries of VCStage, and fake_peas.py takes the place of the program."""

import os
import signal
import subprocess
import sys
from pathlib import Path

import pytest
from fake_router import router  # noqa: F401 (a fixture)
from peas_project import STAND_IN, is_running, peas, stage, until  # noqa: F401 (fixtures)
from test_agent_source import words

from shell import peas_install, peas_process, server

REPO = Path(__file__).resolve().parent.parent


def test_it_starts_with_the_first_message_and_stays(peas):
    peas.status()
    peas.people()
    peas.connection()
    assert peas.programs() == []
    peas.say("一")
    peas.say("二")
    assert len(peas.programs()) == 1 and len(peas.running()) == 1


def test_the_settings_of_a_developer_do_not_get_to_the_packages(peas, monkeypatch):
    """peas-agent-core would send the chats to LangSmith, with a key of the environment."""
    for name in ("LANGSMITH_TRACING", "LangSmith_Api_Key", "langchain_tracing_v2", "LANGCHAIN_API_KEY", "DDGS_PROXY", "ddgs_proxy"):
        monkeypatch.setenv(name, "fake")
    monkeypatch.setenv("MY_LANGCHAIN", "stays")
    peas.say("你好")
    [program] = peas.programs()
    names = {name.upper() for name in program["env"]}
    assert not [name for name in names if name.startswith(("LANGSMITH", "LANGCHAIN", "DDGS"))]
    assert "MY_LANGCHAIN" in names and "PATH" in names


def test_when_it_ends_by_itself_the_student_sees_why_and_the_next_message_starts_it_again(peas):
    peas.script(壞=[["text", "開頭"], ["exit", 7]])
    events = peas.say("壞")
    assert events[0] == {"delta": "開頭"}
    assert "自己結束了（代碼 7）" in events[-1]["error"] and "再送一次" in events[-1]["error"] and events[-1]["code"] == "agent"
    assert words(peas.say("好")) == "你說：好"
    assert len(peas.programs()) == 2 and len(peas.running()) == 1
    assert len({start["chat_file"] for start in peas.starts()}) == 1   # the same chat goes on


def test_an_end_between_two_messages_is_not_an_error(peas):
    peas.say("一")
    [pid] = peas.running()
    os.kill(pid, signal.SIGTERM if os.name == "nt" else signal.SIGKILL)
    until(lambda: not server.STATE.peas._program.works)
    assert words(peas.say("二")) == "你說：二"


def test_each_open_reply_hears_that_it_ended(peas):
    peas.script(慢=[["wait", "never"]], 壞=[["exit", 7]])
    slow = peas.begins("慢")
    peas.got("慢")
    peas.turns_to("cook", "廚師")
    assert "自己結束了" in peas.error("壞", test=True)["error"]
    assert "自己結束了" in slow.end()[-1]["error"]


def test_a_line_that_nobody_understands_ends_the_program(peas):
    peas.script(壞=[["bad"], ["text", "?"], ["wait", "never"]])
    assert "error" in peas.error("壞")
    assert words(peas.say("好")) == "你說：好" and len(peas.running()) == 1


def test_packages_that_do_not_fit_say_so_without_their_words(peas):
    peas.put("load", "fail")
    error = peas.error()
    assert "啟動不了（代碼 ImportError）" in error["error"] and "nobody may see" not in str(error)
    peas.put("load")
    assert peas.say("你好")[-1] == {"done": True}


def test_a_program_of_a_newer_vcstage_asks_for_a_restart(peas):
    peas.put("load", "old")
    assert "uv run app" in peas.error()["error"]


def test_a_python_that_is_gone_is_an_error_of_the_message(peas, tmp_path, monkeypatch):
    monkeypatch.setattr(peas_install, "python", lambda _root: (tmp_path / "gone" / "bin" / "python", None))
    assert "啟動不了" in peas.error()["error"]


def test_packages_that_are_not_installed_say_what_to_do(peas, monkeypatch):
    monkeypatch.setattr(peas_install, "python", lambda _root: (None, peas_install.NOT_INSTALLED))
    assert peas.error()["error"] == peas_install.NOT_INSTALLED
    assert peas.status()["list_error"] == peas_install.NOT_INSTALLED and peas.connection() == "setup"
    assert peas.programs() == []


def test_a_message_waits_for_a_slow_start_and_a_stop_ends_it(peas):
    peas.put("slow")
    first = peas.begins("一")
    until(peas.programs)
    first.stop()
    assert first.end() == []
    second = peas.begins("二")
    (peas.control / "slow").unlink()
    assert words(second.end()) == "你說：二"
    assert len(peas.programs()) == 1


def test_a_start_that_takes_too_long_ends(peas, monkeypatch):
    monkeypatch.setattr(peas_process, "START_SECONDS", 2)
    peas.put("slow")
    assert "還沒有啟動好" in peas.error()["error"]
    until(lambda: not peas.running())
    (peas.control / "slow").unlink()
    monkeypatch.setattr(peas_process, "START_SECONDS", 60)
    assert peas.say("你好")[-1] == {"done": True}


def test_a_program_that_does_not_stop_is_stopped(peas, monkeypatch):
    monkeypatch.setattr(peas_process, "STOP_SECONDS", 0.5)
    peas.script(長=[["text", "開頭"], ["work", "never"]])
    talk = peas.begins("長")
    peas.got("長")
    talk.stop()
    assert words(peas.say("再來")) == "你說：再來"
    assert len(peas.programs()) == 2 and len(peas.running()) == 1


def test_a_tool_that_runs_long_after_a_stop_does_not_count_as_that(peas, monkeypatch):
    monkeypatch.setattr(peas_process, "STOP_SECONDS", 0.2)
    peas.script(長=[["tool", "c1", "start", "run"], ["work", "tool-done"], ["tool", "c1", "end", "run", "ok"]])
    talk = peas.begins("長")
    peas.got("長")
    talk.stop()
    after = peas.begins("再來")
    after._thread.join(1.5)
    assert len(peas.running()) == 1 and len(peas.starts()) == 1
    peas.put("tool-done")
    assert words(after.end()) == "你說：再來" and len(peas.programs()) == 1


def test_new_packages_get_a_new_program(peas, monkeypatch):
    peas.say("一")
    [old] = peas.running()
    link = Path(sys.executable)
    monkeypatch.setattr(peas_install, "python", lambda _root: (link.parent / "." / ".." / link.parent.name / link.name, None))
    assert words(peas.say("二")) == "你說：二"
    until(lambda: not is_running(old))
    assert len(peas.running()) == 1


def test_it_ends_when_vcstage_closes_with_all_that_it_started(peas, stage):
    peas.script(長=[["child"], ["text", "開頭"], ["wait", "never"]])
    _answer, events = stage.chat("長")
    assert next(events) == {"delta": "開頭"}
    [child], [pid] = peas._notes("children.jsonl"), peas.running()
    assert is_running(child)
    stage.close()   # also in the middle of a reply
    until(lambda: not is_running(pid) and not is_running(child))


HOST = """
import sys, time
from pathlib import Path
from shell import my_tools, peas_process
root = Path(sys.argv[1])
program = peas_process.PeasProcess([sys.executable, "-I", "-X", "utf8", sys.argv[2]], root, my_tools.environment(root))
program.reply({"id": "1", "chat_file": str(root / "chat.jsonl"), "workspace": str(root), "project": str(root), "instructions": "",
               "message": "child", "max_tool_rounds": 1, "model": {"url": "", "name": "", "key": ""},
               "mcp_servers": {}, "builtin_tools": []}, lambda message: None)
import os
print(os.getpid(), flush=True)
time.sleep(120)
"""


@pytest.mark.parametrize("while_it_loads", [False, True])
def test_it_ends_when_vcstage_is_killed(peas, while_it_loads):
    peas.script(child=[["child"], ["work", "never"]])
    if while_it_loads:
        peas.put("slow")
    host = subprocess.Popen([sys.executable, "-c", HOST, str(peas.root), str(STAND_IN)], cwd=REPO, stdout=subprocess.PIPE)
    try:
        pid = int(host.stdout.readline())   # on Windows, host is only the launcher of the .venv
        until(peas.programs)
        children = [] if while_it_loads else until(lambda: peas._notes("children.jsonl"))
        os.kill(pid, signal.SIGTERM if os.name == "nt" else signal.SIGKILL)
        host.wait(10)
    finally:
        host.kill()
        host.stdout.close()
    until(lambda: not peas.running() and not any(map(is_running, children)))
