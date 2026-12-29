"""刪除 an agent that this project did not make (VC-776, docs/design/make-agent.md, section 9), through the port of the window
and the list. test_delete_agent.py has the agents of the project, and each single check of section 9.1."""

import json

import pytest
from test_connect_agent import NAME, add, entry, pages, space, write_list  # noqa: F401  (a fixture)
from window_project import folder, listed, platform, project  # noqa: F401  (fixtures)

from shell import agent_files, server

AGENT, APP = 88, 1088


@pytest.fixture(autouse=True)
def no_wait(monkeypatch):
    monkeypatch.setattr("shell.agent_delete.LOOK_AGAIN_SECONDS", 0)


def ask(project, number=AGENT, **more):  # noqa: F811
    return project.plan("delete", agent_id=number, **more)


def press(project, plan=None):  # noqa: F811
    return project.answer(plan or ask(project), "delete")


def window(project, **asked):  # noqa: F811
    plan = project.plan("agent", **(asked or {"agent_id": AGENT}))
    assert plan["ok"], plan
    return plan["agent"]


def rows(number=AGENT):
    return [one for one in listed(check=True)["agents"] if one["agent_id"] == number]


def works():
    return agent_files.all_work(server.this_place())


def is_whole(platform):  # noqa: F811
    return AGENT in platform.agents and platform.apps[APP]["parent_agent_id"] == AGENT and works() == []


def fails(platform, method, path, status):  # noqa: F811
    platform.failures[method, path] = (status, {"detail": "no"})


def sent(platform):  # noqa: F811
    return [(method, path.removeprefix("/api/v1/spaces/2")) for method, path, _body in platform.sent]


def test_the_window_of_an_agent_from_somewhere_else_has_the_button(space):  # noqa: F811
    agent = window(space)
    assert agent["mine"] == [{"text": "刪除", "ask": {"do": "delete", "agent_id": AGENT}}]
    assert "刪除" in agent["about"]


def test_an_agent_that_nobody_can_read_has_no_button(space, platform):  # noqa: F811
    fails(platform, "GET", f"/agents/{AGENT}", 403)
    assert window(space)["mine"] == []


def test_the_student_deletes_an_agent_that_the_project_does_not_use(space, platform):  # noqa: F811
    files = space.files()
    plan = ask(space)
    assert (plan["window"], plan["elsewhere"], plan["name"], plan["platform_name"], plan["agent_id"], plan["gone"], plan["file"]) == \
        ("delete", True, "quiz_teacher", "quiz_teacher", AGENT, False, None)
    assert plan["number"] is None and platform.sent == [] and space.files() == files
    result = press(space, plan)
    assert (result["ok"], result["kind"], result["agent_id"], result["file"]) == (True, "delete", AGENT, None), result
    assert sent(platform) == [("POST", f"/apps/{APP}/detach_agents"), ("DELETE", f"/agents/{AGENT}")]
    assert AGENT not in platform.agents and 86 in platform.agents
    assert APP in platform.apps and "quiz_teacher_app" in result["notes"][0]   # nobody knows that VCStage made it
    assert works() == [] and rows() == [] and result["listed"] is False


def test_a_connected_agent_also_leaves_the_list_of_the_project(space, platform):  # noqa: F811
    write_list(space, entry(), entry(86, "說書人"), default=NAME)
    assert window(space, name=NAME)["mine"][0]["ask"] == {"do": "delete", "agent_id": AGENT}
    plan = ask(space)
    assert (plan["name"], plan["pages"], plan["elsewhere"]) == (NAME, ["quiz.html"], True)
    result = press(space, plan)
    assert result["ok"] and result["listed"] is True
    assert space.names() == {"space_id": 2, "default": "", "agents": [entry(86, "說書人")]}


def test_an_agent_that_cannot_chat_is_deleted_too(space, platform):  # noqa: F811
    result = press(space, ask(space, 85))
    assert result["ok"] and result["notes"] == [] and 85 not in platform.agents
    assert sent(platform) == [("DELETE", "/agents/85")]


def test_the_number_of_an_agent_of_this_project_opens_its_own_window(project, platform):  # noqa: F811
    made = project.make()
    plan = ask(project, made["agent_id"])
    assert (plan["window"], plan["file"], plan["elsewhere"]) == ("delete", made["file"], False)


# --- it stays


@pytest.mark.parametrize("change, code, word", [
    (lambda platform: platform.agents[86].update(sub_agent=[AGENT]), "used_by_others", "story_teller"),
    (lambda platform: platform.apps.update({7: {"id": 7, "name": "group_app", "parent_agent_id": AGENT}}), "used_by_others", ""),
    (lambda platform: platform.apps[APP].update(agents=[AGENT, 86]), "app_has_others", ""),
    (lambda platform: fails(platform, "GET", f"/agents/{AGENT}", 403), "cannot_check", ""),
    (lambda platform: platform.agents.pop(AGENT), "no_such_agent", ""),
], ids=["an agent uses it", "another App has it", "its App has another agent", "nobody can read it", "it is gone"])
def test_what_uses_it_or_nobody_knows_stops_it(space, platform, change, code, word):  # noqa: F811
    plan = ask(space)
    change(platform)
    for action in (lambda: press(space, plan), lambda: ask(space)):
        result = action()
        assert (result["ok"], result["code"]) == (False, code), result
        assert word in result["message"] and platform.sent == [] and works() == []


def test_it_is_not_deleted_while_it_answers(space, platform, monkeypatch):  # noqa: F811
    plan = ask(space)
    monkeypatch.setattr(server.STATE.agents, "_is_answering", lambda space, apps: APP in apps)
    assert press(space, plan)["code"] == ask(space)["code"] == "chat_running" and is_whole(platform)


def test_another_agent_with_the_number_needs_a_new_look(space, platform):  # noqa: F811
    plan = ask(space)
    platform.agents[AGENT]["name"] = "somebody_else"
    assert press(space, plan)["code"] == "plan_old" and platform.sent == []


@pytest.mark.parametrize("method, path", [("POST", "/detach_agents"), ("DELETE", f"/agents/{AGENT}")])
def test_when_the_platform_refuses_the_student_reads_why_and_it_still_works(space, platform, method, path):  # noqa: F811
    fails(platform, method, path, 403)
    result = press(space)
    assert (result["code"], result["message"]) == ("no_right", "你的帳號不能刪這個 agent，所以沒有刪除。請告訴老師。")
    assert is_whole(platform)


# --- a delete that stopped in the middle


def half(space, platform):  # noqa: F811
    fails(platform, "DELETE", f"/agents/{AGENT}", 500)
    fails(platform, "POST", "/attach_agent", 500)
    assert press(space)["code"] == "half_deleted"
    platform.failures.clear()


@pytest.mark.parametrize("is_listed", [True, False])
def test_the_student_can_put_it_back(space, platform, is_listed):  # noqa: F811
    if is_listed:
        write_list(space, entry())
    half(space, platform)
    [row] = rows()
    assert (row["state"], row["can_chat"], row["in_space"]) == ("half_deleted", False, not is_listed)
    agent = window(space)
    assert agent["mine"] == []
    go_on, back = agent["next"]["buttons"]
    assert (go_on["text"], back["text"]) == ("繼續刪除", "接回去")
    plan = space.plan(back["ask"].pop("do"), **back["ask"])
    assert (plan["window"], plan["name"]) == ("put_back", NAME if is_listed else "quiz_teacher")
    assert space.answer(plan, "put_back")["ok"] and is_whole(platform)
    assert [one["state"] for one in rows()] == ["ready"]


def test_the_student_can_go_on(space, platform):  # noqa: F811
    half(space, platform)
    plan = ask(space)
    assert (plan["goes_on"], plan["gone"]) == (True, False)
    assert press(space, plan)["ok"] and AGENT not in platform.agents and works() == [] and rows() == []


def test_it_goes_on_after_the_agent_is_gone_already(space, platform):  # noqa: F811
    def stop_after_the_delete(method, path, _body):
        if method == "DELETE":
            fails(platform, "GET", f"/apps/{APP}", 500)
    plan = ask(space)
    platform.refuse = stop_after_the_delete
    result = press(space, plan)
    assert not result["ok"] and "已經刪掉了" in result["message"] and AGENT not in platform.agents
    platform.refuse = lambda *_: None
    platform.failures.clear()
    [row] = rows()
    assert (row["state"], [button["text"] for button in row["buttons"]]) == ("half_deleted", ["繼續刪除"])
    for asked in ({}, {"want": "put_back"}):   # there is nothing to put back
        assert (ask(space, **asked)["window"], ask(space, **asked)["gone"]) == ("delete", True)
    assert press(space)["ok"] and works() == [] and rows() == []


def test_a_half_deleted_agent_takes_no_page_of_another_name(space, platform):  # noqa: F811
    pages(space, "quiz_teacher")
    half(space, platform)
    states = {one["state"]: one for one in listed(check=True)["agents"] if one["name"] == "quiz_teacher"}
    assert states["not_connected"]["pages"] and states["half_deleted"]["pages"] == []


def test_an_interrupted_preparing_takes_its_own_app_along(space, platform):  # noqa: F811
    """準備好 made the App, so VCStage knows that it may delete it."""
    fails(platform, "POST", "/attach_agent", 500)
    plan = space.plan("connect", agent_id=85)
    assert not space.answer(plan, "ready")["ok"]
    platform.failures.clear()
    before = set(platform.apps)
    assert press(space, ask(space, 85))["ok"]
    assert 85 not in platform.agents and len(before - set(platform.apps)) == 1 and works() == []


def test_the_list_file_stays_as_it_is_when_the_agent_is_not_in_it(space, platform):  # noqa: F811
    path = space.root / "agents.json"
    path.write_text(json.dumps(space.names(), indent=7), encoding="utf-8")
    before = path.read_bytes()
    assert press(space)["ok"] and path.read_bytes() == before
