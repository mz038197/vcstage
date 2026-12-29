"""An agent makes and deletes agents (docs/adr/0024): the 內建工具 through the tool port, as VansPod calls it, against the open
window of VCStage and the fake platform."""

import shutil
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
import requests
from clients import this_computer
from window_project import folder, listed, platform, project, row  # noqa: F401 (fixtures)

from shell import agent_files, my_tools, own_agents_work, server
from shell.peas_tools import FROM_PEAS

REPO = Path(__file__).resolve().parent.parent
STUDENT = "學生做的"
JAPAN = {"name": "日本", "purpose": "介紹日本", "personality": "你是日本。"}
COUNTRIES = [f"國家{number:02}" for number in range(20)]


class World:
    """The project of a student with one agent, and VansPod."""

    def __init__(self, project, platform):  # noqa: F811
        self.project, self.platform, self.root = project, platform, project.root
        shutil.copytree(REPO / "shell", self.root / "shell", ignore=shutil.ignore_patterns("__pycache__", "static"))   # a tool runs in it
        (self.root / "tools").mkdir()
        self.student = project.make(name=STUDENT)
        self.port, problem = server.start_tool_port()
        assert self.port, problem

    def post(self, path, body, **headers):
        answer = requests.post(f"http://127.0.0.1:{self.port.number}{path}", json=body, timeout=60, headers={
            "X-VCStage-Code": self.port.code, "Accept": "application/json, text/event-stream", **headers})
        assert answer.status_code == 200, answer.text
        return answer.json()

    def call(self, name, given, **headers):
        body = {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": name, "arguments": given}}
        return self.post("/mcp", body, **headers)["result"]["structuredContent"]

    def use(self, tool_name, **values):
        return self.call("use_my_tool", {"tool_name": tool_name, "values": values})

    def tools(self, **headers):
        return {tool["tool_name"]: tool for tool in self.call("list_my_tools", {}, **headers)["tools"]}

    def make(self, name="日本", **more):
        """Without the new process: many agents come faster."""
        return server.STATE.commands.run("make_agent", {**JAPAN, "name": name, **more})

    def delete(self, number):
        return server.STATE.commands.run("delete_agent", {"agent_id": number})

    def number(self, name="日本"):
        return row(name, check=False)["agent_id"]

    def names(self):
        """The agents that are on the platform and in the list, without the one of the student."""
        return [one["name"] for one in listed()["agents"] if one["agent_id"] in self.platform.agents and one["name"] != STUDENT]

    def previous(self, name):
        return self.root / ".vcstage" / "previous-agents" / name


@pytest.fixture
def world(project, platform, monkeypatch):  # noqa: F811
    monkeypatch.setattr(server.STATE, "tool_port", None)
    monkeypatch.setattr(own_agents_work, "DELETED", {})
    world = World(project, platform)
    yield world
    world.port.stop()


# --- through the tool port


def test_an_agent_makes_and_deletes_an_agent(world):
    tools = world.tools()
    assert [(tool["title"], tool["usable"]) for tool in tools.values()] == [("刪除 agent", True), ("建立 agent", True)]
    assert tools["delete_agent"]["purpose"].endswith("現在沒有可以刪的 agent。") and "builtin" not in tools["delete_agent"]
    checked = world.post("/check", {"tool_name": "make_agent", "values": JAPAN})
    assert checked["ok"] and checked["call_id"] and [one["label"] for one in checked["values"]] == ["名字", "用途", "個性"]
    assert world.names() == []   # the check makes nothing

    made = world.use("make_agent", **JAPAN)
    number = world.number()
    assert made["ok"] and made["title"] == "建立 agent" and f"「日本」建立好了，編號是 {number}。" in made["result"]
    assert row("日本")["made_by_agent"] is True
    assert row(STUDENT)["made_by_agent"] is False
    assert agent_files.read_all(world.root)[row("日本")["file"]].settings == agent_files.Settings("日本", "介紹日本", "你是日本。", "我的工具")
    purpose = world.tools()["delete_agent"]["purpose"]
    assert purpose.endswith(f"現在可以刪的：日本（編號 {number}）。") and STUDENT not in purpose

    deleted = world.use("delete_agent", agent_id=number)
    assert deleted["ok"] and f"「日本」（編號 {number}）刪掉了。" in deleted["result"]
    assert [one["name"] for one in listed(check=True)["agents"]] == [STUDENT]   # no row stays


def test_a_refusal_is_no_error_of_the_program(world):
    refused = world.use("delete_agent", agent_id=world.student["agent_id"])
    assert (refused["ok"], refused["error"], refused["title"]) == (False, "not_by_agent", "刪除 agent")
    assert "不能刪" in refused["message"] and "執行時出錯" not in refused["message"]


def test_a_tool_of_the_student_with_the_same_name_counts(world):
    (world.root / "tools" / "make_agent.py").write_text('def make_agent(name: str):\n    return "我的 " + name\n', encoding="utf-8")
    assert world.use("make_agent", name="日本")["result"] == "我的 日本"
    assert world.tools()["make_agent"]["title"] == "make_agent" and list(world.tools()).count("make_agent") == 1
    assert world.names() == []


def test_a_peas_agent_does_not_get_them(world):
    from_peas = {FROM_PEAS: "1"}
    assert world.tools(**from_peas) == {}
    refused = world.call("use_my_tool", {"tool_name": "make_agent", "values": JAPAN}, **from_peas)
    assert refused["error"] == "tool_not_found" and world.names() == []


def test_the_page_and_a_live_call_do_not_get_them(world):
    """Both read find_tools() and use_my_tool() without builtin. The stdio door: test_my_tools_stdio.py has the whole list."""
    assert my_tools.list_with_programs(world.root)["tools"] == []
    assert my_tools.use_my_tool("make_agent", JAPAN, world.root)["error"] == "tool_not_found"


def test_with_the_source_peas_nothing_is_made(world, monkeypatch):
    monkeypatch.setattr(server, "uses_agent_builder", lambda: False)
    refused = world.use("make_agent", **JAPAN)
    assert refused["error"] == "only_agent_builder" and "PEAS" in refused["message"]
    monkeypatch.undo()
    assert world.names() == []


def test_vcstage_that_does_not_answer_is_a_refusal(world):
    (world.root / ".vcstage" / "agent.key").unlink()
    refused = world.use("make_agent", **JAPAN)
    assert refused["error"] == "not_open" and "uv run app" in refused["message"]


def test_a_broken_builtin_tool_says_its_own_folder(world, tmp_path_factory, monkeypatch):
    other = tmp_path_factory.mktemp("builtin")
    (other / "make_agent.py").write_text("def make_agent():\n    return 1 / 0\n", encoding="utf-8")
    monkeypatch.setattr(my_tools, "BUILTIN_FOLDER", other)
    failed = world.use("make_agent")
    assert (failed["error"], failed["file"], failed["line"]) == ("tool_failed", "shell/builtin_tools/make_agent.py", 2)


@pytest.mark.parametrize("name, text", [("make_agent", "正在建立 agent"), ("delete_agent", "正在刪除 agent")])
def test_the_chat_says_what_the_agent_does(world, name, text):
    item = {"activity": "tool", "tool": "use_my_tool", "tool_name": name}
    assert server.for_browser(item) == {"activity": "tool", "tool": "use_my_tool", "text": text}


# --- 建立


def test_twenty_agents_and_not_one_more_until_one_goes(world):
    for name in COUNTRIES:
        assert world.make(name)["ok"], name
    assert sorted(world.names()) == COUNTRIES
    full = world.make("第二十一")
    assert (full["ok"], full["code"]) == (False, "full") and "20" in full["message"]
    again = world.make(COUNTRIES[-1])   # the last one again is no new one
    assert again["ok"] and "沒有再建一個" in again["message"]
    assert world.delete(world.number("國家03"))["ok"]
    assert world.make("第二十一")["ok"]
    assert "第二十一" in world.names() and len(world.names()) == 20


def test_the_same_request_again_makes_no_second_one(world):
    assert world.make()["ok"]
    again = world.make()
    assert again["ok"] and "已經建好了，沒有再建一個" in again["message"]
    assert world.names() == ["日本"] and len(world.platform.agents) == 2


@pytest.mark.parametrize("name, code, says", [
    (STUDENT, "name_used", "換一個名字"), ("", "fields_wrong", "名字"), ("長" * 31, "fields_wrong", "30")])
def test_a_name_that_does_not_fit_is_refused(world, name, code, says):
    refused = world.make(name)
    assert (refused["ok"], refused["code"]) == (False, code) and says in refused["message"]
    assert world.names() == []


def test_a_project_without_a_space_asks_for_it_first(world):
    (world.root / "agents.json").unlink()
    refused = world.make()
    assert refused["code"] == "no_space" and "Space" in refused["message"]


def test_a_make_that_stops_in_the_middle_counts_and_can_go_on(world):
    world.platform.failures["POST", "/attach_agent"] = (500, {})
    stopped = world.make()
    assert not stopped["ok"] and "只做到一半" in stopped["message"] and row("日本")["state"] == "half"
    assert "只做到一半" in world.make()["message"]   # no second one
    assert row("日本")["made_by_agent"] is True
    world.platform.failures.clear()
    assert world.project.resume(row("日本")["file"])["ok"]
    assert row("日本")["made_by_agent"] is True and world.delete(world.number())["ok"]


def test_the_agent_stays_one_of_an_agent_after_an_edit_and_when_it_is_made_again(world):
    world.make()
    file = row("日本")["file"]
    plan = world.project.plan("edit", file)
    assert world.project.answer(plan, "save", fields={**plan["fields"], "purpose": "新的用途"})["ok"]
    assert row("日本")["made_by_agent"] is True
    del world.platform.agents[world.number()]   # on the web page of the platform
    plan = world.project.plan("edit", file)
    assert plan["window"] == "again", plan
    assert world.project.answer(plan, "again")["ok"]
    assert row("日本")["made_by_agent"] is True


# --- 刪除


def test_only_an_agent_of_an_agent_can_be_deleted(world):
    world.make()
    ours = world.number()
    theirs = 9001   # another project of this Space has a 日本 too
    world.platform.agents[theirs] = {**world.platform.agents[ours], "id": theirs}
    before = dict(world.platform.agents)
    for number in (world.student["agent_id"], theirs, 424242, "日本", None):
        refused = world.delete(number)
        assert not refused["ok"], refused
    assert f"現在可以刪的：日本（編號 {ours}）。" in world.delete(theirs)["message"]
    assert world.platform.agents == before
    del world.platform.agents[theirs]
    assert world.delete(ours)["ok"] and world.names() == []


def test_an_agent_of_another_computer_is_not_in_the_list_and_only_the_student_deletes_it(world):
    world.make("法國")
    france = world.number("法國")
    (world.root / ".vcstage" / "made-agents.json").unlink()   # as after a git pull on another computer
    world.make()
    purpose = world.tools()["delete_agent"]["purpose"]
    assert purpose.endswith(f"現在可以刪的：日本（編號 {world.number()}）。")
    refused = world.delete(france)
    assert refused["code"] == "first_change" and "由學生自己刪" in refused["message"]
    assert sorted(world.names()) == ["日本", "法國"]


def test_the_same_delete_again_is_good_too(world):
    world.make()
    number = world.number()
    assert world.delete(number)["ok"]
    again = world.delete(number)
    assert again["ok"] and "已經刪掉了" in again["message"]
    assert world.names() == []   # the list can still be read


def test_an_agent_that_answers_is_not_deleted(world):
    world.make()
    app = row("日本")["app_id"]
    server.ANSWERING.start(2, app)
    try:
        refused = world.delete(world.number())
    finally:
        server.ANSWERING.end(2, app)
    assert refused["code"] == "chat_running" and world.names() == ["日本"]


def test_the_file_of_a_deleted_agent_moves_and_replaces_no_older_one(world):
    world.make()
    file = row("日本")["file"]
    world.previous("").mkdir(exist_ok=True)
    world.previous(f"{file}-deleted.md").write_bytes(b"older")
    assert world.delete(world.number())["ok"]
    assert not agent_files.settings_path(world.root, file).exists()
    assert world.previous(f"{file}-deleted.md").read_bytes() == b"older"
    assert "介紹日本" in world.previous(f"{file}-deleted-2.md").read_text(encoding="utf-8")
    assert world.make()["ok"] and world.names() == ["日本"]   # the name is free again


@pytest.mark.parametrize("broken", ["the file", "the app"])
def test_a_delete_that_stops_in_the_middle_can_go_on(world, monkeypatch, broken):
    world.make()
    file, app = row("日本")["file"], row("日本")["app_id"]
    with monkeypatch.context() as patch:
        if broken == "the file":
            def fail(*_):
                raise PermissionError
            patch.setattr(agent_files, "put_away", fail)
        else:
            patch.setitem(world.platform.failures, ("DELETE", f"/apps/{app}"), (500, {}))
        stopped = world.delete(world.number())
    assert not stopped["ok"] and "刪除只做到一半" in stopped["message"]
    assert row("日本")["state"] == "half_deleted" and row("日本")["made_by_agent"] is True
    assert world.project.answer(world.project.plan("delete", file), "delete")["ok"]   # the student: 繼續刪除
    assert [one["name"] for one in listed(check=True)["agents"]] == [STUDENT] and world.previous(f"{file}-deleted.md").exists()


def test_the_student_deletes_it_and_the_file_stays(world):
    world.make()
    file = row("日本")["file"]
    assert world.project.answer(world.project.plan("delete", file), "delete")["ok"]
    assert agent_files.settings_path(world.root, file).exists()   # docs/adr/0010


# --- one after another


def test_some_at_the_same_moment_are_made_one_after_another(world):
    names = COUNTRIES[:4]
    with ThreadPoolExecutor(4) as pool:
        answers = list(pool.map(world.make, names))
    assert all(answer["ok"] for answer in answers), answers
    assert sorted(world.names()) == names


def test_after_a_long_wait_it_says_busy_and_never_starts(world, monkeypatch):
    monkeypatch.setattr(own_agents_work, "WAIT_SECONDS", 0.3)
    started, go_on, create = threading.Event(), threading.Event(), server.STATE.client.create_agent

    def slow(*given, **more):
        started.set()
        assert go_on.wait(20)
        return create(*given, **more)
    monkeypatch.setattr(server.STATE.client, "create_agent", slow)
    with ThreadPoolExecutor(1) as pool:
        first = pool.submit(world.make, "德國")
        assert started.wait(10)
        busy = world.make("日本")
        go_on.set()
        assert first.result(30)["ok"]
    assert (busy["ok"], busy["code"]) == (False, "busy")
    assert world.names() == ["德國"]


def test_only_programs_with_the_code_can_ask(world):
    assert this_computer().post("/command/make_agent", json=JAPAN).status_code in (404, 405)
    url = f"{world.project.window.url}command/make_agent"
    assert requests.post(url, json=JAPAN, timeout=10).status_code == 403
    assert world.names() == []
