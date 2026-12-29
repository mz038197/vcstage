"""重新建立 and 建立新的: the number of the 建立記錄 has no agent on the platform, or another one
(docs/design/make-agent.md, sections 2.6 and 7.5). VCStage never touches the other one.
"""

from __future__ import annotations

from dataclasses import asdict, replace

from . import agent_app, agent_files, agent_make, agent_names
from .agent_repair import same_mine
from .agent_update import Mine, Missing, find_mine, read_platform
from .agent_work import Desk, Plan, Stop, stops


def plan(desk: Desk, do: str, file: str, code: str) -> Plan:
    """This window comes before the one of do. There is nothing to share, so it does not ask 和組員用同一個.
    code: of Missing."""
    mine = find_mine(desk, file, may_be_first=True)
    seen = {"agent_id": mine.record["agent_id"], "code": code}
    if code == "gone" and agent_files.read_record(desk.root, file) is None and not agent_app.entry_of(desk, mine.record):
        # A member deleted it, and git took its files away. Only the copy of this computer still knows it.
        new = agent_make.plan_written(desk, file)
        return replace(new, choices={"send": make_without_copy}, seen={**new.seen, **seen})
    return Plan("again", {"file": file, "name": mine.settings.name, "fields": asdict(mine.settings),
                          "other": code == "other_agent"}, {"again": make_again},
                do=do, kind="make", place=desk.place, file=file, name=mine.settings.name, seen=seen)


def make_again(desk: Desk, plan: Plan, given: dict, agreed: str = "") -> dict:
    mine = still_missing(desk, plan)
    return agent_make.make_in_place(desk, plan, mine, given, make_again, agreed, by_agent=mine.record.get("made_by_agent") is True,
                                    old_app=agent_app.known_apps(desk, mine.record)[0])   # only when VCStage made it


def make_without_copy(desk: Desk, plan: Plan, given: dict, agreed: str = "") -> dict:
    mine = still_missing(desk, plan)
    agent_names.check(desk, desk.agents(), mine.settings.name,   # before this computer forgets the agent
                      lambda desk, agreed: make_without_copy(desk, plan, given, agreed),
                      do=plan.do, kind="make", agreed=agreed, file=mine.file)
    agent_files.remove_work(desk.place, mine.file, mine.record["space_id"])
    agent_files.forget_made(desk.place, mine.record["space_id"], mine.file)
    return agent_make.make_written(desk, plan, given, agreed)


def still_missing(desk: Desk, plan: Plan) -> Mine:
    mine = same_mine(desk, plan, may_be_first=True)
    try:
        with stops(desk.client, mine.record["space_id"]):
            read_platform(desk.client, mine.record)
    except Missing as stop:
        if stop.code == plan.seen["code"]:
            return mine
    raise Stop("plan_old")
