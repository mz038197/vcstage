"""工具連線 on the 我的工具 page: the three states, and 測試連線 with the 聊天對象 (docs/adr/0009)."""

import asyncio
import gc
import json
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest
import requests
import uvicorn
from clients import this_computer
from fake_platform import HALF, SILENT, FakePlatform
from starlette.requests import ClientDisconnect

from shell import mock, server, tool_connection, tool_port

LIST_CALL = {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "list_my_tools", "arguments": {}}}
USES_LIST = {"author": "root_agent", "content": {"role": "model", "parts": [
    {"functionCall": {"name": "list_my_tools", "args": {}}}]}}
SAYS_DONE = {"author": "root_agent", "content": {"role": "model", "parts": [{"text": "好"}]}}


@pytest.fixture
def platform(tmp_path, monkeypatch):
    """A student who is logged in on the fake platform, chose App 74 and has the Session stage-1 open."""
    fake = FakePlatform()
    monkeypatch.setattr(server, "ENV_FILE", tmp_path / ".env")
    monkeypatch.setattr(server, "AGENTS_FILE", tmp_path / "agents.json")   # no agent 名單
    monkeypatch.setenv("MITAC_SPACE_ID", "2")
    monkeypatch.setenv("MITAC_APP_ID", "74")
    monkeypatch.setattr(server.STATE, "client", fake.client())
    monkeypatch.setattr(server.STATE, "chat_session", "stage-1")
    monkeypatch.setattr(server.STATE, "reply", None)
    yield fake
    fake.stop()


@pytest.fixture
def run_app(tmp_path, monkeypatch, platform):
    """Run `uv run app` for a temporary project. while_open runs at the point where the stage is open."""
    def run(while_open):
        opened = []

        def stage(_app, **_options):
            opened.append(True)
            while_open()

        monkeypatch.setattr(server.uvicorn, "run", stage)
        server.main()
        assert opened

    monkeypatch.setattr(server, "ROOT", tmp_path)
    monkeypatch.setattr(server.STATE, "tools_page", None)
    monkeypatch.setattr(server.STATE, "agent_window", None)
    monkeypatch.setattr(server.STATE, "agent_window_problem", "")
    monkeypatch.setattr(sys, "argv", ["app", "--no-browser"])
    run.root = tmp_path
    return run


def page_url() -> str:
    return this_computer().get("/api/my-tools/page").json()["url"].rstrip("/")


def connection() -> dict:
    response = requests.get(page_url() + "/api/connection", timeout=10)
    assert response.status_code == 200, response.text
    return response.json()


def press_test(**headers) -> requests.Response:
    """The student presses 測試連線."""
    return requests.post(page_url() + "/api/connection/test", headers={"Origin": page_url(), **headers}, timeout=20)


def call_tool_port(root, code=None, **headers) -> int:
    """A request to the tool port, as VansPod sends it."""
    note = json.loads((root / ".vcstage" / "connection.key").read_text(encoding="utf-8"))
    return requests.post(f"http://127.0.0.1:{note['port']}/mcp", json=LIST_CALL, timeout=10, headers={
        "X-VCStage-Code": code or note["code"], "Accept": "application/json, text/event-stream", **headers}).status_code


# --- the three states
def test_each_start_begins_with_not_connected(run_app):
    states = []

    def while_open():
        states.append(connection()["state"])
        call_tool_port(run_app.root)
        states.append(connection()["state"])

    run_app(while_open)
    run_app(while_open)
    assert states == ["waiting", "connected"] * 2


def test_a_refused_request_does_not_count(run_app):
    def while_open():
        assert call_tool_port(run_app.root, code="wrong-code") == 401
        assert call_tool_port(run_app.root, Origin="https://example.com") == 403
        assert connection()["state"] == "waiting"

    run_app(while_open)


def test_a_tool_port_that_cannot_start_shows_the_reason_of_the_terminal(run_app, capsys):
    (run_app.root / ".vcstage").write_text("a file in the place of the folder", encoding="utf-8")
    seen = []
    run_app(lambda: seen.extend([connection(), press_test().json()]))
    state, tested = seen
    assert state["state"] == "off"
    assert state["message"] and state["message"] in capsys.readouterr().out
    assert (tested["ok"], tested["message"]) == (False, state["message"])


def test_the_second_vcstage_says_that_the_first_one_gives_the_tools(run_app):
    first = tool_port.start(run_app.root)
    try:
        seen = []
        run_app(lambda: seen.append(connection()))
        assert seen[0]["state"] == "off"
        assert "由先開的 VCStage 提供" in seen[0]["message"]
    finally:
        first.stop()


# --- 測試連線
def test_connected_needs_the_tool_in_the_events_and_a_request(run_app, platform):
    platform.events = [USES_LIST, SAYS_DONE]
    platform.on_question = lambda: call_tool_port(run_app.root)

    def while_open():
        answer = press_test().json()
        assert (answer["ok"], answer["state"], answer["checks"]) == (True, "connected", [])
        assert connection()["state"] == "connected"
        assert "list_my_tools" in platform.questions[0]

    run_app(while_open)


def assert_not_connected(answer: dict) -> None:
    assert (answer["ok"], answer["state"]) == (True, "waiting")
    checks = "\n".join(answer["checks"])
    for words in ("有沒有接「我的工具」", "VansPod", "這個資料夾", "0.5.17", "vans-mcp 是不是綠燈", "問老師"):
        assert words in checks
    assert "開放" not in checks   # each account has 我的工具


def test_the_tool_in_the_events_without_a_request_is_not_connected(run_app, platform):
    platform.events = [USES_LIST, SAYS_DONE]

    def while_open():
        call_tool_port(run_app.root)   # an earlier request does not count for the test
        assert connection()["state"] == "connected"
        assert_not_connected(press_test().json())
        assert_not_connected(connection())
        call_tool_port(run_app.root)
        assert (connection()["state"], connection()["checks"]) == ("connected", [])

    run_app(while_open)


def test_a_request_without_the_tool_in_the_events_is_not_connected(run_app, platform):
    platform.events = [SAYS_DONE]
    platform.on_question = lambda: call_tool_port(run_app.root)

    def while_open():
        assert_not_connected(press_test().json())
        assert_not_connected(connection())

    run_app(while_open)


def test_an_agent_that_uses_the_tool_and_says_nothing_is_connected(run_app, platform):
    platform.events = [USES_LIST]
    platform.on_question = lambda: call_tool_port(run_app.root)
    run_app(lambda: press_test().json()["state"] == "connected" or pytest.fail("not connected"))


def test_the_test_has_a_temporary_session_and_leaves_the_chat_alone(run_app, platform):
    platform.events = [USES_LIST, SAYS_DONE]

    def while_open():
        press_test()
        assert platform.deleted.wait(5)
        assert platform.sessions == set()
        assert platform.created[0].startswith("page-")   # GET /api/sessions leaves these out
        assert server.STATE.chat_session == "stage-1"

    run_app(while_open)


def test_the_test_asks_the_partner_of_the_chat(run_app, platform, monkeypatch):
    monkeypatch.setenv("MITAC_BASE_URL", "http://platform.test")
    monkeypatch.setenv("MITAC_EMAIL", "student@example.com")
    agents = [{"name": name, "purpose": "", "app_id": app_id, "app_name": name} for name, app_id in (("海盜", 76), ("老師", 81))]
    server.AGENTS_FILE.write_text(json.dumps({"space_id": 2, "default": "海盜", "agents": agents}), encoding="utf-8")
    asked, create = [], server.STATE.client.create_session
    monkeypatch.setattr(server.STATE.client, "create_session",
                        lambda space, app_id, *more, **named: asked.append(app_id) or create(space, app_id, *more, **named))
    platform.events = [USES_LIST, SAYS_DONE]
    platform.on_question = lambda: call_tool_port(run_app.root)

    def while_open():
        assert connection()["partner"] == "海盜"   # the page says who gets the test, before the student presses
        this_computer().post("/api/chat/partner", json={"app_id": 81})
        assert connection()["partner"] == "老師"
        assert press_test().json()["state"] == "connected"
        assert asked == [81]
        platform.events = [SAYS_DONE]
        assert press_test().json()["checks"][0] == "「老師」有沒有接「我的工具」。"
        this_computer().post("/api/chat/partner", json={"app_id": 76})
        assert connection()["checks"][0] == "「老師」有沒有接「我的工具」。"   # who the failed test asked
        this_computer().post("/api/chat/partner", json={"app_id": 81})
        server.AGENTS_FILE.write_text(json.dumps({"space_id": 2, "default": "海盜", "agents": agents[:1]}), encoding="utf-8")
        answer = press_test().json()
        assert answer["ok"] is False and "「老師」不在了。請換一個人聊" in answer["message"]
        assert connection()["partner"] is None
        assert asked == [81, 81]   # nobody takes its place

    run_app(while_open)


def test_a_project_with_no_names_and_a_broken_list_show_no_name(run_app):
    def while_open():
        assert connection()["partner"] is None   # only the App of .env
        server.AGENTS_FILE.write_text("{", encoding="utf-8")
        assert connection()["partner"] is None

    run_app(while_open)


def test_nothing_is_tested_before_the_student_presses(run_app, platform):
    run_app(connection)
    assert platform.calls == []


# --- when nobody can test
def test_no_test_without_a_login(run_app, platform, monkeypatch):
    monkeypatch.setattr(server.STATE, "client", None)

    def while_open():
        reason = connection()["cannot_test"]
        assert "登入" in reason
        answer = press_test().json()
        assert (answer["ok"], answer["message"]) == (False, reason)

    run_app(while_open)


def test_no_test_while_the_chat_replies(run_app, platform, monkeypatch):
    def while_open():
        assert connection()["cannot_test"] is None
        monkeypatch.setattr(server.STATE, "reply", ("reply-1", object()))
        reason = connection()["cannot_test"]
        assert "正在回覆" in reason
        answer = press_test().json()
        assert (answer["ok"], answer["message"]) == (False, reason)
        assert platform.calls == []

    run_app(while_open)


def send_message() -> threading.Thread:
    """The student sends the first message of a new conversation. The thread ends with the reply."""
    thread = threading.Thread(target=lambda: this_computer().post("/api/chat", json={"message": "你好"}), daemon=True)
    thread.start()
    return thread


@pytest.mark.parametrize("app_gone", [False, True])
def test_no_test_while_the_first_message_makes_its_session(run_app, platform, monkeypatch, app_gone):
    monkeypatch.setattr(server.STATE, "chat_session", None)
    platform.may_create.clear()
    platform.app_gone = app_gone   # True: the platform refuses the Session, so there is no reply

    def while_open():
        chat = send_message()
        assert platform.creating.wait(5)
        reason = connection()["cannot_test"]
        assert reason and "正在回覆" in reason
        answer = press_test().json()
        assert (answer["ok"], answer["message"]) == (False, reason)
        assert platform.calls == ["create"]
        platform.may_create.set()
        chat.join(10)
        assert not chat.is_alive()
        assert connection()["cannot_test"] is None

    run_app(while_open)


def test_a_message_without_a_login_does_not_stop_a_later_test(run_app, platform, monkeypatch):
    client = server.STATE.client
    monkeypatch.setattr(server.STATE, "client", None)
    reasons = []

    def on_answer():
        server.STATE.client = client   # without a login the reason would be the login
        reasons.append(connection()["cannot_test"])

    def while_open():
        send_message_to_app(on_answer)
        assert "正在回覆" in reasons[0]   # the message counted until its answer ended
        assert connection()["cannot_test"] is None

    run_app(while_open)


def test_a_message_that_gets_an_error_does_not_stop_a_later_test(run_app, platform, monkeypatch):
    monkeypatch.setattr(server.STATE, "chat_session", None)
    reasons = []

    def broken(*_args):
        reasons.append(connection()["cannot_test"])
        raise RuntimeError("an error of VCStage")

    monkeypatch.setattr(server.STATE.client, "create_session", broken)

    def while_open():
        with pytest.raises(RuntimeError, match="an error of VCStage"):
            send_message_to_app(lambda: None)
        assert "正在回覆" in reasons[0]
        assert connection()["cannot_test"] is None

    run_app(while_open)


def test_a_browser_that_is_gone_before_the_reply_starts_does_not_stop_a_later_test(run_app, platform):
    reasons = []

    def on_answer():
        reasons.append(connection()["cannot_test"])
        raise OSError("the browser is gone")

    def while_open():
        with pytest.raises(ClientDisconnect):
            send_message_to_app(on_answer)
        assert "正在回覆" in reasons[0]
        assert platform.calls == []   # the reply stream did not start
        assert connection()["cannot_test"] is None

    run_app(while_open)


def send_message_to_app(on_answer) -> None:
    """Send a message. on_answer runs before each piece of the answer leaves, and an OSError in it means that the
    browser is gone. TestClient cannot do that, so this calls the app."""
    body = json.dumps({"message": "你好"}).encode()
    scope = {"type": "http", "asgi": {"version": "3.0", "spec_version": "2.4"}, "http_version": "1.1",
             "method": "POST", "scheme": "http", "path": "/api/chat", "raw_path": b"/api/chat", "query_string": b"",
             "root_path": "", "client": ("127.0.0.1", 50000), "server": ("127.0.0.1", 8790),
             "headers": [(b"host", b"127.0.0.1:8790"), (b"content-type", b"application/json"),
                         (b"content-length", str(len(body)).encode())]}

    async def receive():
        return {"type": "http.request", "body": body, "more_body": False}

    async def send(_message):
        on_answer()

    asyncio.run(server.app(scope, receive, send))


@pytest.fixture
def vcstage():
    """The address of VCStage on a real port. TestClient cannot leave in the middle of an answer."""
    web = uvicorn.Server(uvicorn.Config(server.app, host="127.0.0.1", port=0, lifespan="off", log_level="error"))
    thread = threading.Thread(target=web.run, daemon=True)
    thread.start()
    end = time.monotonic() + 10
    while not web.started and time.monotonic() < end:
        time.sleep(0.01)
    yield f"http://127.0.0.1:{web.servers[0].sockets[0].getsockname()[1]}"
    web.should_exit = True
    thread.join(10)


def test_a_browser_that_leaves_in_the_middle_of_a_reply_does_not_stop_a_later_test(run_app, platform, vcstage):
    left, end = threading.Event(), threading.Event()
    long_text = {"author": "root_agent", "partial": True, "content": {"parts": [{"text": "好" * 600}]}}

    def events():   # long texts: the client reads the fake platform in blocks of 512 bytes
        yield long_text
        yield long_text
        left.wait(10)
        for _ in range(3):   # the agent goes on after the browser left, and then it thinks
            time.sleep(0.2)
            yield long_text
        end.wait(20)

    platform.events = events()

    def while_open():
        try:
            with requests.post(vcstage + "/api/chat", json={"message": "你好", "reply_id": "r1"}, stream=True,
                               timeout=10) as answer:
                assert next(answer.iter_lines(chunk_size=1))
                assert "正在回覆" in connection()["cannot_test"]
            gc.disable()   # a garbage collection would hide a reply that nobody closed
            left.set()
            until = time.monotonic() + 5
            while connection()["cannot_test"] and time.monotonic() < until:
                time.sleep(0.05)
            assert connection()["cannot_test"] is None
        finally:
            gc.enable()
            left.set()
            end.set()

    run_app(while_open)


def test_a_second_test_waits_for_the_first_one(run_app, platform):
    platform.events = [USES_LIST, SAYS_DONE]
    platform.may_create.clear()
    first = []

    def while_open():
        thread = threading.Thread(target=lambda: first.append(press_test().json()))
        thread.start()
        assert platform.creating.wait(5)
        assert press_test().json()["error"] == "busy"
        platform.on_question = lambda: call_tool_port(run_app.root)
        platform.may_create.set()
        thread.join(10)
        assert first[0]["state"] == "connected"

    run_app(while_open)


# --- the platform has a problem: a reason, and the student can try again
def test_a_platform_error_gives_the_reason_and_leaves_the_state(run_app, platform):
    def while_open():
        call_tool_port(run_app.root)
        platform.app_gone = True
        answer = press_test().json()
        assert answer["ok"] is False and "平台上找不到現在的 agent" in answer["message"]
        assert connection()["state"] == "connected"   # the test did not tell anything about the tools
        platform.app_gone = False
        platform.events = [{"error": "模型太忙", "error_type": "Busy"}]
        answer = press_test().json()
        assert answer["ok"] is False and answer["message"] == "agent 沒有回答完。請等一下再試一次。"
        platform.events = [USES_LIST, SAYS_DONE]
        platform.on_question = lambda: call_tool_port(run_app.root)
        assert press_test().json()["state"] == "connected"

    run_app(while_open)


@pytest.mark.parametrize("reply", [SILENT, HALF])
def test_a_platform_that_does_not_finish_gives_the_reason(run_app, platform, monkeypatch, reply):
    monkeypatch.setattr(tool_connection, "TEST_SECONDS", 0.6)
    platform.reply = reply

    def while_open():
        answer = press_test().json()
        assert (answer["ok"], answer["error"]) == (False, "time_limit")
        assert "再測" in answer["message"]
        assert platform.closed.wait(5) and platform.deleted.wait(5)
        assert connection()["cannot_test"] is None

    run_app(while_open)


def test_an_old_login_asks_for_a_new_one(run_app, platform):
    platform.login_gone = True

    def while_open():
        answer = press_test().json()
        assert answer["ok"] is False and "登入" in answer["message"]
        assert "登入" in connection()["cannot_test"]

    run_app(while_open)


# --- who can test
def test_the_stage_cannot_test(run_app, platform):
    platform.events = [USES_LIST, SAYS_DONE]

    def while_open():
        assert press_test(Origin="http://127.0.0.1:8790").status_code == 403
        assert platform.calls == []
        assert press_test().status_code == 200
        assert "run" in platform.calls

    run_app(while_open)


def test_the_mock_agent_changes_no_data_in_a_test(run_app, monkeypatch):
    client = mock.MockClient("")
    client.login("a", "b")
    monkeypatch.setenv("MITAC_APP_ID", "12")
    monkeypatch.setattr(mock, "STEP_SECONDS", 0)
    monkeypatch.setattr(mock, "add_note", lambda _text: pytest.fail("the test added a note"))
    monkeypatch.setattr(server.STATE, "client", client)

    def while_open():
        assert_not_connected(press_test().json())   # no VansPod in the mock
        end = time.monotonic() + 5
        while client.sessions and time.monotonic() < end:
            time.sleep(0.02)
        assert client.sessions == {}

    run_app(while_open)


# --- the agent 來源 PEAS: VansPod takes no part, and only a failure is shown (docs/adr/0014)
def use_peas(root):
    (root / "agent-source.json").write_text('{"source": "peas"}', encoding="utf-8")


def on_screen(*answers) -> list[str]:
    """What the student reads in the page after each of these answers."""
    tests = Path(__file__).resolve().parent
    done = subprocess.run(["node", str(tests / "tools_connection_page.js"), str(tests.parent / "shell" / "static")],
                          input=json.dumps(answers), capture_output=True, encoding="utf-8", timeout=30)
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


def test_with_peas_the_page_shows_no_connection_when_the_tools_work(run_app):
    seen = []

    def while_open():
        seen.append(connection())
        use_peas(run_app.root)
        seen.append(connection())
        (run_app.root / "agent-source.json").unlink()
        seen.append(connection())

    run_app(while_open)
    builder, with_peas, builder_again = on_screen(*seen)
    assert with_peas == ""
    assert "還沒接通" in builder and "測試連線" in builder and builder_again == builder


def test_with_peas_the_checks_of_an_older_test_go_away(run_app, platform):
    platform.events = [SAYS_DONE]
    seen = []

    def while_open():
        seen.append(press_test().json())
        use_peas(run_app.root)
        seen.append(connection())

    run_app(while_open)
    failed, with_peas = on_screen(*seen)
    assert "VansPod" in failed and with_peas == ""


def test_with_peas_the_page_says_why_the_tools_do_not_work_and_how_to_repair_it(run_app):
    use_peas(run_app.root)
    first = tool_port.start(run_app.root)
    seen = []
    try:
        run_app(lambda: seen.append(connection()))
        (run_app.root / "agent-source.json").unlink()
        run_app(lambda: seen.append(connection()))
    finally:
        first.stop()
    with_peas, builder = on_screen(*seen)
    assert "沒有啟動" in with_peas and "由先開的 VCStage 提供" in with_peas and "uv run app" in with_peas
    assert "VansPod" not in with_peas and "Agent Builder" not in with_peas and "測試連線" not in with_peas
    assert "由先開的 VCStage 提供" in builder and "uv run app" not in builder   # as before
