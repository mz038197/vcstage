"""即時通話 shows the words of both sides, says in Chinese why it ended, and does not mix with the other functions for sound
(docs/adr/0016).

As in test_ai_call.py, the test is the page and the router is a local fake. The limits of 15 and 3 minutes are of the router.
"""

import json
import re
import threading
import time

import pytest
from clients import this_computer
from fake_router import KEY, ROUTER_TEXT, router  # noqa: F401 (router is a fixture)
from fake_router_oauth import LINKED_KEY
from test_ai_call import STOPPED, Caller, call  # noqa: F401 (call is a fixture)
from test_ai_captions import page, sound, vcstage  # noqa: F401 (page and vcstage are fixtures)
from test_ai_decide import decide, gives
from test_ai_speak import SOUND, speak
from test_link_router import student  # noqa: F401 (a fixture)
from window_project import folder  # noqa: F401 (a fixture)

from shell import ai, ai_call, server


def shows(one, *turns):
    """Wait for these words. VCStage can leave out an older state when a newer one is there."""
    while one.turns != list(turns):
        got = one._socket.recv(5)
        if isinstance(got, str):
            message = json.loads(got)
            assert message["type"] != "ended", message
            if message["type"] == "words":
                one.turns = [(turn["who"], turn["text"], turn["done"]) for turn in message["turns"]]


def listen():
    return this_computer().post("/api/ai/listen", content=b"a recording", headers={"Content-Type": "audio/webm"})


# --- the words of both sides


def test_the_page_gets_all_words_of_both_sides(router, call):  # noqa: F811
    one = call().starts()
    there = router.realtime.connection()
    there.begins_answer()
    there.places("item_1", None)
    there.words("item_1", "歡迎")
    shows(one, ("ai", "歡迎", False))
    there.words("item_1", "光臨")
    shows(one, ("ai", "歡迎光臨", False))
    there.all_words("item_1", "歡迎光臨！")
    there.ends_answer()
    shows(one, ("ai", "歡迎光臨！", True))
    there.hears_user("user_1")
    there.user_is_ready("user_1", "item_1")
    there.user_words("user_1", "我要", final=False)
    shows(one, ("ai", "歡迎光臨！", True), ("user", "我要", False))
    there.user_words("user_1", "我要兩份。")
    shows(one, ("ai", "歡迎光臨！", True), ("user", "我要兩份。", True))


def test_words_of_the_user_that_come_after_the_answer_stand_before_it(router, call):  # noqa: F811
    one = call().starts(greeting=False)
    there = router.realtime.connection()
    there.user_is_ready("user_1", None)
    there.begins_answer()
    there.places("item_1", "user_1")
    there.all_words("item_1", "好的。")
    there.ends_answer()
    shows(one, ("ai", "好的。", True))
    there.user_is_ready("user_2", "item_1")
    there.begins_answer()
    there.places("item_2", "user_2")
    there.all_words("item_2", "兩份。")
    there.user_words("user_2", "幾份？")   # the second one first
    there.user_words("user_1", "你好。")
    shows(one, ("user", "你好。", True), ("ai", "好的。", True), ("user", "幾份？", True), ("ai", "兩份。", True))


def test_the_place_of_an_item_can_come_after_its_words(router, call):  # noqa: F811
    one = call().starts()
    there = router.realtime.connection()
    there.begins_answer()
    there.words("item_1", "好的。")
    there.user_words("user_1", "你好。")
    shows(one, ("ai", "好的。", False), ("user", "你好。", True))
    there.places("item_1", "user_1")
    shows(one, ("user", "你好。", True), ("ai", "好的。", False))


def test_words_of_the_user_that_openai_cannot_read_are_left_out(router, call):  # noqa: F811
    one = call().starts()
    there = router.realtime.connection()
    for item, draft in (("user_1", ""), ("user_2", "聽不清")):
        there.user_is_ready(item, None)
        there.user_words(item, draft, final=False)
        there.says("conversation.item.input_audio_transcription.failed", item_id=item, content_index=0,
                   error={"message": ROUTER_TEXT})
    shows(one, ("user", "聽不清", True))   # a turn without words is not there


def interrupted(router, one, said="一二三四五六七八九十"):  # noqa: F811
    """The AI said 10 characters, with 2 seconds of sound, and the user interrupts it. It returns the id of the answer."""
    there = router.realtime.connection()
    late = there.begins_answer()
    there.places("item_1", None)
    there.words("item_1", said)
    there.speaks("item_1", sound(2))
    one.hears("item_1", sound(2))
    there.hears_user("user_1")
    assert one.gets() == {"type": "interrupted"}
    return late


def test_an_interrupted_sentence_stops_where_the_user_interrupted_it(router, call):  # noqa: F811
    one = call().starts()
    late = interrupted(router, one)
    one.send(type="heard", item="item_1", ms=1000)
    shows(one, ("ai", "一二三四五", True))
    there = router.realtime.connection()
    there.words("item_1", "十一", late)   # they were on their way
    there.all_words("item_1", "一二三四五六七八九十十一", late)
    there.words("item_9", "還有", late)
    there.user_is_ready("user_1", "item_1")
    there.user_words("user_1", "等一下。")
    shows(one, ("ai", "一二三四五", True), ("user", "等一下。", True))


def test_an_interrupted_sentence_is_done_also_when_the_user_heard_all_that_came(router, call):  # noqa: F811
    one = call().starts()
    interrupted(router, one)   # the page sends no "heard"
    shows(one, ("ai", "一二三四五六七八九十", True))


def test_a_sentence_that_nobody_heard_is_not_shown(router, call):  # noqa: F811
    one = call().starts()
    there = router.realtime.connection()
    there.begins_answer()
    there.all_words("item_1", "一二三四")
    there.speaks("item_1", sound(1))
    one.hears("item_1", sound(1))
    there.words("item_2", "它的聲音還沒來")
    shows(one, ("ai", "一二三四", True), ("ai", "它的聲音還沒來", False))
    there.hears_user("user_1")
    shows(one, ("ai", "一二三四", True))
    one.send(type="heard", item="item_1", ms=0)
    shows(one)


def test_without_words_the_router_gets_no_setting_for_them_and_the_page_gets_none(router, call):  # noqa: F811
    one = call().starts(words=False)
    there = router.realtime.connection()
    assert "transcription" not in there.sent("session.update")[0]["session"]["audio"]["input"]
    there.begins_answer()
    there.words("item_1", "不給網頁")
    there.speaks("item_1", sound(1))
    one.hears("item_1", sound(1))
    there.hears_user()
    assert one.gets() == {"type": "interrupted"}
    one.send(type="heard", item="item_1", ms=500)
    there.wait_for(lambda: there.sent("conversation.item.truncate"))
    there.ends("voice_conversation_idle")
    assert one.ends()[1]["code"] == "no_activity"
    assert one.turns == ()


@pytest.mark.parametrize("words", ["no", 0, []])
def test_words_is_true_or_false(router, call, words):  # noqa: F811
    end = call().asks(words=words).gets()
    assert end["code"] == "bad_request" and "words" in end["message"]
    assert router.realtime.connections == []


# --- the languages of both sides


def heard_languages(router):  # noqa: F811
    there = router.realtime.connection()
    there.wait_for(lambda: there.sent("session.update"))
    return there.sent("session.update")[0]["session"]["audio"]["input"].get("transcription")


def test_the_languages_of_the_page_go_to_the_router(router, call):  # noqa: F811
    call().starts(languages=["ja", "zh-tw"])
    assert heard_languages(router) == {"languages": ["ja", "zh-tw"]}


@pytest.mark.parametrize("options", [{}, {"languages": None}], ids=["nothing", "null"])
def test_without_languages_they_are_chinese_and_english(router, call, options):  # noqa: F811
    call().starts(**options)
    assert heard_languages(router) == {"languages": ["zh-tw", "en"]}


def test_without_words_the_languages_do_not_go_to_the_router(router, call):  # noqa: F811
    call().starts(languages=["ja"], words=False)
    assert heard_languages(router) is None


@pytest.mark.parametrize("words", [True, False], ids=["words", "no words"])
@pytest.mark.parametrize("mock", [False, True], ids=["router", "mock"])
@pytest.mark.parametrize("languages, says", [
    ("ja", "清單"), (["ja", 1], "清單"), ([], "至少"), (["zh-TW"], "小寫"), (["en-us"], "代碼"), (["en"] * 11, "最多 10 個"),
], ids=str)
def test_wrong_languages_are_refused_in_chinese_and_the_router_gets_no_connection(  # noqa: F811
        router, call, monkeypatch, mock, languages, says, words):
    monkeypatch.setattr(server, "MOCK", mock)
    end = call().asks(languages=languages, words=words).gets()
    assert end["code"] == "wrong_languages" and says in end["message"]
    assert router.realtime.connections == [] and router.lists_asked == []


def test_the_mock_mode_shows_words_of_both_sides(router, call, monkeypatch):  # noqa: F811
    monkeypatch.setattr(server, "MOCK", True)
    one = call().starts()
    greeting = ("ai", "這是模擬模式的 AI 說的話。", True)
    shows(one, greeting)
    one.speaks(5)
    shows(one, greeting, ("user", "這是模擬模式裡你說的話。", True), greeting)
    one.send(type="stop")
    other = call()
    while one.gets() != STOPPED:
        pass
    other.starts(words=False)
    assert isinstance([other.gets(), other.gets()][1], bytes) and other.turns == ()


# --- each end and each refusal

AGAIN = "再按一次"
ENDS = [
    ("voice_conversation_time_limit", "time_limit_reached", ["15 分鐘", AGAIN]),
    ("voice_conversation_idle", "no_activity", ["3 分鐘", AGAIN]),
    ("voice_conversation_class_ended", "class_ended", ["下課"]),
    ("voice_conversation_replaced", "replaced", ["別的地方", AGAIN]),
    ("voice_conversation_disabled", "not_open", ["請問老師"]),
    ("voice_conversation_not_supported", "not_open", ["請問老師"]),
    ("voice_conversation_model_removed", "not_open", ["請問老師"]),
    ("voice_conversation_key_invalid", "key_rejected", ["金鑰", AGAIN]),
    ("voice_conversation_too_slow", "failed", [AGAIN, "老師"]),
    ("voice_conversation_check_failed", "failed", [AGAIN, "老師"]),
    ("voice_conversation_user_required", "failed", [AGAIN, "老師"]),
    ("model_not_allowed", "not_open", ["請問老師"]),
    ("upstream_busy", "too_many", ["很多人", "過一下"]),
    ("upstream_unavailable", "failed", [AGAIN]), ("upstream_error", "failed", [AGAIN]),
    ("realtime_proxy_error", "failed", [AGAIN]), ("invalid_model_id", "failed", [AGAIN]),
    ("invalid_api_key", "failed", [AGAIN]), ("something_new", "failed", [AGAIN]),
]


def in_chinese(end):
    assert re.search("[\u4e00-\u9fff]", end["message"])
    assert not any(secret in str(end) for secret in (KEY, LINKED_KEY, ROUTER_TEXT, "voice_conversation"))
    return end


@pytest.mark.parametrize("router_code, code, words", ENDS)
def test_each_end_has_a_code_and_a_text_and_then_the_user_can_call_again(router, call, router_code, code, words):  # noqa: F811
    one = call().starts()
    there = router.realtime.connection()
    there.words("item_1", "還沒說完")
    there.ends(router_code)
    end = in_chinese(one.ends()[1])
    assert end["code"] == code
    for word in words:
        assert word in end["message"]
    assert "即時通話結束了" in end["message"]
    assert one.turns == [("ai", "還沒說完", True)]   # the words stay
    assert len(router.realtime.connections) == 1 and router.lists_asked == []   # nothing connects again by itself
    call().starts()   # at once


@pytest.mark.parametrize("router_code, code, _words", ENDS)
def test_each_refusal_before_the_start_has_a_code_and_a_text(router, call, router_code, code, _words):  # noqa: F811
    router.realtime.refuses = router_code
    words, end = call().asks().ends()
    assert (words, in_chinese(end)["code"]) == ([], code)
    if code in ai.ERRORS:
        assert end["message"] == ai.ERRORS[code][1]
    assert len(router.realtime.connections) == 1   # 自動 has no other model, and there is no other key


def test_a_lost_connection_ends_the_call_and_the_words_stay(router, call):  # noqa: F811
    one = call().starts()
    there = router.realtime.connection()
    there.words("item_1", "還沒說完")
    shows(one, ("ai", "還沒說完", False))
    there.drops()
    end = in_chinese(one.ends()[1])
    assert end["code"] == "network" and "即時通話結束了" in end["message"] and AGAIN in end["message"]
    assert one.turns == [("ai", "還沒說完", True)]
    assert len(router.realtime.connections) == 1
    call().starts()


@pytest.mark.parametrize("code", ["voice_conversation_setting_refused", "voice_conversation_message_unreadable", "new"])
def test_a_refused_setting_does_not_end_the_call(router, call, code):  # noqa: F811
    one = call().starts()
    there = router.realtime.connection()
    there.error(code, ROUTER_TEXT)
    there.words("item_1", "還在")
    shows(one, ("ai", "還在", False))
    there.drops()
    assert one.ends()[1]["code"] == "network"   # the old error is not the reason


def test_after_a_key_that_stopped_the_next_call_says_what_to_do(router, call, folder):  # noqa: F811
    (folder / "agent-source.json").write_text('{"source": "agent_builder"}', encoding="utf-8")
    one = call().starts()
    router.dead_keys = {KEY}
    router.realtime.connection().ends("voice_conversation_key_invalid")
    assert one.ends()[1]["code"] == "key_rejected"
    end = in_chinese(call().asks().ends()[1])
    assert end["code"] == "key_rejected" and ".env" in end["message"]


def test_after_a_linked_key_that_stopped_the_next_call_uses_the_other_key(student, router, call):  # noqa: F811
    student.links()
    one = call().starts()
    router.oauth.usable = False
    router.realtime.connection().ends("voice_conversation_key_invalid")
    assert one.ends()[1]["code"] == "key_rejected"
    call().starts()
    assert [there.key for there in router.realtime.connections] == [LINKED_KEY, LINKED_KEY, KEY]


def test_before_the_class_starts_the_text_says_so(router, call):  # noqa: F811
    router.early_keys = {KEY}
    end = in_chinese(call().asks().ends()[1])
    assert end["code"] == "class_not_started" and "課堂還沒開始" in end["message"]


@pytest.mark.parametrize("picked", [False, True])
@pytest.mark.parametrize("shelf", [[], ["openrouter@fake/call"]])
def test_without_a_model_the_student_asks_the_teacher(router, call, picked, shelf):  # noqa: F811
    router.picked, router.shelves["/v1/realtime"] = picked, shelf
    end = in_chinese(call().asks().ends()[1])
    assert end["code"] == "not_open" and "請問老師" in end["message"]


def test_the_start_waits_at_most_15_seconds(router, call, monkeypatch):  # noqa: F811
    passed = [0]
    monkeypatch.setattr(ai_call, "clock", lambda: time.monotonic() + passed[0])
    router.realtime.starts = False
    one = call().asks()
    there = router.realtime.connection()
    there.wait_for(lambda: there.events)
    passed[0] = 15
    assert in_chinese(one.ends()[1])["code"] == "time_limit"
    assert there.closed.wait(2)


# --- one microphone, and one voice


def test_a_call_and_captions_do_not_work_together(router, call, page):  # noqa: F811
    captions = page().starts()
    assert call().asks().ends()[1]["code"] == "busy"
    router.realtime.connection().drops()   # a failure
    assert captions.ends()[1]["code"] == "network"
    one = call().starts()
    other = page()
    other.send(type="start")
    assert other.ends()[1] == {"type": "ended", "code": "busy", "message": ai.ERRORS["busy"][1]}
    router.realtime.connection(1).ends("voice_conversation_idle")
    one.ends()
    page().starts()


@pytest.mark.parametrize("mock", [False, True])
def test_a_call_and_a_recording_do_not_work_together(router, call, monkeypatch, mock):  # noqa: F811
    monkeypatch.setattr(server, "MOCK", mock)
    router.answers({"text": "一杯紅茶"})
    one = call().starts()
    answer = listen()
    assert (answer.status_code, answer.json()["code"]) == (409, "busy")
    one.send(type="stop")
    one.ends() if not mock else [None for _ in iter(one.gets, STOPPED)]
    assert listen().status_code == 200


def test_a_call_is_busy_while_a_recording_becomes_text(router, call):  # noqa: F811
    router.answers({"text": "一杯紅茶"})
    router.may_answer.clear()
    recording = threading.Thread(target=listen)
    recording.start()
    assert router.arrived.wait(5)
    assert call().asks().ends()[1]["code"] == "busy"
    router.may_answer.set()
    recording.join(5)
    call().starts()


@pytest.mark.parametrize("mock", [False, True])
def test_a_speech_is_busy_during_a_call_and_works_after_it(router, call, monkeypatch, mock):  # noqa: F811
    monkeypatch.setattr(server, "MOCK", mock)
    router.answers(SOUND, content_type="audio/wav")
    one = call().starts()
    answer = speak()
    assert (answer.status_code, answer.json()) == (409, {"error": ai.ERRORS["busy"][1], "code": "busy"})
    assert router.received == []
    one.send(type="stop")
    while one.gets() != STOPPED:
        pass
    assert speak().status_code == 200


def test_a_speech_that_another_tab_prepares_does_not_come_into_the_call(router, call):  # noqa: F811
    router.answers(SOUND, content_type="audio/wav")
    router.may_answer.clear()
    answers = []
    speech = threading.Thread(target=lambda: answers.append(speak()))
    speech.start()
    assert router.arrived.wait(5)
    call().starts()
    router.may_answer.set()
    speech.join(5)
    assert (answers[0].status_code, answers[0].json()["code"]) == (409, "busy")


def test_a_decision_works_during_a_call(router, call):  # noqa: F811
    one = call().starts()
    gives(router, type="noul", noul=1)
    assert decide().json()["answer"] is True
    router.realtime.connection().words("item_1", "還在")
    shows(one, ("ai", "還在", False))
