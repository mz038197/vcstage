"""The one list of step 2 (docs/adr/0013): which agents it has, their order, their lights, and what it says when the
platform does not answer. All tests use the HTTP entries and the fake platform."""

import sys
import threading

import pytest
from clients import another_computer, this_computer
from test_project_agents_list import project  # noqa: F401  (a fixture)
from test_space_agents import add, check, connect, page, space  # noqa: F401  (space: a fixture)
from window_project import folder, platform  # noqa: F401  (fixtures)
from window_project import project as window_project  # noqa: F401

from shell import agent_files, server
from shell.mitac import MitacError

OTHER = agent_files.as_text(agent_files.Settings("飲料師傅", "推薦飲料", "你會泡茶"))
HEALTH = "/agents/88/health"


def names(query="?again=1"):
    return [row["name"] for row in check(query)["agents"]]


def lights(query="?again=1"):
    return {row["name"]: row["agent_state"] for row in check(query)["agents"]}


# --- one list, and its order


def test_all_agents_are_in_one_list_in_the_order_of_their_numbers(space):  # noqa: F811
    space.make()   # agent 104
    for number in (300, 90, 200):
        add(space, number, f"agent_{number}")
    connect(space, 200, name="接上的")
    answer = check()
    assert [(row["name"], row["agent_id"]) for row in answer["agents"]] == \
        [("agent_90", 90), ("點心師傅", 104), ("接上的", 200), ("agent_300", 300)]
    assert (answer["note"], answer["no_answer"], answer["limits"]) == (None, False, [])
    assert [row["in_space"] for row in answer["agents"]] == [True, False, False, True]


def test_what_the_project_needs_and_the_space_does_not_have_comes_first(space):  # noqa: F811
    space.make()
    for number in (80, 88):
        add(space, number, f"agent_{number}")
    connect(space, 88)
    page(space, "接上的88", "海盜店長")   # nobody has this name
    space.settings("drinks", OTHER)       # not made yet
    assert names() == ["飲料師傅", "海盜店長", "agent_80", "接上的88", "點心師傅"]
    del space.platform.agents[88]
    assert names() == ["飲料師傅", "海盜店長", "接上的88", "agent_80", "點心師傅"]


def test_the_state_and_the_pages_do_not_move_a_row(space):  # noqa: F811
    space.make()
    for number in (88, 200):
        add(space, number, f"agent_{number}")
    connect(space, 200)
    before = names()
    space.settings(text=OTHER)                        # changed, not sent
    space.platform.agents[104]["instruction"] = "x"   # and changed on the platform
    del space.platform.apps[1088]                     # it cannot chat now
    (space.root / "stage" / "shop.html").unlink()     # no page uses 200
    assert [row["agent_id"] for row in check("?again=1")["agents"]] == [88, 104, 200] and names() == before
    space.platform.agents[200]["name"] = "somebody_else"
    space.settings(text="broken")
    assert names() == before
    files = this_computer().get("/api/project-agents").json()   # the files alone say the same order
    assert [row["agent_id"] for row in files["agents"]] == [88, 104, 200]


def test_a_number_that_is_another_agent_now_has_two_rows(space):  # noqa: F811
    space.make()
    space.platform.agents[104].update(name="somebody_else", description="別人的")
    add(space, 88)
    assert [(row["name"], row["state"]) for row in check()["agents"]] == \
        [("點心師傅", "other_agent"), ("quiz_teacher", "ready"), ("somebody_else", "ready")]


def test_an_agent_of_an_old_list_has_its_place_too(space):  # noqa: F811
    add(space, 80, "first")
    add(space, 88)
    space.list({"name": "舊名單的", "purpose": "", "app_id": 1088, "app_name": "quiz_teacher_app"})
    assert names() == ["first", "舊名單的"]
    space.platform.failures["GET", "/parent_agent"] = (500, {})   # the list of the Space knows the number
    assert names() == ["first", "舊名單的"] and lights()["舊名單的"] is None


def test_a_half_made_agent_waits_in_its_place(space):  # noqa: F811
    add(space, 80, "first")
    add(space, 90, "drinks_k3f9a2c7", app=False)
    add(space, 95, "last")
    space.settings("drinks", OTHER)
    agent_files.put_work(space.place, {"kind": "make", "file": "drinks", "space_id": 2, "agent_id": 90,
                                       "platform_name": "drinks_k3f9a2c7", "sent": {}})
    assert [(row["name"], row["agent_state"]) for row in check()["agents"]] == \
        [("first", "ok"), ("飲料師傅", "not_ready"), ("last", "ok")]


@pytest.mark.parametrize("parent_status, light, can_chat", [(403, "ok", True), (404, "failed", False)])
def test_an_account_that_sees_only_the_apps_gets_a_list_too(space, parent_status, light, can_chat):  # noqa: F811
    add(space, 88)
    space.platform.apps[1088].pop("parent_agent_id")   # the list alone does not say whether the App has an agent
    space.platform.failures["GET", "/apps/1088/parent_agent"] = (parent_status, {})
    connect(space, 88, agent_id=None)
    add(space, 87)
    space.platform.apps[1087].pop("parent_agent_id")
    space.platform.failures["GET", "/agents"] = (403, {})
    answer = check()
    assert [(row["name"], row["agent_state"], row["can_chat"]) for row in answer["agents"]] == \
        [("quiz_teacher_app", "ok", True), ("接上的88", light, can_chat)]
    assert answer["limits"] == ["你的帳號只看得到可以聊天的 agent。"]


# --- the lights


def test_the_lights_of_all_kinds_of_rows(space):  # noqa: F811
    space.make()
    add(space, 85, "no_app", app=False)
    add(space, 88)
    add(space, 90, "gone")
    connect(space, 90)
    del space.platform.agents[90]
    assert lights() == {"接上的90": "failed", "no_app": "not_ready", "quiz_teacher": "ok", "點心師傅": "ok"}


@pytest.mark.parametrize("path", ["/agents", "/apps"])
def test_without_an_answer_there_is_no_light_and_one_sentence(space, path):  # noqa: F811
    space.make()
    space.settings("drinks", OTHER)
    add(space, 88)
    space.platform.failures["GET", path] = (500, {"detail": "down"})
    answer = check()
    assert ({row["agent_state"] for row in answer["agents"]}, answer["no_answer"]) == ({None}, True)
    assert (answer["note"], answer["details"]["platform_says"]) == ("現在讀不到。", "down")
    space.platform.failures = {}
    assert lights() == {"飲料師傅": "not_ready", "quiz_teacher": "ok", "點心師傅": "ok"}
    space.platform.failures["GET", path] = (500, {})   # the older answer still shows who is there
    answer = check("?again=1")
    assert [row["name"] for row in answer["agents"]] == ["飲料師傅", "quiz_teacher", "點心師傅"]
    assert {row["agent_state"] for row in answer["agents"]} == {None}
    assert answer["note"].startswith("現在讀不到。這是 ") and answer["note"].endswith(" 讀到的。")


def test_only_the_agent_that_cannot_be_read_has_no_light(space):  # noqa: F811
    space.make()
    add(space, 88)
    space.platform.failures["GET", "/agents/104"] = (500, {})
    answer = check()
    assert ({row["name"]: row["agent_state"] for row in answer["agents"]}, answer["no_answer"], answer["note"]) == \
        ({"quiz_teacher": "ok", "點心師傅": None}, False, None)


def test_a_closed_space_is_an_answer(space):  # noqa: F811
    space.settings("drinks", OTHER)
    space.platform.failures = {("GET", "/agents"): (403, {}), ("GET", "/apps"): (403, {})}
    answer = check()
    assert (answer["no_answer"], "你的帳號不能用這個專案的 Space" in answer["note"]) == (False, True)
    assert lights() == {"飲料師傅": "not_ready"}


# --- the health: the list only knows what a window found


def test_60_agents_need_no_health_check(space):  # noqa: F811
    for number in range(200, 260):
        add(space, number, f"agent_{number}", type="sequential" if number == 210 else "llm")
    assert len(names("")) == 60
    assert sorted(space.platform.reads) == ["/api/v1/spaces/2/agents", "/api/v1/spaces/2/apps"]


@pytest.fixture
def opened(window_project, platform):  # noqa: F811
    """A project with an agent and the open 確認視窗, and agent 88 of somewhere else."""
    window_project.make()
    platform.agents[88] = {"id": 88, "name": "quiz_teacher", "type": "llm", "description": "出選擇題"}
    platform.apps[1088] = {"id": 1088, "name": "quiz_teacher_app", "parent_agent_id": 88}
    return window_project


def health(platform, status):  # noqa: F811
    platform.failures["GET", HEALTH] = (status, {"detail": "bad"})


def test_a_bad_health_in_the_window_corrects_the_row_until_it_is_good_again(opened, platform):  # noqa: F811
    name = "quiz_teacher"
    assert lights("")[name] == "ok"
    health(platform, 400)
    assert lights()[name] == "ok"   # the list does not check it
    assert opened.plan("agent", agent_id=88)["agent"]["agent_state"] == "failed"
    platform.reads.clear()
    assert lights("")[name] == "failed" and not any("health" in path for path in platform.reads)
    assert lights()[name] == "failed" and names().index(name) == names("").index(name)
    health(platform, 500)
    opened.plan("agent", agent_id=88)
    assert lights("")[name] == "failed"   # nobody knows it now, so the last answer counts
    del platform.failures["GET", HEALTH]
    assert opened.plan("agent", agent_id=88)["agent"]["agent_state"] == "ok"
    assert lights("")[name] == "ok"


def test_a_provider_that_is_gone_is_red_in_the_list_until_the_student_chooses_another_one(opened, platform):  # noqa: F811
    """Also when the health check of the platform does not see it: the window and the list say the same."""
    platform.agents[88].update(provider_id=9, model_name="old")
    plan = opened.plan("agent", agent_id=88)
    assert (plan["agent"]["agent_state"], lights("")["quiz_teacher"]) == ("failed", "failed")
    assert opened.answer(plan, "save", changes={"model": {"provider_id": 5, "model_name": "model"}})["ok"]
    assert lights("")["quiz_teacher"] == "ok"
    opened.plan("agent", agent_id=88)
    assert lights("")["quiz_teacher"] == "ok"


def test_the_list_knows_a_gone_provider_of_an_agent_of_the_project_without_its_window(opened, platform):  # noqa: F811
    """VCStage reads these agents anyway. The list of the Space does not say the provider of the other ones (Ch.12)."""
    [mine] = [number for number in platform.agents if number > 100]
    platform.agents[mine].update(provider_id=9, model_name="old")
    platform.agents[88].update(provider_id=9, model_name="old")
    platform.reads.clear()
    assert (lights()["海盜店長"], lights("")["quiz_teacher"]) == ("failed", "ok")
    assert not any("health" in path for path in platform.reads)
    assert len([path for path in platform.reads if "/providers" in path]) == 2   # the list, and the one that is not in it
    plan = opened.plan("agent", agent_id=mine)
    assert opened.answer(plan, "save", changes={"model": {"provider_id": None, "model_name": None}})["ok"]
    assert lights("")["海盜店長"] == "ok"


def test_a_list_that_cannot_read_the_providers_has_no_red_light_for_it(opened, platform):  # noqa: F811
    [mine] = [number for number in platform.agents if number > 100]
    platform.agents[mine].update(provider_id=9, model_name="old")
    for answer in ((403, {}), (500, {}), (200, {})):
        platform.failures["GET", "/providers"] = answer
        assert lights()["海盜店長"] == "ok" and check()["note"] is None


@pytest.mark.parametrize("answer", [(403, {}), (429, {}), (500, {}), (200, {}), None])
def test_a_provider_that_the_list_cannot_read_is_not_gone(opened, platform, answer):  # noqa: F811
    [mine] = [number for number in platform.agents if number > 100]
    platform.agents[mine].update(provider_id=9, model_name="old")
    if answer:
        platform.failures["GET", "/providers/9"] = answer
    else:
        platform.lose_request = ("GET", "/providers/9")   # no answer
    assert lights()["海盜店長"] == "ok"
    platform.failures.clear()
    platform.lose_request = None
    assert lights()["海盜店長"] == "failed"   # a 404


def test_the_list_can_be_read_while_a_window_checks_the_health(opened, monkeypatch):  # noqa: F811
    check()   # from now on the list knows the Space
    client, sick, stop = server.STATE.client, [True], threading.Event()
    request = client._request

    def answer(method, path, *args, **more):
        if not path.endswith("/health"):
            return request(method, path, *args, **more)
        if sick:
            raise MitacError("bad", status=400)
    monkeypatch.setattr(client, "_request", answer)
    for number in range(1000, 5000):
        client.agent_is_healthy(2, number)

    def check_health():
        while not stop.is_set():
            for number in range(5000, 5400):
                client.agent_is_healthy(2, number)
            sick.clear() if sick else sick.append(True)
    checks, before = threading.Thread(target=check_health), sys.getswitchinterval()
    sys.setswitchinterval(1e-6)
    checks.start()
    try:
        for _ in range(60):
            assert this_computer().get("/api/project-agents").status_code == 200
    finally:
        stop.set()
        checks.join(30)
        sys.setswitchinterval(before)


def test_another_login_does_not_know_the_health(opened, platform, monkeypatch):  # noqa: F811
    health(platform, 400)
    opened.plan("agent", agent_id=88)
    monkeypatch.setattr(server.STATE, "client", platform.client())
    assert "failed" not in lights().values()


# --- who may see it


def test_another_computer_cannot_see_the_list(space):  # noqa: F811
    add(space, 88)
    for path in ("", "/check"):
        answer = another_computer().get("/api/project-agents" + path)
        assert (answer.status_code, answer.json()["code"]) == (403, "not_this_computer")
        assert "quiz_teacher" not in answer.text
    assert this_computer().get("/api/project-agents/check").status_code == 200


# --- the hint of a page


@pytest.mark.parametrize("name, needed", [("點心師傅", {"file": "snack", "name": "點心師傅"}), ("海盜店長", {"file": None, "name": "海盜店長"}), (None, None)])
def test_the_hint_says_which_row_the_page_needs_and_moves_nothing(space, monkeypatch, name, needed):  # noqa: F811
    space.make()
    page(space, "點心師傅", "海盜店長")
    space.platform.failures["GET", "/apps"] = (500, {})
    monkeypatch.setattr(server, "PAGE_HINT", server.page_hint.PageHint())
    before = names()
    server.PAGE_HINT.show(server.page_hint.Need(name, app_id=90 if needed and needed["file"] else None, state="gone" if needed and needed["file"] else None,
                                                unnamed=name is None))
    answer = check()
    assert answer["needed"]["agent"] == needed and [row["name"] for row in answer["agents"]] == before
