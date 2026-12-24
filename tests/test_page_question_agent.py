"""Which Remote Agent a 網頁提問 asks, and what the student reads when it cannot answer
(docs/adr/0008, docs/design/page-question.md section 3)."""

import asyncio
import json

import pytest
from clients import another_computer, this_computer

from shell import agent_list, mock, server
from shell.mitac import ForbiddenError, MitacError, NotFoundError, ReplyStream

PIRATE = {"name": "海盜店長", "purpose": "推薦點心", "app_id": 76, "app_name": "pirate_shop"}
TEACHER = {"name": "出題老師", "purpose": "出選擇題", "app_id": 81, "app_name": "quiz_teacher"}
ANSWERS = {74: "舊專案的回答", 76: "啊哈！", 81: "第一題"}


class FakeClient:
    """A login on the platform. apps has the visible Apps. failures has the error of an App, by step and App id."""

    def __init__(self):
        self.token, self.apps, self.failures, self.calls = "token", [74, 76, 81], {}, []

    def _call(self, step, app_id):
        self.calls.append((step, app_id))
        if (step, app_id) in self.failures:
            raise self.failures[step, app_id]

    def list_apps(self, space_id):
        self._call("apps", space_id)
        return [{"id": app_id, "name": f"app_{app_id}"} for app_id in self.apps]

    def parent_agent(self, space_id, app_id):
        return {"id": app_id + 1000, "name": "agent"}

    def create_session(self, space_id, app_id, name, session_id=None):
        self._call("create", app_id)
        return session_id

    def run_sse(self, space_id, app_id, session_id, text, after_stop=False):
        def items():
            self._call("run", app_id)
            yield {"delta": ANSWERS[app_id]}
        return ReplyStream(items())

    def delete_session(self, space_id, app_id, session_id):
        pass   # it runs in the background, so calls does not have it

    @property
    def asked(self):
        """The Apps that got a Session or a question."""
        return {app_id for step, app_id in self.calls if step != "apps"}


class Project:
    def __init__(self, folder, platform):
        self.file, self.platform = folder / "agents.json", platform

    def write(self, *agents, default="海盜店長"):
        self.file.write_text(json.dumps({"space_id": 2, "default": default, "agents": agents}, ensure_ascii=False),
                             encoding="utf-8")


@pytest.fixture
def project(tmp_path, monkeypatch):
    """A student who is logged in, in a project with two agents. App 74 is still in .env."""
    monkeypatch.setattr(server, "ENV_FILE", tmp_path / ".env")
    monkeypatch.setattr(server, "AGENTS_FILE", tmp_path / "agents.json")
    monkeypatch.setenv("MITAC_SPACE_ID", "1")
    monkeypatch.setenv("MITAC_APP_ID", "74")
    fake = FakeClient()
    monkeypatch.setattr(server.STATE, "client", fake)
    monkeypatch.setattr(server.STATE, "chat_session", None)
    project = Project(tmp_path, fake)
    project.write(PIRATE, TEACHER)
    return project


def ask(browser=None, **body):
    return (browser or this_computer()).post("/api/agent/ask", json={"question": "推薦一個點心", **body})


def error(response):
    return response.status_code, response.json()["code"], response.json()["error"]


# --- the right agent answers


@pytest.mark.parametrize("body, app_id, name", [({"agent": "出題老師"}, 81, "出題老師"),
                                                ({"agent": " 海盜店長 "}, 76, "海盜店長"),
                                                ({}, 76, "海盜店長")])
def test_the_agent_with_the_name_or_the_default_agent_answers(project, body, app_id, name):
    response = ask(**body)
    assert (response.status_code, response.json()) == (200, {"answer": ANSWERS[app_id], "agent": name})
    assert project.platform.calls == [("create", app_id), ("run", app_id)]


def test_a_changed_list_counts_for_the_next_question(project):
    ask()
    project.write(PIRATE, TEACHER, default="出題老師")   # as a git pull does, with no restart
    assert ask().json()["agent"] == "出題老師"


def test_a_page_question_does_not_read_the_list_on_the_event_loop(project, monkeypatch):
    load, on_loop = agent_list.load, []

    def watched(path):
        try:
            on_loop.append(bool(asyncio.get_running_loop()))
        except RuntimeError:
            on_loop.append(False)
        return load(path)
    monkeypatch.setattr(agent_list, "load", watched)
    assert ask().status_code == 200
    assert on_loop and not any(on_loop)


def test_an_old_project_with_no_list_asks_the_app_of_env(project):
    project.file.unlink()
    assert ask().json() == {"answer": "舊專案的回答", "agent": None}
    assert error(ask(agent="海盜店長"))[:2] == (400, "no_list")


def test_two_mock_agents_give_different_answers(project, monkeypatch):
    monkeypatch.setattr(mock, "STEP_SECONDS", 0)
    monkeypatch.setattr(mock, "add_note", lambda text: None)
    client = mock.MockClient("")
    client.login("a@example.com", "x")
    monkeypatch.setattr(server.STATE, "client", client)
    project.write({**PIRATE, "app_id": 12}, {**TEACHER, "app_id": 22})
    assert ask(agent="海盜店長").json()["answer"] == mock.CANNED_REPLY
    assert ask(agent="出題老師").json()["answer"] == mock.PRACTICE_REPLY


# --- each refusal. No other agent gets the question. The similar question that passes is at the end of each test.


CANNOT_ASK = "現在問不到「海盜店長」。請看右邊的說明。"   # the reason is only on the right (test_page_hint.py)
NO_NAME = "現在問不到 agent。請看右邊的說明。"   # the page wrote no name, so it does not learn the one of the 預設 agent
BY_NAME_OR_DEFAULT = pytest.mark.parametrize("body, text", [({"agent": "海盜店長"}, CANNOT_ASK), ({}, NO_NAME)],
                                             ids=["by name", "default"])


@BY_NAME_OR_DEFAULT
def test_a_broken_list_is_refused(project, body, text):
    good = project.file.read_text(encoding="utf-8")
    project.file.write_text('{"space_id": 2,\n"default"}', encoding="utf-8")
    assert error(ask(**body)) == (400, "list_broken", "agent 名單（agents.json）壞了。請打開右邊的「連線設定」。")
    assert project.platform.calls == []   # also not the App of .env

    project.file.write_text(good, encoding="utf-8")
    assert ask(**body).status_code == 200


@BY_NAME_OR_DEFAULT
def test_an_agent_with_no_app_is_refused(project, body, text):
    project.write({**PIRATE, "app_id": None}, TEACHER)
    assert error(ask(**body)) == (400, "agent_no_app", text)
    assert project.platform.calls == []
    assert ask(agent="出題老師").status_code == 200


@pytest.mark.parametrize("step", ["create", "run"])
@BY_NAME_OR_DEFAULT
def test_an_app_without_access_is_refused(project, body, text, step):
    project.platform.failures[step, 76] = ForbiddenError("沒有權限（403）。")
    assert error(ask(**body)) == (403, "agent_no_access", text)
    assert project.platform.asked == {76}
    assert ask(agent="出題老師").status_code == 200


@pytest.mark.parametrize("step", ["create", "run"])
@BY_NAME_OR_DEFAULT
def test_a_deleted_app_is_not_found(project, body, text, step):
    project.platform.failures[step, 76] = NotFoundError("找不到（404）。")
    project.platform.apps = [81]
    assert error(ask(**body)) == (404, "agent_not_found", text)
    assert project.platform.asked == {76}
    assert ask(agent="出題老師").status_code == 200


def test_a_name_that_is_not_in_the_list_is_not_found(project):
    assert error(ask(agent="算命師")) == (404, "agent_not_found", "現在問不到「算命師」。請看右邊的說明。")
    assert project.platform.calls == []   # the files say it already
    assert ask(agent="海盜店長").status_code == 200


@pytest.mark.parametrize("name", [5, {"name": "海盜店長"}, False])
def test_a_name_that_is_not_text_is_not_found(project, name):
    assert error(ask(agent=name)) == (404, "agent_not_found", f"現在問不到「{name}」。請看右邊的說明。")
    assert project.platform.asked == set()


@pytest.mark.parametrize("failure", [MitacError("伺服器回傳錯誤 500"), ForbiddenError("沒有權限（403）。")])
def test_without_the_apps_of_the_space_the_answer_is_the_same(project, failure):
    project.platform.failures["apps", 2] = failure
    project.platform.failures["create", 76] = NotFoundError("找不到（404）。")
    assert error(ask()) == (404, "agent_not_found", NO_NAME)


@pytest.mark.parametrize("failure, expected", [
    (ForbiddenError("沒有權限（403）。"), (403, "agent_no_access", "現在問不到 agent。請看右邊的說明。")),
    (NotFoundError("找不到（404）。"), (404, "agent_not_found", "現在問不到 agent。請看右邊的說明。"))])
def test_the_app_of_an_old_project_has_the_same_codes(project, failure, expected):
    project.file.unlink()
    project.platform.failures["create", 74] = failure
    assert error(ask()) == expected
    assert project.platform.calls == [("create", 74)]
    project.platform.failures.clear()
    assert ask().status_code == 200


def test_another_error_of_the_app_is_still_an_agent_error(project):
    project.platform.failures["create", 76] = MitacError("伺服器回傳錯誤 500")
    assert error(ask()) == (502, "agent_error", "伺服器回傳錯誤 500")


def test_another_computer_learns_nothing_about_the_list(project):
    response = ask(another_computer(), agent="算命師")
    assert (response.status_code, response.json()["code"]) == (403, "not_this_computer")
    assert "海盜店長" not in response.text and project.platform.calls == []
