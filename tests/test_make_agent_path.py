"""The whole path (docs/design/make-agent.md, sections 4.1, 12 and 15.1): the window makes an agent, the list shows it,
the chat talks to it, and a page finds it by its name. Only the addresses of VCStage and of the window are used."""

import json

import pytest
import requests
import uvicorn
from clients import is_closed, this_computer
from dotenv import dotenv_values
from window_project import FIELDS, Project, folder, listed, platform, project, row  # noqa: F401 (fixtures)

from shell import agent_files, mock, server

QUIZ = {"name": "出題老師", "purpose": "出選擇題", "app_id": 81, "app_name": "quiz_teacher"}
LOST = {"detail": "the model server is down", "error_type": "UpstreamError"}


def partner():
    return (this_computer().get("/api/chat/partner").json()["partner"] or {}).get("name")


def talk_to_made():
    """和它聊 in the window: VCStage reads who it is, and changes the 聊天對象."""
    assert this_computer().post("/api/chat/partner", json=listed()["window"]["made"]).status_code == 200


def chat(text="你好"):
    body = this_computer().post("/api/chat", json={"message": text}).text
    events = [json.loads(line[len("data: "):]) for line in body.splitlines() if line.startswith("data: ")]
    return "".join(event.get("delta", "") for event in events), next((e for e in events if "error" in e), None)


def ask_page(**body):
    return this_computer().post("/api/agent/ask", json={"question": "推薦", **body})


# --- the whole path


def test_a_new_project_makes_an_agent_and_the_list_the_chat_and_a_page_find_it(project, platform):
    assert listed()["agents"] == [] and partner() is None
    plan = project.ask_window("window/plan", do="create")
    assert plan["spaces"] == [{"id": 2, "name": "Space"}]

    made = project.make()
    assert made["ok"], made
    assert row()["can_chat"] and row()["app_id"] == made["app_id"]
    assert row()["notes"] == ["這個 Space 沒有 vans-mcp，所以它只能聊天。請問老師。"]
    talk_to_made()
    assert (partner(), chat()) == ("海盜店長", ("配司康", None))
    assert ask_page(agent="海盜店長").json() == {"answer": "配司康", "agent": "海盜店長"}
    assert ask_page().json()["agent"] == "海盜店長"   # the first agent of the project


def test_a_project_with_a_list_keeps_its_default_and_its_chat_until_the_student_presses(project):
    (project.root / "agents.json").write_text(json.dumps(
        {"space_id": 2, "default": "出題老師", "agents": [QUIZ]}), encoding="utf-8")
    assert partner() == "出題老師"

    assert project.make(space_id=None)["ok"]
    assert partner() == "出題老師" and project.names()["default"] == "出題老師"
    assert row()["can_chat"]
    talk_to_made()
    assert partner() == "海盜店長" and ask_page().json()["agent"] == "出題老師"


def test_chat_with_the_new_agent_during_a_reply_works_after_the_reply(project, platform, monkeypatch):
    """和它聊 in the window during a reply: nobody takes over in the middle, and VCStage still knows who comes next."""
    (project.root / "agents.json").write_text(json.dumps(
        {"space_id": 2, "default": "出題老師", "agents": [QUIZ]}), encoding="utf-8")
    assert project.make(space_id=None)["ok"]
    refused = []
    platform.on_question = lambda: refused.append(
        this_computer().post("/api/chat/partner", json=listed()["window"]["made"]))
    assert chat() == ("配司康", None)
    assert (refused[0].status_code, refused[0].json()["code"], partner()) == (409, "chat_running", "出題老師")
    talk_to_made()
    assert partner() == "海盜店長"


def test_a_project_with_only_env_keeps_its_agent_for_the_chat_and_the_pages(project, platform, monkeypatch):
    monkeypatch.setenv("MITAC_SPACE_ID", "2")
    monkeypatch.setenv("MITAC_APP_ID", "81")
    assert project.make(space_id=None)["ok"]
    assert project.names()["default"] == "quiz_teacher" == partner()


@pytest.mark.parametrize("call", [("POST", "/agents"), ("POST", "/apps"), ("POST", "/attach_agent")])
def test_go_on_after_an_interruption_makes_one_agent_and_one_app(project, platform, call):
    platform.failures[call] = (500, LOST)
    stopped = project.make()
    assert stopped["details"]["platform_says"] == LOST["detail"]
    half = row(check=False)
    assert (half["state"], half["buttons"], half["details"]) == ("half", [{"text": "繼續", "do": "send"}], stopped["details"])
    assert stopped["message"] in half["notes"]
    assert listed()["window"]["made"] is None

    platform.failures.clear()
    assert project.ask_window("window/plan", do="send", file=stopped["file"])["name"] == "海盜店長"
    assert project.resume(stopped["file"])["ok"]
    assert (len(platform.agents), len(platform.apps)) == (1, 2)   # the App 81 was there before
    assert row()["can_chat"] and row()["details"] is None


# --- the 詳細內容 of the platform


def test_a_row_without_words_for_the_failure_does_not_show_its_details(project, platform):
    """A 刪除 that the platform refused changed nothing, so the row is as before. The window says why it stopped."""
    project.make()
    file, number = row()["file"], row()["agent_id"]
    platform.failures["DELETE", f"/agents/{number}"] = (500, LOST)
    plan = project.ask_window("window/plan", do="delete", file=file)
    stopped = project.ask_window("window/answer", plan_id=plan["plan_id"], choice="delete")
    assert not stopped["ok"] and stopped["details"]["platform_says"] == LOST["detail"]
    assert row()["state"] == "tools_waiting" and row()["details"] is None   # as after the making


def test_the_details_are_in_the_list_and_the_chat_and_not_on_the_stage(project, platform):
    project.make()
    talk_to_made()
    platform.failures["run"] = (500, LOST)
    assert chat()[1]["details"]["platform_says"] == LOST["detail"]
    page = ask_page(agent="海盜店長")
    assert page.status_code == 502 and "down" not in page.text and "details" not in page.json()

    platform.failures["GET", f"/agents/{row()['agent_id']}"] = (500, LOST)
    assert row()["details"]["platform_says"] == LOST["detail"]
    platform.failures["GET", "/apps"] = (500, LOST)
    answer = listed(check=True)
    assert answer["note"] and answer["details"]["platform_says"] == LOST["detail"]


def test_the_list_uses_the_same_vans_mcp_as_the_making(project, platform):
    """Of two, the authorized one counts. The other one would say that there is no authorization."""
    url = "https://mcp.vanscoding.com/mcp"
    platform.mcp_servers = [{"id": 3, "mcp_name": "a", "url": url}, {"id": 8, "mcp_name": "b", "url": url}]
    platform.mcp_tools, platform.connected_mcps = {8: ["calendar"]}, {8}
    platform.failures["GET", "/mcp_servers/3/tools"] = (428, {})
    made = project.make()
    assert "清單裡沒有「我的工具」" in made["notes"][0]
    assert row()["notes"] == made["notes"]


# --- the start and the end of VCStage


def test_a_second_vcstage_in_the_same_folder_shows_the_reason(project, capsys):
    first = listed()["window"]
    assert first["url"] == project.window.url and first["problem"] is None
    assert server.start_agent_window(8800) is None
    second = listed()["window"]
    assert second["url"] is None
    assert second["problem"] == "同一個資料夾已經開著另一個 VCStage。請在先開的那一個操作。"
    assert second["problem"] in capsys.readouterr().out


def test_a_window_that_cannot_start_does_not_stop_vcstage(folder, monkeypatch):
    def broken(*_, **__):
        raise RuntimeError("連接埠沒有回應。")
    monkeypatch.setattr(server.agent_window, "start", broken)
    assert server.start_agent_window(8790) is None
    assert listed()["window"]["problem"] == "「建立 agent」的視窗沒有啟動：連接埠沒有回應。"


def run_main(monkeypatch, during):
    """uv run app, with during() in place of the time that the stage is open."""
    monkeypatch.setattr(server.sys, "argv", ["app", "--no-browser"])
    monkeypatch.setattr(uvicorn, "run", lambda *_, **__: during())
    monkeypatch.setattr(server, "start_tool_port", lambda: (None, "沒有啟動"))
    server.main()


def test_the_window_opens_and_closes_with_vcstage(folder, monkeypatch):
    seen = []

    def during():
        seen.append(server.STATE.agent_window)
        assert requests.get(listed()["window"]["url"], timeout=5).status_code == 200
        assert not is_closed(seen[0])
    run_main(monkeypatch, during)
    assert is_closed(seen[0])


# --- 模擬模式


@pytest.mark.parametrize("space_id", [None, 12], ids=["a new project", "a project with a real agent"])
def test_the_path_in_mock_mode_changes_no_file(folder, monkeypatch, space_id):
    monkeypatch.setattr(server, "MOCK", True)
    monkeypatch.setattr(mock, "AGENTS", mock.MockAgents())
    monkeypatch.setattr(mock, "STEP_SECONDS", 0)
    monkeypatch.setattr(mock, "add_note", lambda text: pytest.fail("a note goes into app.db"))
    (folder / ".env").write_text("MITAC_BASE_URL=http://real.test\nMITAC_EMAIL=real@example.com\n", encoding="utf-8")
    if space_id:   # its agent is on the real platform, so 模擬模式 cannot find it
        real = agent_files.Settings("點心師傅", "推薦點心", "你會做點心")
        agent_files.create(folder, real)
        [file] = agent_files.read_all(folder)
        agent_files.write_record(folder, file, {
            "space_id": 12, "agent_id": 104, "platform_name": "snack", "app_id": 90, "sent": vars(real),
            "platform": {"description": "點心師傅：推薦點心", "instruction": "你會做點心"}, "mcp_id": None,
            "tool_names": [], "made_mcp_entry": False, "tools_waiting": True})
        (folder / "agents.json").write_text(json.dumps({"space_id": 12, "default": "", "agents": [
            agent_files.list_entry(agent_files.read_record(folder, file))]}), encoding="utf-8")
    places = []

    def during():
        login = {"base_url": "http://mock.local", "email": "a@example.com", "password": "x"}
        assert this_computer().post("/api/login", json=login).status_code == 200
        window = Project(folder, server.STATE.agent_window)
        plan = window.ask_window("window/plan", do="create")
        assert plan["ok"], plan
        made = window.make(space_id=None if space_id else plan["spaces"][0]["id"])
        assert made["ok"] and made["agent_id"] >= 1000, made
        assert row()["can_chat"] and row()["state"] == "latest"
        if space_id:
            assert row("點心師傅")["state"] == "gone"
        talk_to_made()
        assert "我是「海盜店長」" in chat()[0]
        assert ask_page(agent="海盜店長").json()["agent"] == "海盜店長"
        this_computer().post("/api/login", json=login)
        assert row()["can_chat"]   # it stays after a new login
        places.append(server.AGENTS_FILE.parent)

    before = Project(folder, None).files()
    run_main(monkeypatch, during)
    assert Project(folder, None).files() == before
    assert dotenv_values(folder / ".env")["MITAC_BASE_URL"] == "http://real.test"
    assert places and not places[0].exists()
