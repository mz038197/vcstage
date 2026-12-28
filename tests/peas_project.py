"""A project that uses PEAS outside the 模擬模式, for the tests that go through the HTTP entries of VCStage. The packages of
PEAS are not here: fake_peas.py takes the place of its program. The router is a fake one, and the student did 連結."""

import json
import os
import sys
import threading
import time
from pathlib import Path

import pytest
import requests
import uvicorn
from clients import this_computer
from fake_router import KEY, router  # noqa: F401 (router is a fixture)
from fake_router_oauth import LINKED_KEY
from test_agent_source import CAPTAIN, COOK, Classroom

from shell import agent_files, peas_chat, peas_client, peas_install, router_link, server

STAND_IN = Path(__file__).resolve().parent / "fake_peas.py"
NEVER = 60   # seconds. A test that waits longer is broken


def until(true, what="it did not happen"):
    end = time.monotonic() + NEVER
    while not (found := true()):
        assert time.monotonic() < end, what
        time.sleep(0.02)
    return found


def is_running(pid):
    if os.name != "nt":
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return False
        return True
    import ctypes   # there, os.kill() would stop it
    kernel = ctypes.WinDLL("kernel32")
    kernel.OpenProcess.restype = ctypes.c_void_p
    handle = kernel.OpenProcess(0x100000, False, pid)   # SYNCHRONIZE
    if not handle:
        return False
    try:
        return kernel.WaitForSingleObject(ctypes.c_void_p(handle), 0) != 0
    finally:
        kernel.CloseHandle(ctypes.c_void_p(handle))


class Talk:
    """One message that is on its way, on a thread. The TestClient gives an answer only when it is complete."""

    def __init__(self, peas, text, reply_id, **more):
        self._peas, self.reply_id, self.events = peas, reply_id, []
        self._thread = threading.Thread(target=self._read, args=({"message": text, "reply_id": reply_id, **more},), daemon=True)
        self._thread.start()

    def _read(self, body):
        self.events += self._peas.say(body.pop("message"), **body)

    def stop(self):
        assert this_computer().post("/api/chat/stop", json={"reply_id": self.reply_id}).status_code == 200

    def end(self):
        self._thread.join(NEVER)
        assert not self._thread.is_alive()
        return self.events


class PeasProject(Classroom):
    def __init__(self, root, control, router):  # noqa: F811
        super().__init__(root)
        self.control, self.router = control, router
        self._number = 0

    def restart(self):
        """The student closes VCStage and opens it again."""
        server.close_peas()
        until(lambda: not self.running())
        server.STATE.chat_session = server.STATE.chat_session_app = None

    # --- the student

    def link(self, key=LINKED_KEY, seconds=5400):
        agent_files.write_json(router_link.path(self.root), {"key": key, "ends_at": time.time() + seconds})

    def begins(self, text, **more):
        """Send a message, and do not wait for its end."""
        self._number += 1
        return Talk(self, text, f"reply-{self._number}", **more)

    def turns_to(self, file, name):
        """Another 聊天對象 during a reply. The screen refuses it, so the file changes."""
        agent_files.write_json(peas_chat.chat_path(self.root), {"file": file, "name": name})

    def error(self, text="你好", **more):
        """The one error of a message."""
        *_before, last = self.say(text, **more)
        assert "error" in last, last
        return last

    def new_chat(self):
        this_computer().post("/api/session/new")

    def session(self, name):
        return next(one["id"] for one in this_computer().get("/api/sessions").json()["sessions"] if one["name"] == name)

    def open(self, name):
        return this_computer().post("/api/session/open", json={"session_id": self.session(name)})

    def history(self, name):
        answer = self.open(name)
        return [(one["role"], one["text"]) for one in answer.json()["messages"]]

    def delete(self, name):
        return this_computer().post("/api/session/delete", json={"session_id": self.session(name)})

    def connection(self):
        return this_computer().get("/api/connection").json()["state"]

    # --- the stand-in

    def script(self, **steps):
        """What the stand-in does for each message. See STEPS in fake_peas.py."""
        (self.control / "script.json").write_text(json.dumps(steps), encoding="utf-8")

    def put(self, name, text=""):
        (self.control / name).write_text(text, encoding="utf-8")

    def _notes(self, name):
        path = self.control / name
        return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()] if path.exists() else []

    def starts(self):
        return self._notes("starts.jsonl")

    def programs(self):
        return self._notes("programs.jsonl")

    def running(self):
        return [one["pid"] for one in self.programs() if is_running(one["pid"])]

    def got(self, text):
        """Wait until the stand-in has this message."""
        return until(lambda: next((one for one in self.starts() if one["message"].endswith(text)), None), text)

    def got_made(self):
        """Wait until the program made an agent (peas_stubs/run_program.py)."""
        return until(lambda: self._notes("made.jsonl"))

    def chat_files(self):
        return sorted((self.root / ".vcstage" / "peas" / "chats").rglob("*.jsonl"))


class Stage:
    """The stage on a real port, for what the TestClient cannot do: read a reply piece by piece, leave in the middle of it,
    and close VCStage."""

    def __init__(self):
        self._server = uvicorn.Server(uvicorn.Config(server.app, port=0, log_level="warning", timeout_graceful_shutdown=1))
        self._thread = threading.Thread(target=self._server.run, daemon=True)
        self._thread.start()
        until(lambda: self._server.started)
        self.port = self._server.servers[0].sockets[0].getsockname()[1]

    def chat(self, text, **more):
        """(the open answer, an iterator over its events)"""
        answer = requests.post(f"http://127.0.0.1:{self.port}/api/chat", json={"message": text, **more}, stream=True, timeout=NEVER)
        lines = answer.iter_lines(chunk_size=1, decode_unicode=True)
        return answer, (json.loads(line[len("data: "):]) for line in lines if line)

    def close(self):
        self._server.should_exit = True
        self._thread.join(NEVER)
        assert not self._thread.is_alive()


@pytest.fixture
def stage(peas):
    """Not every test closes it."""
    found = Stage()
    yield found
    found.close()


@pytest.fixture
def peas(router, tmp_path, monkeypatch):  # noqa: F811
    root, control = tmp_path / "我的 專案", tmp_path / "stand-in"
    root.mkdir()
    control.mkdir()
    (root / "agent-source.json").write_text('{"source": "peas"}', encoding="utf-8")
    (root / ".env").write_text(f"MITAC_EMAIL=student@example.com\nVCR_API_KEY={KEY}\n", encoding="utf-8")
    monkeypatch.setattr(server, "ROOT", root)
    monkeypatch.setattr(server, "ENV_FILE", root / ".env")
    monkeypatch.setattr(server, "AGENTS_FILE", root / "agents.json")
    for name in ("client", "chat_session", "chat_session_app", "peas"):
        monkeypatch.setattr(server.STATE, name, None)
    monkeypatch.setattr(server.STATE, "tool_port", None)
    monkeypatch.setattr(server.STATE, "tool_port_problem", "")   # nobody opened it yet
    monkeypatch.setattr(peas_install, "python", lambda _root: (Path(sys.executable), None))
    monkeypatch.setattr(peas_client, "PROGRAM", STAND_IN)
    monkeypatch.setenv("FAKE_PEAS", str(control))
    project = PeasProject(root, control, router)
    project.write_agent("captain", CAPTAIN)
    project.write_agent("cook", COOK)
    project.link()
    yield project
    server.close_peas()
    until(lambda: not project.running(), "a program stays")
    for thread in threading.enumerate():
        if isinstance(thread, threading.Timer):
            thread.cancel()   # PEAS leaves a start timer of 180 seconds
            thread.join(1)
