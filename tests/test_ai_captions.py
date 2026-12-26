"""WebSocket /api/ai/captions: 即時字幕, words while a person speaks (docs/adr/0015). The router is a local fake.

VCStage runs on a real local socket, and the test is the page. It sends its settings first, then the sound, then a stop:
that is what stage/ai.js does (test_ai_captions_page.py).
"""

import array
import base64
import json
import threading
import time
from types import SimpleNamespace

import pytest
import requests
import uvicorn
from clients import another_computer
from fake_router import KEY, ROUTER_TEXT, router, write_key  # noqa: F401 (router is a fixture)
from fake_router_oauth import LINKED_KEY
from starlette.testclient import WebSocketDenialResponse
from test_link_router import student  # noqa: F401 (a fixture)
from websockets.exceptions import ConnectionClosed, InvalidStatus
from websockets.sync.client import connect
from window_project import folder  # noqa: F401 (a fixture)

from shell import ai, ai_captions, server

ENTRY = "/api/ai/captions"
STOPPED = {"type": "ended", "code": "stopped", "message": "即時字幕停止了。"}


def sound(seconds, loud=True):
    """PCM16, 24 kHz, one channel."""
    value = 6000 if loud else 20
    return array.array("h", [value, -value] * round(seconds * 12000)).tobytes()


class Page:
    entry = ENTRY   # another live function has a page of its own: test_ai_call.py

    def __init__(self, port, origin=None):
        self._socket = connect(f"ws://127.0.0.1:{port}{self.entry}", origin=origin, close_timeout=1, max_size=None,
                               proxy=None).__enter__()

    def send(self, **message):
        self._socket.send(json.dumps(message))

    def speaks(self, seconds, loud=True):
        """The sound goes out in parts of 0.1 s, as from ai.js."""
        content = sound(seconds, loud)
        for start in range(0, len(content), 4800):
            self._socket.send(content[start:start + 4800])

    def gets(self, timeout=5):
        return json.loads(self._socket.recv(timeout))

    def starts(self):
        self.send(type="start")
        assert self.gets() == {"type": "started"}
        return self

    def words(self):
        message = self.gets()
        assert message.pop("type") == "words", message
        return message["text"], message["draft"]

    def ends(self):
        """All words until the end, and the end. After it, VCStage closes the connection."""
        words = []
        while (message := self.gets(10))["type"] != "ended":
            words.append((message["text"], message["draft"]))
        with pytest.raises(ConnectionClosed):
            self._socket.recv(5)
        return words, message

    def leaves(self):
        self._socket.close()

    def is_lost(self):
        """The browser stopped, without a close."""
        self._socket.close_socket()


@pytest.fixture
def vcstage(router, folder):  # noqa: F811
    """VCStage on a real local socket: port, thread and stops(). With `folder`, no test reads the key of a real 連結."""
    running = uvicorn.Server(uvicorn.Config(server.app, host="127.0.0.1", port=0, lifespan="off", log_level="warning",
                                            timeout_graceful_shutdown=1))
    thread = threading.Thread(target=running.run, daemon=True)
    thread.start()
    deadline = time.monotonic() + 5
    while not running.started and time.monotonic() < deadline:
        time.sleep(0.01)

    def stops():
        running.should_exit = True
    yield SimpleNamespace(port=running.servers[0].sockets[0].getsockname()[1], thread=thread, stops=stops)
    stops()
    thread.join(5)


@pytest.fixture
def page(vcstage):
    """Call page() to open the captions in a browser on this computer."""
    pages = []

    def open_page(kind=Page, **options):
        pages.append(kind(vcstage.port, **options))
        return pages[-1]

    open_page.port = vcstage.port
    yield open_page
    for one in pages:
        one.leaves()


@pytest.fixture
def time_passes(monkeypatch):
    """Call it with seconds: the clock of 即時字幕 goes on."""
    passed = [0.0]
    monkeypatch.setattr(ai_captions, "clock", lambda: time.monotonic() + passed[0])

    def go_on(seconds):
        passed[0] += seconds
    return go_on


# --- the words


def test_words_appear_while_the_person_speaks_and_the_final_text_replaces_them(router, page):  # noqa: F811
    one = page().starts()
    one.speaks(1)
    there = router.realtime.connection()
    there.words("item_1", "我要一晚")
    assert one.words() == ("", "我要一晚")
    there.words("item_1", "芋圓")
    assert one.words() == ("", "我要一晚芋圓")
    there.final("item_1", "我要一碗芋圓。")
    assert one.words() == ("我要一碗芋圓。", "")
    there.words("item_2", "還要")
    assert one.words() == ("我要一碗芋圓。", "還要")
    there.wait_for(lambda: there.sound == sound(1))   # the words do not wait for the sound


def test_the_order_is_right_when_the_second_part_is_final_first(router, page):  # noqa: F811
    one = page().starts()
    there = router.realtime.connection()
    for count in (1, 2):
        one.speaks(0.5)
        one.speaks(1, loud=False)
        there.committed(count)
    there.final("item_2", "第二句。")
    assert one.words() == ("", "第二句。")   # it can still move, so it is not in text yet
    there.words("item_1", "第一")
    assert one.words() == ("", "第一第二句。")
    there.final("item_1", "第一句。")
    assert one.words() == ("第一句。第二句。", "")


def test_parts_with_english_get_a_space_between_them(router, page):  # noqa: F811
    one = page().starts()
    there = router.realtime.connection()
    for item, text in (("a", " Hello."), ("b", "How are you?"), ("c", "你好"), ("d", "OK")):
        there.final(item, text)
        last = one.words()
    assert last == ("Hello. How are you?你好OK", "")


def test_a_part_that_the_router_cannot_read_does_not_hold_the_next_one(router, page):  # noqa: F811
    one = page().starts()
    there = router.realtime.connection()
    there.words("a", "聽不清楚")
    one.words()
    there.says("conversation.item.input_audio_transcription.failed", item_id="a", error={"message": ROUTER_TEXT})
    assert one.words() == ("聽不清楚", "")
    there.final("b", "第二句。")
    assert one.words() == ("聽不清楚第二句。", "")


# --- the session at the router


def test_the_session_has_the_languages_the_sound_format_and_no_turn_detection(router, page):  # noqa: F811
    page().starts()
    there = router.realtime.connection()
    assert there.query == {"model": "vcr-auto", "intent": "transcription"}
    update, = there.sent("session.update")
    assert update["session"] == {"type": "transcription", "audio": {"input": {
        "format": {"type": "audio/pcm", "rate": 24000},
        "transcription": {"languages": ["zh-tw", "en"]},
        "turn_detection": None}}}


def test_a_pause_ends_a_part(router, page):  # noqa: F811
    one = page().starts()
    there = router.realtime.connection()
    one.speaks(3)
    one.speaks(0.3, loud=False)   # a breath
    one.speaks(1)
    there.wait_for(lambda: len(there.sound) == len(sound(4.3)))
    assert there.items == []
    one.speaks(5, loud=False)
    there.committed(1)
    there.wait_for(lambda: len(there.sound) == len(sound(9.3)))
    assert len(there.items) == 1   # the silence after it is not one more part


def test_without_a_pause_a_part_ends_at_a_fixed_time(router, page):  # noqa: F811
    one = page().starts()
    there = router.realtime.connection()
    one.speaks(14.9)
    there.wait_for(lambda: len(there.sound) == len(sound(14.9)))
    assert there.items == []
    one.speaks(15.1)
    there.committed(2)


def test_a_part_in_a_low_voice_also_ends(router, page):  # noqa: F811
    one = page().starts()
    one.speaks(15, loud=False)
    router.realtime.connection().committed(1)


# --- the stop


def test_after_the_stop_the_last_part_still_comes(router, page):  # noqa: F811
    one = page().starts()
    there = router.realtime.connection()
    one.speaks(1)
    there.words("item_1", "再見")
    assert one.words() == ("", "再見")
    one.send(type="stop")
    there.committed(1)
    there.final("item_1", "再見！")
    assert one.ends() == ([("再見！", "")], STOPPED)
    assert there.closed.wait(2)


def test_the_stop_waits_for_an_earlier_part_and_for_the_last_one(router, page):  # noqa: F811
    one = page().starts()
    there = router.realtime.connection()
    one.speaks(1)
    one.speaks(1, loud=False)
    there.committed(1)
    one.speaks(0.03)   # shorter than the router takes
    one.send(type="stop")
    one.send(type="stop")
    there.committed(2)
    after = there.events[-2::-1]
    last = [base64.b64decode(event["audio"]) for event in after if event["type"] == "input_audio_buffer.append"]
    assert len(b"".join(last)) >= len(sound(0.1))
    there.final("item_2", "第二句。")
    assert one.words() == ("", "第二句。")
    assert not there.closed.wait(0.3)
    there.final("item_1", "第一句。")
    assert one.ends() == ([("第一句。第二句。", "")], STOPPED)
    assert len(there.items) == 2


def test_a_stop_without_new_sound_ends_at_once(router, page):  # noqa: F811
    one = page().starts()
    one.send(type="stop")
    assert one.ends() == ([], STOPPED)
    assert router.realtime.connection().items == []


def test_the_wait_after_the_stop_has_a_limit_and_the_draft_stays(router, page, time_passes):  # noqa: F811
    one = page().starts()
    there = router.realtime.connection()
    one.speaks(1)
    there.words("item_1", "還沒說完")
    one.words()
    one.send(type="stop")
    there.committed(1)
    assert not there.closed.wait(0.3)
    time_passes(ai_captions.STOP_SECONDS)
    assert one.ends() == ([("還沒說完", "")], STOPPED)
    assert there.closed.wait(2)


def test_a_connection_that_ends_after_the_stop_is_still_a_stop(router, page):  # noqa: F811
    one = page().starts()
    one.speaks(1)
    one.send(type="stop")
    there = router.realtime.connection()
    there.committed(1)
    there.drops()
    assert one.ends() == ([], STOPPED)


def test_a_stop_before_the_start_is_no_failure(router, page):  # noqa: F811
    router.realtime.starts = False
    one = page()
    one.send(type="start")
    there = router.realtime.connection()
    one.send(type="stop")
    assert one.ends() == ([], STOPPED)
    assert there.closed.wait(2)


# --- the page goes away


@pytest.mark.parametrize("leave", [Page.leaves, Page.is_lost])
@pytest.mark.parametrize("started", [True, False])
def test_when_the_page_leaves_the_connection_to_the_router_ends_at_once(router, page, leave, started):  # noqa: F811
    router.realtime.starts = started
    one = page()
    one.send(type="start")
    if started:
        assert one.gets() == {"type": "started"}
        one.speaks(1)
    there = router.realtime.connection()
    leave(one)
    assert there.closed.wait(2)
    assert len(router.realtime.connections) == 1


# --- a start that fails, and a connection that ends. The text for each reason is the next ticket.


@pytest.mark.parametrize("router_code, code", [("upstream_busy", "too_many"), ("something_new", "failed")])
def test_connected_is_not_started_the_router_can_still_refuse(router, page, router_code, code):  # noqa: F811
    router.realtime.refuses = router_code
    one = page()
    one.send(type="start")
    words, end = one.ends()
    assert (words, end["code"]) == ([], code) and end["message"]
    assert ROUTER_TEXT not in str(end)


@pytest.mark.parametrize("answer", [{"type": "transcription"}, None])
def test_it_starts_only_when_the_settings_of_vcstage_are_accepted(router, page, answer):  # noqa: F811
    router.realtime.starts = False
    one = page()
    one.send(type="start")
    there = router.realtime.connection()
    there.wait_for(lambda: there.sent("session.update"))
    with pytest.raises(TimeoutError):   # OpenAI accepted only the name of the model
        one.gets(0.5)
    there.says("session.updated", session=answer or there.sent("session.update")[0]["session"])
    assert one.gets() == {"type": "started"}


def test_it_also_starts_with_a_router_that_sends_no_settings_of_its_own(router, page):  # noqa: F811
    router.realtime.names_model = False
    page().starts()


def test_refused_settings_are_a_failure_before_the_start(router, page):  # noqa: F811
    router.realtime.refuses_settings = "invalid_value"
    one = page()
    one.send(type="start")
    words, end = one.ends()
    assert (words, end) == ([], {"type": "ended", "code": "failed", "message": ai.ERRORS["failed"][1]})
    assert router.realtime.connection().closed.wait(2)
    assert len(router.realtime.connections) == 1


def test_a_start_without_an_answer_has_a_limit(router, page, monkeypatch):  # noqa: F811
    monkeypatch.setattr(ai_captions, "START_SECONDS", 0.5)
    router.realtime.starts = False
    one = page()
    one.send(type="start")
    assert one.ends()[1]["code"] == "time_limit"
    assert router.realtime.connection().closed.wait(2)


def test_the_words_stay_when_the_connection_is_lost(router, page):  # noqa: F811
    one = page().starts()
    there = router.realtime.connection()
    there.words("item_1", "說到一半")
    one.words()
    there.drops()
    words, end = one.ends()
    assert (words, end["code"]) == ([("說到一半", "")], "network")


def test_an_error_that_does_not_end_the_session_changes_nothing(router, page):  # noqa: F811
    one = page().starts()
    there = router.realtime.connection()
    there.error("some_warning", ROUTER_TEXT)
    there.words("item_1", "還在")
    assert one.words() == ("", "還在")


@pytest.mark.parametrize("message", ["text", "[]", '{"type": "other"}', b"\x00"])
def test_a_page_that_does_not_send_a_start_gets_bad_request(router, page, message):  # noqa: F811
    one = page()
    one._socket.send(message)
    assert one.ends()[1]["code"] == "bad_request"
    assert router.realtime.connections == []


def test_the_key_and_the_sound_do_not_follow_a_redirect(router, page):  # noqa: F811
    router.realtime.redirects = "/v1/realtime?other=1"
    one = page()
    one.send(type="start")
    assert one.ends()[1]["code"] == "failed"
    assert router.realtime.connections == []


# --- the key


def choose(folder, source):  # noqa: F811
    (folder / "agent-source.json").write_text(f'{{"source": "{source}"}}', encoding="utf-8")


def test_with_agent_builder_the_key_is_the_one_in_env(student, router, page, folder):  # noqa: F811
    student.links()
    choose(folder, "agent_builder")
    page().starts()
    there = router.realtime.connection()
    assert there.headers["authorization"] == f"Bearer {KEY}"
    assert KEY not in there.address


def test_with_peas_the_key_is_the_linked_one(student, router, page):  # noqa: F811
    student.links()
    page().starts()
    there = router.realtime.connection()
    assert there.headers["authorization"] == f"Bearer {LINKED_KEY}"
    assert LINKED_KEY not in there.address


def test_without_a_key_the_page_says_so(router, page):  # noqa: F811
    server.ENV_FILE.unlink()
    one = page()
    one.send(type="start")
    assert one.ends()[1]["code"] == "key_missing"
    assert router.realtime.connections == []


# --- only this computer


def test_the_page_of_this_computer_can_connect(router, page):  # noqa: F811
    one = page(origin=f"http://127.0.0.1:{page.port}").starts()
    one.leaves()
    page().starts()   # a program without Origin: as for the other entries


@pytest.mark.parametrize("origin", ["https://example.com", "http://127.0.0.1:1", "null"])
def test_another_web_site_cannot_connect(router, page, origin):  # noqa: F811
    with pytest.raises(InvalidStatus) as refused:
        page(origin=origin)
    assert refused.value.response.status_code == 403
    assert router.realtime.connections == []


@pytest.mark.parametrize("path", [ENTRY, "/stage/index.html", "/"])
def test_another_computer_cannot_connect(router, path):  # noqa: F811
    with pytest.raises(WebSocketDenialResponse) as refused:
        with another_computer().websocket_connect(path):
            pass
    assert (refused.value.status_code, refused.value.json()["code"]) == (403, "not_this_computer")
    assert router.realtime.connections == []


# --- 模擬模式


def test_the_mock_mode_gives_words_without_a_key_and_without_the_router(router, page, monkeypatch):  # noqa: F811
    monkeypatch.setattr(server, "MOCK", True)
    server.ENV_FILE.unlink()
    one = page().starts()
    one.speaks(1)
    text, draft = one.words()
    assert text == "" and draft and "這是模擬模式的字幕。".startswith(draft)
    one.send(type="stop")
    words, end = one.ends()
    assert (words[-1], end) == (("這是模擬模式的字幕。", ""), STOPPED)
    assert router.realtime.connections == []


# --- nothing stays, and VCStage goes on


def test_no_sound_and_no_words_are_kept(router, page, tmp_path, monkeypatch, capfd, caplog):  # noqa: F811
    monkeypatch.setattr(server, "STAGE", tmp_path / "stage")
    monkeypatch.setattr(server, "AGENTS_FILE", tmp_path / "agents.json")
    before = {path: path.read_bytes() for path in tmp_path.rglob("*") if path.is_file()}
    caplog.set_level("DEBUG")
    one = page().starts()
    there = router.realtime.connection()
    one.speaks(1)
    there.wait_for(lambda: there.sound)
    there.words("item_1", "只給這個網頁看")
    one.words()
    one.send(type="stop")
    there.committed(1)
    there.final("item_1", "只給這個網頁看")
    one.ends()
    assert {path: path.read_bytes() for path in tmp_path.rglob("*") if path.is_file()} == before
    # The websockets logger also has the lines of the fake router and of this page. Those of VCStage are not there.
    said = "".join([*capfd.readouterr(), *(record.getMessage() for record in caplog.records
                                           if record.name not in ("websockets.server", "websockets.client"))])
    assert "只給這個網頁看" not in said and KEY not in said
    assert not any(KEY in record.getMessage() for record in caplog.records if record.name == "websockets.client")


def test_vcstage_answers_other_requests_while_captions_run(router, page):  # noqa: F811
    from requests import get
    router.realtime.starts = False
    starting = page()
    starting.send(type="start")
    router.realtime.connection()
    running_from = time.monotonic()
    assert requests.get(f"http://127.0.0.1:{page.port}/", timeout=5).status_code == 200
    assert time.monotonic() - running_from < 2
