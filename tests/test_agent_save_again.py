"""儲存 after a save whose end nobody knows (VC-503). The next press of the same window finds out how it ended. Each other
window only says what is missing, and undoes nothing. The rules of one save are in test_agent_ticks.py."""

import copy
import time

import pytest
from test_agent_model import DEFAULT, QWEN, now, save as save_model
from test_agent_ticks import filters, look, puts, save, sick_with, teacher  # noqa: F401  (a fixture)
from test_connect_agent import add, space  # noqa: F401  (a fixture)
from window_project import folder, platform, project  # noqa: F401  (fixtures)

from shell import server

OLD_NAMES = ["web_search", "old_tool"]
SEND = {"_3": [*OLD_NAMES, "send_email"]}


def nobody_knows(platform, change=lambda agent: None, status=500, where="/agents/88"):  # noqa: F811
    """The next PUT arrives, change(agent) is what the platform made of it, and then the platform does not answer.
    back() ends that."""
    sent = len(puts(platform))
    done = []

    def refuse(method, path, _body):
        if method == "GET" and len(puts(platform)) > sent and path.endswith(where):
            if not done:
                done.append(change(platform.agents[88]))
            return status, {}
    platform.refuse = refuse


def back(platform):  # noqa: F811
    platform.refuse = lambda _method, _path, _body: None


def login_again(platform, email="student@example.com"):  # noqa: F811
    client = platform.client()
    client.email = email
    server.STATE.client = client


def without_5(agent):
    agent["tools"]["mcps"] = [one for one in agent["tools"]["mcps"] if one["mcp_id"] != 5]


def first_save(teacher, platform, change=lambda agent: None, **more):  # noqa: F811
    """A save that ends with not_sure. The plan of its window."""
    plan = look(teacher)
    nobody_knows(platform, change, **more)
    assert save(teacher, plan, **SEND)["code"] == "not_sure"
    back(platform)
    return plan


def note(project, **asked):  # noqa: F811
    """What a window says when it opens."""
    return look(project, **asked)["agent"]["unknown_save"]


# --- the same window: the platform dropped something, and nobody else changed the agent


@pytest.mark.parametrize("ticks", [SEND, {"_8": ["club_posts"]}, {**SEND, "_8": ["club_posts"]}])
def test_another_mcp_that_went_away_comes_back(teacher, platform, ticks):  # noqa: F811
    before = copy.deepcopy(platform.agents[88])
    plan = first_save(teacher, platform, without_5)
    result = save(teacher, plan, **ticks)
    assert result["code"] == "put_back" and "school_news" in result["message"]
    assert platform.agents[88] == before and note(teacher) is None
    assert save(teacher, look(teacher), **SEND)["notes"] == []   # the end is known, so the next save is a usual one


@pytest.mark.parametrize("change", [lambda agent: agent["tools"].pop("api_servers"), lambda agent: agent["tools"]["mcps"][0].pop("require_confirmation"),
                                    lambda agent: agent.pop("instruction"), lambda agent: agent["tools"]["mcps"][0]["tool_filter"].remove("old_tool")])
@pytest.mark.parametrize("ticks", [SEND, {"_8": ["club_posts"]}])
def test_each_setting_that_went_away_comes_back(teacher, platform, change, ticks):  # noqa: F811
    before = copy.deepcopy(platform.agents[88])
    plan = first_save(teacher, platform, change)
    assert save(teacher, plan, **ticks)["code"] == "put_back" and platform.agents[88] == before


@pytest.mark.parametrize("is_known", [True, False])
def test_a_save_of_the_model_also_looks_at_the_tools(teacher, platform, is_known):  # noqa: F811
    before, plan = copy.deepcopy(platform.agents[88]), look(teacher)
    lost = []

    def refuse(method, _path, _body):
        if method == "GET" and puts(platform) and not lost:
            lost.append(without_5(platform.agents[88]))
            return None if is_known else (500, {})
    platform.refuse = refuse
    result = save_model(teacher, plan, QWEN)
    if not is_known:
        assert result["code"] == "not_sure"
        result = save_model(teacher, plan, QWEN)
    assert result["code"] == "put_back" and "school_news" in result["message"] and platform.agents[88] == before


def test_a_save_that_the_platform_did_not_store_completely_says_what(teacher, platform):  # noqa: F811
    """The new tick is not there, but the other one is gone as the student wanted it."""
    plan = look(teacher)
    nobody_knows(platform, lambda agent: agent["tools"]["mcps"][0].update(tool_filter=["web_search"]))
    ticks = {"_3": ["web_search", "send_email"]}
    assert save(teacher, plan, **ticks)["code"] == "not_sure"
    back(platform)
    result = save(teacher, plan, **ticks)
    assert result["ok"] and result["notes"] == ["平台沒有存下這些工具：send_email。"]


def test_a_save_that_changed_nothing_is_sent_again(teacher, platform):  # noqa: F811
    platform.store = lambda body: {}
    plan = first_save(teacher, platform)
    assert save(teacher, plan, **SEND)["code"] == "not_applied"
    platform.store = lambda body: body
    assert save(teacher, plan, **SEND)["notes"] == [] and filters(platform)[3] == SEND["_3"]


@pytest.mark.parametrize("new_window", [False, True])
def test_another_save_after_a_good_one_keeps_both(teacher, platform, new_window):  # noqa: F811
    plan = first_save(teacher, platform)
    ticks = {"_8": ["club_posts"]}
    if new_window:
        plan = look(teacher)
    else:
        ticks |= SEND   # the older window still has its first change
    assert save(teacher, plan, **ticks)["notes"] == []
    assert filters(platform) == {3: SEND["_3"], 5: ["school_news"], 8: ["club_posts"]}


def test_the_older_window_can_take_its_first_change_back(teacher, platform):  # noqa: F811
    plan = first_save(teacher, platform)
    assert save(teacher, plan, _8=["club_posts"])["notes"] == []
    assert filters(platform) == {3: OLD_NAMES, 5: ["school_news"], 8: ["club_posts"]}


def test_what_the_student_takes_away_now_is_not_lost(teacher, platform):  # noqa: F811
    plan = first_save(teacher, platform, without_5)
    assert save(teacher, plan, **SEND, _5=[])["notes"] == [] and filters(platform) == {3: SEND["_3"]}


def test_the_model_can_come_after_the_tools(teacher, platform):  # noqa: F811
    plan = first_save(teacher, platform)
    assert teacher.answer(plan, "save", changes={"model": QWEN, "tools": {"3": SEND["_3"]}})["notes"] == []
    assert now(platform) == (6, "qwen") and filters(platform)[3] == SEND["_3"]


def test_another_save_after_a_bad_one_puts_back_what_was_before_the_first(teacher, platform):  # noqa: F811
    before = copy.deepcopy(platform.agents[88])
    plan = first_save(teacher, platform)
    sick_with(platform, "send_email")
    assert save(teacher, plan, **SEND, _8=["club_posts"])["code"] == "put_back" and platform.agents[88] == before


def test_two_unknown_ends_in_one_window(teacher, platform):  # noqa: F811
    plan = first_save(teacher, platform)
    nobody_knows(platform)
    assert save(teacher, plan, **SEND, _8=["club_posts"])["code"] == "not_sure"
    back(platform)
    assert save(teacher, plan, _8=["club_posts"])["notes"] == []   # the changes still count from when it opened
    assert filters(platform) == {3: OLD_NAMES, 5: ["school_news"], 8: ["club_posts"]}


# --- each other window: it says what is missing, and undoes nothing


def the_default(agent):
    agent.pop("provider_id"), agent.pop("model_name")


@pytest.mark.parametrize("first", [SEND, None])   # None: the save of the model
def test_a_tool_that_somebody_takes_away_later_stays_away(teacher, platform, first):  # noqa: F811
    plan = look(teacher)
    nobody_knows(platform)
    assert (save(teacher, plan, **first) if first else save_model(teacher, plan, QWEN))["code"] == "not_sure"
    back(platform)
    assert note(teacher) is None
    without_5(platform.agents[88])
    plan = look(teacher)
    assert plan["agent"]["unknown_save"] == "上次儲存的時候，VCStage 沒有看到結果。這些原來有，現在沒有：school_news。要用的話，請在這裡再選一次，再儲存。"
    assert save(teacher, plan, _8=["club_posts"])["notes"] == []
    assert 5 not in filters(platform) and note(teacher) is None   # a save that ended well


def test_the_default_that_somebody_chooses_later_stays(teacher, platform):  # noqa: F811
    first_save(teacher, platform)
    the_default(platform.agents[88])
    plan = look(teacher)
    assert "現在沒有：模型。" in plan["agent"]["unknown_save"]
    assert save(teacher, plan, _8=["club_posts"])["notes"] == [] and now(platform) == (None, None)


@pytest.mark.parametrize("model", [False, True])
def test_a_later_health_problem_is_not_from_the_old_save(teacher, platform, model):  # noqa: F811
    plan = look(teacher)
    nobody_knows(platform)
    assert (save_model(teacher, plan, QWEN) if model else save(teacher, plan, **SEND))["code"] == "not_sure"
    after = copy.deepcopy(platform.agents[88])
    platform.refuse = lambda _method, path, _body: (400, {}) if path.endswith("/health") else None
    result = save(teacher, look(teacher), _8=["club_posts"])
    assert result["ok"] and "還是不能聊天" in result["notes"][0]
    assert (filters(platform)[3], now(platform)) == (after["tools"]["mcps"][0]["tool_filter"], (after["provider_id"], after["model_name"]))


@pytest.mark.parametrize("change, words", [
    (lambda agent: agent["tools"].pop("api_servers"), "API 工具"), (lambda agent: agent.pop("instruction"), "個性"),
    (lambda agent: agent["tools"]["mcps"][0].pop("require_confirmation"), "MCP 3 的設定")])
def test_what_the_window_cannot_change_leads_to_agent_builder(teacher, platform, change, words):  # noqa: F811
    first_save(teacher, platform, change)
    assert f"現在沒有：{words}。要用的話，請到 Agent Builder 加回去。" in note(teacher)


def test_what_the_student_took_away_is_not_in_the_note(teacher, platform):  # noqa: F811
    plan = look(teacher)
    nobody_knows(platform)
    assert save(teacher, plan, _3=["web_search"], _5=[])["code"] == "not_sure"
    back(platform)
    assert note(teacher) is None


def test_a_plan_that_is_too_old_does_not_go_on_with_it(teacher, platform):  # noqa: F811
    plan = first_save(teacher, platform, without_5)
    server.STATE.agents._clock = lambda: time.monotonic() + 601
    assert save(teacher, plan, **SEND)["code"] == "plan_old" and len(puts(platform)) == 1
    assert "school_news" in note(teacher)


def test_the_note_is_there_after_another_login_and_only_for_this_account_and_agent(teacher, platform):  # noqa: F811
    add(platform, 90, "other")
    plan = look(teacher)
    nobody_knows(platform, without_5, 401)
    result = save(teacher, plan, **SEND)
    assert result["code"] == "login_ended" and "請再登入，再打開這個 agent 看一次。" in result["message"]
    back(platform)
    login_again(platform, "other@example.com")
    assert note(teacher) is None
    login_again(platform)
    assert "school_news" in note(teacher) and note(teacher, agent_id=90) is None


def test_only_the_last_unknown_save_counts(teacher, platform):  # noqa: F811
    first_save(teacher, platform, without_5)
    plan = look(teacher)
    nobody_knows(platform)
    assert save(teacher, plan, _8=["club_posts"])["code"] == "not_sure"
    back(platform)
    assert note(teacher) is None


def test_a_save_that_changed_nothing_keeps_the_note(teacher, platform):  # noqa: F811
    first_save(teacher, platform, without_5)
    platform.failures["PUT", "/agents/88"] = (403, {})
    assert save(teacher, look(teacher), _8=["club_posts"])["code"] == "no_right" and "school_news" in note(teacher)


# --- somebody else changed it too


def another_person(agent):
    without_5(agent)
    agent["tools"]["mcps"].append({"mcp_id": 8, "tool_filter": ["club_posts"]})


def test_the_change_of_another_person_is_a_conflict_and_what_is_gone_is_said(teacher, platform):  # noqa: F811
    plan = first_save(teacher, platform, another_person)
    theirs = copy.deepcopy(platform.agents[88])
    result = save(teacher, plan, _3=["web_search"])
    assert (result["code"], len(puts(platform)), platform.agents[88]) == ("platform_moved", 1, theirs)
    assert "school_news" in result["plan"]["agent"]["unknown_save"]
    assert save(teacher, result["plan"], _3=["web_search"])["notes"] == []   # 用我改的
    assert filters(platform) == {3: ["web_search"], 8: ["club_posts"]} and note(teacher) is None


@pytest.mark.parametrize("theirs", [
    lambda agent: agent["tools"]["mcps"][1].update(tool_filter=["school_menu"]), lambda agent: agent.update(QWEN), the_default,
    lambda agent: agent["tools"]["mcps"][0]["tool_filter"].append("list_my_tools")])
def test_each_change_of_another_person_is_a_conflict(teacher, platform, theirs):  # noqa: F811
    plan = first_save(teacher, platform, theirs)
    after = copy.deepcopy(platform.agents[88])
    assert save(teacher, plan, **SEND)["code"] == "platform_moved" and platform.agents[88] == after


@pytest.mark.parametrize("theirs", [
    lambda agent: agent["tools"].update(api_servers=[{"api_server_id": 6}]), lambda agent: agent["tools"].update(agents=[87])])
def test_other_tools_of_another_person_are_not_undone(teacher, platform, theirs):  # noqa: F811
    plan = first_save(teacher, platform, theirs)
    after = copy.deepcopy(platform.agents[88])
    assert save(teacher, plan, **SEND)["code"] == "platform_moved" and platform.agents[88] == after


def test_the_default_that_the_student_chose_is_not_from_somebody_else(teacher, platform):  # noqa: F811
    plan = look(teacher)
    nobody_knows(platform)
    assert save_model(teacher, plan, DEFAULT)["code"] == "not_sure"
    back(platform)
    assert save_model(teacher, plan, DEFAULT)["notes"] == [] and len(puts(platform)) == 1


def test_a_field_that_the_platform_adds_is_not_another_person(teacher, platform):  # noqa: F811
    before = copy.deepcopy(platform.agents[88])

    def change(agent):
        without_5(agent)
        agent["tools"].update(updated_at="now", api_servers=[{**one, "name": "x"} for one in agent["tools"]["api_servers"]])
    plan = first_save(teacher, platform, change)
    assert save(teacher, plan, **SEND)["code"] == "put_back" and platform.agents[88] == before


@pytest.mark.parametrize("empty", [{}, {"mcps": [{"mcp_id": 3}]}])
def test_an_agent_that_got_its_first_tools(teacher, platform, empty):  # noqa: F811
    """VCStage sent nothing for what is there now, so it is from somebody else."""
    platform.agents[88]["tools"] = copy.deepcopy(empty)
    plan = look(teacher)
    nobody_knows(platform, lambda agent: agent["tools"].update(mcps=[{"mcp_id": 3, "tool_filter": ["web_search"]}]))
    assert save(teacher, plan, _8=["club_posts"])["code"] == "not_sure"
    back(platform)
    assert save(teacher, plan, _8=["club_posts"])["code"] == "platform_moved"


# --- the login or the right ends before the old settings are back


def fails_while_putting_back(platform, status, methods):  # noqa: F811
    """send_email makes the agent sick. Then the calls that put the old settings back get this status."""
    def more(method):
        is_second = len(puts(platform)) >= 2
        return (status, {}) if is_second and method in methods else None
    sick_with(platform, "send_email", more)


@pytest.mark.parametrize("methods, words", [(("PUT", "GET"), "還沒有放回原來的設定"), (("PUT",), "還沒有放回原來的設定"), (("GET",), "不知道有沒有放回")])
def test_a_login_that_ended_before_the_old_settings_are_back(teacher, platform, methods, words):  # noqa: F811
    plan = look(teacher)
    fails_while_putting_back(platform, 401, methods)
    result = save(teacher, plan, _3=["web_search", "send_email"])
    assert result["code"] == "login_ended" and words in result["message"] and "換了以後它不能聊天" in result["message"]
    assert "請再登入，再打開這個 agent 看一次。" in result["message"] and "儲存" not in result["message"]
    assert server.STATE.client is None
    login_again(platform)
    sick_with(platform, "send_email")
    is_back = methods == ("GET",)
    assert note(teacher) == (None if is_back else "上次儲存的時候，換了以後它不能聊天。VCStage 沒有看到原來的設定放回去，現在的也和原來的不一樣。"
                                                  "原來的是：有勾 old_tool，沒有勾 send_email。請在這裡換回來，再儲存。")
    assert save(teacher, look(teacher), _3=OLD_NAMES)["notes"] == [] and note(teacher) is None


def test_the_same_window_goes_on_with_putting_them_back(teacher, platform):  # noqa: F811
    """The student logged in again in another tab."""
    before, plan = copy.deepcopy(platform.agents[88]), look(teacher)
    fails_while_putting_back(platform, 401, ("PUT", "GET"))
    assert save(teacher, plan, **SEND)["code"] == "login_ended"
    login_again(platform)
    sick_with(platform, "send_email")
    assert save(teacher, plan, **SEND)["code"] == "put_back" and platform.agents[88] == before


@pytest.mark.parametrize("number, model, words", [(88, QWEN, "模型 model"), (86, QWEN, "模型用 Space 的預設")])
def test_an_old_model_that_is_not_back_is_named(teacher, platform, number, model, words):  # noqa: F811
    plan = look(teacher, agent_id=number)

    def refuse(method, path, _body):
        if path.endswith("/health"):
            return (400, {}) if now(platform, number) == (6, "qwen") else None
        return (401, {}) if method == "PUT" and len(puts(platform)) == 2 else None
    platform.refuse = refuse
    assert save_model(teacher, plan, model)["code"] == "login_ended"
    login_again(platform)
    back(platform)
    assert f"原來的是：{words}。" in note(teacher, agent_id=number)


def test_lost_settings_that_are_not_back_are_named(teacher, platform):  # noqa: F811
    plan = look(teacher)

    def refuse(method, _path, _body):
        if method == "GET" and len(puts(platform)) == 1:
            without_5(platform.agents[88])
            platform.agents[88]["tools"].pop("api_servers", None)
        return (401, {}) if method == "PUT" and len(puts(platform)) == 2 else None
    platform.refuse = refuse
    assert save(teacher, plan, **SEND)["code"] == "login_ended"
    login_again(platform)
    back(platform)
    assert "有勾 school_news" in note(teacher) and "現在沒有：API 工具。要用的話，請到 Agent Builder 加回去。" in note(teacher)


@pytest.mark.parametrize("methods, words", [(("PUT", "GET"), "不能改這個 agent"), (("PUT",), "不能改這個 agent"), (("GET",), "不能讀這個 agent")])
def test_an_account_without_the_right_to_put_them_back(teacher, platform, methods, words):  # noqa: F811
    plan = look(teacher)
    fails_while_putting_back(platform, 403, methods)
    result = save(teacher, plan, **SEND)
    assert result["code"] == "stuck" and words in result["message"] and "登入" not in result["message"]


@pytest.mark.parametrize("status", [401, 403])
def test_old_settings_that_are_back_after_all_are_put_back(teacher, platform, status):  # noqa: F811
    before = copy.deepcopy(platform.agents[88])

    def more(method):
        if method == "PUT" and len(puts(platform)) == 2:
            platform.agents[88].update(copy.deepcopy(before))
            return status, {}
    sick_with(platform, "send_email", more)
    result = save(teacher, look(teacher), **SEND)
    assert (result["code"], result["message"]) == ("put_back", "沒有換：換了以後它不能聊天，所以放回原來的設定。")


def test_old_settings_that_nobody_could_read_are_in_the_note(teacher, platform):  # noqa: F811
    plan = look(teacher)
    fails_while_putting_back(platform, 500, ("PUT", "GET"))
    assert save(teacher, plan, **SEND)["code"] == "stuck"
    back(platform)
    assert "原來的是：沒有勾 send_email。" in note(teacher)


# --- a window that was open already, and a put-back that did not work


def test_a_window_that_did_not_show_the_note_shows_it_before_it_saves(teacher, platform):  # noqa: F811
    other = look(teacher)
    first_save(teacher, platform, lambda agent: agent.pop("instruction"))
    platform.agents[88]["tools"]["mcps"][0]["tool_filter"] = list(OLD_NAMES)   # the other window sees no other difference
    result = save(teacher, other, _8=["club_posts"])
    assert (result["code"], len(puts(platform))) == ("platform_moved", 1) and "個性" in result["plan"]["agent"]["unknown_save"]
    assert save(teacher, result["plan"], _8=["club_posts"])["notes"] == [] and note(teacher) is None


def test_another_window_saves_as_usual_when_nothing_is_missing(teacher, platform):  # noqa: F811
    first_save(teacher, platform)
    assert save(teacher, look(teacher), _8=["club_posts"])["notes"] == []


def refuses(platform):  # noqa: F811
    platform.failures["PUT", "/agents/88"] = (403, {})
    return "no_right"


def cannot_chat(platform):  # noqa: F811
    sick_with(platform, "club_posts")
    return "put_back"


@pytest.mark.parametrize("second", [refuses, cannot_chat])
@pytest.mark.parametrize("third, after", [({**SEND, "_8": ["club_posts"]}, SEND["_3"]), ({"_8": ["club_posts"]}, OLD_NAMES)])
def test_a_press_after_a_second_one_that_changed_nothing(teacher, platform, second, third, after):  # noqa: F811
    plan = first_save(teacher, platform)
    code = second(platform)
    assert save(teacher, plan, **SEND, _8=["club_posts"])["code"] == code
    platform.failures.clear()
    back(platform)
    assert save(teacher, plan, **third)["notes"] == []
    assert filters(platform) == {3: after, 5: ["school_news"], 8: ["club_posts"]}


def test_a_press_after_two_unknown_ones_and_a_put_back(teacher, platform):  # noqa: F811
    plan = first_save(teacher, platform)
    nobody_knows(platform)
    save(teacher, plan, **SEND, _8=["club_posts"])   # stored too, and it cannot chat with that
    back(platform)
    cannot_chat(platform)
    assert save(teacher, plan, **SEND, _8=["club_posts"])["code"] == "put_back" and filters(platform)[3] == SEND["_3"]
    platform.failures.clear()
    back(platform)
    assert save(teacher, plan, _8=["club_posts"])["ok"]
    assert filters(platform) == {3: OLD_NAMES, 5: ["school_news"], 8: ["club_posts"]}


@pytest.mark.parametrize("theirs", [lambda tools: tools.update(api_servers=[{"api_server_id": 6}]), lambda tools: tools["mcps"].pop(1)])
def test_a_change_of_somebody_after_the_second_press_is_a_conflict(teacher, platform, theirs):  # noqa: F811
    plan = first_save(teacher, platform)
    refuses(platform)
    save(teacher, plan, **SEND, _8=["club_posts"])
    platform.failures.clear()
    theirs(platform.agents[88]["tools"])
    after = copy.deepcopy(platform.agents[88])
    assert save(teacher, plan, **SEND, _8=["club_posts"])["code"] == "platform_moved" and platform.agents[88] == after


def stuck(teacher, platform, status):  # noqa: F811
    fails_while_putting_back(platform, status, ("PUT",))
    assert save(teacher, look(teacher), **SEND)["code"] == "stuck"
    back(platform)


@pytest.mark.parametrize("status", [500, 403])
def test_old_settings_that_did_not_go_back_are_in_each_later_window(teacher, platform, status):  # noqa: F811
    stuck(teacher, platform, status)
    for _ in range(2):
        assert "原來的是：沒有勾 send_email。" in note(teacher)
    assert save(teacher, look(teacher), _8=["club_posts"])["ok"] and note(teacher) is None


@pytest.mark.parametrize("seen_by", ["a window", "a save"])
def test_old_settings_that_are_back_end_the_note(teacher, platform, seen_by):  # noqa: F811
    plan = look(teacher)
    stuck(teacher, platform, 500)
    platform.agents[88]["tools"]["mcps"][0]["tool_filter"] = list(OLD_NAMES)   # repaired in Agent Builder
    if seen_by == "a window":
        assert note(teacher) is None
    else:
        refuses(platform)
        assert save(teacher, plan, _8=["club_posts"])["code"] == "no_right"
        platform.failures.clear()
    platform.agents[88]["tools"]["mcps"][0]["tool_filter"] = ["web_search"]
    assert note(teacher) is None


# --- one tool name in more than one MCP


@pytest.mark.parametrize("before, ticks, is_ticked, words", [
    (["web_search"], {"_8": ["web_search"]}, True, "沒有勾 「社團公告板」的 web_search"),
    (["web_search", "old_tool"], {"_3": ["old_tool"], "_8": ["club_posts"]}, False, "有勾 「vans-mcp」的 web_search，沒有勾 club_posts")])
def test_the_note_says_which_mcp_when_two_have_the_same_tool(teacher, platform, before, ticks, is_ticked, words):  # noqa: F811
    """is_ticked: MCP 8 has the tool in the agent. Else it only offers it."""
    platform.mcp_tools[8] = ["club_posts", "web_search"]
    platform.agents[88]["tools"]["mcps"][0]["tool_filter"] = before
    old, plan = copy.deepcopy(platform.agents[88]), look(teacher)

    def refuse(method, path, _body):
        if path.endswith("/health") and 8 in filters(platform):
            return 400, {}
        return (500, {}) if method == "PUT" and len(puts(platform)) == 2 else None
    platform.refuse = refuse
    assert save(teacher, plan, **ticks)["code"] == "stuck"
    assert ("web_search" in filters(platform)[8]) == is_ticked
    for _ in range(2):
        assert f"原來的是：{words}。" in note(teacher)
    assert save(teacher, plan, **ticks)["code"] == "put_back" and platform.agents[88] == old   # the same window still knows it
    assert note(teacher) is None


def test_an_mcp_whose_tools_the_platform_does_not_say_is_not_the_old_one(teacher, platform):  # noqa: F811
    stuck(teacher, platform, 500)
    platform.agents[88]["tools"]["mcps"][0]["tool_filter"] = list(OLD_NAMES)
    platform.agents[88]["tools"]["mcps"].append({"mcp_id": 8})
    for _ in range(2):
        assert "原來的是：沒有勾 「社團公告板」的工具。" in note(teacher)


def test_a_missing_tool_that_two_mcps_had_is_named_for_each(teacher, platform):  # noqa: F811
    platform.agents[88]["tools"]["mcps"].append({"mcp_id": 8, "tool_filter": ["web_search", "club_posts"]})

    def change(agent):
        for one in agent["tools"]["mcps"]:
            one["tool_filter"] = [name for name in one["tool_filter"] if name != "web_search"]
    plan = first_save(teacher, platform, change)
    assert "現在沒有：「vans-mcp」的 web_search、「社團公告板」的 web_search。要用的話，請在這裡再選一次，再儲存。" in note(teacher)
    result = save(teacher, plan, **SEND)
    assert result["message"] == "沒有換：平台少了它原來的設定（「vans-mcp」的 web_search、「社團公告板」的 web_search），所以放回原來的設定。"


def test_two_mcps_with_the_same_name_have_their_number(teacher, platform):  # noqa: F811
    platform.mcp_servers = [*platform.mcp_servers[:2], {**platform.mcp_servers[2], "mcp_name": "vans-mcp"}]
    platform.agents[88]["tools"]["mcps"].append({"mcp_id": 8, "tool_filter": ["web_search", "club_posts"]})
    first_save(teacher, platform, lambda agent: agent["tools"]["mcps"][2].update(tool_filter=["club_posts"]))
    assert "現在沒有：MCP 8 的 web_search。要用的話，請在這裡再選一次" in note(teacher)


# --- VCStage knew already that the agent cannot chat with the save


def known_bad(teacher, platform):  # noqa: F811
    plan = look(teacher)
    fails_while_putting_back(platform, 401, ("PUT", "GET"))
    assert save(teacher, plan, **SEND)["code"] == "login_ended"
    login_again(platform)
    back(platform)
    return plan


@pytest.mark.parametrize("ticks", [SEND, {**SEND, "_8": ["club_posts"]}])
def test_no_answer_about_the_health_does_not_make_a_bad_save_good(teacher, platform, ticks):  # noqa: F811
    before = copy.deepcopy(platform.agents[88])
    plan = known_bad(teacher, platform)
    platform.failures["GET", "/health"] = (500, {})
    result = save(teacher, plan, **ticks)
    assert (result["code"], result["message"]) == ("put_back", "沒有換：換了以後它不能聊天，所以放回原來的設定。")
    assert platform.agents[88] == before and note(teacher) is None


@pytest.mark.parametrize("ticks", [SEND, {**SEND, "_8": ["club_posts"]}])
def test_a_login_that_ends_again_does_not_make_a_bad_save_good(teacher, platform, ticks):  # noqa: F811
    before = copy.deepcopy(platform.agents[88])
    plan = known_bad(teacher, platform)
    sent = len(puts(platform))
    platform.refuse = lambda method, path, _body: (401, {}) if path.endswith("/health") or len(puts(platform)) > sent else None
    result = save(teacher, plan, **ticks)
    assert result["code"] == "login_ended" and "換了以後它不能聊天" in result["message"] and "存好了" not in result["message"]
    login_again(platform)
    back(platform)
    platform.failures["GET", "/health"] = (500, {})
    platform.agents[88]["tools"]["mcps"][0]["tool_filter"] = SEND["_3"]
    assert save(teacher, plan, **ticks)["code"] == "put_back" and platform.agents[88] == before


@pytest.mark.parametrize("ticks", [SEND, {**SEND, "_8": ["club_posts"]}])
def test_a_bad_save_that_can_chat_now_is_a_good_one(teacher, platform, ticks):  # noqa: F811
    plan = known_bad(teacher, platform)
    assert save(teacher, plan, **ticks)["notes"] == [] and note(teacher) is None
    assert filters(platform)[3] == SEND["_3"]


def test_old_settings_that_are_back_are_not_called_unhealthy(teacher, platform):  # noqa: F811
    """No answer now is not about the bad save any more."""
    plan = known_bad(teacher, platform)
    platform.agents[88]["tools"]["mcps"][0]["tool_filter"] = list(OLD_NAMES)
    platform.failures["GET", "/health"] = (500, {})
    result = save(teacher, plan, _3=OLD_NAMES)
    assert result["notes"] == ["存好了，但是平台沒有回答它能不能聊天。請和它說一句話試試看。"]


def test_lost_settings_that_are_back_do_not_say_that_it_cannot_chat(teacher, platform):  # noqa: F811
    plan = look(teacher)

    def refuse(method, _path, _body):
        if method == "GET" and len(puts(platform)) == 1:
            without_5(platform.agents[88])
        return (500, {}) if method == "PUT" and len(puts(platform)) == 2 else None
    platform.refuse = refuse
    assert save(teacher, plan, **SEND)["code"] == "stuck"
    back(platform)
    platform.agents[88]["tools"]["mcps"].append({"mcp_id": 5, "tool_filter": ["school_news"]})   # repaired in Agent Builder
    platform.failures["GET", "/health"] = (500, {})
    result = save(teacher, plan, **SEND)
    assert result["ok"] and "沒有回答" in result["notes"][0] and filters(platform)[3] == SEND["_3"]


# --- the earlier change of this window is on the platform, and the change of this press is not

BOTH = {**SEND, "_8": ["club_posts"]}
KEPT = "這次改的沒有存進去，上次存好的設定還在。"


def fails(method, path, status):
    def start(platform):  # noqa: F811
        platform.failures[method, path] = (status, {"detail": "no"})
    return start


def loses_the_request(platform):  # noqa: F811
    platform.lose_request = ("PUT", "/agents/88")


def stores_nothing(platform):  # noqa: F811
    platform.store = lambda body: {}


REFUSED = [
    (fails("PUT", "/agents/88", 401), "login_ended", f"登入過期了，{KEPT}請再登入，再改一次。"),
    (fails("PUT", "/agents/88", 403), "no_right", f"你的帳號不能改這個 agent。{KEPT}"),
    (fails("PUT", "/agents/88", 429), "too_many", KEPT),
    (fails("PUT", "/agents/88", 500), "platform_error", f"{KEPT}平台出錯了（500）。請等一下再按一次。"),
    (loses_the_request, "network", f"平台沒有回答。VCStage 看過了，{KEPT}請再按一次。"),
    (stores_nothing, "not_applied", f"平台說收到了，但是{KEPT}請等一下再按一次。"),
    (fails("GET", "/agents/88/health", 401), "login_ended", f"登入過期了，{KEPT}請再登入，再改一次。")]


@pytest.mark.parametrize("fail, code, words", REFUSED)
def test_a_second_press_that_fails_says_that_the_first_change_is_saved(teacher, platform, fail, code, words):  # noqa: F811
    plan = first_save(teacher, platform)
    after = copy.deepcopy(platform.agents[88])
    for _ in range(2):   # the second time through what the window knows
        fail(platform)
        result = save(teacher, plan, **BOTH)
        assert result["code"] == code and result["message"].startswith(words) and "什麼都沒有變" not in result["message"]
        assert platform.agents[88] == after
        login_again(platform)


@pytest.mark.parametrize("status, words", [
    (401, "登入過期了，這次改的沒有存進去，上次儲存的結果還不知道。請再登入，再改一次。"),
    (403, "你的帳號不能改這個 agent。這次改的沒有存進去，上次儲存的結果還不知道。")])
def test_a_second_press_that_cannot_read_the_agent_does_not_say_that_nothing_changed(teacher, platform, status, words):  # noqa: F811
    plan = first_save(teacher, platform)
    platform.failures["GET", "/agents/88"] = (status, {})
    assert save(teacher, plan, **BOTH)["message"] == words
    platform.failures.clear()
    login_again(platform)
    other = look(teacher)
    platform.failures["GET", "/agents/88"] = (status, {})
    assert "什麼都沒有變。" in save(teacher, other, **BOTH)["message"]   # another window did not send anything


def test_a_login_that_ended_before_a_later_press_says_it_too(teacher, platform):  # noqa: F811
    plan = first_save(teacher, platform)
    refuses(platform)
    save(teacher, plan, **BOTH)
    platform.failures["GET", "/agents/88"] = (401, {})
    assert save(teacher, plan, **BOTH)["message"] == f"登入過期了，{KEPT}請再登入，再改一次。"


@pytest.mark.parametrize("answer, code, words", [(None, "no_default", f"這個 Space 沒有預設模型，所以不能選「用 Space 的預設」。{KEPT}"),
                                                 ((401, {}), "login_ended", f"登入過期了，{KEPT}請再登入，再改一次。")])
def test_a_default_that_cannot_be_chosen_in_the_second_press(teacher, platform, answer, code, words):  # noqa: F811
    plan = first_save(teacher, platform)
    if answer:
        platform.failures["GET", "/spaces/2"] = answer
    else:
        platform.space = {"id": 2, "name": "Space"}
    result = teacher.answer(plan, "save", changes={"model": DEFAULT, "tools": {"3": SEND["_3"]}})
    assert (result["code"], result["message"]) == (code, words)


def test_only_the_second_change_goes_back(teacher, platform):  # noqa: F811
    plan = first_save(teacher, platform)
    cannot_chat(platform)
    for _ in range(2):
        assert save(teacher, plan, **BOTH)["message"] == "這次沒有換：換了以後它不能聊天，所以放回上次存好的設定。"
        assert filters(platform) == {3: SEND["_3"], 5: ["school_news"]}


def test_a_second_unknown_save_that_goes_back_leaves_the_first_one(teacher, platform):  # noqa: F811
    plan = first_save(teacher, platform)
    nobody_knows(platform)
    assert save(teacher, plan, **BOTH)["code"] == "not_sure"
    cannot_chat(platform)
    assert save(teacher, plan, **BOTH)["message"] == "這次沒有換：換了以後它不能聊天，所以放回上次存好的設定。"
    back(platform)
    refuses(platform)
    assert save(teacher, plan, **BOTH)["message"] == f"你的帳號不能改這個 agent。{KEPT}"


@pytest.mark.parametrize("is_put_back", [False, True])
def test_an_earlier_change_that_is_not_there_is_not_called_saved(teacher, platform, is_put_back):  # noqa: F811
    if is_put_back:
        plan = first_save(teacher, platform)
        sick_with(platform, "send_email")
        assert save(teacher, plan, **BOTH)["message"] == "沒有換：換了以後它不能聊天，所以放回原來的設定。"
        back(platform)
    else:
        platform.store = lambda body: {}
        plan = first_save(teacher, platform)
        platform.store = lambda body: body
    refuses(platform)
    for _ in range(2):
        assert save(teacher, plan, **BOTH)["message"] == "你的帳號不能改這個 agent。什麼都沒有變。"


def test_after_two_changes_that_are_not_there_nothing_is_called_saved(teacher, platform):  # noqa: F811
    """The first one did not arrive. The second one arrived with an unknown end, and went back."""
    platform.store = lambda body: {}
    plan = first_save(teacher, platform)
    platform.store = lambda body: body
    nobody_knows(platform)
    assert save(teacher, plan, **BOTH)["code"] == "not_sure"
    cannot_chat(platform)
    assert save(teacher, plan, **BOTH)["message"] == "沒有換：換了以後它不能聊天，所以放回原來的設定。"
    back(platform)
    refuses(platform)
    assert save(teacher, plan, **BOTH)["message"] == "你的帳號不能改這個 agent。什麼都沒有變。"


# --- the fourth review: a wrong result, or a setting that is lost without a word


def health_answers(platform, *statuses):  # noqa: F811
    """The answers of the health checks. The last one stays."""
    left = list(statuses)
    platform.refuse = lambda _method, path, _body: ((left.pop(0) if len(left) > 1 else left[0]), {}) if path.endswith("/health") else None


@pytest.mark.parametrize("answers", [(500, 500, 400), (500, 400)])   # 400 comes after the second PUT, or before it
def test_a_first_save_with_no_health_goes_back_too_when_it_is_bad(teacher, platform, answers):  # noqa: F811
    before = copy.deepcopy(platform.agents[88])
    plan = first_save(teacher, platform)
    health_answers(platform, *answers)
    assert save(teacher, plan, **BOTH)["message"] == "沒有換：換了以後它不能聊天，所以放回原來的設定。"
    assert platform.agents[88] == before and note(teacher) is None
    back(platform)
    assert save(teacher, plan, **BOTH)["notes"] == [] and filters(platform)[8] == ["club_posts"]   # the window can go on


def test_a_first_save_with_no_health_that_can_chat_later_stays(teacher, platform):  # noqa: F811
    plan = first_save(teacher, platform)
    health_answers(platform, 500, 200, 400)
    assert save(teacher, plan, **BOTH)["message"] == "這次沒有換：換了以後它不能聊天，所以放回上次存好的設定。"
    assert filters(platform) == {3: SEND["_3"], 5: ["school_news"]}


@pytest.mark.parametrize("is_refused", [False, True])
def test_a_first_save_with_no_health_is_still_open_in_the_third_press(teacher, platform, is_refused):  # noqa: F811
    """The second PUT is refused, or its end is unknown too."""
    before = copy.deepcopy(platform.agents[88])
    plan = first_save(teacher, platform)
    sent = len(puts(platform))

    def refuse(method, path, _body):
        if path.endswith("/health"):
            return 500, {}
        if is_refused:
            return (403, {}) if method == "PUT" else None
        return (500, {}) if method == "GET" and len(puts(platform)) > sent and path.endswith("/agents/88") else None
    platform.refuse = refuse
    assert save(teacher, plan, **BOTH)["code"] == ("no_right" if is_refused else "not_sure")
    health_answers(platform, 400)
    assert save(teacher, plan, **BOTH)["message"] == "沒有換：換了以後它不能聊天，所以放回原來的設定。"
    assert platform.agents[88] == before


def test_a_first_save_with_no_health_that_cannot_go_back_is_in_the_note(teacher, platform):  # noqa: F811
    plan = first_save(teacher, platform)
    sent = len(puts(platform))
    answers = [500, 500, 400]

    def refuse(method, path, _body):
        if path.endswith("/health"):
            return answers.pop(0) if len(answers) > 1 else answers[0], {}
        return (500, {}) if method == "PUT" and len(puts(platform)) > sent + 1 else None
    platform.refuse = refuse
    assert save(teacher, plan, **BOTH)["code"] == "stuck"
    assert "原來的是：沒有勾 club_posts、send_email。" in note(teacher)


@pytest.mark.parametrize("status", [401, 403])
def test_a_first_save_that_another_window_ended_is_not_called_unchanged(teacher, platform, status):  # noqa: F811
    plan = first_save(teacher, platform)
    assert save(teacher, look(teacher), _8=["club_posts"])["ok"]
    for _ in range(2):
        platform.failures["GET", "/agents/88"] = (status, {})
        assert "這次改的沒有存進去，上次儲存的結果還不知道。" in save(teacher, plan, **SEND)["message"]
        login_again(platform)
    assert filters(platform)[3] == SEND["_3"]


def test_an_mcp_that_had_no_tool_names_is_not_called_unticked(teacher, platform):  # noqa: F811
    platform.agents[88]["tools"]["mcps"].append({"mcp_id": 8})
    fails_while_putting_back(platform, 500, ("PUT",))
    assert save(teacher, look(teacher), **SEND, _8=["club_posts"])["code"] == "stuck"
    back(platform)
    said = note(teacher)
    assert "原來的是：沒有勾 send_email。" in said and "club_posts" not in said
    assert "「社團公告板」原來沒有寫用哪些工具，這裡不能換回來。請到 Agent Builder 看一下。" in said
    platform.agents[88]["tools"]["mcps"][0]["tool_filter"] = list(OLD_NAMES)
    said = note(teacher)
    assert "原來的是" not in said and "「社團公告板」原來沒有寫用哪些工具" in said
    platform.agents[88]["tools"]["mcps"][2].pop("tool_filter")
    assert note(teacher) is None


def test_the_settings_of_an_mcp_that_went_away_are_in_the_note(teacher, platform):  # noqa: F811
    """MCP 3 has 人工確認. MCP 5 has only its tools, so its tools are enough."""
    first_save(teacher, platform, lambda agent: agent["tools"].update(mcps=[]))
    said = note(teacher)
    assert "現在沒有：web_search、old_tool、school_news。要用的話，請在這裡再選一次" in said
    assert "現在沒有：MCP 3 的設定。要用的話，請到 Agent Builder 加回去。" in said and "MCP 5" not in said
