"""The agents that an agent made (docs/adr/0024): which ones they are, and how many there can be.

The 建立記錄 of each one says it, so it is in git. Nobody knows which agent made it, and the platform knows nothing about it.
own_agents_work.py makes and deletes them.
"""

from __future__ import annotations

from . import agent_files, agent_list, project_agents_list
from .agent_files import Place
from .agent_work import Stop, stops
from .project_agents_list import Row

MOST = 20   # in the whole project
DELETE_TOOL = "delete_agent"   # shell/builtin_tools/delete_agent.py


def read(place: Place, agents: dict | None) -> list[Row]:
    """The oldest first, also the half-done ones."""
    made = [row for row in project_agents_list.read_rows(place, agents) if row.made_by_agent and "other_space" not in row.states]
    return sorted(made, key=lambda row: (row.place is None, row.place or 0))


def can_be_deleted(place: Place, row: Row) -> bool:
    """Not a half-made one, and not one that this computer did not make: they wait for the student (agent_update.find_mine)."""
    if row.agent_id is None or "half" in row.states:
        return False
    if "half_deleted" in row.states:
        return True
    made = row.record and agent_files.find_made(place, row.record["space_id"], row.file)
    return bool(made) and made.get("agent_id") == row.agent_id


def names(place: Place, rows: list[Row]) -> str:
    """The ones that can be deleted, with their numbers."""
    known = [f"{row.name}（編號 {row.agent_id}）" for row in rows if can_be_deleted(place, row)]
    return f"現在可以刪的：{'、'.join(known)}。" if known else "現在沒有可以刪的 agent。"


def with_names(answer: dict, place: Place) -> dict:
    """The answer of list_my_tools. The agent finds the numbers for 刪除 agent only there, after its purpose."""
    def purpose(tool: dict) -> str:
        try:
            with stops(None):
                return tool["purpose"] + names(place, read(place, agent_list.load(place.root / "agents.json")))
        except Stop:   # nobody can read the files now. The tool says it again
            return tool["purpose"]

    def finished(tool: dict) -> dict:
        shown = {key: value for key, value in tool.items() if key != "builtin"}   # the agent does not need it
        return {**shown, "purpose": purpose(tool)} if tool.get("builtin") and tool["tool_name"] == DELETE_TOOL else shown
    return {**answer, "tools": [finished(tool) for tool in answer["tools"]]}
