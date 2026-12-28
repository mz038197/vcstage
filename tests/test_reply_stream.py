"""What the local HTTP API (/api/chat) sends to the browser for given platform events (VC-103).

The platform is the real MitacClient with a fake Session.post of requests. The fake response gives SSE lines
from iter_lines, with event shapes from the platform (API docs v1.2.2, Ch.14): ADK events in
camelCase, content.parts, partial, thought: true, and the event: line with the display mode.
"""

import json
import socket
import threading
import time
from pathlib import Path

import pytest
from clients import this_computer
from fake_platform import SILENT, FakePlatform

from shell import mitac, server

REPO = Path(__file__).resolve().parent.parent


class FakeResponse:
    """A run_sse response from the platform: SSE lines, then the end of the stream."""

    def __init__(self, lines, status_code=200):
        self.lines, self.status_code, self.encoding, self.closed = lines, status_code, None, False
        self.content = b""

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


@pytest.fixture(autouse=True)
def no_agent_list(tmp_path, monkeypatch):
    monkeypatch.setattr(server, "AGENTS_FILE", tmp_path / "agents.json")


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
        bodies: list = []   # the JSON body of each run_sse request

    def fake_post(_http, url, **kw):
        Platform.requests.append(url)
        Platform.bodies.append(kw.get("json"))
        Platform.responses.append(FakeResponse(Platform.lines))
        return Platform.responses[-1]

    def fake_request(method, url, **kw):   # create and delete a Session for the settings test
        Platform.requests.append(f"{method} {url}")
        resp = FakeResponse([], 204 if method == "DELETE" else 200)
        resp.json = lambda: {"id": "test-session"}
        return resp

    monkeypatch.setattr(mitac.requests.Session, "post", fake_post)
    monkeypatch.setattr(mitac.requests, "request", fake_request)
    yield Platform
    server.STATE.client, server.STATE.chat_session = None, None
    server.STATE.reply, server.STATE.stopped_reply = None, None


def chat(message="你好", test=False, reply_id="r1", after_stop=None, images=None):
    """Send one chat message. Return the SSE messages that the browser gets.
    reply_id: the id that the browser gives each reply in the Session. The settings test has none.
    after_stop: the flag that the browser sends after 停止. None sends no flag."""
    body = {"message": message, "test": test}
    if not test:
        body["reply_id"] = reply_id
    if after_stop is not None:
        body["after_stop"] = after_stop
    if images is not None:
        body["images"] = images
    response = this_computer().post("/api/chat", json=body)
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


# --- the note after 停止 (VC-109): after_stop puts the note and a blank line before the student's text, in one part


def sent_parts(platform):
    """The new_message.parts of the last message that the platform got."""
    return platform.bodies[-1]["new_message"]["parts"]


def test_after_a_stop_the_platform_gets_one_part_with_the_note_a_blank_line_and_the_student_text(platform):
    platform.lines = event([{"text": "好"}])

    chat("暗號是什麼", after_stop=True)

    assert sent_parts(platform) == [{"text": mitac.AFTER_STOP_PREFIX + "暗號是什麼"}]


@pytest.mark.parametrize("after_stop", [None, False])
def test_a_normal_message_goes_with_no_note(platform, after_stop):
    platform.lines = event([{"text": "好"}])

    chat("你好", after_stop=after_stop)

    assert sent_parts(platform) == [{"text": "你好"}]


def test_the_settings_test_sends_no_note(platform):
    platform.lines = event([{"text": "測試"}])

    chat("測試一下", test=True, after_stop=True)

    assert sent_parts(platform) == [{"text": "測試一下"}]


def test_the_first_message_of_a_new_session_sends_no_note(platform):
    platform.lines = event([{"text": "好"}])
    server.STATE.chat_session = None   # the first message makes a new Session

    chat("你好", after_stop=True)

    assert sent_parts(platform) == [{"text": "你好"}]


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


def test_an_event_with_an_unknown_mode_gives_nothing(platform):
    platform.lines = (event([{"text": "新模式的文字"}], partial=True, mode="debug", author="sub_agent")
                      + event([{"text": "新模式", "thought": True}, {"functionCall": {"name": "x", "args": {}}}],
                              mode="debug", author="sub_agent")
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
    server.STATE.reply, server.STATE.stopped_reply = None, None


def test_a_mock_reply_gives_the_canned_reply_and_done(mock_platform, monkeypatch):
    from shell import mock
    monkeypatch.setattr(mock, "STEP_SECONDS", 0)

    messages = chat("幫我加一筆")

    assert "".join(m["delta"] for m in messages if "delta" in m) == mock.CANNED_REPLY
    assert messages[-1] == {"done": True}


def test_a_mock_reply_thinks_uses_a_tool_and_then_replies(mock_platform, monkeypatch):
    from shell import mock
    monkeypatch.setattr(mock, "STEP_SECONDS", 0)
    monkeypatch.setattr(server, "ROOT", REPO)   # the mock tool is tools/add_note.py of the template

    messages = chat("幫我加一筆")

    first_delta = next(i for i, m in enumerate(messages) if "delta" in m)
    assert messages[:first_delta] == [{"activity": "thinking"},
                                      {"activity": "tool", "tool": "use_my_tool", "text": "正在使用：新增筆記"},
                                      {"activity": "thinking"}]
    assert all("delta" in m for m in messages[first_delta:-1])
    assert messages[-1] == {"done": True}


def test_the_mock_saves_the_note_after_a_stop_and_its_chat_history_does_not_show_it(mock_platform, monkeypatch):
    from shell import mock
    monkeypatch.setattr(mock, "STEP_SECONDS", 0)
    chat("第一則")

    chat("暗號是什麼", reply_id="r2", after_stop=True)

    session = server.STATE.chat_session
    saved = mock_platform.sessions[session]["events"][-2]["content"]["parts"]
    assert saved == [{"text": mitac.AFTER_STOP_PREFIX + "暗號是什麼"}]
    history = mock_platform.session_history(1, 11, session)
    assert [m for m in history if m["role"] == "user"] == [
        {"role": "user", "text": "第一則"}, {"role": "user", "text": "暗號是什麼"}]
    assert history[-1] == {"role": "agent", "text": mock.CANNED_REPLY}


def test_a_closed_mock_reply_ends_at_once_and_is_not_saved(mock_platform):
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


# --- 停止: POST /api/chat/stop with a reply_id closes the reply stream of that reply in the Session (ADR 0005)


class BlockingResponse(FakeResponse):
    """A run_sse response that gives its lines, then waits until it is closed, as a slow agent does."""

    def __init__(self, lines):
        super().__init__(lines)
        self.waiting, self.closed_event = threading.Event(), threading.Event()

    def iter_lines(self, decode_unicode=False):
        yield from self.lines
        self.waiting.set()
        self.closed_event.wait(10)
        raise mitac.requests.ConnectionError("the connection was closed")

    def close(self):
        super().close()
        self.closed_event.set()


def chat_in_thread(message="你好", test=False, reply_id="r1", images=None):
    """Start one chat message in a second thread. Return the thread and the list that gets the SSE messages."""
    messages = []
    thread = threading.Thread(target=lambda: messages.extend(chat(message, test, reply_id, images=images)), daemon=True)
    thread.start()
    return thread, messages


def stop(reply_id="r1"):
    return this_computer().post("/api/chat/stop", json={"reply_id": reply_id})


def test_a_stop_ends_the_chat_stream_at_once_with_no_error_and_closes_the_platform_response(platform, monkeypatch):
    response = BlockingResponse(event([{"text": "一半"}], partial=True))
    monkeypatch.setattr(mitac.requests.Session, "post", lambda _http, url, **kw: response)
    thread, messages = chat_in_thread()
    assert response.waiting.wait(5)

    started = time.monotonic()
    assert stop().status_code == 200
    thread.join(5)

    assert time.monotonic() - started < 1
    assert messages == [{"delta": "一半"}]   # no error and no done
    assert response.closed


def test_a_stop_with_no_current_reply_answers_ok(platform):
    assert stop().status_code == 200


def test_a_stop_while_the_session_is_made_ends_the_reply_before_the_platform_connection_opens(
        platform, monkeypatch):
    platform.lines = event([{"text": "不該出現"}])
    server.STATE.chat_session = None   # the first message makes a new Session
    making, release = threading.Event(), threading.Event()

    def slow_request(method, url, **kw):   # create_session waits until the stop came
        platform.requests.append(f"{method} {url}")
        making.set()
        release.wait(5)
        resp = FakeResponse([])
        resp.json = lambda: {"id": "new-session"}
        return resp

    monkeypatch.setattr(mitac.requests, "request", slow_request)
    thread, messages = chat_in_thread(reply_id="r1")
    assert making.wait(5)

    assert stop("r1").status_code == 200
    release.set()
    thread.join(5)

    assert messages == []   # no text, no error and no done
    assert not any(r.endswith("/run_sse") for r in platform.requests)


def test_a_stop_for_an_earlier_reply_does_not_stop_the_next_reply(platform):
    platform.lines = event([{"text": "好"}])
    assert chat(reply_id="r1") == [{"delta": "好"}, {"done": True}]

    assert stop("r1").status_code == 200   # it came after r1 ended
    assert chat(reply_id="r2") == [{"delta": "好"}, {"done": True}]


def test_a_stop_does_not_touch_a_running_settings_test(platform, monkeypatch):
    response = BlockingResponse(event([{"text": "測試"}], partial=True))
    monkeypatch.setattr(mitac.requests.Session, "post", lambda _http, url, **kw: response)
    thread, messages = chat_in_thread("測試一下", test=True)
    assert response.waiting.wait(5)

    assert stop().status_code == 200
    thread.join(0.3)

    assert thread.is_alive() and not response.closed
    response.close()   # end the settings test
    thread.join(5)


def test_a_stop_in_the_middle_of_a_mock_reply_ends_it_at_once_with_no_error(mock_platform):
    thread, messages = chat_in_thread("你好")
    deadline = time.monotonic() + 5
    while not messages and server.STATE.reply is None and time.monotonic() < deadline:
        time.sleep(0.01)
    time.sleep(0.1)

    started = time.monotonic()
    assert stop().status_code == 200
    thread.join(5)

    assert time.monotonic() - started < 1
    assert not thread.is_alive()
    assert all("error" not in m and "done" not in m for m in messages)


def test_a_stop_ends_a_read_that_waits_on_a_real_socket():
    """The real requests library on a local socket: the platform sends one event, then waits.
    close() from another thread must end the read that already waits (Windows too)."""
    listener = socket.socket()
    listener.bind(("127.0.0.1", 0))
    listener.listen(1)
    peers = []

    def platform_server():
        conn, _ = listener.accept()
        peers.append(conn)
        conn.recv(65536)
        body = "".join(line + "\n" for line in event([{"text": "一半"}], partial=True)).encode()
        conn.sendall(b"HTTP/1.1 200 OK\r\nContent-Type: text/event-stream\r\nTransfer-Encoding: chunked\r\n\r\n"
                     + f"{len(body):x}\r\n".encode() + body + b"\r\n")   # then wait, and never end

    threading.Thread(target=platform_server, daemon=True).start()
    client = mitac.MitacClient(f"http://127.0.0.1:{listener.getsockname()[1]}")
    client.token, client.user_id = "token", "7"
    stream = client.run_sse(2, 74, "s1", "你好")
    try:
        assert next(stream) == {"delta": "一半"}
        threading.Timer(0.2, stream.close).start()
        started = time.monotonic()
        rest = list(stream)

        assert time.monotonic() - started < 1
        assert rest == []
    finally:
        stream.close()
        for conn in peers:
            conn.close()
        listener.close()


def test_a_stop_ends_a_chat_reply_that_the_platform_did_not_start_yet(monkeypatch):
    """The platform sends its header only with the first text, so an agent that thinks gives no response to close."""
    monkeypatch.setenv("MITAC_SPACE_ID", "2")
    monkeypatch.setenv("MITAC_APP_ID", "74")
    thinking = FakePlatform()
    thinking.reply = SILENT
    monkeypatch.setattr(server.STATE, "client", thinking.client())
    monkeypatch.setattr(server.STATE, "chat_session", "s1")
    try:
        thread, messages = chat_in_thread()
        assert thinking.asked.wait(5)

        started = time.monotonic()
        assert stop().status_code == 200
        thread.join(5)

        assert thinking.closed.wait(5)
        assert time.monotonic() - started < 1
        assert messages == []   # no error and no done
    finally:
        thinking.stop()
