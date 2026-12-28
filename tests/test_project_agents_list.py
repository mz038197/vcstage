"""The list of the agents of this project in step 2 (docs/design/make-agent.md, sections 3 and 15.1)."""

import json
import re

import pytest
from clients import another_computer, this_computer
from fake_platform import FakePlatform

from shell import agent_files, server
from shell.agent_files import Settings
from shell.page_hint import PageHint

SNACK = Settings("點心師傅", "推薦點心", "你會做點心")
SEE_AND_MAKE, SEE_AND_UPDATE = ({"text": text, "do": "send"} for text in ("看內容並建立", "看差別並更新"))
EDIT, GO_ON = {"text": "修改", "do": "edit"}, {"text": "繼續", "do": "send"}
DELETE = {"text": "刪除", "do": "delete"}


class Project:
    def __init__(self, root, platform):
        self.root, self.platform = root, platform
        self.place = agent_files.Place("http://platform.test", "student@example.com", root)

    def settings(self, file="snack", text=None):
        path = self.root / "agents" / f"{file}.md"
        path.parent.mkdir(exist_ok=True)
        path.write_text(text or agent_files.as_text(SNACK), encoding="utf-8")

    def make(self, file="snack", **more):
        """An agent that is on the platform, with its Agent 設定, its 建立記錄 and its place in the 名單."""
        name = f"{file}_k3f9a2c7"
        texts = {"description": "點心師傅：推薦點心", "instruction": "你會做點心"}
        self.platform.agents[104] = {"id": 104, "name": name, "type": "llm", **texts}
        self.platform.apps[90] = {"id": 90, "name": name, "parent_agent_id": 104}
        self.settings(file)
        agent_files.write_record(self.root, file, {
            "space_id": 2, "agent_id": 104, "platform_name": name, "app_id": 90, "sent": vars(SNACK),
            "platform": texts, "mcp_id": 3, "tool_names": ["list_my_tools", "use_my_tool"], "made_mcp_entry": True,
            "tools_waiting": False, **more})
        self.list({"name": "點心師傅", "purpose": "推薦點心", "app_id": 90, "app_name": name, "agent_id": 104,
                   "agent_name": name})

    def list(self, *agents, space_id=2):
        server.AGENTS_FILE.write_text(json.dumps({"space_id": space_id, "default": "", "agents": agents}), encoding="utf-8")

    def work(self, kind="make", file="snack"):
        agent_files.put_work(self.place, {"kind": kind, "file": file, "space_id": 2, "sent": vars(SNACK)})


@pytest.fixture
def project(tmp_path, monkeypatch):
    platform = FakePlatform()
    monkeypatch.setattr(server, "PAGE_HINT", PageHint())
    monkeypatch.setattr(server, "STAGE", tmp_path / "stage")   # no pages
    monkeypatch.setattr(server, "ROOT", tmp_path)
    monkeypatch.setattr(server, "AGENTS_FILE", tmp_path / "agents.json")
    for name, value in (("BASE_URL", "http://platform.test"), ("EMAIL", "student@example.com"), ("SPACE_ID", ""),
                        ("APP_ID", "")):
        monkeypatch.setenv(f"MITAC_{name}", value)
    monkeypatch.setattr(server.STATE, "client", platform.client())
    yield Project(tmp_path, platform)
    platform.stop()


def listed(check=False):
    answer = this_computer().get("/api/project-agents" + ("/check?again=1" if check else ""))
    assert answer.status_code == 200, answer.text
    return answer.json()


def only(check=False):
    [agent] = [row for row in listed(check)["agents"] if not row["in_space"]]
    return agent


# --- from the files


def test_a_new_project_has_an_empty_list(project):
    assert listed() == listed(check=True) == {"agents": [], "note": None, "details": None, "limits": [], "error": None,
                                             "pages": {"unnamed": None, "unclear": None, "unreadable": []}, "needed": None, "request": None,
                                             "no_answer": False,
                                             "window": {"url": None, "problem": "「建立 agent」的視窗沒有啟動。", "made": None}}


def test_a_made_agent_shows_its_name_and_purpose_and_can_chat(project):
    project.make()
    for agent in (only(), only(check=True)):
        assert (agent["file"], agent["name"], agent["purpose"]) == ("snack", "點心師傅", "推薦點心")
        assert (agent["state"], agent["label"], agent["notes"]) == ("latest", "", [])
        assert (agent["app_id"], agent["can_chat"], agent["buttons"]) == (90, True, [EDIT, DELETE])


def test_half_done_work_can_go_on(project):
    project.settings()
    project.work()
    agent = only()
    assert (agent["name"], agent["state"], agent["buttons"], agent["can_chat"]) == ("點心師傅", "half", [GO_ON], False)


def test_a_broken_file_says_the_line_and_the_reason_and_its_agent_still_chats(project):
    project.make()
    project.settings(text="---\n名字：點心師傅\n用途：推薦點心\n顏色：紅\n---\n你會做點心\n")
    agent = only()
    assert (agent["state"], agent["can_chat"]) == ("broken", True)
    assert "snack.md" in agent["text"] and "第 4 行的「顏色」不能用" in agent["text"]
    assert agent["buttons"] == [DELETE]
    assert "vcstage skill 修好 agents/snack.md" in agent["to_copy"] and "第 4 行的「顏色」不能用" in agent["to_copy"]


def edit(project):
    project.settings(text="---\n名字：點心師傅\n用途：推薦飲料\n---\n你會做點心\n")


FILE_STATES = {
    "not_sent": lambda project: ((project.root / "agents" / "snack.record.json").unlink(), project.list()),
    "changed": edit,
    "not_listed": lambda project: project.list(),
    "file_gone": lambda project: (project.root / "agents" / "snack.md").unlink(),
    "other_space": lambda project: project.list(space_id=3),
    "half_deleted": lambda project: project.work("delete"),
}


@pytest.mark.parametrize("state, change", FILE_STATES.items(), ids=FILE_STATES.keys())
def test_each_state_of_the_files_has_its_buttons(project, state, change):
    project.make()
    change(project)
    agent = only()
    buttons = {"not_sent": [SEE_AND_MAKE], "changed": [SEE_AND_UPDATE, EDIT, DELETE], "file_gone": [DELETE],
               "other_space": [SEE_AND_MAKE], "not_listed": [{"text": "接上", "do": "send"}, DELETE],
               "half_deleted": [{"text": "繼續刪除", "do": "delete"}, {"text": "接回去", "do": "send"}]}.get(state, [])
    assert (agent["state"], agent["buttons"]) == (state, buttons)
    assert buttons
    assert agent["can_chat"] is (state not in ("not_sent", "other_space", "half_deleted"))


def test_a_broken_record_shows_its_reason_and_the_agent_still_chats(project):
    project.make()
    (project.root / "agents" / "snack.record.json").write_text("{", encoding="utf-8")
    agent = only()
    assert (agent["state"], agent["can_chat"]) == ("record_broken", True)
    assert "建立記錄（snack.record.json）壞了" in agent["text"]


def test_a_record_that_git_took_away_is_still_known_on_this_computer(project):
    project.make()
    agent_files.put_made(project.place, "snack", agent_files.read_record(project.root, "snack"))
    (project.root / "agents" / "snack.record.json").unlink()
    assert (only()["state"], only()["can_chat"]) == ("latest", True)


def test_a_connected_agent_can_only_be_used(project):
    project.list({"name": "出題老師", "purpose": "出選擇題", "app_id": 81, "app_name": "quiz_teacher"},
                 {"name": "空的", "purpose": "", "app_id": None, "app_name": ""})
    empty, teacher = listed()["agents"]
    assert (teacher["file"], teacher["state"], teacher["can_chat"]) == (None, "ready", True)
    assert (empty["state"], empty["can_chat"]) == ("not_chosen", False)


def test_a_broken_list_gives_the_reason(project):
    server.AGENTS_FILE.write_text("{", encoding="utf-8")
    assert "agent 名單（agents.json）壞了" in listed()["error"]


# --- with the platform


PLATFORM_BUTTONS = {"gone": "重新建立", "app_gone": "修好它", "other_agent": "建立新的", "platform_changed": "看差別"}
PLATFORM_STATES = {
    "gone": lambda platform: platform.agents.clear(),
    "app_gone": lambda platform: platform.apps.pop(90),
    "other_agent": lambda platform: platform.agents[104].update(name="somebody_else"),
    "platform_changed": lambda platform: platform.agents[104].update(instruction="你會唱歌"),
}


@pytest.mark.parametrize("state, change", PLATFORM_STATES.items(), ids=PLATFORM_STATES.keys())
def test_the_check_adds_what_the_platform_says(project, state, change):
    project.make()
    change(project.platform)
    if state == "app_gone":   # the App is not in the list, and the platform has no Sessions of it
        project.platform.failures["sessions"] = (404, {})
    agent = only(check=True)
    assert agent["state"] == state
    assert agent["buttons"] == [{"text": PLATFORM_BUTTONS[state], "do": "send"}, *([DELETE] if state != "other_agent" else [])]
    assert agent["can_chat"] is (state not in ("gone", "app_gone"))
    assert only()["state"] == "latest"
    assert project.platform.sent == []   # the list changes nothing


def list_without_the_agents(platform):
    """The App list of the platform does not say which agent an App has."""
    platform.refuse = lambda method, path, body: (200, {"apps": [
        {"id": app["id"], "name": app["name"]} for app in platform.apps.values()]}) if path.endswith("/apps") else None


def test_an_app_list_without_the_agents_asks_the_app(project):
    project.make()
    list_without_the_agents(project.platform)
    assert (only(check=True)["state"], only(check=True)["notes"]) == ("latest", [])
    project.platform.agents[105] = {"id": 105, "name": "other"}
    for parent in ({"parent_agent_id": 105}, {}):   # another agent, or none
        project.platform.apps[90] = {"id": 90, "name": "snack_k3f9a2c7", **parent}
        agent = only(check=True)
        assert (agent["state"], agent["can_chat"]) == ("app_gone" if parent else "no_parent", False)
        assert ("還沒有接上 agent" in agent["text"]) is (not parent)
        assert agent["buttons"][0]["text"] == "修好它"


def test_an_old_list_keeps_an_app_without_an_agent_but_disables_chat(project):
    project.list({"name": "點心師傅", "purpose": "", "app_id": 90, "app_name": "snack"})
    project.platform.apps[90] = {"id": 90, "name": "snack"}
    agent = only(check=True)
    assert (agent["can_chat"], agent["agent_state"]) == (False, "failed")
    assert agent["text"] == "現在不能聊天：『點心師傅』還沒有接上 agent。請換一個 agent，或請老師檢查 Agent Builder 的設定。"



@pytest.mark.parametrize("status", [403, 504])
def test_an_old_app_can_chat_when_its_agent_cannot_be_read(project, status):
    project.list({"name": "點心師傅", "purpose": "", "app_id": 90, "app_name": "snack"})
    project.platform.apps[90] = {"id": 90, "name": "snack"}
    project.platform.failures["GET", "/parent_agent"] = (status, {})
    assert only(check=True)["can_chat"]


def test_a_connected_app_with_no_agent_cannot_chat(project):
    project.make()
    (project.root / "agents" / "snack.record.json").unlink()
    (project.root / "agents" / "snack.md").unlink()
    del project.platform.apps[90]["parent_agent_id"]
    agent = only(check=True)
    assert (agent["state"], agent["can_chat"]) == ("no_parent", False)
    assert "還沒有接上 agent" in agent["text"]
    assert agent["buttons"][0]["text"] == "準備好"


@pytest.mark.parametrize("status", [429, 500])
def test_an_app_that_does_not_say_its_agent_shows_the_files(project, status):
    project.make()
    list_without_the_agents(project.platform)
    project.platform.failures["GET", "/parent_agent"] = (status, {"detail": "down"})
    agent = only(check=True)
    assert (agent["state"], agent["can_chat"], len(agent["notes"])) == ("latest", True, 1)
    assert "現在連不到平台" in agent["notes"][0] and agent["details"]["platform_says"] == "down"


def test_an_agent_that_the_account_cannot_read_still_chats_without_the_agents_in_the_list(project):
    project.make()
    list_without_the_agents(project.platform)
    project.platform.failures.update({("GET", "/parent_agent"): (403, {}), ("GET", "/agents/104"): (403, {})})
    agent = only(check=True)
    assert (agent["state"], agent["can_chat"], agent["notes"]) == ("latest", True, ["你的帳號不能改它。"])


def test_an_app_that_the_account_cannot_use(project):
    project.make()
    project.platform.apps.pop(90)
    project.platform.failures["sessions"] = (403, {})
    assert (only(check=True)["state"], only(check=True)["can_chat"]) == ("no_access", False)


def test_no_answer_never_means_that_an_agent_is_gone(project):
    project.make()
    project.platform.failures["GET", "/apps"] = (500, {})
    answer = listed(check=True)
    assert (answer["agents"], answer["note"]) == (listed()["agents"], "現在讀不到。")

    project.platform.failures = {("GET", "/agents/104"): (500, {})}
    agent = only(check=True)
    assert (agent["state"], agent["can_chat"], "連不到平台" in agent["notes"][0]) == ("latest", True, True)


def test_an_agent_that_the_account_cannot_read_still_chats(project):
    project.make()
    project.platform.failures["GET", "/agents/104"] = (403, {})
    agent = only(check=True)
    assert (agent["state"], agent["can_chat"], agent["notes"]) == ("latest", True, ["你的帳號不能改它。"])


def test_a_closed_space_says_so(project):
    project.make()
    project.platform.failures["GET", "/apps"] = (403, {})
    answer = listed(check=True)
    assert "Space" in answer["note"] and answer["agents"][0]["state"] == "no_access"


VANS = [{"id": 3, "mcp_name": "x", "url": "https://mcp.vanscoding.com/mcp"}]
NO_TOOLS = {
    "no server": ([], [], {}, "沒有 vans-mcp"),
    "no authorization": (VANS, [], {("GET", "/tools"): (428, {})}, "第 3 步授權"),
    "not in the list of vans-mcp": (VANS, ["calendar"], {}, "清單裡沒有「我的工具」"),
    "an error": (VANS, [], {("GET", "/tools"): (500, {})}, "現在接不上工具"),
}


@pytest.mark.parametrize("servers, tools, failures, reason", NO_TOOLS.values(), ids=NO_TOOLS.keys())
def test_an_agent_without_tools_says_why(project, servers, tools, failures, reason):
    project.make(tools_waiting=True, tool_names=[], mcp_id=None, made_mcp_entry=False)
    project.platform.mcp_servers, project.platform.mcp_tools[3] = servers, tools
    project.platform.failures = failures
    assert only()["notes"] == ["它可以聊天，但是還沒接上工具。"]
    agent = only(check=True)
    assert (agent["state"], agent["can_chat"]) == ("tools_waiting", True)
    assert reason in agent["notes"][0]
    assert [one["text"] for one in agent["buttons"]] == ["接上工具", "修改", "刪除"]


# --- who can read it


def test_the_check_needs_a_login_and_both_need_this_computer(project, monkeypatch):
    for path in ("/api/project-agents", "/api/project-agents/check"):
        assert another_computer().get(path).json()["code"] == "not_this_computer"
    monkeypatch.setattr(server.STATE, "client", None)
    project.make()
    assert only()["name"] == "點心師傅"
    assert this_computer().get("/api/project-agents/check").status_code == 401


def test_an_old_login_ends(project):
    project.make()
    project.platform.failures["GET", "/agents/104"] = (401, {})
    assert this_computer().get("/api/project-agents/check").status_code == 401
    assert server.STATE.client is None


def test_the_page_can_get_each_script_that_it_names():
    client = this_computer()
    names = re.findall(r'<script src="([^"]+)"', client.get("/").text)
    assert {"/static/js/agent-list.js", "/static/js/project-agents.js", "/static/js/agent-pages.js"} <= set(names)
    for name in names:
        assert client.get(name).status_code == 200, name
