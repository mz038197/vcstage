"""POST /api/ai/speak: 朗讀, a text of the page as an AI voice (docs/adr/0012). The router is a local fake."""

import io
import json
import threading
import wave

import pytest
from clients import another_computer, this_computer
from fake_router import KEY, ROUTER_TEXT, refusal, router, write_key  # noqa: F401 (router is a fixture)

from shell import ai, server

SOUND = bytes.fromhex("52494646 2c000000 57415645 666d7420 10000000 01000100 c05d0000 80bb0000 02001000"   # RIFF ... WAVEfmt
                      "64617461 08000000 01020304 05060708")


@pytest.fixture(autouse=True)
def sound(router):  # noqa: F811
    router.answers(SOUND, content_type="audio/wav")


def speak(text="歡迎來到九份", browser=None, **more):
    return (browser or this_computer()).post("/api/ai/speak", json={"text": text, **more})


def error(response):
    assert set(response.json()) == {"error", "code"}
    return response.status_code, response.json()["code"], response.json()["error"]


def test_the_page_gets_the_sound_of_the_text(router):  # noqa: F811
    response = speak()
    assert (response.status_code, response.headers["content-type"], response.content) == (200, "audio/wav", SOUND)
    request, = router.received
    assert (request.path, request.headers["authorization"]) == ("/v1/audio/speech", f"Bearer {KEY}")
    assert request.json == {"model": "vcr-auto", "input": "歡迎來到九份", "voice": "Kore", "response_format": "wav"}


def test_the_page_can_choose_the_voice_and_the_tone(router):  # noqa: F811
    assert speak(voice="Puck", tone="像海盜一樣大聲").status_code == 200
    assert speak(voice=None, tone="").status_code == 200
    chosen, plain = (request.json for request in router.received)
    assert (chosen["voice"], chosen["instructions"]) == ("Puck", "像海盜一樣大聲")
    assert plain["voice"] == "Kore" and "instructions" not in plain


# --- what VCStage refuses by itself. The similar request that passes is speak() above.


def test_an_unknown_voice_gets_the_list_of_voices(router):  # noqa: F811
    assert error(speak(voice="海盜")) == (400, "unknown_voice", "沒有「海盜」這個聲音。可以用：Kore、Puck、Charon、Aoede。")
    assert router.received == []


def test_a_text_has_at_most_1000_characters(router):  # noqa: F811
    assert speak("念" * 1000).status_code == 200
    assert error(speak("念" * 1001)) == (413, "too_long", "要念的文字太長了，最多 1000 字。")
    assert error(speak(tone="慢" * 1001))[:2] == (413, "too_long")
    assert len(router.received) == 1


@pytest.mark.parametrize("text", ["", " \n　"])
def test_an_empty_text_is_refused(router, text):  # noqa: F811
    assert error(speak(text)) == (400, "empty_text", "沒有要念的文字。")
    assert router.received == []


@pytest.mark.parametrize("body", [b"", b"{", b"[]", b"\xff", b"{}", b'{"text": 5}', b'{"text": "a", "voice": 5}',
                                  b'{"text": "a", "tone": ["b"]}'])
def test_a_wrong_body_also_gets_an_error_with_a_code(router, body):  # noqa: F811
    assert error(this_computer().post("/api/ai/speak", content=body))[:2] == (400, "bad_request")
    assert router.received == []


def test_another_computer_cannot_use_it(router):  # noqa: F811
    response = speak(browser=another_computer())
    assert (response.status_code, response.json()["code"]) == (403, "not_this_computer")
    assert "朗讀" in response.json()["error"]
    assert router.received == []


# --- the 課堂金鑰


def test_a_new_key_in_the_file_counts_for_the_next_call(router, monkeypatch):  # noqa: F811
    monkeypatch.setenv("VCR_API_KEY", "fake-key-from-the-start")
    speak()
    write_key("fake-classroom-key-2")
    speak()
    assert [request.headers["authorization"] for request in router.received] == [
        "Bearer fake-classroom-key-1", "Bearer fake-classroom-key-2"]


@pytest.mark.parametrize("content", [None, "", "MITAC_EMAIL=a@b.c\n", "VCR_API_KEY=\n", 'VCR_API_KEY="  "\n'])
def test_without_a_key_in_the_file_the_page_says_where_to_get_one(router, monkeypatch, content):  # noqa: F811
    monkeypatch.setenv("VCR_API_KEY", "fake-key-from-the-start")
    server.ENV_FILE.unlink() if content is None else server.ENV_FILE.write_text(content, encoding="utf-8")
    status, code, text = error(speak())
    assert (status, code) == (400, "key_missing")
    assert "https://ai.vanscoding.com/portal" in text and ".env" in text and "VCR_API_KEY" in text
    assert router.received == []


@pytest.mark.parametrize("key", ["貼上金鑰", '"fake\\nkey"', "fake key"])
def test_a_key_that_cannot_be_right_is_not_sent(router, key):  # noqa: F811
    write_key(key)
    assert error(speak())[:2] == (401, "key_rejected")
    assert router.received == []


# --- the failures of the router. The status and the code are from vans_coding_router (src/domain/errors.py).

FAILURES = [
    (401, "invalid_api_key", 401, "key_rejected", "金鑰"),
    (401, "api_key_expired", 401, "key_rejected", "過期"),
    (401, "wrong_credential_type", 401, "key_rejected", "金鑰"),
    (403, "api_key_not_started", 403, "class_not_started", "課堂還沒開始"),
    (403, "tts_disabled", 403, "not_open", "老師還沒開放"),
    (403, "model_not_allowed", 403, "not_open", "老師還沒開放"),   # and its list shows no other model
    (413, None, 413, "too_long", "太長"),
    (503, "upstream_busy", 429, "too_many", "很多人"),
    (429, None, 429, "too_many", "很多人"),
    (504, None, 504, "time_limit", "太久"),
    (400, "invalid_request_body", 502, "failed", "沒有給出"),
    (402, None, 502, "failed", "沒有給出"),
    (403, None, 502, "failed", "沒有給出"),
    (500, None, 502, "failed", "沒有給出"),
    (502, "upstream_authentication_error", 502, "failed", "沒有給出"),
    (503, None, 502, "failed", "沒有給出"),
]


@pytest.mark.parametrize("status, router_code, page_status, code, words", FAILURES)
def test_each_refusal_of_the_router_has_a_code_and_a_chinese_text(router, status, router_code, page_status, code,  # noqa: F811
                                                                  words):
    router.refuses(status, router_code)
    response = speak()
    assert error(response)[:2] == (page_status, code) and words in error(response)[2]
    assert ROUTER_TEXT not in response.text
    assert len(router.received) == 1   # no retry


@pytest.mark.parametrize("body", [b"", b"[]", b'{"error": "text"}', b"<html>" + ROUTER_TEXT.encode()])
def test_a_refusal_in_another_form_also_gets_a_chinese_text(router, body):  # noqa: F811
    router.answers(body, 502)
    response = speak()
    assert error(response)[:2] == (502, "failed") and ROUTER_TEXT not in response.text


STREAM_ERROR = b"data: " + json.dumps(refusal()).encode() + b"\n\n"   # openai_stream_error_bytes of the router


@pytest.mark.parametrize("body", [STREAM_ERROR, b"", b"ID3 an mp3", SOUND + STREAM_ERROR])
def test_an_answer_with_200_that_is_no_sound_is_a_failure(router, body):  # noqa: F811
    router.answers(body, content_type="audio/wav")
    response = speak()
    assert error(response)[:2] == (502, "failed") and ROUTER_TEXT not in response.text


def test_a_redirect_is_not_followed(router):  # noqa: F811
    router.answers(status=302, Location=router.url + "/elsewhere")
    assert error(speak())[:2] == (502, "failed")
    assert [request.path for request in router.received] == ["/v1/audio/speech"]


def test_a_router_that_nobody_can_reach(router, monkeypatch):  # noqa: F811
    monkeypatch.setattr(ai, "ROUTER", "http://127.0.0.1:1/v1")
    assert error(speak())[:2] == (502, "network")


def test_the_key_is_in_no_answer_and_in_no_log(router, monkeypatch, capfd, caplog):  # noqa: F811
    caplog.set_level("DEBUG")
    texts = [speak().text]
    for status, router_code in ((401, "invalid_api_key"), (500, None)):
        router.answers({"error": {"message": f"wrong key {KEY}", "code": router_code}}, status)
        texts.append(speak().text)
    router.answers(f"data: wrong key {KEY}".encode())
    texts.append(speak().text)
    monkeypatch.setattr(ai, "ROUTER", "http://127.0.0.1:1/v1")
    texts.append(speak().text)
    write_key(f'"{KEY}\\n."')
    texts.append(speak().text)
    assert KEY not in "".join([*texts, *capfd.readouterr(), caplog.text])


# --- one at a time, and the end of the wait


@pytest.fixture
def waiting(router):  # noqa: F811
    """A first 朗讀 that waits for the router. It gives the list that gets its response."""
    router.may_answer.clear()
    responses = []
    page = threading.Thread(target=lambda: responses.append(speak("第一個")))
    page.start()
    assert router.arrived.wait(5)
    yield responses, page
    router.may_answer.set()
    page.join(5)


def test_a_second_one_is_busy_at_once_and_the_first_one_goes_on(router, waiting):  # noqa: F811
    responses, page = waiting
    assert error(speak("第二個")) == (409, "busy", "上一個還沒做完，請等一下。")
    router.may_answer.set()
    page.join(5)
    assert responses[0].content == SOUND
    assert speak("第三個").status_code == 200
    assert len(router.received) == 2


def test_the_wait_ends_after_60_seconds(router, monkeypatch):  # noqa: F811
    assert ai.TIME_LIMIT == 60
    monkeypatch.setattr(ai, "TIME_LIMIT", 0.5)
    router.may_answer.clear()
    assert error(speak())[:2] == (504, "time_limit")
    assert router.closed.wait(5)
    router.may_answer.set()
    monkeypatch.setattr(ai, "TIME_LIMIT", 60)
    assert speak().status_code == 200


def test_when_the_page_leaves_the_call_ends_and_the_next_one_works(router, monkeypatch):  # noqa: F811
    async def has_left(_request):
        return router.arrived.is_set()
    router.may_answer.clear()
    with monkeypatch.context() as patch:
        patch.setattr("starlette.requests.Request.is_disconnected", has_left)
        assert speak().status_code == 204
    assert router.closed.wait(5)
    router.may_answer.set()
    assert speak().status_code == 200


# --- 模擬模式


def test_the_mock_mode_gives_a_sound_without_a_key_and_without_the_router(router, monkeypatch):  # noqa: F811
    monkeypatch.setattr(server, "MOCK", True)
    server.ENV_FILE.unlink()
    response = speak()
    assert (response.status_code, response.headers["content-type"]) == (200, "audio/wav")
    with wave.open(io.BytesIO(response.content)) as sound:
        assert sound.getnframes() / sound.getframerate() == 1
    assert error(speak(voice="海盜"))[1] == "unknown_voice"
    assert router.received == []


# --- stage/ai.js


def test_the_page_gets_ai_js_with_its_rules():
    text = this_computer().get("/stage/ai.js").text
    assert "ai.speak(" in text and "/api/ai/speak" in text and "VCR_API_KEY" not in text
