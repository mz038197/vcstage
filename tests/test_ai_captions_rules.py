"""即時字幕 ends by itself, uses the microphone alone, and says in Chinese why it does not work (docs/adr/0015).

As in test_ai_captions.py, the test is the page and the router is a local fake. The clock is a fake one: no test waits for a limit.
"""

import random
import re
import string
import threading
import time

import pytest
import uvicorn
from clients import this_computer
from fake_router import KEY, ROUTER_TEXT, router, write_key  # noqa: F401 (router is a fixture)
from fake_router_oauth import LINKED_KEY
from test_ai_captions import STOPPED, Page, page, sound, time_passes, vcstage  # noqa: F401 (page, time_passes and vcstage are fixtures)
from test_ai_speak import SOUND
from test_link_router import student  # noqa: F401 (a fixture)
from window_project import folder  # noqa: F401 (a fixture)

from shell import ai, ai_captions, server

LIST = "/v1/realtime/transcription/models"
MINUTE = 60


def refused(page, **options):  # noqa: F811
    """A start that fails: its end. There is no "started" and there are no words before it."""
    one = page(**options)
    one.send(type="start")
    words, end = one.ends()
    assert words == [] and re.search("[\u4e00-\u9fff]", end["message"])
    assert not any(secret in str(end) for secret in (KEY, LINKED_KEY, ROUTER_TEXT))
    return end


def listen():
    return this_computer().post("/api/ai/listen", content=b"a recording", headers={"Content-Type": "audio/webm"})


def models(router):  # noqa: F811
    return [connection.query["model"] for connection in router.realtime.connections]


def keys(router):  # noqa: F811
    return [connection.key for connection in router.realtime.connections]


# --- the two limits


def test_it_ends_after_15_minutes_also_with_new_words_and_then_it_can_start_again(router, page, time_passes):  # noqa: F811
    one = page().starts()
    there = router.realtime.connection()
    for minutes in range(2, 15, 2):
        time_passes(2 * MINUTE)
        one.speaks(0.1)
        there.words("item_1", f"{minutes} ")
        one.words()
    assert not there.closed.wait(0.3)   # 14 minutes
    time_passes(MINUTE)
    words, end = one.ends()
    assert end["code"] == "time_limit_reached" and "15 分鐘" in end["message"] and "再按一次" in end["message"]
    assert words == [("2 4 6 8 10 12 14", "")]   # the draft stays
    assert there.closed.wait(2)
    page().starts()


def test_it_ends_after_3_minutes_without_new_words_also_when_sound_comes(router, page, time_passes):  # noqa: F811
    one = page().starts()
    there = router.realtime.connection()
    time_passes(2.9 * MINUTE)
    there.words("item_1", "你好")
    one.words()
    time_passes(2.9 * MINUTE)   # the time began again
    one.speaks(1)
    assert not there.closed.wait(0.3)
    there.words("item_1", "")            # no new words
    there.final("item_1", "你好")         # the same words, only not a draft any more
    assert one.words() == ("你好", "")
    there.final("item_1", "你好")
    time_passes(0.1 * MINUTE)
    words, end = one.ends()
    assert (words, end["code"]) == ([], "no_words") and "3 分鐘" in end["message"] and "再按一次" in end["message"]
    assert there.closed.wait(2)
    page().starts()


def test_the_limit_holds_while_a_stop_waits(router, page, time_passes, monkeypatch):  # noqa: F811
    monkeypatch.setattr(ai_captions, "STOP_SECONDS", 100 * MINUTE)
    one = page().starts()
    one.speaks(1)
    one.send(type="stop")
    router.realtime.connection().committed(1)
    time_passes(15 * MINUTE)
    assert one.ends()[1] == STOPPED


def test_the_limit_holds_when_the_router_takes_no_sound(router, page, time_passes):  # noqa: F811
    router.realtime.reads = False
    one = page().starts()
    for _ in range(12):   # more than the buffers of the connections hold
        one._socket.send(sound(15))
    time.sleep(0.5)
    time_passes(15 * MINUTE)
    began = time.monotonic()
    assert one.ends()[1]["code"] == "time_limit_reached"
    assert time.monotonic() - began < 3
    router.realtime.reads = True
    page().starts()


def test_the_limit_holds_when_the_page_takes_no_words(router, page, time_passes):  # noqa: F811
    one = page()
    one.send(type="start", languages=["en"])   # no change to 台灣繁體: with this much text it takes seconds, and the clock waits
    assert one.gets() == {"type": "started"}
    there = router.realtime.connection()
    text = "".join(random.Random(1).choices(string.ascii_letters, k=50_000))   # the connection cannot make it much smaller
    for number in range(40):   # VCStage sends all words each time: more than the buffers of the connection hold
        there.words(f"item_{number}", text)
    assert not there.closed.wait(1)
    time_passes(15 * MINUTE)
    assert there.closed.wait(5)
    page().starts()
    one.is_lost()


def test_a_page_that_sends_the_sound_too_fast_cannot_send_more_than_the_limit(router, page):  # noqa: F811
    one = page().starts()
    there = router.realtime.connection()
    for parts in range(1, 62):   # 15 minutes, and the 15 seconds that can wait during the start
        one._socket.send(sound(15))
        there.committed(parts)
    assert not there.closed.wait(0.3)
    one.speaks(0.1)
    words, end = one.ends()
    assert (words, end["code"]) == ([], "time_limit_reached") and "15 分鐘" in end["message"]
    assert there.closed.wait(2)
    assert len(there.sound) == len(sound(15 * MINUTE + 15))
    page().starts()


# --- one at a time, and not with 語音輸入


def test_a_second_one_is_busy_until_the_first_one_ends(router, page):  # noqa: F811
    first = page().starts()
    assert refused(page) == {"type": "ended", "code": "busy", "message": "上一個還沒做完，請等一下。"}
    assert len(router.realtime.connections) == 1
    first.send(type="stop")
    assert first.ends() == ([], STOPPED)
    page().starts()


def test_two_that_start_together_do_not_both_run(router, page):  # noqa: F811
    both = [page(), page()]
    for one in both:
        one.send(type="start")
    assert sorted(one.gets()["type"] for one in both) == ["ended", "started"]
    assert len(router.realtime.connections) == 1


def test_captions_and_a_recording_do_not_work_together(router, page):  # noqa: F811
    router.answers({"text": "一杯紅茶"})
    router.may_answer.clear()
    responses = []
    recording = threading.Thread(target=lambda: responses.append(listen()))
    recording.start()
    assert router.arrived.wait(5)
    assert refused(page)["code"] == "busy"
    router.may_answer.set()
    recording.join(5)
    assert responses[0].json() == {"text": "一杯紅茶"}
    one = page().starts()
    answer = listen()
    assert (answer.status_code, answer.json()["code"]) == (409, "busy")
    one.send(type="stop")
    one.ends()
    assert listen().status_code == 200


@pytest.mark.parametrize("end", ["leaves", "leaves at the start", "stop at the start", "bad_request", "drops", "refused",
                                 "no answer", "a bug"])
def test_the_next_one_can_start_after_each_end(router, page, monkeypatch, end):  # noqa: F811
    router.realtime.starts = not end.endswith("at the start") and end != "no answer"
    if end == "refused":
        router.realtime.refuses = "upstream_busy"
    if end == "no answer":
        monkeypatch.setattr(ai_captions, "START_SECONDS", 0.3)
    one = page()
    one.send(type="start")
    there = router.realtime.connection()
    if router.realtime.starts and end != "refused":
        one.gets()
    if end.startswith("leaves"):
        one.leaves()
    elif end.startswith("stop"):
        one.send(type="stop")
    elif end == "bad_request":
        one.send(type="other")
    elif end == "drops":
        there.drops()
    elif end == "a bug":
        monkeypatch.setattr(ai_captions, "volume", lambda _sound: 1 / 0)
        one.speaks(0.1)   # one part: VCStage closes the connection at the first one
    assert there.closed.wait(5)
    router.realtime.starts, router.realtime.refuses = True, None
    monkeypatch.setattr(ai_captions, "START_SECONDS", 15)
    page().starts()   # at once: VCStage waits a moment for the one before


def test_a_speech_works_while_captions_run(router, page):  # noqa: F811
    one = page().starts()
    router.answers(SOUND, content_type="audio/wav")
    assert this_computer().post("/api/ai/speak", json={"text": "歡迎"}).status_code == 200
    router.realtime.connection().words("item_1", "還在")
    assert one.words() == ("", "還在")


def test_the_mock_mode_has_the_same_rules(router, page, monkeypatch, time_passes):  # noqa: F811
    monkeypatch.setattr(server, "MOCK", True)
    one = page().starts()
    assert refused(page)["code"] == "busy"
    assert listen().json()["code"] == "busy"
    time_passes(3 * MINUTE)
    assert one.ends()[1]["code"] == "no_words"
    assert listen().status_code == 200


# --- the model


def test_for_automatic_no_list_is_asked(router, page):  # noqa: F811
    page().starts()
    assert (models(router), router.lists_asked) == (["vcr-auto"], [])


def test_for_picked_models_it_uses_the_first_openai_model(router, page):  # noqa: F811
    router.picked = True
    router.shelves[LIST.removesuffix("/models")] = ["openrouter@fake/captions", "openai@first", "openai@second"]
    one = page().starts()
    assert models(router) == ["vcr-auto", "openai@first"]
    asked, = router.lists_asked
    assert (asked.path, asked.headers["authorization"]) == (LIST, f"Bearer {KEY}")
    one.send(type="stop")
    one.ends()
    page().starts()   # it knows the model now
    assert models(router)[2:] == ["openai@first"] and len(router.lists_asked) == 1


@pytest.mark.parametrize("code", [None, "voice_conversation_no_captions"])
def test_a_model_that_the_teacher_takes_away_gives_way_to_the_next_one(router, page, code, monkeypatch):  # noqa: F811
    router.picked = True
    one = page().starts()
    one.send(type="stop")
    one.ends()
    del router.shelves[LIST.removesuffix("/models")][0]
    if code:   # the teacher moved it to 語音對話
        there = router.refusal_of_captions
        monkeypatch.setattr(router, "refusal_of_captions",
                            lambda key, model: code if model == "openai@fake-captions-1" else there(key, model))
    page().starts()
    assert models(router)[-2:] == ["openai@fake-captions-1", "openai@fake-captions-2"]


@pytest.mark.parametrize("picked", [False, True])
@pytest.mark.parametrize("shelf", [[], ["openrouter@fake/captions"]])
def test_without_a_model_that_works_the_student_asks_the_teacher(router, page, picked, shelf):  # noqa: F811
    router.picked, router.shelves[LIST.removesuffix("/models")] = picked, shelf
    end = refused(page)
    assert end["code"] == "not_open" and "請問老師" in end["message"]


# --- the key


def test_a_linked_key_that_stopped_gives_way_to_env(student, router, page):  # noqa: F811
    student.links()
    router.oauth.usable = False
    page().starts()
    assert keys(router) == [LINKED_KEY, KEY]
    assert student.state() == "expired"


def test_the_key_of_env_also_gets_the_model_of_its_own_class(student, router, page):  # noqa: F811
    student.links()
    router.oauth.usable, router.picked = False, True
    page().starts()
    assert keys(router) == [LINKED_KEY, KEY, KEY]
    assert models(router)[-1] == "openai@fake-captions-1"


def test_when_no_key_works_the_student_links_again(student, router, page):  # noqa: F811
    student.links()
    router.oauth.usable = False
    router.dead_keys = {KEY}
    end = refused(page)
    assert end["code"] == "key_rejected" and "第 3 步的 vans-mcp 按「連結」" in end["message"]


def test_with_agent_builder_a_bad_key_says_what_to_do(router, page, folder):  # noqa: F811
    (folder / "agent-source.json").write_text('{"source": "agent_builder"}', encoding="utf-8")
    write_key()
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


@pytest.mark.parametrize("list_answer", [(500, {"error": ROUTER_TEXT}), None])
def test_a_refused_key_without_a_reason_is_not_marked(student, router, page, list_answer):  # noqa: F811
    student.links()
    router.realtime.refuses, router.list_answer = "invalid_api_key", list_answer
    assert refused(page)["code"] == "failed"
    assert student.state() == "ok" and keys(router) == [LINKED_KEY]


def test_a_stop_ends_the_question_for_the_list(router, page):  # noqa: F811
    router.picked = True
    router.may_answer.clear()
    one = page()
    one.send(type="start")
    deadline = time.monotonic() + 5
    while not router.lists_asked and time.monotonic() < deadline:
        time.sleep(0.01)
    one.send(type="stop")
    assert one.ends() == ([], STOPPED)
    router.may_answer.set()
    page().starts()
    assert models(router) == ["vcr-auto", "vcr-auto", "openai@fake-captions-1"]   # the stopped one did not go on


# --- each refusal, and the end of a connection


REFUSALS = [
    ("realtime_transcription_disabled", "not_open"), ("realtime_transcription_not_supported", "not_open"),
    ("speech_transcription_not_supported", "not_open"), ("voice_conversation_no_captions", "not_open"),
    ("model_not_allowed", "not_open"), ("upstream_busy", "too_many"), ("upstream_unavailable", "failed"),
    ("upstream_error", "failed"), ("realtime_proxy_error", "failed"), ("invalid_model_id", "failed"),
    ("invalid_api_key", "failed"), ("something_new", "failed"),
]


@pytest.mark.parametrize("router_code, code", REFUSALS)
def test_each_refusal_has_a_code_and_a_text(router, page, router_code, code):  # noqa: F811
    router.realtime.refuses = router_code
    end = refused(page)
    assert end["code"] == code
    assert end["message"] == ai.ERRORS[code][1]
    assert len(router.realtime.connections) == 1   # no retry: 自動 has no other model


@pytest.mark.parametrize("router_code, code", [*REFUSALS, (None, "network")])
def test_after_the_start_it_ends_without_a_new_connection_and_the_words_stay(router, page, router_code, code):  # noqa: F811
    one = page().starts()
    there = router.realtime.connection()
    there.final("item_1", "第一句。")
    one.words()
    there.words("item_2", "第二")
    one.words()
    there.fails(router_code, ROUTER_TEXT) if router_code else there.drops()
    words, end = one.ends()
    assert (words, end["code"]) == ([("第一句。第二", "")], code)
    assert re.search("[\u4e00-\u9fff]", end["message"]) and ROUTER_TEXT not in str(end)
    if code in ("network", "failed"):
        assert "即時字幕停止了" in end["message"] and "再按一次" in end["message"]
    assert len(router.realtime.connections) == 1 and router.lists_asked == []


def test_an_old_warning_is_not_the_reason_of_a_lost_connection(router, page):  # noqa: F811
    one = page().starts()
    there = router.realtime.connection()
    there.error("upstream_busy", ROUTER_TEXT)
    there.words("item_1", "還在")
    one.words()
    there.drops()
    assert one.ends()[1]["code"] == "network"


def test_when_the_router_does_not_run_it_is_the_network(router, page, monkeypatch):  # noqa: F811
    monkeypatch.setattr(ai, "ROUTER", "http://127.0.0.1:9/v1")
    assert refused(page)["code"] == "network"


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


# --- VCStage stops


@pytest.mark.parametrize("state", ["started", "starting", "the router hangs"])
def test_when_vcstage_stops_the_connection_to_the_router_ends(router, state, capfd):  # noqa: F811
    router.realtime.starts, router.realtime.reads = state != "starting", state != "the router hangs"
    vcstage = uvicorn.Server(uvicorn.Config(server.app, host="127.0.0.1", port=0, lifespan="off", log_level="warning",
                                            timeout_graceful_shutdown=1))   # as in main()
    thread = threading.Thread(target=vcstage.run, daemon=True)
    thread.start()
    while not vcstage.started:
        time.sleep(0.01)
    one = Page(vcstage.servers[0].sockets[0].getsockname()[1])
    one.send(type="start")
    there = router.realtime.connection()
    if state != "starting":
        one.gets()
    if state == "the router hangs":
        for _ in range(12):
            one._socket.send(sound(15))
        time.sleep(0.5)
    began = time.monotonic()
    vcstage.should_exit = True
    if state != "the router hangs":   # that router sees nothing
        assert there.closed.wait(2)
    thread.join(5)
    assert not thread.is_alive() and time.monotonic() - began < 3
    assert "Cancel" not in capfd.readouterr().err   # it ended by itself, before the time of uvicorn was over
    assert not ai.MICROPHONE.locked()
