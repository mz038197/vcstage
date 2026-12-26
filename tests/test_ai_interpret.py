"""WebSocket /api/ai/interpret: 即時口譯, one language in and another one out (VC-600). The router is a local fake.

As in test_ai_captions.py, the test is the page: it sends a start, then the sound, then a stop. It gets the translated sound
as binary messages (PCM16, 24 kHz, one channel) and all the translated text so far. test_ai_interpret_page.py tests stage/ai.js.
"""

import asyncio
import base64
import json
import threading
import time

import pytest
import test_ai_captions
from clients import another_computer
from fake_router import KEY, ROUTER_TEXT, router  # noqa: F401 (router is a fixture)
from fake_router_oauth import LINKED_KEY
from starlette.testclient import WebSocketDenialResponse
from starlette.websockets import WebSocket
from test_ai_captions import choose, page as browser_page, sound, vcstage  # noqa: F401 (two fixtures)
from test_link_router import student  # noqa: F401 (a fixture)
from websockets.exceptions import ConnectionClosed, InvalidStatus
from window_project import folder  # noqa: F401 (a fixture)

from shell import ai_interpret, server

ENTRY = "/api/ai/interpret"
STOPPED = {"type": "ended", "code": "stopped", "message": "即時口譯停止了。"}


class Page(test_ai_captions.Page):
    entry = ENTRY

    def words(self):
        message = self.gets()
        assert message.pop("type") == "words", message
        return message

    def sound(self):
        part = self._socket.recv(5)
        assert isinstance(part, bytes), part
        return part

    def ends(self):
        """The texts until the end, and the end. After it, VCStage closes the connection."""
        texts = []
        while isinstance(part := self._socket.recv(10), bytes) or (message := json.loads(part))["type"] != "ended":
            if isinstance(part, str):
                texts.append(message["text"])
        with pytest.raises(ConnectionClosed):
            self._socket.recv(5)
        return texts, message


@pytest.fixture
def page(browser_page):  # noqa: F811
    """Call page() to open 即時口譯 in a browser on this computer."""
    return lambda **options: browser_page(Page, **options)


@pytest.fixture
def time_passes(monkeypatch):
    """Call it with seconds: the clock of 即時口譯 goes on."""
    passed = [0.0]
    monkeypatch.setattr(ai_interpret, "clock", lambda: time.monotonic() + passed[0])

    def go_on(seconds):
        passed[0] += seconds
    return go_on


# --- the translation


def test_the_page_gets_all_the_translated_text_so_far(router, page):  # noqa: F811
    one = page().starts()
    one.speaks(1)
    there = router.realtime.connection()
    there.translates_text("Welcome")
    assert one.words() == {"text": "Welcome", "original": ""}
    there.translates_text(" to Jiufen.")
    assert one.words() == {"text": "Welcome to Jiufen.", "original": ""}
    there.wait_for(lambda: there.sound == sound(1))


def test_the_router_gets_the_silence_too(router, page):  # noqa: F811
    """Without it, the AI service puts the sound before and after the silence together."""
    one = page().starts()
    silence = bytes(4800)
    for _ in range(5):
        one._socket.send(silence)
    there = router.realtime.connection()
    there.wait_for(lambda: there.sound == silence * 5)


def test_the_router_gets_the_language_and_nothing_that_turns_on_the_original_words(router, page):  # noqa: F811
    page().starts()
    there = router.realtime.connection()
    assert there.address.split("?")[0] == "/v1/realtime/translations"
    assert there.query == {"model": "vcr-auto"}
    there.wait_for(lambda: there.sent("session.update"))   # the start can come first: the router answers its own settings too
    update, = there.sent("session.update")
    assert update["session"] == {"audio": {"input": {"transcription": None}, "output": {"language": "en"}}}


def test_the_translated_sound_and_text_come_in_the_order_of_the_router(router, page):  # noqa: F811
    one = page().starts()
    there = router.realtime.connection()
    there.translates_sound(b"\x01\x00\x02\x00")
    there.translates_text("Hi")
    there.translates_sound(b"\x03\x00")
    assert [one.sound(), one.words()["text"], one.sound()] == [b"\x01\x00\x02\x00", "Hi", b"\x03\x00"]


def test_one_long_part_of_the_sound_arrives(router, page):  # noqa: F811
    one = page().starts()
    long = sound(60)   # more than 1 MiB, the default limit of the WebSocket library
    router.realtime.connection().translates_sound(long)
    assert one.sound() == long


def test_vcstage_reads_the_router_also_when_the_page_takes_nothing(router, page, monkeypatch):  # noqa: F811
    """The router ends a translation when more than 8 MB wait for VCStage."""
    goes_on, send = threading.Event(), WebSocket.send_bytes

    async def waits(self, part):   # not a page that does not read: Windows can hold more than 100 MB for it
        while not goes_on.is_set():
            await asyncio.sleep(0.01)
        await send(self, part)

    monkeypatch.setattr(WebSocket, "send_bytes", waits)
    one = page().starts()
    there = router.realtime.connection()
    part = sound(5)
    count = 50   # 12 MB, 16 MB in base64
    sending = threading.Thread(target=lambda: [there.translates_sound(part) for _ in range(count)], daemon=True)
    sending.start()
    sending.join(10)
    assert not sending.is_alive() and there.is_read()
    goes_on.set()
    there.translates_text("the end")
    assert all(one.sound() == part for _ in range(count))
    assert one.words()["text"] == "the end"


# --- the stop


def test_after_the_stop_the_last_sound_and_the_last_text_still_come(router, page):  # noqa: F811
    router.realtime.answers_close = False
    one = page().starts()
    there = router.realtime.connection()
    one.speaks(1)
    one.send(type="stop")
    there.wait_for(lambda: there.sent("session.close"))
    assert there.events[-1] == {"type": "session.close"} and there.sound == sound(1)
    there.translates_sound(b"\x01\x00")
    there.translates_text("Goodbye.")
    assert (one.sound(), one.words()["text"]) == (b"\x01\x00", "Goodbye.")
    assert not there.closed.wait(0.3)   # VCStage waits for session.closed
    there.translates_sound(b"\x02\x00")
    there.ends()
    assert one.sound() == b"\x02\x00"
    assert one.ends() == ([], STOPPED)
    assert there.closed.wait(2)


def test_two_stops_send_one_close(router, page):  # noqa: F811
    router.realtime.answers_close = False
    one = page().starts()
    there = router.realtime.connection()
    one.send(type="stop")
    one.send(type="stop")
    there.wait_for(lambda: there.sent("session.close"))
    there.ends()
    assert one.ends() == ([], STOPPED)
    assert len(there.sent("session.close")) == 1


def test_the_wait_after_the_stop_has_a_limit(router, page, time_passes):  # noqa: F811
    router.realtime.answers_close = False
    one = page().starts()
    there = router.realtime.connection()
    one.send(type="stop")
    there.wait_for(lambda: there.sent("session.close"))
    time_passes(ai_interpret.STOP_SECONDS - 1)
    assert not there.closed.wait(0.5)
    time_passes(1)
    assert one.ends() == ([], STOPPED)
    assert there.closed.wait(2)


def test_a_connection_that_is_lost_after_the_stop_is_still_a_stop(router, page):  # noqa: F811
    router.realtime.answers_close = False
    one = page().starts()
    there = router.realtime.connection()
    one.send(type="stop")
    there.wait_for(lambda: there.sent("session.close"))
    there.drops()
    assert one.ends() == ([], STOPPED)


def test_a_stop_before_the_start_is_no_failure(router, page):  # noqa: F811
    router.realtime.starts = router.realtime.names_model = False
    one = page()
    one.send(type="start")
    there = router.realtime.connection()
    one.send(type="stop")
    assert one.ends() == ([], STOPPED)
    assert there.closed.wait(2)


# --- the page or VCStage goes away


@pytest.mark.parametrize("leave", [Page.leaves, Page.is_lost])
@pytest.mark.parametrize("started", [True, False])
def test_when_the_page_leaves_the_connection_to_the_router_ends_at_once(router, page, leave, started):  # noqa: F811
    router.realtime.starts = router.realtime.names_model = started
    one = page()
    one.send(type="start")
    if started:
        assert one.gets() == {"type": "started"}
        one.speaks(1)
    there = router.realtime.connection()
    leave(one)
    assert there.closed.wait(2)
    assert len(router.realtime.connections) == 1


def test_when_the_page_leaves_after_the_stop_vcstage_does_not_wait_for_the_last_part(router, page):  # noqa: F811
    router.realtime.answers_close = False
    one = page().starts()
    there = router.realtime.connection()
    one.send(type="stop")
    there.wait_for(lambda: there.sent("session.close"))
    one.leaves()   # the second stop of the user
    assert there.closed.wait(2)


def test_when_vcstage_stops_the_connection_to_the_router_ends_at_once(router, page, vcstage):  # noqa: F811
    page().starts()
    there = router.realtime.connection()
    assert not there.closed.wait(0.3)
    vcstage.stops()
    assert there.closed.wait(2)


# --- the start


@pytest.mark.parametrize("same_form", [True, False])
def test_it_starts_when_the_ai_service_has_the_settings_of_vcstage(router, page, same_form):  # noqa: F811
    router.realtime.starts, router.realtime.names_model = False, False
    one = page()
    one.send(type="start")
    there = router.realtime.connection()
    there.wait_for(lambda: there.sent("session.update"))
    there.says("session.created", session={"type": "translation"})
    with pytest.raises(TimeoutError):   # connected is not started
        one.gets(0.5)
    if same_form:   # English is also what the router itself asks for, so its answer is enough
        there.says("session.updated", session=there.first_settings)
    else:             # an answer in another form: the second one is the answer to VCStage
        there.says("session.updated", session={})
        with pytest.raises(TimeoutError):
            one.gets(0.5)
        there.says("session.updated", session={})
    assert one.gets() == {"type": "started"}


def test_a_start_without_an_answer_has_a_limit(router, page, monkeypatch):  # noqa: F811
    monkeypatch.setattr(ai_interpret, "START_SECONDS", 0.5)
    router.realtime.starts = router.realtime.names_model = False
    one = page()
    one.send(type="start")
    assert one.ends()[1]["code"] == "time_limit"
    assert router.realtime.connection().closed.wait(2)


def test_an_error_that_does_not_end_the_session_changes_nothing(router, page):  # noqa: F811
    one = page().starts()
    there = router.realtime.connection()
    there.error("some_warning", ROUTER_TEXT)
    there.translates_text("still here")
    assert one.words()["text"] == "still here"


# --- the key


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


@pytest.mark.parametrize("message", [{"type": "sound"}, {"type": "session.update"}, {"type": "start"}, {}])
def test_a_message_that_is_not_in_the_list_ends_it_with_a_reason(router, page, message):  # noqa: F811
    one = page().starts()
    one.send(**message)
    assert one.ends()[1]["code"] == "bad_request"
    there = router.realtime.connection()
    assert there.closed.wait(2)
    assert [event["type"] for event in there.events] == ["session.update"]   # the router did not get it


# --- only this computer


def test_the_page_of_this_computer_can_connect(router, page, vcstage):  # noqa: F811
    page(origin=f"http://127.0.0.1:{vcstage.port}").starts()


@pytest.mark.parametrize("origin", ["https://example.com", "http://127.0.0.1:1", "null"])
def test_another_web_site_cannot_connect(router, page, origin):  # noqa: F811
    with pytest.raises(InvalidStatus) as refused:
        page(origin=origin)
    assert refused.value.response.status_code == 403
    assert router.realtime.connections == []


def test_another_computer_cannot_connect(router):  # noqa: F811
    with pytest.raises(WebSocketDenialResponse) as refused:
        with another_computer().websocket_connect(ENTRY):
            pass
    assert (refused.value.status_code, refused.value.json()["code"]) == (403, "not_this_computer")
    assert router.realtime.connections == []


# --- 模擬模式


def test_the_mock_mode_gives_a_translation_without_a_key_and_without_the_router(router, page, monkeypatch):  # noqa: F811
    monkeypatch.setattr(server, "MOCK", True)
    server.ENV_FILE.unlink()
    one = page().starts()
    one.speaks(1)
    first = one.words()
    assert first["text"] and "This is a translation of the mock mode.".startswith(first["text"]) and first["original"] == ""
    one.send(type="stop")
    words, end = one.ends()
    assert (words[-1], end) == ("This is a translation of the mock mode.", STOPPED)
    assert router.realtime.connections == [] and router.lists_asked == []


# --- nothing stays


def test_no_sound_no_words_and_no_key_are_kept(router, page, tmp_path, monkeypatch, capfd, caplog):  # noqa: F811
    monkeypatch.setattr(server, "STAGE", tmp_path / "stage")
    before = {path: path.read_bytes() for path in tmp_path.rglob("*") if path.is_file()}
    caplog.set_level("DEBUG")
    one = page().starts()
    there = router.realtime.connection()
    one.speaks(1)
    there.wait_for(lambda: there.sound)
    there.translates_text("only for this page")
    there.translates_sound(sound(0.1))
    one.words()
    one.send(type="stop")
    one.ends()
    assert {path: path.read_bytes() for path in tmp_path.rglob("*") if path.is_file()} == before
    # The websockets loggers also have the lines of the fake router and of this page. Those of VCStage are not there.
    said = "".join([*capfd.readouterr(), *(record.getMessage() for record in caplog.records
                                           if record.name not in ("websockets.server", "websockets.client"))])
    spoken = [base64.b64encode(part).decode()[:40] for part in (sound(0.1), sound(1))]
    assert not any(secret in said for secret in ("only for this page", KEY, *spoken))
    assert not any(KEY in record.getMessage() for record in caplog.records if record.name == "websockets.client")
