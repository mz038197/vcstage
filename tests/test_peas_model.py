"""The model of a PEAS agent (docs/adr/0014): which one a message uses, and the choice in the window of the agent. The fake
router lists the models of the class session. Only the HTTP entries are used; the scripts of the window run in Node."""

import json

import pytest
from fake_router import ROUTER_TEXT, refusal, router  # noqa: F401 (router is a fixture)
from fake_router_oauth import LINKED_KEY
from peas_project import peas, until  # noqa: F401 (peas is a fixture)

FIRST, SECOND = "openai@fake-chat-1", "openrouter@fake/chat-2"   # the open models of fake_router.py, in its order
STEP_2, STEP_3 = "第 2 步", "第 3 步"


def choices_file(peas, file="captain"):  # noqa: F811
    return peas.root / "agents" / f"{file}.peas.json"


def write_choices(peas, data, file="captain"):  # noqa: F811
    choices_file(peas, file).write_text(json.dumps(data), encoding="utf-8")


def used(peas):  # noqa: F811
    """The model of the last message."""
    return peas.starts()[-1]["model"]["name"]


# --- which model a message uses


@pytest.mark.parametrize("picked, model", [(False, "vcr-auto"), (True, FIRST)])
def test_without_a_choice_the_agent_uses_auto_or_the_first_open_model(peas, router, picked, model):  # noqa: F811
    router.picked = picked
    assert peas.say("你好")[-1] == {"done": True}
    assert used(peas) == model


def test_each_agent_uses_its_own_choice(peas, router):  # noqa: F811
    router.picked = True
    write_choices(peas, {"model": SECOND})
    peas.say("你好")
    assert used(peas) == SECOND
    peas.talk_to("廚師")
    peas.say("你好")
    assert used(peas) == FIRST


def test_a_closed_choice_gets_no_other_model_until_the_student_chooses_again(peas, router):  # noqa: F811
    router.picked = True
    write_choices(peas, {"model": SECOND})
    router.shelves["/v1"] = [FIRST]
    error = peas.error()
    assert error["code"] == "agent" and "這堂課沒有開放" in error["error"] and "再選" in error["error"] and STEP_2 in error["error"]
    assert "fake/chat-2" not in str(error)
    router.picked = False   # 自動 is another model too
    assert STEP_2 in peas.error()["error"] and peas.starts() == []
    router.picked = True
    router.shelves["/v1"].append(SECOND)
    assert peas.say("你好")[-1] == {"done": True} and used(peas) == SECOND


@pytest.mark.parametrize("choice", [{}, {"model": SECOND}])
def test_without_an_open_model_the_student_asks_the_teacher(peas, router, choice):  # noqa: F811
    router.picked, router.shelves["/v1"] = True, []
    write_choices(peas, choice)
    error = peas.error()
    assert "沒有開放" in error["error"] and "老師" in error["error"] and STEP_2 not in error["error"]
    assert peas.starts() == []


# The list can still have 自動 then. And the teacher can change something between the list and the message.
@pytest.mark.parametrize("picked, choice, said", [(False, {}, "老師"), (True, {}, "老師"), (True, {"model": SECOND}, STEP_2)])
def test_a_model_that_the_router_refuses(peas, router, picked, choice, said):  # noqa: F811
    router.picked = picked
    write_choices(peas, choice)
    peas.script(你好=[["error", "refused", 403, "model_not_allowed"]])
    error = peas.error()
    assert said in error["error"] and error["details"]["status"] == 403
    assert len(peas.starts()) == 1   # no other model was tried


@pytest.mark.parametrize("text", ["{", "[]", '{"model": 5}', '{"model": ""}', "<<<<<<< HEAD\n{}"])
def test_a_choice_that_nobody_can_read_is_not_no_choice(peas, router, text):  # noqa: F811
    choices_file(peas).write_text(text, encoding="utf-8")
    error = peas.error()
    assert "captain.peas.json" in error["error"] and "Coding Agent" in error["error"]
    assert peas.starts() == [] and choices_file(peas).read_text(encoding="utf-8") == text
    write_choices(peas, {"something_else": 1})   # no choice, and no mistake
    assert peas.say("你好")[-1] == {"done": True}


# --- when nobody can read the list

BAD_LISTS = [((403, refusal("api_key_not_started")), "課堂還沒開始"), ((429, refusal()), "很多人"), ((500, refusal()), "讀不到"),
             ((200, {"data": [{"name": "x"}]}), "讀不到"), ((200, []), "讀不到")]


@pytest.mark.parametrize("answer, said", BAD_LISTS)
def test_a_message_without_a_list_says_why_and_uses_no_model(peas, router, answer, said):  # noqa: F811
    router.list_answer = answer
    error = peas.error()
    assert said in error["error"] and error["code"] == "agent"
    assert ROUTER_TEXT not in str(error) and LINKED_KEY not in str(error)
    assert peas.starts() == [] and peas.status()["link"] == "ok"
    router.list_answer = None
    assert peas.say("你好")[-1] == {"done": True}


def test_without_a_network_the_student_reads_that(peas, router):  # noqa: F811
    router.stop()
    error = peas.error()
    assert error["code"] == "network" and "連不到 router" in error["error"]


def test_a_key_that_the_list_refuses_sends_the_student_to_step_3(peas, router):  # noqa: F811
    router.dead_keys.add(LINKED_KEY)
    error = peas.error()
    assert error["code"] == "auth" and STEP_3 in error["error"] and ".env" not in error["error"]
    assert peas.status()["link"] == "expired" and peas.starts() == []


def test_the_student_can_stop_while_vcstage_asks_for_the_list(peas, router):  # noqa: F811
    router.may_answer.clear()
    talk = peas.begins("你好")
    until(lambda: router.lists_asked)
    talk.stop()
    assert talk.end() == []
    router.may_answer.set()
    assert peas.say("再來")[-1] == {"done": True}
    assert [start["message"] for start in peas.starts()] == ["再來"]
