"""Can the student chat now? The 連線狀態 comes from two calls to the platform (API docs v1.2.2):
GET /api/v1/version (Ch.28, public) and GET /api/v1/spaces/{space}/apps/{app}/health (Ch.11).

A status of None means that the call got no answer: a timeout or a refused connection.
"""

import json

import pytest
from clients import this_computer

from shell import server
from shell.mitac import connection_from


def test_a_platform_that_does_not_answer_is_unreachable():
    assert connection_from(None, None) == "unreachable"


def test_an_expired_token_needs_a_new_login():
    assert connection_from(200, 401) == "relogin"


def test_an_app_whose_agent_fails_its_health_check_is_broken():
    assert connection_from(200, 400) == "agent_broken"


def test_an_app_that_is_gone_or_closed_to_the_student_is_missing():
    assert connection_from(200, 404) == "app_missing"
    assert connection_from(200, 403) == "app_missing"


def test_a_health_check_that_gives_no_clear_answer_is_unknown():
    assert connection_from(200, None) == "unknown"    # the health check timed out
    assert connection_from(200, 500) == "unknown"


def test_a_version_call_without_200_is_unreachable():
    # The docs say /version always gives 200. Anything else came from a proxy, not the platform.
    assert connection_from(502, None) == "unreachable"


def test_a_healthy_app_is_ok():
    assert connection_from(200, 204) == "ok"


# --- GET /api/connection: what the 連線狀態 chip reads


class FakeClient:
    def __init__(self, state):
        self.token, self.state, self.asked = "token", state, []

    def check_connection(self, space_id, app_id):
        self.asked.append((space_id, app_id))
        return self.state


@pytest.fixture
def chosen_app(tmp_path, monkeypatch):
    monkeypatch.setattr(server, "AGENTS_FILE", tmp_path / "agents.json")   # no agent 名單
    monkeypatch.setenv("MITAC_SPACE_ID", "2")
    monkeypatch.setenv("MITAC_APP_ID", "74")
    yield
    server.STATE.client, server.STATE.chat_session = None, None


def test_the_endpoint_checks_the_chosen_app(chosen_app):
    server.STATE.client = fake = FakeClient("ok")
    assert this_computer().get("/api/connection").json() == {"state": "ok"}
    assert fake.asked == [(2, 74)]


def test_an_expired_token_forgets_the_login(chosen_app):
    server.STATE.client, server.STATE.chat_session = FakeClient("relogin"), "s1"
    assert this_computer().get("/api/connection").json() == {"state": "relogin"}
    assert server.STATE.client is None and server.STATE.chat_session is None


def test_without_a_login_there_is_nothing_to_check(chosen_app):
    assert this_computer().get("/api/connection").json() == {"state": "setup"}


def test_a_student_with_a_login_and_no_agent_sees_that(chosen_app, monkeypatch):
    monkeypatch.setenv("MITAC_APP_ID", "")
    assert this_computer().get("/api/connection").json() == {"state": "setup"}   # the login comes first
    server.STATE.client = fake = FakeClient("ok")
    assert this_computer().get("/api/connection").json() == {"state": "no_agent"}
    assert fake.asked == []


# --- with an agent 名單, the state is the one of the 聊天對象


def test_the_endpoint_checks_the_partner_of_the_chat_and_not_the_default(chosen_app, monkeypatch):
    monkeypatch.setenv("MITAC_BASE_URL", "http://platform.test")
    monkeypatch.setenv("MITAC_EMAIL", "student@example.com")
    agents = [{"name": name, "purpose": "", "app_id": app_id, "app_name": name} for name, app_id in (("海盜", 76), ("老師", 81))]
    server.AGENTS_FILE.write_text(json.dumps({"space_id": 2, "default": "海盜", "agents": agents}), encoding="utf-8")
    server.STATE.client = fake = FakeClient("ok")
    this_computer().post("/api/chat/partner", json={"app_id": 81})
    assert this_computer().get("/api/connection").json() == {"state": "ok"}
    assert fake.asked == [(2, 81)]

    fake.state = "unreachable"   # no answer does not mean that the agent is gone
    assert this_computer().get("/api/connection").json() == {"state": "unreachable"}
    assert this_computer().get("/api/chat/partner").json()["partner"]["state"] == "ok"
    fake.asked.pop()

    server.AGENTS_FILE.write_text(json.dumps({"space_id": 2, "default": "海盜", "agents": agents[:1]}), encoding="utf-8")
    assert this_computer().get("/api/connection").json() == {"state": "app_missing"}   # gone, and nobody takes its place
    assert fake.asked == [(2, 81)]
