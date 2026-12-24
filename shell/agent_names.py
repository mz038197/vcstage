"""The names of the agents: 改名, and a name that another agent has (docs/design/make-agent.md, sections 2.5, 7.4 and 7.8).

check() runs before each action that gives a name to an agent. A name of an agent of this project is taken. When the
name is of a connected agent, or a page still writes it as the old name of another agent, the student decides: the
Stop has the plan of that question, and its button does the same action again.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

from . import agent_files, agent_list
from .agent_work import Desk, Plan, Stop, name_taken, parents_of
from .chat_partner import same_agent
from .mitac import AuthError, ForbiddenError, MitacError
from .page_agents import Found, Page, to_change
from .space_agents import names_of

NOBODY = {"agent_id": None, "app_id": None}   # the agent of the action is not on the platform yet
WINDOW_FIELDS = ("names", "unclear", "in_space", "number")   # what for_window() gives
DROPS = "原來那個還留在平台上。"


@dataclass(frozen=True)
class Ask:
    """What the student reads before the name goes to another agent. key: agent_list.key_of(), what the student agrees to."""
    key: str
    title: str
    text: str
    go: str


# --- may this agent have the name?


def owner_of(desk: Desk, agents: dict | None, name: str, new: dict = NOBODY, may_replace: bool = True) -> dict | None:
    """The other agent of the 名單 that a page gets with this name now, or None. An entry without an App is no agent.

    Stop when the name must stay there. new: {agent_id, app_id} of the agent that wants the name.
    may_replace: can it take the place of a connected agent? Not in 改名: it has its own entry."""
    owner = agent_list.find(agents, name) if agents else None
    if owner is None or same_agent(owner, new):
        return None
    if owner["name"] == name:
        if owner["app_id"] is None:
            return None
        if not may_replace or owner in agent_files.made_here(desk.root, agents).values():
            raise name_taken(name)
    return owner


def question(desk: Desk, agents: dict | None, name: str, new: dict = NOBODY, may_replace: bool = True) -> Ask | None:
    """What to ask before the agent gets this name, or None when nobody loses it."""
    owner = owner_of(desk, agents, name, new, may_replace)
    if owner is None:
        return None
    found, is_old = desk.pages(), owner["name"] != name
    names = [name] if is_old else [name, *owner.get("other_names", [])]   # the whole entry gets the new agent
    pages, maybe, files = written_in(found, names)
    if not is_old and agents["default"] == name:
        pages = list(dict.fromkeys([*pages, *found.unnamed]))
    if is_old and not (pages or maybe or files):
        return None
    lines = [f"這 {len(pages)} 頁會改問新的：{titles(pages)}。"] if pages else []
    lines += [f"{'另外' if pages else ''}有 {len(maybe)} 頁看不出來，可能也會改問新的：{titles(maybe)}。"] if maybe else []
    lines += [f"{'、'.join(files)} 也寫了這個名字，但是沒有網頁載入它。"] if files and not pages else []
    key = agent_list.key_of(owner, name)
    if is_old:
        return Ask(key, "還有網頁用這個舊名字", f"「{name}」是「{owner['name']}」的舊名字。用了以後，{''.join(lines)}", "改問新的")
    number = number_of(desk, agents, owner)
    text = f"它是編號 {number}。" if number is not None else "它是別的地方做的。"
    text += f"換成新的以後，{''.join(lines)}" if lines else ""
    return Ask(key, f"這個專案已經有「{name}」", text + DROPS, "換成新的")


def number_of(desk: Desk, agents: dict, owner: dict) -> int | None:
    """An old 名單 has only the App, so the platform tells."""
    if owner.get("agent_id") is not None or not desk.has_login:
        return owner.get("agent_id")
    return parents_of(desk.client, agents["space_id"], {**agents, "agents": [owner]}).get(owner["app_id"], {}).get("agent_id")


def check(desk: Desk, agents: dict | None, name: str, again: Callable[[Desk, str], dict], *, do: str, kind: str,
          agreed: str = "", new: dict = NOBODY, may_replace: bool = True, file: str | None = None) -> None:
    """Stop when the agent cannot have this name now. It changes nothing, so call it before the first change.

    again(desk, agreed): the same action once more, after the student agreed. agreed: what the student agreed to."""
    asked = question(desk, agents, name, new, may_replace)
    if asked and asked.key != agreed:
        raise Stop("name_used", plan=ask_plan(asked, desk, name, again, do, kind, file))


def ask_plan(asked: Ask, desk: Desk, name: str, again: Callable[[Desk, str], dict], do: str, kind: str,
             file: str | None = None) -> Plan:
    return Plan("ask", {"file": file, "name": name, "title": asked.title, "text": asked.text,
                        "buttons": [{"text": asked.go, "choice": "yes"}]},
                {"yes": lambda desk, _plan, _given: again(desk, asked.key)},
                do=do, kind=kind, place=desk.place, file=file, name=name)


def check_own(desk: Desk, file: str, record: dict, name: str, again: Callable[[Desk, str], dict], do: str,
              agreed: str = "", kind: str = "update") -> None:
    """check() for an agent that this project made already: 改名, or the same name as before."""
    check(desk, desk.agents(), name, again, do=do, kind=kind, agreed=agreed, new=record, may_replace=False, file=file)
    if name != record["sent"]["name"]:
        desk.check_file_names(name, file)


# --- what the student reads


def titles(pages: list[Page] | tuple[Page, ...]) -> str:
    return "、".join(page.title for page in pages)


def written_in(found: Found, names: list[str]) -> tuple[list[Page], list[Page], list[str]]:
    """The pages that ask one of these names, the ones that maybe do, and the files that no page loads."""
    pages = list(dict.fromkeys(page for name in names for page in found.names.get(name, ())))
    maybe = [page for page in dict.fromkeys(page for name in names for page in found.maybe(name)) if page not in pages]
    return pages, maybe, list(dict.fromkeys(file for name in names for file in found.unloaded.get(name, ())))


def is_written(found: Found, name: str) -> bool:
    return any(written_in(found, [name]))


def entry_of(agents: dict | None, agent: dict) -> dict | None:
    return next((entry for entry in (agents or {"agents": []})["agents"] if same_agent(entry, agent)), None)


def for_window(desk: Desk, record: dict, name: str) -> dict:
    """For the text under the field 名字 while the student types, for an agent of this project.

    names: the names that a page can write now, the one of the 名單 first, with the pages of each.
    unclear: the pages that do not say their agent. in_space: in_space(). number: only when another agent has its name."""
    entry, found = entry_of(desk.agents(), record), desk.pages()
    known = [entry["name"], *entry.get("other_names", [])] if entry else [record["sent"]["name"]]
    names = []
    for one in known:
        pages, maybe, _files = written_in(found, [one])
        names.append({"name": one, "pages": [page.title for page in pages], "maybe": [page.title for page in maybe]})
    others = in_space(desk, record["space_id"])
    return {"names": names, "unclear": [one.page.title for one in found.unclear], "in_space": others,
            "number": record["agent_id"] if any(one["name"] == name for one in others) else None}


def in_space(desk: Desk, space_id: int) -> list[dict]:
    """The agents of the Space that this project did not make: {name, agent_id, app_id}, with the name that the student
    sees. Empty when the platform does not say it: it is only to remind. AuthError goes out."""
    client = desk.client
    try:
        try:
            found = [(agent, agent["id"], None) for agent in client.list_all_agents(space_id)[0]]
        except ForbiddenError:   # this account sees only the Apps
            found = [(app, app.get("parent_agent_id"), app["id"]) for app in client.list_apps(space_id)]
    except AuthError:
        raise
    except MitacError:
        return []
    records = [record for record in agent_files.read_records(desk.root).values() if isinstance(record, dict)]
    ours = {record["agent_id"] for record in records if record["space_id"] == space_id}
    apps = {record["app_id"] for record in records if record["space_id"] == space_id}
    return [{"name": names_of(item)[0], "agent_id": agent_id, "app_id": app_id} for item, agent_id, app_id in found
            if agent_id not in ours and (app_id is None or app_id not in apps)]


def listed_name(desk: Desk, record: dict) -> str | None:
    """The name of this agent in the 名單 now. Ask before write_agent(), for with_reminder()."""
    entry = entry_of(desk.agents(), record)
    return entry and entry["name"]


def with_reminder(desk: Desk, before: str | None, result: dict) -> dict:
    """The result of the work, and after 改名 also the pages to change: rename {text, say}. before: listed_name()."""
    if before in (None, result["name"]):
        return result
    entry = entry_of(desk.agents(), result) or {}
    rename = to_change(desk.pages(), entry.get("other_names", []), result["name"])
    if rename is None:
        return result
    count = len(rename["pages"])
    text = f"還有 {count} 頁寫著舊名字。" if count else "可能還有網頁寫著舊名字。"
    return {**result, "rename": {"text": text + "請複製這句話，貼給 Coding Agent：", "say": rename["say"]}}
