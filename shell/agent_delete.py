"""刪除 an agent on the platform, 繼續刪除 and 接回去 (docs/design/make-agent.md, section 9).

An agent of this project has a file of agents/. One from somewhere else has only its number, and its work has no "file".

The student starts it, in the window. An agent can also delete the ones that an agent made (delete_now, docs/adr/0024). agent_delete_check.py says if VCStage may do it. The order is: take the
agent out of its App, delete the agent, delete the student's images, delete the App, and then the files. The Agent 設定 stays. The half-done work
is on the disk before the first change, so after a break 繼續刪除 looks at the platform and does what is left.
When the agent cannot be deleted, it goes back into its App.
"""

from __future__ import annotations

from . import (agent_app, agent_delete_check, agent_files, agent_list, agent_make, agent_names, agent_ready, agent_shared,
               chat_partner, space_agents)
from .agent_delete_check import numbers, read_agent
from .agent_steps import LOOK_AGAIN_SECONDS, is_refusal, made_names
from .agent_update import FirstChange, Mine, Missing, find_mine
from .agent_work import Desk, Plan, Stop, check_file_name, explain, stops
from .mitac import AuthError, MitacError, NotFoundError
from .platform_errors import CHECK_USE, DELETE_AGENT
from .project_agents_list import PUT_BACK, read_rows, with_pages

NOT_MADE_HERE = "聊天項目「{}」還留在 Agent Builder，因為不能確定它是 VCStage 做的。它是你的，而且你不要它時，才到 Agent Builder 刪。"
NO_RIGHT = "你的帳號現在不能刪除 agent，請告訴老師。"
NO_RIGHT_ELSEWHERE = "你的帳號不能刪這個 agent，所以沒有刪除。請告訴老師。"


# --- the windows


def plan(desk: Desk, file: str | None) -> Plan:
    """刪除 and 繼續刪除. When the platform does not have the agent any more, only the project lets it go."""
    if file is None:
        return plan_by_number(desk)
    work = half_deleted(desk, file)
    if work:
        gone = is_gone(desk, work)
        if not gone:
            check(desk, work, goes_on=True)
        return window(desk, work, go_on, gone, goes_on=True)
    try:
        mine, is_first = find_mine(desk, file, any_file=True), False
    except FirstChange:
        mine, is_first = find_mine(desk, file, any_file=True, may_be_first=True), True
    work = new_work(desk, mine)
    if is_gone(desk, work):
        return window(desk, work, let_go, gone=True)
    if is_first:
        return agent_shared.plan_delete(desk, mine)
    check(desk, work, goes_on=False)
    return window(desk, work, delete, gone=False)


def plan_by_number(desk: Desk) -> Plan:
    """刪除, 繼續刪除 and 接回去 (want) of an agent that was made somewhere else. The student agrees in this one window."""
    agents, number = desk.list_in_space(), desk.asked.agent_id
    if agents is None or number is None:
        raise Stop("no_such_agent")
    work = half_deleted(desk, None, number)
    if work:
        gone = is_gone(desk, work)
        if not gone and desk.asked.want == PUT_BACK:
            return put_back_window(desk, work)
        if not gone:
            check(desk, work, goes_on=True)
        return window(desk, work, go_on, gone, goes_on=True)
    agent = read_elsewhere(desk, agents["space_id"], number)
    file = file_of(desk, agents, agent)
    if file is not None:   # it is of this project, so its files go too
        return plan(desk, file)
    work = new_work_elsewhere(desk, agents, agent)
    check(desk, work, goes_on=False)
    return window(desk, work, delete_elsewhere, gone=False)


def read_elsewhere(desk: Desk, space: int, number: int) -> dict:
    with stops(desk.client, space), agent_delete_check.sure():
        try:
            return desk.client.get_agent(space, number, CHECK_USE)
        except NotFoundError as error:
            raise Stop("no_such_agent", details=error.details)


def file_of(desk: Desk, agents: dict, agent: dict) -> str | None:
    """The file of agents/ whose agent this is, also when its 建立記錄 is broken or its 建立 is half done."""
    for row in read_rows(desk.place, agents):
        known = row.record or row.work or {}
        if row.file is not None and "other_space" not in row.states and agent["id"] in (row.agent_id, known.get("agent_id")) \
                and known.get("platform_name") in (None, agent["name"]):   # else the number is another agent now
            return row.file
    return None


def window(desk: Desk, work: dict, press, gone: bool, goes_on: bool = False) -> Plan:
    """gone: the platform does not have the agent. The student sees who asks it, as far as VCStage knows."""
    agents, found, name = desk.agents(), desk.pages(), work["sent"]["name"]
    row = next((row for row in with_pages(read_rows(desk.place, agents), agents, found) if row.file == work.get("file")
                and (row.file is not None or chat_partner.same_agent(vars(row), work))), None)
    pages = row.pages if row else ()
    same_name = any(one["name"] == name and one["agent_id"] != work["agent_id"] for one in agent_names.in_space(desk, work["space_id"]))
    partner = agents and chat_partner.find(desk.place, agents, remember=False)
    return Plan("delete", {
        "file": work.get("file"), "elsewhere": "file" not in work, "name": name,
        "platform_name": work["platform_name"], "agent_id": work["agent_id"],
        "space": {"id": work["space_id"], "name": space_name(desk, work["space_id"])}, "gone": gone, "goes_on": goes_on,
        "pages": [page.title for page in pages],
        "unclear": [one.page.title for one in found.unclear if one.page not in pages],
        "unnamed": len(row.unnamed_pages) if row else 0,
        "number": work["agent_id"] if same_name else None,   # another agent has this name too
        "is_partner": bool(partner) and chat_partner.same_agent(partner, work),
    }, {"delete": press}, do="delete", kind="delete", place=desk.place, file=work.get("file"), name=name,
        seen={"agent_id": work["agent_id"], "platform_name": work["platform_name"]})


def space_name(desk: Desk, space: int) -> str | None:
    try:
        return desk.client.get_space(space).get("name")
    except AuthError:
        raise
    except MitacError:   # the number is enough
        return None


def plan_put_back(desk: Desk, file: str) -> Plan:
    """接回去. Without the agent there is nothing to put back, so 繼續刪除 opens."""
    work = half_deleted(desk, file)
    if work is None:   # it ended a moment ago
        raise Stop("plan_old")
    if is_gone(desk, work):
        return plan(desk, file)
    return put_back_window(desk, work)


def put_back_window(desk: Desk, work: dict) -> Plan:
    file, name = work.get("file"), work["sent"]["name"]
    return Plan("put_back", {"file": file, "name": name}, {"put_back": press_put_back},
                do="delete" if file is None else "send", kind="put_back", place=desk.place, file=file, name=name,
                seen={"agent_id": work["agent_id"]})


# --- the work


def new_work(desk: Desk, mine: Mine) -> dict:
    """Nobody saves it yet. attached: the agent was in its App, so it must go back there when the delete fails.
    before: the half-done work that comes back then, for example 再試一次. made_names: only an App with one of these
    names is of VCStage, so only that one is deleted. prepared: the App of an interrupted 修好它."""
    record = mine.record
    prepare = agent_files.find_prepare(desk.place, record["space_id"], record["agent_id"])
    prepared = {key: prepare.get(key) for key in ("app_id", "app_name")} if prepare else None
    return {"kind": "delete", "file": mine.file, **{key: record[key] for key in (
        "space_id", "agent_id", "platform_name", "app_id", "sent")},
        **agent_make.made_by(record.get("made_by_agent") is True),   # the 建立記錄 goes before the work
        "app_name": record.get("app_name", record["platform_name"]),
        "made_names": sorted(made_names(record) | ({prepared["app_name"]} if prepared else set())),
        "prepared": prepared, "known_apps": agent_app.known_apps(desk, record),
        "attached": False, "agent_deleted": False, "before": mine.work}


def new_work_elsewhere(desk: Desk, agents: dict, agent: dict) -> dict:
    """As new_work(), from what the platform says now. No 建立記錄 says which App VCStage made. So only the App of an
    interrupted 準備好 is certain, and each other one stays."""
    client, space, number = desk.client, agents["space_id"], agent["id"]
    entry = next((one for one in agents["agents"] if chat_partner.same_agent(one, {"agent_id": number, "app_id": None})), None)
    known = {entry["app_id"]} if entry and entry["app_id"] is not None else set()
    with stops(client, space), agent_delete_check.sure():
        app = space_agents.app_of(client, space, number, known)
    prepare = agent_files.find_prepare(desk.place, space, number)
    prepared = {key: prepare.get(key) for key in ("app_id", "app_name")} if prepare else None
    return {"kind": "delete", "space_id": space, "agent_id": number, "platform_name": agent["name"],
            "app_id": app and app["id"], "app_name": app["name"] if app else "",
            "sent": {"name": entry["name"] if entry else space_agents.names_of(agent)[0]},
            "made_names": [prepared["app_name"]] if prepared else [], "prepared": prepared,
            "known_apps": sorted(known | ({app["id"]} if app else set())),
            "attached": False, "agent_deleted": False, "before": None}


def half_deleted(desk: Desk, file: str | None, number: int | None = None) -> dict | None:
    """The work of an interrupted 刪除. It needs no 建立記錄: that can be gone already.
    number: of an agent with no file."""
    if file is None:
        agents = desk.list_in_space()
        return agents and agent_files.find_by_number(desk.place, "delete", agents["space_id"], number)
    check_file_name(file)
    agents = desk.agents()   # a broken 名單 stops here, before the platform changes
    work = agent_files.find_work(desk.place, file, agents and agents["space_id"])
    return work if work and work.get("kind") == "delete" else None


def save(desk: Desk, work: dict, **changes) -> None:
    work.update(changes)
    agent_files.put_work(desk.place, work)


def is_gone(desk: Desk, work: dict) -> bool:
    if work["agent_deleted"]:
        return True
    with stops(desk.client, work["space_id"]), agent_delete_check.sure():
        try:
            read_agent(desk.client, work)
        except Missing:
            return True
    return False


def check(desk: Desk, work: dict, goes_on: bool) -> dict | None:
    with stops(desk.client, work["space_id"]):
        return agent_delete_check.check(desk, work, goes_on)


# --- the press


def delete(desk: Desk, plan: Plan, given: dict) -> dict:
    """刪掉它. The checks again, and then the work. Missing goes out: then the student sees the other window."""
    mine = find_mine(desk, plan.file, any_file=True)
    if mine.record["agent_id"] != plan.seen["agent_id"]:
        raise Stop("plan_old")
    work = new_work(desk, mine) | by_agent(given)
    return start(desk, work, check(desk, work, goes_on=False))


def delete_elsewhere(desk: Desk, plan: Plan, _given: dict) -> dict:
    """刪掉它, for an agent with no file. The student agreed to the agent with this number and this name."""
    agents = desk.list_in_space()
    if agents is None:
        raise Stop("plan_old")
    agent = read_elsewhere(desk, agents["space_id"], plan.seen["agent_id"])
    if agent["name"] != plan.seen["platform_name"]:
        raise Stop("plan_old")
    work = new_work_elsewhere(desk, agents, agent)
    return start(desk, work, check(desk, work, goes_on=False))


def delete_now(desk: Desk, file: str, agent_id: int | None = None) -> dict:
    """刪除 without the window. The same checks count, and what the student must choose first is a Stop.
    agent_id: the agent that the caller means. When the file has another one by now, nothing is deleted."""
    now = plan(desk, file)
    if agent_id is not None and now.seen.get("agent_id", agent_id) != agent_id:
        raise Stop("plan_old")
    if now.window != "delete":
        raise Stop("first_change", "它是在別的電腦建立的，所以要由學生自己刪。")
    return now.choices["delete"](desk, now, {"by_agent": True})


def by_agent(given: dict) -> dict:
    """What the work remembers when no student pressed 刪掉它 for this agent. Then the Agent 設定 goes to .vcstage/previous-agents/, also
    after 繼續刪除: else each deleted agent stays in the list as 還沒送出, and keeps its name."""
    return {"by_agent": True} if given.get("by_agent") else {}


def let_go(desk: Desk, plan: Plan, given: dict) -> dict:
    """拿掉. It never deletes an agent: the student agreed only because there was none."""
    mine = find_mine(desk, plan.file, any_file=True, may_be_first=True)
    work = new_work(desk, mine) | by_agent(given)
    if mine.record["agent_id"] != plan.seen["agent_id"] or not is_gone(desk, work):
        raise Stop("plan_old")
    save(desk, work, agent_deleted=True)
    return clean_up(desk, work)


def go_on(desk: Desk, plan: Plan, given: dict) -> dict:
    """繼續刪除. The checks count again: somebody can use the agent since then."""
    work = half_deleted(desk, plan.file, plan.seen["agent_id"])
    if work is None or work["agent_id"] != plan.seen["agent_id"]:
        raise Stop("plan_old")
    work.update(by_agent(given))
    if is_gone(desk, work):
        save(desk, work, agent_deleted=True)
        return clean_up(desk, work)
    return start(desk, work, check(desk, work, goes_on=True))


def start(desk: Desk, work: dict, app: dict | None) -> dict:
    """The checks are good. app: what check() gave."""
    is_attached = bool(app) and app.get("parent_agent_id") == work["agent_id"]
    with stops(desk.client, work["space_id"]):
        save(desk, work, app_id=app and app["id"], app_name=app["name"] if app else work["app_name"],
             attached=is_attached or work["attached"], clean_images=app is not None)
        if is_attached:
            take_out(desk, work)
        delete_agent(desk, work)
        save(desk, work, agent_deleted=True)
    return clean_up(desk, work)


def take_out(desk: Desk, work: dict) -> None:
    try:
        desk.client.detach_agents(work["space_id"], work["app_id"])
    except NotFoundError:   # the App is gone, so the agent is not in it
        pass
    except MitacError as error:
        if is_refusal(error):   # nothing changed
            forget_work(desk, work)
            raise failure(desk, work, error)
        if is_in_app(desk, work):
            desk.sleep(LOOK_AGAIN_SECONDS)
            if is_in_app(desk, work):   # maybe the platform still does it, so the work stays
                raise Stop("not_sure", details=error.details)


def is_in_app(desk: Desk, work: dict) -> bool:
    try:
        app = desk.client.get_app(work["space_id"], work["app_id"], DELETE_AGENT)
    except NotFoundError:
        return False
    return app.get("parent_agent_id") == work["agent_id"]


def delete_agent(desk: Desk, work: dict) -> None:
    """When it does not work, the agent goes back into its App. After a 401 nobody can do that: the work stays."""
    try:
        desk.client.delete_agent(work["space_id"], work["agent_id"])
    except NotFoundError:
        pass
    except AuthError:
        raise
    except MitacError as error:
        if error.status != 409:
            try:
                read_agent(desk.client, work)
            except Missing:   # it worked, and only the answer did not arrive
                return
        stop = Stop("used_by_others", details=error.details) if error.status == 409 else failure(desk, work, error)
        put_back(desk, work)
        raise stop


def failure(desk: Desk, work: dict, error: MitacError) -> Stop:
    stop = explain(desk.client, work["space_id"], error)
    return Stop("no_right", NO_RIGHT if "file" in work else NO_RIGHT_ELSEWHERE, stop.details) if stop.code == "no_right" else stop


def press_put_back(desk: Desk, plan: Plan, _given: dict) -> dict:
    work = half_deleted(desk, plan.file, plan.seen["agent_id"])
    if work is None or work["agent_id"] != plan.seen["agent_id"]:
        raise Stop("plan_old")
    if is_gone(desk, work):
        raise Stop("gone")   # the window 繼續刪除 comes next
    with stops(desk.client, work["space_id"]):
        put_back(desk, work)
    return result(work, [], is_listed(desk, work))


def put_back(desk: Desk, work: dict) -> None:
    """The agent goes back into its App, and the 刪除 is over. When that fails, the student has two buttons."""
    client, space, app_id = desk.client, work["space_id"], work["app_id"]
    try:
        if work["attached"] and app_id is not None and not is_in_app(desk, work):
            if parent_of_app(desk, work) is not None:
                raise Stop("app_has_others")
            try:
                client.attach_agent(space, app_id, work["agent_id"])
            except MitacError as error:
                if isinstance(error, AuthError) or not is_in_app(desk, work):
                    raise
    except AuthError:
        raise
    except NotFoundError:   # the App is gone. The row then has 修好它
        pass
    except MitacError as error:
        raise Stop("half_deleted", details=error.details)
    except Stop:
        raise Stop("half_deleted", "它原來的位置現在給別的 agent 用，所以接不回去。沒有刪掉，但是它現在不能聊天。請按「繼續刪除」。")
    forget_work(desk, work)


def parent_of_app(desk: Desk, work: dict) -> int | None:
    return desk.client.get_app(work["space_id"], work["app_id"], DELETE_AGENT).get("parent_agent_id")


def forget_work(desk: Desk, work: dict) -> None:
    """The agent is as it was before. An older half-done work comes back."""
    remove_work(desk, work)
    if work.get("before"):
        agent_files.put_work(desk.place, work["before"])


def remove_work(desk: Desk, work: dict) -> None:
    if "file" in work:
        agent_files.remove_work(desk.place, work["file"], work["space_id"])
    else:
        agent_files.remove_by_number(desk.place, "delete", work["space_id"], work["agent_id"])


# --- after the agent is deleted


def clean_up(desk: Desk, work: dict) -> dict:
    """The App and the files. The agent is gone, so from here only 繼續刪除 helps."""
    name, was_listed = work["sent"]["name"], is_listed(desk, work)
    try:
        with stops(desk.client, work["space_id"]):
            notes = [*delete_app(desk, work), *delete_prepared(desk, work)]
            if work.get("clean_images"):
                notes.append("有些圖片可能還在 Agent Builder。如果不想留著，請告訴老師。")
            clean_files(desk, work)
    except Stop as stop:
        raise Stop(stop.code, f"平台上的「{name}」已經刪掉了，但是還沒收拾完。請按「繼續刪除」。原因：{stop}", stop.details)
    return result(work, notes, was_listed)


def delete_chat_images(desk: Desk, work: dict) -> None:
    """Only start() requests this. Keep the warning across retries until every Session is clean."""
    client, space, app = desk.client, work["space_id"], work["app_id"]
    try:
        sessions = client.list_sessions(space, app)
    except MitacError:
        return
    done = True
    for session in sessions:
        key = (space, app, session["id"])
        more = desk.images_of(key)   # a rewind can take the names out of the events
        if not client.delete_images(*key, **({"more": more} if more else {})):
            done = False
    if done:
        save(desk, work, clean_images=False)


def delete_app(desk: Desk, work: dict) -> list[str]:
    """Only the App of this agent, only when VCStage made it, and only when no other agent is in it."""
    client, space = desk.client, work["space_id"]
    app = agent_delete_check.read_app(client, work) if work["app_id"] is not None else None
    if app is None:
        return []
    made_here = app["name"] in work.get("made_names", made_names(work))
    clean_images = work.get("clean_images") and app["name"] == work["app_name"]
    if made_here or clean_images:
        try:
            others = (numbers(app.get("agents")) | numbers(app.get("parent_agent_id"))) - {work["agent_id"]}
        except agent_delete_check.Unclear:
            raise Stop("cannot_tell", "現在看不出它原來的位置有沒有別的 agent。")
        if others:
            return [f"Agent Builder 的「{app['name']}」現在有別的 agent，所以留著。"]
        if clean_images:
            delete_chat_images(desk, work)
    if not made_here:
        return [] if app.get("parent_agent_id") else [NOT_MADE_HERE.format(app["name"])]
    try:
        client.delete_app(space, app["id"], DELETE_AGENT)
    except NotFoundError:
        pass
    return []


def delete_prepared(desk: Desk, work: dict) -> list[str]:
    """The App of an interrupted 修好它, by the same rules. clean_files() takes its work out."""
    prepare = agent_files.find_prepare(desk.place, work["space_id"], work["agent_id"])
    if prepare is None:
        return []
    try:
        number = agent_ready.made_app(desk, prepare)
    except Stop:   # there is one with this name, and it is not as VCStage made it
        return [NOT_MADE_HERE.format(prepare["app_name"])]
    return delete_app(desk, {**work, "app_id": number, "clean_images": False, "made_names": [prepare["app_name"]]})


def clean_files(desk: Desk, work: dict) -> None:
    """The work goes last: until then 繼續刪除 does the rest. The Agent 設定 stays, but not after by_agent()."""
    root, file, place = desk.root, work.get("file"), desk.place
    if is_listed(desk, work):
        agent_list.update(root / "agents.json", lambda agents: without_agent(agents, work))
    if file is not None:
        record = agent_files.read_record(root, file)
        if is_of_work(record, work):   # git can bring the one of another agent
            agent_files.delete_record(root, file)
        if is_of_work(agent_files.find_made(place, work["space_id"], file), work):
            agent_files.forget_made(place, work["space_id"], file)
    if agent_files.find_prepare(place, work["space_id"], work["agent_id"]):
        agent_files.remove_prepare(place, work["space_id"], work["agent_id"])
    if file is not None and work.get("by_agent"):
        agent_files.put_away(root, file)
    remove_work(desk, work)


def is_listed(desk: Desk, work: dict) -> bool:
    """Is the agent in agents.json?"""
    agents = agent_list.load(desk.root / "agents.json")
    return agents is not None and without_agent(agents, work) != agents


def is_of_work(numbers_of: dict | None, work: dict) -> bool:
    return numbers_of is not None and all(numbers_of.get(key) == work[key] for key in ("space_id", "agent_id"))


def without_agent(agents: dict, work: dict) -> dict:
    """The agent 名單 without this agent. Nobody takes its place as the 預設 agent: the student chooses one."""
    if agents["space_id"] != work["space_id"]:
        return agents

    def is_it(entry: dict) -> bool:   # an old 名單 knows only the App
        number = entry.get("agent_id")
        return entry["app_id"] in work["known_apps"] if number is None else number == work["agent_id"]
    entries = [entry for entry in agents["agents"] if not is_it(entry)]
    is_there = any(entry["name"] == agents["default"] for entry in entries)
    return {**agents, "default": agents["default"] if is_there else "", "agents": entries}


def result(work: dict, notes: list[str], listed: bool) -> dict:
    """listed: agents.json has, or had, the agent. in_space: only the chat can use it, as after 準備好 (agent_ready.py)."""
    return {"ok": True, "file": work.get("file"), "listed": listed, "in_space": "file" not in work and not listed,
            "name": work["sent"]["name"], "space_id": work["space_id"], "agent_id": work["agent_id"], "app_id": work["app_id"],
            "notes": notes}
