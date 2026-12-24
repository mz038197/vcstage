"""POST /api/agent/ask: one 網頁提問 to the Remote Agent (docs/adr/0008, docs/design/page-question.md)."""

import json
import threading

import pytest
import requests
from clients import another_computer, this_computer

from shell import mitac, mock, server
from shell.mitac import AuthError, MitacError, NetworkError, ReplyStream, TooManyError


class FakeClient:
    """A login on the platform. It keeps the Sessions, the questions and the name of each call."""

    def __init__(self):
        self.token, self.calls, self.asked, self.sessions = "token", [], [], {"stage-1": "我的對話"}
        self.reply = [{"activity": "thinking"}, {"delta": "配"}, {"delta": "司康"}]   # an exception here is raised
        self.create_error = None
        self.delete_error = None
        self.deleted = threading.Event()         # set after each delete call
        self.may_answer = threading.Event()      # clear it to hold the answer
        self.may_delete = threading.Event()      # clear it to hold the delete call
        self.reading = threading.Event()         # set when the reply starts
        self.may_answer.set()
        self.may_delete.set()

    def create_session(self, space_id, app_id, name, session_id=None):
        self.calls.append("create")
        if self.create_error:
            raise self.create_error
        session_id = session_id or "stage-2"
        self.sessions[session_id] = name
        return session_id

    def run_sse(self, space_id, app_id, session_id, text, after_stop=False):
        self.calls.append("run")
        self.asked.append((space_id, app_id, session_id, text))
        return ReplyStream(self._items())

    def _items(self):
        self.reading.set()
        self.may_answer.wait(5)
        for item in self.reply:
            if isinstance(item, Exception):
                raise item
            yield item

    def delete_session(self, space_id, app_id, session_id):
        self.may_delete.wait(5)
        if self.delete_error is None:
            self.sessions.pop(session_id, None)
        self.deleted.set()
        if self.delete_error:
            raise self.delete_error

    def list_sessions(self, space_id, app_id):
        return [{"id": sid, "name": name, "updated": 1} for sid, name in self.sessions.items()]


@pytest.fixture(autouse=True)
def platform(tmp_path, monkeypatch):
    """A student who is logged in, chose App 74 and has the Session stage-1 open."""
    monkeypatch.setattr(server, "ENV_FILE", tmp_path / ".env")
    monkeypatch.setattr(server, "AGENTS_FILE", tmp_path / "agents.json")   # no agent 名單
    monkeypatch.setenv("MITAC_SPACE_ID", "2")
    monkeypatch.setenv("MITAC_APP_ID", "74")
    fake = FakeClient()
    monkeypatch.setattr(server.STATE, "client", fake)
    monkeypatch.setattr(server.STATE, "chat_session", "stage-1")
    return fake


def ask(question="推薦一個點心", browser=None, **body):
    return (browser or this_computer()).post("/api/agent/ask", json={"question": question, **body})


def error(response):
    return response.status_code, response.json()["code"], response.json()["error"]


def test_a_question_gets_the_text_of_the_answer():
    response = ask()
    assert (response.status_code, response.json()) == (200, {"answer": "配司康", "agent": None})


def test_the_question_goes_to_the_chosen_app_in_a_session_of_its_own(platform):
    ask("今天吃什麼？")
    (space_id, app_id, session_id, text), = platform.asked
    assert (space_id, app_id, text) == (2, 74, "今天吃什麼？")
    assert session_id.startswith("page-")


def test_each_question_gets_a_new_session(platform):
    ask()
    ask()
    assert platform.asked[0][2] != platform.asked[1][2]


# --- the Session goes away


def test_the_session_is_deleted_after_the_answer(platform):
    ask()
    assert platform.deleted.wait(5)
    assert platform.sessions == {"stage-1": "我的對話"}


def test_the_answer_does_not_wait_for_the_delete(platform):
    platform.may_delete.clear()
    assert ask().json()["answer"] == "配司康"
    assert not platform.deleted.is_set()
    platform.may_delete.set()


def test_a_failed_delete_still_gives_the_answer(platform):
    platform.delete_error = NetworkError("連不到伺服器")
    assert ask().json()["answer"] == "配司康"
    assert platform.deleted.wait(5)


def test_the_session_is_also_deleted_after_a_failed_question(platform):
    platform.reply = [MitacError("Agent 回報錯誤")]
    assert ask().status_code == 502
    assert platform.deleted.wait(5)
    assert platform.sessions == {"stage-1": "我的對話"}


def test_the_page_session_is_never_in_the_session_list(platform):
    platform.delete_error = NetworkError("連不到伺服器")   # so the Session stays on the platform
    ask()
    assert platform.deleted.wait(5) and len(platform.sessions) == 2
    data = this_computer().get("/api/sessions").json()
    assert ([s["id"] for s in data["sessions"]], data["current"]) == (["stage-1"], "stage-1")


# --- one question at a time


@pytest.fixture
def waiting_question(platform):
    """A question that still waits for its answer. Call it to let the answer come and to get the response."""
    platform.may_answer.clear()
    responses = []
    thread = threading.Thread(target=lambda: responses.append(ask("第一個")))
    thread.start()
    assert platform.reading.wait(5)

    def finish():
        platform.may_answer.set()
        thread.join(5)
        return responses[0]

    yield finish
    finish()


def test_a_second_question_is_busy_and_does_not_reach_the_platform(platform, waiting_question):
    calls = list(platform.calls)
    assert error(ask("第二個")) == (409, "busy", "上一個問題還在想，請等一下。")
    assert platform.calls == calls
    assert waiting_question().json()["answer"] == "配司康"
    assert ask("第三個").status_code == 200


def test_a_failed_question_is_not_busy_for_the_next_one(platform):
    platform.create_error = NetworkError("連不到伺服器")
    assert ask().status_code == 502
    platform.create_error = None
    platform.reply = [MitacError("Agent 回報錯誤")]
    assert ask().status_code == 502
    platform.reply = [{"delta": "好了"}]
    assert ask().json()["answer"] == "好了"


def test_the_session_list_and_the_chat_stay_the_same_during_a_question(platform, waiting_question):
    data = this_computer().get("/api/sessions").json()
    assert ([s["id"] for s in data["sessions"]], data["current"]) == (["stage-1"], "stage-1")


def test_the_page_can_ask_while_the_chat_replies(platform):
    platform.may_answer.clear()
    chat = threading.Thread(target=lambda: this_computer().post("/api/chat", json={"message": "寫長文",
                                                                                "reply_id": "r1"}))
    chat.start()
    assert platform.reading.wait(5)
    threading.Timer(0.3, platform.may_answer.set).start()
    assert ask().json()["answer"] == "配司康"
    chat.join(5)
    assert [session_id for _, _, session_id, _ in platform.asked][0] == "stage-1"
    assert platform.asked[1][2].startswith("page-")


# --- each refusal before the platform. The similar question that passes is ask() above.


def test_another_computer_cannot_ask(platform):
    response = ask(browser=another_computer())
    assert (response.status_code, response.json()["code"]) == (403, "not_this_computer")
    assert platform.calls == []
    assert ask(browser=this_computer()).status_code == 200


@pytest.mark.parametrize("question", ["", "  \n　"])
def test_an_empty_question_is_refused(platform, question):
    assert error(ask(question)) == (400, "empty_question", "問題是空白的。")
    assert platform.calls == []
    assert ask(" 嗨 ").status_code == 200


def test_a_question_without_a_login_is_refused(platform, monkeypatch):
    monkeypatch.setattr(server.STATE, "client", None)
    assert error(ask()) == (401, "not_logged_in", "尚未登入，請打開右邊的「連線設定」登入。")
    monkeypatch.setattr(server.STATE, "client", platform)
    assert ask().status_code == 200


NO_LIST = (400, "no_list", "現在問不到 agent。請看右邊的說明。")


def test_a_question_without_a_chosen_app_is_refused(platform, monkeypatch):
    monkeypatch.setenv("MITAC_APP_ID", "")
    assert error(ask()) == NO_LIST
    assert platform.calls == []


def test_a_name_without_an_agent_list_is_refused(platform):
    assert error(ask(agent="海盜店長")) == NO_LIST
    assert error(ask(agent=""))[:2] == (400, "no_list")
    assert platform.calls == []
    assert ask(agent=None).status_code == 200


# --- the platform fails


PART_DONE = "它可能已經做了一部分"


@pytest.mark.parametrize("failure, code", [(NetworkError("串流中斷：Timeout"), "network"),
                                           (MitacError("Agent 回報錯誤：x"), "agent_error")])
def test_a_failure_after_the_question_was_sent_says_that_a_part_may_be_done(platform, failure, code):
    platform.reply = [{"delta": "一半"}, failure]
    assert error(ask()) == (502, code, f"{failure}。{PART_DONE}。")
    assert platform.calls == ["create", "run"]   # no automatic retry


@pytest.mark.parametrize("failure, code", [(NetworkError("連不到伺服器"), "network"),
                                           (MitacError("伺服器回傳錯誤 500"), "agent_error")])
def test_a_failure_before_the_question_was_sent_does_not_say_so(platform, failure, code):
    platform.create_error = failure
    assert error(ask()) == (502, code, str(failure))
    assert platform.calls == ["create"]


@pytest.mark.parametrize("seconds, text", [(None, "現在很多人在用，請過一下再試。"),
                                           (30, "現在很多人在用，請過 30 秒再試。")])
@pytest.mark.parametrize("step", ["create", "run"])
def test_a_platform_with_too_many_users(platform, step, seconds, text):
    failure = TooManyError("伺服器回傳錯誤 429", seconds)
    if step == "create":
        platform.create_error = failure
    else:
        platform.reply = [failure]
    assert error(ask()) == (429, "too_many", text)


def test_an_expired_login_is_forgotten(platform):
    platform.create_error = AuthError("登入已失效，請重新登入。")
    assert error(ask())[:2] == (401, "not_logged_in")
    assert server.STATE.client is None and server.STATE.chat_session is None


def test_an_expired_login_does_not_end_a_newer_login(platform, waiting_question):
    platform.reply = [AuthError("登入已失效，請重新登入。")]
    server.STATE.client = newer = FakeClient()
    assert waiting_question().json()["code"] == "not_logged_in"
    assert server.STATE.client is newer


def test_an_agent_that_waits_for_a_confirmation_is_refused(platform):
    platform.reply = [{"activity": "tool", "tool": "adk_request_confirmation"}, {"delta": "等你確認"}]
    assert error(ask()) == (502, "needs_confirmation",
                            "agent 要先得到確認才能繼續，網頁做不到。請換一個 agent，或問老師。")


def test_an_agent_that_uses_another_tool_can_answer(platform):
    platform.reply = [{"activity": "tool", "tool": "run_db"}, {"delta": "記好了"}]
    assert ask().json()["answer"] == "記好了"


@pytest.mark.parametrize("reply", [[], [{"activity": "thinking"}], [{"delta": " \n"}]])
def test_an_answer_without_text_is_an_error(platform, reply):
    platform.reply = reply
    assert error(ask()) == (502, "empty_answer", "agent 沒有回覆文字。")


# --- the real platform client, with a fake HTTP library


class FakeResponse:
    def __init__(self, status_code=200, data=None, headers=None, lines=()):
        self.status_code, self.headers, self.lines, self.content = status_code, headers or {}, lines, b""
        self.json = lambda: data

    def iter_lines(self, decode_unicode=False):
        yield from self.lines

    def close(self):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        pass


NOT_JSON = "<html>"


@pytest.fixture
def http(monkeypatch):
    """Log in with the real client. http.requests has (method, URL, JSON body). http.reply is the run_sse response."""
    class Http:
        def __init__(self):
            self.requests, self.deleted = [], threading.Event()
            self.created = self.apps = None   # another body of the create call, and of the App list
            self.may_delete = threading.Event()   # clear it to hold the delete call
            self.may_delete.set()
            self.reply = FakeResponse(
                lines=['data: {"author": "a", "content": {"parts": [{"text": "你好"}]}}', ""])

    http = Http()

    def request(method, url, json=None, **kw):
        http.requests.append((method, url, json))
        if method == "DELETE":
            http.may_delete.wait(5)
            http.deleted.set()
            return FakeResponse(204)
        body = http.apps if method == "GET" else http.created or {"id": json["session_id"]}
        response = FakeResponse(data=body)
        if body == NOT_JSON:
            def not_json():
                raise requests.JSONDecodeError("Expecting value", "<html>", 0)
            response.json = not_json
        return response

    monkeypatch.setattr(mitac.requests, "request", request)
    monkeypatch.setattr(mitac.requests.Session, "post", lambda _http, url, **kw: http.reply)
    client = mitac.MitacClient("http://platform.test")
    client.token, client.user_id = "token", "7"
    monkeypatch.setattr(server.STATE, "client", client)
    return http


def test_the_platform_makes_and_deletes_a_session_with_a_page_id(http):
    assert ask().json()["answer"] == "你好"
    assert http.deleted.wait(5)
    (_, _, created), (method, url, _) = http.requests
    assert created["session_id"].startswith("page-") and created["session_name"] == "網頁提問"
    assert (method, url.rsplit("/", 1)[1]) == ("DELETE", created["session_id"])


@pytest.mark.parametrize("body", [NOT_JSON, ["x"], {"session": "x"}, {"id": None}, {"id": 5}], ids=str)
def test_a_session_answer_that_cannot_be_read_is_an_error_and_leaves_no_session(http, body):
    http.created = body
    assert error(ask()) == (502, "agent_error", "平台回傳的 Session 格式不對。")
    assert http.deleted.wait(5)
    (_, _, created), (method, url, _) = http.requests
    assert (method, url.rsplit("/", 1)[1]) == ("DELETE", created["session_id"])


def test_the_student_does_not_wait_for_that_delete(http):
    http.created = NOT_JSON
    http.may_delete.clear()
    assert error(ask())[1] == "agent_error" and not http.deleted.is_set()
    http.may_delete.set()
    assert http.deleted.wait(5)


BAD_APPS = [NOT_JSON, ["x"], {"detail": "x"}, {"apps": None}, {"apps": ["x"]}, {"apps": [{"name": "x"}]},
            {"apps": [{"id": 76}]}]


@pytest.mark.parametrize("body", BAD_APPS, ids=str)
def test_an_app_list_that_cannot_be_read_does_not_change_the_answer(http, body):
    server.AGENTS_FILE.write_text(json.dumps({"space_id": 2, "default": "海盜店長", "agents": [
        {"name": "海盜店長", "purpose": "", "app_id": 76, "app_name": "pirate_shop"}]}), encoding="utf-8")
    http.apps, http.reply = body, FakeResponse(404)
    assert error(ask(agent="海盜店長")) == (404, "agent_not_found", "現在問不到「海盜店長」。請看右邊的說明。")


@pytest.mark.parametrize("headers, text", [({"Retry-After": "12"}, "現在很多人在用，請過 12 秒再試。"),
                                           ({}, "現在很多人在用，請過一下再試。"),
                                           ({"Retry-After": "Mon, 21 Dec 2026 08:00:00 GMT"},
                                            "現在很多人在用，請過一下再試。")])
def test_the_wait_time_comes_from_the_platform(http, headers, text):
    http.reply = FakeResponse(429, headers=headers)
    assert error(ask()) == (429, "too_many", text)


# --- 模擬模式


def test_the_mock_client_answers_and_deletes_the_session(monkeypatch):
    monkeypatch.setattr(mock, "STEP_SECONDS", 0)
    monkeypatch.setattr(mock, "add_note", lambda text: None)
    client = mock.MockClient("")
    client.login("a@example.com", "x")
    monkeypatch.setattr(server.STATE, "client", client)
    deleted, real_delete = [], client.delete_session
    done = threading.Event()

    def delete_session(space_id, app_id, session_id):
        real_delete(space_id, app_id, session_id)
        deleted.append(session_id)
        done.set()

    monkeypatch.setattr(client, "delete_session", delete_session)
    assert ask().json()["answer"] == mock.CANNED_REPLY
    assert done.wait(5) and deleted[0].startswith("page-")
    assert client.list_sessions(2, 74) == []
