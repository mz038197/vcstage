"""The Sessions of a PEAS agent stay on this computer (docs/adr/0014): the student closes VCStage, opens it again and goes on.
Only the HTTP entries of VCStage are used. fake_peas.py takes the place of the program, and it writes the same chat files."""

import json

from clients import this_computer
from fake_router import router  # noqa: F401 (router is a fixture)
from peas_project import peas, stage  # noqa: F401 (fixtures)
from test_agent_source import words

from shell import router_link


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
