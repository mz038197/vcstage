"""Entries that use the student's account accept only this computer (docs/adr/0007, docs/design/this-computer.md)."""

import asyncio
import re
import shutil
from pathlib import Path

import pytest
from clients import another_computer, this_computer
from fastapi.routing import APIRoute, APIWebSocketRoute
from fastapi.testclient import TestClient

from shell import server

OPEN = {("GET", "/"), ("POST", "/api/db/sql"), ("POST", "/api/stage/check"), ("GET", "/api/stage/events")}


class FakeClient:
    """A login on the platform. It counts each call to the platform."""

    def __init__(self):
        self.token, self.calls = "token", []

    def __getattr__(self, name):
        def platform_call(*args, **kwargs):
            self.calls.append(name)
            return []
        return platform_call


@pytest.fixture(autouse=True)
def student(tmp_path, monkeypatch):
    """A student who is logged in and has an open Session. The .env file and the stage are copies."""
    shutil.copytree(server.STAGE / "db" / "migrations", tmp_path / "stage" / "db" / "migrations")
    monkeypatch.setattr(server, "ROOT", tmp_path)   # no test reads or revokes the key of a real 連結
    monkeypatch.setattr(server, "STAGE", tmp_path / "stage")
    monkeypatch.setattr(server, "ENV_FILE", tmp_path / ".env")
    monkeypatch.setattr(server, "AGENTS_FILE", tmp_path / "agents.json")
    monkeypatch.setenv("MITAC_EMAIL", "student@example.com")
    monkeypatch.setenv("MITAC_SPACE_ID", "2")
    monkeypatch.setenv("MITAC_APP_ID", "74")
    monkeypatch.setattr(server.STATE, "client", FakeClient())
    monkeypatch.setattr(server.STATE, "chat_session", "s1")
    monkeypatch.setattr(server.STATE, "stopped_reply", None)
    return server.STATE.client


def status(host="127.0.0.1:8790", source="127.0.0.1", **headers):
    """The HTTP status of GET /api/status. A header name has _ in place of -."""
    sent = {"host": host} | {name.replace("_", "-"): value for name, value in headers.items()}
    client = TestClient(server.app, base_url="http://127.0.0.1:8790", client=(source, 50000))
    return client.get("/api/status", headers=sent).status_code


# --- the five rules: each one refuses a request, and accepts a similar one


def test_the_source_address_is_this_computer():
    assert status(source="127.0.0.1") == 200
    assert status(source="::1") == 200
    assert status(source="192.168.1.35") == 403


def test_the_host_names_this_computer():
    assert status(host="127.0.0.1:8790") == 200
    assert status(host="localhost:8790") == 200
    assert status(host="192.168.1.20:8790") == 403
    assert status(host="stage.example.com") == 403


def test_an_origin_is_the_address_of_the_page_itself():
    assert status(origin="http://127.0.0.1:8790") == 200
    assert status(host="localhost:8790", origin="http://localhost:8790") == 200
    assert status(origin="http://127.0.0.1:5500") == 403
    assert status(origin="http://localhost:8790") == 403
    assert status(origin="https://127.0.0.1:8790") == 403
    assert status(origin="null") == 403


def test_sec_fetch_site_is_the_same_origin_or_none():
    assert status(sec_fetch_site="same-origin") == 200
    assert status(sec_fetch_site="none") == 200
    assert status(sec_fetch_site="same-site") == 403
    assert status(sec_fetch_site="cross-site") == 403


def test_a_forwarded_request_is_refused():
    assert status(x_requested_with="VCStage") == 200
    assert status(forwarded="for=127.0.0.1") == 403
    assert status(x_forwarded_for="127.0.0.1") == 403
    assert status(x_forwarded_proto="https") == 403


# --- the entries


def test_each_entry_outside_the_open_list_refuses_another_computer():
    entries = {(method, route.path) for route in server.app.routes if isinstance(route, APIRoute)
               for method in route.methods}
    assert OPEN < entries
    client = another_computer()
    for method, path in entries - OPEN:
        response = client.request(method, path)
        assert (response.status_code, response.json()["code"]) == (403, "not_this_computer"), path


def test_the_design_document_lists_each_entry_of_the_ai_functions_and_quotes_setup_md():
    """docs/design/this-computer.md: the table of the protected entries, and the text about classmates."""
    repo = Path(__file__).resolve().parent.parent
    document = (repo / "docs" / "design" / "this-computer.md").read_text(encoding="utf-8")
    listed = set(re.findall(r"`(?:POST|WebSocket) (/api/ai/[^`]+)`", document.split("**只接受這台電腦**")[1].split("\n## ")[0]))
    entries = {route.path for route in server.app.routes if isinstance(route, (APIRoute, APIWebSocketRoute))}
    assert listed == {path for path in entries if path.startswith("/api/ai/")}
    sentence = re.search(r"^- 同學不可以：.*$", (repo / "SETUP.md").read_text(encoding="utf-8"), re.MULTILINE)[0]
    assert f"> {sentence}\n" in document


def test_a_path_with_no_entry_is_also_refused():
    assert another_computer().get("/api/new").status_code == 403
    assert another_computer().get("/openapi.json").status_code == 403
    assert this_computer().get("/openapi.json").status_code == 404


def test_another_computer_can_use_the_page_the_stage_and_the_database(monkeypatch):
    client = another_computer()
    for path in ("/", "/static/js/main.js", "/stage/index.html", "/stage/", "/stage"):
        assert client.get(path).status_code == 200, path
    assert client.post("/api/stage/check").status_code == 200
    added = client.post("/api/db/sql", json={"sql": "INSERT INTO notes (text) VALUES (?)", "params": ["點心"]})
    assert added.json()["changes"] == 1


def test_another_computer_gets_the_stage_events():
    sent = []

    async def receive():
        return {"type": "http.disconnect"}   # the stream has no end of its own

    async def send(message):
        sent.append(message)

    scope = {"type": "http", "asgi": {"version": "3.0", "spec_version": "2.4"}, "http_version": "1.1",
             "method": "GET", "scheme": "http", "path": "/api/stage/events", "raw_path": b"/api/stage/events",
             "query_string": b"", "root_path": "", "headers": [(b"host", b"192.168.1.20:8790")],
             "client": ("192.168.1.35", 50000), "server": ("192.168.1.20", 8790)}
    asyncio.run(server.app(scope, receive, send))
    assert sent[0]["status"] == 200


# --- a refused request


def test_the_refusal_gives_the_address_with_the_real_port():
    client = TestClient(server.app, base_url="http://127.0.0.1:8800", client=("127.0.0.1", 50000))
    response = client.get("/api/status", headers={"host": "stage.example.com"})
    assert response.json() == {
        "error": "只有開這個專案的電腦可以聊天、問 agent 和改設定。如果這就是那台電腦，請改開 http://127.0.0.1:8800/。",
        "code": "not_this_computer",
        "url": "http://127.0.0.1:8800/",
    }


@pytest.mark.parametrize("path, body", [
    ("/api/login", {"base_url": "http://other", "email": "other@example.com", "password": "x"}),
    ("/api/logout", None),
    ("/api/project-agents/space", {"space_id": 9, "confirmed": True}),
    ("/api/project-agents/rebuild", {"space_id": 9}),
    ("/api/oauth_revoke", {"kind": "mcp", "id": 3}),
    ("/api/session/open", {"session_id": "s2"}),
    ("/api/session/new", None),
    ("/api/session/delete", {"session_id": "s1"}),
    ("/api/chat", {"message": "你好"}),
    ("/api/chat/stop", {"reply_id": "r1"}),
])
def test_a_refused_request_changes_nothing(student, path, body):
    another_site = this_computer(origin="https://example.com")
    for client in (another_computer(), another_site):
        assert client.post(path, json=body).status_code == 403
    assert (server.STATE.client, server.STATE.chat_session) == (student, "s1")
    assert server.STATE.stopped_reply is None
    assert student.calls == []
    assert server.env("MITAC_EMAIL") == "student@example.com"
    assert (server.env("MITAC_SPACE_ID"), server.env("MITAC_APP_ID")) == ("2", "74")
    assert not server.ENV_FILE.exists()
    assert not server.AGENTS_FILE.exists()


def test_the_refusal_of_speech_and_decisions_names_them():
    text = another_computer().post("/api/ai/speak", json={"text": "你好"}).json()["error"]
    assert text == "只有開這個專案的電腦可以用朗讀、語音輸入、即時字幕、即時通話、即時口譯和決策。如果這就是那台電腦，請改開 http://127.0.0.1:8790/。"


def test_this_computer_can_still_log_out():
    page = this_computer(origin="http://127.0.0.1:8790", **{"sec-fetch-site": "same-origin"})
    assert page.post("/api/logout").status_code == 200
    assert server.STATE.client is None
    assert server.env("MITAC_EMAIL") == ""
