"""The PEAS program itself (docs/adr/0014): when it starts, when it ends, and that nothing of it stays. The tests go through the
HTTP entries of VCStage, and fake_peas.py takes the place of the program."""

import os
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest
from clients import this_computer
from fake_router import router  # noqa: F401 (a fixture)
from peas_project import NEVER, STAND_IN, is_running, peas, stage, until  # noqa: F401 (fixtures)
from test_agent_source import words

from shell import page_question, peas_client, peas_install, peas_process, peas_tools, server
from shell.mitac import MitacError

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
    assert "自己結束了（代碼 7）" in events[-1]["error"] and "再試一次" in events[-1]["error"] and events[-1]["code"] == "agent"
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


# A stopped reply that does not end, and the other replies of the same program: one row of the table for each test


@pytest.fixture
def stuck(peas, monkeypatch):
    """The chat with the captain: the student stopped its reply, and that one never ends. begin(the other reply) comes first."""
    monkeypatch.setattr(peas_process, "STOP_SECONDS", 0.5)
    tool = [["tool", "c1", "start", "run"], ["work", "done"], ["tool", "c1", "end", "run", "ok"], ["text", "做完了"]]
    peas.script(卡住=[["work", "never"]], 慢=[["work", "done"], ["text", "慢慢來"]], 工具=tool, 也卡住=[["work", "never"]],
                晚=[["work", "late"]])

    def begin(other, stopped="卡住"):
        talk = peas.begins(stopped)
        peas.got(stopped)
        peas.turns_to("cook", "廚師")
        beside = peas.begins(other, test=True)
        peas.got(other)
        talk.stop()
        assert talk.end() == []
        peas.turns_to("captain", "船長")
        assert peas.open(stopped).status_code == 200   # the student goes on with this chat
        return beside
    return begin


@pytest.mark.parametrize("other, answer", [("慢", "慢慢來"), ("工具", "做完了")])
def test_a_reply_that_does_not_stop_never_ends_another_one(peas, stuck, other, answer):
    beside = stuck(other)
    [old] = peas.running()
    after = peas.begins("再來")   # in the chat of the stopped reply
    after._thread.join(2)
    assert old in peas.running() and not after.events and len(peas.starts()) == 2   # two replies never write one chat
    peas.put("done")
    assert words(beside.end()) == answer and beside.events[-1] == {"done": True}
    assert words(after.end()) == "你說：再來" and not is_running(old)


def test_the_other_chats_go_on_at_once_in_a_new_program(peas, stuck):
    beside = stuck("慢")
    time.sleep(1.5)   # the time of the stopped reply is up
    peas.turns_to("cook", "廚師")
    assert words(peas.say("你好")) == "你說：你好"
    assert len(peas.running()) == 2   # so the old one gets no new reply, and it can end
    peas.put("done")
    assert words(beside.end()) == "慢慢來"
    until(lambda: len(peas.running()) == 1)


def test_a_stopped_reply_that_ends_late_frees_its_chat_at_once(peas, stuck):
    beside = stuck("慢", stopped="晚")
    time.sleep(1.5)
    peas.put("late")
    assert words(peas.say("再來")) == "你說：再來" and not beside.events
    peas.put("done")
    assert words(beside.end()) == "慢慢來"


def page_over_its_time(monkeypatch, question):
    """A page asks the cook, and its time limit stops the reply. (停止 is only for the chat on the right.)"""
    monkeypatch.setattr(page_question, "TIME_LIMIT", 0.5)
    answer = this_computer().post("/api/agent/ask", json={"question": question, "agent": "廚師"})
    assert answer.json()["code"] == "time_limit"


def test_two_stopped_replies_that_do_not_end_hold_nobody(peas, stuck, monkeypatch):
    talk = peas.begins("卡住")
    peas.got("卡住")
    page_over_its_time(monkeypatch, "也卡住")
    talk.stop()
    assert talk.end() == []
    assert words(peas.say("再來")) == "你說：再來" and len(peas.running()) == 1


def test_the_tool_of_another_stopped_reply_finishes_too(peas, stuck, monkeypatch):
    talk = peas.begins("卡住")
    peas.got("卡住")
    page_over_its_time(monkeypatch, "工具")
    talk.stop()
    assert talk.end() == []
    time.sleep(1.5)
    [old] = peas.running()   # the tool still runs
    peas.put("done")
    assert words(peas.say("再來")) == "你說：再來" and not is_running(old)


def test_a_page_over_its_time_does_not_end_the_chat(peas, stuck, monkeypatch):
    talk = peas.begins("慢")
    peas.got("慢")
    page_over_its_time(monkeypatch, "卡住")
    time.sleep(1.5)
    peas.put("done")
    assert words(talk.end()) == "慢慢來"


def test_vcstage_closes_the_old_program_too(peas, stuck):
    stuck("慢")
    time.sleep(1.5)
    peas.turns_to("cook", "廚師")
    peas.say("你好")
    assert len(peas.running()) == 2
    server.close_peas()
    until(lambda: not peas.running())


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


# The program goes away between the moment when VCStage chooses it for a message and the moment when it gets the message: one test
# for each row of the table of VC-553. B1 is test_it_starts_with_the_first_message_and_stays, and B2 is
# test_an_end_between_two_messages_is_not_an_error and test_the_other_chats_go_on_at_once_in_a_new_program.


class Held:
    """A message that has its program, and that waits before the program gets it. go() lets it go on."""

    def __init__(self, peas, monkeypatch):  # noqa: F811
        self._peas, self._patch = peas, monkeypatch
        self._arrived, self._go = threading.Event(), threading.Event()

    def begins(self, text, at=(peas_tools, "servers"), error=None):
        """at: the function that waits, before it does its work or fails. RealPeas.program waits after it."""
        (place, name), first = at, threading.Lock()
        work = getattr(place, name)

        def wait(*given, **more):
            if not first.acquire(blocking=False):   # another message
                return work(*given, **more)
            program = work(*given, **more) if name == "program" else None
            self._arrived.set()
            assert self._go.wait(NEVER)
            if error:
                raise error
            return program or work(*given, **more)
        self._patch.setattr(place, name, wait)
        self.talk = self._peas.begins(text)
        assert self._arrived.wait(NEVER)
        until(self._peas.running)
        return self.talk

    def go(self):
        self._go.set()
        return self.talk.end()


@pytest.fixture
def held(peas, monkeypatch):
    found = Held(peas, monkeypatch)
    yield found
    found._go.set()


def new_packages(monkeypatch):
    link = Path(sys.executable)
    monkeypatch.setattr(peas_install, "python", lambda _root: (link.parent / "." / ".." / link.parent.name / link.name, None))


def page_asks():
    answer = this_computer().post("/api/agent/ask", json={"question": "網頁", "agent": "廚師"})
    assert answer.json().get("answer") == "你說：網頁", answer.text


def retires(peas):
    """A page over its time limit has a reply that does not stop, so the next question gets a new program."""
    def is_new():
        page_asks()
        return len(peas.programs()) == 2
    until(is_new)


@pytest.fixture
def hangs(peas, monkeypatch):
    """begin(what): a page asks the only program, and its time is over soon. The reply does not stop."""
    monkeypatch.setattr(peas_process, "STOP_SECONDS", 0.3)
    peas.script(卡住=[["work", "never"]], 晚=[["work", "late"]], 慢=[["work", "late"], ["text", "慢慢來"]])

    def begin(question):
        with monkeypatch.context() as short:
            page_over_its_time(short, question)
    return begin


def test_b3_the_program_retires_before_it_gets_the_message(peas, held, hangs):
    held.begins("新的")
    [old] = peas.running()
    hangs("卡住")
    retires(peas)
    events = held.go()
    assert words(events) == "你說：新的" and events[-1] == {"done": True}
    until(lambda: not is_running(old))
    assert words(peas.say("再來")) == "你說：再來" and len(peas.programs()) == 2


def test_b4_the_program_retires_and_its_last_other_reply_ends(peas, held, hangs):
    held.begins("新的")
    [old] = peas.running()
    beside = peas.begins("慢", test=True)
    peas.got("慢")
    hangs("晚")
    retires(peas)
    [program] = server.STATE.peas._old
    peas.put("late")
    assert words(beside.end()) == "慢慢來"
    until(lambda: not program._replies)   # VCStage heard the end of both
    events = held.go()
    assert words(events) == "你說：新的" and events[-1] == {"done": True}
    until(lambda: not is_running(old))


def test_b5_new_packages_bring_another_program(peas, held, monkeypatch):
    held.begins("新的")
    [old] = peas.running()
    new_packages(monkeypatch)
    page_asks()
    assert len(peas.programs()) == 2
    events = held.go()
    assert words(events) == "你說：新的" and events[-1] == {"done": True}
    until(lambda: not is_running(old))
    assert words(peas.say("再來")) == "你說：再來" and len(peas.programs()) == 2


def test_b6_the_program_ends_by_itself(peas, held):
    held.begins("新的")
    os.kill(peas.running()[0], signal.SIGTERM if os.name == "nt" else signal.SIGKILL)
    until(lambda: not server.STATE.peas._program.works)
    [event] = held.go()
    assert "自己結束了" in event["error"]
    assert words(peas.say("再來")) == "你說：再來" and len(peas.running()) == 1


@pytest.mark.parametrize("at", [(peas_client.RealPeas, "program"), (peas_tools, "servers")], ids=["at once", "in the preparation"])
def test_b7_the_student_stops_it(peas, held, monkeypatch, at):
    held.begins("新的", at).stop()
    [old] = peas.running()
    new_packages(monkeypatch)
    page_asks()   # the old one retires
    assert held.go() == []
    until(lambda: not is_running(old))   # nothing holds it
    assert words(peas.say("再來")) == "你說：再來" and len(peas.programs()) == 2


def test_b8_vcstage_closes(peas, held):
    held.begins("新的")
    server.close_peas()
    held.go()
    until(lambda: not peas.running())
    assert len(peas.programs()) == 1


@pytest.mark.parametrize("retired", [False, True])
def test_b9_the_preparation_fails(peas, held, monkeypatch, retired):
    held.begins("新的", error=MitacError("準備不好。"))
    [old] = peas.running()
    if retired:
        new_packages(monkeypatch)
        page_asks()
    [event] = held.go()
    assert event["error"] == "準備不好。"
    if retired:
        until(lambda: not is_running(old))
    assert words(peas.say("再來")) == "你說：再來" and len(peas.programs()) == (2 if retired else 1)


HOST = """
import sys, time
from pathlib import Path
from shell import my_tools, peas_process
root = Path(sys.argv[1])
program = peas_process.PeasProcess([sys.executable, "-I", "-X", "utf8", sys.argv[2]], root, my_tools.environment(root))
program.reply({"id": "1", "chat_file": str(root / "chat.jsonl"), "workspace": str(root), "project": str(root), "instructions": "",
               "message": "child", "max_tool_rounds": 1, "model": {"url": "", "name": "", "key": ""},
               "mcp_servers": {}, "builtin_tools": [], "images": [], "max_images": 1, "file_limit": "only_skills"}, lambda message: None)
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
