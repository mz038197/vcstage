"""The provider and the model in the window of an agent (VC-508), through the port of the 確認視窗 and with the fake platform.
Each provider there has a fake key. test_agent_ticks.py has the rules of 儲存 that all settings share."""

import copy
import json
import logging
import traceback

import pytest
import requests
from fake_platform import PROVIDER_KEY, PROVIDER_URL, provider
from test_agent_ticks import filters, light_of_88, look, puts, save as save_ticks, teacher  # noqa: F401  (a fixture)
from test_connect_agent import add, space  # noqa: F401  (a fixture)
from window_project import folder, platform, project  # noqa: F401  (fixtures)

from shell import server
from shell.mitac import MitacError

DEFAULT = {"provider_id": None, "model_name": None}
QWEN = {"provider_id": 6, "model_name": "qwen"}


def model_of(plan):
    return plan["agent"]["model"]


def save(project, plan, model, **more):  # noqa: F811
    return project.answer(plan, "save", changes={"model": model, **more})


def now(platform, number=88):  # noqa: F811
    agent = platform.agents[number]
    return agent.get("provider_id"), agent.get("model_name")


def model_reads(platform):  # noqa: F811
    return [path.rsplit("/", 1)[1] for path in platform.reads if "/providers/" in path]


# --- what the window shows


def test_the_window_has_the_providers_and_the_models_of_only_its_own(teacher, platform):  # noqa: F811
    model = model_of(look(teacher))
    assert (model["provider_id"], model["model_name"], model["models"]) == (5, "model", ["model", "model-mini"])
    assert model["providers"] == [{"id": 5, "name": "學校的模型"}, {"id": 6, "name": "教室的模型"}]
    assert (model["standard"], model["note"]) == ({"can": True, "text": "現在是：學校的模型，model"}, None)
    assert model_reads(platform) == ["5"]


def test_an_agent_with_the_default_reads_no_models(teacher, platform):  # noqa: F811
    plan = look(teacher, agent_id=86)
    model = model_of(plan)
    assert (model["provider_id"], model["model_name"], model["models"]) == (None, None, None)
    assert model_reads(platform) == [] and plan["agent"]["fix"] is None


def test_the_models_of_another_provider_come_when_the_student_chooses_it(teacher, platform):  # noqa: F811
    look(teacher)
    assert teacher.ask_window("window/models", provider_id=6) == {"ok": True, "models": ["qwen", "gemma"], "details": None}


@pytest.mark.parametrize("answer", [(500, {}), (403, {}), (404, {}), (200, {}), (200, []), (200, {"id": 6, "name": "x", "available_models": None}),
                                    (200, {"id": 6, "name": "x", "type": "ollama", "available_models": []})])
def test_models_that_nobody_can_read_are_none(teacher, platform, answer):  # noqa: F811
    platform.failures["GET", "/providers/6"] = answer
    result = teacher.ask_window("window/models", provider_id=6)
    assert (result["ok"], result["models"]) == (True, None)
    assert save(teacher, look(teacher), {"provider_id": 6, "model_name": " typed:7b "})["ok"]   # the name that the student typed
    assert now(platform) == (6, "typed:7b")


@pytest.mark.parametrize("answer", [(403, {"detail": "Admin required"}), (500, {}), (200, {"providers": "x"})])
def test_without_the_providers_the_tools_can_still_be_saved(teacher, platform, answer):  # noqa: F811
    platform.failures["GET", "/providers"] = answer
    plan = look(teacher)
    model = model_of(plan)
    assert model["providers"] is None and "現在讀不到" in model["note"]
    assert (plan["agent"]["agent_state"], plan["agent"]["fix"], model_reads(platform)) == ("ok", None, [])
    assert save_ticks(teacher, plan, _3=["send_email"])["ok"] and filters(platform)[3] == ["send_email"]
    assert now(platform) == (5, "model")


@pytest.mark.parametrize("empty", [{}, {"default_llm_provider_id": None, "default_llm_model_name": None}, {"default_llm_provider_id": 5}])
def test_a_space_without_a_default_says_that_nobody_can_choose_it(teacher, platform, empty):  # noqa: F811
    platform.space = {"id": 2, "name": "Space", **empty}
    plan = look(teacher)
    assert model_of(plan)["standard"]["can"] is False and "沒有預設模型" in model_of(plan)["standard"]["text"]
    result = save(teacher, plan, DEFAULT)
    assert (result["ok"], result["code"], platform.sent) == (False, "no_default", []) and "什麼都沒有變" in result["message"]
    assert save(teacher, plan, QWEN)["ok"]


def test_a_default_that_nobody_can_read_does_not_close_the_window(teacher, platform):  # noqa: F811
    platform.failures["GET", "/spaces/2"] = (500, {})
    assert model_of(look(teacher))["standard"] == {"can": True, "text": "現在讀不到預設是哪一個。"}


def test_an_agent_of_other_agents_has_no_model_to_set(teacher, platform):  # noqa: F811
    add(platform, 90, "tour")
    platform.agents[90].update(type="sequential", sub_agent=[88])
    plan = look(teacher, agent_id=90)
    assert model_of(plan) is None
    assert save(teacher, plan, QWEN)["code"] == "wrong_choice" and not platform.sent


def test_an_agent_whose_making_stopped_half_way_waits_for_its_end(teacher, platform):  # noqa: F811
    platform.failures["POST", "/apps"] = (500, {})
    assert not teacher.make()["ok"]
    platform.failures.clear()
    plan = look(teacher, agent_id=next(number for number in platform.agents if number > 100))
    assert model_of(plan)["providers"] is None and "還沒有建立完" in model_of(plan)["note"]


# --- 儲存


def test_only_the_model_is_sent_and_everything_else_stays(teacher, platform):  # noqa: F811
    before = copy.deepcopy(platform.agents[88])
    files = teacher.files()
    assert save(teacher, look(teacher), QWEN)["notes"] == []
    assert puts(platform) == [QWEN]
    assert platform.agents[88] == {**before, **QWEN} and teacher.files() == files


def test_only_the_tools_are_sent_when_only_they_changed(teacher, platform):  # noqa: F811
    assert save_ticks(teacher, look(teacher), _3=["send_email"])["ok"]
    assert [list(body) for body in puts(platform)] == [["tools"]]


def test_both_go_out_in_one_put(teacher, platform):  # noqa: F811
    assert save(teacher, look(teacher), QWEN, tools={"3": ["send_email"]})["ok"]
    [body] = puts(platform)
    assert set(body) == {"tools", "provider_id", "model_name"}
    assert now(platform) == (6, "qwen") and filters(platform)[3] == ["send_email"]


def test_the_default_sends_two_nulls(teacher, platform):  # noqa: F811
    assert save(teacher, look(teacher), DEFAULT)["ok"]
    assert puts(platform) == [DEFAULT] and now(platform) == (None, None)
    assert model_of(look(teacher))["provider_id"] is None


def test_a_platform_that_refuses_the_nulls_changes_nothing(teacher, platform):  # noqa: F811
    before, plan = copy.deepcopy(platform.agents[88]), look(teacher)
    platform.failures["PUT", "/agents/88"] = (422, {"detail": "provider_id must be an integer"})
    result = save(teacher, plan, DEFAULT)
    assert result["code"] == "refused" and "什麼都沒有變" in result["message"] and platform.agents[88] == before


def test_a_platform_that_ignores_the_nulls_says_so(teacher, platform):  # noqa: F811
    platform.store = lambda body: {key: value for key, value in body.items() if value is not None}
    plan = look(teacher)
    assert save(teacher, plan, DEFAULT)["code"] == "not_applied"
    result = save(teacher, plan, DEFAULT, tools={"3": ["send_email"]})
    assert result["ok"] and "模型" in result["notes"][0]   # the tools are there, the model is not


@pytest.mark.parametrize("model", [None, {}, [], "qwen", {"provider_id": 6}, {"model_name": "qwen"}, {"provider_id": 6, "model_name": None},
                                   {"provider_id": 6, "model_name": "  "}, {"provider_id": None, "model_name": "qwen"},
                                   {"provider_id": "6", "model_name": "qwen"}, {"provider_id": True, "model_name": "qwen"},
                                   {"provider_id": 6, "model_name": 3}, {**QWEN, "api_key": "x"}, {**QWEN, "base_url": "http://x"}])
def test_a_model_that_is_not_complete_or_has_more_sends_nothing(teacher, platform, model):  # noqa: F811
    assert save(teacher, look(teacher), model)["code"] == "wrong_choice" and not platform.sent


def test_tools_that_vcstage_does_not_understand_do_not_stop_the_model(teacher, platform):  # noqa: F811
    platform.agents[88]["tools"] = {"mcps": {"3": []}}
    plan = look(teacher)
    assert save_ticks(teacher, plan, _3=["send_email"])["code"] == "wrong_choice" and not platform.sent
    assert save(teacher, plan, QWEN)["ok"] and platform.agents[88]["tools"] == {"mcps": {"3": []}}


def test_a_model_that_somebody_changed_asks_first_and_then_stays(teacher, platform):  # noqa: F811
    plan = look(teacher)
    platform.agents[88].update(QWEN)
    result = save_ticks(teacher, plan, _3=["send_email"])
    assert (result["code"], platform.sent, model_of(result["plan"])["model_name"]) == ("platform_moved", [], "qwen")
    assert save_ticks(teacher, result["plan"], _3=["send_email"])["ok"]   # 用我改的
    assert now(platform) == (6, "qwen") and filters(platform)[3] == ["send_email"]
    assert [list(body) for body in puts(platform)] == [["tools"]]


@pytest.mark.parametrize("mine", [{"model": QWEN}, {"model": QWEN, "tools": {"3": ["send_email"]}}])
def test_a_model_that_somebody_changed_shows_both_versions(teacher, platform, mine):  # noqa: F811
    plan = look(teacher)
    platform.agents[88].update(model_name="model-mini")
    result = teacher.answer(plan, "save", changes=mine)
    assert (result["code"], platform.sent, model_of(result["plan"])["model_name"]) == ("platform_moved", [], "model-mini")
    assert teacher.answer(result["plan"], "save", changes=mine)["ok"]


def test_an_agent_that_cannot_chat_after_it_gets_its_old_tools_and_model_back(teacher, platform):  # noqa: F811
    before = copy.deepcopy(platform.agents[88])
    platform.refuse = lambda _method, path, _body: (400, {"agent_id": 88}) if path.endswith("/health") and now(platform) == (6, "qwen") else None
    result = save(teacher, look(teacher), QWEN, tools={"3": ["send_email"]})
    assert result["code"] == "put_back" and platform.agents[88] == before and len(puts(platform)) == 2


def test_an_agent_with_the_default_gets_the_default_back(teacher, platform):  # noqa: F811
    platform.refuse = lambda _method, path, _body: (400, {}) if path.endswith("/health") and now(platform, 86)[0] else None
    assert save(teacher, look(teacher, agent_id=86), QWEN)["code"] == "put_back"
    assert puts(platform) == [QWEN, DEFAULT] and now(platform, 86) == (None, None)


# --- the provider or the model is gone


@pytest.mark.parametrize("healthy", [True, False])
@pytest.mark.parametrize("what, change, button", [
    ("provider", {"provider_id": 9, "model_name": "old"}, "選別的 provider"), ("model", {"model_name": "old"}, "選別的模型")])
def test_something_that_is_gone_is_red_until_the_student_chooses_another_one(teacher, platform, what, change, button, healthy):  # noqa: F811
    platform.agents[88].update(change)
    platform.refuse = lambda _method, path, _body: (400, {}) if path.endswith("/88/health") and now(platform)[1] == "old" and not healthy else None
    plan = look(teacher)
    agent = plan["agent"]
    assert (agent["agent_state"], agent["fix"]) == ("failed", {"what": what, "text": button})
    assert "不能聊天" in agent["unhealthy"] and "Agent Builder" not in agent["unhealthy"]
    assert save(teacher, plan, QWEN)["notes"] == []
    after = look(teacher)["agent"]
    assert (after["agent_state"], after["fix"], after["unhealthy"]) == ("ok", None, None)


def test_a_list_that_does_not_have_the_provider_is_not_enough(teacher, platform):  # noqa: F811
    """The platform can give only a part of a list. It still has the provider, so nothing is gone."""
    platform.failures["GET", "/providers"] = (200, {"providers": [{"id": 6, "name": "教室的模型", "type": "ollama"}]})
    plan = look(teacher)
    assert plan["agent"]["agent_state"] == "ok" and {"id": 5, "name": "學校的模型"} in model_of(plan)["providers"]


@pytest.mark.parametrize("answer", [(403, {}), (429, {}), (500, {}), (200, {}), None])
def test_only_a_404_says_that_the_provider_is_gone(teacher, platform, answer):  # noqa: F811
    platform.agents[88].update(provider_id=9, model_name="old")
    if answer:
        platform.failures["GET", "/providers/9"] = answer
    else:
        platform.lose_request = ("GET", "/providers/9")   # no answer
    plan = look(teacher)
    assert (plan["agent"]["agent_state"], plan["agent"]["fix"], plan["agent"]["unhealthy"]) == ("ok", None, None)
    assert {"id": 9, "name": "編號 9"} in model_of(plan)["providers"] and model_of(plan)["models"] is None
    assert light_of_88() == "ok"
    platform.failures.clear()
    platform.lose_request = None
    assert look(teacher)["agent"]["fix"]["what"] == "provider" and light_of_88() == "failed"


def test_models_that_nobody_can_read_are_not_gone(teacher, platform):  # noqa: F811
    platform.providers[5]["available_models"] = []
    plan = look(teacher)
    assert (plan["agent"]["agent_state"], model_of(plan)["models"]) == ("ok", None)


# --- the key of the provider


LEAKS = {
    "the usual answer": None,
    "an error": (500, {"detail": f"provider with {PROVIDER_KEY} at {PROVIDER_URL} failed", "error_type": PROVIDER_KEY}),
    "no right": (403, {"detail": PROVIDER_KEY, "error": PROVIDER_KEY}),
    "a wrong value": (422, {"detail": [{"loc": ["body", PROVIDER_KEY], "msg": PROVIDER_KEY, "type": PROVIDER_KEY}]}),
    "too many": (429, {"detail": PROVIDER_KEY}),
    "a list": (200, [provider("x", ["a"])]),
    "no number": (200, {**provider("x", ["a"]), "detail": PROVIDER_KEY, "error_type": PROVIDER_KEY}),
    "a wrong name": (200, {"id": 5, **provider("x", ["a"]), "name": {"api_key": PROVIDER_KEY}}),
    "wrong models": (200, {"id": 5, **provider("x", [{"api_key": PROVIDER_KEY}, 7, "model"])}),
    "models that are a text": (200, {"id": 5, **provider("x", PROVIDER_KEY)}),
    "only a text": (200, PROVIDER_KEY),
}
LEAKS_OF_THE_LIST = {**LEAKS, "a key in the list": (200, {"providers": [{"id": 5, **provider("學校的模型", ["model"])}]}),
                     "a broken list": (200, {"providers": [{"api_key": PROVIDER_KEY}], "detail": PROVIDER_KEY})}


def no_key_in(*texts):
    return not any(secret in text for text in texts for secret in (PROVIDER_KEY, "models.school.example"))


@pytest.mark.parametrize("where, answer", [
    *[pytest.param("/providers/5", answer, id=f"one provider: {name}") for name, answer in LEAKS.items()],
    *[pytest.param("/providers", answer, id=f"the list: {name}") for name, answer in LEAKS_OF_THE_LIST.items()]])
def test_the_key_never_leaves_the_client(teacher, platform, caplog, capfd, where, answer):  # noqa: F811
    caplog.set_level(logging.DEBUG)
    if answer:
        platform.failures["GET", where] = answer
    plan = look(teacher)
    said = [plan, teacher.ask_window("window/models", provider_id=5), save(teacher, plan, {"provider_id": 5, "model_name": "model-mini"}),
            save(teacher, plan, QWEN), look(teacher)]   # the fourth one is a conflict, with the next plan
    assert said[2]["ok"] and said[3]["code"] == "platform_moved"
    work = requests.get(teacher.window.url + "window/work", headers={"Sec-Fetch-Site": "same-origin"}, timeout=10).text
    kept = repr([vars(server.STATE.agents), vars(server.STATE.client)])   # the plans and the last result
    out = capfd.readouterr()
    assert no_key_in(json.dumps(said, ensure_ascii=False), work, kept, caplog.text, out.out, out.err)
    assert no_key_in(*(data.decode("utf-8", "replace") for data in teacher.files().values()))


@pytest.mark.parametrize("method, args, path", [("read_provider", (2, 5), "/providers/5"), ("list_providers", (2,), "/providers")])
@pytest.mark.parametrize("answer", [answer for answer in LEAKS.values() if answer], ids=[name for name, answer in LEAKS.items() if answer])
def test_an_error_about_a_provider_has_only_the_step_and_the_status(platform, method, args, path, answer):  # noqa: F811
    platform.failures["GET", path] = answer
    try:
        assert no_key_in(repr(getattr(platform.client(), method)(*args)))
    except MitacError as error:
        assert error.details == {"step": "讀 provider", "status": answer[0], "error_type": None, "platform_says": ""}
        assert no_key_in("".join(traceback.format_exception(error)), repr(vars(error)))


@pytest.mark.parametrize("says", [f"api_key={PROVIDER_KEY}", {"provider": {"api_key": PROVIDER_KEY, "id": 5}}, f"Incorrect API key provided: {PROVIDER_KEY}",
                                  [{"loc": ["body", "provider_id"], "msg": "wrong", "input": {"api_key": PROVIDER_KEY}, "type": "x"}]])
def test_the_other_calls_hide_a_key_in_their_details(teacher, platform, says):  # noqa: F811
    plan = look(teacher)
    for call in (("GET", "/agents/88"), ("GET", "/agents/88/health"), ("GET", "/spaces/2"), ("GET", "/mcp_servers"), ("PUT", "/agents/88")):
        platform.failures = {call: (500, {"detail": says})}
        said = [teacher.plan("agent", agent_id=88), save(teacher, plan, QWEN), save(teacher, plan, DEFAULT)]
        assert PROVIDER_KEY not in json.dumps(said, ensure_ascii=False), call
