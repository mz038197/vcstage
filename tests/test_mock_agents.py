"""模擬模式 (docs/design/make-agent.md, section 12): a teacher sees each window with no login on the platform, and no file
of the project changes. Only the HTTP addresses and the command of the Coding Agent are used."""

import json
import shutil

import pytest
from clients import this_computer
from test_agent_command import run, run_raw
from window_project import FIELDS, Project, folder, listed, row  # noqa: F401 (fixtures)

from shell import agent_command, agent_files, mock, server
from shell.page_hint import PageHint

NAME, OLD = FIELDS["name"], "點心師傅"
ALL = "vans-mcp 全部"


class Mocked(Project):
    """A project in 模擬模式, with a page that asks 出題老師, and the student who logs in there."""

    def __init__(self, root, window, monkeypatch):
        super().__init__(root, window)
        self.monkeypatch = monkeypatch
        self.agents = mock.AGENTS

    def log_in(self):
        answer = this_computer().post("/api/login", json={"base_url": "http://mock.local", "email": "a@example.com",
                                                          "password": "x"})
        assert answer.status_code == 200, answer.text

    def space(self, number=1, **answer):
        return this_computer().post("/api/project-agents/space", json={"space_id": number, **answer})

    def send(self, file, choice, **given):
        return self.answer(self.plan("send", file), choice, **given)

    def edit(self, file, **changes):
        return self.answer(self.plan("edit", file), "save", fields={**FIELDS, **changes})

    def copied(self):
        """agents.json as VCStage has it: the copy."""
        return json.loads(server.AGENTS_FILE.read_text(encoding="utf-8"))

    def made(self):
        """The agents that VCStage made on the fake platform."""
        return [agent for space in (1, 2) for agent in self.agents.made_here(space)]


@pytest.fixture
def start(folder, monkeypatch):  # noqa: F811
    """start(case): VCStage in 模擬模式 with MITAC_MOCK_CASE=case, a login and Space 1."""
    stage = folder / "stage"
    stage.mkdir()
    (stage / "quiz.html").write_text('<script>agent.ask("q", { agent: "出題老師" })</script>', encoding="utf-8")
    (stage / "pages.json").write_text('[{"file": "quiz.html", "title": "測驗"}]', encoding="utf-8")
    (folder / ".env").write_text("MITAC_BASE_URL=http://real.test\nMITAC_EMAIL=real@example.com\n", encoding="utf-8")
    run_raw(folder)   # the files of the command
    before = Project(folder, None).files()
    monkeypatch.setattr(server, "STAGE", stage)
    monkeypatch.setattr(server, "MOCK", True)
    monkeypatch.setattr(server, "PAGE_HINT", PageHint())
    monkeypatch.setattr(mock, "STEP_SECONDS", 0)
    monkeypatch.setattr(mock, "add_note", lambda text: None)
    monkeypatch.setattr("shell.agent_delete.LOOK_AGAIN_SECONDS", 0)
    opened = []

    def start(case=""):
        monkeypatch.setattr(mock, "AGENTS", mock.MockAgents(ready=True, case=case))
        monkeypatch.setattr(server, "AGENTS_FILE", mock.copy_agents(folder) / "agents.json")
        opened.append(server.start_agent_window(8790))
        project = Mocked(folder, opened[0], monkeypatch)
        project.log_in()
        assert project.space().status_code == 200
        return project
    yield start
    for window in opened:
        window.stop()
        shutil.rmtree(server.AGENTS_FILE.parent, ignore_errors=True)
    after = Project(folder, None).files()
    assert {path: data for path, data in after.items() if before.get(path) != data} == {}
    assert after.keys() == before.keys()


def in_space():
    return [one for one in listed(check=True)["agents"] if one["in_space"]]


def found(name):
    return next(one for one in in_space() if one["name"] == name)


def codes(result):
    return result["ok"], result.get("code")


def chat_with(agent):
    return this_computer().post("/api/chat/partner", json={key: agent[key] for key in ("agent_id", "app_id")}
                                | ({"in_space": True} if agent.get("in_space") else {}))


def partner():
    return this_computer().get("/api/chat/partner").json()["partner"]["name"]


def talk():
    body = this_computer().post("/api/chat", json={"message": "你好"}).text
    events = [json.loads(line[6:]) for line in body.splitlines() if line.startswith("data: ")]
    return "".join(event.get("delta", "") for event in events)


# --- the whole way


def test_the_list_and_the_search_of_the_coding_agent(start):
    project = start()
    assert (row("出題老師")["state"], [page["title"] for page in row("出題老師")["pages"]]) == ("not_connected", ["測驗"])
    names = [(one["name"], one["can_chat"]) for one in in_space()]
    assert names.count((OLD, True)) == 2 and ("quiz_teacher", True) in names and ("story_writer", False) in names
    assert {one["agent_state"] for one in listed(check=True)["agents"]} == {"ok", "failed", "not_ready"}   # three lights

    code, answer = run(project.root, "list", "點心")
    assert (code, [one["name"] for one in answer["agents"]]) == (0, [OLD, OLD])


def test_the_whole_way_of_one_agent_with_the_windows(start):
    project = start()
    made = project.make(space_id=None)
    assert made["ok"], made
    assert (row()["state"], row()["can_chat"], row()["notes"]) == ("latest", True, [])

    assert project.edit(made["file"], personality="你是一位船長。")["ok"]
    [agent] = project.made()
    assert "船長" in agent["instruction"] and agent["tools"]["mcps"][0]["mcp_id"] == mock.VANS_MCP

    renamed = project.edit(made["file"], name="船長", personality="你是一位船長。")
    assert renamed["ok"] and (row("船長")["agent_id"], partner()) == (made["agent_id"], "船長")
    assert "我是「船長」" in talk()

    assert chat_with({**found("quiz_teacher"), "in_space": True}).status_code == 200
    assert partner() == "quiz_teacher" and "我是「quiz_teacher」" in talk()

    assert project.answer(project.plan("delete", made["file"]), "delete")["ok"]
    assert project.made() == [] and row("船長")["state"] == "not_sent"


def test_connect_an_agent_and_prepare_one(start):
    project = start()
    plan = project.plan("connect", name="出題老師", want="choose")
    assert {one["name"] for one in plan["agents"]} >= {"quiz_teacher", "story_writer"}
    assert project.answer(plan, "use", agent_id=found("quiz_teacher")["agent_id"])["ok"]
    assert (row("出題老師")["state"], row("出題老師")["can_chat"]) == ("ready", True)
    answer = this_computer().post("/api/agent/ask", json={"question": "推薦", "agent": "出題老師"})
    assert answer.json()["agent"] == "出題老師"

    writer = found("story_writer")
    assert project.answer(project.plan("connect", agent_id=writer["agent_id"]), "ready")["ok"]
    assert found("story_writer")["can_chat"]


def test_another_space_and_the_first_one_again(start):
    project = start()
    first = project.make(space_id=None)
    assert (project.space(2).status_code, project.space(2).json()["code"]) == (409, "agents_move")
    assert project.space(2, confirmed=True).status_code == 200
    assert row()["state"] == "other_space"
    second = project.send(first["file"], "send")
    assert second["ok"] and second["agent_id"] != first["agent_id"]
    assert row()["state"] == "latest" and len(project.made()) == 2


def test_the_commands_do_the_same(start):
    project = start()
    file = agent_files.create(server.AGENTS_FILE.parent, agent_files.Settings(**FIELDS))   # like a Coding Agent
    code, answer = run(project.root, "send", file)
    assert (code, answer["result"]) == (0, "created"), answer
    assert answer["message"].startswith(agent_command.NOT_MADE)
    code, answer = run(project.root, "use", str(found("quiz_teacher")["agent_id"]), "出題老師")
    assert (code, answer["result"]) == (0, "connected"), answer
    code, answer = run(project.root, "delete", file)
    assert (code, answer["code"], listed()["request"]["do"]) == (3, "waiting", "delete")
    assert len(project.made()) == 1


# --- MITAC_MOCK_CASE: one test for each case


def test_changed_shows_the_two_versions(start):
    project = start("changed")
    file = project.make(space_id=None)["file"]
    assert row()["state"] == "platform_changed"
    plan = project.plan("send", file)
    assert plan["window"] == "different" and "笑話" in plan["platform"]["personality"]
    assert project.answer(plan, "use_platform")["ok"]
    assert row()["state"] == "latest"   # the member changes it only one time


def test_no_right_makes_changes_and_deletes_nothing(start):
    project = start("no_right")
    answer = project.make(space_id=None)
    assert codes(answer) == (False, "no_right") and answer["details"]["status"] == 403
    assert project.made() == []


def test_no_list_shows_only_the_agents_that_can_chat(start):
    start("no_list")
    assert in_space() and all(one["can_chat"] for one in in_space())
    assert listed(check=True)["limits"]


def test_many_has_60_agents_in_the_space(start):
    start("many")
    assert len(in_space()) == mock.MANY == 60


def test_need_auth_waits_for_the_authorization(start):
    project = start("need_auth")
    file = project.make(space_id=None)["file"]
    assert (row()["state"], row()["can_chat"]) == ("tools_waiting", True)
    refused = project.answer(project.plan("create"), "make", fields={**FIELDS, "name": "另一個", "tools": ALL})
    assert codes(refused) == (False, "need_auth")
    project.log_in()
    assert project.send(file, "go_on")["ok"] and row()["state"] == "latest"


def test_no_model_makes_nothing(start):
    project = start("no_model")
    assert codes(project.ask_window("window/plan", do="create")) == (False, "no_model")
    assert project.made() == []


def test_not_sure_finds_the_agent_at_the_second_press(start):
    project = start("not_sure")
    stopped = project.make(space_id=None)
    assert codes(stopped) == (False, "not_sure") and row(check=False)["state"] == "half"
    assert project.resume(stopped["file"])["ok"]
    assert len(project.made()) == 1 and row()["state"] == "latest"


def test_used_cannot_be_deleted(start):
    project = start("used")
    file = project.make(space_id=None)["file"]
    refused = project.ask_window("window/plan", do="delete", file=file)
    assert codes(refused) == (False, "used_by_others") and mock.GROUP in refused["message"]
    assert len(project.made()) == 1


def test_a_file_that_cannot_be_read_does_not_stop_the_other_ones(tmp_path):
    """Another program has it, or it goes away in this moment."""
    here, copy = tmp_path / "project", tmp_path / "copy"
    (here / "agents" / "a.md").mkdir(parents=True)   # reading a folder fails like a closed file
    (here / "agents" / "b.md").write_text("new", encoding="utf-8")
    mock.copy_new_settings(here, copy)
    assert [path.name for path in (copy / "agents").iterdir()] == ["b.md"]
    (copy / "agents" / "b.md").write_text("of the window", encoding="utf-8")   # newer than the project
    mock.copy_new_settings(here, copy)
    assert (copy / "agents" / "b.md").read_text(encoding="utf-8") == "of the window"


def test_an_unknown_case_says_which_ones_there_are(monkeypatch, capsys):
    monkeypatch.setenv("MITAC_MOCK_CASE", "nothing")
    assert mock.case_from_env() == ""
    said = capsys.readouterr().out
    assert "nothing" in said and all(case in said for case in mock.CASES)


@pytest.mark.parametrize("name, light", [("quiz_teacher", "ok"), ("weather_reporter", "failed"), ("story_writer", "not_ready")])
def test_the_window_of_an_agent_opens_with_each_light(start, name, light):
    project = start()
    agent = project.plan("agent", agent_id=found(name)["agent_id"])["agent"]
    assert (agent["name"], agent["agent_state"], bool(agent["unhealthy"])) == (name, light, light == "failed")


def test_the_group_names_the_agent_in_it(start):
    project = start()
    group = project.plan("agent", agent_id=found("tour_group")["agent_id"])["agent"]
    assert group["members"] == [{"agent_id": found("city_guide")["agent_id"], "name": "city_guide"}]


def test_the_tools_can_be_ticked_and_saved_and_no_file_of_the_project_changes(start):
    project = start()
    before = project.files()
    for name in ("quiz_teacher", OLD):   # one with no tools, and one with 我的工具
        number = found(name)["agent_id"]
        plan = project.plan("agent", agent_id=number)
        vans, other = plan["agent"]["tools"]["groups"]
        assert {"name": "send_email", "about": "寄信"} in vans["tools"] and "第 3 步" in other["note"]
        result = project.answer(plan, "save", changes={"tools": {str(vans["mcp_id"]): ["send_email"]}})
        assert (result["ok"], result["notes"]) == (True, [])
        assert project.plan("agent", agent_id=number)["agent"]["tools"]["groups"][0]["ticked"] == ["send_email"]
    assert project.files() == before


def test_an_agent_whose_provider_is_gone_can_be_repaired(start):
    project = start()
    asked = {"agent_id": found(mock.LOST_PROVIDER)["agent_id"]}
    plan = project.plan("agent", **asked)
    assert (plan["agent"]["agent_state"], plan["agent"]["fix"]["what"]) == ("failed", "provider")
    first, second = plan["agent"]["model"]["providers"]
    assert project.ask_window("window/models", provider_id=second["id"])["models"] is None   # the student types the name
    name = project.ask_window("window/models", provider_id=first["id"])["models"][0]
    result = project.answer(plan, "save", changes={"model": {"provider_id": first["id"], "model_name": name}})
    assert (result["ok"], result["notes"]) == (True, [])
    after = project.plan("agent", **asked)
    assert (after["agent"]["agent_state"], after["agent"]["fix"], after["agent"]["model"]["model_name"]) == ("ok", None, name)
    assert project.answer(after, "save", changes={"model": {"provider_id": None, "model_name": None}})["ok"]
    assert "mock-model" in project.plan("agent", **asked)["agent"]["model"]["standard"]["text"]


def test_without_a_default_model_the_default_cannot_be_chosen(start):
    project = start("no_model")
    plan = project.plan("agent", agent_id=found("quiz_teacher")["agent_id"])
    assert plan["agent"]["model"]["standard"]["can"] is False


def test_an_account_with_no_right_cannot_save_the_tools(start):
    project = start("no_right")
    plan = project.plan("agent", agent_id=found("quiz_teacher")["agent_id"])
    result = project.answer(plan, "save", changes={"tools": {"3": ["send_email"]}})
    assert result["code"] == "no_right" and "什麼都沒有變" in result["message"]
