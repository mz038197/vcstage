"""The chat with a PEAS agent outside the 模擬模式 (docs/adr/0014): VCStage, its program for PEAS and the router.
Only the HTTP entries of VCStage are used. fake_peas.py takes the place of the program with the real packages.
"""

import subprocess
from pathlib import Path

import pytest
import window_project
from clients import another_computer, this_computer
from fake_router import KEY, router  # noqa: F401 (router is a fixture)
from fake_router_oauth import LINKED_KEY
from peas_project import peas, stage, until  # noqa: F401 (fixtures)
from test_agent_source import CAPTAIN, words

from shell import agent_files, router_link, server
from shell.mitac import AFTER_STOP_NOTE

STEP_3 = "第 3 步"


# --- an answer


def test_the_student_gets_an_answer(peas):
    assert peas.say("你好", app_id="captain") == [{"delta": "你說："}, {"delta": "你好"}, {"done": True}]
    assert peas.sessions() == ["你好"]
    assert peas.history("你好") == [("user", "你好"), ("agent", "你說：你好")]


def test_the_text_comes_piece_by_piece(peas, stage):
    peas.script(問題=[["thinking"], ["text", "第一段"], ["wait", "go"], ["text", "，第二段"]])
    _answer, events = stage.chat("問題")
    assert [next(events), next(events)] == [{"activity": "thinking"}, {"delta": "第一段"}]
    peas.put("go")
    assert list(events) == [{"delta": "，第二段"}, {"done": True}]


def test_the_program_gets_the_agent_the_chat_and_the_router(peas, router):
    peas.say("你好\n第二行 😀")
    [start] = peas.starts()
    assert start["message"] == "你好\n第二行 😀"
    for said in (CAPTAIN.name, CAPTAIN.purpose, CAPTAIN.personality):
        assert said in start["instructions"]
    assert start["model"] == {"url": router.url, "name": "vcr-auto", "key": LINKED_KEY}
    assert start["max_tool_rounds"] == 10 and start["project"] == str(peas.root)
    assert start["chat_file"].startswith(str(peas.root / ".vcstage"))


def test_a_changed_agent_counts_from_the_next_message(peas):
    peas.say("一")
    peas.write_agent("captain", agent_files.Settings("船長", "開船", "你現在只說英文。"))
    peas.say("二")
    first, second = peas.starts()
    assert "只說英文" in second["instructions"] and "只說英文" not in first["instructions"]
    assert first["chat_file"] == second["chat_file"] and len(peas.programs()) == 1


def test_a_new_chat_and_another_agent_have_another_chat_file(peas):
    peas.say("一")
    peas.new_chat()
    peas.say("二")
    peas.talk_to("廚師")
    peas.say("三")
    assert len({start["chat_file"] for start in peas.starts()}) == 3
    assert peas.sessions() == ["三"]
    peas.talk_to("船長")
    assert sorted(peas.sessions()) == ["一", "二"]


def test_the_student_sees_the_tool_that_works(peas):
    peas.script(看=[["text", "我先看看。"], ["tool", "c1", "start", "list_my_tools"], ["tool", "c1", "end", "list_my_tools", "ok"],
                   ["thinking"], ["text", "好了"], ["text", "。"]])
    assert peas.say("看") == [
        {"delta": "我先看看。"}, {"activity": "tool", "tool": "list_my_tools", "text": "正在看我的工具"}, {"activity": "thinking"},
        {"delta": "\n\n好了"}, {"delta": "。"}, {"done": True}]
    assert peas.history("看")[1] == ("agent", "我先看看。\n\n好了。")


def test_after_ten_rounds_the_agent_says_that_it_stopped_and_goes_on(peas):
    peas.script(做=[["text", "做了一半"], ["end", "round_limit"]])
    events = peas.say("做")
    assert events[-1] == {"done": True}
    assert "做了一半\n\n" in words(events) and "10 輪工具" in words(events) and "繼續" in words(events)
    assert peas.history("做")[1] == ("agent", words(events))
    assert words(peas.say("繼續")) == "你說：繼續"
    assert len({start["chat_file"] for start in peas.starts()}) == 1


def test_the_test_of_step_4_leaves_nothing(peas):
    assert words(peas.say("請用一句話介紹你自己", test=True)) == "你說：請用一句話介紹你自己"
    assert peas.sessions() == [] and peas.chat_files() == []


def test_two_agents_answer_at_the_same_time(peas):
    peas.script(慢=[["text", "慢的"], ["wait", "go"], ["text", "好了"]])
    slow = peas.begins("慢")
    peas.got("慢")
    peas.turns_to("cook", "廚師")
    assert words(peas.say("快", test=True)) == "你說：快"
    peas.put("go")
    assert words(slow.end()) == "慢的好了"
    first, second = peas.starts()
    assert "船長" in first["instructions"] and "廚師" in second["instructions"]
    assert len(peas.programs()) == 1


def test_only_this_computer_uses_it(peas):
    assert another_computer().post("/api/chat", json={"message": "你好"}).status_code == 403
    assert peas.starts() == [] and peas.programs() == []


# --- 停止


def test_after_a_stop_the_next_message_gets_an_answer(peas):
    peas.script(長=[["text", "開頭"], ["wait", "never"]])
    talk = peas.begins("長")
    peas.got("長")
    talk.stop()
    assert "done" not in talk.end()[-1] and not any("error" in event for event in talk.end())
    assert peas.say("再來", after_stop=True)[-1] == {"done": True}
    first, second = peas.starts()
    assert second["message"].startswith(AFTER_STOP_NOTE) and first["chat_file"] == second["chat_file"]
    assert peas.history("長") == [("user", "長"), ("user", "再來"), ("agent", f"你說：{second['message']}")]
    assert len(peas.programs()) == 1


def test_the_next_message_waits_for_a_tool_that_still_runs(peas):
    peas.script(長=[["tool", "c1", "start", "run"], ["work", "tool-done"], ["tool", "c1", "end", "run", "ok"]])
    talk = peas.begins("長")
    peas.got("長")
    talk.stop()
    assert talk.end() == [{"activity": "tool", "tool": "run"}]   # the screen is free at once
    after = peas.begins("再來")
    after._thread.join(0.5)
    assert len(peas.starts()) == 1   # two replies must not write one chat file
    peas.put("tool-done")
    assert words(after.end()) == "你說：再來"


def test_a_message_that_waits_can_be_stopped_too(peas):
    peas.script(長=[["work", "tool-done"]])
    first = peas.begins("長")
    peas.got("長")
    first.stop()
    second = peas.begins("不要了")
    until(lambda: server.STATE.reply and server.STATE.reply[0] == second.reply_id)
    second.stop()
    assert second.end() == []
    third = peas.begins("再來")   # the first one still runs
    third._thread.join(0.5)
    assert len(peas.starts()) == 1
    peas.put("tool-done")
    assert words(third.end()) == "你說：再來"
    assert [start["message"] for start in peas.starts()] == ["長", "再來"]


def test_a_chat_that_is_deleted_after_a_stop_leaves_no_file(peas):
    peas.script(長=[["work", "tool-done"]])
    talk = peas.begins("長")
    peas.got("長")
    talk.stop()
    talk.end()
    assert peas.delete("長").status_code == 200
    peas.put("tool-done")
    peas.new_chat()
    peas.say("新的")
    until(lambda: len(peas.chat_files()) == 1)
    assert peas.sessions() == ["新的"]


def test_the_model_stops_when_the_browser_leaves(peas, stage):
    peas.script(長=[["text", "開頭"], ["wait", "go"], ["text", "，再來"], ["wait", "never"]])
    answer, events = stage.chat("長")
    assert next(events) == {"delta": "開頭"}
    answer.close()
    peas.put("go")   # the server sees it at the next piece, as with Agent Builder
    assert words(peas.say("再來")) == "你說：再來"   # it waits until the first one ended


def test_a_deleted_chat_is_gone(peas):
    peas.say("你好")
    assert len(peas.chat_files()) == 1
    assert peas.delete("你好").status_code == 200
    assert peas.sessions() == [] and peas.chat_files() == []


# --- the key


def test_without_a_link_the_student_goes_to_step_3_and_env_does_not_help(peas):
    router_link.path(peas.root).unlink()
    assert peas.status()["link"] == "none" and peas.connection() == "unlinked"
    for more in ({}, {"test": True}):
        error = peas.error(**more)
        assert error["code"] == "auth" and STEP_3 in error["error"] and "連結" in error["error"]
    assert peas.programs() == [] and peas.sessions() == []
    peas.link()
    assert peas.status()["link"] == "ok" and peas.connection() == "ok"
    assert peas.say("你好")[-1] == {"done": True}


def test_a_key_of_an_old_class_sends_the_student_to_step_3(peas):
    peas.say("你好")
    peas.link(seconds=-1)
    assert peas.status()["link"] == "expired" and peas.connection() == "unlinked"
    error = peas.error()
    assert error["code"] == "auth" and STEP_3 in error["error"]
    assert len(peas.starts()) == 1


def test_a_key_that_the_router_refuses_is_expired_from_now_on(peas):
    peas.script(你好=[["error", "refused", 401, "api_key_expired"]])
    error = peas.error()
    assert error["code"] == "auth" and STEP_3 in error["error"] and error["details"]["status"] == 401
    assert peas.status()["link"] == "expired"
    assert STEP_3 in peas.error("再來")["error"] and len(peas.starts()) == 1


def test_a_refused_old_key_does_not_end_the_new_link(peas):
    peas.script(你好=[["wait", "go"], ["error", "refused", 401, "api_key_expired"]])
    talk = peas.begins("你好")
    peas.got("你好")
    peas.link(key="fake-linked-key-8")
    peas.put("go")
    assert "再試一次" in talk.end()[-1]["error"]
    assert peas.status()["link"] == "ok" and peas.say("再來")[-1] == {"done": True}
    assert peas.starts()[-1]["model"]["key"] == "fake-linked-key-8"


def test_the_connection_asks_the_router_and_no_model(peas, router):
    assert peas.connection() == "ok" and router.oauth.checked == 1
    router.oauth.broken = 503, {}
    assert peas.connection() == "unknown"
    router.oauth.broken, router.oauth.usable = None, False
    assert peas.connection() == "unlinked" and peas.status()["link"] == "expired"
    assert router.received == [] and peas.programs() == []


def test_the_keys_are_only_in_stdin(peas, monkeypatch):
    monkeypatch.setenv("VCR_API_KEY", KEY)   # as load_dotenv does
    monkeypatch.setenv("LANGSMITH_API_KEY", "fake-trace-key")
    peas.script(你好=[["error", "refused", 403, "api_key_not_started"]])
    said = [str(peas.error()), str(peas.say("再來")), str(peas.status()), str(peas.people())]
    [program] = peas.programs()
    for key in (LINKED_KEY, KEY, "fake-trace-key"):
        assert key not in str(program) and key not in str(said)
    kept = [path for path in peas.root.rglob("*") if path.is_file() and LINKED_KEY.encode() in path.read_bytes()]
    assert kept == [router_link.path(peas.root)]
    assert KEY not in str(peas.starts())


# --- what does not work


@pytest.mark.parametrize("category, status, code, words_, kind", [
    ("refused", 403, "api_key_not_started", "課堂還沒開始", "agent"),
    ("refused", 403, "model_not_allowed", "沒有開放", "agent"),
    ("refused", 403, None, "告訴老師", "agent"),
    ("refused", 429, None, "很多人", "agent"),
    ("refused", 503, "upstream_busy", "很多人", "agent"),
    ("refused", 502, "upstream_authentication_error", "過一下再試", "agent"),
    ("refused", 413, None, "太長", "agent"),
    ("too_long", None, None, "太長", "agent"),
    ("network", None, None, "連不到 router", "network"),
    ("timeout", None, None, "等太久", "agent"),
    ("not_saved", None, None, "不會記得", "agent"),
    ("failed", None, None, "沒有回答完", "agent"),
])
def test_each_failure_has_a_text_and_the_chat_goes_on(peas, category, status, code, words_, kind):
    peas.script(你好=[["text", "開頭"], ["error", category, status, code]])
    events = peas.say("你好")
    assert events[0] == {"delta": "開頭"}
    assert words_ in events[-1]["error"] and events[-1]["code"] == kind
    assert events[-1]["details"]["status"] == status
    assert "nobody may see" not in str(events)
    assert peas.status()["link"] == "ok" and peas.say("再來")[-1] == {"done": True}
    assert peas.history("你好") == [("user", "再來"), ("agent", "你說：再來")]   # the agent does not know the other one


def test_a_mistake_in_the_program_is_an_error_of_one_reply(peas):
    peas.script(你好=[["bug"]])
    error = peas.error()
    assert error["code"] == "agent" and error["details"]["error_type"] == "ZeroDivisionError"
    assert peas.say("再來")[-1] == {"done": True} and len(peas.programs()) == 1


def test_what_a_package_prints_does_not_get_into_the_answer(peas):
    peas.script(你好=[["print"], ["text", "好"]])
    assert peas.say("你好") == [{"delta": "好"}, {"done": True}]


def test_the_chats_do_not_go_into_git(peas):
    peas.say("你好")
    [file] = peas.chat_files()
    path = file.relative_to(peas.root).as_posix()
    repo = server.STATIC.parent.parent
    assert subprocess.run(["git", "check-ignore", "-q", path], cwd=repo).returncode == 0


def test_the_chats_stay_after_a_change_of_the_source(peas):
    peas.say("你好")
    assert peas.choose("agent_builder").status_code == 200
    assert peas.choose("peas").status_code == 200
    assert peas.sessions() == ["你好"]
    assert this_computer().get("/api/status").json()["source"]["closed"] == {}


def test_a_deleted_agent_takes_its_chats_with_it(peas, monkeypatch):
    peas.say("你好")
    peas.turns_to("cook", "廚師")
    peas.say("做菜")
    window = server.start_agent_window(8790)
    try:
        project = window_project.Project(peas.root, window)
        with monkeypatch.context() as during:   # another program uses a file
            during.setattr(Path, "rename", refuse)
            refused = project.answer(project.plan("delete", "captain"), "delete")
        assert not refused["ok"] and len(peas.chat_files()) == 2
        assert project.answer(project.plan("delete", "captain"), "delete")["ok"]
    finally:
        window.stop()
    [file] = peas.chat_files()
    assert file.parent.name == "cook" and peas.sessions() == ["做菜"]


def refuse(*_given):
    raise PermissionError(13, "in use")
