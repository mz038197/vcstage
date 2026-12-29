"""The agents that an agent made (docs/adr/0024): which ones they are, and how many there can be.

The 建立記錄 of each one says it, so it is in git. Nobody knows which agent made it, and the platform knows nothing about it.
own_agents_work.py makes and deletes them.
"""

from __future__ import annotations

from . import agent_list, project_agents_list
from .agent_files import Place
from .agent_work import Stop, stops
from .project_agents_list import Row

MOST = 20   # in the whole project
DELETE_TOOL = "delete_agent"   # shell/builtin_tools/delete_agent.py


def read(place: Place, agents: dict | None) -> list[Row]:
    """The oldest first, also the half-done ones."""
    made = [row for row in project_agents_list.read_rows(place, agents) if row.made_by_agent and "other_space" not in row.states]
    return sorted(made, key=lambda row: (row.place is None, row.place or 0))


def names(rows: list[Row]) -> str:
    """The ones that can be deleted, with their numbers. A half-made one waits for the student."""
    known = [f"{row.name}（編號 {row.agent_id}）" for row in rows if row.agent_id is not None and "half" not in row.states]
    return f"現在可以刪的：{'、'.join(known)}。" if known else "現在沒有可以刪的 agent。"


def with_names(answer: dict, place: Place) -> dict:
    """The answer of list_my_tools. The agent finds the numbers for 刪除 agent only there, after its purpose."""
    def purpose(tool: dict) -> str:
        try:
            with stops(None):
                return tool["purpose"] + names(read(place, agent_list.load(place.root / "agents.json")))
        except Stop:   # nobody can read the files now. The tool says it again
            return tool["purpose"]

    def finished(tool: dict) -> dict:
        shown = {key: value for key, value in tool.items() if key != "builtin"}   # the agent does not need it
        return {**shown, "purpose": purpose(tool)} if tool.get("builtin") and tool["tool_name"] == DELETE_TOOL else shown
    return {**answer, "tools": [finished(tool) for tool in answer["tools"]]}
