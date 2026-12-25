"""The Sessions of a PEAS agent stay on this computer (docs/adr/0014): the student closes VCStage, opens it again and goes on.
Only the HTTP entries of VCStage are used. fake_peas.py takes the place of the program, and it writes the same chat files."""

import json
import shutil
from pathlib import Path

import pytest
import window_project
from clients import this_computer
from fake_router import router  # noqa: F401 (router is a fixture)
from peas_project import peas, stage, until  # noqa: F401 (fixtures)
from test_agent_source import words

from shell import agent_files, peas_client, peas_tools, router_link, server
from shell.mitac import MitacError, NotFoundError


def test_after_a_restart_the_student_goes_on_with_the_chat(peas):
    peas.say("你好\n第二行 😀")
    before = peas.history("你好 第二行 😀")
    peas.restart()
    assert peas.sessions() == ["你好 第二行 😀"]
    assert peas.history("你好 第二行 😀") == before == [("user", "你好\n第二行 😀"), ("agent", "你說：你好\n第二行 😀")]
    peas.say("再來")
    first, second = peas.starts()
    assert first["chat_file"] == second["chat_file"]   # so the agent remembers it
    assert peas.history("你好 第二行 😀") == [*before, ("user", "再來"), ("agent", "你說：再來")]


def test_without_a_link_the_old_chats_can_be_read(peas):
    peas.say("你好")
    peas.restart()
    router_link.path(peas.root).unlink()
    assert peas.history("你好") == [("user", "你好"), ("agent", "你說：你好")]


# --- what the student saw


def test_the_reopened_chat_is_the_one_that_the_student_saw(peas):
    peas.script(看=[["text", "我先看看。"], ["tool", "c1", "start", "list_my_tools"], ["tool", "c1", "end", "list_my_tools", "ok"],
                   ["text", "好了。"]],
                做=[["text", "做了一半"], ["end", "round_limit"]], 默=[["end", "round_limit"]])
    seen = [("agent", words(peas.say(text))) for text in ("看", "做", "默", "繼續")]
    assert seen[0] == ("agent", "我先看看。\n\n好了。") and "10 輪工具" in seen[1][1] and "10 輪工具" in seen[2][1]
    before = peas.history("看")
    assert before[1::2] == seen and [text for _role, text in before[::2]] == ["看", "做", "默", "繼續"]
    peas.restart()
    assert peas.history("看") == before


def test_after_a_stop_the_chat_has_what_the_agent_remembers(peas, stage):
    peas.script(長=[["text", "我先看看。"], ["tool", "c1", "start", "run"], ["tool", "c1", "end", "run", "ok"], ["text", "說到一"],
                   ["wait", "never"]])
    answer, events = stage.chat("長", reply_id="reply")
    seen = [next(events) for _number in range(4)]
    assert seen[0] == {"delta": "我先看看。"} and seen[3] == {"delta": "\n\n說到一"}
    assert this_computer().post("/api/chat/stop", json={"reply_id": "reply"}).status_code == 200
    assert list(events) == []
    peas.say("再來", after_stop=True)
    peas.restart()
    assert peas.history("長")[:3] == [("user", "長"), ("agent", "我先看看。"), ("user", "再來")]


def test_a_long_chat_shows_the_old_messages_and_not_the_summary(peas):
    peas.say("第一則")
    [file] = peas.chat_files()
    lines = file.read_text(encoding="utf-8").splitlines()   # as peas-agent-core writes it after a summary
    lines[0] = json.dumps({"_type": "metadata", "long_term_memory": False, "last_consolidated": 2,
                           "session_summary": {"text": "只給模型的摘要", "until": 2}}, ensure_ascii=False)
    file.write_text("\n".join(lines) + "\n", encoding="utf-8")
    peas.restart()
    assert peas.history("第一則") == [("user", "第一則"), ("agent", "你說：第一則")]
    assert "摘要" not in peas.open("第一則").text
    assert words(peas.say("第二則")) == "你說：第二則" and len(peas.history("第一則")) == 4


# --- a broken file


WAYS = {
    "not JSON": lambda lines: [lines[0], lines[1][:-9], *lines[2:]],
    "half of the file": lambda lines: [lines[0], lines[1], lines[2][:5]],
    "zeros": lambda lines: [b"\0" * 400],
    "empty": lambda lines: [],
    "no first line": lambda lines: lines[1:],
    "not UTF-8": lambda lines: [*lines, '{"role": "user", "content": "舊"}'.encode("big5")],
    "not an object": lambda lines: [*lines, b"[]"],
    "an unknown role": lambda lines: [*lines, b'{"role": "robot", "content": "x"}'],
    "a text that is no text": lambda lines: [*lines, b'{"role": "user", "content": null}'],
    "broken tool calls": lambda lines: [*lines, b'{"role": "assistant", "content": "", "tool_calls": [{"name": "run", "args": 5}]}'],
}


@pytest.mark.parametrize("way", WAYS)
def test_a_broken_chat_stays_as_it_is_and_the_others_work(peas, way):
    peas.say("好的")
    peas.new_chat()
    peas.say("壞的")
    file = next(path for path in peas.chat_files() if "壞的" in path.read_text(encoding="utf-8"))
    broken = b"\n".join(WAYS[way](file.read_bytes().splitlines()))
    file.write_bytes(broken)
    error = peas.error("還在嗎")   # it is still the open one
    assert "壞了" in error["error"] and file.name in error["error"] and len(peas.starts()) == 2
    peas.restart()
    assert sorted(peas.sessions()) == ["壞的", "好的"]
    answer = peas.open("壞的")
    assert not answer.is_success and "壞了" in answer.json()["error"] and file.name in answer.json()["error"]
    assert file.read_bytes() == broken
    assert peas.history("好的") == [("user", "好的"), ("agent", "你說：好的")]
    assert words(peas.say("繼續")) == "你說：繼續"
    assert peas.delete("壞的").status_code == 200 and peas.sessions() == ["好的"]


@pytest.mark.parametrize("content", [None, b"", b"{", b"[]", b'{"name": 5}', b'{"name": "x", "notes": {"1": 5}}', b"\xff"])
def test_a_chat_without_its_name_gets_the_first_message_as_its_name(peas, content):
    peas.say("第一句話 很長很長很長很長很長很長很長")
    [file] = peas.chat_files()
    if content is None:
        file.with_suffix(".json").unlink()
    else:
        file.with_suffix(".json").write_bytes(content)
    peas.restart()
    assert peas.sessions() == ["第一句話 很長很長很長很長很長很長很長"[:20]]
    peas.history(peas.sessions()[0])
    assert peas.say("再來")[-1] == {"done": True} and len(peas.history(peas.sessions()[0])) == 4


def test_a_chat_with_two_broken_files_is_still_in_the_list(peas):
    peas.say("壞的")
    [file] = peas.chat_files()
    file.write_bytes(b"{")
    file.with_suffix(".json").write_bytes(b"{")
    peas.new_chat()
    peas.say("好的")
    assert len(peas.sessions()) == 2 and "好的" in peas.sessions()


def test_other_files_in_the_folder_are_no_chats(peas):
    peas.say("你好")
    [file] = peas.chat_files()
    file.with_name(file.name + ".tmp").write_text("half", encoding="utf-8")   # a program that ended in the middle of a save
    for name in ("notes.json", "notes.jsonl", "desktop.ini"):
        file.with_name(name).write_text("{}", encoding="utf-8")
    file.with_name("a" * 32 + ".tmp").mkdir()
    peas.restart()
    assert peas.sessions() == ["你好"]


def test_an_id_is_no_path(peas):
    peas.say("你好")
    [file] = peas.chat_files()
    peas.turns_to("cook", "廚師")
    for wrong in (f"../captain/{file.stem}", file.stem, file.stem.upper(), "", "con", str(file.with_suffix(""))):
        for what in ("open", "delete"):
            assert this_computer().post(f"/api/session/{what}", json={"session_id": wrong}).status_code == 404
    assert file.exists()


# --- a reply that does not end well


def test_a_program_that_ends_after_the_save_leaves_one_truth(peas):
    peas.say("你好")
    assert "自己結束了" in peas.error("存好就結束")["error"]
    assert peas.history("你好")[2:] == [("user", "存好就結束"), ("agent", "你說：存好就結束")]   # the agent remembers it
    assert words(peas.say("再來")) == "你說：再來" and len(peas.history("你好")) == 6


def test_vcstage_that_closes_during_a_reply_keeps_the_chat_before_it(peas):
    peas.script(長=[["text", "開頭"], ["wait", "never"]])
    peas.say("你好")
    talk = peas.begins("長")
    peas.got("長")
    peas.restart()
    assert "error" in talk.end()[-1]
    assert peas.sessions() == ["你好"] and peas.history("你好") == [("user", "你好"), ("agent", "你說：你好")]
    assert words(peas.say("再來")) == "你說：再來"


def test_only_one_reply_writes_a_chat_also_when_another_one_stops_waiting(peas, monkeypatch):
    monkeypatch.setattr(peas_client, "WAIT_SECONDS", 0.5)
    peas.script(長=[["work", "tool-done"]])
    first = peas.begins("長")
    peas.got("長")
    first.stop()
    second = peas.begins("不要了")
    until(lambda: server.STATE.reply and server.STATE.reply[0] == second.reply_id)
    second.stop()
    third = peas.begins("再來")   # the second one did not see its 停止 yet
    third._thread.join(1.5)
    assert len(peas.starts()) == 1
    peas.put("tool-done")
    assert words(third.end()) == "你說：再來"


def test_a_message_that_did_not_get_to_the_program_does_not_hold_the_chat(peas, monkeypatch):
    with monkeypatch.context() as during:
        during.setattr(peas_tools, "servers", no_tools)
        assert "不知道" in peas.error("你好")["error"]
    assert words(peas.say("再來")) == "你說：再來"


def no_tools(*_given, **_named):
    raise MitacError("不知道")


# --- 刪除


def test_a_chat_that_is_deleted_during_a_reply_is_gone(peas):
    peas.script(長=[["text", "開頭"], ["wait", "go"], ["text", "，結尾"]])
    talk = peas.begins("長")
    peas.got("長")
    assert peas.delete("長").status_code == 200
    assert peas.sessions() == []
    peas.put("go")
    talk.end()
    until(lambda: files_of(peas) == [])
    peas.restart()
    assert peas.sessions() == []


def test_a_message_that_waits_in_a_deleted_chat_does_not_start(peas):
    peas.script(長=[["work", "tool-done"]])
    first = peas.begins("長")
    peas.got("長")
    first.stop()
    second = peas.begins("再來")
    until(lambda: server.STATE.reply and server.STATE.reply[0] == second.reply_id)
    assert peas.delete("長").status_code == 200
    peas.put("tool-done")
    assert "error" in second.end()[-1]
    assert len(peas.starts()) == 1 and files_of(peas) == []


def test_a_deleted_chat_does_not_come_back_after_a_crash(peas, tmp_path):
    """PEAS saved its file after 刪除, and VCStage ended before it could delete that file too."""
    peas.script(長=[["work", "tool-done"]])
    peas.say("你好")
    [file] = peas.chat_files()
    saved = file.read_bytes()
    talk = peas.begins("長")
    peas.got("長")
    assert peas.delete("你好").status_code == 200
    shutil.copytree(file.parent, tmp_path / "at the crash")
    talk.stop()
    peas.restart()
    shutil.rmtree(file.parent)
    shutil.copytree(tmp_path / "at the crash", file.parent)
    file.write_bytes(saved)
    assert peas.sessions() == [] and files_of(peas) == []


def test_a_chat_that_cannot_be_deleted_stays_complete(peas, monkeypatch):
    peas.say("你好")
    with monkeypatch.context() as during:   # another program uses a file
        during.setattr(Path, "unlink", refuse)
        answer = peas.delete("你好")
    assert answer.status_code == 500 and "關掉" in answer.json()["error"]
    peas.restart()
    assert peas.history("你好") == [("user", "你好"), ("agent", "你說：你好")]
    assert peas.delete("你好").status_code == 200 and files_of(peas) == []


def test_agents_with_similar_names_have_their_own_chats(peas):
    for file, name in (("cook_2", "廚師 2"), ("cook_22", "廚師  2")):
        peas.write_agent(file, agent_files.Settings(name, "做菜", "你很會做菜。"))
    for file, name in (("cook", "廚師"), ("cook_2", "廚師 2"), ("cook_22", "廚師  2")):
        peas.turns_to(file, name)
        peas.say(f"給 {file}")
    window = server.start_agent_window(8790)
    try:
        project = window_project.Project(peas.root, window)
        assert project.answer(project.plan("delete", "cook_2"), "delete")["ok"]
    finally:
        window.stop()
    peas.restart()
    for file, name in (("cook", "廚師"), ("cook_22", "廚師  2")):
        peas.turns_to(file, name)
        assert peas.sessions() == [f"給 {file}"]
    peas.write_agent("cook_2", agent_files.Settings("廚師 2", "做菜", "你很會做菜。"))   # a new one with the old name
    peas.turns_to("cook_2", "廚師 2")
    assert peas.sessions() == []


# --- a question that nobody keeps


def test_the_test_of_step_4_has_no_file_at_any_moment(peas):
    peas.script(問=[["text", "開頭"], ["wait", "go"]])
    peas.say("你好")
    before = files_of(peas)
    talk = peas.begins("問", test=True)
    peas.got("問")
    assert files_of(peas) == before and peas.sessions() == ["你好"]
    peas.put("go")
    assert talk.end()[-1] == {"done": True}
    kept, not_kept = peas.starts()
    assert kept["chat_file"] and not_kept["chat_file"] is None
    assert files_of(peas) == before and peas.sessions() == ["你好"]


def test_the_question_of_a_page_is_not_kept(peas):
    """VC-572: page_question.py asks the client with an id of its own."""
    client = server.chat_source().client()
    peas.say("你好")
    before = files_of(peas)
    id = client.create_session("peas", "cook", "網頁提問", session_id="page-0123456789ab")
    assert list(client.run_sse("peas", "cook", id, "問題")) == [{"delta": "你說："}, {"delta": "問題"}]
    assert client.list_sessions("peas", "cook") == [] and files_of(peas) == before
    client.delete_session("peas", "cook", id)
    with pytest.raises(NotFoundError):
        client.session_history("peas", "cook", id)


def files_of(peas):
    return [path for path in (peas.root / ".vcstage" / "peas" / "chats").rglob("*") if path.is_file()]


def refuse(*_given, **_more):
    raise PermissionError(13, "in use")
