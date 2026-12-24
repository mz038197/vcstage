"""修好它 and 接上: the agent is on the platform, but the student cannot chat with it, or no page finds it
(docs/design/make-agent.md, sections 3.1, 6.3, 7.7 and 11.6). The agent itself never changes here.

    plan()        app_gone. A new App only when the student agrees and no other App has the agent
    plan_join()   not_listed. Only the 名單 changes
"""

from __future__ import annotations

from . import agent_app, agent_files, agent_list, agent_names, agent_ready
from .agent_steps import NAME_FRONT, platform_name
from .agent_update import Mine, find_mine, read_mine
from .agent_work import Desk, Plan, Stop, parents_of, stops, success, with_agent, write_files
from .mitac import AuthError, MitacError


def plan(desk: Desk, mine: Mine) -> Plan | None:
    """None: the App works, or nobody can tell now.

    app_name: the name of the new App. Without it nothing new is made: again says if the old App gets the agent
    back. If not, the project uses another App that has the agent already."""
    record = mine.record
    try:
        app, has_agent = agent_app.find(desk, record)
    except AuthError:
        raise
    except MitacError:
        return None
    if has_agent and app["id"] == agent_app.known_apps(desk, record)[0]:
        return None
    work = agent_files.find_prepare(desk.place, record["space_id"], record["agent_id"]) or {}
    new_name = None if app else work.get("app_name") or platform_name(record["platform_name"][:NAME_FRONT])
    name = record["sent"]["name"]
    return Plan("repair", {"file": mine.file, "name": name, "app_name": new_name, "again": bool(app) and not has_agent},
                {"repair": repair}, do="send", kind="prepare", place=desk.place, file=mine.file, name=name,
                seen={"agent_id": record["agent_id"], "app_name": new_name})


def repair(desk: Desk, plan: Plan, _given: dict) -> dict:
    mine = same_mine(desk, plan)
    space, agent_id, client = mine.record["space_id"], mine.record["agent_id"], desk.client
    with stops(client, space):
        mine, _agent = read_mine(desk, mine)
        known, notes = agent_app.known_apps(desk, mine.record), []
        app, has_agent = agent_app.find(desk, mine.record)
        if app and not has_agent:
            agent_ready.attach(desk, mine.record, app)
        else:
            work = agent_files.find_prepare(desk.place, space, agent_id) or {
                "kind": "prepare", "space_id": space, "agent_id": agent_id, "app_id": None,
                "platform_name": mine.record["platform_name"], "app_name": plan.seen["app_name"]}
            preparing = agent_ready.Preparing(desk, work, set(known))
            app = client.get_app(space, preparing.run(may_make=plan.seen["app_name"] is not None))
            notes = preparing.notes
        record = agent_app.moved(mine.record, app)
        write_files(client, desk.place, mine.file, record, app_name=app["name"])   # a half-done update stays: 再試一次 comes next
        agent_files.remove_prepare(desk.place, space, agent_id)   # last: until then a second press finds the App again
    return success(mine.file, record, [*([] if app["id"] == known[0] else [agent_app.OLD_CHATS]), *notes])


def same_mine(desk: Desk, plan: Plan, may_be_first: bool = False) -> Mine:
    """The agent that the student saw. plan_old: the 建立記錄 has another one now, for example after a second press."""
    mine = find_mine(desk, plan.file, may_be_first=may_be_first, any_file=plan.do == "delete")
    if mine.record["agent_id"] != plan.seen["agent_id"]:
        raise Stop("plan_old")
    return mine


# --- 接上


def plan_join(desk: Desk, mine: Mine) -> Plan:
    name = mine.record["sent"]["name"]
    agent_names.owner_of(desk, desk.agents(), name, mine.record)   # the press asks when another agent can lose the name
    desk.check_file_names(name, mine.file)
    return Plan("join", {"file": mine.file, "name": name}, {"join": join}, do="send", kind="connect", place=desk.place,
                file=mine.file, name=name, seen={"agent_id": mine.record["agent_id"]})


def join(desk: Desk, plan: Plan, given: dict, agreed: str = "") -> dict:
    """It changes nothing on the platform, so it does not need the choice of agent_shared.py."""
    mine = same_mine(desk, plan, may_be_first=True)
    with stops(desk.client, mine.record["space_id"]):
        record = read_mine(desk, mine)[0].record
        agent_names.check(desk, desk.agents(), record["sent"]["name"], lambda desk, agreed: join(desk, plan, given, agreed),
                          do="send", kind="connect", agreed=agreed, new=record, file=mine.file)
        parents = parents_of(desk.client, record["space_id"], desk.agents())
        agent_list.update(desk.root / "agents.json", lambda agents: with_agent(agents, record, parents, agreed=agreed))
    return success(mine.file, record, [])
