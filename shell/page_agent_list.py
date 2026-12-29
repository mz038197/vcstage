"""The agent 清單 of a page: agent.list in stage/agent.js (docs/adr/0025, docs/design/page-question.md, section 3.5).

It has the agents that a page can ask, as the files of the project and of this computer say. It never asks the platform, so an agent that is
gone only there is still in it. This module knows nothing about HTTP.
"""

from __future__ import annotations

from pathlib import Path

from . import agent_files, peas_agents, project_agents_list
from .agents_order import ordered


def from_agent_builder(place: agent_files.Place, agents: dict | None) -> list[dict]:
    """agents: the loaded agent 名單, or None. OSError: made-agents.json is closed."""
    if agents is None:
        return []
    rows = [row for row in project_agents_list.read_rows(place, agents)
            if row.listed and row.app_id is not None and "half_deleted" not in row.states]
    return [entry(row["name"], row["purpose"], row["made_by_agent"]) for row in ordered([row.shown() for row in rows])]


def from_peas(root: Path) -> list[dict]:
    """Each Agent 設定 that works. Only its 建立記錄 says that an agent made it."""
    records = agent_files.read_records(root)
    return [entry(row.name, row.purpose, isinstance(records.get(row.file), dict) and records[row.file].get("made_by_agent") is True)
            for row in peas_agents.read_rows(root) if row.settings]


def entry(name: str, purpose: str, made_by_agent: bool) -> dict:
    return {"name": name, "purpose": purpose, "made_by_agent": made_by_agent}
