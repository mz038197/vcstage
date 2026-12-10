"""What the local HTTP API (/api/chat) sends to the browser for given platform events (VC-103).

The platform is the real MitacClient with a fake requests.post. The fake response gives SSE lines
from iter_lines, with event shapes from the platform (API docs v1.2.2, Ch.14): ADK events in
camelCase, content.parts, partial, thought: true, and the event: line with the display mode.
"""

import json

import pytest
from fastapi.testclient import TestClient

from shell import mitac, server


class FakeResponse:
    """A run_sse response from the platform: SSE lines, then the end of the stream."""

    def __init__(self, lines, status_code=200):
        self.lines, self.status_code, self.encoding, self.closed = lines, status_code, None, False
        self.text = ""

    def iter_lines(self, decode_unicode=False):
        yield from self.lines

    def close(self):
        self.closed = True

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()


def event(parts, partial=False, mode="display", author="root_agent"):
    """One platform SSE event as lines: an optional event: line, the data: line, an empty line."""
    data = {"author": author, "content": {"role": "model", "parts": parts}}
    if partial:
        data["partial"] = True
    return [f"event: {mode}", "data: " + json.dumps(data, ensure_ascii=False), ""]


@pytest.fixture
def platform(monkeypatch):
    """Log in with the real platform client. Set platform.lines to the SSE lines of the next reply."""
    monkeypatch.setenv("MITAC_SPACE_ID", "2")
    monkeypatch.setenv("MITAC_APP_ID", "74")
    client = mitac.MitacClient("http://platform.test")
    client.token, client.user_id = "token", "7"
    server.STATE.client, server.STATE.chat_session = client, "s1"

    class Platform:
        lines: list = []
        responses: list = []
        requests: list = []

    def fake_post(url, **kw):
        Platform.requests.append(url)
        Platform.responses.append(FakeResponse(Platform.lines))
        return Platform.responses[-1]

    def fake_request(method, url, **kw):   # create and delete a Session for the settings test
        Platform.requests.append(f"{method} {url}")
        resp = FakeResponse([], 204 if method == "DELETE" else 200)
        resp.json = lambda: {"id": "test-session"}
        return resp

    monkeypatch.setattr(mitac.requests, "post", fake_post)
    monkeypatch.setattr(mitac.requests, "request", fake_request)
    yield Platform
    server.STATE.client, server.STATE.chat_session = None, None


def chat(message="你好", test=False):
    """Send one chat message. Return the SSE messages that the browser gets."""
    response = TestClient(server.app).post("/api/chat", json={"message": message, "test": test})
    return [json.loads(line[len("data: "):]) for line in response.text.splitlines() if line.startswith("data: ")]


def test_a_reply_with_only_text_gives_its_pieces_and_done(platform):
    platform.lines = (event([{"text": "你"}], partial=True) + event([{"text": "好！"}], partial=True)
                      + event([{"text": "你好！"}]))

    assert chat() == [{"delta": "你"}, {"delta": "好！"}, {"done": True}]


def test_a_reply_with_no_partial_events_gives_the_complete_text_once(platform):
    platform.lines = event([{"text": "完整的回覆"}])

    assert chat() == [{"delta": "完整的回覆"}, {"done": True}]


def test_an_sse_error_event_is_an_agent_error(platform):
    platform.lines = event([{"text": "一半"}], partial=True) + [
        "data: " + json.dumps({"error": "model overloaded", "error_type": "ServerError"}), ""]

    messages = chat()

    assert messages[0] == {"delta": "一半"}
    assert messages[-1]["code"] == "agent"
    assert {"done": True} not in messages


def test_the_platform_response_is_closed_after_the_reply(platform):
    platform.lines = event([{"text": "好"}])

    chat()

    assert platform.responses[-1].closed


def test_the_settings_test_works_as_before(platform):
    platform.lines = event([{"text": "測試"}], partial=True) + event([{"text": "測試"}])

    assert chat("測試一下", test=True) == [{"delta": "測試"}, {"done": True}]
    assert any(r.startswith("DELETE ") and r.endswith("/sessions/test-session") for r in platform.requests)
    assert server.STATE.chat_session == "s1"   # the right-hand chat keeps its Session


# --- agent 動態: {"activity": "thinking"} and {"activity": "tool", "tool": <name>} beside delta


def test_thought_parts_give_thinking_and_no_thought_text(platform):
    platform.lines = (event([{"text": "我想想看", "thought": True}], partial=True)
                      + event([{"text": "答案"}], partial=True)
                      + event([{"text": "我想想看", "thought": True}, {"text": "答案"}]))

    assert chat() == [{"activity": "thinking"}, {"delta": "答案"}, {"done": True}]


def test_a_function_call_in_the_complete_event_after_partial_events_gives_the_tool(platform):
    platform.lines = (event([{"text": "我查一下"}], partial=True)
                      + event([{"text": "我查一下"}, {"functionCall": {"name": "web_search", "args": {"q": "天氣"}}}]))

    assert chat() == [{"delta": "我查一下"}, {"activity": "tool", "tool": "web_search"}, {"done": True}]


def test_a_function_response_gives_thinking_and_the_text_after_it_comes_as_delta(platform):
    platform.lines = (event([{"functionCall": {"name": "web_search", "args": {}}}])
                      + event([{"functionResponse": {"name": "web_search", "response": {"result": "晴天"}}}],
                              author="root_agent")
                      + event([{"text": "今天是晴天。"}], partial=True)
                      + event([{"text": "今天是晴天。"}]))

    assert chat() == [{"activity": "tool", "tool": "web_search"}, {"activity": "thinking"},
                      {"delta": "今天是晴天。"}, {"done": True}]


def test_the_activity_shows_again_after_text(platform):
    platform.lines = (event([{"text": "想", "thought": True}], partial=True)
                      + event([{"text": "第一段"}], partial=True)
                      + event([{"text": "再想", "thought": True}], partial=True)
                      + event([{"text": "還在想", "thought": True}], partial=True)
                      + event([{"text": "第二段"}], partial=True))

    assert chat() == [{"activity": "thinking"}, {"delta": "第一段"}, {"activity": "thinking"},
                      {"delta": "第二段"}, {"done": True}]


def test_text_from_a_thinking_mode_event_gives_only_activity(platform):
    platform.lines = (event([{"text": "子 agent 的內部文字"}], partial=True, mode="thinking", author="sub_agent")
                      + event([{"text": "子 agent 的內部文字"},
                               {"functionCall": {"name": "lookup", "args": {}}}], mode="thinking", author="sub_agent")
                      + event([{"text": "最後的回覆"}]))

    assert chat() == [{"activity": "thinking"}, {"activity": "tool", "tool": "lookup"},
                      {"delta": "最後的回覆"}, {"done": True}]


def test_a_hide_mode_event_gives_nothing(platform):
    platform.lines = (event([{"text": "藏起來", "thought": True}], partial=True, mode="hide", author="sub_agent")
                      + event([{"text": "藏起來"}, {"functionCall": {"name": "secret", "args": {}}}],
                              mode="hide", author="sub_agent")
                      + event([{"text": "回覆"}]))

    assert chat() == [{"delta": "回覆"}, {"done": True}]


# --- mock mode (MITAC_MOCK=1): the mock client gives the same kind of reply stream


@pytest.fixture
def mock_platform(tmp_path, monkeypatch):
    """Log in with the mock client. Its stage database has the notes table."""
    from shell import db, mock
    folder = tmp_path / "db" / "migrations"
    folder.mkdir(parents=True)
    (folder / "001_notes.sql").write_text(
        "CREATE TABLE notes (id INTEGER PRIMARY KEY, text TEXT NOT NULL);", encoding="utf-8")
    monkeypatch.setattr(db, "STAGE", tmp_path)
    monkeypatch.setenv("MITAC_SPACE_ID", "1")
    monkeypatch.setenv("MITAC_APP_ID", "11")
    client = mock.MockClient("http://mock.local")
    client.login("a@b.c", "x")
    server.STATE.client, server.STATE.chat_session = client, None
    yield client
    server.STATE.client, server.STATE.chat_session = None, None


def test_a_mock_reply_gives_the_canned_reply_and_done(mock_platform, monkeypatch):
    from shell import mock
    monkeypatch.setattr(mock, "STEP_SECONDS", 0)

    messages = chat("幫我加一筆")

    assert "".join(m["delta"] for m in messages if "delta" in m) == mock.CANNED_REPLY
    assert messages[-1] == {"done": True}


def test_a_mock_reply_thinks_uses_a_tool_and_then_replies(mock_platform, monkeypatch):
    from shell import mock
    monkeypatch.setattr(mock, "STEP_SECONDS", 0)

    messages = chat("幫我加一筆")

    first_delta = next(i for i, m in enumerate(messages) if "delta" in m)
    assert messages[:first_delta] == [{"activity": "thinking"}, {"activity": "tool", "tool": mock.MOCK_TOOL},
                                      {"activity": "thinking"}]
    assert all("delta" in m for m in messages[first_delta:-1])
    assert messages[-1] == {"done": True}


def test_a_closed_mock_reply_ends_at_once_and_is_not_saved(mock_platform):
    import threading
    import time
    session = mock_platform.create_session(1, 11, "測試")
    stream = mock_platform.run_sse(1, 11, session, "你好")
    first = next(stream)

    started = time.monotonic()
    threading.Timer(0.1, stream.close).start()
    rest = list(stream)

    assert first == {"activity": "thinking"}
    assert time.monotonic() - started < 1
    assert len(rest) < 5
    assert mock_platform.session_history(1, 11, session) == []
