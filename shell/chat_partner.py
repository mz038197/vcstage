"""The 聊天對象: the one agent that the chat on the right talks to (docs/design/make-agent.md, section 11.5).

The choice is in .vcstage/chat.json, for one account and one Space. It never changes agents.json, so the pages keep
their agents. When the agent is gone, the student chooses another one. VCStage moves the choice only after 重新建立 and
建立新的 (agent_again.py): there the student made the new agent in the place of the old one (follow). After 建立自己的
the chat stays with the old one.
This module knows nothing about HTTP and never asks the platform.
"""

from __future__ import annotations

import threading
from pathlib import Path
from typing import Callable

from . import agent_files, agent_list

OK, GONE, REPLACED = "ok", "gone", "replaced"
LOCK = threading.Lock()   # the first decision must not write over a choice of the student


def same_agent(one: dict, other: dict) -> bool:
    """Is it the same agent on the platform? An old agent 名單 has no agent_id: then the App tells."""
    if one.get("agent_id") is not None and other.get("agent_id") is not None:
        return one["agent_id"] == other["agent_id"]
    return one["app_id"] is not None and one["app_id"] == other["app_id"]


def everyone(root: Path, agents: dict) -> list[dict]:
    """The agents of this project in the Space of the 名單: {name, agent_id, app_id}. app_id None: it cannot chat yet.

    After the 名單 come the agents that this project made and that are not in it."""
    found = [person(entry) for entry in agents["agents"]]
    for record in agent_files.read_records(root).values():
        if isinstance(record, dict) and record["space_id"] == agents["space_id"] \
                and not any(same_agent(record, other) for other in found):
            found.append(person(agent_files.list_entry(record)))
    return found


def person(entry: dict) -> dict:
    return {"name": entry["name"], "agent_id": entry.get("agent_id"), "app_id": entry["app_id"]}


def find(place: agent_files.Place, agents: dict, remember: bool,
         rows: Callable[[], list[dict]] = lambda: []) -> dict | None:
    """The 聊天對象: {name, agent_id, app_id, state}, or None when the project has no agent.

    state: ok | gone (not in the project any more) | replaced (the project has another agent with this name now, in
    "new"; the chat goes on with the old one). remember: write the first decision, so that a new 預設 agent does not
    change it, and a new name or App of the same agent. rows: the list of step 2, which knows the pages of each agent."""
    with LOCK:
        people = everyone(place.root, agents)
        chosen = agent_files.read_chat(place, agents["space_id"]) if is_known(place) else None
        if chosen is None:
            first = first_partner(agents, people, rows)
            if first and remember and is_known(place) and first["app_id"] is not None:
                try:
                    write(place, agents["space_id"], first)
                except OSError:
                    pass   # the chat works. The next call decides again
            return first and {**first, "state": OK}
        same = [other for other in people if same_agent(other, chosen)]
        if same:   # two names can have one App
            now = next((other for other in same if other["name"] == chosen["name"]), same[0])
            if remember and now["app_id"] is not None and now != person(chosen):
                try:
                    write(place, agents["space_id"], now, from_space=chosen.get("from_space") is True)
                except OSError:
                    pass   # the next call writes it
            return {**now, "state": OK}
    if chosen.get("from_space") is True:   # it never was in the project. Only the platform knows if it is gone
        return {**person(chosen), "state": OK}
    new = next((other for other in people if other["name"] == chosen["name"] and other["app_id"] is not None), None)
    return {**person(chosen), "state": REPLACED, "new": new} if new else {**person(chosen), "state": GONE}


def first_partner(agents: dict, people: list[dict], rows: Callable[[], list[dict]]) -> dict | None:
    """Nobody chose yet: the 預設 agent, also when it cannot chat, or else the one that most pages ask, or else the
    first one of the list."""
    default = agent_list.default_agent(agents)
    if default:
        return person(default)
    pages = {(row["name"], row["app_id"]): len(row["pages"]) for row in rows()} if len(people) > 1 else {}
    return max(people, key=lambda one: pages.get((one["name"], one["app_id"]), 0), default=None)   # the first of equals


def follow(place: agent_files.Place, old: dict, record: dict) -> None:
    """重新建立 or 建立新的 made a new agent in the place of old, which is gone. The chat with old goes on with the new one."""
    with LOCK:
        chosen = agent_files.read_chat(place, record["space_id"]) if is_known(place) else None
        if chosen and same_agent(chosen, old):
            write(place, record["space_id"], person(agent_files.list_entry(record)))


def choose(place: agent_files.Place, agents: dict, app_id: int, name: str | None) -> dict | None:
    """The student chose the agent with this App. The name counts only when two agents have one App. None when the project has no such agent: then nothing changes."""
    with LOCK:
        found = [other for other in everyone(place.root, agents) if other["app_id"] == app_id]
        chosen = next((other for other in found if other["name"] == name), next(iter(found), None))
        if chosen:
            write(place, agents["space_id"], chosen)
        return chosen


def choose_from_space(place: agent_files.Place, agents: dict, wanted: dict) -> dict:
    """The student chose an agent of the Space: {name, agent_id, app_id}. The project does not get it."""
    with LOCK:
        same = next((other for other in everyone(place.root, agents)
                     if other["app_id"] is not None and same_agent(other, wanted)), None)
        write(place, agents["space_id"], same or wanted, from_space=same is None)
        return same or wanted


def write(place: agent_files.Place, space_id: int, chosen: dict, from_space: bool = False) -> None:
    agent_files.write_chat(place, space_id, chosen["agent_id"], chosen["app_id"], chosen["name"], from_space)


def is_known(place: agent_files.Place) -> bool:
    """After 用別的帳號登入 there is no account, so there is no choice to read or to write."""
    return bool(place.base_url and place.account)
