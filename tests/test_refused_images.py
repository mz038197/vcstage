"""What happens after a message with 圖片 failed (VC-697): if it goes back into the message box, what the student reads, and how
the next message takes a refused one out of its Session. The platform is a real local socket (fake_platform.py). It refuses an
image and does the rewind as the real one did on 2026-12-27. The table of all cases is in the ticket."""

import json
import threading
import time

import pytest
from clients import nobody_answers, this_computer
from fake_platform import COMPLETE, SILENT, image_names
from fake_router import router  # noqa: F401 (router is a fixture)
from peas_project import peas, until  # noqa: F401 (peas is a fixture)
from test_chat_images import PNG, image, platform, reopen, send  # noqa: F401 (platform is a fixture)
from test_reply_stream import chat_in_thread, stop

from shell import mitac, refused_images, server

BAD = image(PNG, "image/png")   # the model of these tests refuses each PNG
ASK_TEACHER = "agent 沒有回答。這個模型可能看不懂圖片。請問老師。"
OTHER_MODEL = "agent 沒有回答。這個模型可能看不懂圖片。請換一個模型，或問老師。"
OLD_TOO = "對話裡舊的圖片也會一起送出，所以也可以按「新對話」再試。"
OLD_REFUSED = "agent 沒有回答。對話裡舊的圖片也會一起送出，這個模型可能看不懂圖片。請換一個模型，或按「新對話」。"
NEW_CHAT = "這個對話可能接不下去了。請按「新對話」，再送一次。"
IF_AGAIN = "還是不行時，請按「新對話」再試。"
USUAL = "agent 沒有回答完。請等一下再試一次。"
TOOLS = "它的工具現在不能用。請看「連線設定」第 3 步的授權。"


@pytest.fixture(autouse=True)
def nothing_remembered(monkeypatch):
    monkeypatch.setattr(server.STATE, "refused_messages", refused_images.RefusedMessages())


@pytest.fixture
def picky(platform):  # noqa: F811
    platform.refuses_image = lambda one: one["mimeType"] == "image/png"
    return platform


def answer(text="好", **more):
    return {"author": "a", "content": {"role": "model", "parts": [{"text": text}]}, **more}


def says(platform, *events):  # noqa: F811
    platform.events = list(events)


def fails(platform, error_type, *before, text="words of the platform"):  # noqa: F811
    """The next answers end with this error of the agent."""
    platform.events = [*before, {"error": text, "error_type": error_type}]


def failed(**more):
    """(the text, if it goes back) of a message that failed."""
    *_, last = send(**more)
    assert "error" in last, last
    return last["error"], last.get("goes_back")


def ids(platform, session="s1"):  # noqa: F811
    """The invocation ids of the messages of the student that the platform has."""
    return [event["invocationId"] for event in platform.histories.get(session, []) if event["author"] == "user"]


def texts(platform, session="s1"):  # noqa: F811
    return [event["content"]["parts"][0]["text"] for event in platform.histories[session] if event["author"] == "user"]


def event_reads(platform):  # noqa: F811
    return len([path for path in platform.reads if path.endswith("/events")])


# --- the usual way: refused, taken out, and the chat goes on


@pytest.mark.parametrize("status", [200, 503], ids=["in_the_stream", "as_the_documents_say"])
@pytest.mark.parametrize("more", [{}, {"images": [image()]}], ids=["only_text", "with_images"])
def test_the_next_message_takes_the_refused_one_out(picky, more, status):
    picky.refusal_status = status
    send("第一則", images=[image()])
    assert failed(message="看", images=[BAD]) == (ASK_TEACHER, True)
    first, refused = ids(picky)
    assert send("那這個呢", **more)[-1] == {"done": True}
    assert picky.rewinds == [None, None, refused]
    assert ids(picky)[0] == first and texts(picky) == ["第一則", "那這個呢"]
    send("謝謝")
    assert picky.rewinds[-1] is None


def test_without_a_rewind_the_next_message_would_fail(picky, monkeypatch):
    """The fake does what the real platform did."""
    failed(images=[BAD])
    server.STATE.refused_messages = refused_images.RefusedMessages()
    assert failed(message="你好")[0] == USUAL


def test_a_second_refused_message_is_the_next_one_to_go(picky):
    send("第一則")
    failed(message="看", images=[BAD])
    *_, again = send("再看", images=[BAD, image()])
    assert (again["error"], again["goes_back"], again["refused_gone"]) == (ASK_TEACHER, True, True)
    assert texts(picky) == ["第一則", "再看"]
    refused = ids(picky)[-1]
    assert send("你好")[-1] == {"done": True}
    assert picky.rewinds[-1] == refused and texts(picky) == ["第一則", "你好"]


def test_each_session_has_its_own_id(picky):
    failed(images=[BAD])
    refused = ids(picky)[0]
    reopen("s2")
    send("別的對話")
    assert picky.rewinds[-1] is None
    reopen("s1")
    send("回來了")
    assert picky.rewinds[-1] == refused and texts(picky, "s2") == ["別的對話"]


def test_another_agent_with_the_same_session_id_gets_no_id(picky, monkeypatch):
    failed(images=[BAD])
    monkeypatch.setenv("MITAC_APP_ID", "82")
    picky.histories["s1"] = []
    reopen("s1")
    send("你好")
    assert picky.rewinds[-1] is None


def test_the_first_message_of_a_chat_can_go_too(picky):
    server.STATE.chat_session = None
    failed(images=[BAD])
    session = server.STATE.chat_session
    assert send("你好")[-1] == {"done": True}
    assert server.STATE.chat_session == session and texts(picky, session) == ["你好"]


def test_the_note_after_a_stop_comes_again_after_the_rewind(picky):
    """The refused message had it, and it goes away with that message."""
    failed(message="看", images=[BAD], after_stop=True)
    send("你好", after_stop=False)
    assert picky.questions[-1] == mitac.AFTER_STOP_PREFIX + "你好"
    failed(message="看", images=[BAD])
    send("你好", after_stop=True)   # after F5 the browser takes the refused message for a stopped one
    assert picky.questions[-1] == "你好"


# --- a chat with no image is as before


@pytest.mark.parametrize("error_type", ["BadRequestError", "KeyError", "RateLimitError"])
def test_only_text_and_no_old_image_is_the_same_as_before(platform, error_type):  # noqa: F811
    fails(platform, error_type)
    [error] = send("你好")
    assert set(error) == {"error", "code", "details"} and (error["error"], error["code"]) == (USUAL, "agent")
    platform.events = [answer()]
    assert send("你好") == [{"delta": "好"}, {"done": True}]
    assert platform.rewinds == [None, None] and event_reads(platform) == 0


def test_an_opened_chat_with_nothing_to_take_out_says_nothing(platform):  # noqa: F811
    send(images=[image()])
    got = this_computer().post("/api/session/open", json={"session_id": "s1"}).json()
    assert got.keys() == {"messages"} and event_reads(platform) == 1


# --- which failures are a refusal: the source Agent Builder, a message with images


@pytest.mark.parametrize("error_type, text", [
    ("BadRequestError", ASK_TEACHER), ("NotFoundError", ASK_TEACHER), ("SomethingNew", ASK_TEACHER),
    ("RateLimitError", USUAL), ("ContextWindowExceededError", USUAL), ("KeyError", USUAL), ("InternalServerError", USUAL), ("MCPConnectionError", TOOLS)])
def test_an_error_of_the_agent_gives_all_back_and_the_message_goes(platform, error_type, text):  # noqa: F811
    fails(platform, error_type)
    assert failed(images=[image()]) == (text, True)
    refused = ids(platform)[0]
    platform.events = [answer()]
    send("你好")
    assert platform.rewinds[-1] == refused


def test_with_older_images_it_can_be_one_of_them(picky):
    assert failed(images=[BAD], old_images=True) == (ASK_TEACHER + OLD_TOO, True)


@pytest.mark.parametrize("before", [
    [answer("我看到")], [{"author": "a", "content": {"parts": [{"functionCall": {"name": "search", "args": {}}}]}}]], ids=["text", "tool"])
def test_after_text_or_a_tool_the_message_stays(platform, before):  # noqa: F811
    fails(platform, "BadRequestError", *before)
    assert failed(images=[image()]) == (USUAL, False)
    platform.events = [answer()]
    send("你好")
    assert platform.rewinds == [None, None] and event_reads(platform) == 0


def test_a_tool_that_nobody_sees_counts_too(platform, monkeypatch):  # noqa: F811
    lines = ["event: hide", "data: " + json.dumps({"author": "a", "content": {"parts": [{"functionCall": {"name": "search"}}]}}), "",
             "data: " + json.dumps({"error": "x", "error_type": "BadRequestError"}), ""]
    real = mitac.reply_items
    monkeypatch.setattr(mitac, "reply_items", lambda _lines, *more: real(iter(lines), *more))
    assert failed(images=[image()]) == (USUAL, False)
    assert event_reads(platform) == 0


def test_thoughts_are_no_answer(platform):  # noqa: F811
    fails(platform, "BadRequestError", {"author": "a", "content": {"parts": [{"text": "嗯", "thought": True}]}})
    assert failed(images=[image()]) == (ASK_TEACHER, True)


@pytest.mark.parametrize("answers, code", [
    ({"run": (401, {"detail": "expired"})}, "auth"), ({"run": (403, {"detail": "no"})}, "config"),
    ({"run": (404, {"detail": "gone", "error_type": "ResourceNotFound"})}, "config"),
    ({"run": (429, {"detail": "slow down"})}, "agent"), ({"run": (500, {"detail": "broken"})}, "agent")], ids=str)
def test_a_message_that_the_agent_did_not_get_only_goes_back(platform, answers, code):  # noqa: F811
    client = server.STATE.client
    platform.failures = answers
    *_, error = send(images=[image()])
    assert (error["code"], error["goes_back"]) == (code, True) and "圖片" not in error["error"]
    platform.failures, server.STATE.client, server.STATE.chat_session = {}, client, "s1"
    assert event_reads(platform) == 0
    send("你好")
    assert platform.rewinds == [None]


def test_after_a_lost_connection_nothing_is_taken_out(platform):  # noqa: F811
    platform.reply = SILENT
    platform.on_question = lambda: setattr(platform, "reply", SILENT)
    thread, got = chat_in_thread("看", images=[image()])
    assert platform.asked.wait(5)
    platform.drop()
    thread.join(5)
    [error] = got
    assert (error["code"], error["goes_back"]) == ("network", True)
    platform.reply = COMPLETE
    send("你好")
    assert platform.rewinds == [None, None] and texts(platform) == ["看", "你好"]


def test_an_image_that_the_screen_lost_counts_as_an_old_one(picky):
    """The connection broke, but the platform has the message. The model refuses its image with each later message."""
    picky.reply = SILENT
    picky.refuses_image = lambda one: False
    thread, _ = chat_in_thread("看", images=[BAD])
    assert picky.asked.wait(5)
    picky.drop()
    thread.join(5)
    picky.reply = COMPLETE
    picky.refuses_image = lambda one: one["mimeType"] == "image/png"
    assert failed(message="你好") == (OLD_REFUSED, None)
    reopen("s2")
    fails(picky, "BadRequestError")
    assert failed(message="你好") == (USUAL, None)


def test_an_image_that_never_left_this_computer_is_no_old_one(platform):  # noqa: F811
    client = server.STATE.client
    with nobody_answers() as closed:
        address, client.base = client.base, closed
        *_, error = send("看", images=[image()])
        client.base = address
    assert (error["code"], error["goes_back"]) == ("network", True)
    fails(platform, "BadRequestError")
    assert failed(message="你好") == (USUAL, None) and event_reads(platform) == 0


def test_after_a_stop_nothing_is_taken_out(platform):  # noqa: F811
    platform.reply = SILENT
    thread, got = chat_in_thread("看", images=[image()])
    assert platform.asked.wait(5)
    stop()
    thread.join(5)
    assert got == []
    platform.reply = COMPLETE
    send("你好", after_stop=True)
    assert platform.rewinds == [None, None] and texts(platform)[0] == "看"


# --- it is not this message: never guess


def user(*parts, **more):
    return {"author": "user", "invocationId": "e-other", "content": {"role": "user", "parts": list(parts)}, **more}


CHANGES = {
    "another_one_came_after_it": lambda events: [*events, user({"text": "從網頁"})],
    "it_is_not_there": lambda events: [user({"text": "以前的"})],
    "nothing_is_there": lambda events: [],
    "it_has_no_id": lambda events: [{**events[0], "invocationId": None}],
    "it_has_an_answer": lambda events: [events[0], answer("看到了")],
    "it_has_other_text": lambda events: [{**events[0], "content": {"parts": [{"text": "別的"}, *events[0]["content"]["parts"][1:]]}}],
    "it_has_another_image": lambda events: [user({"text": "看"}, {"text": '[Uploaded Artifact: "x"]'},
                                                 {"inlineData": {"mimeType": "image/jpeg", "data": image()["data"]}})],
    "nobody_can_read_them": None,
}


@pytest.mark.parametrize("change", CHANGES)
def test_when_it_is_not_sure_which_message_it_is_the_student_starts_a_new_chat(picky, change):
    if CHANGES[change]:
        def rule(method, path, _body):
            return (200, {"userId": "7", "events": CHANGES[change](picky.histories["s1"])}) if path.endswith("/events") else None
        picky.refuse = rule
    else:
        picky.failures["GET", "/events"] = (500, {"detail": "x"})
    assert failed(message="看", images=[BAD]) == (ASK_TEACHER + NEW_CHAT, True)
    picky.failures.clear()
    assert failed(message="你好") == (NEW_CHAT, True)   # and the text goes back too
    assert picky.rewinds == [None, None]
    picky.refuses_image = lambda one: False
    assert send("你好")[-1] == {"done": True}
    picky.refuse = lambda *call: None
    fails(picky, "BadRequestError")
    assert failed(message="你好") == (USUAL, None)   # the chat went on, so all is as before


def test_a_known_cause_before_the_message_was_kept_leaves_no_trace(platform):  # noqa: F811
    platform.failures["run"] = (503, {"error": "x", "error_type": "MCPConnectionError"})
    send_before = failed(images=[image()])
    assert send_before == (TOOLS, True)
    platform.failures.clear()
    fails(platform, "BadRequestError")
    assert failed(message="你好") == (USUAL, None) and platform.rewinds == [None]


def test_an_empty_event_of_the_user_is_no_message(picky):
    """A platform can write down the rewind itself."""
    picky.on_question = lambda: picky.histories["s1"].append({"author": "user", "invocationId": "e-mark", "actions": {}, "content": {"parts": []}})
    assert failed(images=[BAD]) == (ASK_TEACHER, True)


# --- a message with a rewind fails


def test_when_the_old_message_stays_the_student_starts_a_new_chat(picky):
    failed(message="看", images=[BAD])
    refused = ids(picky)[0]
    picky.can_rewind = False
    assert failed(message="你好") == (NEW_CHAT, True)
    assert failed(message="再看", images=[image()]) == (ASK_TEACHER + NEW_CHAT, True)
    assert picky.rewinds == [None, refused, None]   # others came after it, so nobody takes it out any more


@pytest.mark.parametrize("more", [{}, {"images": [BAD]}], ids=["only_text", "with_images"])
def test_when_nobody_can_read_the_messages_after_it_the_student_starts_a_new_chat(picky, more):
    failed(message="看", images=[BAD])
    picky.on_question = lambda: picky.failures.update({("GET", "/events"): (500, {"detail": "x"})})
    picky.can_rewind = False
    text, back = failed(message="你好", **more)
    assert text.endswith(NEW_CHAT) and back is True
    picky.failures.clear()
    picky.on_question = lambda: None
    assert failed(message="再來") == (NEW_CHAT, True)
    assert picky.rewinds[2] is None


def test_a_message_that_nobody_could_look_for_is_not_forgotten(picky):
    """The rewind worked, and the new message was refused too. Then the reading failed."""
    failed(message="看", images=[BAD])
    picky.on_question = lambda: picky.failures.update({("GET", "/events"): (500, {"detail": "x"})})
    failed(message="再看", images=[BAD])
    picky.failures.clear()
    assert failed(message="你好") == (NEW_CHAT, True)
    assert picky.rewinds[2] is None


def test_a_rewind_that_worked_and_another_cause(picky):
    failed(message="看", images=[BAD])
    fails(picky, "RateLimitError")
    assert failed(message="你好") == (USUAL, None)
    picky.events = [answer()]
    send("再來")
    assert picky.rewinds[-1] is None and texts(picky) == ["你好", "再來"]


def test_older_images_can_still_be_refused_after_the_rewind(platform):  # noqa: F811
    """The student changed to a model that sees no images."""
    send("這張", images=[image()])
    platform.refuses_image = lambda one: True
    failed(message="看", images=[image()], old_images=True)
    assert failed(message="你好", old_images=True) == (OLD_REFUSED, None)
    platform.refuses_image = lambda one: False
    fails(platform, "RateLimitError")
    assert failed(message="你好", old_images=True) == (USUAL, None)


@pytest.mark.parametrize("answers", [(500, {"detail": "broken"}), (429, {"detail": "slow down"})], ids=["500", "429"])
def test_a_platform_that_did_not_take_the_message_keeps_the_id(picky, answers):
    failed(message="看", images=[BAD])
    refused = ids(picky)[0]
    picky.failures["run"] = answers
    text, back = failed(message="你好")
    assert text.endswith(IF_AGAIN) and back is True
    picky.failures.clear()
    assert send("你好")[-1] == {"done": True} and picky.rewinds[-1] == refused


@pytest.mark.parametrize("answers", [(401, {"detail": "expired"}), (403, {"detail": "no"})], ids=["401", "403"])
def test_the_id_stays_after_an_ended_login(picky, answers):
    failed(message="看", images=[BAD])
    client, refused = server.STATE.client, ids(picky)[0]
    picky.failures["run"] = answers
    _, back = failed(message="你好")
    assert back is None
    picky.failures.clear()
    server.STATE.client, server.STATE.chat_session = client, "s1"
    assert send("你好")[-1] == {"done": True} and picky.rewinds[-1] == refused


@pytest.mark.parametrize("arrives", [True, False])
@pytest.mark.parametrize("how", ["lost", "stopped"])
def test_when_nobody_knows_if_the_rewind_worked_the_next_message_looks_first(picky, how, arrives):
    failed(message="看", images=[BAD])
    refused = ids(picky)[0]
    if arrives:
        picky.reply = SILENT
        thread, got = chat_in_thread("你好")
        assert picky.asked.wait(5)
        stop() if how == "stopped" else picky.drop()
        thread.join(5)
        picky.reply = COMPLETE
        assert texts(picky) == ["你好"]
    elif how == "lost":
        picky.lose_request = ("POST", "/run_sse")
        *_, error = send("你好")
        assert error["code"] == "network" and "goes_back" not in error
        picky.lose_request = None
    else:
        assert stop().status_code == 200   # before the reply starts
        assert send("你好") == []
    assert send("再來")[-1] == {"done": True}
    assert picky.rewinds[-1] == (None if arrives else refused)
    assert texts(picky) == (["你好", "再來"] if arrives else ["再來"])


def test_when_nobody_can_look_first_nothing_is_sent_and_the_id_stays(picky):
    """Good messages can be after the refused one now, and the rewind would take them out."""
    failed(message="看", images=[BAD])
    sent = len(picky.questions)
    picky.failures["GET", "/events"] = (500, {"detail": "x"})
    text, back = failed(message="你好")
    assert text.endswith(IF_AGAIN) and back is True and len(picky.questions) == sent
    picky.failures.clear()
    assert send("你好")[-1] == {"done": True} and texts(picky) == ["你好"]


def test_a_lost_look_has_the_usual_text_and_the_id_stays(picky):
    failed(message="看", images=[BAD])
    refused = ids(picky)[0]
    picky.lose_request = ("GET", "/events")
    *_, error = send("再看", images=[BAD])
    assert (error["error"], error["code"], error["goes_back"]) == ("連不到 Agent Builder。請檢查網路，再試一次。", "network", True)
    *_, error = send("你好")
    assert error["code"] == "network" and "goes_back" not in error
    picky.lose_request = None
    assert send("你好")[-1] == {"done": True} and picky.rewinds == [None, refused]


@pytest.mark.parametrize("before", [answer("我想"), {"author": "a", "content": {"parts": [{"functionCall": {"name": "search"}}]}}],
                         ids=["text", "tool"])
def test_an_answer_that_breaks_off_shows_that_the_rewind_worked(picky, before):
    failed(message="看", images=[BAD])
    fails(picky, "BadRequestError", before)
    *_, error = send("再看", images=[image()])
    assert (error["error"], error["goes_back"], error["refused_gone"]) == (USUAL, False, True)
    says(picky, answer())
    send("你好")
    assert picky.rewinds[-1] is None and texts(picky) == ["再看", "你好"]


def test_a_known_cause_and_nobody_can_read_the_messages(platform):  # noqa: F811
    fails(platform, "RateLimitError")
    platform.failures["GET", "/events"] = (500, {"detail": "x"})
    assert failed(images=[image()]) == (USUAL + IF_AGAIN, True)


def test_an_answer_with_nothing_in_it_is_no_proof(picky):
    failed(message="看", images=[BAD])
    says(picky)
    assert send("你好") == [{"done": True}]
    says(picky, answer())
    send("再來")
    assert picky.rewinds[-1] is None and texts(picky) == ["你好", "再來"]


def test_a_message_that_came_from_somewhere_else_is_never_taken_out(picky):
    """The student went on with the same Session on the web page of the platform."""
    failed(message="看", images=[BAD])
    picky.histories["s1"].append(user({"text": "從網頁"}))
    failed(message="你好")
    assert picky.rewinds[-1] is None and "從網頁" in texts(picky)


def test_the_platform_does_not_know_the_id(picky):
    """The message goes away between the look and the call."""
    failed(message="看", images=[BAD])
    picky.refuse = lambda method, path, body: path.endswith("/events") and picky.refuse_once()

    def refuse_once():
        picky.refuse = lambda *call: None
        events = list(picky.histories["s1"])
        picky.histories["s1"].clear()
        return 200, {"userId": "7", "events": events}
    picky.refuse_once = refuse_once
    assert failed(message="你好") == (USUAL, True)
    assert send("你好")[-1] == {"done": True} and picky.rewinds[-1] is None


# --- the files of a refused message: after the rewind, 刪除 of the Session does not find them any more


def files_left(platform, *names, session="s1"):  # noqa: F811
    until(lambda: platform.artifacts[session] == list(names), platform.artifacts)
    return True


def test_after_the_rewind_the_refused_images_are_deleted_and_no_other(picky):
    send("第一則", images=[image()])
    [kept] = picky.artifacts["s1"]
    failed(message="看", images=[BAD, image()])
    assert len(picky.artifacts["s1"]) == 3 and not [one for one in picky.calls if one.startswith("delete")]
    picky.artifacts["s1"].append("report.png")   # of the agent
    assert send("這張呢", images=[image()])[-1] == {"done": True}
    assert files_left(picky, kept, "report.png", image_names(picky.histories["s1"][-1])[0])


def test_no_image_is_deleted_while_its_message_can_still_be_there(picky):
    failed(message="看", images=[BAD])
    picky.can_rewind = False
    failed(message="你好")
    failed(message="再來")
    picky.histories["s1"] = [event for event in picky.histories["s1"][:1]] + [answer("看到了")]
    picky.refuses_image = lambda one: False
    send("謝謝")
    time.sleep(0.2)
    assert len(picky.artifacts["s1"]) == 1


def test_a_message_that_got_an_answer_after_all_keeps_its_image(picky):
    failed(message="看", images=[BAD])
    picky.histories["s1"].append(answer("看到了"))
    picky.refuses_image = lambda one: False
    send("謝謝")
    time.sleep(0.2)
    assert picky.rewinds[-1] is None and len(picky.artifacts["s1"]) == 1


def test_the_reply_does_not_wait_for_the_delete_and_says_nothing_of_a_failure(picky):
    failed(message="看", images=[BAD])
    go = threading.Event()
    picky.refuse = lambda method, path, body: (go.wait(5), (500, {"detail": "x"}))[1] if "/artifacts/" in path else None
    start = time.monotonic()
    assert send("你好") == [{"delta": "配司康"}, {"done": True}]
    assert time.monotonic() - start < 3
    go.set()
    assert send("再來") == [{"delta": "配司康"}, {"done": True}]


def test_after_a_lost_rewind_the_images_go_when_the_next_message_sees_that_it_worked(picky):
    failed(message="看", images=[BAD])
    picky.reply = SILENT
    thread, _ = chat_in_thread("你好")
    assert picky.asked.wait(5)
    picky.drop()
    thread.join(5)
    picky.reply = COMPLETE
    assert len(picky.artifacts["s1"]) == 1
    send("再來")
    assert files_left(picky)


# --- 刪除 of a Session after the rewind. The table with these rows is in VC-697


def delete():
    answer = this_computer().post("/api/session/delete", json={"session_id": "s1"})
    return answer.status_code, answer.json()


def refuse_images(platform, times, others=lambda method, path: None):  # noqa: F811
    """The platform refuses the first deletes of an image. It gives the list of the ones that came."""
    came = []

    def rule(method, path, body):
        if method != "DELETE" or "/artifacts/" not in path:
            return others(method, path)
        came.append(path)
        return (500, {"detail": "x"}) if len(came) <= times else None
    platform.refuse = rule
    return came


def rewound(platform, times):  # noqa: F811
    """The model refused an image, the next message took it out, and the delete in the background failed."""
    failed(message="看", images=[BAD])
    came = refuse_images(platform, times)
    assert send("你好")[-1] == {"done": True}
    until(lambda: len(came) == 1, came)
    assert len(platform.artifacts["s1"]) == 1
    return came


def test_row_1_the_delete_in_the_background_worked(picky):
    failed(message="看", images=[BAD])
    send("你好")
    assert files_left(picky)
    assert delete() == (200, {"ok": True})


def test_row_2_an_image_that_stayed_goes_with_the_session(picky):
    rewound(picky, 1)
    assert delete() == (200, {"ok": True}) and picky.artifacts["s1"] == []


def test_row_3_an_image_that_nobody_can_delete(picky):
    came = rewound(picky, 99)
    assert delete() == (200, {"ok": True, "notice": server.IMAGES_CAN_STAY})
    assert len(came) == 3 and picky.calls[-1] == "delete"


def test_row_4_a_stop_after_the_rewind_and_before_the_first_word(picky):
    failed(message="看", images=[BAD])
    picky.reply = SILENT
    thread, _ = chat_in_thread("你好")
    assert picky.asked.wait(5)
    stop()
    thread.join(5)
    assert texts(picky) == ["你好"] and len(picky.artifacts["s1"]) == 1
    assert delete() == (200, {"ok": True}) and picky.artifacts["s1"] == []


def test_row_5_no_message_came_after_the_refused_one(picky):
    failed(message="看", images=[BAD])
    came = refuse_images(picky, 0)
    assert delete() == (200, {"ok": True}) and picky.artifacts["s1"] == [] and len(came) == 1


def test_row_6_the_delete_in_the_background_still_runs(picky):
    failed(message="看", images=[BAD])
    go, came = threading.Event(), []

    def rule(method, path, body):
        if method == "DELETE" and "/artifacts/" in path:
            came.append(path)
            if len(came) == 1:
                go.wait(5)
    picky.refuse = rule
    send("你好")
    until(lambda: came, came)
    assert delete() == (200, {"ok": True}) and picky.artifacts["s1"] == []
    go.set()


def test_row_7_nobody_can_read_the_messages(picky):
    rewound(picky, 1)
    refuse_images(picky, 0, lambda method, path: (500, {"detail": "x"}) if path.endswith("/events") else None)
    assert delete() == (200, {"ok": True, "notice": server.IMAGES_CAN_STAY}) and picky.artifacts["s1"] == []


def test_row_8_the_session_itself_stays(picky):
    came = rewound(picky, 3)
    refused = picky.refuse
    picky.refuse = lambda method, path, body: refused(method, path, body) or (
        (500, {"detail": "x"}) if method == "DELETE" and path.endswith("/sessions/s1") else None)
    assert delete()[0] != 200 and len(came) == 3
    picky.refuse = refused
    assert delete() == (200, {"ok": True}) and picky.artifacts["s1"] == []


def test_row_9_after_a_restart_nobody_knows_the_image(picky):
    rewound(picky, 1)
    server.STATE.refused_messages = refused_images.RefusedMessages()
    assert delete() == (200, {"ok": True}) and len(picky.artifacts["s1"]) == 1


def test_row_10_another_tab_fails_after_a_stop_that_came_after_the_rewind(picky):
    failed(message="看", images=[BAD])
    [name] = picky.artifacts["s1"]
    slow = refused_images.Sending(server.STATE.refused_messages, server.AGENT_BUILDER, server.STATE.client,
                                  next(iter(server.STATE.refused_messages.known)), "另一個分頁", [], False, True)
    slow._remember(refused_images.Refused("e-other", False, ["other"]))   # it started before the refused message
    assert sorted(server.STATE.refused_messages.images_of(slow._key)) == sorted([name, "other"])
    picky.histories["s1"] = []   # the platform did the rewind
    assert delete() == (200, {"ok": True}) and picky.artifacts["s1"] == []


# --- a second tab, F5 and 刪除


def test_two_tabs_do_not_take_it_out_twice(picky):
    failed(message="看", images=[BAD])
    refused = ids(picky)[0]
    picky.reply = SILENT
    thread, _ = chat_in_thread("第一個分頁")
    assert picky.asked.wait(5)
    first_reply = server.STATE.reply[1]
    picky.reply = COMPLETE
    assert this_computer().post("/api/chat", json={"message": "第二個分頁", "reply_id": "r2"}).status_code == 200
    assert picky.rewinds == [None, refused, None]
    first_reply.close()   # stop() knows only the newest reply. Without this, later tests see a reply that goes on
    thread.join(5)
    assert not thread.is_alive()
    assert texts(picky) == ["第一個分頁", "第二個分頁"]


def test_an_opened_session_shows_the_refused_message_and_says_that_it_goes(picky):
    failed(message="看", images=[BAD])

    def opened():
        return this_computer().post("/api/session/open", json={"session_id": "s1"}).json()
    got = opened()
    assert got["messages"] == [{"role": "user", "text": "看", "images": [BAD]}]
    assert got["notice"] == "上面這則訊息沒有送成功。你送出下一則時，它會從對話裡拿掉。"
    send("你好")   # the id is still there after F5
    assert texts(picky) == ["你好"] and "notice" not in opened()


def test_a_deleted_session_takes_its_id_with_it(picky):
    failed(images=[BAD])
    assert this_computer().post("/api/session/delete", json={"session_id": "s1"}).json() == {"ok": True}
    assert picky.artifacts["s1"] == []
    picky.histories["s1"] = []
    server.STATE.chat_session = "s1"
    send("你好")
    assert picky.rewinds[-1] is None


def test_after_a_restart_nobody_knows_the_id(picky):
    failed(images=[BAD])
    server.STATE.refused_messages = refused_images.RefusedMessages()
    assert failed(message="你好", old_images=True) == (OLD_REFUSED, None)
    assert picky.rewinds == [None, None]


# --- PEAS


@pytest.mark.parametrize("step, text", [
    (["error", "refused", 400, None], OTHER_MODEL), (["error", "refused", 404, "no_images"], OTHER_MODEL),
    (["error", "refused", 502, None], "模型沒有給出可以用的回答"), (["error", "refused", 403, "api_key_not_started"], "課堂還沒開始"),
    (["error", "refused", 401, "api_key_expired"], "下課"), (["error", "refused", 429, None], "很多人"),
    (["error", "refused", 400, "context_length_exceeded"], "太長"), (["error", "network"], "連不到 router"),
    (["error", "timeout"], "等太久"), (["bug"], "沒有回答完"), (["exit", 3], "自己結束了")], ids=str)
def test_peas_gives_all_back_and_the_chat_goes_on(peas, step, text):
    peas.say("第一則")
    peas.script(壞=[step])
    error = peas.error("壞", images=[image()])
    assert text in error["error"] and error["goes_back"] is True
    assert ("看不懂" in error["error"]) is (text == OTHER_MODEL)
    peas.link()
    assert peas.say("再來")[-1] == {"done": True}
    assert [one for one, _ in peas.history("第一則")] == ["user", "agent"] * 2


@pytest.mark.parametrize("first", [["text", "開頭"], ["tool", "1", "start", "web_search"]], ids=["text", "tool"])
def test_peas_after_text_or_a_tool_the_message_does_not_go_back(peas, first):
    peas.script(壞=[first, ["error", "refused", 400, None]])
    error = peas.error("壞", images=[image()])
    assert error["goes_back"] is False and "看不懂" not in error["error"]
    assert error["not_kept"] is True and "not_kept" not in peas.error("壞")


def test_peas_with_older_images(peas):
    peas.say("這張", images=[image()])
    peas.script(壞=[["error", "refused", 400, None]], 沒課=[["error", "refused", 403, "api_key_not_started"]])
    assert peas.error("壞", old_images=True)["error"] == OLD_REFUSED
    assert peas.error("壞", old_images=True, images=[image()])["error"] == OTHER_MODEL + OLD_TOO
    assert "goes_back" not in peas.error("壞", old_images=True)
    assert "課堂還沒開始" in peas.error("沒課", old_images=True)["error"]
    assert "看不懂" not in peas.error("壞")["error"]


def test_peas_a_message_that_is_in_the_chat_does_not_go_back(peas):
    """The program ends after it wrote the chat. In the message box, the student would send it twice."""
    peas.script(存好就結束=[])
    error = peas.error("存好就結束", images=[image()])
    assert "自己結束了" in error["error"] and error["goes_back"] is False and "not_kept" not in error
    assert [one["images"] for one in peas.open("存好就結束").json()["messages"] if one["role"] == "user"] == [[image()]]
