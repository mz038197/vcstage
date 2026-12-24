"""A project with a login on the fake platform and the open 確認視窗, for the tests that go through its port."""

import json

import pytest
import requests
from clients import this_computer
from fake_platform import FakePlatform

from shell import server

FIELDS = {"name": "海盜店長", "purpose": "用海盜的口氣和客人聊天", "personality": "你是一位海盜。", "tools": "我的工具"}


class Project:
    def __init__(self, root, window):
        self.root, self.window = root, window

    def ask_window(self, path, **body):
        answer = requests.post(self.window.url + path, json=body, timeout=15,
                               headers={"Origin": self.window.url.rstrip("/"), "Sec-Fetch-Site": "same-origin"})
        assert answer.status_code == 200, answer.text
        return answer.json()

    def plan(self, do, file=None, **asked):
        return self.ask_window("window/plan", do=do, file=file, **asked)

    def answer(self, plan, choice, **given):
        """The press of a button in the window of this plan."""
        assert plan["ok"], plan
        return self.ask_window("window/answer", plan_id=plan["plan_id"], choice=choice, **given)

    def make(self, space_id=2, **changes):
        return self.answer(self.plan("create"), "make", fields={**FIELDS, **changes}, space_id=space_id)

    def resume(self, file):
        return self.answer(self.plan("send", file), "go_on")

    def files(self):
        return {path.relative_to(self.root).as_posix(): path.read_bytes()
                for path in self.root.rglob("*") if path.is_file() and path.name != "agent.lock"}   # locked

    def names(self):
        return json.loads((self.root / "agents.json").read_text(encoding="utf-8"))


def listed(check=False):
    answer = this_computer().get("/api/project-agents" + ("/check?again=1" if check else ""))
    assert answer.status_code == 200, answer.text
    return answer.json()


def row(name="海盜店長", check=True):
    """An agent of the project comes before one that is only in the Space."""
    rows = sorted(listed(check)["agents"], key=lambda agent: agent["in_space"])
    return next(agent for agent in rows if agent["name"] == name)


@pytest.fixture
def platform():
    fake = FakePlatform()
    yield fake
    fake.stop()


@pytest.fixture
def folder(tmp_path, monkeypatch):
    """The project folder of a new project. VCStage finds no other file."""
    monkeypatch.setattr(server, "ROOT", tmp_path)
    monkeypatch.setattr(server, "ENV_FILE", tmp_path / ".env")
    monkeypatch.setattr(server, "AGENTS_FILE", tmp_path / "agents.json")
    for name in ("client", "chat_session", "agents", "agent_window"):
        monkeypatch.setattr(server.STATE, name, None)
    monkeypatch.setattr(server.STATE, "agent_window_problem", "")
    for name in ("BASE_URL", "EMAIL", "SPACE_ID", "APP_ID"):
        monkeypatch.setenv(f"MITAC_{name}", "")
    return tmp_path


@pytest.fixture
def project(folder, platform, monkeypatch):
    """A new project, with a login on the fake platform and the open window."""
    client = platform.client()
    client.email = "student@example.com"
    monkeypatch.setenv("MITAC_BASE_URL", client.base)
    monkeypatch.setenv("MITAC_EMAIL", client.email)
    monkeypatch.setattr(server.STATE, "client", client)
    window = server.start_agent_window(8790)
    yield Project(folder, window)
    window.stop()
