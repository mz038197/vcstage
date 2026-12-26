"""Two VCStage programs on one project folder: only one of them at a time writes a chat of PEAS (docs/adr/0014).
The second one is a real process (second_vcstage.py). Only the HTTP entries of both are used."""

import json
import os
import signal
import subprocess
import sys
import threading
from pathlib import Path

import pytest
import requests
import window_project
from fake_router import router  # noqa: F401 (router is a fixture)
from peas_project import NEVER, peas, until  # noqa: F401 (peas is a fixture)
from test_agent_source import words

from shell import ai, server

ELSEWHERE = "另一個 VCStage"


class Other:
    """The student in the window of the second VCStage."""

    def __init__(self, peas):  # noqa: F811
        self.process = subprocess.Popen([sys.executable, str(Path(__file__).with_name("second_vcstage.py")),
                                         str(peas.root), str(peas.control), ai.ROUTER], stdout=subprocess.PIPE)
        port, self._pid = map(int, self.process.stdout.readline().split())
        self.url = f"http://127.0.0.1:{port}"
        until(self._answers, "the second VCStage did not start")

    def _answers(self):
        assert self.process.poll() is None
        try:
            return requests.get(self.url + "/api/status", timeout=NEVER).ok
        except requests.ConnectionError:
            return False

    def crashes(self):
        """On Windows, self.process is only the launcher of the .venv. It ends after the real one, and then the lock is free."""
        os.kill(self._pid, signal.SIGTERM if os.name == "nt" else signal.SIGKILL)
        self.process.wait(NEVER)

    def post(self, path, **body):
        return requests.post(self.url + path, json=body, timeout=NEVER)

    def sessions(self):
        return {one["name"]: one["id"] for one in requests.get(self.url + "/api/sessions", timeout=NEVER).json()["sessions"]}

    def open(self, name):
        assert self.post("/api/session/open", session_id=self.sessions()[name]).ok

    def begins(self, text):
        """Send a message. The function that comes back waits for the end and gives the events."""
        events = []

        def read():
            try:
                lines = self.post("/api/chat", message=text, reply_id=text).content.decode("utf-8").splitlines()
            except requests.RequestException:   # the test stopped the second VCStage
                return
            events.extend(json.loads(line[len("data: "):]) for line in lines if line)

        thread = threading.Thread(target=read, daemon=True)
        thread.start()

        def end():
            thread.join(NEVER)
            assert not thread.is_alive()
            return events
        return end


@pytest.fixture
def other(peas):  # noqa: F811
    found = Other(peas)
    yield found
    found.process.kill()
    found.process.wait(NEVER)
    found.process.stdout.close()


@pytest.fixture
def busy(peas, other):  # noqa: F811
    """Both have the chat 「你好」 open, and the second VCStage answers 「長」 in it until the file "go"."""
    peas.script(長=[["text", "開頭"], ["work", "go"], ["text", "，結尾"]])
    peas.say("你好")
    other.open("你好")
    end = other.begins("長")
    peas.got("長")
    yield end
    peas.put("go")


HELLO = [("user", "你好"), ("agent", "你說：你好")]
LONG = [("user", "長"), ("agent", "開頭，結尾")]


def test_a_message_to_a_chat_that_the_other_one_answers_is_refused_and_nothing_is_lost(peas, busy):  # noqa: F811
    error = peas.error("再來")["error"]
    assert ELSEWHERE in error and "新對話" in error
    assert [one["message"] for one in peas.starts()] == ["你好", "長"]
    assert peas.sessions() == ["你好"] and peas.history("你好") == HELLO   # to read it is always possible
    peas.new_chat()
    assert words(peas.say("別的")) == "你說：別的"   # another chat works
    peas.put("go")
    busy()
    assert peas.history("你好") == HELLO + LONG
    assert words(peas.say("再來")) == "你說：再來"
    assert peas.history("你好") == [*HELLO, *LONG, ("user", "再來"), ("agent", "你說：再來")]


def test_a_stopped_reply_that_still_runs_in_the_other_one_has_the_chat(peas, other, busy):  # noqa: F811
    assert other.post("/api/chat/stop", reply_id="長").ok
    busy()
    assert ELSEWHERE in peas.error("再來")["error"]
    peas.put("go")
    until(lambda: "error" not in peas.say("再來")[-1])
    assert peas.history("你好")[-2:] == [("user", "再來"), ("agent", "你說：再來")] and ("user", "長") in peas.history("你好")


def test_a_chat_that_the_other_one_answers_cannot_be_deleted(peas, other, busy):  # noqa: F811
    answer = peas.delete("你好")
    assert not answer.is_success and ELSEWHERE in answer.json()["error"]
    peas.put("go")
    busy()
    assert peas.history("你好") == HELLO + LONG
    assert peas.delete("你好").status_code == 200
    assert peas.sessions() == [] and other.sessions() == {}
    assert "error" in other.begins("還在嗎")()[-1] and peas.sessions() == []   # the other one still had it open


def test_a_chat_that_the_other_one_deleted_during_its_reply_does_not_come_back(peas, other, busy):  # noqa: F811
    assert other.post("/api/session/delete", session_id=other.sessions()["你好"]).ok
    assert peas.sessions() == []   # this also removes old hidden files
    [mark] = (peas.root / ".vcstage" / "peas" / "chats").rglob("*.json")   # after a crash, it still hides what PEAS saved
    assert "deleted" in mark.read_text(encoding="utf-8")
    peas.put("go")
    busy()
    until(lambda: not peas.chat_files())
    assert peas.sessions() == [] and other.sessions() == {}


def test_an_agent_that_answers_in_the_other_one_cannot_be_deleted(peas, busy):  # noqa: F811
    window = server.start_agent_window(8790)
    try:
        project = window_project.Project(peas.root, window)
        refused = project.answer(project.plan("delete", "captain"), "delete")
        assert not refused["ok"] and ELSEWHERE in refused["message"]
        assert (peas.root / "agents" / "captain.md").exists()
        assert project.answer(project.plan("delete", "cook"), "delete")["ok"]   # nobody chats with this one
        peas.put("go")
        busy()
        assert peas.history("你好") == HELLO + LONG
        assert project.answer(project.plan("delete", "captain"), "delete")["ok"]
    finally:
        window.stop()
    assert peas.chat_files() == []


def test_after_a_crash_of_the_other_one_the_chat_is_free(peas, other, busy):  # noqa: F811
    assert ELSEWHERE in peas.error("再來")["error"]
    other.crashes()
    assert words(peas.say("再來")) == "你說：再來"
    assert peas.history("你好") == [*HELLO, ("user", "再來"), ("agent", "你說：再來")]
