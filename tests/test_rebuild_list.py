"""重新建立名單 after agents.json broke (docs/design/make-agent.md, section 11.1; docs/design/page-question.md, section 4.3)."""

import os

import pytest
from clients import this_computer
from window_project import FIELDS, folder, listed, platform, project, row  # noqa: F401  (fixtures)

BROKEN = "{ 壞掉的內容"


def rebuild(space_id=2):
    return this_computer().post("/api/project-agents/rebuild", json={"space_id": space_id})


def break_list(project, text=BROKEN):  # noqa: F811
    (project.root / "agents.json").write_text(text, encoding="utf-8")


def texts(project):  # noqa: F811
    """The text of agents.json and of each file that VCStage put next to it."""
    return {file.name: file.read_text(encoding="utf-8") for file in project.root.glob("agents.json*")}


def test_a_repaired_file_works_after_reading_it_again(project):  # noqa: F811
    project.make()
    good = texts(project)["agents.json"]
    break_list(project)
    assert "壞了" in listed()["error"]
    break_list(project, good)
    assert listed()["error"] is None and row()["can_chat"]


def test_the_new_list_has_the_agents_that_this_project_made_in_the_space(project, platform):  # noqa: F811
    here, there = project.make(), project.make(name="點心師傅")
    record = project.root / "agents" / f"{there['file']}.record.json"
    record.write_text(record.read_text(encoding="utf-8").replace('"space_id": 2', '"space_id": 3'), encoding="utf-8")
    (project.root / ".vcstage" / "made-agents.json").unlink()
    break_list(project)
    sent = list(platform.sent)

    assert rebuild().json() == {"ok": True, "backup": "agents.json.bak"}

    names = project.names()
    assert (names["space_id"], names["default"]) == (2, "")   # nobody becomes it in silence
    assert [(one["name"], one["app_id"], one["agent_id"]) for one in names["agents"]] == \
        [(FIELDS["name"], here["app_id"], here["agent_id"])]
    assert texts(project)["agents.json.bak"] == BROKEN and platform.sent == sent
    assert row()["can_chat"]


def test_without_an_agent_of_this_project_the_new_list_is_empty(project):  # noqa: F811
    break_list(project)
    assert rebuild(3).status_code == 200
    assert project.names() == {"space_id": 3, "default": "", "agents": []}


def test_a_later_bak_gets_a_number_and_the_old_ones_stay(project):  # noqa: F811
    for text in ("{ 1", "{ 2", "{ 3"):
        break_list(project, text)
        assert rebuild().status_code == 200
    kept = texts(project)
    assert [kept.pop(name) for name in ("agents.json.bak", "agents.json.bak.2", "agents.json.bak.3")] == \
        ["{ 1", "{ 2", "{ 3"]
    assert kept.keys() == {"agents.json"}


def test_when_it_cannot_write_the_broken_file_stays(project, monkeypatch):  # noqa: F811
    break_list(project)

    def refuse(*_):
        raise PermissionError(13, "Permission denied")
    monkeypatch.setattr(os, "replace", refuse)
    assert rebuild().status_code == 500
    assert texts(project) == {"agents.json": BROKEN}


def test_a_list_that_works_now_stays(project):  # noqa: F811
    this_computer().post("/api/project-agents/space", json={"space_id": 2})   # for example, a git pull repaired it
    before = texts(project)
    refused = rebuild(3)
    assert (refused.status_code, refused.json()["code"]) == (409, "list_works")
    assert texts(project) == before


@pytest.mark.parametrize("action", ["space", "create"])
def test_a_broken_list_is_never_written_over_by_other_work(project, action):  # noqa: F811
    break_list(project)
    if action == "space":
        assert this_computer().post("/api/project-agents/space", json={"space_id": 2}).status_code == 400
    else:
        assert project.plan("create")["code"] == "list_broken"
    assert texts(project) == {"agents.json": BROKEN}
