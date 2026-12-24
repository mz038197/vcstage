"""The agents of the Space that this project does not have: their rows in the list of step 2, how often VCStage asks the
platform, and 和它聊 (docs/adr/0013). test_one_agent_list.py tests the order and the lights."""

import json

import pytest
from clients import another_computer, this_computer
from test_project_agents_list import project  # noqa: F401  (a fixture)

from shell import agent_files, mitac, my_tools_elsewhere, server, space_agents

AGENTS, APPS = "/api/v1/spaces/2/agents", "/api/v1/spaces/2/apps"
MY_TOOLS = {"mcps": [{"mcp_id": 3, "tool_filter": ["list_my_tools", "use_my_tool"]}]}


@pytest.fixture
def space(project):  # noqa: F811
    """A project with an empty 名單, on a platform with no agent."""
    project.list()
    project.platform.apps.clear()
    return project


def add(project, number, name="quiz_teacher", app=True, **more):  # noqa: F811
    """An agent of somewhere else. Its App has the number + 1000."""
    project.platform.agents[number] = {"id": number, "name": name, "type": "llm", "description": "出選擇題", **more}
    if app:
        project.platform.apps[number + 1000] = {"id": number + 1000, "name": f"{name}_app", "parent_agent_id": number}


def check(query=""):
    answer = this_computer().get("/api/project-agents/check" + query)
    assert answer.status_code == 200, answer.text
    return answer.json()


def rows(query=""):
    """Only the agents that the project has no name for."""
    return [row for row in check(query)["agents"] if row["in_space"]]


def only():
    [row] = rows()
    return row


def connect(project, *numbers, **more):  # noqa: F811
    """Agents of somewhere else in the 名單 of the project."""
    project.list(*[{"name": f"接上的{number}", "purpose": "", "app_id": number + 1000, "app_name": "x",
                    "agent_id": number, "agent_name": project.platform.agents[number]["name"], **more}
                   for number in numbers])
    page(project, *[more.get("name", f"接上的{number}") for number in numbers])


def page(project, *names, file="shop.html"):  # noqa: F811
    """A page that asks these agents."""
    folder = project.root / "stage"
    folder.mkdir(exist_ok=True)
    asks = "".join(f"agent.ask(q, {{ agent: {json.dumps(name, ensure_ascii=False)} }});" for name in names)
    (folder / file).write_text(f"<!doctype html><title>店</title><script>{asks}</script>", encoding="utf-8")


def talk(**body):
    return this_computer().post("/api/chat/partner", json={"in_space": True, **body})


def partner():
    return this_computer().get("/api/chat/partner").json()["partner"]


# --- the rows


def test_each_agent_has_its_name_its_number_and_its_purpose(space):
    space.make()
    add(space, 88)
    other, mine = check()["agents"]
    shown = {"file": None, "agent_id": 88, "app_id": 1088, "name": "quiz_teacher", "purpose": "出選擇題", "state": "ready",
             "agent_state": "ok", "can_chat": True, "listed": False, "in_space": True, "pages": []}
    assert {key: other[key] for key in shown} == shown
    assert other.keys() == mine.keys() and mine["in_space"] is False


def test_an_agent_that_vcstage_made_for_another_project_shows_its_chinese_name(space):
    add(space, 88, "pirate_shop_k3f9a2c7", description="海盜店長：用海盜的口氣：聊天")
    assert (only()["name"], only()["purpose"]) == ("海盜店長", "用海盜的口氣：聊天")


@pytest.mark.parametrize("name, description", [("pirate_shop", "海盜店長：聊天"), ("pirate_shop_k3f9a2c7", "聊天")])
def test_any_other_agent_shows_the_name_of_the_platform(space, name, description):
    add(space, 88, name, description=description)
    assert (only()["name"], only()["purpose"]) == (name, description)


def test_a_long_text_of_somebody_else_is_one_short_line(space):
    add(space, 88, "n" * 90, description="第一行\n第二行\x07" + "長" * 400)
    row = only()
    assert row["name"] == "n" * 39 + "…"
    assert row["purpose"].startswith("第一行 第二行 長") and len(row["purpose"]) == 200


def test_an_agent_of_this_project_has_only_one_row(space):
    space.make()   # agent 104
    add(space, 87, "connected")
    add(space, 88, "old_list")
    add(space, 89, "other")
    add(space, 90, "half_k3f9a2c7", app=False)
    entries = json.loads(server.AGENTS_FILE.read_text(encoding="utf-8"))["agents"]
    space.list(*entries,
               {"name": "接上的", "purpose": "", "app_id": 1087, "app_name": "x", "agent_id": 87, "agent_name": "connected"},
               {"name": "舊名單的", "purpose": "", "app_id": 1088, "app_name": "x"})
    page(space, "接上的", "舊名單的")
    agent_files.put_work(space.place, {"kind": "make", "file": "half", "space_id": 2, "agent_id": None,
                                       "platform_name": "half_k3f9a2c7", "sent": {}})
    assert [row["agent_id"] for row in rows()] == [89]
    assert [row["name"] for row in check()["agents"]] == ["half", "接上的", "舊名單的", "other", "點心師傅"]


def test_a_connected_agent_keeps_its_name_also_when_no_page_uses_it(space):
    add(space, 88, tools=MY_TOOLS)
    connect(space, 88)
    entries = server.AGENTS_FILE.read_bytes()
    before = check()["agents"]
    (space.root / "stage" / "shop.html").unlink()
    [row] = check()["agents"]
    assert [row["name"]] == [one["name"] for one in before] == ["接上的88"]
    assert (row["in_space"], row["pages"], row["notes"]) == (False, [], [MISSING])
    assert server.AGENTS_FILE.read_bytes() == entries


def test_without_an_answer_before_the_files_say_nothing_about_the_space(space):
    add(space, 88)
    assert this_computer().get("/api/project-agents").json()["agents"] == []
    assert space.platform.reads == []


def test_a_template_and_a_part_of_another_agent_have_a_row_like_the_others(space):
    add(space, 81, "sample", template=True)
    add(space, 82, "part")
    add(space, 85, "team", type="sequential", sub_agent=[{"id": 82}])
    assert [(row["name"], row["agent_state"]) for row in rows()] == [("sample", "ok"), ("part", "ok"), ("team", "ok")]


def test_an_agent_that_cannot_chat_yet_must_be_prepared_first(space):
    add(space, 88, app=False)
    assert (only()["can_chat"], only()["state"], only()["agent_state"]) == (False, "not_ready", "not_ready")


def test_a_list_that_is_not_complete_says_so(space):
    add(space, 88)
    space.platform.agents_total = 5
    assert check()["limits"] == ["還有沒讀到的。"]


def test_a_project_without_a_space_has_no_agents_of_a_space(project):  # noqa: F811
    assert (check()["agents"], project.platform.reads) == ([], [])


def test_an_old_project_can_chat_with_the_agents_of_its_space(space, monkeypatch):
    server.AGENTS_FILE.unlink()
    monkeypatch.setenv("MITAC_SPACE_ID", "2")
    monkeypatch.setenv("MITAC_APP_ID", "81")
    add(space, 88)
    assert only()["can_chat"] is True and check()["limits"] == []


# --- how often VCStage asks the platform


@pytest.fixture
def crowd(space):
    """60 agents: 2 of them are groups, and the project uses 4."""
    for number in range(200, 260):
        add(space, number, f"agent_{number}", type="sequential" if number in (210, 220) else "llm")
    connect(space, 200, 201, 202, 203)
    return space


def test_60_agents_need_6_calls(crowd):
    assert len(rows()) == 56
    details = [f"{AGENTS}/{number}" for number in (200, 201, 202, 203)]
    assert sorted(crowd.platform.reads) == sorted([AGENTS, APPS, *details])


def test_the_answers_stay_for_60_seconds_and_nobody_asks_in_the_background(crowd, monkeypatch):
    check()
    check("?opened=1")
    assert len(crowd.platform.reads) == 6
    monkeypatch.setattr(space_agents, "KEEP_SECONDS", -1)   # the 60 seconds are over
    check()   # the screen is still open
    assert len(crowd.platform.reads) == 6
    check("?opened=1")
    assert len(crowd.platform.reads) == 12


def test_read_again_asks_again(crowd):
    check()
    add(crowd, 300)
    assert 300 not in [row["agent_id"] for row in rows()]
    assert 300 in [row["agent_id"] for row in rows("?again=1")]


def test_a_new_work_of_vcstage_asks_again(crowd, monkeypatch):
    class Work:
        last = None

        def work(self):
            return {"running": None, "last": self.last}
    work = Work()
    monkeypatch.setattr(server.STATE, "agents", work)
    check(), check()
    assert len(crowd.platform.reads) == 6
    work.last = {"ok": True, "file": "snack", "name": "點心師傅", "app_id": 90}
    check()
    assert len(crowd.platform.reads) == 12


def test_another_space_and_another_login_drop_the_answers(crowd, monkeypatch):
    check()
    crowd.list(space_id=3)
    check()
    connect(crowd, 200, 201, 202, 203)
    check()
    assert crowd.platform.reads.count(AGENTS) == 2
    monkeypatch.setattr(server.STATE, "client", crowd.platform.client())
    check()
    assert crowd.platform.reads.count(AGENTS) == 3


def test_a_logout_forgets_the_agents(crowd, monkeypatch):
    client = server.STATE.client
    monkeypatch.setattr(server, "save_env", lambda **values: None)
    check()
    this_computer().post("/api/logout")
    server.STATE.client = client
    check()
    assert crowd.platform.reads.count(AGENTS) == 2


def test_an_app_list_that_never_says_the_agent_needs_one_more_call(space):
    add(space, 88)
    add(space, 89, "not_ready", app=False)
    platform = space.platform
    platform.refuse = lambda method, path, body: (200, {"apps": [
        {"id": 1088, "name": "x"}]}) if path == APPS else None
    assert [(row["agent_id"], row["app_id"], row["can_chat"]) for row in rows()] == [(88, None, True), (89, None, False)]
    assert sorted(platform.reads) == sorted([AGENTS, APPS, AGENTS + "?parent=true"])

    assert talk(agent_id=88).json()["partner"]["app_id"] == 1088
    assert "/api/v1/spaces/2/apps?agent_id=88" in platform.reads


# --- the platform does not answer


def test_without_an_answer_the_agents_of_the_project_stay_and_nothing_is_gone(space):
    space.make()
    space.platform.lose_answer = ("GET", "/agents")
    answer = check()
    assert [(row["name"], row["state"]) for row in answer["agents"]] == [("點心師傅", "latest")]
    assert (answer["note"], answer["no_answer"], answer["details"]["status"]) == ("現在讀不到。", True, None)

    space.platform.lose_answer = None
    add(space, 88)
    assert only()["agent_id"] == 88   # a failure does not stay


def test_no_answer_at_all_is_not_gone(space):
    add(space, 88)
    connect(space, 88)
    space.platform.lose_answer = ("GET", "")
    answer = check()
    assert (answer["agents"][0]["state"], answer["no_answer"]) == ("unknown", True)


def test_the_last_list_stays_with_its_time(space):
    add(space, 88)
    check()
    space.platform.failures["GET", "/agents"] = (500, {"detail": "down"})
    again = check("?again=1")
    assert [row["agent_id"] for row in again["agents"]] == [88]
    assert again["no_answer"] is True and again["details"]["platform_says"] == "down"
    assert again["note"].startswith("現在讀不到。這是 ") and again["note"].endswith(" 讀到的。")


def test_an_agent_that_is_not_in_the_list_is_not_gone(space):
    add(space, 88)
    connect(space, 88)
    space.platform.refuse = lambda method, path, body: (200, {"agents": []}) if path == AGENTS else None
    assert check()["agents"][0]["state"] == "ready"
    space.platform.agents.clear()
    assert check("?again=1")["agents"][0]["state"] == "gone"


def test_an_account_that_cannot_list_agents_sees_who_can_chat(space):
    add(space, 88, "pirate_shop_k3f9a2c7")
    space.platform.apps[1088].update(name="pirate_shop_k3f9a2c7", description="海盜店長：聊天")
    space.platform.apps[1099] = {"id": 1099, "name": "empty"}
    space.platform.failures["GET", "/agents"] = (403, {})
    answer = check()
    assert (answer["no_answer"], answer["limits"]) == (False, ["你的帳號只看得到可以聊天的 agent。"])
    [row] = answer["agents"]
    assert (row["name"], row["purpose"], row["agent_id"], row["app_id"], row["can_chat"]) == \
        ("海盜店長", "聊天", 88, 1088, True)


def test_a_closed_space_does_not_show_an_old_list(space):
    add(space, 88)
    check()
    space.platform.failures = {("GET", "/agents"): (403, {}), ("GET", "/apps"): (403, {})}
    answer = check("?again=1")
    assert (answer["agents"], answer["no_answer"]) == ([], False) and "這個 Space 不在了" in answer["note"]


def test_a_wrong_list_does_not_say_app(space):
    space.platform.refuse = lambda method, path, body: (200, {"apps": "x"}) if path == APPS else None
    with pytest.raises(mitac.BadAnswerError) as error:
        space.platform.client().list_apps(2)
    assert str(error.value) == "平台回傳的清單格式不對。"
    assert check()["no_answer"] is True


def test_an_old_login_ends(space):
    space.platform.failures["GET", "/agents"] = (401, {})
    assert this_computer().get("/api/project-agents/check").status_code == 401
    assert server.STATE.client is None


# --- 和它聊


def test_a_chat_with_an_agent_of_the_space_does_not_connect_it(space):
    add(space, 88)
    before = server.AGENTS_FILE.read_bytes()
    assert talk(agent_id=88, app_id=1088).json()["partner"] == \
        {"name": "quiz_teacher", "agent_id": 88, "app_id": 1088, "state": "ok"}
    assert partner() == {"name": "quiz_teacher", "agent_id": 88, "app_id": 1088, "state": "ok"}
    this_computer().post("/api/chat", json={"message": "你好", "app_id": 1088})
    assert space.platform.questions == ["你好"]
    assert this_computer().get("/api/status").json()["agent"] == "quiz_teacher"
    assert server.AGENTS_FILE.read_bytes() == before
    assert space.platform.sent == []
    assert [row["agent_id"] for row in rows()] == [88]


def test_the_name_of_an_agent_of_the_project_does_not_take_the_chat(space):
    add(space, 88)
    add(space, 89)
    talk(agent_id=88)
    connect(space, 89, name="quiz_teacher")
    assert (partner()["agent_id"], partner()["state"]) == (88, "ok")


def test_after_a_choice_of_the_project_an_agent_that_leaves_is_gone(space):
    add(space, 88)
    add(space, 89)
    connect(space, 89)
    talk(agent_id=88)
    this_computer().post("/api/chat/partner", json={"app_id": 1089})
    space.list()
    assert (partner()["agent_id"], partner()["state"]) == (89, "gone")


def test_an_agent_that_the_project_uses_keeps_its_name(space):
    add(space, 88)
    connect(space, 88)
    assert talk(agent_id=88).json()["partner"]["name"] == "接上的88"
    space.list()
    assert partner()["state"] == "gone"


def test_an_agent_that_is_not_ready_changes_nothing(space):
    add(space, 88, app=False)
    answer = talk(agent_id=88)
    assert (answer.status_code, answer.json()["code"]) == (409, "not_prepared")
    assert not (space.root / ".vcstage" / "chat.json").exists() and space.platform.sent == []


def test_an_app_that_has_another_agent_now_is_not_used(space):
    add(space, 88)
    add(space, 89, app=False)
    check()
    space.platform.apps[1088]["parent_agent_id"] = 89   # after VCStage read the list
    assert talk(agent_id=88, app_id=1088).json()["code"] == "not_prepared"


def test_nobody_changes_the_agent_during_a_reply(space, monkeypatch):
    add(space, 88)
    monkeypatch.setattr(server.STATE, "messages", 1)
    assert talk(agent_id=88).json()["code"] == "chat_running"
    assert space.platform.reads == []


def test_a_choice_needs_a_login_and_this_computer(space, monkeypatch):
    for ask in (lambda who: who.post("/api/chat/partner", json={"in_space": True, "agent_id": 88}),
                lambda who: who.get("/api/chat/partner/tools")):
        assert ask(another_computer()).json()["code"] == "not_this_computer"
    monkeypatch.setattr(server.STATE, "client", None)
    assert talk(agent_id=88).status_code == 401


# --- 我的工具 of an agent that was made somewhere else


def add_tool(project, name, title):  # noqa: F811
    folder = project.root / "tools"
    folder.mkdir(exist_ok=True)
    (folder / f"{name}.py").write_text(
        f'from shell import tool\n\n\n@tool("{title}")\ndef {name}() -> str:\n    """說明"""\n    return "好"\n',
        encoding="utf-8")


MISSING = "可以聊天。它在別的專案用的「我的工具」，這個專案沒有。"
TOOL_ROWS = {
    "it has them, the project has none": (MY_TOOLS, [], MISSING),
    "both have them": (MY_TOOLS, ["算總價"], "可以聊天。「我的工具」只找得到這個專案的：算總價。"),
    "it has none": ({"mcps": [{"mcp_id": 3, "tool_filter": ["calendar"]}]}, ["算總價"], None),
    "nobody can tell": ({"mcps": [{"mcp_id": 3}]}, ["算總價"], None),
}


@pytest.mark.parametrize("tools, titles, text", TOOL_ROWS.values(), ids=TOOL_ROWS.keys())
@pytest.mark.parametrize("known", [True, False], ids=["agent_id", "an old 名單"])
def test_the_row_and_the_chat_say_which_my_tools_work_here(space, tools, titles, text, known):
    add(space, 88, tools=tools)
    connect(space, 88, **({} if known else {"agent_id": None}))
    for number, title in enumerate(titles):
        add_tool(space, f"tool_{number}", title)
    assert check()["agents"][0]["notes"] == ([text] if text else [])
    this_computer().post("/api/chat/partner", json={"app_id": 1088})
    asked = len(space.platform.reads)
    assert this_computer().get("/api/chat/partner/tools").json() == {"note": text}
    assert len(space.platform.reads) == asked   # step 2 read it already


def test_the_chat_with_an_agent_of_the_space_says_it_too(space):
    add(space, 88, tools=MY_TOOLS)
    talk(agent_id=88)
    assert this_computer().get("/api/chat/partner/tools").json() == {"note": MISSING}


def test_an_agent_that_vcstage_made_for_another_project_says_so(space):
    add(space, 88, "pirate_shop_k3f9a2c7", description="海盜店長：聊天")
    add(space, 89)
    connect(space, 88, 89)
    assert [row["other_project"] for row in check()["agents"]] == [True, False]


def test_a_broken_tool_does_not_count(space):
    add(space, 88, tools=MY_TOOLS)
    connect(space, 88)
    add_tool(space, "broken", "壞的")
    (space.root / "tools" / "broken.py").write_text("def x(", encoding="utf-8")
    assert check()["agents"][0]["notes"] == [MISSING]


def test_an_agent_of_this_project_has_no_such_text(space):
    space.make()
    space.platform.agents[104]["tools"] = MY_TOOLS
    assert check()["agents"][0]["notes"] == []
    assert this_computer().get("/api/chat/partner/tools").json() == {"note": None}


def test_at_most_3_names_of_tools():
    assert my_tools_elsewhere.note(True, ["一", "二", "三", "四"]) == \
        "可以聊天。「我的工具」只找得到這個專案的：一、二、三 等 4 個。"
