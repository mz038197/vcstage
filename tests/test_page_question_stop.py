"""When a 網頁提問 stops before its answer: after 3 minutes, or when the page goes away (docs/adr/0008,
docs/design/page-question.md, 3.2). VCStage, the platform and the page all use real local sockets here.
"""

import http.client
import json
import threading
import time

import pytest
import uvicorn
from clients import this_computer
from fake_platform import COMPLETE, HALF, SILENT, FakePlatform

from shell import page_question, server

TIME_LIMIT_TEXT = "agent 超過 3 分鐘沒有回答完。它可能已經做了一部分，請先看看結果，再決定要不要再問。"


@pytest.fixture(autouse=True)
def platform(tmp_path, monkeypatch):
    """A student who is logged in to the platform and chose App 74."""
    monkeypatch.setattr(server, "ENV_FILE", tmp_path / ".env")
    monkeypatch.setattr(server, "AGENTS_FILE", tmp_path / "agents.json")   # no agent 名單
    monkeypatch.setenv("MITAC_SPACE_ID", "2")
    monkeypatch.setenv("MITAC_APP_ID", "74")
    fake = FakePlatform()
    monkeypatch.setattr(server.STATE, "client", fake.client())
    yield fake
    end = time.monotonic() + 5
    while time.monotonic() < end:
        left = [thread for thread in threading.enumerate()
                if thread.is_alive() and getattr(getattr(thread, "_target", None), "__name__", "") == "_run"]
        if not left:
            break
        left[0].join(0.05)
    fake.stop()


@pytest.fixture
def page():
    """Call page() to send a question from a browser. Close what it returns to leave the page."""
    vcstage = uvicorn.Server(uvicorn.Config(server.app, host="127.0.0.1", port=0, lifespan="off",
                                            log_level="warning"))
    thread = threading.Thread(target=vcstage.run, daemon=True)
    thread.start()
    deadline = time.monotonic() + 5
    while not vcstage.started and time.monotonic() < deadline:
        time.sleep(0.01)
    port = vcstage.servers[0].sockets[0].getsockname()[1]
    browsers = []

    def send_question(**body):
        browser = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
        browsers.append(browser)
        browser.request("POST", "/api/agent/ask", json.dumps({"question": "推薦一個點心", **body}),
                        {"Content-Type": "application/json"})
        return browser

    yield send_question
    for browser in browsers:
        browser.close()
    vcstage.should_exit = True
    thread.join(5)


def ask(**body):
    return this_computer().post("/api/agent/ask", json={"question": "推薦一個點心", **body})


def error(response):
    return response.status_code, response.json()["code"], response.json()["error"]


def within_a_second(started, *events):
    return all(event.wait(max(0, started + 1 - time.monotonic())) for event in events)


def a_new_question_gets_its_answer(platform):
    platform.reply, platform.reply_after = COMPLETE, 0
    response = ask()
    return (response.status_code, response.json()["answer"]) == (200, "配司康")


# --- the page goes away


@pytest.mark.parametrize("reply", [HALF, SILENT])
def test_a_page_that_leaves_stops_its_question_within_a_second(platform, page, reply):
    platform.reply = reply
    browser = page()
    assert platform.asked.wait(5)
    time.sleep(0.3)
    assert not platform.closed.is_set() and ask().json()["code"] == "busy"   # the page still waits

    started = time.monotonic()
    browser.close()

    assert within_a_second(started, platform.closed, platform.deleted)
    assert platform.sessions == set()
    assert a_new_question_gets_its_answer(platform)
    assert time.monotonic() - started < 1


def test_a_page_that_stays_gets_the_answer_of_a_slow_agent(platform, page):
    platform.reply_after = 0.7
    response = page().getresponse()
    assert (response.status, json.load(response)["answer"]) == (200, "配司康")


def test_a_page_that_leaves_while_the_session_is_made_sends_no_question(platform, page):
    platform.may_create.clear()
    browser = page()
    assert platform.creating.wait(5)
    browser.close()
    time.sleep(0.5)   # VCStage sees that the page left

    platform.may_create.set()

    assert platform.deleted.wait(1)
    assert platform.calls == ["create", "delete"]
    assert platform.sessions == set()
    assert a_new_question_gets_its_answer(platform)


# --- the time limit


@pytest.mark.parametrize("reply", [HALF, SILENT])
def test_a_question_over_the_time_limit_stops(platform, monkeypatch, reply):
    monkeypatch.setattr(page_question, "TIME_LIMIT", 1.0)
    platform.reply = reply
    started = time.monotonic()

    assert error(ask()) == (504, "time_limit", TIME_LIMIT_TEXT)

    assert 1 <= time.monotonic() - started < 2
    assert within_a_second(started + 1, platform.closed, platform.deleted)
    assert platform.sessions == set()
    assert a_new_question_gets_its_answer(platform)


def test_a_slow_question_under_the_time_limit_gets_its_answer(platform, monkeypatch):
    monkeypatch.setattr(page_question, "TIME_LIMIT", 3.0)
    platform.reply_after = 0.7
    assert ask().json()["answer"] == "配司康"


def test_the_time_to_make_the_session_counts(platform, monkeypatch):
    monkeypatch.setattr(page_question, "TIME_LIMIT", 1.0)
    platform.may_create.clear()

    assert error(ask())[:2] == (504, "time_limit")
    platform.may_create.set()

    assert platform.deleted.wait(1)
    assert platform.calls == ["create", "delete"]
    assert platform.sessions == set()


# --- an agent that is not found: VCStage asks the platform what is wrong with it


@pytest.fixture
def agent_list(platform):
    """Two agents. The App of 海盜店長 is deleted. The platform holds its App list."""
    server.AGENTS_FILE.write_text(json.dumps({"space_id": 2, "default": "出題老師", "agents": [
        {"name": "海盜店長", "purpose": "", "app_id": 76, "app_name": "pirate_shop"},
        {"name": "出題老師", "purpose": "", "app_id": 81, "app_name": "quiz_teacher"}]}), encoding="utf-8")
    platform.app_gone = True
    platform.may_list.clear()


def test_the_time_to_read_the_app_list_counts(platform, agent_list, page, monkeypatch):
    monkeypatch.setattr(page_question, "TIME_LIMIT", 1.0)
    started = time.monotonic()
    response = page(agent="海盜店長").getresponse()   # not ask(): its event loop would wait for the App list at the end
    assert (response.status, json.load(response)["code"]) == (504, "time_limit")
    assert time.monotonic() - started < 2
    assert platform.listing.is_set()

    platform.may_list.set()
    assert error(ask(agent="海盜店長")) == (404, "agent_not_found", "現在問不到「海盜店長」。請看右邊的說明。")


def test_a_page_that_leaves_during_the_app_list_does_not_keep_the_place(platform, agent_list, page):
    browser = page(agent="海盜店長")
    assert platform.listing.wait(5)
    browser.close()
    platform.app_gone = False
    assert a_new_question_gets_its_answer(platform)   # the platform still holds the App list
    platform.may_list.set()
