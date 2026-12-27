"""刪除 a Session of Agent Builder also deletes the 圖片 of the student in it (VC-696). The platform does not do this by
itself. It is a real local socket (fake_platform.py), and the images are made in test_chat_images.py."""

import time

import pytest
from clients import this_computer
from fake_platform import image_names
from test_chat_images import GOOD, MARK, image, platform, send, user  # noqa: F401

from shell import mitac, server

BROKEN = (500, {"detail": "disk error", "error_type": "InternalError"})


def delete(session="s1"):
    return this_computer().post("/api/session/delete", json={"session_id": session})


def names(platform, session="s1"):  # noqa: F811
    return [name for event in platform.histories[session] for name in image_names(event)]


def refuse(platform, method, end, times, answer=BROKEN):  # noqa: F811
    """The platform answers so to the first calls of this kind. It gives the list of the calls that came."""
    came = []

    def rule(got_method, path, body):
        if got_method != method or end not in path:
            return None
        came.append(path)
        return answer if len(came) <= times else None
    platform.refuse = rule
    return came


def test_the_images_go_first_and_then_the_session(platform):  # noqa: F811
    send(images=[image(), image()])
    send("謝謝")
    send("這張呢？", images=[image()])
    sent = names(platform)
    platform.calls.clear()
    answer = delete()
    assert (answer.status_code, answer.json()) == (200, {"ok": True})
    assert platform.calls == [*(f"delete {name}" for name in sent), "delete"] and len(set(sent)) == 3
    assert platform.artifacts["s1"] == [] and server.STATE.chat_session is None


def test_only_the_images_of_the_student_in_this_session_go(platform):  # noqa: F811
    server.STATE.chat_session = "s2"
    send(images=[image()])
    server.STATE.chat_session = "s1"
    typed = '[Uploaded Artifact: "report.png"]'
    send(typed)
    send(typed, images=[image()])
    pdf = {"inlineData": {"mimeType": "application/pdf", "data": "JVBERi0="}}
    platform.histories["s1"] += [
        {**user({"text": "畫好了"}, {"text": typed}, GOOD), "author": "my_agent"},
        user({"text": "看這份"}, {"text": '[Uploaded Artifact: "paper.pdf"]'}, pdf, MARK, GOOD)]
    platform.artifacts["s1"] += ["report.png", "paper.pdf", "artifact_e-1_1"]
    assert delete().json() == {"ok": True}
    assert platform.artifacts["s1"] == ["report.png", "paper.pdf"]
    assert len(platform.artifacts["s2"]) == 1


def test_a_name_with_signs_of_an_address_goes_as_one_name(platform):  # noqa: F811
    name = "a/b?c#d %.png"
    platform.histories["s1"] = [user({"text": "看"}, {"text": f'[Uploaded Artifact: "{name}"]'}, GOOD)]
    delete()
    assert platform.calls == [f"delete {name}", "delete"]


def test_an_image_that_the_platform_left_out_of_the_message_goes_too(platform):  # noqa: F811
    platform.histories["s1"] = [user({"text": "看"}, {"text": '[Uploaded Artifact: "lost"]'}, MARK, GOOD)]
    delete()
    assert platform.calls == ["delete lost", "delete artifact_e-1_1", "delete"]


def test_a_session_with_no_image_goes_as_before(platform):  # noqa: F811
    send("你好")
    platform.calls.clear()
    assert delete().json() == {"ok": True}
    assert platform.calls == ["delete"]


# --- one more try

def test_the_second_try_deletes_only_the_images_that_are_left(platform):  # noqa: F811
    send(images=[image(), image()])
    first, second = names(platform)
    refuse(platform, "DELETE", first, times=1)
    platform.calls.clear()
    assert delete().json() == {"ok": True}
    assert platform.calls == [f"delete {first}", f"delete {second}", f"delete {first}", "delete"]


@pytest.mark.parametrize("answer", [BROKEN, (200, ["not", "a", "session"]), (200, {"userId": "7", "events": "?"})], ids=str)
def test_the_messages_are_read_one_more_time(platform, answer):  # noqa: F811
    send(images=[image()])
    came = refuse(platform, "GET", "/events", times=1, answer=answer)
    assert delete().json() == {"ok": True}
    assert len(came) == 2 and platform.artifacts["s1"] == []


def test_an_image_that_does_not_go_does_not_stop_the_delete(platform):  # noqa: F811
    send(images=[image(), image()])
    stays, goes = names(platform)
    came = refuse(platform, "DELETE", stays, times=9)
    platform.calls.clear()
    answer = delete()
    assert answer.status_code == 200 and "可能還在 Agent Builder" in answer.json()["notice"]
    assert len(came) == 2 and platform.calls[-1] == "delete"
    assert platform.artifacts["s1"] == [stays] and server.STATE.chat_session is None


def test_when_nobody_knows_the_images_the_student_hears_it(platform):  # noqa: F811
    send(images=[image()])
    came = refuse(platform, "GET", "/events", times=9)
    platform.calls.clear()
    assert "可能還在 Agent Builder" in delete().json()["notice"]
    assert len(came) == 2 and platform.calls == ["delete"]


def test_an_image_that_is_gone_already_is_no_failure(platform):  # noqa: F811
    send(images=[image()])
    came = refuse(platform, "DELETE", "/artifacts/", times=9, answer=(404, {"detail": "x", "error_type": "ResourceNotFound"}))
    assert delete().json() == {"ok": True}
    assert len(came) == 1


def test_a_platform_that_does_not_answer_holds_the_student_only_for_a_limited_time(platform, monkeypatch):  # noqa: F811
    send(images=[image()] * 3)
    send(images=[image()] * 3)
    monkeypatch.setattr(mitac, "IMAGE_TIMEOUT", 0.3)
    monkeypatch.setattr(mitac, "IMAGES_SECONDS", 0.5)
    platform.refuse = lambda method, path, body: time.sleep(1) if "/artifacts/" in path else None
    platform.calls.clear()
    assert "notice" in delete().json()
    assert len(platform.calls) <= 3 and platform.calls[-1] == "delete"


# --- the Session itself decides the error

@pytest.mark.parametrize("answer, status", [(BROKEN, 500), ((403, {}), 403), ((404, {}), 404)])
def test_the_error_of_the_session_is_the_one_that_the_student_sees(platform, answer, status):  # noqa: F811
    send(images=[image()])
    refuse(platform, "DELETE", "/sessions/s1", times=9, answer=answer)
    got = delete()
    assert got.status_code == status and "notice" not in got.json()
    assert server.STATE.chat_session == "s1"


def test_an_ended_login_asks_for_the_password_and_keeps_the_session(platform):  # noqa: F811
    send(images=[image()])
    platform.refuse = lambda method, path, body: (401, {"detail": "expired"})
    platform.calls.clear()
    got = delete()
    assert got.status_code == 401 and "重新登入" in got.json()["error"]
    assert platform.calls == ["delete"] and len(platform.artifacts["s1"]) == 1
    assert this_computer().get("/api/status").json()["logged_in"] is False


def test_nothing_of_another_user_is_deleted(platform):  # noqa: F811
    send(images=[image()])
    platform.failures["GET", "/s1/events"] = (200, {"userId": "8", "events": platform.histories["s1"]})
    platform.calls.clear()
    assert delete().status_code == 404
    assert platform.calls == []
