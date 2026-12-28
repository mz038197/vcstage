"""A 網頁提問 with 圖片 to an agent of Agent Builder (docs/adr/0008): what the platform gets, what VCStage refuses, and that
the 圖片 go away with the 臨時 Session, or after a later login. The platform is a real local socket, and the images are made in test_chat_images.py."""

import base64
import json
import threading
import time

import pytest
from clients import another_computer, this_computer
from fake_platform import HALF, SILENT
from test_chat_images import PNG, WEBP, image
from test_delete_chat_images import refuse
from test_page_question_stop import ask, error, page, platform  # noqa: F401 (fixtures)

from shell import chat_images, mitac, mock, page_question, page_question_cleanup, server


def names(platform):  # noqa: F811
    """The name of each image that the platform got, also after its delete."""
    return [part["text"].split('"')[1] for events in platform.histories.values() for event in events
            for part in event["content"]["parts"][1:] if "text" in part]


def all_is_gone(platform):  # noqa: F811
    return platform.deleted.wait(5) and platform.sessions == set() and not any(platform.artifacts.values())


# --- what the platform gets


def test_the_agent_gets_the_question_and_then_each_image(platform):  # noqa: F811
    response = ask(question="哪裡錯了？", images=[image(), image(PNG, "image/png"), image(WEBP, "image/webp")])
    assert (response.status_code, response.json()) == (200, {"answer": "配司康", "agent": None})
    assert platform.messages == [{"role": "user", "parts": [
        {"text": "哪裡錯了？"}, {"inline_data": image()}, {"inline_data": image(PNG, "image/png")},
        {"inline_data": image(WEBP, "image/webp")}]}]


@pytest.mark.parametrize("more", [{}, {"images": None}, {"images": []}], ids=str)
def test_a_question_with_no_image_is_the_same_as_before(platform, more):  # noqa: F811
    assert ask(**more).status_code == 200
    assert platform.messages == [{"role": "user", "parts": [{"text": "推薦一個點心"}]}]
    assert platform.deleted.wait(5)
    assert platform.calls == ["create", "run", "delete"] and platform.reads == []   # it does not read the events


@pytest.mark.parametrize("question", ["", " \n　"])
def test_images_with_no_question_get_the_usual_text(platform, question):  # noqa: F811
    assert ask(question=question, images=[image()]).status_code == 200
    assert platform.messages[0]["parts"] == [{"text": "請看這張圖片。"}, {"inline_data": image()}]


def test_no_question_and_no_image_is_an_empty_question(platform):  # noqa: F811
    assert error(ask(question=" ", images=[])) == (400, "empty_question", "問題是空白的。")
    assert platform.calls == []


# --- what VCStage refuses


@pytest.mark.parametrize("images, why", [
    ([image()] * 4, "一則訊息最多 3 張圖片。請拿掉幾張，再送一次。"),
    ([image(), image(b"GIF89a", "image/gif")], "這種圖片不能用。請另存成 JPG，再選一次。"),
    ([image(), image(b"not a jpeg")], "打不開這張圖片。請換一張，再試一次。"),
    ([{"mime_type": "image/jpeg", "data": "?"}], "打不開這張圖片。請換一張，再試一次。"),
    ("a text", "打不開這張圖片。請換一張，再試一次。"),
], ids=["four", "kind", "broken", "no base64", "no list"])
def test_when_one_image_is_not_usable_nothing_goes(platform, images, why):  # noqa: F811
    assert error(ask(images=images)) == (400, "bad_images", why)
    assert platform.calls == []
    assert ask(images=[image()] * 3).status_code == 200


def test_an_image_that_is_too_large_is_refused(platform, monkeypatch):  # noqa: F811
    monkeypatch.setattr(chat_images, "LARGEST", 100)
    fits = b"\xff\xd8\xff".ljust(100, b"x")
    assert error(ask(images=[image(fits + b"x")])) == (400, "bad_images", chat_images.TOO_LARGE)
    assert platform.calls == []
    assert ask(images=[image(fits)]).status_code == 200


def test_another_computer_cannot_ask_with_an_image(platform):  # noqa: F811
    body = {"question": "看", "images": [image()]}
    response = another_computer().post("/api/agent/ask", json=body)
    assert (response.status_code, response.json()["code"]) == (403, "not_this_computer")
    assert platform.calls == []
    assert this_computer().post("/api/agent/ask", json=body).status_code == 200


# --- the model possibly refused the images (VC-718). The rules are the ones of the chat, in test_refused_images.py


REFUSED = (502, "images_refused", "agent 沒有回答。這個模型可能看不懂圖片。請問老師。它可能已經做了一部分。")
USUAL = (502, "agent_error", "agent 沒有回答完。請等一下再試一次。它可能已經做了一部分。")
TOOL_CALL = {"author": "a", "content": {"parts": [{"functionCall": {"name": "search", "args": {}}}]}}


def fails(platform, error_type, *before):  # noqa: F811
    """The answer ends with this error of the agent."""
    platform.events = [*before, {"error": "words of the platform", "error_type": error_type}]


@pytest.mark.parametrize("status", [200, 503], ids=["in_the_stream", "as_the_documents_say"])
def test_a_model_that_refuses_the_image_gives_a_text_for_the_student(platform, status):  # noqa: F811
    platform.refuses_image, platform.refusal_status = lambda one: True, status
    response = ask(images=[image()])
    assert error(response) == REFUSED and set(response.json()) == {"error", "code"}
    assert all_is_gone(platform)
    [name] = names(platform)
    assert platform.calls == ["create", "run", f"delete {name}", "delete"]   # it does not ask again


@pytest.mark.parametrize("error_type, expected", [
    ("NotFoundError", REFUSED), ("SomethingNew", REFUSED), ("RateLimitError", USUAL), ("ContextWindowExceededError", USUAL),
    ("InternalServerError", USUAL),
    ("MCPConnectionError", (502, "agent_error", "它的工具現在不能用。請看「連線設定」第 3 步的授權。它可能已經做了一部分。"))])
def test_only_an_error_with_no_known_cause_can_be_the_images(platform, error_type, expected):  # noqa: F811
    fails(platform, error_type)
    assert error(ask(images=[image()])) == expected


@pytest.mark.parametrize("status, code", [(401, "not_logged_in"), (403, "agent_no_access"), (404, "agent_not_found"),
                                          (429, "too_many"), (500, "agent_error")])
def test_an_error_of_the_platform_keeps_its_code_with_images(platform, status, code):  # noqa: F811
    platform.failures = {"run": (status, {"detail": "no"})}
    response = ask(images=[image()])
    assert response.json()["code"] == code and "圖片" not in response.json()["error"]


def test_a_question_with_no_image_never_blames_the_images(platform):  # noqa: F811
    fails(platform, "BadRequestError")
    assert error(ask()) == USUAL


@pytest.mark.parametrize("before", [{"author": "a", "content": {"parts": [{"text": "我看到"}]}}, TOOL_CALL], ids=["text", "tool"])
def test_after_text_or_a_tool_it_is_not_the_images(platform, before):  # noqa: F811
    fails(platform, "BadRequestError", before)
    assert error(ask(images=[image()])) == USUAL


def test_a_tool_that_nobody_sees_counts_too(platform, monkeypatch):  # noqa: F811
    lines = ["event: hide", "data: " + json.dumps(TOOL_CALL), "",
             "data: " + json.dumps({"error": "x", "error_type": "BadRequestError"}), ""]
    real = mitac.reply_items
    monkeypatch.setattr(mitac, "reply_items", lambda _lines, *more: real(iter(lines), *more))
    assert error(ask(images=[image()])) == USUAL


def test_thoughts_are_no_answer(platform):  # noqa: F811
    fails(platform, "BadRequestError", {"author": "a", "content": {"parts": [{"text": "嗯", "thought": True}]}})
    assert error(ask(images=[image()])) == REFUSED


# --- the images go away, and then the Session


def test_the_images_go_first_and_then_the_session(platform):  # noqa: F811
    ask(images=[image(), image()])
    assert all_is_gone(platform)
    sent = names(platform)
    assert len(set(sent)) == 2
    assert platform.calls == ["create", "run", *(f"delete {name}" for name in sent), "delete"]


def test_the_answer_does_not_wait_for_the_images(platform):  # noqa: F811
    may_delete = threading.Event()
    platform.refuse = lambda method, path, body: may_delete.wait(5) and None if "/artifacts/" in path else None
    assert ask(images=[image()]).json()["answer"] == "配司康"
    assert not platform.deleted.is_set()
    may_delete.set()
    assert all_is_gone(platform)


def test_the_images_also_go_after_a_failed_question(platform):  # noqa: F811
    platform.refuses_image = lambda one: True
    assert ask(images=[image()]).status_code == 502
    assert all_is_gone(platform) and len(names(platform)) == 1


def test_the_images_also_go_at_the_time_limit(platform, monkeypatch):  # noqa: F811
    monkeypatch.setattr(page_question, "TIME_LIMIT", 1.0)
    platform.reply = SILENT
    assert error(ask(images=[image()]))[:2] == (504, "time_limit")
    assert all_is_gone(platform) and len(names(platform)) == 1


def test_the_images_also_go_when_the_page_leaves(platform, page):  # noqa: F811
    platform.reply = HALF
    browser = page(images=[image()])
    assert platform.asked.wait(5)
    browser.close()
    assert all_is_gone(platform) and len(names(platform)) == 1


def test_a_question_that_stops_before_it_was_sent_has_no_image_to_delete(platform, monkeypatch):  # noqa: F811
    monkeypatch.setattr(page_question, "TIME_LIMIT", 0.5)
    platform.may_create.clear()
    assert error(ask(images=[image()]))[1] == "time_limit"
    platform.may_create.set()
    assert platform.deleted.wait(5)
    assert platform.calls == ["create", "delete"] and platform.reads == []


# --- an image that can still be on the platform keeps its Session, until the cleanup after a later login (docs/adr/0022)


ARTIFACT, EVENTS = ("DELETE", "/artifacts/"), ("GET", "/events")


def wait_for(calls, count):
    deadline = time.monotonic() + 5
    while len(calls) < count and time.monotonic() < deadline:
        time.sleep(0.01)
    assert len(calls) == count


def leave_an_image(platform, call=ARTIFACT):  # noqa: F811
    """Ask with an image while this call fails, so the image and its Session stay. It gives the id of the Session."""
    tries = refuse(platform, *call, times=99)
    response = ask(images=[image()])
    assert (response.status_code, response.json()) == (200, {"answer": "配司康", "agent": None})
    wait_for(tries, 2)   # VCStage tries two times
    assert not platform.deleted.wait(0.3)
    [left] = platform.sessions
    return left


@pytest.mark.parametrize("call", [ARTIFACT, EVENTS], ids=["delete", "events"])
def test_the_session_stays_when_an_image_can_still_be_there(platform, call):  # noqa: F811
    left = leave_an_image(platform, call)
    assert "delete" not in platform.calls
    assert len(platform.artifacts[left]) == 1
    platform.chats[74] = [{"id": left, "lastUpdateTime": time.time()}, {"id": "stage-1", "lastUpdateTime": 1}]
    assert [one["id"] for one in this_computer().get("/api/sessions").json()["sessions"]] == ["stage-1"]


@pytest.fixture
def login_again(platform, monkeypatch):  # noqa: F811
    """Call it to log in when this Session is on the platform, with its last update this many minutes ago. It waits
    for the cleanup."""
    client = platform.client()
    monkeypatch.setattr(client, "login", lambda email, password: None)
    monkeypatch.setattr(server, "make_client", lambda base_url: client)
    for name in ("BASE_URL", "EMAIL"):   # the login writes them
        monkeypatch.setenv(f"MITAC_{name}", "")

    def log_in(session_id, minutes=11):
        platform.calls.clear()
        platform.chats[74] = [{"id": session_id, "lastUpdateTime": time.time() - minutes * 60}]
        response = this_computer().post("/api/login", json={
            "base_url": "http://platform.test", "email": "student@example.com", "password": "x"})
        assert (response.status_code, response.json()) == (200, {"ok": True})
        for thread in threading.enumerate():
            if thread.name == page_question_cleanup.THREAD_NAME:
                thread.join(5)
                assert not thread.is_alive()
        assert this_computer().get("/api/status").json()["logged_in"] is True

    return log_in


def test_a_later_login_deletes_the_image_and_then_the_session(platform, login_again):  # noqa: F811
    left = leave_an_image(platform)
    [name] = names(platform)
    platform.refuse = lambda method, path, body: None
    login_again(left)
    assert platform.calls == [f"delete {name}", "delete"]
    assert all_is_gone(platform)


@pytest.mark.parametrize("call", [ARTIFACT, EVENTS], ids=["delete", "events"])
def test_the_session_stays_until_a_login_that_can_delete_the_image(platform, login_again, call):  # noqa: F811
    left = leave_an_image(platform, call)
    login_again(left)
    assert platform.sessions == {left} and len(platform.artifacts[left]) == 1
    platform.refuse = lambda method, path, body: None
    login_again(left)
    assert all_is_gone(platform)


def test_the_cleanup_leaves_the_image_of_a_new_session(platform, login_again):  # noqa: F811
    left = leave_an_image(platform)
    platform.refuse = lambda method, path, body: None
    login_again(left, minutes=9)
    assert platform.calls == [] and platform.sessions == {left} and len(platform.artifacts[left]) == 1


def test_the_cleanup_deletes_an_old_session_with_no_image(platform, login_again):  # noqa: F811
    tries = refuse(platform, "DELETE", "/sessions/", times=99)
    assert ask().status_code == 200
    wait_for(tries, 1)
    [left] = platform.sessions
    platform.refuse = lambda method, path, body: None
    login_again(left)
    assert platform.calls == ["delete"] and platform.sessions == set()


# --- 模擬模式


def test_the_mock_client_takes_images(monkeypatch):
    monkeypatch.setattr(mock, "STEP_SECONDS", 0)
    monkeypatch.setattr(mock, "add_note", lambda text: None)
    client = mock.MockClient("")
    client.login("a@example.com", "x")
    monkeypatch.setattr(server.STATE, "client", client)
    kept, done, delete = [], threading.Event(), client.delete_session

    def delete_session(space_id, app_id, session_id):
        kept.extend(client.sessions[session_id]["events"])
        delete(space_id, app_id, session_id)
        done.set()

    monkeypatch.setattr(client, "delete_session", delete_session)
    assert ask(question="", images=[image()]).json()["answer"] == mock.CANNED_REPLY
    assert done.wait(5)
    text, _, picture = kept[0]["content"]["parts"]
    assert text == {"text": "請看這張圖片。"}
    assert base64.b64decode(picture["inlineData"]["data"]) == base64.b64decode(image()["data"])
    assert client.sessions == {}
