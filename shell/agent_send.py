"""The button "send" of a row: 繼續, 看差別, 接上工具 and so on (docs/design/make-agent.md, section 4.2).

The state of the agent says which window opens, not the address of the window.
"""

from __future__ import annotations

from typing import Callable

from . import agent_delete, agent_make, agent_versions, project_agents_list
from .agent_work import Desk, Plan, check_file_name, no_such_file


def plan_broken(desk: Desk, file: str) -> Plan:
    """What is wrong in the file, also when it was never sent."""
    agent_make.written_file(desk, file)
    return agent_versions.plan(desk, file)   # it is not broken any more


# The state of the row: the function that gives the plan. A new state needs only its line.
WINDOWS: dict[str, Callable[[Desk, str], Plan]] = {
    "half": agent_make.plan_resume,
    "not_sent": agent_make.plan_written,
    "other_space": agent_make.plan_written,
    "half_deleted": agent_delete.plan_put_back,
    # The platform decides between these: the file cannot tell if somebody changed the agent there.
    **dict.fromkeys(("half_updated", "tools_waiting", "changed", "not_listed", "latest"), agent_versions.plan),
    # Nothing can be sent. find_mine() in the same function says why.
    **dict.fromkeys(("record_broken", "file_gone"), agent_versions.plan),
    "broken": plan_broken,
}


def plan(desk: Desk, file: str | None) -> Plan:
    check_file_name(file)
    rows = project_agents_list.from_files(desk.place, desk.agents())
    row = next((row for row in rows if row["file"] == file), None)
    if row is None:
        raise no_such_file(file)
    return WINDOWS[row["state"]](desk, file)
