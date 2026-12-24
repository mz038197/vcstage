"""Repair the agent 名單: an App that this account cannot use, and a broken agents.json
(docs/design/page-question.md, sections 4.2 and 4.3)."""

import subprocess
from pathlib import Path

import pytest
from clients import this_computer
from test_agent_list import PIRATE, TEACHER, FakeClient, a_list, project  # noqa: F401 (project is a fixture)

from shell import server
from shell.mitac import ForbiddenError, NetworkError, NotFoundError

ROOT = Path(__file__).resolve().parent.parent

# --- a broken agents.json (section 4.3). What the new list has is in test_rebuild_list.py.


@pytest.mark.parametrize("name, ignored", [("agents.json", False), ("agents.json.bak", True),
                                           ("agents.json.bak.2", True)])
def test_git_takes_the_list_but_not_a_bak(name, ignored):
    found = subprocess.run(["git", "check-ignore", "-q", "--no-index", name], cwd=ROOT)
    assert found.returncode == (0 if ignored else 1)


# --- an App that this account cannot use (section 4.2)


class OtherAccount(FakeClient):
    """Space 2 has one App that everyone can use. App 76 belongs to another student, and every other App is gone.
    Space 9 is closed to this account, and there is no Space 10."""

    def __init__(self):
        super().__init__()
        self.offline = False

    def _open(self, space_id, app_id=None):
        if self.offline:
            raise NetworkError("連不到伺服器")
        if space_id == 9 or app_id == 76:
            raise ForbiddenError("沒有權限（403）。")
        if space_id == 10 or app_id not in (None, 90):
            raise NotFoundError("找不到（404）。")

    def list_apps(self, space_id):
        self._open(space_id)
        return [{"id": 90, "name": "my_shop"}]

    def list_sessions(self, space_id, app_id):
        self._open(space_id, app_id)
        return super().list_sessions(space_id, app_id)

    def create_session(self, space_id, app_id, name):
        self._open(space_id, app_id)
        return super().create_session(space_id, app_id, name)


@pytest.fixture
def other(project, monkeypatch):  # noqa: F811
    """The project of another student, after a login with this student's own account."""
    project.platform = OtherAccount()
    monkeypatch.setattr(server.STATE, "client", project.platform)
    return project


@pytest.mark.parametrize("agent, reason", [(PIRATE, "你的帳號看不到「海盜店長」"), (TEACHER, "「出題老師」不在了")])
def test_the_chat_says_why_its_agent_does_not_work_and_uses_no_other_agent(other, agent, reason):
    other.write(a_list(agent, {**PIRATE, "name": "我的", "app_id": 90}, default=agent["name"]))

    [answer] = other.chat()
    assert answer["code"] == "partner_gone" and reason in answer["error"] and "連線設定" in answer["error"]
    listed = this_computer().get("/api/sessions")
    assert listed.status_code in (403, 404) and listed.json()["error"] == answer["error"]
    assert other.platform.calls == []


def test_an_open_session_also_says_that_the_account_lost_the_agent(other):
    other.write(a_list({**PIRATE, "app_id": 90}))
    assert other.chat()[-1] == {"done": True}

    def closed(*_, **__):
        raise ForbiddenError("沒有權限（403）。")
    other.platform.run_sse = closed
    [answer] = other.chat()
    assert answer["code"] == "partner_gone" and "你的帳號看不到「海盜店長」" in answer["error"]


def test_an_open_session_that_is_not_found_gives_both_reasons(other):
    """The platform gives the same 404 when the App is deleted and when only the Session is gone."""
    other.write(a_list({**PIRATE, "app_id": 90}))
    other.chat()

    def gone(*_, **__):
        raise NotFoundError("找不到（404）。")
    other.platform.run_sse = gone
    [answer] = other.chat()
    assert answer["code"] == "config"
    for part in ("找不到這個對話", "agent 已經不在了", "新對話", "換一個人聊"):
        assert part in answer["error"]
    [answer] = other.chat(test=True)   # the Session of the settings test is new, so only the App can be gone
    assert "「海盜店長」不在了" in answer["error"] and "新對話" not in answer["error"]


def test_the_authorization_step_names_step_2_as_it_is_now(other):
    other.write(a_list(PIRATE))

    def gone(*_):
        raise NotFoundError("找不到（404）。")
    other.platform.list_connectable = gone
    answer = this_computer().get("/api/oauth_links")
    assert answer.status_code == 404 and "Space 和 agent" in answer.json()["error"]


def test_an_old_project_with_no_list_says_why_its_app_does_not_work(other):
    [answer] = other.chat()   # App 74 of .env
    assert answer["code"] == "config" and "平台上找不到現在的 agent" in answer["error"]
