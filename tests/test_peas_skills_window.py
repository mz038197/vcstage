"""The Skill line in the window of a PEAS agent (docs/adr/0019): what the 確認視窗 gets through its port. The student sees it in
peas_agents_page.js. The reasons come from the table of test_peas_skill_files.py."""

import json
import shutil

import pytest
from fake_router import router  # noqa: F401 (a fixture)
from peas_project import peas  # noqa: F401 (a fixture)
from test_agent_source import CAPTAIN, COOK
from test_mock_agents import found, start  # noqa: F401 (start is a fixture)
from test_peas_my_tools import tools, window  # noqa: F401 (fixtures)
from test_peas_skill_files import BROKEN
from test_peas_skills import skill
from window_project import folder  # noqa: F401 (a fixture)

from shell import agent_files, server

NONE = {"names": [], "broken": [], "note": "還沒有，可以放在 .peas/skills/"}

ONE_FOR_EACH_REASON = {reason: make for make, reason in BROKEN.values()}


def line(window, file="captain"):  # noqa: F811
    return window.plan("agent", file)["agent"]["tools"]["skills"]


def test_the_line_has_the_names_and_each_agent_shows_the_same(tools, window):  # noqa: F811
    skill(tools)
    skill(tools, "be-a-manager", "扮演店長時")
    assert line(window) == line(window, "cook") == {"names": ["be-a-manager", "check-order"], "broken": [], "note": None}


def test_without_a_skill_the_line_says_where_to_put_one(tools, window):  # noqa: F811
    assert line(window) == NONE
    (tools.root / ".peas" / "skills").mkdir(parents=True)
    assert line(window) == NONE


@pytest.mark.parametrize("reason, make", ONE_FOR_EACH_REASON.items())
def test_a_broken_skill_is_in_the_line_with_its_reason(tools, window, reason, make):  # noqa: F811
    make(tools)
    broken = [{"name": "broken", "reason": reason}]
    assert line(window) == {"names": [], "broken": broken, "note": None}
    skill(tools)
    assert line(window) == line(window, "cook") == {"names": ["check-order"], "broken": broken, "note": None}


def test_a_window_that_opens_again_shows_the_changes(tools, window):  # noqa: F811
    here = skill(tools)
    assert line(window)["names"] == ["check-order"]
    (here / "SKILL.md").unlink()
    assert line(window) == {"names": [], "broken": [{"name": "check-order", "reason": "資料夾裡沒有 SKILL.md"}], "note": None}
    shutil.rmtree(here)
    skill(tools, "new-one")
    assert line(window)["names"] == ["new-one"]


def test_a_name_that_is_no_text_does_not_close_the_window(tools, window):  # noqa: F811
    """For example a folder from an old zip file, on Linux."""
    skill(tools, "old\udce9")
    shown = line(window)
    assert [*shown["names"], *(one["name"] for one in shown["broken"])] == ["old?"]


def test_the_line_stays_when_nobody_can_read_the_ticks(tools, window):  # noqa: F811
    skill(tools)
    (tools.root / "agents" / "captain.peas.json").write_text("{broken", encoding="utf-8")
    shown = window.plan("agent", "captain")["agent"]["tools"]
    assert shown["groups"] is None and "agents/captain.peas.json" in shown["note"]
    assert shown["skills"] == line(window, "cook") == {"names": ["check-order"], "broken": [], "note": None}


def test_the_line_is_no_group_and_a_save_cannot_change_it(tools, window):  # noqa: F811
    skill(tools)
    plan = window.plan("agent", "captain")
    assert [one["name"] for one in plan["agent"]["tools"]["groups"]] == ["我的工具", "這台電腦", "vans-mcp"]
    assert not window.answer(plan, "save", changes={"tools": {"skills": True}})["ok"]
    assert window.answer(window.plan("agent", "captain"), "save", changes={"tools": {"my_tools": False}})["ok"]
    assert json.loads((tools.root / "agents" / "captain.peas.json").read_text(encoding="utf-8")) == {"my_tools": False}


# --- 模擬模式 and Agent Builder


def test_the_mock_mode_shows_the_line_of_the_project_and_agent_builder_has_none(start):  # noqa: F811
    """模擬模式 works with a copy of the agents. The student and the Coding Agent put a Skill into the project."""
    window = start()  # noqa: F811
    skill(window)
    other = window.plan("agent", agent_id=found("quiz_teacher")["agent_id"])["agent"]["tools"]
    assert other["groups"] and "skills" not in other
    agent_files.write_json(server.AGENTS_FILE.parent / "agent-source.json", {"source": "peas"})
    (server.AGENTS_FILE.parent / "agents").mkdir(exist_ok=True)
    for file, settings in (("captain", CAPTAIN), ("cook", COOK)):
        agent_files.settings_path(server.AGENTS_FILE.parent, file).write_text(agent_files.as_text(settings), encoding="utf-8")
        assert line(window, file) == {"names": ["check-order"], "broken": [], "note": None}
    shutil.rmtree(window.root / ".peas")
    assert line(window) == NONE
