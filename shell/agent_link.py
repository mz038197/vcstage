"""接上: a name that a page writes gets an agent of the Space (docs/design/make-agent.md, sections 3.2, 7.7 and 11.6).

It changes only agents.json. No agent on the platform gets a PUT, and the name in the page stays.

    plan()       the window for the buttons 從 Space 選一個, 換一個 agent, 是同一個 and 準備好 (agent_ready.py)
    connect()    the choice of the student in that window
    use()        the rules for the command use, with no window. MustAsk says which window the student must see
"""

from __future__ import annotations

from dataclasses import asdict
from functools import partial

from . import agent_files, agent_list, agent_names, agent_ready, project_agents_list, space_agents
from .agent_work import Asked, Desk, Plan, Stop, parents_of, stops
from .chat_partner import same_agent
from .mitac import ForbiddenError, MitacError, NotFoundError

OLD_CHATS = "以前的對話不會跟過來。"
SAME_NAMES = "名單和平台的名字已經一樣了。請關掉視窗，再看一次清單。"


class MustAsk(Stop):
    """use() changed nothing, because only the student can decide. window: what to open, for ProjectAgents.plan()."""

    def __init__(self, asked: Asked):
        super().__init__("waiting", "要由學生選。")
        self.window = {"do": "connect", **{key: value for key, value in asdict(asked).items() if value}}

    def result(self, file: str | None) -> dict:
        return {**super().result(file), "window": self.window}


# --- the windows


def plan(desk: Desk, _file: str | None) -> Plan:
    """asked.name: the name of a row. asked.agent_id: an agent of the Space, with a name or, for 和它聊, without one.
    When another agent has the name, the student reads that first (section 7.4)."""
    asked, agents = desk.asked, the_list(desk)
    new = {"agent_id": asked.agent_id, "app_id": None}
    entry = free_entry(desk, agents, asked.name, new) if asked.name else None
    if asked.agent_id is not None:
        name = asked.name and asked.name.strip()
        question = agent_names.question(desk, agents, name, new) if name else None
        if question:
            return agent_names.ask_plan(question, desk, name, lambda desk, agreed: connect(
                desk, name, asked.agent_id, agreed=agreed), "connect", "connect")
        return agent_ready.plan(desk, agents, asked.agent_id, name, connect)
    if entry is None and not asked.name:
        raise Stop("no_such_agent", "這個專案沒有這個 agent 了。請關掉視窗，再看一次清單。")
    if asked.want == "same" and entry and entry["app_id"] is not None:
        return plan_same(desk, agents, entry)
    if asked.want == "ready" and entry and entry.get("agent_id") is not None:
        return agent_ready.plan(desk, agents, entry["agent_id"], entry["name"], connect)
    return plan_choose(desk, agents, asked.name.strip(), entry)


def plan_choose(desk: Desk, agents: dict, name: str, entry: dict | None) -> Plan:
    space = agents["space_id"]
    with stops(desk.client, space):
        found = space_agents.read_space(desk.client, space, with_parts=False)
    used = project_agents_list.from_files(desk.place, agents, desk.pages())
    work = [item for item in agent_files.all_work(desk.place) if item.get("space_id") == space]
    # 換一個 agent: the student sees who has the name, so the press agrees to it. Not for an old name of another agent.
    agreed = agent_list.key_of(entry, name) if entry and entry["name"] == name else ""
    return Plan("choose", {"name": name, "replaces": bool(entry) and entry["app_id"] is not None, "notes": space_agents.limits_of(found),
                           "agents": space_agents.choices(found, used, work, name)},
                {"use": lambda desk, plan, given: connect(desk, plan.name, given.get("agent_id"), given.get("app_id"), agreed)},
                do="connect", kind="connect", place=desk.place, name=name)


def plan_same(desk: Desk, agents: dict, entry: dict) -> Plan:
    before, now = names_on_platform(desk, agents, entry)
    if before == now:
        raise Stop("already_same", SAME_NAMES)
    return Plan("same", {"name": entry["name"], "before": before, "now": now},
                {"same": lambda desk, plan, _given: confirm_same(desk, plan)},
                do="connect", kind="connect", place=desk.place, name=entry["name"], seen={"now": now})


def names_on_platform(desk: Desk, agents: dict, entry: dict) -> tuple[str, str]:
    """The name in the 名單, and the one on the platform now. An old 名單 has only the name of the App."""
    client, space = desk.client, agents["space_id"]
    with stops(client, space):
        try:
            if entry.get("agent_name") and entry.get("agent_id") is not None:
                return entry["agent_name"], client.get_agent(space, entry["agent_id"])["name"]
            return entry["app_name"], client.get_app(space, entry["app_id"])["name"]
        except KeyError:
            raise Stop("platform_error", "平台回傳的格式不對。請等一下再試一次。")
        except NotFoundError as error:
            raise gone(error)


# --- what a press does


def connect(desk: Desk, name: str, agent_id: int | None, app_id: int | None = None, agreed: str = "",
            is_first: bool = False) -> dict:
    """The pages that write this name ask this agent from now on. app_id: only when nobody knows the agent.
    agreed: agent_names.check(). is_first: this press is the first 建立 of the project, so the agent also becomes the one
    for the pages without a name."""
    agents, name = the_list(desk), name.strip()
    wanted = {"agent_id": agent_id, "app_id": app_id}
    before = free_entry(desk, agents, name, wanted)
    new = find_entry(desk, agents, agent_id, app_id)
    agent_names.check(desk, agents, name, lambda desk, agreed: connect(desk, name, agent_id, app_id, agreed, is_first),
                      do="connect", kind="connect", agreed=agreed, new=new or wanted)
    if new is None:
        plan = agent_ready.plan(desk, agents, agent_id, name, partial(connect, agreed=agreed, is_first=is_first)) if agent_id is not None else None
        raise Stop("not_prepared", "它還不能聊天，要先準備好。請再選一次。", plan=plan)
    write(desk, agents, name, new, rename=False, is_first=is_first)
    moved = bool(before) and before["app_id"] not in (None, new["app_id"]) \
        and before.get("agent_id") is not None and before["agent_id"] == new["agent_id"]
    return connected(agents, name, new, [OLD_CHATS] if moved else [],
                     new["agent_id"] is None or not made_file(desk, agents, new["agent_id"]))


def confirm_same(desk: Desk, plan: Plan) -> dict:
    """是同一個: only the names of the platform in the 名單 change."""
    agents = the_list(desk)
    entry = agent_list.find(agents, plan.name)
    if entry is None or entry["app_id"] is None:
        raise Stop("plan_old")
    if names_on_platform(desk, agents, entry)[1] != plan.seen["now"]:
        raise Stop("plan_old")
    field = "agent_name" if entry.get("agent_name") and entry.get("agent_id") is not None else "app_name"

    def change(now: dict | None) -> dict:
        check_space(now, agents["space_id"])
        return {**now, "agents": [{**one, field: plan.seen["now"]} if one["name"] == plan.name and same_agent(one, entry)
                                  else one for one in now["agents"]]}
    agent_list.update(desk.root / "agents.json", change)
    return connected(agents, plan.name, {**entry, "agent_id": entry.get("agent_id")}, [])


def use(desk: Desk, agent_id: int, name: str) -> dict:
    """接上 for the Coding Agent (section 5.1): only when there is nothing to choose, and it changes only the 名單.

    An agent that is connected already gets the new name, and its old one goes to other_names."""
    agents, name = the_list(desk), name.strip()
    file = made_file(desk, agents, agent_id)
    if file:
        raise Stop("made_here", f"它是這個專案做的。要換名字，請改 agents/{file}.md。")
    free_entry(desk, agents, name, {"agent_id": agent_id, "app_id": None})
    new = find_entry(desk, agents, agent_id, None)
    if new is None:
        raise MustAsk(Asked(name, agent_id))
    if agent_names.question(desk, agents, name, new):
        raise MustAsk(Asked(name, agent_id, "replace"))
    before = agent_names.listed_name(desk, new)
    write(desk, agents, name, new, rename=True)
    return agent_names.with_reminder(desk, before, connected(agents, name, new, []))


def connected(agents: dict, name: str, new: dict, notes: list[str], elsewhere: bool = True) -> dict:
    """elsewhere: this project did not make the agent, so it can only use it."""
    return {"ok": True, "file": None, "name": name, "space_id": agents["space_id"], "agent_id": new["agent_id"],
            "app_id": new["app_id"], "notes": notes, "elsewhere": elsewhere}


# --- the rules


def the_list(desk: Desk) -> dict:
    agents = desk.list_in_space()
    if agents is None:
        raise Stop("no_space", "還沒有選 Space。請先在「連線設定」的第 2 步選一個。")
    return agents


def check_space(agents: dict | None, space_id: int) -> None:
    if agents is None or agents["space_id"] != space_id:   # it changed since the student saw it
        raise Stop("plan_old")


def check_new_name(desk: Desk, name: str) -> None:
    problem = agent_files.name_problem(name)
    if problem:
        raise Stop("refused", problem)
    desk.check_file_names(name)


def free_entry(desk: Desk, agents: dict, name: str, new: dict = agent_names.NOBODY) -> dict | None:
    """The entry that has this name now, or None. Stop when the name cannot go to the agent new."""
    name = name.strip()
    entry = agent_list.find(agents, name)
    if entry is None:
        check_new_name(desk, name)
    elif agent_names.owner_of(desk, agents, name, new) and entry["name"] != name:
        desk.check_file_names(name)
    return entry


def made_file(desk: Desk, agents: dict, agent_id: int) -> str | None:
    """The Agent 設定 of this agent, when this project made it."""
    return next((file for file, record in agent_files.read_records(desk.root).items() if isinstance(record, dict)
                 and (record["space_id"], record["agent_id"]) == (agents["space_id"], agent_id)), None)


def gone(error: MitacError) -> Stop:
    return Stop("no_such_agent", "平台上找不到它，可能剛剛被刪掉了。請關掉視窗，再選一個。", error.details)


def find_entry(desk: Desk, agents: dict, agent_id: int | None, app_id: int | None) -> dict | None:
    """The new fields for the 名單, as the platform says now. None: it cannot chat yet."""
    client, space = desk.client, agents["space_id"]
    known = {entry["app_id"] for entry in agents["agents"]}
    with stops(client, space):
        if agent_id is None:
            app = next((app for app in client.list_apps(space) if app["id"] == app_id), None)
            if app is None:
                raise Stop("no_such_agent", "找不到你選的那一個。請再選一次。")
            agent_id = app.get("parent_agent_id")
        else:
            app = space_agents.app_of(client, space, agent_id, known)
        agent = None
        if agent_id is not None:
            try:
                agent = client.get_agent(space, agent_id)
            except NotFoundError as error:
                raise gone(error)
            except ForbiddenError:   # it can chat, but this account cannot read it
                if app is None:
                    raise
    if app is None:
        return None
    return {"purpose": space_agents.names_of(agent or app)[1], "app_id": app["id"], "app_name": app["name"],
            "agent_id": agent_id, **({"agent_name": agent["name"]} if agent else {})}


def write(desk: Desk, agents: dict, name: str, new: dict, rename: bool, is_first: bool = False) -> None:
    parents = parents_of(desk.client, agents["space_id"], agents)

    def change(now: dict | None) -> dict:
        check_space(now, agents["space_id"])
        found = with_connected(now, name.strip(), new, parents, rename)
        return {**found, "default": name.strip()} if is_first and not now["agents"] else found
    desk.keep_list(agents)
    agent_list.update(desk.root / "agents.json", change)


def with_connected(agents: dict, name: str, new: dict, parents: dict[int, dict], rename: bool = False) -> dict:
    """The agent 名單 in which this name means the agent new. One agent has only one entry.

    When new is in the 名單 already, the name becomes one of its other names. rename: the entry gets the name, and its
    old one becomes the other name. parents: agent_work.parents_of()."""
    entries = [{**entry, **parents.get(entry["app_id"], {})} if entry.get("agent_id") is None else entry
               for entry in agents["agents"]]
    place = next((number for number, entry in enumerate(entries) if entry["name"] == name), None)
    same = next((number for number, entry in enumerate(entries) if same_agent(entry, new)), None)
    entries = [entry if number == same else agent_list.without_name(entry, name)   # the name means only one agent
               for number, entry in enumerate(entries)]
    default = agents["default"]
    if same is None:
        old = entries[place] if place is not None else {}
        old_fields = {key: value for key, value in old.items() if key not in agent_list.AGENT_FIELDS}
        entry = {**old_fields, **new, "name": name, "purpose": new["purpose"] or old.get("purpose", "")}
        entries = [*entries, entry] if place is None else [entry if number == place else one
                                                           for number, one in enumerate(entries)]
    else:
        mine, old = entries[same], entries[place] if place not in (None, same) else {}
        last_name = name if rename else mine["name"]
        others = [mine["name"], *mine.get("other_names", []), name, *old.get("other_names", [])]
        numbers = {key: value for key, value in new.items() if key != "purpose" and value is not None}
        entries[same] = agent_list.with_other_names({**mine, **numbers, "name": last_name}, others)
        if default in (mine["name"], old.get("name")):
            default = last_name
        if old:
            del entries[place]
    return {**agents, "default": default, "agents": entries}

