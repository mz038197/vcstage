"""The tools of an agent (docs/design/make-agent.md, section 6.4): the rules, 接上工具, and vans-mcp 全部."""

import json

import pytest
from window_project import FIELDS, folder, platform, project, row  # noqa: F401 (fixtures)

from shell import agent_files, agent_first_tools, agent_tools, server
from shell.agent_make import ALL_TOOLS_WARNING
from shell.agent_tools import merge

MY, ALL = "我的工具", "vans-mcp 全部"
MINE = ["list_my_tools", "use_my_tool"]
EVERY = [*MINE, "calendar", "send_email"]
MCP = {"id": 3, "mcp_name": "老師的工具", "url": "https://mcp.vanscoding.com/mcp"}
NOT_AUTHORIZED = {("GET", "/3/tools"): (428, {})}
DOWN = {("GET", "/3/tools"): (500, {"detail": "down"})}
CONNECT = [{"text": "接上工具", "do": "send"}, {"text": "修改", "do": "edit"}, {"text": "刪除", "do": "delete"}]


def vans(*names, **more):
    return {"mcp_id": 3, "tool_filter": list(names), **more}


# --- the rules 1 to 6


def test_an_agent_with_no_vans_mcp_gets_an_entry():
    merged = merge({"mcps": [{"mcp_id": 9}]}, 3, MINE)
    assert merged.tools == {"mcps": [{"mcp_id": 9}, vans(*MINE)]}
    assert (merged.added, merged.made_entry) == (tuple(MINE), True)


def test_the_names_of_vcstage_change_and_the_ones_of_the_student_stay():
    merged = merge({"mcps": [vans("weather", *EVERY)]}, 3, MINE, ours=EVERY)
    assert merged.tools == {"mcps": [vans("weather", *MINE)]}
    assert merged.added == tuple(MINE)


def test_a_name_that_the_student_added_is_not_of_vcstage():
    merged = merge({"mcps": [vans("calendar")]}, 3, EVERY)
    assert merged.tools == {"mcps": [vans("calendar", *MINE, "send_email")]}
    assert (merged.added, merged.made_entry) == ((*MINE, "send_email"), False)


@pytest.mark.parametrize("entry", [{"mcp_id": 3}, {"mcp_id": 3, "tool_filter": []}])
def test_an_entry_that_does_not_say_its_tools_does_not_change(entry):
    assert merge({"mcps": [entry]}, 3, MINE) is None


def test_a_tool_filter_is_never_empty():
    tools = {"mcps": [{"mcp_id": 9}, vans(*MINE)]}
    assert merge(tools, 3, [], ours=MINE, made_entry=True).tools == {"mcps": [{"mcp_id": 9}]}
    assert merge(tools, 3, [], ours=MINE, made_entry=False).tools == tools
    assert merge({}, 3, []).tools == {}


def test_everything_else_stays_as_it_is():
    tools = {"agents": [{"id": 5}], "apis": [7], "mcps": [{"mcp_id": 9, "x": 1}, vans("a", require_confirmation=True)],
             "other": {"y": 2}}
    before = json.dumps(tools)
    assert merge(tools, 3, MINE).tools == {
        **tools, "mcps": [{"mcp_id": 9, "x": 1}, vans("a", *MINE, require_confirmation=True)]}
    assert json.dumps(tools) == before


# --- an agent on the platform


class Agent:
    """An agent that this project made, and the student who gives it tools."""

    def __init__(self, project, platform, **fields):
        self.project, self.platform = project, platform
        made = project.make(**fields)
        assert made["ok"], made
        self.file, self.number, self.made = made["file"], made["agent_id"], made
        platform.sent.clear()

    @property
    def tools(self):
        return self.platform.agents[self.number].get("tools")

    @tools.setter
    def tools(self, tools):
        self.platform.agents[self.number]["tools"] = tools

    def record(self, *keys):
        record = agent_files.read_record(self.project.root, self.file)
        return tuple(record[key] for key in keys or ("mcp_id", "tool_names", "made_mcp_entry", "tools_waiting"))

    def connect(self):
        plan = self.project.plan("send", self.file)
        assert plan["window"] == "connect"
        return self.project.answer(plan, "go_on")

    def save(self, **changes):
        return self.project.answer(self.project.plan("edit", self.file), "save", fields={**FIELDS, **changes})

    def again(self):
        return self.project.answer(self.project.plan("send", self.file), "go_on")

    def sent(self):
        """The body of each PUT for this agent. Nothing else was sent."""
        assert all(method == "PUT" and path.endswith(f"/agents/{self.number}") for method, path, _ in self.platform.sent)
        return [body for _, _, body in self.platform.sent]


@pytest.fixture
def vans_mcp(platform):
    platform.mcp_servers, platform.mcp_tools = [MCP], {3: EVERY}


@pytest.fixture
def waiting(project, platform, vans_mcp):
    """Made before the student authorized vans-mcp."""
    platform.failures.update(NOT_AUTHORIZED)
    agent = Agent(project, platform)
    platform.failures.clear()
    return agent


@pytest.fixture
def connected(project, platform, vans_mcp):
    return Agent(project, platform)


@pytest.fixture
def with_all(project, platform, vans_mcp):
    return Agent(project, platform, tools=ALL)


def work():
    return agent_files.all_work(server.this_place())


def unhealthy(platform, is_bad):
    def refuse(method, path, _body):
        if path.endswith("/health") and is_bad(json.dumps(next(iter(platform.agents.values())).get("tools") or {})):
            return 400, {"error_type": "MCPConnectionError"}
    platform.refuse = refuse


# --- 接上工具


def test_after_the_authorization_the_agent_gets_my_tools(waiting):
    assert waiting.made["notes"] == [agent_tools.NOT_AUTHORIZED] and "再按「接上工具」" in agent_tools.NOT_AUTHORIZED
    shown = row(check=True)
    assert (shown["state"], shown["buttons"]) == ("tools_waiting", CONNECT)
    assert shown["notes"] == ["它可以聊天，但是還沒接上工具。請按「接上工具」。"]
    result = waiting.connect()
    assert (result["ok"], result["notes"], result["tools_waiting"]) == (True, [], False)
    assert waiting.sent() == [{"tools": {"mcps": [vans(*MINE)]}}]
    assert waiting.record() == (3, MINE, True, False) and work() == []
    assert row(check=True)["state"] == "latest"


@pytest.mark.parametrize("change, reason", [
    (lambda fake: fake.failures.update(DOWN), agent_tools.TOOLS_UNREACHABLE),
    (lambda fake: fake.mcp_tools.update({3: ["calendar"]}), agent_tools.NO_MY_TOOLS),
    (lambda fake: fake.mcp_servers.clear(), agent_tools.NO_VANS_MCP)])
def test_when_it_still_does_not_work_the_reason_is_the_new_one(waiting, platform, change, reason):
    change(platform)
    result = waiting.connect()
    assert (result["ok"], result["notes"], result["tools_waiting"]) == (True, [reason], True)
    assert waiting.sent() == [] and waiting.record() == (None, [], False, True)
    shown = row(check=True)
    assert (shown["state"], shown["notes"], shown["buttons"]) == ("tools_waiting", [reason], CONNECT)


def test_a_newer_file_is_shown_before_it_goes_out_with_the_tools(waiting, project):
    settings = agent_files.Settings(**{**FIELDS, "personality": "新的"})
    agent_files.settings_path(project.root, waiting.file).write_text(agent_files.as_text(settings), encoding="utf-8")
    plan = project.plan("send", waiting.file)
    assert (plan["window"], plan["fields"]["personality"], waiting.sent()) == ("review", "新的", [])
    assert project.answer(plan, "send")["ok"]
    assert waiting.sent() == [{"instruction": "新的"}, {"tools": {"mcps": [vans(*MINE)]}}]
    assert row(check=True)["state"] == "latest"


def test_the_window_changes_nothing(waiting, project):
    before = project.files()
    plan = project.plan("send", waiting.file)
    assert (plan["ok"], plan["window"], plan["name"], plan["kind"]) == (True, "connect", "海盜店長", "update")
    assert project.files() == before and waiting.sent() == []


def test_an_agent_that_somebody_changed_on_the_platform_gets_nothing(waiting, project, platform):
    plan = project.plan("send", waiting.file)
    platform.agents[waiting.number]["instruction"] = "組員改的"
    before = project.files()
    assert project.answer(plan, "go_on")["code"] == "platform_moved"
    assert project.files() == before and waiting.sent() == []


def test_an_interruption_does_not_forget_what_vcstage_added(waiting, platform):
    def refuse(method, _path, _body):
        if method == "PUT":
            platform.failures["GET", f"/agents/{waiting.number}"] = (500, {})
    platform.refuse = refuse
    assert waiting.connect()["code"] == "not_sure"
    platform.failures.clear()
    platform.failures.update(NOT_AUTHORIZED)   # the tools are there, so nobody needs the list
    assert row(check=False)["state"] == "tools_waiting"
    assert waiting.connect()["notes"] == []
    assert waiting.record() == (3, MINE, True, False) and len(waiting.sent()) == 1


# --- the merge on the platform


def test_the_tools_of_the_student_stay(waiting):
    waiting.tools = {"agents": [{"id": 5}], "mcps": [{"mcp_id": 9}, vans("calendar", "list_my_tools")]}
    assert waiting.connect()["notes"] == []
    assert waiting.tools == {"agents": [{"id": 5}], "mcps": [{"mcp_id": 9}, vans("calendar", *MINE)]}
    assert waiting.record() == (3, ["use_my_tool"], False, False)


def test_an_entry_with_no_names_is_not_changed_and_nothing_waits(waiting):
    waiting.tools = {"mcps": [{"mcp_id": 3}]}
    result = waiting.connect()
    assert (result["notes"], result["tools_waiting"]) == ([agent_tools.TOOLS_UNCLEAR], False)
    assert waiting.sent() == [] and waiting.record() == (None, [], False, False)


def test_a_student_who_added_the_same_tools_has_them_connected(waiting):
    waiting.tools = {"mcps": [vans(*MINE)]}
    assert waiting.connect()["notes"] == []
    assert waiting.sent() == [] and waiting.record() == (3, [], False, False)
    assert row(check=False)["notes"] == []


def test_tools_that_get_lost_are_put_back_once(waiting, platform):
    waiting.tools = {"mcps": [{"mcp_id": 9, "tool_filter": ["weather", "news"]}]}
    platform.store = lambda item: {"tools": {"mcps": item["tools"]["mcps"][1:]}}   # each time the first one is lost
    result = waiting.connect()
    assert "少了它原來的工具：weather、news" in result["notes"][0] and "現在還少：weather、news" in result["notes"][0]
    assert len(waiting.sent()) == 2 and result["tools_waiting"]


def test_tools_that_were_not_stored_wait(waiting, platform):
    platform.store = lambda item: {}
    result = waiting.connect()
    assert (result["notes"], result["tools_waiting"]) == ([agent_tools.TOOLS_NOT_STORED], True)
    assert waiting.record() == (None, [], False, True)


def test_a_put_with_an_error_shows_the_details(waiting, platform):
    platform.failures["PUT", f"/agents/{waiting.number}"] = (500, {"detail": "down"})
    result = waiting.connect()
    assert (result["notes"], result["tools_waiting"]) == ([agent_tools.TOOLS_UNREACHABLE], True)
    assert result["details"]["platform_says"] == "down"


# --- health


def test_tools_that_break_the_agent_go_back_to_the_ones_from_before(waiting, platform):
    before = {"mcps": [vans("calendar")]}
    waiting.tools = before
    unhealthy(platform, lambda tools: "use_my_tool" in tools)
    result = waiting.connect()
    assert (result["notes"], result["tools_waiting"]) == ([agent_tools.TOOLS_TAKEN_OUT], True)
    assert waiting.tools == before and waiting.record() == (None, [], False, True)


def test_tools_that_cannot_be_taken_out(waiting, platform):
    unhealthy(platform, lambda tools: "use_my_tool" in tools)
    platform.store = lambda item: {} if item["tools"] == {"mcps": []} else item
    assert waiting.connect()["code"] == "tools_stuck"
    waiting.tools = {"mcps": []}   # the student took them out in Agent Builder
    platform.sent.clear()
    assert waiting.connect()["notes"] == [agent_tools.TOOLS_TAKEN_OUT]
    assert waiting.sent() == [] and work() == []


def test_an_agent_that_was_not_healthy_before_keeps_the_tools(waiting, platform):
    unhealthy(platform, lambda tools: True)
    result = waiting.connect()
    assert (result["notes"], result["tools_waiting"]) == ([agent_tools.STILL_UNHEALTHY], False)
    assert waiting.tools == {"mcps": [vans(*MINE)]}


def test_a_health_check_with_no_answer_keeps_the_tools(waiting, platform):
    platform.failures["GET", "/health"] = (500, {})
    assert waiting.connect()["notes"] == [agent_tools.HEALTH_UNKNOWN]
    assert waiting.tools == {"mcps": [vans(*MINE)]}


# --- vans-mcp 全部


def test_a_new_agent_with_all_tools_has_each_name(with_all):
    assert with_all.made["notes"] == []
    assert with_all.tools == {"mcps": [vans(*EVERY)]}
    assert with_all.record() == (3, EVERY, True, False)
    assert with_all.record("sent")[0]["tools"] == ALL


@pytest.mark.parametrize("failures, code", [(NOT_AUTHORIZED, "need_auth"), (DOWN, "tools_unreachable")])
def test_all_tools_without_their_list_makes_nothing(project, platform, vans_mcp, failures, code):
    platform.failures.update(failures)
    before = project.files()
    result = project.make(tools=ALL)
    assert (result["code"], result["file"]) == (code, None)
    assert project.files() == before and platform.sent == []


def test_an_update_without_a_change_of_the_tools_does_not_send_them(connected):
    assert connected.save(personality="新的")["ok"]
    assert connected.sent() == [{"instruction": "新的"}]


def test_an_update_of_a_waiting_agent_sends_its_text_also_without_the_tools(waiting, platform):
    platform.failures.update(NOT_AUTHORIZED)
    assert waiting.save(personality="新的")["notes"] == [agent_tools.NOT_AUTHORIZED]
    assert waiting.sent() == [{"instruction": "新的"}]
    platform.failures.clear()
    assert waiting.save(personality="更新的")["notes"] == []
    assert waiting.tools == {"mcps": [vans(*MINE)]}


# --- after the first tools, the platform holds the tools (ADR 0013)


def write(agent, **changes):
    """The Coding Agent changes the file."""
    settings = agent_files.Settings(**{**FIELDS, **changes})
    agent_files.settings_path(agent.project.root, agent.file).write_text(agent_files.as_text(settings), encoding="utf-8")


def file_of(agent):
    return agent_files.read_one(agent_files.settings_path(agent.project.root, agent.file)).settings


def old_record(agent, **changes):
    """The 建立記錄 of an older VCStage, in the project and on this computer."""
    record = {**agent_files.read_record(agent.project.root, agent.file), **changes}
    record.pop("first_tools", None)
    path = agent_files.record_path(agent.project.root, agent.file)
    path.write_text(json.dumps(record), encoding="utf-8")
    agent_files.put_made(server.this_place(), agent.file, record)


@pytest.mark.parametrize("tools", [
    {"mcps": [vans("use_my_tool")]}, {"mcps": [vans(*EVERY), {"mcp_id": 9, "tool_filter": ["weather"]}]}, {"mcps": []},
    {"mcps": [{"mcp_id": 3}]}, None], ids=["fewer", "more", "none", "unclear", "null"])
def test_other_tools_on_the_platform_are_no_difference_and_stay(connected, project, tools):
    connected.tools = tools
    assert (row()["state"], row()["notes"]) == ("latest", [])
    assert project.plan("send", connected.file)["window"] == "equal"
    write(connected, personality="新的")
    assert row()["state"] == "changed"
    plan = project.plan("send", connected.file)
    assert plan["window"] == "review" and "tools" not in {**plan["fields"], **plan["before"]}
    assert project.answer(plan, "send", fields={"tools": ALL})["ok"]
    assert connected.save(personality="更新的")["ok"]
    assert connected.sent() == [{"instruction": "新的"}, {"instruction": "更新的"}]
    assert connected.tools == tools and file_of(connected).tools == MY


def test_a_new_line_of_the_tools_is_not_a_change_after_the_first_tools(connected, project):
    write(connected, tools=ALL)
    assert row(check=False)["state"] == row()["state"] == "latest"
    assert project.plan("edit", connected.file)["unsent"] is False
    assert project.answer(project.plan("send", connected.file), "go_on")["unchanged"]
    assert connected.sent() == [] and connected.record("sent")[0]["tools"] == MY


def test_the_window_of_the_change_has_no_tools_and_keeps_the_line_of_the_file(connected, project):
    write(connected, tools=ALL)
    plan = project.plan("edit", connected.file)
    assert set(plan["fields"]) == {"name", "purpose", "personality"} and plan["notes"] == []
    assert project.answer(plan, "save", fields={**plan["fields"], "personality": "新的"})["ok"]
    assert (file_of(connected).tools, file_of(connected).personality) == (ALL, "新的")
    assert connected.sent() == [{"instruction": "新的"}] and row()["state"] == "latest"


def test_a_line_of_the_tools_that_changes_while_the_student_types_is_kept(connected, project):
    plan = project.plan("edit", connected.file)
    write(connected, tools=ALL)
    assert project.answer(plan, "save", fields={**plan["fields"], "personality": "新的"})["ok"]
    assert (file_of(connected).tools, file_of(connected).personality) == (ALL, "新的")


def test_the_first_tools_are_the_ones_of_the_file_while_they_wait(waiting, project):
    write(waiting, tools=ALL)
    assert row()["state"] == "tools_waiting"
    plan = project.plan("edit", waiting.file)
    assert (plan["notes"], plan["unsent"]) == ([ALL_TOOLS_WARNING], True)
    assert project.answer(plan, "save", fields=plan["fields"])["notes"] == []
    assert waiting.tools == {"mcps": [vans(*EVERY)]} and waiting.record("sent")[0]["tools"] == ALL
    assert row()["state"] == "latest"


def test_another_line_after_an_interruption_takes_out_what_vcstage_added(waiting, project, platform):
    """The first PUT arrived, and nobody could read it. Then the file says 我的工具 again."""
    waiting.tools = {"mcps": [vans("calendar")]}   # of the student
    write(waiting, tools=ALL)

    def refuse(method, _path, _body):
        if method == "PUT":
            platform.failures["GET", f"/agents/{waiting.number}"] = (500, {})
    platform.refuse = refuse
    assert waiting.save()["code"] == "not_sure"
    platform.failures.clear()
    platform.refuse = lambda *_: None
    write(waiting, tools=MY)
    assert waiting.save()["ok"] and row()["state"] == "latest"
    assert waiting.tools == {"mcps": [vans("calendar", *MINE)]}


def test_a_preview_can_choose_the_first_tools_while_they_wait(waiting, project):
    write(waiting, personality="新的")
    plan = project.plan("send", waiting.file)
    assert (plan["window"], plan["fields"]["tools"]) == ("review", MY)
    assert project.answer(plan, "send", fields={"tools": ALL})["ok"]
    assert waiting.tools == {"mcps": [vans(*EVERY)]} and file_of(waiting).tools == ALL


def test_an_unclear_vans_mcp_ends_it_also_when_it_gets_clear_later(waiting, project):
    waiting.tools = {"mcps": [{"mcp_id": 3}]}
    assert waiting.connect()["notes"] == [agent_tools.TOOLS_UNCLEAR]
    assert (row()["state"], row()["notes"]) == ("latest", [agent_tools.TOOLS_UNCLEAR])
    waiting.tools = {"mcps": [vans("calendar")]}
    assert waiting.save(personality="新的")["ok"]
    assert waiting.sent() == [{"instruction": "新的"}]


def test_a_part_of_the_first_tools_still_waits(waiting, platform):
    platform.store = lambda item: {"tools": {"mcps": [vans("use_my_tool")]}}
    assert waiting.connect()["tools_waiting"] and waiting.record() == (3, ["use_my_tool"], True, True)
    platform.store = lambda item: item
    assert row()["state"] == "tools_waiting" and waiting.connect()["notes"] == []
    assert waiting.tools == {"mcps": [vans("use_my_tool", "list_my_tools")]}


@pytest.mark.parametrize("record, state", [
    ({}, "connected"),
    ({"mcp_id": None, "tool_names": [], "made_mcp_entry": False}, "unclear"),
    ({"tools_waiting": True}, "connected"),   # another choice did not work, and the agent kept the tools from before
    ({"mcp_id": None, "tool_names": [], "made_mcp_entry": False, "tools_waiting": True}, "waiting")])
def test_the_record_of_an_older_vcstage(connected, project, record, state):
    old_record(connected, **record)
    connected.tools = {"mcps": []}
    assert agent_first_tools.state(agent_files.read_record(project.root, connected.file)) == state
    assert row()["state"] == ("tools_waiting" if state == "waiting" else "latest")
    assert connected.save(personality="新的")["ok"]
    assert connected.tools == {"mcps": [vans(*MINE)] if state == "waiting" else []}
    assert row()["state"] == "latest"


def test_an_older_vcstage_connected_the_tools_of_a_new_record():
    record = {"mcp_id": 3, "tool_names": MINE, "tools_waiting": False, "first_tools": "waiting"}
    assert agent_first_tools.state(record) == "connected"


def test_git_cannot_bring_the_first_tools_back(waiting, project):
    path = agent_files.record_path(project.root, waiting.file)
    old = path.read_bytes()
    assert waiting.connect()["ok"]
    waiting.tools = {"mcps": []}   # the student took them away
    path.write_bytes(old)
    assert row(check=False)["state"] == row()["state"] == "latest"
    assert waiting.save(personality="新的")["ok"] and waiting.tools == {"mcps": []}


def test_other_tools_that_the_student_saved_end_it(waiting, project, platform):
    plan = project.plan("send", waiting.file)
    waiting.tools = {"mcps": [vans("calendar")]}
    agent_files.end_first_tools(server.this_place(), 2, waiting.number)
    assert (row()["state"], row()["notes"]) == ("latest", [])
    assert project.answer(plan, "go_on")["code"] == "plan_old"   # a window that was still open
    assert waiting.save(personality="新的")["ok"]
    assert waiting.sent() == [{"instruction": "新的"}] and waiting.tools == {"mcps": [vans("calendar")]}


def test_the_end_forgets_a_half_done_connection(waiting, platform):
    def refuse(method, _path, _body):
        if method == "PUT":
            platform.failures["GET", f"/agents/{waiting.number}"] = (500, {})
    platform.refuse = refuse
    assert waiting.connect()["code"] == "not_sure" and work()
    platform.failures.clear()
    agent_files.end_first_tools(server.this_place(), 2, waiting.number)
    assert work() == [] and row(check=False)["state"] == "latest"


def test_an_agent_without_a_record_gets_none(waiting, project):
    before = project.files()
    agent_files.end_first_tools(server.this_place(), 2, 999)
    agent_files.end_first_tools(server.this_place(), 7, waiting.number)   # the same number in another Space
    assert project.files() == before


# --- what the student sees


def test_the_confirmation_of_the_student_stays_and_the_window_says_what_it_means(connected, project):
    assert project.plan("edit", connected.file)["notes"] == []
    connected.tools = {"mcps": [vans(*MINE, require_confirmation=True)]}
    assert project.plan("edit", connected.file)["notes"] == [agent_tools.NEEDS_CONFIRMATION]


def test_the_form_has_the_name_of_the_first_tool_of_the_project(project):
    assert project.plan("create")["my_tool"] is None
    (project.root / "tools").mkdir()
    (project.root / "tools" / "a_plain.py").write_text("def a_plain():\n    return 1\n", encoding="utf-8")
    (project.root / "tools" / "order_snack.py").write_text(
        'from shell import tool\n\n\n@tool("登記點心")\ndef order_snack(name: str) -> str:\n    """登記。"""\n    return name\n',
        encoding="utf-8")
    assert project.plan("create")["my_tool"] == "登記點心"
