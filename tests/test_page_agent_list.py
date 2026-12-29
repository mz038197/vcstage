"""GET /api/agent/list: the agent 清單 that a page gets with agent.list (docs/adr/0025, docs/design/page-question.md, section 3.5)."""

import json

import pytest
from clients import another_computer, this_computer
from fake_router import router  # noqa: F401 (a fixture)
from peas_project import peas  # noqa: F401 (a fixture)
from test_page_agents import PIRATE, TEACHER, stage  # noqa: F401 (a fixture)
from window_project import folder, platform, project, row  # noqa: F401 (fixtures)

from shell import agent_files, server


def get(browser=None):
    return (browser or this_computer()).get("/api/agent/list")


def names():
    return [one["name"] for one in get().json()["agents"]]


def ask(name):
    return this_computer().post("/api/agent/ask", json={"question": "你好", "agent": name})


def mark_as_made_by_an_agent(root, name):
    [file] = [file for file, one in agent_files.read_all(root).items() if one.settings.name == name]
    path = agent_files.record_path(root, file)
    path.write_text(json.dumps({**json.loads(path.read_text(encoding="utf-8")), "made_by_agent": True}), encoding="utf-8")


# --- Agent Builder


def test_a_page_gets_the_name_the_purpose_and_who_made_it(project):  # noqa: F811
    project.make(name="北境王國")
    project.make(name="店長")
    mark_as_made_by_an_agent(project.root, "北境王國")
    answer = get()
    assert answer.status_code == 200
    found = {one["name"]: one for one in answer.json()["agents"]}
    assert {name: one["made_by_agent"] for name, one in found.items()} == {"北境王國": True, "店長": False}
    assert all(set(one) == {"name", "purpose", "made_by_agent"} and one["purpose"] for one in found.values())


def test_it_needs_no_login_and_does_not_ask_the_platform(stage, monkeypatch):  # noqa: F811
    stage.list(PIRATE, TEACHER)
    monkeypatch.setattr(server.STATE, "client", None)
    assert get().json() == {"agents": [
        {"name": "海盜店長", "purpose": "用海盜的口氣聊天", "made_by_agent": False},
        {"name": "出題老師", "purpose": "出選擇題", "made_by_agent": False}]}


def test_an_agent_that_a_page_cannot_ask_is_not_in_it(stage):  # noqa: F811
    stage.list(PIRATE, {**TEACHER, "app_id": None})
    stage.settings("story", "說書人")   # not sent yet
    assert names() == ["海盜店長"]
    assert [ask(name).json()["code"] for name in ("出題老師", "說書人")] == ["agent_no_app", "agent_not_created"]


def test_an_agent_whose_delete_stopped_in_the_middle_is_not_in_it(project, platform):  # noqa: F811
    project.make(name="店長")
    project.make(name="法國")
    [file] = [file for file, one in agent_files.read_all(project.root).items() if one.settings.name == "法國"]
    assert sorted(names()) == ["店長", "法國"]
    platform.failures["DELETE", f"/apps/{row('法國', check=False)['app_id']}"] = (500, {})
    assert not project.answer(project.plan("delete", file), "delete")["ok"]
    assert row("法國", check=False)["state"] == "half_deleted"
    assert names() == ["店長"]


def test_a_project_without_a_list_has_no_agents(stage):  # noqa: F811
    assert (get().status_code, get().json()) == (200, {"agents": []})


def test_a_broken_list_gives_the_same_error_as_a_question(stage):  # noqa: F811
    server.AGENTS_FILE.write_text("{", encoding="utf-8")
    assert (get().status_code, get().json()) == (ask("海盜店長").status_code, ask("海盜店長").json())
    assert get().json()["code"] == "list_broken"


def test_a_file_that_another_program_has_gives_an_error_in_chinese(stage, monkeypatch):  # noqa: F811
    stage.list(PIRATE)

    def closed(*_):
        raise PermissionError("closed")
    monkeypatch.setattr(agent_files, "all_work", closed)
    assert (get().status_code, get().json()) == (502, {"error": "現在讀不到 agent 清單。請過一下再試。", "code": "agent_error"})


def test_a_classmate_does_not_get_it(stage):  # noqa: F811
    stage.list(PIRATE)
    answer = get(another_computer())
    assert (answer.status_code, answer.json()["code"]) == (403, "not_this_computer")
    assert "海盜店長" not in answer.text


# --- PEAS


def test_with_peas_it_has_each_agent_that_works(peas):  # noqa: F811
    agent_files.settings_path(peas.root, "broken").write_text("這不是 Agent 設定", encoding="utf-8")
    answer = get().json()["agents"]
    assert [one["name"] for one in answer] == ["船長", "廚師"]
    assert all(set(one) == {"name", "purpose", "made_by_agent"} and one["purpose"] and one["made_by_agent"] is False for one in answer)
    assert ask(answer[0]["name"]).status_code == 200


@pytest.mark.parametrize("made", [True, False])
def test_with_peas_the_record_says_that_an_agent_made_it(project, made):  # noqa: F811
    project.make(name="店長")
    if made:
        mark_as_made_by_an_agent(project.root, "店長")
    (project.root / "agent-source.json").write_text('{"source": "peas"}', encoding="utf-8")
    assert [(one["name"], one["made_by_agent"]) for one in get().json()["agents"]] == [("店長", made)]


def test_with_peas_a_broken_record_does_not_stop_the_list(peas):  # noqa: F811
    agent_files.record_path(peas.root, "captain").write_text("{", encoding="utf-8")
    assert [(one["name"], one["made_by_agent"]) for one in get().json()["agents"]] == [("船長", False), ("廚師", False)]
