"""即時口譯 says in Chinese why it ended or cannot start, uses the microphone alone, and does not mix with 朗讀 (VC-600).

As in test_ai_interpret.py, the test is the page and the router is a local fake. The limits of 15 and 3 minutes are of the
router. In its source (vans_coding_router, origin/master 0adf365), realtime_translation_key_invalid comes only from the check
of a running translation, each 15 seconds. A class that is not in progress is realtime_translation_class_ended there.
invalid_api_key comes only before the start, also for a class that did not start yet.
"""

import re
import threading

import pytest
from clients import this_computer
from fake_router import KEY, ROUTER_TEXT, router  # noqa: F401 (router is a fixture)
from fake_router_oauth import LINKED_KEY
from fake_router_translation import PATH
from test_ai_call import Caller
from test_ai_captions import Page as CaptionsPage
from test_ai_captions import choose, page as browser_page, sound, vcstage  # noqa: F401 (two fixtures)
from test_ai_interpret import STOPPED, page, time_passes  # noqa: F401 (two fixtures)
from test_ai_speak import SOUND, speak
from test_link_router import student  # noqa: F401 (a fixture)
from window_project import folder  # noqa: F401 (a fixture)

from shell import ai, server

AGAIN = "再按一次"
BUSY = {"type": "ended", "code": "busy", "message": "上一個還沒做完，請等一下。"}


def in_chinese(end):
    assert re.search("[\u4e00-\u9fff]", end["message"])
    assert not any(secret in str(end) for secret in (KEY, LINKED_KEY, ROUTER_TEXT, "realtime_translation"))
    return end


def refused(page):  # noqa: F811
    """A start that fails: its end. There is no "started" and there is no text before it."""
    one = page()
    one.send(type="start")
    texts, end = one.ends()
    assert texts == []
    return in_chinese(end)


def listen():
    return this_computer().post("/api/ai/listen", content=b"a recording", headers={"Content-Type": "audio/webm"})


def models(router):  # noqa: F811
    return [there.query["model"] for there in router.realtime.connections]


def keys(router):  # noqa: F811
    return [there.key for there in router.realtime.connections]


# --- each end and each refusal

ENDS = [
    ("realtime_translation_idle", "no_words", ["3 分鐘", "目標語言", "可能沒有譯文", AGAIN]),
    ("realtime_translation_time_limit", "time_limit_reached", ["15 分鐘", AGAIN]),
    ("realtime_translation_sound_limit", "time_limit_reached", ["15 分鐘", AGAIN]),
    ("realtime_translation_replaced", "replaced", ["別的地方", AGAIN]),
    ("realtime_translation_class_ended", "class_ended", ["下課"]),
    ("realtime_translation_key_invalid", "key_rejected", ["金鑰", AGAIN]),
    ("realtime_translation_disabled", "not_open", ["請問老師"]),
    ("realtime_translation_not_supported", "not_open", ["請問老師"]),
    ("realtime_translation_model_removed", "not_open", ["請問老師"]),
    ("model_not_allowed", "not_open", ["請問老師"]),
    ("upstream_busy", "too_many", ["很多人", "過一下"]),
    *[(code, "failed", [AGAIN, "老師"]) for code in (
        "realtime_translation_too_slow", "realtime_translation_check_failed", "realtime_translation_user_required",
        "invalid_model_id", "upstream_unavailable", "upstream_error", "realtime_proxy_error", "something_new")],
]


@pytest.mark.parametrize("router_code, code, words", [*ENDS, ("invalid_api_key", "key_rejected", ["金鑰", AGAIN])])
def test_each_end_has_a_code_and_a_text_and_then_it_can_start_again(router, page, router_code, code, words):  # noqa: F811
    one = page().starts()
    there = router.realtime.connection()
    there.translates_text("Welcome")
    there.fails(router_code, ROUTER_TEXT)
    texts, end = one.ends()
    assert (texts, in_chinese(end)["code"]) == (["Welcome"], code)
    for word in [*words, "即時口譯停止了"]:
        assert word in end["message"]
    assert len(router.realtime.connections) == 1 and router.lists_asked == []   # nothing connects again by itself
    page().starts()   # at once


@pytest.mark.parametrize("router_code, code, _words", ENDS)
def test_each_refusal_before_the_start_has_a_code_and_a_text(router, page, router_code, code, _words):  # noqa: F811
    router.realtime.refuses = router_code
    end = refused(page)
    assert end["code"] == code
    if code in ai.ERRORS:
        assert end["message"] == ai.ERRORS[code][1]
    assert len(router.realtime.connections) == 1   # 自動 has no other model, and there is no other key


def test_a_lost_connection_ends_it_and_the_text_stays(router, page):  # noqa: F811
    one = page().starts()
    there = router.realtime.connection()
    there.translates_text("Welcome")
    there.drops()
    texts, end = one.ends()
    assert (texts, in_chinese(end)["code"]) == (["Welcome"], "network")
    assert "即時口譯停止了" in end["message"] and AGAIN in end["message"]
    assert len(router.realtime.connections) == 1
    page().starts()


@pytest.mark.parametrize("code", ["realtime_translation_setting_refused", "realtime_translation_message_unreadable", "new"])
def test_an_error_that_does_not_end_it_changes_nothing(router, page, code):  # noqa: F811
    one = page().starts()
    there = router.realtime.connection()
    there.error(code, ROUTER_TEXT)
    there.translates_sound(b"\x01\x00")
    there.translates_text("still here")
    assert (one.sound(), one.words()["text"]) == (b"\x01\x00", "still here")
    one.speaks(1)
    there.wait_for(lambda: there.sound == sound(1))
    there.drops()
    assert one.ends()[1]["code"] == "network"   # the old error is not the reason


def test_the_start_waits_at_most_15_seconds(router, page, time_passes):  # noqa: F811
    router.realtime.starts = router.realtime.names_model = False
    one = page()
    one.send(type="start")
    there = router.realtime.connection()
    there.wait_for(lambda: there.events)
    time_passes(15)
    assert in_chinese(one.ends()[1])["code"] == "time_limit"
    assert there.closed.wait(2)


# --- the model


def test_for_automatic_no_list_is_asked(router, page):  # noqa: F811
    page().starts()
    assert (models(router), router.lists_asked) == (["vcr-auto"], [])


def test_for_picked_models_it_uses_the_first_openai_model(router, page):  # noqa: F811
    router.picked, router.shelves[PATH] = True, ["openrouter@fake/translate", "openai@first", "openai@second"]
    page().starts()
    assert models(router) == ["vcr-auto", "openai@first"]
    asked, = router.lists_asked
    assert (asked.path, asked.headers["authorization"]) == (f"{PATH}/models", f"Bearer {KEY}")


@pytest.mark.parametrize("picked", [False, True])
@pytest.mark.parametrize("shelf", [[], ["openrouter@fake/translate"]])
def test_without_a_model_that_works_the_student_asks_the_teacher(router, page, picked, shelf):  # noqa: F811
    router.picked, router.shelves[PATH] = picked, shelf
    end = refused(page)
    assert end["code"] == "not_open" and "請問老師" in end["message"]


# --- the key


def test_a_linked_key_that_stopped_gives_way_to_env(student, router, page):  # noqa: F811
    student.links()
    router.oauth.usable = False
    page().starts()
    assert keys(router) == [LINKED_KEY, KEY]
    assert student.state() == "expired"


def test_when_no_key_works_the_student_links_again(student, router, page):  # noqa: F811
    student.links()
    router.oauth.usable, router.dead_keys = False, {KEY}
    end = refused(page)
    assert end["code"] == "key_rejected" and "按「連結」" in end["message"]


def test_with_agent_builder_a_bad_key_says_what_to_do(router, page, folder):  # noqa: F811
    choose(folder, "agent_builder")
    router.dead_keys = {KEY}
    end = refused(page)
    assert end["code"] == "key_rejected" and ".env" in end["message"]
    assert keys(router) == [KEY]


def test_before_the_class_starts_the_linked_key_stays_good(student, router, page):  # noqa: F811
    student.links()
    router.early_keys = {LINKED_KEY}
    end = refused(page)
    assert end["code"] == "class_not_started" and "課堂還沒開始" in end["message"]
    assert keys(router) == [LINKED_KEY]   # no second key
    router.early_keys = set()
    assert student.state() == "ok"
    page().starts()
    assert keys(router) == [LINKED_KEY] * 2


def test_a_refused_key_without_a_reason_is_not_marked(student, router, page):  # noqa: F811
    student.links()
    router.realtime.refuses = "invalid_api_key"   # and the list says nothing against the key
    assert refused(page)["code"] == "failed"
    assert student.state() == "ok" and keys(router) == [LINKED_KEY]


@pytest.mark.parametrize("router_code", ["realtime_translation_key_invalid", "realtime_translation_class_ended", "invalid_api_key"])
def test_an_end_does_not_mark_the_linked_key(student, router, page, router_code):  # noqa: F811
    student.links()
    one = page().starts()
    router.realtime.connection().fails(router_code, ROUTER_TEXT)
    one.ends()
    assert student.state() == "ok"
    page().starts()
    assert keys(router) == [LINKED_KEY] * 2


def test_after_a_linked_key_that_stopped_the_next_one_uses_the_other_key(student, router, page):  # noqa: F811
    student.links()
    one = page().starts()
    router.oauth.usable = False
    router.realtime.connection().fails("realtime_translation_key_invalid", ROUTER_TEXT)
    assert one.ends()[1]["code"] == "key_rejected"
    page().starts()
    assert keys(router) == [LINKED_KEY, LINKED_KEY, KEY]


def test_no_key_and_no_text_of_the_router_is_in_a_log(student, router, page, capfd, caplog):  # noqa: F811
    caplog.set_level("DEBUG")
    student.links()
    router.oauth.usable, router.picked = False, True
    one = page().starts()
    router.realtime.connection(2).fails("upstream_error", ROUTER_TEXT)
    one.ends()
    router.dead_keys = {KEY}
    refused(page)
    # websockets.server and .client have the lines of the fake router and of the page of this test.
    said = "".join([*capfd.readouterr(), *(record.getMessage() for record in caplog.records
                                           if record.name not in ("websockets.server", "websockets.client"))])
    assert not any(secret in said for secret in (KEY, LINKED_KEY, ROUTER_TEXT))


# --- one microphone


def test_a_second_one_is_busy_until_the_first_one_ends(router, page):  # noqa: F811
    first = page().starts()
    assert refused(page) == BUSY
    assert len(router.realtime.connections) == 1
    first.send(type="stop")
    assert first.ends() == ([], STOPPED)
    page().starts()


@pytest.mark.parametrize("kind", [CaptionsPage, Caller])
@pytest.mark.parametrize("fails", [False, True])
def test_captions_or_a_call_do_not_work_together_with_it(router, page, browser_page, kind, fails):  # noqa: F811
    settings = {"instructions": "你是店長。"} if kind is Caller else {}

    def ends(one, number):
        if fails:
            router.realtime.connection(number).drops()
        else:
            one.send(type="stop")
        assert one.ends()[1]["code"] == ("network" if fails else "stopped")

    def other_one():
        other = browser_page(kind)
        other.send(type="start", **settings)
        return other

    one = page().starts()
    assert other_one().ends()[1] == BUSY
    ends(one, 0)
    other = other_one()
    assert other.gets() == {"type": "started"}
    assert refused(page) == BUSY
    ends(other, 1)
    page().starts()
    assert len(router.realtime.connections) == 3


@pytest.mark.parametrize("mock", [False, True])
def test_a_recording_is_busy_during_it_and_works_after_it(router, page, monkeypatch, mock):  # noqa: F811
    monkeypatch.setattr(server, "MOCK", mock)
    router.answers({"text": "一杯紅茶"})
    one = page().starts()
    answer = listen()
    assert (answer.status_code, answer.json()["code"]) == (409, "busy")
    one.send(type="stop")
    one.ends()
    assert listen().status_code == 200


def test_it_is_busy_while_a_recording_becomes_text(router, page):  # noqa: F811
    router.answers({"text": "一杯紅茶"})
    router.may_answer.clear()
    recording = threading.Thread(target=listen)
    recording.start()
    assert router.arrived.wait(5)
    assert refused(page) == BUSY
    router.may_answer.set()
    recording.join(5)
    page().starts()


# --- 朗讀


@pytest.mark.parametrize("mock", [False, True])
def test_a_speech_is_busy_during_it_and_works_after_it(router, page, monkeypatch, mock):  # noqa: F811
    monkeypatch.setattr(server, "MOCK", mock)
    router.answers(SOUND, content_type="audio/wav")
    one = page().starts()
    answer = speak()
    assert (answer.status_code, answer.json()) == (409, {"error": BUSY["message"], "code": "busy"})
    assert router.received == []
    one.send(type="stop")
    one.ends()
    assert speak().status_code == 200


def test_a_speech_works_after_it_failed(router, page):  # noqa: F811
    router.answers(SOUND, content_type="audio/wav")
    router.realtime.refuses = "upstream_error"
    refused(page)
    assert speak().status_code == 200


def test_a_speech_that_another_tab_prepares_does_not_come_into_it(router, page):  # noqa: F811
    router.answers(SOUND, content_type="audio/wav")
    router.may_answer.clear()
    answers = []
    speech = threading.Thread(target=lambda: answers.append(speak()))
    speech.start()
    assert router.arrived.wait(5)
    page().starts()
    router.may_answer.set()
    speech.join(5)
    assert (answers[0].status_code, answers[0].json()["code"]) == (409, "busy")
