"""The first change of an agent that somebody else made (docs/design/make-agent.md, section 7.3): the project came from
a member of the group, from the teacher, or from another computer. Before the student chooses, VCStage does not update
or delete the agent. The choice is for this platform, account, folder and Space (.vcstage/made-agents.json).
"""

from __future__ import annotations

from dataclasses import asdict

from . import agent_files, agent_first_tools, agent_make, agent_repair, agent_versions
from .agent_compare import is_sent, was_changed
from .agent_update import Mine, find_mine, read_mine, read_platform
from .agent_work import Desk, Plan, stops, success


def plan(desk: Desk, do: str, file: str) -> Plan:
    """The window that comes before the one of do. After 和組員用同一個 the window asks for the plan of do again.
    Missing goes out: when the platform does not have the agent, there is nothing to share."""
    mine = find_mine(desk, file, may_be_first=True)
    with stops(desk.client, mine.record["space_id"]):
        mine, agent = read_mine(desk, mine)
        if do == "send" and needs_only_the_list(desk, mine, agent):
            return agent_repair.plan_join(desk, mine)
    name = mine.record["sent"]["name"]
    return Plan("shared", {"file": file, "name": name, "fields": asdict(mine.settings)}, {"share": share, "own": own},
                do=do, kind="make", place=desk.place, file=file, name=name, seen={"agent_id": mine.record["agent_id"]})


def plan_delete(desk: Desk, mine: Mine) -> Plan:
    """Before 刪除: a new agent cannot delete the old one, so there is no 建立自己的."""
    name = mine.record["sent"]["name"]
    return Plan("shared", {"file": mine.file, "name": name, "fields": None, "to_delete": True}, {"share": share},
                do="delete", kind="delete", place=desk.place, file=mine.file, name=name,
                seen={"agent_id": mine.record["agent_id"]})


def needs_only_the_list(desk: Desk, mine: Mine, agent: dict) -> bool:
    """接上 does not change the agent, so it needs no choice."""
    return not agent_versions.is_listed(desk, mine.record) and agent_first_tools.are_connected(mine.record) \
        and is_sent(mine.settings, mine.record) \
        and not was_changed(agent, mine.record, mine.settings) and agent_repair.plan(desk, mine) is None


def share(desk: Desk, plan: Plan, _given: dict) -> dict:
    """和組員用同一個: remember it. Nothing changes on the platform or in the files that go into git."""
    mine = agent_repair.same_mine(desk, plan, may_be_first=True)
    with stops(desk.client, mine.record["space_id"]):
        read_platform(desk.client, mine.record)
    if mine.work and mine.work.get("agent_id") != mine.record["agent_id"]:   # it was for the agent of before
        agent_files.remove_work(desk.place, mine.file, mine.record["space_id"])
    agent_files.put_made(desk.place, mine.file, mine.record)
    return {**success(mine.file, mine.record, []), "shared": True}


def own(desk: Desk, plan: Plan, given: dict, agreed: str = "") -> dict:
    """建立自己的: a new agent with a new App from the same Agent 設定. Nobody touches the old App."""
    return agent_make.make_in_place(desk, plan, agent_repair.same_mine(desk, plan, may_be_first=True), given, own, agreed)
