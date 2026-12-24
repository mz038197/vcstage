"""POST /api/ai/listen: 語音輸入, a recording of the page as text (docs/adr/0012). The router is a local fake.

The key, the connection and the common failures are the same code for all three functions. test_ai_speak.py has those tests.
"""

import email
import threading

import pytest
from clients import another_computer, this_computer
from fake_router import KEY, ROUTER_TEXT, router  # noqa: F401 (router is a fixture)

from shell import ai, server

RECORDING = b"\x1a\x45\xdf\xa3 a recording \r\n\x00\xff"
MB = 1024 * 1024


@pytest.fixture(autouse=True)
def text(router):  # noqa: F811
    router.answers({"text": "我要一碗芋圓"})


def listen(recording=RECORDING, kind="audio/webm;codecs=opus", browser=None):
    headers = {} if kind is None else {"Content-Type": kind}
    return (browser or this_computer()).post("/api/ai/listen", content=recording, headers=headers)


def error(response):
    assert set(response.json()) == {"error", "code"}
    return response.status_code, response.json()["code"], response.json()["error"]


def fields(request):
    """The parts of a multipart request: {name: (file name, type, bytes)}."""
    head = b"Content-Type: " + request.headers["content-type"].encode() + b"\r\n\r\n"
    return {part.get_param("name", header="content-disposition"):
            (part.get_filename(), part.get_content_type(), part.get_payload(decode=True))
            for part in email.message_from_bytes(head + request.body).get_payload()}


@pytest.mark.parametrize("kind, sent_type, ending", [
    ("audio/webm;codecs=opus", "audio/webm", "webm"),   # Chrome
    ("audio/webm", "audio/webm", "webm"),
    ("audio/mp4; codecs=\"mp4a.40.2\"", "audio/mp4", "mp4"),
    ("Audio/OGG; codecs=opus", "audio/ogg", "ogg"),
    ("audio/wav", "audio/wav", "wav"),
    ("audio/x-wav", "audio/wav", "wav"),
])
def test_the_page_gets_the_text_of_the_recording(router, kind, sent_type, ending):  # noqa: F811
    response = listen(kind=kind)
    assert (response.status_code, response.json()) == (200, {"text": "我要一碗芋圓"})
    request, = router.received
    assert (request.path, request.headers["authorization"]) == ("/v1/audio/transcriptions", f"Bearer {KEY}")
    sent = fields(request)
    assert set(sent) == {"model", "file"}
    assert sent["model"][2] == b"vcr-auto"
    name, file_type, content = sent["file"]
    assert (name.rpartition(".")[2], file_type, content) == (ending, sent_type, RECORDING)


# --- what VCStage refuses by itself. The similar request that passes is listen() above.


@pytest.mark.parametrize("kind", [None, "", "audio/mpeg", "video/webm", "text/plain;audio/webm", "application/json"])
def test_another_format_is_refused(router, kind):  # noqa: F811
    assert error(listen(kind=kind)) == (415, "unknown_format", "不能用這種錄音格式。可以用：webm、mp4、ogg、wav。")
    assert router.received == []


def test_an_empty_recording_is_refused(router):  # noqa: F811
    assert error(listen(b"")) == (400, "empty_recording", "錄音是空的，請再錄一次。")
    assert router.received == []


def test_a_recording_has_at_most_10_mb(router):  # noqa: F811
    assert listen(b"a" * (10 * MB)).status_code == 200
    assert error(listen(b"a" * (10 * MB + 1))) == (413, "too_long", "錄音太大了，最多 10 MB。請錄短一點。")
    assert len(router.received) == 1


def test_the_limit_also_holds_without_a_length_and_with_a_wrong_length(router):  # noqa: F811
    def parts(count):
        yield from [b"a" * MB] * count
    assert listen(parts(10)).status_code == 200
    assert error(listen(parts(11)))[:2] == (413, "too_long")
    response = this_computer().post("/api/ai/listen", content=b"a" * (10 * MB + 1),
                                    headers={"Content-Type": "audio/webm", "Content-Length": "5"})
    assert error(response)[:2] == (413, "too_long")
    assert len(router.received) == 1


def test_another_computer_cannot_use_it(router):  # noqa: F811
    response = listen(browser=another_computer())
    assert (response.status_code, response.json()["code"]) == (403, "not_this_computer")
    assert "語音輸入" in response.json()["error"]
    assert router.received == []


# --- the answer of the router


@pytest.mark.parametrize("answer", [{"text": ""}, {"text": " \n"}, {"text": None}, {"usage": {}}])
def test_an_answer_without_text_means_that_nobody_spoke(router, answer):  # noqa: F811
    router.answers(answer)
    status, code, words = error(listen())
    assert (status, code) == (422, "no_sound") and "沒有聽到聲音" in words


@pytest.mark.parametrize("answer", [b"", b"<html>" + ROUTER_TEXT.encode(), b"\xff", [], "text", {"text": 5},
                                    {"error": {"message": ROUTER_TEXT}}])
def test_an_answer_with_200_in_another_form_is_a_failure(router, answer):  # noqa: F811
    router.answers(answer)
    response = listen()
    assert error(response)[:2] == (502, "failed") and ROUTER_TEXT not in response.text


@pytest.mark.parametrize("status, router_code, page_status, code", [
    (401, "api_key_expired", 401, "key_rejected"),
    (403, "speech_transcription_disabled", 403, "not_open"),
    (413, None, 413, "too_long"),
    (503, "upstream_busy", 429, "too_many"),
    (400, "invalid_request_body", 502, "failed"),
])
def test_a_refusal_of_the_router_has_a_code_and_no_retry(router, status, router_code, page_status, code):  # noqa: F811
    router.refuses(status, router_code)
    response = listen()
    assert error(response)[:2] == (page_status, code)
    assert ROUTER_TEXT not in response.text and KEY not in response.text
    assert len(router.received) == 1


def test_without_a_key_the_page_says_so(router):  # noqa: F811
    server.ENV_FILE.unlink()
    assert error(listen())[:2] == (400, "key_missing")
    assert router.received == []


# --- one at a time, and the end of the wait


def test_a_second_one_is_busy_at_once_but_a_speech_is_not(router):  # noqa: F811
    router.may_answer.clear()
    responses = []
    page = threading.Thread(target=lambda: responses.append(listen()))
    page.start()
    try:
        assert router.arrived.wait(5)
        assert error(listen()) == (409, "busy", "上一個還沒做完，請等一下。")
        speech = []
        other = threading.Thread(target=lambda: speech.append(
            this_computer().post("/api/ai/speak", json={"text": "歡迎"})))
        other.start()
    finally:
        router.may_answer.set()
    page.join(5)
    other.join(5)
    assert responses[0].json() == {"text": "我要一碗芋圓"}
    assert speech[0].json()["code"] == "failed"   # it reached the router, which has only a text
    assert listen().status_code == 200


def test_the_wait_ends_and_the_next_one_works(router, monkeypatch):  # noqa: F811
    router.may_answer.clear()
    with monkeypatch.context() as patch:
        patch.setattr(ai, "TIME_LIMIT", 0.5)
        assert error(listen())[:2] == (504, "time_limit")
    assert router.closed.wait(5)
    router.may_answer.set()
    assert listen().status_code == 200


# --- 模擬模式


def test_the_mock_mode_gives_a_fixed_text_without_a_key_and_without_the_router(router, monkeypatch):  # noqa: F811
    monkeypatch.setattr(server, "MOCK", True)
    server.ENV_FILE.unlink()
    assert listen().json() == {"text": "這是模擬模式的文字。"}
    assert error(listen(b""))[1] == "empty_recording"
    assert router.received == []


# --- stage/ai.js


def test_ai_js_has_the_rules_of_the_recording():
    text = this_computer().get("/stage/ai.js").text
    assert "ai.listen(" in text and "/api/ai/listen" in text
    assert "錄音會送到 AI 服務" in text and "正在錄音" in text
