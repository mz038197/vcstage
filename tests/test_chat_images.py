"""The 圖片 that the student sends in the chat on the right (VC-693): what the platform gets, what the 對話記錄 gives back,
and what VCStage refuses. The platform is a real local socket (fake_platform.py). The images are made here."""

import base64
import json
import time

import pytest
from clients import this_computer
from fake_platform import SILENT, FakePlatform
from test_reply_stream import chat_in_thread, mock_platform, stop  # noqa: F401

from shell import agent_source, mitac, server
from shell.mitac import chat_history

# The first bytes of each format are real. "\xfb\xef\xbe\xff" has the two signs that differ between the two kinds of base64
JPEG = b"\xff\xd8\xff\xe0\x00\x10JFIF\x00" + b"\xfb\xef\xbe\xff" * 4
PNG = b"\x89PNG\r\n\x1a\n" + b"\xfb\xef\xbe\xff" * 5
WEBP = b"RIFF\x10\x00\x00\x00WEBPVP8 " + b"\xfb\xef\xbe\xff" * 3


def image(data=JPEG, mime_type="image/jpeg"):
    return {"mime_type": mime_type, "data": base64.b64encode(data).decode()}


@pytest.fixture
def platform(tmp_path, monkeypatch):
    monkeypatch.setattr(server, "AGENTS_FILE", tmp_path / "agents.json")
    monkeypatch.setenv("MITAC_SPACE_ID", "2")
    monkeypatch.setenv("MITAC_APP_ID", "81")
    fake = FakePlatform()
    server.STATE.client, server.STATE.chat_session = fake.client(), "s1"
    yield fake
    fake.stop()


def send(message="這是什麼？", **more):
    """The SSE messages that the browser gets for one message."""
    answer = this_computer().post("/api/chat", json={"message": message, "reply_id": "r1", **more})
    assert answer.status_code == 200
    return [json.loads(line[len("data: "):]) for line in answer.text.splitlines() if line.startswith("data: ")]


def reopen(session=None):
    answer = this_computer().post("/api/session/open", json={"session_id": session or server.STATE.chat_session})
    assert answer.status_code == 200
    return answer.json()["messages"]


# --- what the platform gets

def test_the_platform_gets_the_text_and_then_each_image(platform):
    assert send(images=[image(), image(PNG, "image/png"), image(WEBP, "image/webp")])[-1] == {"done": True}
    assert platform.messages == [{"role": "user", "parts": [
        {"text": "這是什麼？"}, {"inline_data": image()}, {"inline_data": image(PNG, "image/png")},
        {"inline_data": image(WEBP, "image/webp")}]}]


def test_the_note_after_a_stop_stays_before_the_text(platform):
    send("那這張呢？", after_stop=True, images=[image()])
    assert platform.messages[0]["parts"] == [{"text": mitac.AFTER_STOP_PREFIX + "那這張呢？"}, {"inline_data": image()}]


@pytest.mark.parametrize("more", [{}, {"images": None}, {"images": []}])
def test_a_message_with_no_image_is_the_same_as_before(platform, more):
    send(**more)
    assert platform.messages == [{"role": "user", "parts": [{"text": "這是什麼？"}]}]


def test_the_settings_test_sends_no_image(platform):
    send(test=True, images=[image()])
    assert platform.messages[0]["parts"] == [{"text": "這是什麼？"}]


def test_a_question_of_a_page_sends_no_image(platform):
    answer = this_computer().post("/api/agent/ask", json={"question": "推薦點心", "images": [image()]})
    assert answer.status_code == 200
    assert platform.messages[0]["parts"] == [{"text": "推薦點心"}]


@pytest.mark.parametrize("message, text", [("", "請看這張圖片。"), (" \n", "請看這張圖片。"), (" 看 ", " 看 ")])
def test_images_with_no_text_get_the_usual_text(platform, message, text):
    send(message, images=[image(), image()])
    assert platform.messages[0]["parts"][0] == {"text": text}


# --- what VCStage refuses

@pytest.mark.parametrize("images, why", [
    ([image()] * 4, "最多 3 張"),
    ([image(b"GIF89a" + b"\0" * 20, "image/gif")], "另存成 JPG"),
    ([image(), image(b"<html>not an image</html>")], "打不開"),
    ([image(PNG)], "打不開"),   # it says JPEG
    ([image(b"")], "打不開"),
    ([{"mime_type": "image/jpeg", "data": "/9j/ 這不是 base64"}], "打不開"),
    ([{"mime_type": "image/jpeg"}], "打不開"),
    (["/9j/"], "打不開"),
    ({"0": image()}, "打不開"),
    ([image(JPEG + b"\0" * (20 * 1024 * 1024))], "太大"),
], ids=["four", "gif", "html", "wrong_type", "empty", "no_base64", "no_data", "a_text", "no_list", "too_large"])
def test_an_image_that_nobody_can_use_is_refused_before_anything_is_sent(platform, images, why):
    server.STATE.chat_session = None
    [error] = send(images=images)
    assert why in error["error"] and error["code"] == "bad_images"
    assert platform.calls == []   # also no new Session


def test_both_sources_show_the_button_for_an_image(platform, monkeypatch):
    def features():
        return this_computer().get("/api/status").json()["source"]["features"]
    assert "images" in features()
    monkeypatch.setattr(server, "MOCK", True)
    agent_source.choose(server.AGENTS_FILE.parent, "peas", {})
    assert "images" in features()


# --- the 對話記錄

def test_an_opened_session_shows_the_images_and_not_the_text_of_the_platform(platform):
    send(images=[image(), image(PNG, "image/png")])
    send("謝謝")
    assert reopen() == [
        {"role": "user", "text": "這是什麼？", "images": [image(), image(PNG, "image/png")]},
        {"role": "user", "text": "謝謝"}]


def test_after_a_stop_the_image_is_still_in_the_session(platform):
    platform.reply = SILENT
    thread, _ = chat_in_thread("這是什麼？", images=[image()])
    assert platform.asked.wait(5)
    assert stop().status_code == 200
    thread.join(5)
    assert reopen() == [{"role": "user", "text": "這是什麼？", "images": [image()]}]


def test_the_student_can_write_the_same_text_as_the_platform(platform):
    typed = '[Uploaded Artifact: "my_picture"]'
    send(typed)
    send(typed, images=[image()])
    assert reopen() == [{"role": "user", "text": typed}, {"role": "user", "text": typed, "images": [image()]}]


def user(*parts):
    return {"author": "user", "content": {"role": "user", "parts": list(parts)}}


MARK = {"text": '[Uploaded Artifact: "artifact_e-1_1"]'}
GOOD = {"inlineData": {"mimeType": "image/jpeg", "data": image()["data"]}}


@pytest.mark.parametrize("broken", [
    {}, None, {"mimeType": "image/jpeg"}, {"mimeType": "image/jpeg", "data": ""}, {"mimeType": "image/jpeg", "data": 5},
    {"mimeType": "image/jpeg", "data": "%%%"}, {"mimeType": "image/png", "data": image()["data"]},
    {"mimeType": "image/gif", "data": "R0lGODlh"}, {"data": image()["data"]}], ids=str)
def test_an_image_that_nobody_can_read_keeps_its_place(platform, broken):
    platform.histories["s1"] = [user({"text": "比較"}, MARK, {"inlineData": broken}, MARK, GOOD),
                                {"author": "a", "content": {"parts": [{"text": "好"}]}}]
    assert reopen() == [{"role": "user", "text": "比較", "images": [None, image()]}, {"role": "agent", "text": "好"}]


def test_an_image_that_the_platform_left_out_keeps_its_place():
    assert chat_history([user({"text": "比較"}, MARK, MARK, GOOD)]) == [
        {"role": "user", "text": "比較", "images": [None, image()]}]


def test_an_image_with_no_text_is_a_message():   # from the web page of the platform
    assert chat_history([user(MARK, GOOD)]) == [{"role": "user", "text": "", "images": [image()]}]


def test_a_file_that_is_no_image_is_not_shown_as_one():   # also only from that web page
    pdf = {"inlineData": {"mimeType": "application/pdf", "data": "JVBERi0="}}
    assert chat_history([user({"text": "看這份"}, pdf)]) == [{"role": "user", "text": "看這份"}]


# --- 模擬模式

def test_the_mock_keeps_the_image_with_the_session(mock_platform, monkeypatch):  # noqa: F811
    from shell import mock
    monkeypatch.setattr(mock, "STEP_SECONDS", 0)
    assert send(images=[image()])[-1] == {"done": True}
    session = server.STATE.chat_session
    assert reopen() == [{"role": "user", "text": "這是什麼？", "images": [image()]}, {"role": "agent", "text": mock.CANNED_REPLY}]
    assert this_computer().post("/api/session/delete", json={"session_id": session}).status_code == 200
    assert reopen(session) == []


def test_the_usual_text_names_the_session(mock_platform, monkeypatch):  # noqa: F811
    from shell import mock
    monkeypatch.setattr(mock, "STEP_SECONDS", 0)
    send("", images=[image()])
    assert this_computer().get("/api/sessions").json()["sessions"][0]["name"] == "請看這張圖片。"
    assert reopen()[0]["text"] == "請看這張圖片。"


def test_the_mock_keeps_the_image_after_a_stop(mock_platform):  # noqa: F811
    thread, _ = chat_in_thread("這是什麼？", images=[image()])
    deadline = time.monotonic() + 5
    while not any(one["events"] for one in mock_platform.sessions.values()) and time.monotonic() < deadline:
        time.sleep(0.01)
    stop()
    thread.join(5)
    assert reopen() == [{"role": "user", "text": "這是什麼？", "images": [image()]}]


def test_the_mock_of_peas_keeps_the_image_too(mock_platform, tmp_path, monkeypatch):  # noqa: F811
    from shell import mock
    monkeypatch.setattr(mock, "STEP_SECONDS", 0)
    monkeypatch.setattr(server, "AGENTS_FILE", tmp_path / "agents.json")
    monkeypatch.setattr(server, "MOCK", True)
    monkeypatch.setattr(server.STATE, "peas", None)
    agent_source.choose(server.AGENTS_FILE.parent, "peas", {})
    assert send(images=[image()])[-1] == {"done": True}
    assert reopen()[0] == {"role": "user", "text": "這是什麼？", "images": [image()]}
