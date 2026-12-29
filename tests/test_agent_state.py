"""The Agent 狀態 of each detailed state (VC-503, the table of the lights). The rows of step 2 have it, and the window of an
agent (test_agent_details.py) uses the same rules."""

import pytest
from test_project_agents_list import FILE_STATES, PLATFORM_STATES, listed, only, project  # noqa: F401  (a fixture)
from test_space_agents import add, page

from shell import agent_state
from shell.project_agents_list import CONNECTED_STATES, MADE_STATES

GREEN, RED, GRAY = "ok", "failed", "not_ready"
OTHER = "---\n名字：海盜\n用途：聊天\n---\n你是海盜。\n"
MADE = {
    "latest": GREEN, "changed": GREEN, "platform_changed": GREEN, "half_updated": GREEN, "tools_waiting": GREEN, "not_listed": GREEN,
    "record_broken": RED, "file_gone": RED, "broken": RED, "no_access": RED, "gone": RED, "other_agent": RED, "app_gone": RED,
    "no_parent": RED,
    "not_sent": GRAY, "other_space": GRAY, "half": GRAY, "half_deleted": GRAY,
}
CONNECTED = {
    "ready": GREEN, "no_parent": RED, "no_access": RED, "gone": RED, "other_agent": RED,
    "not_connected": GRAY, "not_chosen": GRAY, "not_ready": GRAY, "half_deleted": GRAY, "unknown": None,
}


@pytest.mark.parametrize("state, light", [*MADE.items(), *CONNECTED.items()])
def test_the_light_of_each_detailed_state(state, light):
    assert agent_state.of(state) == light


def test_no_detailed_state_is_without_a_rule():
    assert (MADE.keys(), CONNECTED.keys()) == (MADE_STATES.keys(), CONNECTED_STATES.keys())


@pytest.mark.parametrize("state", [*MADE, *CONNECTED])
def test_without_an_answer_of_the_platform_there_is_no_light(state):
    assert agent_state.of(state, answered=False) is None


def test_an_agent_that_is_not_healthy_is_red():
    for state in ("latest", "changed", "ready", "not_ready"):
        assert agent_state.of(state, healthy=False) == RED
    assert agent_state.of("latest", answered=False, healthy=False) is None


# --- the rows of the list


@pytest.mark.parametrize("state, change", [*FILE_STATES.items(), *PLATFORM_STATES.items()])
def test_a_row_has_its_light_when_the_platform_answered(project, state, change):  # noqa: F811
    project.make()
    change(project if state in FILE_STATES else project.platform)
    if state == "app_gone":
        project.platform.failures["sessions"] = (404, {})
    assert (only(check=True)["state"], only(check=True)["agent_state"]) == (state, MADE[state])
    assert only()["agent_state"] is None   # the files alone do not know it


def test_no_answer_puts_all_lights_out(project):  # noqa: F811
    project.make()
    project.settings("other", OTHER)   # not sent yet
    assert {row["agent_state"] for row in listed(check=True)["agents"]} == {GREEN, GRAY}
    project.platform.failures["GET", "/apps"] = (500, {})
    assert {row["agent_state"] for row in listed(check=True)["agents"]} == {None}


@pytest.mark.parametrize("status, light", [(500, None), (429, None), (403, GREEN)])   # 403: it can chat
def test_only_the_agent_that_cannot_be_read_has_no_light(project, status, light):  # noqa: F811
    project.make()
    project.settings("other", OTHER)
    project.platform.failures["GET", "/agents/104"] = (status, {})
    assert {row["file"]: row["agent_state"] for row in listed(check=True)["agents"]} == {"snack": light, "other": GRAY}


def test_the_agent_of_an_old_list_that_cannot_be_read_has_no_light(project):  # noqa: F811
    project.list({"name": "出題老師", "purpose": "", "app_id": 81, "app_name": "quiz_teacher"})
    page(project, "出題老師")
    project.platform.failures["GET", "/parent_agent"] = (500, {})
    assert (only(check=True)["state"], only(check=True)["agent_state"]) == ("ready", None)
    project.platform.failures = {}
    project.platform.agents[88] = {"id": 88, "name": "quiz_teacher", "type": "llm"}
    project.platform.apps[81]["parent_agent_id"] = 88
    assert only(check=True)["agent_state"] == GREEN


def test_the_other_agents_of_the_space_have_a_light(project):  # noqa: F811
    project.list()
    add(project, 88)
    add(project, 85, app=False)
    lights = {row["agent_id"]: row["agent_state"] for row in listed(check=True)["agents"]}
    assert (lights[88], lights[85]) == (GREEN, GRAY)
    project.platform.failures["GET", "/agents"] = (500, {})   # the rows of the last answer stay
    old = listed(check=True)
    assert old["no_answer"] and {row["agent_state"] for row in old["agents"]} == {None}
