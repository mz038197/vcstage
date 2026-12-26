"""The model of a PEAS agent (docs/adr/0014): which one a message uses, and the choice in the window of the agent. The fake
router lists the models of the class session. Only the HTTP entries are used; the scripts of the window run in Node."""

import json
import subprocess
from pathlib import Path

import pytest
import window_project
from clients import nobody_answers
from fake_router import ROUTER_TEXT, refusal, router  # noqa: F401 (router is a fixture)
from fake_router_oauth import LINKED_KEY
from peas_project import peas, until  # noqa: F401 (peas is a fixture)

from shell import ai, peas_choices, server

FIRST, SECOND = "openai@fake-chat-1", "openrouter@fake/chat-2"   # the open models of fake_router.py, in its order
AUTO = {"id": None, "name": "自動"}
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


def test_without_a_network_the_student_reads_that(peas, monkeypatch):  # noqa: F811
    with nobody_answers() as address:
        monkeypatch.setattr(ai, "ROUTER", f"{address}/v1")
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


# --- the window of the agent


@pytest.fixture
def window(peas, tmp_path, monkeypatch):  # noqa: F811
    (tmp_path / "stage").mkdir()
    monkeypatch.setattr(server, "STAGE", tmp_path / "stage")
    for name in ("agents", "peas_agents", "commands", "agent_window"):
        monkeypatch.setattr(server.STATE, name, None)
    port = server.start_agent_window(8790)
    yield window_project.Project(peas.root, port)
    port.stop()


def shown(window, file="captain"):
    plan = window.plan("agent", file)
    assert plan["ok"], plan
    assert plan["agent"]["type"] == "llm"
    return plan["agent"]["model"]


def choose(window, model, file="captain"):
    return window.answer(window.plan("agent", file), "save", changes={"model": {"id": model}})


def test_the_window_has_only_auto_or_the_open_models(peas, window, router):  # noqa: F811
    assert shown(window) == {"chosen": None, "open": [AUTO], "note": None}
    router.picked = True
    found = shown(window)
    assert found == {"chosen": None, "open": [{"id": FIRST, "name": "fake-chat-1"}, {"id": SECOND, "name": "fake/chat-2"}],
                     "note": None}
    assert router.received == [] and peas.programs() == []   # no model was called


def test_two_models_with_the_same_name_are_not_the_same_in_the_window(window, router):  # noqa: F811
    router.picked, router.shelves["/v1"] = True, ["openai@fake-chat", "openrouter@fake-chat", "openai@other"]
    assert [one["name"] for one in shown(window)["open"]] == ["fake-chat（1）", "fake-chat（2）", "other"]


def test_the_choice_of_one_agent_goes_into_its_file_and_counts_at_once(peas, window, router):  # noqa: F811
    router.picked = True
    assert choose(window, SECOND)["ok"]
    assert json.loads(choices_file(peas).read_text(encoding="utf-8")) == {"model": SECOND}
    assert shown(window)["chosen"] == SECOND and shown(window, "cook")["chosen"] is None
    peas.say("你好")
    assert used(peas) == SECOND
    ignored = subprocess.run(["git", "check-ignore", "-q", "agents/captain.peas.json"], cwd=server.STATIC.parent.parent)
    assert ignored.returncode == 1   # it is in git


def test_auto_takes_the_choice_away_and_keeps_the_rest_of_the_file(peas, window, router):  # noqa: F811
    write_choices(peas, {"model": SECOND, "of_a_newer_vcstage": [1]})
    assert choose(window, None)["ok"]
    assert json.loads(choices_file(peas).read_text(encoding="utf-8")) == {"of_a_newer_vcstage": [1]}
    router.picked = True
    peas.say("你好")
    assert used(peas) == FIRST


@pytest.mark.parametrize("changes", [{"model": {"id": "openai@not-open"}}, {"model": {"id": None}}, {"model": FIRST}, {"model": {}},
                                     {"model": {"id": 5}}, {"model": {"id": FIRST}, "other": 1}, {}, [], None])
def test_the_window_saves_only_an_open_model(peas, window, router, changes):  # noqa: F811
    router.picked = True
    result = window.answer(window.plan("agent", "captain"), "save", changes=changes)
    assert (result["ok"], result["code"]) == (False, "wrong_choice") and not choices_file(peas).exists()


@pytest.mark.parametrize("answer, said", BAD_LISTS)
def test_without_a_list_the_window_says_why_and_the_choice_stays(peas, window, router, answer, said):  # noqa: F811
    write_choices(peas, {"model": SECOND})
    router.list_answer = answer
    found = shown(window)
    assert found["open"] == [] and said in found["note"] and "沒有改變" in found["note"]
    assert ROUTER_TEXT not in str(found)
    assert not choose(window, None)["ok"]
    assert json.loads(choices_file(peas).read_text(encoding="utf-8")) == {"model": SECOND}


def test_the_window_opens_without_a_link_and_with_a_dead_key(peas, window, router):  # noqa: F811
    router.dead_keys.add(LINKED_KEY)
    for _again in range(2):   # the second time VCStage knows it already
        found = shown(window)
        assert found["open"] == [] and STEP_3 in found["note"] and "沒有改變" not in found["note"]
    assert len(router.lists_asked) == 1


def test_the_window_says_that_the_teacher_opened_no_model(window, router):  # noqa: F811
    router.picked, router.shelves["/v1"] = True, []
    found = shown(window)
    assert found["open"] == [] and "老師" in found["note"]


def test_a_broken_file_of_choices_stays_as_it_is(peas, window):  # noqa: F811
    plan = window.plan("agent", "captain")
    choices_file(peas).write_text("{", encoding="utf-8")
    assert "captain.peas.json" in shown(window)["note"]
    result = window.answer(plan, "save", changes={"model": {"id": None}})
    assert not result["ok"] and "captain.peas.json" in result["message"]
    assert choices_file(peas).read_text(encoding="utf-8") == "{"


def test_a_choice_that_changed_in_the_meantime_is_not_lost(peas, window, router):  # noqa: F811
    router.picked = True
    plan = window.plan("agent", "captain")
    write_choices(peas, {"model": SECOND})
    result = window.answer(plan, "save", changes={"model": {"id": FIRST}})
    assert not result["ok"] and result["plan"]["agent"]["model"]["chosen"] == SECOND
    assert json.loads(choices_file(peas).read_text(encoding="utf-8")) == {"model": SECOND}
    assert window.answer(result["plan"], "save", changes={"model": {"id": FIRST}})["ok"]   # the student chose
    assert json.loads(choices_file(peas).read_text(encoding="utf-8")) == {"model": FIRST}


def test_a_file_that_nobody_can_write_changes_nothing(peas, window, router, monkeypatch):  # noqa: F811
    router.picked = True
    plan = window.plan("agent", "captain")

    def refuse(*_given):
        raise PermissionError(13, "in use")
    with monkeypatch.context() as during:
        during.setattr(peas_choices, "write_json", refuse)
        result = window.answer(plan, "save", changes={"model": {"id": FIRST}})
    assert (result["ok"], result["code"], result["retry"]) == (False, "not_written", True) and not choices_file(peas).exists()


def test_a_new_agent_with_the_same_file_does_not_get_the_old_choice(peas, window, router):  # noqa: F811
    router.picked = True
    choose(window, SECOND)
    assert window.answer(window.plan("delete", "captain"), "delete")["ok"]
    assert not choices_file(peas).exists()


def test_an_agent_file_that_nobody_can_read_has_no_model(peas, window):  # noqa: F811
    (peas.root / "agents" / "cook.md").write_text("---\n", encoding="utf-8")
    agent = window.plan("agent", "cook")["agent"]
    assert agent["type"] is None and agent["model"] is None
