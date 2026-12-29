"""The tools in the window of an agent (VC-507): what the student can tick, and 儲存, through the port of the 確認視窗.
The platform is a fake one: each test looks at what the window gets and at what the platform has after it."""

import copy
import json
import threading

import pytest
import requests
from test_connect_agent import NAME, add, entry, pages, space, write_list  # noqa: F401  (a fixture)
from window_project import folder, listed, platform, project, row  # noqa: F401  (fixtures)

from shell import agent_files, agent_first_tools, server

VANS = {"id": 3, "mcp_name": "vans-mcp", "url": "https://mcp.vanscoding.com/mcp"}
SCHOOL = {"id": 5, "mcp_name": "校園資料", "url": "https://school.example/mcp"}
CLUB = {"id": 8, "mcp_name": "社團公告板", "url": "https://club.example/mcp"}
MY = ["list_my_tools", "use_my_tool"]
API = [{"api_server_id": 4, "tool_filter": [7, 9], "new_setting": {"a": 1}}]
TOOLS = {"mcps": [{"mcp_id": 3, "tool_filter": ["web_search", "old_tool"], "require_confirmation": True, "x_new": "keep"},
                  {"mcp_id": 5, "tool_filter": ["school_news"]}],
         "api_servers": API, "agents": [86], "exit_loop": True, "x_unknown": {"deep": [1, 2]}}
WHOLE = {"instruction": "你會出題。", "temperature": 0.3, "provider_id": 5, "model_name": "model", "sub_agent": [86],
         "x_field": ["keep"]}


@pytest.fixture
def teacher(space, platform):  # noqa: F811
    """The agent 88 was made somewhere else. It has tools and settings that VCStage does not know."""
    platform.mcp_servers = [VANS, SCHOOL, CLUB]
    platform.mcp_tools = {3: [*MY, {"name": "web_search", "description": "\n上網找資料\n更多說明"}, "send_email"],
                          5: ["school_menu", "school_news"], 8: ["club_posts"]}
    platform.agents[88].update(copy.deepcopy(WHOLE), tools=copy.deepcopy(TOOLS))
    return space


def look(project, **asked):  # noqa: F811
    plan = project.plan("agent", **(asked or {"agent_id": 88}))
    assert plan["ok"], plan
    return plan


def group(plan, number):
    return next(one for one in plan["agent"]["tools"]["groups"] if one["mcp_id"] == number)


def names(one):
    return [tool["name"] for tool in one["tools"]]


def save(project, plan, **ticks):  # noqa: F811
    """save(project, plan, _3=[...]): the ticks of the MCP 3."""
    return project.answer(plan, "save", changes={"tools": {key[1:]: value for key, value in ticks.items()}})


def puts(platform):  # noqa: F811
    return [body for method, _path, body in platform.sent if method == "PUT"]


def filters(platform, number=88):  # noqa: F811
    return {one["mcp_id"]: one.get("tool_filter") for one in platform.agents[number]["tools"]["mcps"]}


# --- what the window shows


def test_each_mcp_of_the_space_is_a_group(teacher):
    groups = look(teacher)["agent"]["tools"]["groups"]
    assert [(one["name"], one["ticked"], one["careful"], one["note"]) for one in groups] == [
        ("vans-mcp", ["web_search", "old_tool"], True, None), ("校園資料", ["school_news"], False, None),
        ("社團公告板", [], False, None)]
    assert names(groups[0]) == [*MY, "web_search", "send_email"]   # old_tool: nobody can read it now


def test_the_student_reads_chinese_about_the_tools_of_vans_mcp_only(teacher, platform):
    english = {"name": "web_search", "description": "Search the web and get titles."}
    platform.mcp_tools[3] = [english, {"name": "bash", "description": "Run one command in Git Bash."},
                             {"name": "my_order_snack", "description": "登記點心"}]
    platform.mcp_tools[8] = [english]
    vans, club = group(look(teacher), 3), group(look(teacher), 8)
    assert vans["titles"] == {"web_search": "上網搜尋", "bash": "執行指令"}   # the ones that VCStage does not know stay
    assert [tool["name"] for tool in vans["tools"]] == ["web_search", "bash", "my_order_snack"]   # the save needs these
    search, command, mine = (tool["about"] for tool in vans["tools"])
    assert "要老師開放" in search and "VansPod" in command and mine == "登記點心"
    assert (club["titles"], club["tools"][0]["about"]) == ({}, "Search the web and get titles.")


@pytest.mark.parametrize("failure, helps", [((428, {}), True), ((503, {}), True), ((403, {}), True), (None, False)])
def test_a_group_with_a_problem_says_that_it_needs_help(teacher, platform, failure, helps):
    if failure:
        platform.failures["GET", "/mcp_servers/3/tools"] = failure
    vans = group(look(teacher), 3)
    assert vans["help"] is helps and group(look(teacher), 8)["help"] is False
    assert vans["titles"]["web_search"] == "上網搜尋"   # it is ticked, so its name is there also without the list


def test_an_mcp_with_no_tools_needs_no_help(teacher, platform):
    platform.mcp_tools[8] = []
    club = group(look(teacher), 8)
    assert (club["note"], club["help"]) == ("它現在沒有工具。", False)


@pytest.mark.parametrize("failure, note", [
    ((428, {}), "請先做第 3 步授權。"), ((503, {"error_type": "MCPAuthenticationError"}), "請先做第 3 步授權。"),
    ((503, {"error_type": "MCPConnectionError"}), "無法使用。"), ((403, {}), "你的帳號不能用它。")])
def test_one_mcp_that_cannot_be_read_does_not_hide_the_others(teacher, platform, failure, note):
    platform.failures["GET", "/mcp_servers/3/tools"] = failure
    plan = look(teacher)
    broken = group(plan, 3)
    assert (broken["note"], broken["tools"], broken["ticked"]) == (note, [], ["web_search", "old_tool"])   # still ticked
    assert (broken["authorize"], group(plan, 5)["authorize"]) == ("第 3 步" in note, False)   # the button 去第 3 步
    assert names(group(plan, 5)) == ["school_menu", "school_news"]


def test_without_the_list_of_the_mcps_the_ticks_are_still_there(teacher, platform):
    platform.failures["GET", "/mcp_servers"] = (500, {"detail": "down"})
    tools = look(teacher)["agent"]["tools"]
    assert tools["note"] and tools["details"]["status"] == 500
    assert [(one["mcp_id"], one["ticked"]) for one in tools["groups"]] == [(3, ["web_search", "old_tool"]), (5, ["school_news"])]


@pytest.mark.parametrize("entry", [{"mcp_id": 3}, {"mcp_id": 3, "tool_filter": None}, {"mcp_id": 3, "tool_filter": []}])
def test_an_mcp_without_its_tools_says_that_nobody_knows_them(teacher, platform, entry):  # noqa: F811
    platform.agents[88]["tools"] = {"mcps": [entry]}
    assert group(look(teacher), 3)["ticked"] is None


@pytest.mark.parametrize("tools", ["all", {"mcps": {"3": []}}, {"mcps": [3]}, {"mcps": [{"id": 3}]},
                                   {"mcps": [{"mcp_id": 3, "tool_filter": {"allow": ["a"]}}]}])
def test_tools_that_vcstage_does_not_understand_cannot_be_changed(teacher, platform, tools):
    platform.agents[88]["tools"] = tools
    plan = look(teacher)
    assert plan["agent"]["tools"]["groups"] is None and "看不懂" in plan["agent"]["tools"]["note"]
    assert save(teacher, plan, _3=["web_search"])["code"] == "wrong_choice" and not platform.sent


def test_an_agent_of_other_agents_has_no_tools_to_set(teacher, platform):
    add(platform, 90, "tour")
    platform.agents[90].update(type="sequential", sub_agent=[88])
    plan = look(teacher, agent_id=90)
    assert plan["agent"]["tools"] is None
    assert save(teacher, plan, _3=["web_search"])["code"] == "wrong_choice" and not platform.sent


def test_an_agent_whose_making_stopped_half_way_waits_for_its_end(teacher, platform):
    platform.failures["POST", "/apps"] = (500, {})
    assert not teacher.make()["ok"]
    platform.failures.clear()
    number = next(number for number in platform.agents if number > 100)
    assert look(teacher, agent_id=number)["agent"]["tools"]["groups"] is None


# --- 儲存


def test_the_save_sends_only_the_tools_and_keeps_everything_else(teacher, platform):
    before = copy.deepcopy(platform.agents[88])
    files = teacher.files()
    result = save(teacher, look(teacher), _3=["send_email", "old_tool"])
    assert result["ok"], result
    wanted = {**TOOLS, "mcps": [{**TOOLS["mcps"][0], "tool_filter": ["old_tool", "send_email"]}, TOOLS["mcps"][1]]}
    assert puts(platform) == [{"tools": wanted}]
    assert platform.agents[88] == {**before, "tools": wanted}
    assert teacher.files() == files   # an agent of somewhere else gets no 建立記錄 and no entry


def test_a_new_mcp_and_one_without_ticks(teacher, platform):
    assert save(teacher, look(teacher), _8=["club_posts"], _5=[])["ok"]
    assert filters(platform) == {3: ["web_search", "old_tool"], 8: ["club_posts"]}   # never an empty filter: it can mean all


def test_an_agent_with_no_tools_gets_its_first_ones(teacher, platform):
    assert save(teacher, look(teacher, agent_id=86), _3=["web_search"])["ok"]
    assert platform.agents[86]["tools"] == {"mcps": [{"mcp_id": 3, "tool_filter": ["web_search"]}]}
    assert save(teacher, look(teacher, agent_id=86), _3=[])["ok"]   # and the last one can go away
    assert platform.agents[86]["tools"] == {"mcps": []}


def test_a_group_that_nobody_knows_stays_until_the_student_ticks_in_it(teacher, platform):
    platform.agents[88]["tools"] = {"mcps": [{"mcp_id": 3, "require_confirmation": True}]}
    assert save(teacher, look(teacher), _8=["club_posts"], _3=[])["ok"]
    assert platform.agents[88]["tools"]["mcps"][0] == {"mcp_id": 3, "require_confirmation": True}
    assert save(teacher, look(teacher), _3=["web_search"])["ok"]
    assert platform.agents[88]["tools"]["mcps"][0] == {"mcp_id": 3, "require_confirmation": True, "tool_filter": ["web_search"]}


def test_two_entries_of_one_mcp_both_stay(teacher, platform):
    platform.agents[88]["tools"] = {"mcps": [{"mcp_id": 3, "tool_filter": ["a", "b"]}, {"mcp_id": 3, "tool_filter": ["c"], "x": 1}]}
    assert group(look(teacher), 3)["ticked"] == ["a", "b", "c"]
    assert save(teacher, look(teacher), _3=["a", "c", "send_email"])["ok"]
    assert platform.agents[88]["tools"]["mcps"] == [{"mcp_id": 3, "tool_filter": ["a", "send_email"]},
                                                    {"mcp_id": 3, "tool_filter": ["c"], "x": 1}]


@pytest.mark.parametrize("changes", [None, {}, [], {"tools": {}}, {"tools": ["a"]}, {"tools": {"3": "a"}}, {"tools": {"3": [1]}},
                                     {"tools": {"3": [""]}}, {"tools": {"x": ["a"]}}, {"instruction": {"3": ["a"]}}])
def test_a_change_that_vcstage_does_not_know_sends_nothing(teacher, platform, changes):
    assert teacher.answer(look(teacher), "save", changes=changes)["code"] == "wrong_choice"
    assert not platform.sent


# --- somebody else changed it


def test_other_ticks_since_the_window_opened_show_both_versions(teacher, platform):
    plan = look(teacher)
    platform.agents[88]["tools"]["mcps"][0]["tool_filter"] = ["list_my_tools"]
    result = save(teacher, plan, _3=["send_email"])
    assert (result["ok"], result["code"], platform.sent) == (False, "platform_moved", [])
    assert group(result["plan"], 3)["ticked"] == ["list_my_tools"]
    assert save(teacher, result["plan"], _3=["send_email"])["ok"]   # the student chose, and saves once more
    assert filters(platform) == {3: ["send_email"], 5: ["school_news"]}


def test_other_ticks_in_a_group_that_the_student_did_not_touch_also_ask_first_and_then_stay(teacher, platform):
    plan = look(teacher)
    platform.agents[88]["tools"]["mcps"][1]["tool_filter"] = ["school_menu"]
    result = save(teacher, plan, _3=["send_email"])
    assert (result["code"], platform.sent) == ("platform_moved", [])
    assert group(result["plan"], 5)["ticked"] == ["school_menu"]
    assert save(teacher, result["plan"], _3=["send_email"])["ok"]   # 用我改的
    assert filters(platform) == {3: ["send_email"], 5: ["school_menu"]}


def test_a_bad_health_puts_back_only_what_the_student_changed(teacher, platform):
    plan = look(teacher)
    platform.agents[88]["tools"]["mcps"][1]["tool_filter"] = ["school_menu"]
    before = copy.deepcopy(platform.agents[88])
    sick_with(platform, "send_email")
    plan = save(teacher, plan, _3=["send_email"])["plan"]
    assert save(teacher, plan, _3=["send_email"])["code"] == "put_back" and platform.agents[88] == before


def test_other_settings_that_somebody_changed_are_kept(teacher, platform):
    plan, agent = look(teacher), platform.agents[88]
    agent.update(instruction="新的個性", name="new_name", temperature=0.9)
    agent["tools"]["api_servers"] = [{"api_server_id": 6}]
    agent["tools"]["mcps"][0]["require_confirmation"] = False
    assert save(teacher, plan, _3=["send_email"])["ok"]
    assert [list(body) for body in puts(platform)] == [["tools"]]
    assert (agent["instruction"], agent["temperature"], agent["tools"]["api_servers"]) == ("新的個性", 0.9, [{"api_server_id": 6}])
    assert agent["tools"]["mcps"][0]["require_confirmation"] is False


def test_the_same_change_of_somebody_else_is_no_conflict(teacher, platform):
    plan = look(teacher)
    platform.agents[88]["tools"]["mcps"][0]["tool_filter"] = ["send_email"]
    assert save(teacher, plan, _3=["send_email"])["ok"] and not platform.sent


def test_a_changed_name_does_not_stop_the_save(teacher, platform):
    plan = look(teacher)
    platform.agents[88]["name"] = "new_name"
    assert save(teacher, plan, _3=["send_email"])["ok"]
    assert (platform.agents[88]["name"], [list(body) for body in puts(platform)]) == ("new_name", [["tools"]])


def test_the_same_change_of_somebody_else_is_never_put_back(teacher, platform):
    """VCStage sent nothing, so there is nothing of the student to take back."""
    plan, agent = look(teacher), platform.agents[88]
    agent["tools"]["mcps"][0]["tool_filter"] = ["send_email"]
    agent["tools"].pop("api_servers")
    before = copy.deepcopy(agent)
    sick_with(platform, "send_email")
    assert save(teacher, plan, _3=["send_email"])["ok"]
    assert platform.agents[88] == before and not platform.sent


def test_an_agent_that_is_gone_or_another_type_gets_nothing(teacher, platform):
    plan = look(teacher)
    platform.agents[88]["type"] = "loop"
    result = save(teacher, plan, _3=["send_email"])
    assert result["code"] == "platform_moved" and result["plan"]["agent"]["tools"] is None
    del platform.agents[88]
    assert save(teacher, plan, _3=["send_email"])["code"] == "no_such_agent" and not platform.sent


# --- what the platform has after it


def test_what_the_platform_did_not_store_is_said(teacher, platform):
    platform.store = lambda body: {"tools": {**body["tools"], "mcps": [
        {**body["tools"]["mcps"][0], "tool_filter": ["web_search", "old_tool"]}, *body["tools"]["mcps"][1:]]}} if "tools" in body else body
    result = save(teacher, look(teacher), _3=["old_tool", "send_email"], _8=["club_posts"])
    assert result["ok"]
    assert result["notes"] == ["平台沒有存下這些工具：send_email。", "平台沒有拿掉這些工具：上網搜尋。請到 Agent Builder 拿掉。"]


def test_a_platform_that_changes_nothing_says_so(teacher, platform):
    platform.store = lambda body: {}
    assert save(teacher, look(teacher), _3=[])["code"] == "not_applied"


@pytest.mark.parametrize("lose, word", [
    (lambda tools: tools.pop("api_servers"), "API 工具"), (lambda tools: tools.pop("agents"), "裡面的 agent"),
    (lambda tools: tools["mcps"][0].pop("require_confirmation"), "MCP 3 的設定"), (lambda tools: tools.pop("x_unknown"), "其他設定"),
    (lambda tools: tools["mcps"].pop(1), "school_news"), (lambda tools: tools["mcps"][0]["tool_filter"].remove("old_tool"), "old_tool")])
def test_something_that_gets_lost_is_put_back(teacher, platform, lose, word):
    before, lost = copy.deepcopy(platform.agents[88]), []

    def store(body):
        if not lost:
            lost.append(body)
            body = copy.deepcopy(body)
            lose(body["tools"])
        return body
    platform.store = store
    result = save(teacher, look(teacher), _3=["old_tool", "send_email"])
    assert (result["ok"], result["code"]) == (False, "put_back") and word in result["message"]
    assert "x_unknown" not in result["message"] and "api_servers" not in result["message"]
    assert platform.agents[88] == before


def test_another_setting_that_goes_away_is_put_back(teacher, platform):
    before = copy.deepcopy(platform.agents[88])

    def refuse(method, _path, _body):
        if method == "PUT" and len(puts(platform)) == 1:
            for field in ("instruction", "temperature", "x_field"):
                platform.agents[88].pop(field)
    platform.refuse = refuse
    result = save(teacher, look(teacher), _3=["send_email"])
    assert result["message"] == "沒有換：平台少了它原來的設定（個性、其他設定），所以放回原來的設定。"
    assert result["code"] == "put_back" and platform.agents[88] == before
    assert result["details"]["missing"] == "instruction、temperature、x_field"   # only the names: no value of a setting
    assert "你會出題" not in json.dumps(result, ensure_ascii=False)


# --- the health


def sick_with(platform, name, more=lambda method: None):  # noqa: F811
    """The agent cannot chat while it has this tool."""
    def refuse(method, path, _body):
        if path.endswith("/health") and name in json.dumps(platform.agents[88]["tools"]):
            return 400, {"agent_id": 88}
        return more(method)
    platform.refuse = refuse


def test_an_agent_that_cannot_chat_after_it_gets_its_old_tools_back(teacher, platform):
    before = copy.deepcopy(platform.agents[88])
    sick_with(platform, "send_email")
    plan = look(teacher)
    result = save(teacher, plan, _3=["send_email"])
    assert (result["ok"], result["code"], result["message"]) == (
        False, "put_back", "沒有換：換了以後它不能聊天，所以放回原來的設定。")
    assert platform.agents[88] == before and len(puts(platform)) == 2
    assert save(teacher, plan, _3=["old_tool"])["ok"]   # the same window can go on


def test_old_tools_that_nobody_can_read_after_it_are_not_called_lost(teacher, platform):
    before = copy.deepcopy(platform.agents[88])
    sick_with(platform, "send_email", lambda method: (500, {}) if method == "GET" and len(puts(platform)) == 2 else None)
    result = save(teacher, look(teacher), _3=["send_email"])
    assert (result["ok"], result["code"], result["details"]["status"]) == (False, "stuck", 500)
    assert "不知道有沒有放回去" in result["message"] and "放不回" not in result["message"]
    assert platform.agents[88] == before


def test_old_tools_that_cannot_go_back_are_said(teacher, platform):
    sick_with(platform, "send_email", lambda method: (500, {}) if method == "PUT" and len(puts(platform)) == 2 else None)
    result = save(teacher, look(teacher), _3=["send_email"])
    assert (result["ok"], result["code"]) == (False, "stuck")
    assert "不能聊天" in result["message"] and "放不回" in result["message"] and "Agent Builder" in result["message"]


def test_an_agent_that_could_not_chat_before_keeps_the_new_tools(teacher, platform):
    sick_with(platform, "old_tool")
    result = save(teacher, look(teacher), _3=["old_tool", "send_email"])
    assert result["ok"] and "還是不能聊天。請在這個視窗再換別的試試看。" in result["notes"][0]
    assert filters(platform)[3] == ["old_tool", "send_email"]
    assert save(teacher, look(teacher), _3=["send_email"])["notes"] == []   # and this repairs it


def test_no_answer_about_the_health_keeps_the_new_tools(teacher, platform):
    plan = look(teacher)
    platform.failures["GET", "/health"] = (500, {})
    result = save(teacher, plan, _3=["send_email"])
    assert result["ok"] and "沒有回答" in result["notes"][0] and filters(platform)[3] == ["send_email"]


# --- no answer, no right, no login


def test_a_lost_answer_is_looked_up(teacher, platform):
    platform.lose_answer = ("PUT", "/agents/88")
    assert save(teacher, look(teacher), _3=["send_email"])["ok"]
    assert filters(platform)[3] == ["send_email"] and len(puts(platform)) == 1


def test_a_lost_request_says_that_nothing_is_saved(teacher, platform):
    platform.lose_request = ("PUT", "/agents/88")
    result = save(teacher, look(teacher), _3=["send_email"])
    assert (result["code"], result["retry"]) == ("network", True) and "沒有存進去" in result["message"]


def test_a_press_after_not_sure_goes_on_with_the_save(teacher, platform):
    before = copy.deepcopy(platform.agents[88])
    plan = look(teacher)
    platform.refuse = lambda method, _path, _body: (500, {}) if method == "GET" and puts(platform) else None
    result = save(teacher, plan, _3=["send_email"])
    assert (result["code"], result["retry"]) == ("not_sure", True)
    sick_with(platform, "send_email")
    assert save(teacher, plan, _3=["send_email"])["code"] == "put_back"   # it was saved, and now the health counts too
    assert platform.agents[88] == before


@pytest.mark.parametrize("lose", [lambda agent: agent["tools"].pop("api_servers"), lambda agent: agent["tools"].pop("x_unknown"),
                                  lambda agent: agent.pop("instruction")])
def test_a_press_after_not_sure_also_looks_for_what_got_lost(teacher, platform, lose):
    before, plan, down = copy.deepcopy(platform.agents[88]), look(teacher), [True]

    def refuse(method, _path, _body):
        if method == "GET" and down and puts(platform):
            if len(down) == 1:
                lose(platform.agents[88])   # the first PUT dropped it
                down.append(True)
            return 500, {}
    platform.refuse = refuse
    assert save(teacher, plan, _3=["send_email"])["code"] == "not_sure"
    down.clear()
    result = save(teacher, plan, _3=["send_email"])
    assert result["code"] == "put_back" and "平台少了它原來的設定" in result["message"]
    assert platform.agents[88] == before


@pytest.mark.parametrize("status, code, word", [
    (401, "login_ended", "登入過期"), (403, "no_right", "不能改這個 agent"), (409, "refused", "不接受"), (422, "refused", "不接受"),
    (429, "too_many", "很多人"), (500, "platform_error", "平台出錯了")])
def test_a_refused_save_says_why_and_changes_nothing(teacher, platform, status, code, word):
    before, plan = copy.deepcopy(platform.agents[88]), look(teacher)
    platform.failures["PUT", "/agents/88"] = (status, {"detail": "no"})
    result = save(teacher, plan, _3=["send_email"])
    assert (result["ok"], result["code"]) == (False, code)
    assert word in result["message"] and "什麼都沒有變" in result["message"] and "老師" not in result["message"]
    assert platform.agents[88] == before


@pytest.mark.parametrize("path", ["/agents/88", "/agents/88/health"])
def test_a_login_that_ended_before_the_save_changes_nothing(teacher, platform, path):
    plan = look(teacher)
    platform.failures["GET", path] = (401, {})
    result = save(teacher, plan, _3=["send_email"])
    assert result["code"] == "login_ended" and "什麼都沒有變" in result["message"] and not platform.sent
    assert server.STATE.client is None


@pytest.mark.parametrize("path, words", [("/agents/88", "不知道有沒有存進去"), ("/agents/88/health", "存好了")])
def test_a_login_that_ended_after_the_save_says_what_is_known(teacher, platform, path, words):
    plan = look(teacher)
    platform.refuse = lambda _method, at, _body: (401, {}) if at.endswith(path) and puts(platform) and _method == "GET" else None
    result = save(teacher, plan, _3=["send_email"])
    assert result["code"] == "login_ended" and words in result["message"]


def test_two_presses_send_one_save(teacher, platform):
    plan, started, go_on, answers = look(teacher), threading.Event(), threading.Event(), []

    def wait(method, _path, _body):
        if method == "PUT":
            started.set()
            go_on.wait(10)
    platform.refuse = wait
    first = threading.Thread(target=lambda: answers.append(save(teacher, plan, _3=["send_email"])))
    first.start()
    assert started.wait(10)
    assert save(teacher, plan, _3=["send_email"])["code"] == "busy"
    go_on.set()
    first.join(15)
    assert answers[0]["ok"] and save(teacher, plan, _3=["send_email"])["ok"]   # also one after the end
    assert len(puts(platform)) == 1


# --- the agents of this project


def first_tools(project, made):  # noqa: F811
    record = agent_files.read_record(project.root, made["file"])
    copied = agent_files.find_made(server.this_place(), 2, made["file"])["record"]
    return agent_first_tools.state(record), agent_first_tools.state(copied)


@pytest.fixture
def waiting(teacher, platform):
    """An agent of this project, made before the student authorized vans-mcp."""
    platform.failures["GET", "/mcp_servers/3/tools"] = (428, {})
    made = teacher.make()
    platform.failures.clear()
    assert first_tools(teacher, made) == ("waiting", "waiting")
    return made


@pytest.mark.parametrize("old", [False, True])
def test_a_save_ends_the_first_tools(teacher, waiting, old):
    if old:   # an older VCStage wrote the 建立記錄 without the field
        record = agent_files.read_record(teacher.root, waiting["file"])
        record.pop("first_tools")
        agent_files.write_record(teacher.root, waiting["file"], record)
        assert "first_tools" not in agent_files.read_record(teacher.root, waiting["file"])
    assert "接上工具" in json.dumps(look(teacher, file=waiting["file"])["agent"]["next"], ensure_ascii=False)
    assert save(teacher, look(teacher, file=waiting["file"]), _8=["club_posts"])["ok"]
    assert first_tools(teacher, waiting) == ("chosen", "chosen")
    assert look(teacher, file=waiting["file"])["agent"]["next"] is None


def test_a_save_that_did_not_work_does_not_end_the_first_tools(teacher, platform, waiting):
    platform.failures["PUT", f"/agents/{waiting['agent_id']}"] = (403, {})
    assert not save(teacher, look(teacher, file=waiting["file"]), _8=["club_posts"])["ok"]
    assert first_tools(teacher, waiting) == ("waiting", "waiting")


def test_an_agent_of_a_member_is_saved_with_no_question(teacher, platform):
    made = teacher.make()
    (teacher.root / ".vcstage" / "made-agents.json").unlink()   # another computer: this one never changed the agent
    assert teacher.plan("edit", made["file"])["window"] == "shared"
    assert save(teacher, look(teacher, file=made["file"]), _8=["club_posts"])["ok"]
    assert filters(platform, made["agent_id"])[8] == ["club_posts"]
    assert not (teacher.root / ".vcstage" / "made-agents.json").exists()


# --- who can save: one request that VCStage refuses, and a similar one that works


WINDOW = {"Sec-Fetch-Site": "same-origin"}
REFUSED = {
    "a page on the stage": {"Origin": "http://127.0.0.1:8790", "Sec-Fetch-Site": "same-site"},
    "another web site": {"Origin": "https://example.com", "Sec-Fetch-Site": "cross-site"},
    "no origin": {"Origin": None},
    "another host": {"Host": "stage.example.com"},
    "another computer through a proxy": {"X-Forwarded-For": "192.168.1.35"},
}


@pytest.mark.parametrize("headers", REFUSED.values(), ids=REFUSED.keys())
def test_only_the_window_itself_can_save(teacher, platform, headers):
    plan, url = look(teacher), teacher.window.url

    def press(**more):
        sent = {"Origin": url.rstrip("/"), **WINDOW, **more}
        return requests.post(url + "window/answer", timeout=15, headers={key: value for key, value in sent.items() if value},
                             json={"plan_id": plan["plan_id"], "choice": "save", "changes": {"tools": {"3": ["send_email"]}}})
    refused = press(**headers)
    assert (refused.status_code, refused.json()["code"], platform.sent) == (403, "forbidden", [])
    assert press().json()["ok"] and len(puts(platform)) == 1


# --- the list of step 2 after 儲存


def light_of_88():
    return next(one["agent_state"] for one in listed(check=True)["agents"] if one["agent_id"] == 88)


def test_after_a_save_the_row_has_the_right_light(teacher, platform):
    sick_with(platform, "old_tool")   # one of the tools that it has now
    plan = look(teacher)
    assert (plan["agent"]["agent_state"], light_of_88()) == ("failed", "failed")
    assert save(teacher, plan, _3=["web_search"])["ok"]   # the student repairs it
    assert light_of_88() == "ok"
    sick_with(platform, "send_email")
    assert save(teacher, look(teacher), _3=["web_search", "send_email"])["code"] == "put_back"
    assert light_of_88() == "ok"   # the old tools are there again, and it can chat with them


def test_a_save_that_does_not_repair_the_agent_keeps_the_red_light(teacher, platform):
    sick_with(platform, "old_tool")
    assert save(teacher, look(teacher), _3=["old_tool"])["ok"]
    assert light_of_88() == "failed"
