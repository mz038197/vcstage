"""停止 also ends the 我的工具 calls of the stopped reply (docs/adr/0006, VC-410).

The real chat routes, MitacClient and tool port. Only the platform is fake, and the test itself is VansPod:
it asks /check, then /stopped while the student decides, then /mcp.
"""

import json
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import pytest
from clients import this_computer
from fake_platform import HALF, FakePlatform
from test_my_tools_use import SNACK, Project

from shell import mitac, my_tools, server
from shell.my_tool_calls import MyToolCalls, PlatformCall

LAST_TEXT = "等一下"   # after the events of a test
PADDING = {"padding": "x" * 1100}   # requests gives the events before it only after it has read 512 bytes more
OTHER = {"name": "小華", "snack": "紅豆餅"}


def call(name="use_my_tool", args=None, call_id="c1", **more) -> dict:
    """The platform event of one tool call. It has no result yet."""
    args = {"tool_name": "order_snack", "values": SNACK} if args is None else args
    return {"author": "a", "content": {"parts": [{"functionCall": {"id": call_id, "name": name, "args": args}}]}, **more}


def result(name="use_my_tool", call_id="c1") -> dict:
    return {"author": "a", "content": {"parts": [{"functionResponse": {"id": call_id, "name": name, "response": {}}}]}}


class Vcstage(Project):
    """An open project with a chat on the right."""

    def __init__(self, root, platform):
        super().__init__(root)
        self.platform = platform
        self.port.calls._now = lambda: time.monotonic() + self.later   # a test can let time pass
        self.later = 0.0
        self.read_all = threading.Event()   # set when VCStage has read the events of the reply
        self.replies: list[tuple[threading.Thread, str]] = []   # each reply of chat(), and its reply_id

    def chat(self, *events, reply_id="r1") -> threading.Thread:
        """Send a message. The platform sends these events, and then the reply waits, as for a tool that has no answer."""
        self.platform.reply, self.platform.events = HALF, [
            *events, {"author": "a", "content": {"parts": [{"text": LAST_TEXT}]}}, PADDING]

        def read():
            with this_computer().stream("POST", "/api/chat", json={"message": "登記", "reply_id": reply_id}) as reply:
                for _ in reply.iter_lines():
                    pass

        self.read_all.clear()
        thread = threading.Thread(target=read, daemon=True)
        self.replies.append((thread, reply_id))
        thread.start()
        assert self.read_all.wait(5)
        return thread

    def stop(self, thread, reply_id="r1"):
        assert this_computer().post("/api/chat/stop", json={"reply_id": reply_id}).status_code == 200
        thread.join(5)
        assert not thread.is_alive()

    def allow(self, check, values=SNACK, tool_name="order_snack") -> dict:
        """The student allows the call of this /check answer."""
        response = self.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {
            "name": "use_my_tool", "arguments": {"tool_name": tool_name, "values": values},
            "_meta": {"vcstage/call_id": check["call_id"]}}})
        return response.json()["result"]["structuredContent"]

    def is_stopped(self, check) -> bool:
        answer = self.post("/stopped", json={"call_id": check["call_id"]}).json()
        assert answer["ok"] is True
        return answer["stopped"]


@pytest.fixture
def platform():
    platform = FakePlatform()
    yield platform
    platform.stop()


@pytest.fixture
def vcstage(tmp_path, platform, monkeypatch):
    monkeypatch.setattr(server, "AGENTS_FILE", tmp_path / "agents.json")
    monkeypatch.setenv("MITAC_SPACE_ID", "2")
    monkeypatch.setenv("MITAC_APP_ID", "74")
    server.STATE.client, server.STATE.chat_session = platform.client(), "s1"
    vcstage = Vcstage(tmp_path, platform)
    monkeypatch.setattr(server, "MY_TOOL_CALLS", vcstage.port.calls)
    to_browser = server.for_browser

    def watch(item):
        if item.get("delta") == LAST_TEXT:
            vcstage.read_all.set()
        return to_browser(item)

    monkeypatch.setattr(server, "for_browser", watch)
    yield vcstage
    for thread, reply_id in vcstage.replies:   # an open reply counts in STATE.messages, also in the next test of this process
        if thread.is_alive():
            vcstage.stop(thread, reply_id)
    vcstage.port.stop()
    server.STATE.client, server.STATE.chat_session = None, None
    server.STATE.reply, server.STATE.ended_reply, server.STATE.stopped_reply = None, None, None


def test_a_call_of_the_stopped_reply_does_not_run_when_the_student_allows_it(vcstage):
    reply = vcstage.chat(call())
    check = vcstage.check("order_snack", SNACK)
    assert check["ok"] and not vcstage.is_stopped(check)
    vcstage.stop(reply)
    assert vcstage.is_stopped(check)
    answer = vcstage.allow(check)
    assert (answer["ok"], answer["error"]) == (False, "stopped")
    assert vcstage.rows() == []


def test_a_direct_tool_of_the_stopped_reply_does_not_run(vcstage):
    reply = vcstage.chat(call("my_order_snack", SNACK))
    check = vcstage.check("order_snack", SNACK)
    vcstage.stop(reply)
    assert vcstage.allow(check)["error"] == "stopped"
    assert vcstage.rows() == []


def test_a_call_that_the_platform_marks_as_hidden_is_stopped_too():
    lines = ["event: hide", "data: " + json.dumps(call()), ""]
    calls = mitac.OpenCalls()
    assert list(mitac.reply_items(iter(lines), calls)) == []
    assert [open_call.tool for open_call in calls.take()] == ["use_my_tool"]


# --- only the stopped call
def test_other_values_and_other_tools_go_on(vcstage):
    reply = vcstage.chat(call())
    stopped = vcstage.check("order_snack", SNACK)
    other_values, other_tool = vcstage.check("order_snack", OTHER), vcstage.check("add_note", {"text": "買牛奶"})
    vcstage.stop(reply)
    assert [vcstage.is_stopped(check) for check in (stopped, other_values, other_tool)] == [True, False, False]
    assert vcstage.allow(other_values, OTHER)["ok"]
    assert vcstage.allow(other_tool, {"text": "買牛奶"}, "add_note")["ok"]
    assert vcstage.rows() == [OTHER]


def test_the_same_call_sent_again_after_the_stop_runs(vcstage):
    reply = vcstage.chat(call())
    old = vcstage.check("order_snack", SNACK)
    vcstage.stop(reply)
    vcstage.later = 6
    vcstage.chat(call(call_id="c2"), reply_id="r2")
    new = vcstage.check("order_snack", SNACK)
    assert (vcstage.is_stopped(old), vcstage.is_stopped(new)) == (True, False)
    assert vcstage.allow(new)["ok"]
    assert vcstage.allow(old)["error"] == "stopped"
    assert vcstage.rows() == [SNACK]


def test_a_call_with_a_result_before_the_stop_does_not_stop_the_next_same_call(vcstage):
    reply = vcstage.chat(call(), result())
    assert vcstage.allow(vcstage.check("order_snack", SNACK))["ok"]
    vcstage.stop(reply)
    assert vcstage.allow(vcstage.check("order_snack", SNACK))["ok"]
    assert vcstage.rows() == [SNACK, SNACK]


def test_a_reply_that_loses_its_platform_connection_stops_no_call(vcstage, platform):
    reply = vcstage.chat(call())
    check = vcstage.check("order_snack", SNACK)
    platform.drop()
    reply.join(5)
    assert not reply.is_alive()
    assert not vcstage.is_stopped(check)
    assert vcstage.allow(check)["ok"]


def test_a_browser_that_leaves_stops_no_call(vcstage):
    vcstage.platform.reply, vcstage.platform.events = HALF, [call(), PADDING]
    reply = server.stream_reply(server.STATE.client, 2, 74, "s1", "登記", reply_id="r1")
    next(reply)
    check = vcstage.check("order_snack", SNACK)
    reply.close()   # as ReplyResponse does when the browser left
    assert vcstage.allow(check)["ok"]


def test_a_stop_counts_also_when_the_browser_closed_its_connection_first(vcstage):
    """dock.js ends the reply on the screen first, and then it sends the stop."""
    vcstage.platform.reply, vcstage.platform.events = HALF, [call(), PADDING]
    reply = server.stream_reply(server.STATE.client, 2, 74, "s1", "登記", reply_id="r1")
    next(reply)
    check = vcstage.check("order_snack", SNACK)
    reply.close()
    assert this_computer().post("/api/chat/stop", json={"reply_id": "r1"}).status_code == 200
    assert vcstage.allow(check)["error"] == "stopped"


# --- a call that nobody can tell from the stopped one
def test_two_same_calls_that_both_wait_are_both_stopped_and_the_next_one_runs(vcstage):
    reply = vcstage.chat(call())
    both = [vcstage.check("order_snack", SNACK) for _ in range(2)]   # one is from another chat
    vcstage.stop(reply)
    assert [vcstage.allow(check)["error"] for check in both] == ["stopped", "stopped"]
    vcstage.later = 6
    assert vcstage.allow(vcstage.check("order_snack", SNACK))["ok"]
    assert vcstage.rows() == [SNACK]


def test_a_stopped_call_that_arrives_after_the_stop_is_refused_once_and_nobody_is_asked(vcstage):
    vcstage.stop(vcstage.chat(call()))
    late = vcstage.check("order_snack", SNACK)
    assert (late["ok"], late["error"], late["title"]) == (False, "stopped", "登記點心")
    assert vcstage.allow(vcstage.check("order_snack", SNACK))["ok"]
    assert vcstage.rows() == [SNACK]


def test_a_finished_same_call_does_not_hide_a_stopped_call_that_is_on_its_way(vcstage):
    first = vcstage.check("order_snack", SNACK)
    assert vcstage.allow(first)["ok"]
    vcstage.stop(vcstage.chat(call(), result(), call(call_id="c2")))
    vcstage.later = 6   # also when it needs a long time
    assert vcstage.check("order_snack", SNACK)["error"] == "stopped"
    assert vcstage.rows() == [SNACK]


def test_a_same_call_of_another_chat_does_not_hide_a_stopped_call_that_is_on_its_way(vcstage):
    reply = vcstage.chat(call())
    other_chat = vcstage.check("order_snack", SNACK)
    vcstage.stop(reply)
    assert vcstage.is_stopped(other_chat)
    assert vcstage.check("order_snack", SNACK)["error"] == "stopped"
    assert vcstage.check("order_snack", SNACK)["ok"]


def test_when_one_of_two_same_calls_arrives_after_the_stop_a_later_call_runs(vcstage):
    reply = vcstage.chat(call(), call(call_id="c2"))
    vcstage.check("order_snack", SNACK)
    vcstage.stop(reply)
    assert vcstage.check("order_snack", SNACK)["error"] == "stopped"
    vcstage.later = 60
    assert vcstage.check("order_snack", SNACK)["ok"]


def test_a_late_call_does_not_use_up_the_stop_of_a_call_with_no_args(vcstage):
    no_args = call(call_id="c2")
    del no_args["content"]["parts"][0]["functionCall"]["args"]
    vcstage.stop(vcstage.chat(call(), no_args))
    assert vcstage.check("order_snack", SNACK)["error"] == "stopped"
    assert vcstage.check("add_note", {"text": "買牛奶"})["error"] == "stopped"


def test_a_stopped_call_with_no_args_in_its_event_stops_the_calls_of_that_tool(vcstage):
    event = call("my_order_snack")
    del event["content"]["parts"][0]["functionCall"]["args"]
    reply = vcstage.chat(event)
    check, other = vcstage.check("order_snack", SNACK), vcstage.check("add_note", {"text": "買牛奶"})
    vcstage.stop(reply)
    assert [vcstage.is_stopped(found) for found in (check, other)] == [True, False]


# --- a run that started
def test_a_run_that_started_before_the_stop_finishes_and_blocks_nothing_later(vcstage):
    vcstage.write(slow="import time\nfrom shell import db\ndef slow():\n    time.sleep(2)\n"
                       "    db.run(\"INSERT INTO orders (name, snack) VALUES ('慢', '慢')\")\n    return 'done'\n")
    reply = vcstage.chat(call(args={"tool_name": "slow", "values": {}}))
    check = vcstage.check("slow")
    with ThreadPoolExecutor() as pool:
        run = pool.submit(vcstage.allow, check, {}, "slow")
        time.sleep(0.7)   # the run has started
        vcstage.stop(reply)
        assert run.result()["ok"]
    assert len(vcstage.rows()) == 1
    vcstage.later = 6
    assert vcstage.check("slow")["ok"]


# --- a VansPod that does not know call_id, and other doors
def test_without_a_call_id_the_stopped_call_is_refused_and_the_same_new_call_runs(vcstage):
    reply = vcstage.chat(call())
    vcstage.check("order_snack", SNACK)
    vcstage.stop(reply)
    vcstage.later = 6
    vcstage.check("order_snack", SNACK)
    assert vcstage.use("order_snack", SNACK)["error"] == "stopped"   # the student sees the oldest question first
    assert vcstage.rows() == []
    assert vcstage.use("order_snack", SNACK)["ok"]
    assert vcstage.rows() == [SNACK]


def test_the_stop_does_not_touch_a_try_out_or_the_coding_agent(vcstage):
    vcstage.stop(vcstage.chat(call()))
    assert my_tools.try_my_tool("order_snack", SNACK, vcstage.root)["ok"]
    assert my_tools.use_my_tool("order_snack", SNACK, vcstage.root)["ok"]


# --- a call_id runs one time, and a stopped call is not kept for ever
def test_a_call_id_that_was_used_or_is_unknown_does_not_run(vcstage):
    check = vcstage.check("order_snack", SNACK)
    assert vcstage.allow(check)["ok"]
    assert vcstage.allow(check)["error"] == "expired"
    unknown = {"call_id": "from-before-the-restart"}
    assert vcstage.is_stopped(unknown)
    assert vcstage.allow(unknown)["error"] == "expired"
    assert vcstage.rows() == [SNACK]


def test_a_stopped_call_that_never_arrives_blocks_nothing_after_5_minutes():
    clock = [1000.0]
    calls = MyToolCalls(now=lambda: clock[0])
    calls.stop([PlatformCall("use_my_tool", "order_snack", {"values": SNACK}, clock[0])])
    clock[0] += 301
    assert calls.check("order_snack", SNACK, {"ok": True})["ok"]


def test_stopped_has_the_protection_and_the_format_check_of_the_tool_port(vcstage):
    assert vcstage.post("/stopped", json={"call_id": "x"}, headers={"X-VCStage-Code": "wrong"}).status_code == 401
    for body in ({}, {"call_id": 3}, []):
        assert vcstage.post("/stopped", json=body).json()["error"] == "invalid_request"
