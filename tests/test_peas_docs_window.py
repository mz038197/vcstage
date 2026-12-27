"""The 參考資料 in the window of a PEAS agent (docs/adr/0020): what the 確認視窗 gets through its port. The student sees it in
peas_agents_page.js. The reasons themselves are in test_peas_docs.py."""

import json

from fake_router import router  # noqa: F401 (a fixture)
from peas_project import peas  # noqa: F401 (a fixture)
from test_agent_source import CAPTAIN, COOK
from test_mock_agents import found, start  # noqa: F401 (start is a fixture)
from test_peas_docs import put
from test_peas_my_tools import tools, window  # noqa: F401 (fixtures)
from window_project import folder  # noqa: F401 (a fixture)

from shell import agent_files, peas_docs, server

ADD = {"kinds": [".pdf", ".docx", ".txt", ".md"], "most_bytes": 10 * 1024 * 1024, "too_large": "檔案太大，一份最多 10 MB"}
NONE = {"files": [], "note": "還沒有，可以放在 .peas/docs/", "add": ADD}
BIG5 = "班規".encode("big5")
RULES = {"name": "班規.txt", "reason": None}
OLD = {"name": "舊的.txt", "reason": "不是 UTF-8，請用 UTF-8 重新存檔"}


def shown(window, file="captain"):  # noqa: F811
    return window.plan("agent", file)["agent"]["docs"]


def test_without_a_file_it_says_where_to_put_one(tools, window):  # noqa: F811
    assert shown(window) == NONE
    (tools.root / ".peas" / "docs").mkdir(parents=True)
    assert shown(window) == NONE


def test_each_agent_shows_the_same_files(tools, window):  # noqa: F811
    put(tools)
    put(tools, "社團.md")
    put(tools, "舊的.txt", BIG5)
    assert shown(window) == shown(window, "cook") == {"files": [RULES, {"name": "社團.md", "reason": None}, OLD], "note": None, "add": ADD}


def test_only_files_that_do_not_work(tools, window):  # noqa: F811
    put(tools, "舊的.txt", BIG5)
    assert shown(window) == {"files": [OLD], "note": None, "add": ADD}


def test_the_reason_is_the_one_of_the_reader(tools, window):  # noqa: F811
    put(tools, "分數.xlsx")
    put(tools, "空的.md", " \n")
    broken = {one.name: one.reason for one in peas_docs.read(tools.root).unusable}
    assert len(broken) == 2 and {one["name"]: one["reason"] for one in shown(window)["files"]} == broken


def test_a_window_that_opens_again_shows_the_changes(tools, window):  # noqa: F811
    file = put(tools)
    assert shown(window)["files"] == [RULES]
    file.write_bytes(BIG5)
    assert shown(window)["files"] == [{**OLD, "name": "班規.txt"}]
    file.unlink()
    assert shown(window) == NONE


def test_a_name_that_is_no_text_does_not_close_the_window(tools, window):  # noqa: F811
    """For example a file from an old zip file, on Linux."""
    put(tools, "old\udce9.txt")
    assert [one["name"] for one in shown(window)["files"]] == ["old?.txt"]


def test_it_stays_when_nobody_can_read_the_ticks(tools, window):  # noqa: F811
    put(tools)
    (tools.root / "agents" / "captain.peas.json").write_text("{broken", encoding="utf-8")
    assert window.plan("agent", "captain")["agent"]["tools"]["groups"] is None
    assert shown(window) == {"files": [RULES], "note": None, "add": ADD}


def test_it_is_no_tool_and_a_save_cannot_change_it(tools, window):  # noqa: F811
    put(tools)
    plan = window.plan("agent", "captain")
    assert "參考資料" not in json.dumps(plan["agent"]["tools"], ensure_ascii=False)
    assert not window.answer(plan, "save", changes={"docs": {"班規.txt": False}})["ok"]
    assert window.answer(window.plan("agent", "captain"), "save", changes={"tools": {"my_tools": False}})["ok"]
    assert shown(window)["files"] == [RULES]


def test_the_mock_mode_shows_the_files_of_the_project_and_agent_builder_has_none(start):  # noqa: F811
    """模擬模式 works with a copy of the agents. The student and the Coding Agent put a file into the project."""
    window = start()  # noqa: F811
    file = put(window)
    other = window.plan("agent", agent_id=found("quiz_teacher")["agent_id"])["agent"]
    assert other["tools"]["groups"] and "docs" not in other
    agent_files.write_json(server.AGENTS_FILE.parent / "agent-source.json", {"source": "peas"})
    (server.AGENTS_FILE.parent / "agents").mkdir(exist_ok=True)
    for name, settings in (("captain", CAPTAIN), ("cook", COOK)):
        agent_files.settings_path(server.AGENTS_FILE.parent, name).write_text(agent_files.as_text(settings), encoding="utf-8")
        assert shown(window, name) == {"files": [RULES], "note": None, "add": ADD}
    file.unlink()
    assert shown(window) == NONE
