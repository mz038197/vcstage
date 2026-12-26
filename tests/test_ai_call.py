"""WebSocket /api/ai/call: 即時通話, a person and an AI speak with each other (docs/adr/0016). The router is a local fake.

As in test_ai_captions.py, VCStage runs on a real local socket, and the test is the page: it does what stage/ai.js does
(test_ai_call_page.py). No test uses a microphone or waits for a limit.
"""

import base64
import json
import re

import pytest
from clients import another_computer
from fake_router import KEY, ROUTER_TEXT, router  # noqa: F401 (router is a fixture)
from fake_router_oauth import LINKED_KEY
from starlette.testclient import WebSocketDenialResponse
from test_ai_captions import Page, page, sound, vcstage  # noqa: F401 (page and vcstage are fixtures)
from test_link_router import student  # noqa: F401 (a fixture)
from websockets.exceptions import InvalidStatus
from window_project import folder  # noqa: F401 (a fixture)

from shell import ai, server

ENTRY = "/api/ai/call"
SHOPKEEPER = "你是點心店的店長。"
STOPPED = {"type": "ended", "code": "stopped", "message": "即時通話結束了。"}


class Caller(Page):
    entry = ENTRY
    turns = ()   # the newest words of both sides: (who, text, done) for each turn

    def gets(self, timeout=5):
        """The next message, or the next sound as bytes. The words go to turns."""
        while True:
            got = self._socket.recv(timeout)
            message = got if isinstance(got, bytes) else json.loads(got)
            if isinstance(message, bytes) or message["type"] != "words":
                return message
            self.turns = [(turn["who"], turn["text"], turn["done"]) for turn in message["turns"]]
            assert all(turn.keys() == {"who", "text", "done"} for turn in message["turns"])

    def asks(self, **settings):
        self.send(type="start", **{"instructions": SHOPKEEPER, **settings})
        return self

    def starts(self, **settings):
        assert self.asks(**settings).gets() == {"type": "started"}
        return self

    def hears(self, item, content):
        """The sound of a new item."""
        assert self.gets() == {"type": "speaking", "item": item}
        assert self.gets() == content


@pytest.fixture
def call(page):  # noqa: F811
    """Call call() to open a page that wants a 即時通話."""
    return lambda **options: page(Caller, **options)


# --- the conversation


def test_the_ai_greets_and_both_sides_hear_each_other(router, call):  # noqa: F811
    one = call().starts()
    there = router.realtime.connection()
    there.wait_for(lambda: there.sent("response.create"))
    assert there.sent("response.create") == [{"type": "response.create"}]
    there.begins_answer()
    there.speaks("item_1", sound(0.2))
    one.hears("item_1", sound(0.2))
    there.speaks("item_1", sound(0.1))
    assert one.gets() == sound(0.1)   # the same item goes on
    there.ends_answer()
    one.speaks(1)
    there.wait_for(lambda: len(there.sound) == len(sound(1)))
    assert there.sound == sound(1)
    there.begins_answer()
    there.speaks("item_2", sound(0.3))
    one.hears("item_2", sound(0.3))


# --- the settings of the page


def settings_at(router):  # noqa: F811
    there = router.realtime.connection()
    there.wait_for(lambda: there.sent("session.update"))
    update, = there.sent("session.update")
    return update["session"]


def refused(router, one):  # noqa: F811
    """The end of a call that did not start. VCStage did not connect to the router."""
    end = one.gets()
    assert end["type"] == "ended" and re.search("[\u4e00-\u9fff]", end["message"])
    assert router.realtime.connections == [] and router.lists_asked == []
    return end


def test_openai_gets_the_sound_format_and_decides_when_the_user_is_ready(router, call):  # noqa: F811
    call().starts()
    session = settings_at(router)
    pcm = {"type": "audio/pcm", "rate": 24000}
    del session["instructions"]
    assert session == {"type": "realtime", "output_modalities": ["audio"], "audio": {
        "input": {"format": pcm, "transcription": {"languages": ["zh-tw", "en"]}, "turn_detection": {
            "type": "server_vad", "create_response": True, "interrupt_response": True}},
        "output": {"format": pcm, "voice": "marin"}}}
    assert router.realtime.connection().query == {"model": "vcr-auto"}   # no intent


@pytest.mark.parametrize("instructions", [None, "", " \n", 5, ["你是店長"]])
def test_without_instructions_the_page_gets_a_text_and_nothing_connects(router, call, instructions):  # noqa: F811
    end = refused(router, call().asks(instructions=instructions))
    assert end["code"] == "no_instructions" and "instructions" in end["message"]


def test_the_fixed_rules_come_before_the_words_of_the_student(router, call):  # noqa: F811
    call().starts()
    instructions = settings_at(router)["instructions"]
    rules, found, rest = instructions.partition(SHOPKEEPER)
    assert found and not rest
    for rule in ("台灣中文", "簡短", "複誦", "同意", "失敗", "照實說", "缺少", "問使用者"):
        assert rule in rules, rule


@pytest.mark.parametrize("starts, says", [
    ("- 先決定整通電話", ["角色和工作", "明白寫", "什麼語言", "除非也寫明可以換", "第一句話", "打招呼", "複誦", "失敗", "不代表你要說中文"]),
    ("- 沒有寫時", ["台灣中文", "「你是英文老師」", "不算"]),
    ("- 決定的語言優先", ["使用者說別的語言", "要求換語言", "不要跟著換", "角色和工作寫明可以換時才換"]),
    ("- 對方還沒說話", ["打招呼", "上面決定的語言"]),
], ids=["the language", "no language or only a role", "the user speaks another language", "the greeting"])
def test_the_ai_speaks_another_language_only_when_the_student_wrote_it(router, call, starts, says):  # noqa: F811
    teacher = "你是英文老師，請用英文和我聊天。"
    call().starts(instructions=teacher)
    rules, _, rest = settings_at(router)["instructions"].rpartition(teacher)
    assert rules and not rest   # the words of the student come last, and nothing changes them
    [rule] = [line for line in rules.splitlines() if line.startswith(starts)]
    assert [words for words in says if words not in rule] == []


def test_the_language_of_the_student_comes_before_the_usual_one(router, call):  # noqa: F811
    """The AI greeted in Chinese when the usual language came first (VC-616)."""
    call().starts()
    rules, _, _ = settings_at(router)["instructions"].partition(SHOPKEEPER)
    assert rules.index("明白寫了你用什麼語言說話") < rules.index("平常用台灣中文說話")
    assert rules.index("平常用台灣中文說話") < rules.index("- 對方還沒說話")


def test_without_a_greeting_the_ai_waits_for_the_user(router, call):  # noqa: F811
    one = call().starts(greeting=False)
    one.speaks(0.5)
    there = router.realtime.connection()
    there.wait_for(lambda: len(there.sound) == len(sound(0.5)))
    assert there.sent("response.create") == []


@pytest.mark.parametrize("greeting", ["no", 0, []])
def test_a_greeting_is_true_or_false(router, call, greeting):  # noqa: F811
    assert refused(router, call().asks(greeting=greeting))["code"] == "bad_request"


def test_the_page_can_choose_the_voice(router, call):  # noqa: F811
    call().starts(voice="cedar")
    assert settings_at(router)["audio"]["output"]["voice"] == "cedar"


@pytest.mark.parametrize("voice", ["Kore", "MARIN", 5, ["marin"]])
def test_an_unknown_voice_gives_the_names_that_work(router, call, voice):  # noqa: F811
    end = refused(router, call().asks(voice=voice))
    assert end["code"] == "unknown_voice"
    for name in ("alloy", "ash", "ballad", "coral", "echo", "sage", "shimmer", "verse", "marin", "cedar"):
        assert name in end["message"]


# --- the start


@pytest.mark.parametrize("answer", [{"type": "realtime"}, None])
def test_the_first_settings_that_openai_accepts_are_not_the_start(router, call, answer):  # noqa: F811
    router.realtime.starts = False
    one = call().asks()
    ours = settings_at(router)
    with pytest.raises(TimeoutError):   # OpenAI accepted only the settings of the router itself
        one.gets(0.3)
    there = router.realtime.connection()
    assert there.sent("response.create") == []
    there.says("session.updated", session=answer or ours)
    assert one.gets() == {"type": "started"}


@pytest.mark.parametrize("code", ["invalid_value", "voice_conversation_setting_refused"])
def test_refused_settings_do_not_count_as_connected(router, call, code):  # noqa: F811
    router.realtime.refuses_settings = code   # OpenAI, or the router. The connection stays open
    words, end = call().asks().ends()
    assert (words, end) == ([], {"type": "ended", "code": "failed", "message": ai.ERRORS["failed"][1]})
    there = router.realtime.connection()
    assert there.closed.wait(2) and there.sent("response.create") == []
    assert len(router.realtime.connections) == 1


def test_an_error_that_does_not_end_the_call_changes_nothing(router, call):  # noqa: F811
    one = call().starts()
    there = router.realtime.connection()
    there.begins_answer()
    there.error("voice_conversation_setting_refused", ROUTER_TEXT)
    there.speaks("item_1", sound(0.1))
    one.hears("item_1", sound(0.1))


# --- the user interrupts the AI


def truncated(there):
    return [(event["item_id"], event["content_index"], event["audio_end_ms"])
            for event in there.sent("conversation.item.truncate")]


def test_an_interruption_stops_the_page_and_tells_openai_how_much_it_played(router, call):  # noqa: F811
    one = call().starts()
    there = router.realtime.connection()
    late = there.begins_answer()
    there.speaks("item_1", sound(2))
    one.hears("item_1", sound(2))
    there.hears_user()
    there.speaks("item_1", sound(1), late)   # it was on its way: nobody may hear it
    assert one.gets() == {"type": "interrupted"}
    one.send(type="heard", item="item_1", ms=1234)
    there.wait_for(lambda: there.sent("conversation.item.truncate"))
    assert truncated(there) == [("item_1", 0, 1234)]
    there.begins_answer()
    there.speaks("item_2", sound(0.1))
    one.hears("item_2", sound(0.1))   # the next answer plays


def test_an_answer_that_is_complete_but_still_plays_can_be_interrupted(router, call):  # noqa: F811
    one = call().starts()
    there = router.realtime.connection()
    for item in ("item_1", "item_2"):   # OpenAI is faster than the sound
        there.begins_answer()
        there.speaks(item, sound(2))
        there.ends_answer()
        one.hears(item, sound(2))
    there.hears_user()
    assert one.gets() == {"type": "interrupted"}
    one.send(type="heard", item="item_1", ms=500)
    one.send(type="heard", item="item_2", ms=0)
    there.wait_for(lambda: len(there.sent("conversation.item.truncate")) == 2)
    assert truncated(there) == [("item_1", 0, 500), ("item_2", 0, 0)]


def test_nothing_is_cut_when_the_ai_does_not_speak_or_the_user_heard_all(router, call):  # noqa: F811
    one = call().starts()
    there = router.realtime.connection()
    there.begins_answer()
    there.speaks("item_1", sound(0.5))
    there.ends_answer()
    one.hears("item_1", sound(0.5))
    there.hears_user()
    assert one.gets() == {"type": "interrupted"}
    one.send(type="heard", item="item_1", ms=501)   # OpenAI refuses more than there is
    one.speaks(0.1)   # it comes after a truncate
    there.wait_for(lambda: there.sound)
    assert truncated(there) == []


# --- what the page may send


@pytest.mark.parametrize("message", [
    "text", "[]", '{"type": "response.create"}', '{"type": "session.update", "session": {"instructions": "x"}}',
    '{"type": "conversation.item.create", "item": {}}', '{"type": "start", "instructions": "again"}', b"\x00",
    '{"type": "heard"}', '{"type": "heard", "item": "other", "ms": 1}', '{"type": "heard", "item": ["item_1"], "ms": 1}',
    '{"type": "heard", "item": "item_1", "ms": -1}', '{"type": "heard", "item": "item_1", "ms": "1"}',
    '{"type": "heard", "item": "item_1", "ms": true}'])
def test_any_other_message_ends_the_call_and_does_not_reach_the_router(router, call, message):  # noqa: F811
    one = call().starts()
    there = router.realtime.connection()
    there.begins_answer()
    there.speaks("item_1", sound(1))
    one.hears("item_1", sound(1))
    one._socket.send(message)
    assert one.gets() == {"type": "ended", "code": "bad_request", "message": ai.ERRORS["bad_request"][1]}
    assert there.closed.wait(2)
    assert [event["type"] for event in there.events] == ["session.update", "response.create"]


@pytest.mark.parametrize("message", ["text", '{"type": "stop"}', '{"type": "heard", "item": "a", "ms": 1}', b"\x00\x00"])
def test_the_first_message_is_the_start(router, call, message):  # noqa: F811
    one = call()
    one._socket.send(message)
    assert refused(router, one)["code"] == "bad_request"


# --- the end


def test_the_user_hangs_up_while_the_ai_speaks(router, call):  # noqa: F811
    one = call().starts()
    there = router.realtime.connection()
    there.begins_answer()
    there.speaks("item_1", sound(1))
    one.hears("item_1", sound(1))
    one.send(type="stop")
    one.send(type="stop")
    assert one.ends() == ([], STOPPED)
    assert there.closed.wait(2)
    call().starts()   # at once


def test_to_hang_up_before_the_start_is_no_failure(router, call):  # noqa: F811
    router.realtime.starts = False
    one = call().asks()
    there = router.realtime.connection()
    one.send(type="stop")
    assert one.ends() == ([], STOPPED)
    assert there.closed.wait(2)


@pytest.mark.parametrize("leave", [Page.leaves, Page.is_lost])
@pytest.mark.parametrize("started", [True, False])
def test_when_the_page_leaves_the_connection_to_the_router_ends_at_once(router, call, leave, started):  # noqa: F811
    router.realtime.starts = started
    one = call().asks()
    if started:
        assert one.gets() == {"type": "started"}
        one.speaks(1)
    there = router.realtime.connection()
    leave(one)
    assert there.closed.wait(2)
    router.realtime.starts = True
    call().starts()   # the microphone is free
    assert len(router.realtime.connections) == 2


def test_when_vcstage_stops_the_connection_to_the_router_ends(router, vcstage):  # noqa: F811
    one = Caller(vcstage.port).starts()
    there = router.realtime.connection()
    vcstage.stops()
    assert there.closed.wait(2)
    vcstage.thread.join(5)
    assert not vcstage.thread.is_alive() and not ai.MICROPHONE.locked()
    one.leaves()


def test_a_lost_connection_to_the_router_ends_the_call_and_nothing_connects_again(router, call):  # noqa: F811
    one = call().starts()
    router.realtime.connection().drops()
    assert one.ends()[1]["code"] == "network"
    assert len(router.realtime.connections) == 1


def test_a_second_call_and_captions_are_busy_while_a_call_runs(router, call, page):  # noqa: F811
    one = call().starts()
    captions = page()
    captions.send(type="start")
    for other in (call().asks(), captions):
        assert other.ends()[1]["code"] == "busy"
    one.send(type="stop")
    one.ends()
    page().starts()


# --- the key and the model


@pytest.mark.parametrize("source, key", [("agent_builder", KEY), ("peas", LINKED_KEY)])
def test_the_key_is_the_one_of_the_agent_source(student, router, call, folder, source, key):  # noqa: F811
    student.links()
    (folder / "agent-source.json").write_text(json.dumps({"source": source}), encoding="utf-8")
    call().starts()
    there = router.realtime.connection()
    assert there.headers["authorization"] == f"Bearer {key}"
    assert not any(secret in there.address for secret in (KEY, LINKED_KEY))


def test_for_picked_models_it_uses_the_first_openai_model_of_the_list_for_calls(router, call):  # noqa: F811
    router.picked = True
    router.shelves["/v1/realtime"] = ["openrouter@fake/call", "openai@first", "openai@second"]
    call().starts()
    assert [there.query["model"] for there in router.realtime.connections] == ["vcr-auto", "openai@first"]
    asked, = router.lists_asked
    assert asked.path == "/v1/realtime/models"


def test_the_model_list_of_captions_is_not_the_one_of_calls(router, call, page):  # noqa: F811
    router.picked = True
    page().starts().leaves()
    router.realtime.connection(1).closed.wait(2)
    call().starts()
    assert router.realtime.connections[-1].query["model"] == "openai@fake-call-1"


# --- only this computer


def test_the_page_of_this_computer_can_connect(router, call, page):  # noqa: F811
    call(origin=f"http://127.0.0.1:{page.port}").starts().leaves()
    call().starts()   # a program without Origin: as for the other entries


@pytest.mark.parametrize("origin", ["https://example.com", "http://127.0.0.1:1", "null"])
def test_another_web_site_cannot_connect(router, call, origin):  # noqa: F811
    with pytest.raises(InvalidStatus) as refusal:
        call(origin=origin)
    assert refusal.value.response.status_code == 403
    assert router.realtime.connections == []


def test_another_computer_cannot_connect(router):  # noqa: F811
    with pytest.raises(WebSocketDenialResponse) as refusal:
        with another_computer().websocket_connect(ENTRY):
            pass
    assert (refusal.value.status_code, refusal.value.json()["code"]) == (403, "not_this_computer")
    assert router.realtime.connections == []


# --- 模擬模式


def test_the_mock_mode_speaks_without_a_key_and_without_the_router(router, call, monkeypatch):  # noqa: F811
    monkeypatch.setattr(server, "MOCK", True)
    server.ENV_FILE.unlink()
    one = call().starts()
    greeting = one.gets()
    assert greeting["type"] == "speaking"
    assert any(one.gets())   # not silence
    one.speaks(5)
    while (message := one.gets()) == greeting or isinstance(message, bytes):
        pass
    assert message["type"] == "speaking"   # it answers
    one.send(type="stop")
    while (message := one.gets()) != STOPPED:
        assert isinstance(message, bytes)
    assert router.realtime.connections == []


def test_the_mock_mode_can_wait_for_the_user(router, call, monkeypatch):  # noqa: F811
    monkeypatch.setattr(server, "MOCK", True)
    one = call().starts(greeting=False)
    with pytest.raises(TimeoutError):
        one.gets(0.3)
    assert refused(router, call().asks(voice="other"))["code"] == "unknown_voice"


# --- nothing stays


def test_no_sound_no_words_and_no_key_are_kept(router, call, tmp_path, monkeypatch, capfd, caplog):  # noqa: F811
    monkeypatch.setattr(server, "STAGE", tmp_path / "stage")
    monkeypatch.setattr(server, "AGENTS_FILE", tmp_path / "agents.json")
    before = {path: path.read_bytes() for path in tmp_path.rglob("*") if path.is_file()}
    caplog.set_level("DEBUG")
    one = call().starts()
    there = router.realtime.connection()
    one.speaks(1)
    there.wait_for(lambda: there.sound)
    there.begins_answer()
    there.speaks("item_1", sound(0.5))
    one.hears("item_1", sound(0.5))
    there.words("item_1", "只給這個網頁聽")
    there.user_words("user_1", "我的秘密")
    there.fails("upstream_error", ROUTER_TEXT)
    end = one.ends()[1]
    assert one.turns == [("ai", "只給這個網頁聽", True), ("user", "我的秘密", True)]
    assert {path: path.read_bytes() for path in tmp_path.rglob("*") if path.is_file()} == before
    # websockets.server and .client have the lines of the fake router and of the page of this test. Those of VCStage are not there.
    said = str(end).join([*capfd.readouterr(), *(record.getMessage() for record in caplog.records
                                                 if record.name not in ("websockets.server", "websockets.client"))])
    piece = base64.b64encode(sound(0.1)).decode()[:60]
    assert not any(secret in said for secret in (KEY, LINKED_KEY, ROUTER_TEXT, "只給這個網頁聽", "我的秘密", SHOPKEEPER, piece))
    assert not any(KEY in record.getMessage() for record in caplog.records if record.name == "websockets.client")
