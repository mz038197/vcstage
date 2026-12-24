"""建立 an agent and 繼續 after an interruption (docs/design/make-agent.md, section 6), on the fake platform."""

import json
import threading

import pytest
from fake_platform import FakePlatform

from shell import agent_files, agent_list, agent_make, agent_tools
from shell.agent_tools import lost_tools, merge
from shell.project_agents import ProjectAgents

FIELDS = {"name": "海盜店長", "purpose": "用海盜的口氣和客人聊天", "personality": "你是一位海盜。\n說話要有禮貌。",
          "tools": "我的工具"}
POSTS = [("POST", "/agents"), ("POST", "/apps"), ("POST", "/attach_agent")]
MCP = {"id": 3, "mcp_name": "老師的工具", "url": "https://mcp.vanscoding.com/mcp"}
OLD_LIST = {"space_id": 2, "default": "出題老師", "agents": [
    {"name": "出題老師", "purpose": "出選擇題", "app_id": 81, "app_name": "quiz_teacher"}]}


class Project:
    def __init__(self, root, platform):
        self.root, self.platform, self.client = root, platform, platform.client()
        self.client.email = "student@example.com"
        self.old_project, self.ended, self.waits = None, [], []
        self.agents = ProjectAgents(root, lambda: self.client, lambda: self.old_project, self.ended.append,
                                    self.waits.append)

    def make(self, space_id=2, **changes):
        """建立 without a window. The press in the window is in test_make_agent_path.py."""
        return self.agents.do("create", lambda desk: agent_make.make(desk, {**FIELDS, **changes}, space_id), "make")

    def resume(self, file):
        return self.agents.do("send", lambda desk: agent_make.resume(desk, file), "make", file)

    def write_list(self, agents):
        (self.root / "agents.json").write_text(json.dumps(agents, ensure_ascii=False), encoding="utf-8")

    def list(self):
        return json.loads((self.root / "agents.json").read_text(encoding="utf-8"))

    def files(self):
        return {str(path.relative_to(self.root)): path.read_bytes() for path in self.root.rglob("*") if path.is_file()}

    def edit(self, file, **changes):
        text = agent_files.as_text(agent_files.Settings(**{**FIELDS, **changes}))
        agent_files.settings_path(self.root, file).write_text(text, encoding="utf-8")


@pytest.fixture
def platform():
    fake = FakePlatform()
    yield fake
    fake.stop()


@pytest.fixture
def project(tmp_path, platform):
    return Project(tmp_path, platform)


def open_my_tools(platform, *names):
    platform.mcp_servers = [MCP]
    platform.mcp_tools = {3: list(names) or ["list_my_tools", "use_my_tool", "calendar"]}


def sent(platform):
    return [(method, path.rsplit("/", 1)[1]) for method, path, _ in platform.sent]


def new_apps(platform):
    return [app for app in platform.apps.values() if app["id"] != 81]


def is_done(project, result):
    """The platform has one agent and one App of this work, and the project knows them."""
    [agent], [app] = project.platform.agents.values(), new_apps(project.platform)
    assert result["ok"], result
    assert (result["agent_id"], result["app_id"]) == (agent["id"], app["id"])
    assert app["parent_agent_id"] == agent["id"]
    record = agent_files.read_record(project.root, result["file"])
    assert (record["agent_id"], record["app_id"], record["space_id"]) == (agent["id"], app["id"], 2)
    place = agent_files.Place(project.client.base, project.client.email, project.root)
    assert agent_files.find_made(place, 2, result["file"])["record"] == record
    assert agent_files.all_work(place) == []
    assert agent["id"] in [entry.get("agent_id") for entry in project.list()["agents"]]
    return True


# --- 建立


def test_the_first_agent_of_a_new_project(project, platform):
    result = project.make()
    assert is_done(project, result)
    assert sent(platform) == [("POST", "agents"), ("POST", "apps"), ("POST", "attach_agent")]
    [agent] = platform.agents.values()
    assert agent["name"].startswith(result["file"] + "_")
    assert platform.sent[0][2] == {"type": "llm", "name": agent["name"], "instruction": FIELDS["personality"],
                                   "description": "海盜店長：用海盜的口氣和客人聊天"}
    assert project.list() == {"space_id": 2, "default": "海盜店長", "agents": [
        {"name": "海盜店長", "purpose": FIELDS["purpose"], "app_id": result["app_id"], "app_name": agent["name"],
         "agent_id": agent["id"], "agent_name": agent["name"]}]}
    settings = agent_files.read_all(project.root)[result["file"]].settings
    assert (settings.name, settings.personality) == (FIELDS["name"], FIELDS["personality"])
    assert project.agents.work() == {"running": None, "last": {**result, "do": "create"}}


def test_the_default_of_a_list_stays_and_an_old_entry_gets_its_agent(project, platform):
    platform.agents[70] = {"id": 70, "name": "quiz", "description": "", "instruction": "出題"}
    platform.apps[81]["parent_agent_id"] = 70
    project.write_list(OLD_LIST)
    assert project.make(space_id=None)["ok"]
    assert project.list()["default"] == "出題老師"
    assert project.list()["agents"][0] == {**OLD_LIST["agents"][0], "agent_id": 70, "agent_name": "quiz"}


@pytest.mark.parametrize("status", [401, 404, 500])
def test_an_old_entry_whose_agent_nobody_can_read_stays(project, platform, status):
    platform.failures["GET", "/parent_agent"] = (status, {})
    project.write_list(OLD_LIST)
    assert is_done(project, project.make())
    assert project.list()["agents"][0] == OLD_LIST["agents"][0]


def test_an_empty_list_gets_the_agent_and_no_default(project):
    project.write_list({"space_id": 2, "default": "", "agents": [], "later": 1})
    assert is_done(project, project.make())
    assert (project.list()["default"], project.list()["later"]) == ("", 1)


# --- 繼續


def go_on(project, first):
    """Press again. Without a file there was no half-done work."""
    assert first["ok"] is False and first["file"]
    return project.resume(first["file"])


@pytest.mark.parametrize("call", POSTS)
def test_a_post_that_worked_with_no_answer_is_found_at_once(project, platform, call):
    platform.lose_answer = call
    assert is_done(project, project.make())
    assert len([one for one in sent(platform) if one == (call[0], call[1][1:])]) == 1


@pytest.mark.parametrize("call, look", [
    (POSTS[0], ("GET", "/agents")), (POSTS[1], ("GET", "/apps"))])
def test_a_post_that_worked_is_found_at_the_next_press(project, platform, call, look):
    platform.lose_answer, platform.failures[look] = call, (500, {})
    first = project.make()
    assert (first["code"], first["retry"]) == ("not_sure", True)
    platform.lose_answer = None
    platform.failures.clear()
    assert is_done(project, go_on(project, first))


@pytest.mark.parametrize("call", POSTS)
def test_a_post_that_did_not_arrive_goes_out_again_only_at_the_next_press(project, platform, call):
    platform.lose_request = call
    first = project.make()
    assert (first["code"], first["details"]["status"]) == ("not_sure", None)
    assert len([one for one in sent(platform) if one == (call[0], call[1][1:])]) == 1
    assert project.waits == [5.0]
    platform.lose_request = None
    assert is_done(project, go_on(project, first))


@pytest.mark.parametrize("call", POSTS)
def test_a_login_that_ends_keeps_the_work(project, platform, call):
    platform.failures[call] = (401, {})
    first = project.make()
    assert (first["code"], project.ended) == ("login_ended", [project.client])
    platform.failures.clear()
    project.client = platform.client()   # the student logs in again
    project.client.email = "Student@example.com"
    assert is_done(project, go_on(project, first))


def test_the_plan_of_half_done_work(project, platform):
    platform.lose_request = POSTS[1]
    file = project.make()["file"]
    before = project.files(), len(platform.sent)
    plan = project.agents.plan("send", file)
    assert (plan["ok"], plan["file"], plan["name"]) == (True, file, "海盜店長")
    assert "已經在 Agent Builder 建好了" in plan["message"]
    assert (project.files(), len(platform.sent)) == before


def test_a_second_press_after_the_end_does_nothing(project, platform):
    open_my_tools(platform)
    first = project.make()
    before = project.files(), len(platform.sent)
    second = project.resume(first["file"])
    assert (second["ok"], second["agent_id"]) == (True, first["agent_id"])
    assert (project.files(), len(platform.sent)) == before


@pytest.mark.parametrize("kind, change", [
    ("agents", {"instruction": "另一個個性"}), ("agents", {"description": "別人的"}),
    ("apps", {"description": "別人的"}), ("apps", {"parent_agent_id": 999})])
def test_something_else_with_the_name_stops_the_work(project, platform, kind, change):
    call = ("POST", f"/{kind}")
    platform.lose_answer, platform.failures["GET", f"/{kind}"] = call, (500, {})
    first = project.make()
    platform.lose_answer = None
    platform.failures.clear()
    items = getattr(platform, kind)
    items[max(items)].update(change)
    before = json.dumps([platform.agents, platform.apps]), len(platform.sent)
    second = go_on(project, first)
    assert (second["code"], second["retry"]) == ("cannot_match", False)
    assert (json.dumps([platform.agents, platform.apps]), len(platform.sent)) == before
    assert not (project.root / "agents.json").exists()


@pytest.mark.parametrize("kind", ["agents", "apps"])
def test_a_name_that_somebody_else_has_is_changed(project, platform, kind):
    taken = []

    def refuse(method, path, body):
        if method == "POST" and path.endswith(f"/{kind}") and len(taken) < 2:
            taken.append(body["name"])
            return 409, {}
    platform.refuse = refuse
    result = project.make()
    assert is_done(project, result)
    assert new_apps(platform)[0]["name"] not in taken
    assert project.list()["agents"][0]["app_name"] == new_apps(platform)[0]["name"]


def test_a_name_that_is_taken_four_times_stops(project, platform):
    platform.failures["POST", "/agents"] = (409, {})
    assert project.make()["code"] == "cannot_match"
    assert len(platform.sent) == 4


def test_a_file_that_cannot_be_written_is_written_at_the_next_press(project, monkeypatch):
    def refuse(*_args):
        raise PermissionError(13, "in use", "agents.json.tmp")
    with monkeypatch.context() as patch:
        patch.setattr(agent_list, "write", refuse)
        first = project.make()
    assert (first["code"], first["message"]) == ("not_written", "寫不了 agents.json。請關掉正在使用它的程式，再按一次。")
    assert is_done(project, go_on(project, first))


def test_no_file_stays_when_the_work_cannot_be_written(project, platform, monkeypatch):
    def refuse(*_args):
        raise PermissionError(13, "in use", "made-agents.json")
    monkeypatch.setattr(agent_files, "put_work", refuse)
    result = project.make()
    assert (result["code"], result["file"]) == ("not_written", None)
    assert (project.files(), platform.sent) == ({}, [])


def test_a_file_that_changed_before_the_platform_got_anything_counts(project, platform):
    platform.failures["POST", "/agents"] = (422, {"detail": "too long"})
    first = project.make()
    assert (first["code"], first["message"]) == ("refused", "平台不接受這份內容：too long。")
    platform.failures.clear()
    project.edit(first["file"], personality="短一點。")
    assert is_done(project, go_on(project, first))
    assert [agent["instruction"] for agent in platform.agents.values()] == ["短一點。"]


def test_a_file_that_changed_later_is_not_sent_and_the_student_knows(project, platform):
    platform.lose_request = POSTS[1]
    first = project.make()
    platform.lose_request = None
    project.edit(first["file"], personality="新的個性。")
    result = go_on(project, first)
    assert is_done(project, result)
    assert agent_make.FILE_CHANGED in result["notes"]
    assert agent_files.read_record(project.root, first["file"])["sent"]["personality"] == FIELDS["personality"]


# --- read back


@pytest.mark.parametrize("key, title", [("instruction", "個性"), ("description", "名字和用途")])
def test_the_student_sees_which_field_the_platform_changed(project, platform, key, title):
    platform.store = lambda item: {**item, key: item[key][:5]} if "instruction" in item else item
    result = project.make()
    assert is_done(project, result)
    assert f"平台存的和你寫的不完全一樣：{title}。" in result["notes"]
    record = agent_files.read_record(project.root, result["file"])
    assert (len(record["platform"][key]), record["sent"]["personality"]) == (5, FIELDS["personality"])


def test_other_newlines_and_spaces_are_the_same_text(project, platform):
    platform.store = lambda item: {**item, "instruction": item["instruction"].replace("\n", "\r\n") + "\n"} \
        if "instruction" in item else item
    assert not any("不完全一樣" in note for note in project.make()["notes"])


def test_content_that_the_platform_did_not_store_is_no_success(project, platform):
    platform.store = lambda item: {key: value for key, value in item.items() if key != "instruction"}
    result = project.make()
    assert (result["code"], result["retry"]) == ("not_applied", True)
    assert agent_files.read_records(project.root) == {}
    assert not (project.root / "agents.json").exists()


# --- the tools


def tools_of(platform):
    [agent] = platform.agents.values()
    return agent.get("tools")


@pytest.mark.parametrize("prepare, note", [
    (lambda fake: None, agent_tools.NO_VANS_MCP),
    (lambda fake: fake.failures.update({("GET", "/3/tools"): (428, {})}), agent_tools.NOT_AUTHORIZED),
    (lambda fake: fake.mcp_tools.update({3: ["use_my_tool", "calendar"]}), agent_tools.NO_MY_TOOLS),
    (lambda fake: fake.failures.update({("GET", "/3/tools"): (500, {"detail": "down"})}),
     agent_tools.TOOLS_UNREACHABLE)])
def test_an_agent_without_tools_can_chat_and_the_student_knows_why(project, platform, prepare, note):
    if note != agent_tools.NO_VANS_MCP:
        open_my_tools(platform)
    prepare(platform)
    result = project.make()
    assert is_done(project, result)
    assert result["notes"] == [note]
    assert ("再按「接上工具」" in note) == (note != agent_tools.NO_VANS_MCP)
    assert result.get("details", {}).get("platform_says") == ("down" if note == agent_tools.TOOLS_UNREACHABLE else None)
    assert not any("tools" in body for _, _, body in platform.sent)
    record = agent_files.read_record(project.root, result["file"])
    assert (record["mcp_id"], record["tool_names"], record["tools_waiting"]) == (None, [], True)


def test_my_tools_are_connected_after_the_app(project, platform):
    open_my_tools(platform)
    result = project.make()
    assert is_done(project, result) and result["notes"] == []
    assert sent(platform)[2:] == [("POST", "attach_agent"), ("PUT", str(result["agent_id"]))]
    assert platform.sent[-1][2] == {"tools": {"mcps": [{"mcp_id": 3, "tool_filter": ["list_my_tools", "use_my_tool"]}]}}
    record = agent_files.read_record(project.root, result["file"])
    assert (record["mcp_id"], record["tool_names"], record["made_mcp_entry"], record["tools_waiting"]) == (
        3, ["list_my_tools", "use_my_tool"], True, False)


def test_of_two_vans_mcps_the_authorized_one_is_used(project, platform):
    open_my_tools(platform)
    platform.mcp_servers = [{**MCP, "id": 1, "url": "https://other.example/mcp"}, MCP, {**MCP, "id": 8}]
    platform.mcp_tools[8], platform.connected_mcps = platform.mcp_tools[3], {1, 8}
    assert project.make()["ok"]
    assert tools_of(platform)["mcps"][0]["mcp_id"] == 8


@pytest.mark.parametrize("failure, note", [
    (None, agent_tools.TOOLS_NOT_STORED), ((500, {"detail": "down"}), agent_tools.TOOLS_UNREACHABLE)])
def test_tools_that_the_platform_did_not_store(project, platform, failure, note):
    open_my_tools(platform)
    platform.store = lambda item: {key: value for key, value in item.items() if key != "tools"}
    platform.refuse = lambda method, path, body: failure if method == "PUT" else None
    result = project.make()
    assert is_done(project, result)
    assert result["notes"] == [note]
    assert agent_files.read_record(project.root, result["file"])["tools_waiting"] is True


def test_tools_that_were_stored_with_no_answer_count(project, platform):
    open_my_tools(platform)
    platform.refuse = lambda method, path, body: setattr(platform, "lose_answer", ("PUT", path) if method == "PUT" else None)
    result = project.make()
    assert is_done(project, result) and result["notes"] == []


def breaks_with_tools(platform):
    def refuse(method, path, body):
        if path.endswith("/health") and (tools_of(platform) or {}).get("mcps"):
            return 400, {"error_type": "MCPConnectionError"}
    return refuse


def test_tools_that_break_the_agent_are_taken_out(project, platform):
    open_my_tools(platform)
    platform.refuse = breaks_with_tools(platform)
    result = project.make()
    assert is_done(project, result)
    assert (result["notes"], tools_of(platform)) == ([agent_tools.TOOLS_TAKEN_OUT], {"mcps": []})
    assert agent_files.read_record(project.root, result["file"])["tools_waiting"] is True


def test_tools_that_cannot_be_taken_out(project, platform):
    open_my_tools(platform)
    platform.refuse = breaks_with_tools(platform)
    platform.store = lambda item: {} if item.get("tools") == {"mcps": []} else item
    first = project.make()
    assert first["code"] == "tools_stuck"
    [agent] = platform.agents.values()
    agent["tools"] = {"mcps": []}   # the student took them out in Agent Builder
    result = go_on(project, first)
    assert is_done(project, result) and tools_of(platform) == {"mcps": []}


# The tool list cannot be read at the next press.
NO_LIST = {"no authorization": lambda fake: fake.failures.update({("GET", "/3/tools"): (428, {})}),
           "an error": lambda fake: fake.failures.update({("GET", "/3/tools"): (500, {"detail": "down"})}),
           "not open any more": lambda fake: fake.mcp_tools.update({3: []}),
           "no server any more": lambda fake: fake.mcp_servers.clear()}


def stop_after(platform, is_last_call, first=lambda method, path, body: None):
    """The platform does this call, and then nobody can read or change the agent. first: a rule that goes before."""
    def refuse(method, path, body):
        if is_last_call(method, path):
            platform.failures.update({("GET", "/agents/101"): (500, {}), ("PUT", "/agents/101"): (500, {})})
        return first(method, path, body)
    platform.refuse = refuse


@pytest.mark.parametrize("no_list", NO_LIST.values(), ids=NO_LIST.keys())
def test_tools_that_break_the_agent_are_taken_out_also_without_the_tool_list(project, platform, no_list):
    open_my_tools(platform)
    stop_after(platform, lambda method, path: path.endswith("/health"), breaks_with_tools(platform))
    first = project.make()
    assert first["code"] == "not_sure" and tools_of(platform)["mcps"]
    platform.failures.clear()
    no_list(platform)
    result = go_on(project, first)
    assert is_done(project, result)
    assert (result["notes"], tools_of(platform)) == ([agent_tools.TOOLS_TAKEN_OUT], {"mcps": []})
    record = agent_files.read_record(project.root, result["file"])
    assert (record["mcp_id"], record["tool_names"], record["tools_waiting"]) == (None, [], True)


@pytest.mark.parametrize("no_list", NO_LIST.values(), ids=NO_LIST.keys())
def test_tools_from_before_the_interruption_are_in_the_record_without_the_tool_list(project, platform, no_list):
    open_my_tools(platform)
    stop_after(platform, lambda method, path: method == "PUT")
    first = project.make()
    assert first["code"] == "not_sure" and tools_of(platform)["mcps"]
    platform.failures.clear()
    no_list(platform)
    result = go_on(project, first)
    assert is_done(project, result) and result["notes"] == [] and "details" not in result
    record = agent_files.read_record(project.root, result["file"])
    assert (record["mcp_id"], record["tool_names"], record["made_mcp_entry"], record["tools_waiting"]) == (
        3, ["list_my_tools", "use_my_tool"], True, False)


def test_tools_that_never_arrived_wait_when_the_tool_list_cannot_be_read(project, platform):
    open_my_tools(platform)
    stop_after(platform, lambda method, path: method == "PUT",
               lambda method, path, body: (500, {}) if method == "PUT" else None)
    first = project.make()
    assert first["code"] == "not_sure" and not tools_of(platform)
    platform.failures.clear()
    NO_LIST["no authorization"](platform)
    result = go_on(project, first)
    assert is_done(project, result) and result["notes"] == [agent_tools.NOT_AUTHORIZED]
    assert agent_files.read_record(project.root, result["file"])["tools_waiting"] is True


def test_a_health_check_with_no_answer_keeps_the_tools(project, platform):
    open_my_tools(platform)
    platform.failures["GET", "/health"] = (500, {})
    result = project.make()
    assert is_done(project, result)
    assert result["notes"] == [agent_tools.HEALTH_UNKNOWN] and tools_of(platform)["mcps"]


def test_other_tools_that_the_platform_lost_are_put_back(project, platform):
    open_my_tools(platform)
    other = {"mcp_id": 9, "tool_filter": ["weather"]}
    lost = []

    def store(item):
        if "instruction" in item:
            return {**item, "tools": {"mcps": [other]}}   # somebody added a tool on the platform
        if "tools" in item and not lost:
            lost.append(item)
            return {"tools": {"mcps": item["tools"]["mcps"][1:]}}
        return item
    platform.store = store
    result = project.make()
    assert is_done(project, result)
    assert "weather" in result["notes"][0] and "已經放回去了" in result["notes"][0]
    assert tools_of(platform) == {"mcps": [other]}


MINE = ["list_my_tools", "use_my_tool"]


@pytest.mark.parametrize("before, after", [
    ({}, {"mcps": [{"mcp_id": 3, "tool_filter": MINE}]}),
    ({"mcps": [{"mcp_id": 3, "tool_filter": ["calendar"], "require_confirmation": True}]},
     {"mcps": [{"mcp_id": 3, "tool_filter": ["calendar", *MINE], "require_confirmation": True}]}),
    ({"agents": [{"id": 5}], "mcps": [{"mcp_id": 9}]},
     {"agents": [{"id": 5}], "mcps": [{"mcp_id": 9}, {"mcp_id": 3, "tool_filter": MINE}]}),
    ({"mcps": [{"mcp_id": 3}]}, None),
    ({"mcps": [{"mcp_id": 3, "tool_filter": []}]}, None),
])
def test_my_tools_are_added_to_the_tools_of_the_student(before, after):
    merged = merge(before, 3, MINE)
    assert (merged and merged.tools) == after


def test_the_tools_that_are_gone_have_a_name():
    before = {"agents": [{"id": 5, "name": "助手"}], "mcps": [{"mcp_id": 9}, {"mcp_id": 4, "tool_filter": ["a", "b"]}]}
    assert lost_tools(before, before) == []
    assert lost_tools(before, {"mcps": [{"mcp_id": 4, "tool_filter": ["b"]}]}) == ["助手", "MCP 9", "a"]


# --- the model


@pytest.mark.parametrize("change", [{"default_llm_provider_id": None}, {"default_llm_model_name": ""}])
def test_a_space_with_no_model_gets_no_post(project, platform, change):
    platform.space.update(change)
    help_now = {"space": "Space（2）", "unchanged": True, "button": "＋ 建立 agent"}
    stopped = project.make()
    assert (stopped["code"], stopped["retry"], stopped["no_model"]) == ("no_model", True, help_now)
    project.write_list(OLD_LIST)
    stopped = project.agents.plan("create")
    assert (stopped["code"], stopped["retry"], stopped["no_model"]) == ("no_model", True, help_now)
    first = project.make()
    assert first["no_model"] == {"space": "Space（2）", "unchanged": False, "button": "繼續"}
    assert (first["code"], platform.sent) == ("no_model", [])
    assert first["message"] == "這個 Space 還沒有設定模型，請告訴老師。Space 是「Space」，編號 2。"
    again = go_on(project, first)
    assert again["no_model"] == {"space": "Space（2）", "unchanged": True, "button": "繼續"}
    platform.space.update(default_llm_provider_id=5, default_llm_model_name="model")
    assert is_done(project, go_on(project, first))


@pytest.mark.parametrize("status, code", [(500, "model_unknown"), (403, "space_no_access"), (404, "space_gone")])
def test_a_space_that_nobody_can_read_gets_no_post(project, platform, status, code):
    platform.failures["GET", "/spaces/2"] = (status, {})
    result = project.make()
    assert (result["code"], result["file"], platform.sent, project.files()) == (code, None, [], {})


def test_a_platform_that_wants_a_model_gets_the_default_of_the_space(project, platform):
    platform.refuse = lambda method, path, body: (422, {}) \
        if method == "POST" and path.endswith("/agents") and "provider_id" not in body else None
    result = project.make()
    assert is_done(project, result) and agent_make.MODEL_WRITTEN in result["notes"]
    [first, second] = [body for _, path, body in platform.sent if path.endswith("/agents")]
    assert second == {**first, "provider_id": 5, "model_name": "model"}


def test_an_app_that_wants_a_model_gets_the_default_of_the_space(project, platform):
    platform.refuse = lambda method, path, body: (400, {}) \
        if path.endswith("/attach_agent") and "provider_id" not in platform.agents[body["agent_id"]] else None
    result = project.make()
    assert is_done(project, result) and agent_make.MODEL_WRITTEN in result["notes"]
    assert [body for method, _, body in platform.sent if method == "PUT"] == [{"provider_id": 5, "model_name": "model"}]


def test_the_model_is_written_only_once(project, platform):
    platform.failures["POST", "/attach_agent"] = (400, {})
    assert project.make()["code"] == "agent_unhealthy"
    assert sent(platform)[2:] == [("POST", "attach_agent"), ("PUT", "101"), ("POST", "attach_agent")]


# --- when nothing may change


def nothing_changed(project, action):
    before = project.files()
    result = action()
    assert (project.files(), project.platform.sent) == (before, [])
    return result


def test_wrong_fields(project):
    result = nothing_changed(project, lambda: project.make(name=" ", personality="叫我 {name}", purpose=None))
    assert result["code"] == "fields_wrong" and set(result["fields"]) == {"name", "purpose", "personality"}


def test_a_new_project_needs_a_space(project):
    result = nothing_changed(project, lambda: project.make(space_id=None))
    assert result["fields"] == {"space_id": "請選一個 Space。"}


def test_a_name_of_the_list_asks_first(project):
    project.write_list(OLD_LIST)
    result = nothing_changed(project, lambda: project.make(name="出題老師"))
    assert (result["code"], result["retry"], result["file"]) == ("name_used", False, None)


def test_a_name_of_another_file_is_taken(project):
    (project.root / "agents").mkdir()
    for file in ("pirate", "pirate_two"):   # two files with the same name are both stopped, and they still count
        project.edit(file)
    assert nothing_changed(project, project.make)["code"] == "name_taken"


def test_an_old_project_keeps_its_agent_in_the_first_list(project):
    project.old_project = (2, 81)
    result = project.make()
    assert result["ok"]
    assert (project.list()["default"], [one["app_id"] for one in project.list()["agents"]]) == \
        ("quiz_teacher", [81, result["app_id"]])


def test_a_broken_list(project):
    (project.root / "agents.json").write_text("{", encoding="utf-8")
    assert nothing_changed(project, project.make)["code"] == "list_broken"


def test_nobody_is_logged_in(project):
    project.client = None
    assert nothing_changed(project, project.make)["code"] == "not_logged_in"


def test_an_agent_with_no_half_done_work_does_not_go_on(project):
    project.write_list(OLD_LIST)
    (project.root / "agents").mkdir()
    project.edit("pirate")   # a member of the group wrote it, or began it on another computer
    result = nothing_changed(project, lambda: project.resume("pirate"))
    assert (result["code"], result["file"]) == ("plan_old", None)


def test_a_window_from_before_another_space_makes_nothing(project):
    project.write_list(OLD_LIST)
    assert nothing_changed(project, lambda: project.make(name="新的", space_id=9))["code"] == "space_changed"


def test_another_account_and_another_space_do_not_go_on_with_the_work(project, platform):
    platform.lose_request = POSTS[1]
    file = project.make()["file"]
    platform.lose_request = None
    platform.sent.clear()
    project.client.email = "other@example.com"
    assert nothing_changed(project, lambda: project.resume(file))["code"] == "plan_old"
    project.client.email = "student@example.com"
    project.write_list({**OLD_LIST, "space_id": 9})
    assert nothing_changed(project, lambda: project.resume(file))["code"] == "plan_old"


@pytest.mark.parametrize("file", ["nobody", "../agents", ""])
def test_a_file_that_is_not_there(project, file):
    assert nothing_changed(project, lambda: project.resume(file))["code"] == "no_such_file"


def test_a_second_press_at_the_same_time_is_busy(project, platform):
    arrived, go = threading.Event(), threading.Event()

    def refuse(method, path, body):
        if method == "POST" and path.endswith("/agents"):
            arrived.set()
            go.wait(10)
    platform.refuse = refuse
    results = []
    first = threading.Thread(target=lambda: results.append(project.make()))
    first.start()
    assert arrived.wait(10)
    running = project.agents.work()["running"]
    second = project.make()
    go.set()
    first.join(20)
    assert (running["do"], running["name"]) == ("create", "海盜店長") and running["file"]
    assert (second["code"], second["retry"]) == ("busy", True)
    assert is_done(project, results[0])


# --- the plan of 建立, and the errors of the platform


def test_the_plan_of_a_new_project_has_the_spaces(project):
    plan = nothing_changed(project, lambda: project.agents.plan("create"))
    assert (plan["ok"], plan["window"], plan["space_id"], plan["spaces"]) == (
        True, "create", None, [{"id": 2, "name": "Space"}])
    project.write_list(OLD_LIST)
    plan = project.agents.plan("create")
    assert (plan["ok"], plan["space_id"], plan["spaces"]) == (True, 2, [])


@pytest.mark.parametrize("failures, code", [
    ({POSTS[0]: (403, {})}, "no_right"),
    ({POSTS[0]: (403, {}), ("GET", "/apps"): (403, {})}, "space_no_access"),
    ({POSTS[1]: (429, {})}, "too_many"),
    ({POSTS[1]: (500, {"detail": "token: abc123def"})}, "platform_error")])
def test_an_error_of_the_platform(project, platform, failures, code):
    platform.failures.update(failures)
    first = project.make()
    assert (first["code"], first["details"]["status"]) == (code, next(iter(failures.values()))[0])
    assert "abc123def" not in json.dumps(first)
    platform.failures.clear()
    assert is_done(project, go_on(project, first))
