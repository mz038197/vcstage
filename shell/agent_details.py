"""The window of one agent: what it is, how it is, which pages use it, and what the student can do with it (VC-503).

The address says which one: a file of agents/, the name that a page writes, or the number of an agent of the Space. An
account that cannot list the agents knows only the App. The window opens for each of them, also when the platform does
not answer: then there is no Agent 狀態. The rules of the light are in agent_state.py, and the detailed states and their
buttons in project_agents_list.py, so the window and the list say the same.
The only choice of this plan is save: the tools and the model of an llm agent (agent_save.py). Each other button opens
the window that its own action has.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path

from . import agent_files, agent_model, agent_save, agent_state, agent_ticks, my_tools, project_agents_list, space_agents
from .agent_work import Desk, Plan, Stop, no_such_file
from .mitac import AuthError, ForbiddenError, MitacError, NotFoundError
from .platform_errors import CHECK_AGENT
from .project_agents_list import CONNECTED_STATES, DELETE, EDIT, NO_ANSWER, Row

OWN_BUTTONS = {EDIT: "修改個性", DELETE: "刪除"}   # the others repair something, or send a change
MADE_ELSEWHERE = "別的地方做的。這裡可以換它的工具和模型，也可以刪除。其他的請到 Agent Builder 改。"
UNHEALTHY = "Agent Builder 檢查過，它現在不能聊天。"
CHANGE_IT = "請先在這個視窗換別的{}。還是不行時，請到 Agent Builder 看。"   # what the student can change here
LOOK_INSIDE = "請按裡面的 agent 的名字，看是哪一個不能聊天。都正常時，請到 Agent Builder 看。"
LOOK_THERE = "請到 Agent Builder 看。"


def plan(desk: Desk, file: str | None) -> Plan:
    """Look at one agent. It changes nothing."""
    agents = agents_of(desk)
    rows = project_agents_list.with_pages(project_agents_list.read_rows(desk.place, agents), agents, desk.pages())
    space = agents["space_id"] if agents else None
    row, details = find(desk, space, rows, file)
    healthy, error = check_health(desk.client, space, row)
    whole = row.on_platform if is_there(row) else None
    tools, model = settings_of(desk, space, whole) if whole and space_agents.is_llm(whole) else (None, None)
    can_change = [text for text, fits in (("模型", model and model["providers"] is not None),
                                          ("工具", tools and tools["groups"] is not None)) if fits]
    gone = agent_model.gone(model) if model and row.answered else None
    if gone:   # the list of step 2 shows the same light (space_agents.one_list)
        desk.client.remember_health(space, whole["id"], False)
    show = shown(desk, space, rows, row, healthy, gone, can_change, details or error)
    if can_change and show["about"]:
        show["about"] = MADE_ELSEWHERE
    show |= {"tools": tools, "model": model, "unknown_save": whole and agent_save.note_of_unknown_save(desk, space, whole)}
    return Plan("agent", {"agent": show}, {"save": agent_save.save} if can_change else {}, "agent", "look",
                desk.place, file, row.name, {"space_id": space, "app_id": row.app_id, "agent": whole, "healthy": healthy})


def agents_of(desk: Desk) -> dict | None:
    """Without its first 名單, an old project still opens this window: its agent is one of the Space."""
    return replace(desk, asked=replace(desk.asked, without_old=True)).list_in_space()


def models(desk: Desk, provider_id: int) -> dict:
    """The models of the provider that the student just chose in the window (agent_model.models_of)."""
    agents = agents_of(desk)
    if agents is None:
        raise Stop("space_changed")
    return agent_model.models_of(desk.client, agents["space_id"], provider_id)


def settings_of(desk: Desk, space: int, whole: dict) -> tuple[dict, dict]:
    """The groups of agent_ticks.py, and the choices of agent_model.py. While the 建立 is half done, 繼續 still sends the
    first tools and compares the agent, so nobody changes it here."""
    if any(work.get("kind") == "make" and (work.get("space_id"), work.get("agent_id")) == (space, whole["id"])
           for work in agent_files.all_work(desk.place)):
        return ({"groups": None, "note": agent_ticks.HALF_MADE, "details": None},
                agent_model.cannot_choose(whole, agent_model.HALF_MADE))
    with ThreadPoolExecutor(max_workers=2) as pool:   # the platform asks the MCP servers and the model service, so both can be slow
        model = pool.submit(agent_model.choices, desk.client, space, whole)
        return agent_ticks.groups(desk.client, space, whole), model.result()


# --- which one


def find(desk: Desk, space: int | None, rows: list[Row], file: str | None) -> tuple[Row, dict | None]:
    """The row with what the platform says, and the details of an error. A Stop when nobody has this agent."""
    asked = desk.asked
    if file is not None:
        row = next((row for row in rows if row.file == file), None)
        if row is None:
            raise no_such_file(file)
    elif asked.agent_id is None and asked.app_id is None:
        row = project_agents_list.row_of(rows, asked.name or "")
        if row is None:
            raise Stop("no_such_agent")
    else:
        return find_number(desk, space, rows)
    if space is None:   # nobody chose a Space yet, so the files know all that there is to know
        row.answered = row.record is None
        return row, None
    return row, ask(desk, space, [row])


def find_number(desk: Desk, space: int | None, rows: list[Row]) -> tuple[Row, dict | None]:
    """The agent of the project with this number, or the one of the Space."""
    agent_id, app_id = desk.asked.agent_id, desk.asked.app_id

    def fits(row: Row) -> bool:
        return agent_id is not None and row.agent_id == agent_id or app_id is not None and row.app_id == app_id
    # An entry of an old 名單 has no number of its agent. The platform says it.
    maybe = [row for row in rows if row.reachable and (fits(row) or row.agent_id is None and row.app_id is not None)]
    details = ask(desk, space, maybe) if maybe else None
    # The number of an agent of this project can be another agent on the platform. That one is not the row.
    row = next((row for row in maybe if fits(row) and not (row.file is not None and "other_agent" in row.states)), None)
    if row:
        return row, details
    if space is None:
        raise Stop("no_such_agent")
    return of_space(desk, space)


def ask(desk: Desk, space: int, rows: list[Row]) -> dict | None:
    return project_agents_list.ask_platform(desk.client, space, rows, why_missing, tool_titles(desk.root), must_ask=True)[1]


def why_missing(client, space: int, app_id: int) -> str:
    """Why the App list does not have this App: only a 403 says that the App is there."""
    try:
        client.list_sessions(space, app_id)
    except AuthError:
        raise
    except ForbiddenError:
        return "no_access"
    except NotFoundError:
        return "not_found"
    except MitacError:
        return "unknown"
    return "not_found"


def tool_titles(root: Path) -> list[str] | None:
    """The 我的工具 of this project that work, or None when nobody can read tools/."""
    try:
        return [tool.title for tool in my_tools.find_tools(root) if tool.broken is None]
    except OSError:
        return None


def of_space(desk: Desk, space: int) -> tuple[Row, dict | None]:
    """An agent that this project does not use. Its row has the states of a connected one."""
    client, asked = desk.client, desk.asked
    name = asked.name or f"編號 {asked.agent_id if asked.agent_id is not None else asked.app_id}"
    row = Row(space_agents.one_line(name, space_agents.NAME_CHARS), "", None, asked.agent_id,
              reachable=True, states={"ready"}, answered=True)
    details = None
    try:
        if asked.agent_id is None:
            app = next((app for app in client.list_apps(space) if app["id"] == asked.app_id), None)
            if app is None:
                raise Stop("no_such_agent")
            row.app_id, row.name = app["id"], space_agents.names_of(app)[0]
            agent = client.parent_agent(space, app["id"])
        else:
            app = space_agents.app_of(client, space, asked.agent_id)
            row.app_id = app and app["id"]
            if app is None:
                row.states.add("not_ready")
            agent = client.get_agent(space, asked.agent_id)
    except AuthError:
        raise
    except NotFoundError as error:
        if asked.agent_id is not None:
            raise Stop("no_such_agent", details=error.details)
        row.states.add("not_ready")   # an App with no agent
    except ForbiddenError as error:   # it can still chat when it has an App
        if row.app_id is None:
            row.states.add("no_access")
            details = error.details
    except MitacError as error:
        project_agents_list.no_answer(row)
        details = error.details
    else:
        row.agent_id, row.on_platform = agent["id"], agent
        row.name, row.purpose = space_agents.names_of(agent)
        project_agents_list.look_elsewhere(row, agent, tool_titles(desk.root))
    return row, details


def check_health(client, space: int | None, row: Row) -> tuple[bool, dict | None]:
    """One question, only for an agent that is there. No answer to it means that nobody knows the Agent 狀態 now."""
    if not row.answered or space is None or row.agent_id is None or not is_there(row):
        return True, None
    try:
        return client.agent_is_healthy(space, row.agent_id, CHECK_AGENT), None
    except AuthError:
        raise
    except (ForbiddenError, NotFoundError):   # this account may not ask it
        return True, None
    except MitacError as error:
        row.answered = False
        return True, error.details


def is_there(row: Row) -> bool:
    """The platform has this agent, and the number is not another one."""
    can_chat = row.app_id is not None and not row.states & project_agents_list.CANNOT_CHAT
    return row.reachable and "other_agent" not in row.states and (row.on_platform is not None or can_chat)


# --- what the window shows


def shown(desk: Desk, space: int | None, rows: list[Row], row: Row, healthy: bool, gone: str | None,
          can_change: list[str], details: dict | None) -> dict:
    """The left side, and what the right side needs: type and members, or None when nobody can read the agent now.

    gone: "provider" or "model", when the agent uses one that is not there any more (agent_model.gone). Then somebody must
    repair it, also when the health check does not see it. fix: {what, text}, the button that goes to the field for it.
    can_change: what the student can change in this window, as the student knows it.
    next: what is wrong or left to do, and the buttons for it, or None. mine: 修改個性 and 刪除. An agent from somewhere
    else has only 刪除, and only when this account can read it: else nobody can check who uses it.
    Each button is {text, ask}: ask is the address of its window."""
    listed, has_name = row.shown(), row.listed or "not_connected" in row.states
    whole = row.on_platform if is_there(row) else None
    inside = whole and members(desk, space, rows, whole)
    why, fix = agent_model.GONE[gone] if gone else (UNHEALTHY + (
        CHANGE_IT.format("或".join(can_change)) if can_change else LOOK_INSIDE if inside else LOOK_THERE), None)
    healthy = healthy and not gone
    buttons = [{"text": one["text"], "ask": address(row, one)} for one in listed["buttons"]
               if (one["text"], one["do"]) not in OWN_BUTTONS
               and (one.get("want") != "ready" or healthy)      # 準備好 stops for an agent that is not healthy
               and (one.get("want") != "choose" or has_name)]   # it gives another agent to a name of this project
    # The text of an agent that is fine says where it was made. The window says that at another place.
    is_fine = listed["state"] in ("ready", "latest", "unknown") and not buttons
    mine = [{"text": OWN_BUTTONS[key], "ask": address(row, one)} for one in listed["buttons"]
            if (key := (one["text"], one["do"])) in OWN_BUTTONS]
    if row.file is None and whole and "half_deleted" not in row.states:
        mine = [{"text": OWN_BUTTONS[DELETE], "ask": {"do": "delete", "agent_id": whole["id"]}}]
    return {
        "name": row.name, "purpose": row.purpose, "agent_id": row.agent_id, "file": row.file,
        "agent_state": agent_state.of(listed["state"], row.answered, healthy),
        "unhealthy": None if healthy else why, "fix": fix and {"what": gone, "text": fix},
        "next": None if is_fine else {"label": listed["label"], "text": listed["text"], "buttons": buttons},
        "about": CONNECTED_STATES["ready"][1] if row.file is None and is_there(row) else None,
        "notes": [note for note in row.notes if note != NO_ANSWER],
        "details": row.details or details, "to_copy": listed["to_copy"], "rename": row.rename,
        **{key: listed[key] for key in ("pages", "unnamed_pages", "maybe_pages", "unloaded_files")},
        "use_text": space_agents.use_text(row.name, row.agent_id) if is_there(row) else None,
        "mine": mine,
        "type": whole and ("llm" if space_agents.is_llm(whole) else whole["type"]), "members": inside,
    }


def address(row: Row, one: dict) -> dict:
    """The window of this button, as the address of the 確認視窗 names it."""
    if row.file is not None:
        return {"do": one["do"], "file": row.file}
    if one["do"] == "delete":   # its name can also be of another agent
        return {"do": "delete", "agent_id": row.agent_id, **({"want": one["want"]} if one["want"] else {})}
    if not row.listed and "not_connected" not in row.states:   # the project has no name for it
        return {"do": one["do"], "agent_id": row.agent_id}
    return {"do": one["do"], "name": row.name, **({"want": one["want"]} if one["want"] else {})}


def members(desk: Desk, space: int, rows: list[Row], whole: dict) -> list[dict] | None:
    """The agents in this one, in their order: {agent_id, name}. None: it has no other agents.

    The name of the project counts, and then the one on the platform."""
    numbers = space_agents.parts_in(whole)
    if not numbers:
        return None
    names = {}
    try:
        names = {agent["id"]: space_agents.names_of(agent)[0] for agent in desk.client.list_all_agents(space)[0]}
    except AuthError:
        raise
    except MitacError:   # the numbers still open their windows
        pass
    names |= {row.agent_id: row.name for row in rows if row.agent_id is not None and "other_agent" not in row.states}
    return [{"agent_id": number, "name": names.get(number, f"編號 {number}")} for number in numbers]
