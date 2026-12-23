"""儲存 after a save whose end nobody knows (VC-503): VCStage remembers that PUT for the agent, not only for one plan of the
window. The next save first finds out how it ended. The rules of one save are in test_agent_ticks.py."""

import copy

import pytest
from test_agent_model import QWEN, model_of, now
from test_agent_ticks import CLUB, filters, look, puts, save, sick_with, teacher  # noqa: F401  (a fixture)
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


def without_new(agent):
    agent["tools"]["mcps"][0]["tool_filter"] = list(OLD_NAMES)


def first_save(teacher, platform, change=lambda agent: None, **more):  # noqa: F811
    """A save that ends with not_sure. The plan of its window."""
    plan = look(teacher)
    nobody_knows(platform, change, **more)
    assert save(teacher, plan, **SEND)["code"] == "not_sure"
    back(platform)
    return plan


# --- the platform dropped something, and nobody else changed the agent


@pytest.mark.parametrize("again", ["the same window", "a new window"])
@pytest.mark.parametrize("ticks", [SEND, {"_8": ["club_posts"]}, {**SEND, "_8": ["club_posts"]}])
def test_another_mcp_that_went_away_comes_back(teacher, platform, again, ticks):  # noqa: F811
    before = copy.deepcopy(platform.agents[88])
    plan = first_save(teacher, platform, without_5)
    if again == "a new window":
        plan = look(teacher)
    result = save(teacher, plan, **ticks)
    assert result["code"] == "put_back" and "school_news" in result["message"]
    assert platform.agents[88] == before
    assert save(teacher, look(teacher), **SEND)["notes"] == []   # the end is known, so the next save is a usual one


@pytest.mark.parametrize("change", [lambda agent: agent["tools"].pop("api_servers"), lambda agent: agent["tools"]["mcps"][0].pop("require_confirmation"),
                                    lambda agent: agent.pop("instruction"), lambda agent: agent["tools"]["mcps"][0]["tool_filter"].remove("old_tool"),
                                    lambda agent: [agent.pop("provider_id"), agent.pop("model_name")]])
@pytest.mark.parametrize("ticks", [SEND, {"_8": ["club_posts"]}])
def test_each_setting_that_went_away_comes_back(teacher, platform, change, ticks):  # noqa: F811
    before = copy.deepcopy(platform.agents[88])
    plan = first_save(teacher, platform, change)
    assert save(teacher, plan, **ticks)["code"] == "put_back" and platform.agents[88] == before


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
    first_save(teacher, platform)
    sick_with(platform, "send_email")
    assert save(teacher, look(teacher), _8=["club_posts"])["code"] == "put_back" and platform.agents[88] == before


# --- how long VCStage remembers it


def test_it_is_remembered_after_another_login_and_only_for_this_account(teacher, platform):  # noqa: F811
    before, plan = copy.deepcopy(platform.agents[88]), look(teacher)
    nobody_knows(platform, without_5, 401)
    assert save(teacher, plan, **SEND)["code"] == "login_ended"
    back(platform)
    login_again(platform, "other@example.com")
    assert look(teacher)["agent"]["unknown_save"] is None
    login_again(platform)
    assert look(teacher)["agent"]["unknown_save"] == "ours"
    assert save(teacher, look(teacher), **SEND)["code"] == "put_back" and platform.agents[88] == before


def test_a_login_that_ended_before_the_health_check_is_not_the_end(teacher, platform):  # noqa: F811
    before, plan = copy.deepcopy(platform.agents[88]), look(teacher)
    nobody_knows(platform, status=401, where="/health")
    assert save(teacher, plan, **SEND)["code"] == "login_ended"
    login_again(platform)
    sick_with(platform, "send_email")
    assert save(teacher, look(teacher), _8=["club_posts"])["code"] == "put_back" and platform.agents[88] == before


def test_it_is_only_for_this_agent(teacher, platform):  # noqa: F811
    add(platform, 90, "other")
    first_save(teacher, platform, without_5)
    assert look(teacher, agent_id=90)["agent"]["unknown_save"] is None


def test_a_known_end_is_forgotten_and_a_later_change_stays(teacher, platform):  # noqa: F811
    plan = first_save(teacher, platform)
    assert save(teacher, plan, **SEND)["ok"] and look(teacher)["agent"]["unknown_save"] is None
    without_5(platform.agents[88])   # somebody takes it away later
    assert save(teacher, look(teacher), _8=["club_posts"])["notes"] == [] and 5 not in filters(platform)


# --- somebody else changed it too


def another_person(agent):
    without_5(agent)
    agent["tools"]["mcps"].append({"mcp_id": 8, "tool_filter": ["club_posts"]})


def test_the_change_of_another_person_is_a_conflict_and_stays_and_what_is_gone_is_said(teacher, platform):  # noqa: F811
    plan = first_save(teacher, platform, another_person)
    theirs, sent = copy.deepcopy(platform.agents[88]), len(puts(platform))
    ticks = {"_3": ["web_search"]}
    result = save(teacher, plan, **ticks)
    assert (result["code"], len(puts(platform)), platform.agents[88]) == ("platform_moved", sent, theirs)
    assert result["plan"]["agent"]["unknown_save"] == "others"
    platform.failures["PUT", "/agents/88"] = (403, {})
    assert save(teacher, result["plan"], **ticks)["code"] == "no_right"   # this changes nothing, so it is still not said
    platform.failures.clear()
    result = save(teacher, result["plan"], **ticks)   # 用我改的
    assert result["ok"] and [note for note in result["notes"] if "school_news" in note and "原來有" in note]
    assert filters(platform) == {3: ["web_search"], 8: ["club_posts"]}
    assert save(teacher, look(teacher), _8=[])["notes"] == []   # only one time


@pytest.mark.parametrize("theirs", [
    lambda agent: agent["tools"]["mcps"][1].update(tool_filter=["school_menu"]), lambda agent: agent.update(QWEN),
    lambda agent: agent["tools"]["mcps"][0]["tool_filter"].append("list_my_tools")])
def test_each_change_of_another_person_is_a_conflict(teacher, platform, theirs):  # noqa: F811
    plan = first_save(teacher, platform, theirs)
    after = copy.deepcopy(platform.agents[88])
    assert save(teacher, plan, **SEND)["code"] == "platform_moved" and platform.agents[88] == after


@pytest.mark.parametrize("theirs", [
    lambda agent: agent["tools"].update(api_servers=[{"api_server_id": 6}]), lambda agent: agent["tools"].update(agents=[87])])
def test_other_tools_of_another_person_are_not_undone(teacher, platform, theirs):  # noqa: F811
    first_save(teacher, platform, theirs)
    after = copy.deepcopy(platform.agents[88])
    result = save(teacher, look(teacher), _8=["club_posts"])
    assert result["ok"] and "原來有" in result["notes"][0]
    assert {key: platform.agents[88]["tools"].get(key) for key in ("api_servers", "agents")} == {key: after["tools"].get(key) for key in ("api_servers", "agents")}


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


def test_what_is_gone_is_also_said_when_the_login_ends_after_the_save(teacher, platform):  # noqa: F811
    first_save(teacher, platform, another_person)
    plan = look(teacher)
    nobody_knows(platform, status=401, where="/health")
    result = save(teacher, plan, _3=["web_search"])
    assert result["code"] == "login_ended" and "存好了" in result["message"] and "school_news" in result["message"]


def test_an_unknown_end_after_the_one_of_another_person_still_says_what_is_gone(teacher, platform):  # noqa: F811
    plan = first_save(teacher, platform, another_person)
    plan = save(teacher, plan, _3=["web_search"])["plan"]
    nobody_knows(platform)
    assert save(teacher, plan, _3=["web_search"])["code"] == "not_sure"
    back(platform)
    result = save(teacher, look(teacher), _3=["web_search"])
    assert result["ok"] and "school_news" in "".join(result["notes"])


# --- the login or the right ends before the old settings are back


def fails_while_putting_back(platform, status, methods):  # noqa: F811
    """send_email makes the agent sick. Then the calls that put the old settings back get this status."""
    def more(method):
        is_second = len(puts(platform)) >= 2
        return (status, {}) if is_second and method in methods else None
    sick_with(platform, "send_email", more)


@pytest.mark.parametrize("methods, words", [(("PUT", "GET"), "還沒有放回原來的設定"), (("PUT",), "還沒有放回原來的設定"), (("GET",), "不知道有沒有放回")])
def test_a_login_that_ended_before_the_old_settings_are_back(teacher, platform, methods, words):  # noqa: F811
    before, plan = copy.deepcopy(platform.agents[88]), look(teacher)
    fails_while_putting_back(platform, 401, methods)
    result = save(teacher, plan, **SEND)
    assert result["code"] == "login_ended" and words in result["message"]
    assert "換了以後它不能聊天" in result["message"] and "請再登入" in result["message"]
    assert server.STATE.client is None
    login_again(platform)
    sick_with(platform, "send_email")
    assert save(teacher, plan, **SEND)["code"] == "put_back" and platform.agents[88] == before   # the same press goes on with it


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


def test_old_settings_that_nobody_could_read_are_looked_at_by_the_next_save(teacher, platform):  # noqa: F811
    before, plan = copy.deepcopy(platform.agents[88]), look(teacher)
    fails_while_putting_back(platform, 500, ("PUT", "GET"))
    assert save(teacher, plan, **SEND)["code"] == "stuck"
    sick_with(platform, "send_email")
    assert save(teacher, look(teacher), _8=["club_posts"])["code"] == "put_back" and platform.agents[88] == before
