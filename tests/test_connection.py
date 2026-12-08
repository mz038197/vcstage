"""Can the student chat now? The 連線狀態 comes from two calls to the platform (API docs v1.2.2):
GET /api/v1/version (Ch.28, public) and GET /api/v1/spaces/{space}/apps/{app}/health (Ch.11).

A status of None means that the call got no answer: a timeout or a refused connection.
"""

import pytest
from fastapi.testclient import TestClient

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
def chosen_app(monkeypatch):
    monkeypatch.setenv("MITAC_SPACE_ID", "2")
    monkeypatch.setenv("MITAC_APP_ID", "74")
    yield
    server.STATE.client, server.STATE.chat_session = None, None


def test_the_endpoint_checks_the_chosen_app(chosen_app):
    server.STATE.client = fake = FakeClient("ok")
    assert TestClient(server.app).get("/api/connection").json() == {"state": "ok"}
    assert fake.asked == [(2, 74)]


def test_an_expired_token_forgets_the_login(chosen_app):
    server.STATE.client, server.STATE.chat_session = FakeClient("relogin"), "s1"
    assert TestClient(server.app).get("/api/connection").json() == {"state": "relogin"}
    assert server.STATE.client is None and server.STATE.chat_session is None


def test_without_a_login_there_is_nothing_to_check(chosen_app):
    assert TestClient(server.app).get("/api/connection").json() == {"state": "setup"}
