"""The window of one agent (VC-504): what it shows for each kind of agent, through the port of the 確認視窗.
test_agent_state.py has the light of each detailed state."""

import json
import threading

import pytest
import requests
from test_connect_agent import NAME, add, entry, pages, space, write_list  # noqa: F401  (a fixture)
from window_project import folder, platform, project  # noqa: F401  (fixtures)

from shell import server

WINDOW = {"Sec-Fetch-Site": "same-origin"}


def look(project, file=None, **asked):  # noqa: F811
    plan = project.plan("agent", file, **asked)
    assert plan["ok"], plan
    assert plan["window"] == "agent"
    return plan["agent"]


def next_buttons(agent):
    return [one["text"] for one in (agent["next"] or {"buttons": []})["buttons"]]


def mine(agent):
    return [one["text"] for one in agent["mine"]]


def with_tools(platform):  # noqa: F811
    """The platform has the vans-mcp, so a new agent gets its tools."""
    platform.mcp_servers = [{"id": 3, "mcp_name": "x", "url": "https://mcp.vanscoding.com/mcp"}]
    platform.mcp_tools = {3: ["list_my_tools", "use_my_tool"]}


def health(platform, number, status, body=None):  # noqa: F811
    platform.failures["GET", f"/agents/{number}/health"] = (status, body or {})


# --- each kind of agent opens


def test_an_agent_that_this_project_made(space, platform):  # noqa: F811
    with_tools(platform)
    made = space.make()
    pages(space, "海盜店長")
    agent = look(space, made["file"])
    assert (agent["name"], agent["purpose"], agent["agent_id"]) == ("海盜店長", "用海盜的口氣和客人聊天", made["agent_id"])
    assert (agent["agent_state"], agent["type"], agent["members"]) == ("ok", "llm", None)
    assert (agent["next"], agent["about"], agent["notes"]) == (None, None, [])
    assert mine(agent) == ["修改個性", "刪除"]
    assert [page["file"] for page in agent["pages"]] == ["quiz.html"]
    assert agent["use_text"] == f"請讓我的網頁用 Space 裡的「海盜店長」（編號 {made['agent_id']}）。先問我要放在哪一頁。"


def test_an_agent_of_somewhere_else_has_no_edit_but_a_delete(space):  # noqa: F811
    agent = look(space, agent_id=88)
    assert (agent["name"], agent["purpose"], agent["agent_state"], agent["type"]) == ("quiz_teacher", "quiz_teacher 的說明", "ok", "llm")
    assert (mine(agent), agent["next"], agent["pages"]) == (["刪除"], None, [])
    assert agent["mine"][0]["ask"] == {"do": "delete", "agent_id": 88}
    assert "這裡可以換它的工具和模型，也可以刪除" in agent["about"] and "只能用" not in agent["about"]
    assert "編號 88" in agent["use_text"]


def test_a_connected_agent_opens_by_its_name_and_by_its_number(space):  # noqa: F811
    write_list(space, entry())
    for agent in (look(space, name=NAME), look(space, agent_id=88, name="quiz_teacher")):
        assert (agent["name"], agent["agent_id"], agent["agent_state"], mine(agent)) == (NAME, 88, "ok", ["刪除"])
        assert len(agent["pages"]) == 1 and agent["use_text"]   # also when a page uses it already


def test_the_agent_of_an_old_list_opens(space):  # noqa: F811
    old = entry()
    del old["agent_id"], old["agent_name"]
    write_list(space, {**old, "app_name": "quiz_teacher_app"})
    for agent in (look(space, name=NAME), look(space, app_id=1088), look(space, agent_id=88)):
        assert (agent["name"], agent["agent_id"], agent["agent_state"], agent["type"]) == (NAME, 88, "ok", "llm")


def test_a_name_that_nobody_has_has_only_the_left_side(space):  # noqa: F811
    agent = look(space, name=NAME)
    assert (agent["name"], agent["agent_state"], agent["type"], agent["use_text"]) == (NAME, "not_ready", None, None)
    assert [one["ask"] for one in agent["next"]["buttons"]] == [
        {"do": "create", "name": NAME}, {"do": "connect", "name": NAME, "want": "choose"}]
    assert "網頁寫了這個名字" in agent["next"]["text"]


def test_an_agent_that_is_gone_has_only_the_left_side(space, platform):  # noqa: F811
    made = space.make()
    platform.apps.pop(made["app_id"])
    platform.agents.pop(made["agent_id"])
    agent = look(space, made["file"])
    assert (agent["agent_state"], agent["type"], agent["use_text"]) == ("failed", None, None)
    assert agent["next"]["label"] == "平台上找不到" and next_buttons(agent) == ["重新建立"]
    assert agent["next"]["buttons"][0]["ask"] == {"do": "send", "file": made["file"]}
    assert mine(agent) == ["刪除"]


def test_an_agent_that_is_not_sent_yet(space):  # noqa: F811
    (space.root / "agents").mkdir()
    (space.root / "agents" / "pirate.md").write_text("---\n名字：海盜\n用途：聊天\n---\n你是海盜。\n", encoding="utf-8")
    agent = look(space, "pirate")
    assert (agent["agent_state"], agent["type"], agent["mine"], next_buttons(agent)) == ("not_ready", None, [], ["看內容並建立"])


def test_a_change_that_is_not_sent_stays_green(space, platform):  # noqa: F811
    with_tools(platform)
    made = space.make()
    path = space.root / "agents" / f"{made['file']}.md"
    path.write_text(path.read_text(encoding="utf-8").replace("你是一位海盜。", "你是一位船長。"), encoding="utf-8")
    agent = look(space, made["file"])
    assert (agent["agent_state"], agent["next"]["label"], next_buttons(agent)) == ("ok", "有修改，還沒送出", ["看差別並更新"])


def test_a_broken_file_has_the_words_for_the_coding_agent(space):  # noqa: F811
    made = space.make()
    (space.root / "agents" / f"{made['file']}.md").write_text("---\n顏色：紅\n---\n", encoding="utf-8")
    agent = look(space, made["file"])
    assert agent["agent_state"] == "failed" and f"{made['file']}.md" in agent["next"]["text"]
    assert "vcstage skill" in agent["to_copy"]


def test_a_number_of_another_agent_is_not_the_agent_of_this_project(space, platform):  # noqa: F811
    made = space.make()
    platform.agents[made["agent_id"]].update(name="somebody_else", description="別人的")
    ours, theirs = look(space, made["file"]), look(space, agent_id=made["agent_id"])
    assert (ours["agent_state"], ours["type"], next_buttons(ours)) == ("failed", None, ["建立新的"])
    assert (theirs["name"], theirs["agent_state"], theirs["type"], mine(theirs)) == ("somebody_else", "ok", "llm", ["刪除"])


def test_an_agent_that_cannot_chat_yet(space):  # noqa: F811
    agent = look(space, agent_id=85)
    assert (agent["agent_state"], next_buttons(agent)) == ("not_ready", ["準備好"])
    ask = agent["next"]["buttons"][0]["ask"]
    assert ask == {"do": "connect", "agent_id": 85}
    assert space.answer(space.plan(**ask), "ready")["ok"]   # the button works
    assert look(space, agent_id=85)["agent_state"] == "ok"


def test_an_agent_that_nobody_has_any_more(space):  # noqa: F811
    for asked in ({"agent_id": 999}, {"app_id": 999}, {"name": "沒有人"}, {"file": "nothing"}):
        answer = space.plan("agent", **asked)
        assert (answer["ok"], answer["code"]) == (False, "no_such_file" if "file" in asked else "no_such_agent")


@pytest.mark.parametrize("number", ["88", True, {}])
def test_a_number_must_be_a_number(space, number):  # noqa: F811
    assert space.plan("agent", app_id=number)["code"] == "wrong_choice"


def test_the_window_changes_nothing(space, platform):  # noqa: F811
    write_list(space, entry())
    before = space.files()
    look(space, name=NAME), look(space, agent_id=85), look(space, agent_id=86)
    assert (space.files(), platform.sent) == (before, [])


# --- an agent of other agents


@pytest.mark.parametrize("parts", [[88, 85], [{"id": 88}, {"agent_id": 85}],
                                   [{"sub_agent_id": 88, "condition": "x"}, {"sub_agent_id": 85, "condition": "y"}]])
def test_a_group_names_its_agents(space, platform, parts):  # noqa: F811
    write_list(space, entry())   # the name of the project counts
    add(platform, 90, "tour")
    platform.agents[90].update(type="custom", sub_agent=parts)
    agent = look(space, agent_id=90)
    assert agent["type"] == "custom"
    assert agent["members"] == [{"agent_id": 88, "name": NAME}, {"agent_id": 85, "name": "little_doctor"}]
    assert [look(space, **one)["agent_id"] for one in agent["members"]] == [88, 85]


def test_the_members_have_numbers_when_nobody_can_read_their_names(space, platform):  # noqa: F811
    add(platform, 90, "tour")
    platform.agents[90].update(type="parallel", sub_agent=[88])
    platform.failures["GET", "/agents"] = (403, {})
    assert look(space, agent_id=90)["members"] == [{"agent_id": 88, "name": "編號 88"}]


# --- the health, and no answer


def test_the_window_checks_the_health_one_time(space, platform):  # noqa: F811
    look(space, agent_id=88)
    assert [path for path in platform.reads if path.endswith("/health")] == ["/api/v1/spaces/2/agents/88/health"]


def test_an_agent_that_is_not_healthy_is_red_and_says_why(space, platform):  # noqa: F811
    with_tools(platform)
    made = space.make()
    for number in (88, 85, made["agent_id"]):
        health(platform, number, 400, {"agent_id": number})
    for agent in (look(space, agent_id=88), look(space, agent_id=85), look(space, made["file"])):
        assert agent["agent_state"] == "failed" and "不能聊天" in agent["unhealthy"]
        assert next_buttons(agent) == []   # 準備好 cannot work now


def test_an_agent_that_is_not_healthy_says_where_somebody_can_repair_it(space, platform):  # noqa: F811
    for number in (88, 90):
        health(platform, number, 400, {"agent_id": number})
    assert look(space, agent_id=88)["unhealthy"].endswith("請先在這個視窗換別的模型或工具。還是不行時，請到 Agent Builder 看。")
    platform.failures["GET", "/providers"] = (403, {})   # nobody can choose a model here
    assert "換別的工具。" in look(space, agent_id=88)["unhealthy"]
    add(platform, 90, "tour")
    platform.agents[90].update(type="sequential", sub_agent=[88])
    assert "視窗換" not in (said := look(space, agent_id=90)["unhealthy"]) and "按裡面的 agent 的名字" in said
    platform.agents[90].pop("sub_agent")   # nobody knows what is in it
    assert look(space, agent_id=90)["unhealthy"] == "Agent Builder 檢查過，它現在不能聊天。請到 Agent Builder 看。"


@pytest.mark.parametrize("status", [429, 500])
def test_a_health_check_without_an_answer_has_no_light(space, platform, status):  # noqa: F811
    health(platform, 88, status, {"detail": "down"})
    agent = look(space, agent_id=88)
    assert (agent["agent_state"], agent["unhealthy"], agent["details"]["status"]) == (None, None, status)


def test_an_account_that_may_not_check_the_health_still_has_a_light(space, platform):  # noqa: F811
    health(platform, 88, 403)
    assert look(space, agent_id=88)["agent_state"] == "ok"


@pytest.mark.parametrize("status", [429, 500])
def test_without_an_answer_each_window_opens_with_no_light(space, platform, status):  # noqa: F811
    made = space.make()
    write_list(space, entry(), {**space.names()["agents"][0]})
    platform.refuse = lambda method, path, body: (status, {"detail": "down"})
    for asked, name in (({"file": made["file"]}, "海盜店長"), ({"name": NAME}, NAME), ({"agent_id": 86, "name": "story"}, "story"),
                        ({"app_id": 1086, "name": "story"}, "story")):
        agent = look(space, **asked)
        assert (agent["name"], agent["agent_state"], agent["type"]) == (name, None, None)
        assert not any("連不到" in note for note in agent["notes"]) and agent["details"]["status"] == status


def test_no_answer_also_counts_for_something_that_is_not_in_the_space(space, platform):  # noqa: F811
    platform.failures["GET", "/apps"] = (500, {})
    agent = look(space, name=NAME)
    assert agent["agent_state"] is None and len(next_buttons(agent)) == 2


def test_an_agent_that_the_account_cannot_read_opens_and_can_chat(space, platform):  # noqa: F811
    platform.failures["GET", "/agents/86"] = (403, {})
    agent = look(space, agent_id=86, name="story")
    assert (agent["name"], agent["agent_state"], agent["type"]) == ("story", "ok", None)
    platform.failures["GET", "/agents/85"] = (403, {})
    assert look(space, agent_id=85, name="doctor")["agent_state"] == "failed"   # and it cannot chat


def test_a_closed_space_is_red(space, platform):  # noqa: F811
    platform.refuse = lambda method, path, body: (403, {"detail": "no"})
    for asked in ({"agent_id": 88}, {"app_id": 1088}):
        agent = look(space, **asked)
        assert (agent["agent_state"], agent["next"]["label"], agent["next"]["buttons"]) == ("failed", "你的帳號看不到它", [])


def test_an_old_project_without_a_list_opens_the_window(space, monkeypatch):  # noqa: F811
    server.AGENTS_FILE.unlink()
    monkeypatch.setenv("MITAC_SPACE_ID", "2")
    monkeypatch.setenv("MITAC_APP_ID", "1088")
    assert look(space, agent_id=88)["agent_state"] == "ok"
    assert look(space, name=NAME)["agent_state"] == "not_ready"
    assert not server.AGENTS_FILE.exists()


def test_a_project_with_no_space_yet_knows_what_is_not_made(space):  # noqa: F811
    server.AGENTS_FILE.unlink()
    assert look(space, name=NAME)["agent_state"] == "not_ready"
    assert space.plan("agent", agent_id=88)["code"] == "no_such_agent"


def test_an_ended_login_says_so(space, platform):  # noqa: F811
    platform.failures["GET", "/agents/88/health"] = (401, {})
    assert space.plan("agent", agent_id=88)["code"] == "login_ended"
    assert space.plan("agent", agent_id=88)["code"] == "not_logged_in"
    assert server.STATE.client is None


def test_the_window_opens_while_another_work_runs(space, platform):  # noqa: F811
    plan = space.plan("create")
    go_on, started = threading.Event(), threading.Event()

    def wait(method, path, body):
        if method == "POST":
            started.set()
            go_on.wait(10)
    platform.refuse = wait
    fields = {"name": "海盜", "purpose": "聊天", "personality": "你是海盜。", "tools": "我的工具"}
    work = threading.Thread(target=space.answer, args=(plan, "make"), kwargs={"fields": fields, "space_id": 2})
    work.start()
    assert started.wait(10)
    try:
        assert not go_on.is_set() and work.is_alive()
    finally:
        go_on.set()
        work.join(15)
    assert look(space, agent_id=88)["agent_state"] == "ok"


# --- who can ask: one request that VCStage refuses, and a similar one that works


def ask(space, body=None, **headers):  # noqa: F811
    url = space.window.url
    sent = {"Origin": url.rstrip("/"), **WINDOW, **headers}
    return requests.post(url + "window/plan", json=body or {"do": "agent", "agent_id": 88}, timeout=15,
                         headers={name: value for name, value in sent.items() if value is not None})


REFUSED = {
    "a page on the stage": {"Origin": "http://127.0.0.1:8790", "Sec-Fetch-Site": "same-site"},
    "another web site": {"Origin": "https://example.com", "Sec-Fetch-Site": "cross-site"},
    "no origin": {"Origin": None},
    "another host": {"Host": "stage.example.com"},
    "another computer through a proxy": {"X-Forwarded-For": "192.168.1.35"},
}


@pytest.mark.parametrize("headers", REFUSED.values(), ids=REFUSED.keys())
def test_only_the_window_itself_can_ask_for_an_agent(space, platform, headers):  # noqa: F811
    platform.reads.clear()
    refused = ask(space, **headers)
    assert (refused.status_code, refused.json()["code"], platform.reads) == (403, "forbidden", [])
    assert "quiz_teacher" not in refused.text
    allowed = ask(space)
    assert (allowed.status_code, allowed.json()["agent"]["name"]) == (200, "quiz_teacher")


def test_the_window_of_a_group_has_nothing_to_save(space, platform):  # noqa: F811
    platform.agents[88].update(type="parallel", sub_agent=[86])
    plan = space.plan("agent", agent_id=88)
    refused = space.ask_window("window/answer", plan_id=plan["plan_id"], choice="save")
    assert (refused["ok"], refused["code"]) == (False, "wrong_choice")
    assert "token" not in json.dumps(plan)
