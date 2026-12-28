"""After a login, VCStage deletes the 臨時 Sessions that a crash left behind (docs/design/page-question.md, section 3.3)."""

import json
import threading
import time

import pytest
from clients import this_computer

from shell import page_question_cleanup, server
from shell.mitac import AuthError, NetworkError

# An error in the background thread would print a traceback in the student's window.
pytestmark = pytest.mark.filterwarnings("error::pytest.PytestUnhandledThreadExceptionWarning")

SPACE, SHOP, QUIZ = 2, 76, 81
MINUTE = 60


def session(session_id, minutes=60):
    """A Session as list_sessions() gives it. Its last update was this many minutes ago."""
    return {"id": session_id, "name": "網頁提問", "updated": time.time() - minutes * MINUTE}


class FakeClient:
    """A login on the platform. apps holds the Sessions of each App."""

    def __init__(self):
        self.token, self.apps, self.listed, self.errors = None, {}, [], {}
        self.may_list = threading.Event()   # clear it to hold the cleanup
        self.may_list.set()

    def login(self, email, password):
        self.token = "token"

    def list_sessions(self, space_id, app_id):
        self.may_list.wait(5)
        self.listed.append((space_id, app_id))
        if app_id in self.errors:
            raise self.errors[app_id]
        return list(self.apps.get((space_id, app_id), []))

    def delete_images(self, space_id, app_id, session_id):
        return True   # test_page_question_images.py has the Sessions with 圖片

    def delete_session(self, space_id, app_id, session_id):
        if session_id in self.errors:
            raise self.errors[session_id]
        self.apps[space_id, app_id] = [s for s in self.apps[space_id, app_id] if s["id"] != session_id]

    def left(self, app_id=SHOP):
        return [s["id"] for s in self.apps[SPACE, app_id]]


@pytest.fixture(autouse=True)
def platform(tmp_path, monkeypatch):
    """An old project with App 76 in .env and no agent 名單. All files are temporary."""
    fake = FakeClient()
    monkeypatch.setattr(server, "make_client", lambda base_url: fake)
    monkeypatch.setattr(server, "ENV_FILE", tmp_path / ".env")
    monkeypatch.setattr(server, "AGENTS_FILE", tmp_path / "agents.json")
    for name, value in (("BASE_URL", ""), ("EMAIL", ""), ("SPACE_ID", str(SPACE)), ("APP_ID", str(SHOP))):
        monkeypatch.setenv(f"MITAC_{name}", value)
    monkeypatch.setattr(server.STATE, "client", None)
    monkeypatch.setattr(server.STATE, "chat_session", None)
    yield fake
    fake.may_list.set()
    wait_for_cleanup()   # before the temporary files and the settings go away


def wait_for_cleanup():
    for thread in threading.enumerate():
        if thread.name == page_question_cleanup.THREAD_NAME:
            thread.join(5)
            assert not thread.is_alive()


def login(wait=True):
    response = this_computer().post("/api/login", json={
        "base_url": "http://platform.test", "email": "student@example.com", "password": "x"})
    assert (response.status_code, response.json()) == (200, {"ok": True})
    if wait:
        wait_for_cleanup()


def write_list(*app_ids):
    agents = [{"name": f"agent {number}", "purpose": "", "app_id": app_id, "app_name": ""}
              for number, app_id in enumerate(app_ids)]
    server.AGENTS_FILE.write_text(json.dumps({"space_id": SPACE, "default": "agent 0", "agents": agents}),
                                  encoding="utf-8")


def test_a_login_deletes_an_old_page_session_of_an_app_in_the_list(platform):
    write_list(SHOP)
    platform.apps[SPACE, SHOP] = [session("page-old")]
    login()
    assert platform.left() == []


# --- only a Session with all three conditions goes away: each test here misses one of them


def test_an_old_page_session_of_an_app_that_is_not_in_the_list_stays(platform):
    write_list(SHOP)
    platform.apps[SPACE, QUIZ] = [session("page-old")]
    login()
    assert platform.left(QUIZ) == ["page-old"]
    assert platform.listed == [(SPACE, SHOP)]


def test_an_old_session_with_another_id_stays(platform):
    write_list(SHOP)
    platform.apps[SPACE, SHOP] = [session("stage-1"), session("my-page-1")]
    login()
    assert platform.left() == ["stage-1", "my-page-1"]


def test_a_page_session_with_an_update_in_the_last_10_minutes_stays(platform):
    write_list(SHOP)
    platform.apps[SPACE, SHOP] = [session("page-new", minutes=9), session("page-old", minutes=11)]
    login()
    assert platform.left() == ["page-new"]


@pytest.mark.parametrize("updated", [0, None])
def test_a_page_session_with_no_update_time_stays(platform, updated):
    write_list(SHOP)
    platform.apps[SPACE, SHOP] = [{**session("page-1"), "updated": updated}]
    login()
    assert platform.left() == ["page-1"]


# --- which Apps


def test_each_app_of_the_list_is_cleaned_once_and_an_agent_with_no_app_is_skipped(platform):
    write_list(None, SHOP, QUIZ, SHOP)
    platform.apps[SPACE, SHOP] = [session("page-1")]
    platform.apps[SPACE, QUIZ] = [session("page-2")]
    login()
    assert platform.listed == [(SPACE, SHOP), (SPACE, QUIZ)]
    assert platform.left(SHOP) == platform.left(QUIZ) == []


def test_with_no_list_only_the_app_of_env_is_cleaned(platform):
    platform.apps[SPACE, SHOP] = [session("page-1")]
    platform.apps[SPACE, QUIZ] = [session("page-2")]
    login()
    assert (platform.left(SHOP), platform.left(QUIZ)) == ([], ["page-2"])


def test_with_a_list_the_app_of_env_is_not_cleaned(platform):
    write_list(QUIZ)
    platform.apps[SPACE, SHOP] = [session("page-1")]
    login()
    assert platform.listed == [(SPACE, QUIZ)]


def test_a_broken_list_cleans_nothing_and_does_not_use_env(platform):
    server.AGENTS_FILE.write_text("{", encoding="utf-8")
    platform.apps[SPACE, SHOP] = [session("page-old")]
    login()
    assert platform.listed == []


def test_a_new_project_with_no_app_cleans_nothing(platform, monkeypatch):
    monkeypatch.setenv("MITAC_SPACE_ID", "")
    monkeypatch.setenv("MITAC_APP_ID", "")
    login()
    assert platform.listed == []


# --- the student does not see it


def test_the_login_does_not_wait_for_the_cleanup(platform):
    platform.may_list.clear()
    platform.apps[SPACE, SHOP] = [session("page-old")]
    login(wait=False)
    assert platform.left() == ["page-old"]
    platform.may_list.set()
    wait_for_cleanup()
    assert platform.left() == []


# An AuthError here must not log the student out, and ValueError is an answer that is not JSON.
@pytest.mark.parametrize("failure", [NetworkError("連不到"), AuthError("登入已失效"), ValueError("not JSON")])
def test_a_failure_is_skipped_and_the_next_one_is_cleaned(platform, failure):
    write_list(74, SHOP)
    platform.errors = {74: failure, "page-1": failure}
    platform.apps[SPACE, SHOP] = [session("page-1"), session("page-2")]
    login()
    assert platform.left() == ["page-1"]
    assert this_computer().get("/api/status").json()["logged_in"] is True
