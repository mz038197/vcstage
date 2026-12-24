"""The Space of the agent 名單: 選 Space, 換 Space and 重新建立名單 (docs/design/make-agent.md, sections 11.1 and 11.2).

Only the files of the project change. The agents on the platform stay as they are, also in the Space from before.
"""

from __future__ import annotations

from contextlib import suppress
from typing import ContextManager

from . import agent_files, agent_list
from .agent_files import Place
from .agent_work import Desk, Stop
from .chat_partner import same_agent
from .old_project import empty_list


def choose(desk: Desk, space_id: int, confirmed: bool, no_reply: ContextManager) -> None:
    """The project uses this Space from now on. confirmed: the student read that the agents must be connected again.
    no_reply: nobody answers while it is open, because an answer comes from an agent of the Space from before."""
    first = desk.agents()   # it can ask the platform, so not inside no_reply

    def change(now: dict | None) -> dict:
        agents = now or first or empty_list(space_id)
        if agents["space_id"] == space_id:
            return agents
        if agents["agents"] and not confirmed:
            raise Stop("agents_move")
        return moved(desk.place, agents, space_id)
    with no_reply:
        agent_list.update(desk.root / "agents.json", change)
        use_copies(desk.place, space_id)


def rebuild(desk: Desk, space_id: int) -> str | None:
    """A new 名單 in the place of the broken one. It gives the name of the file that has the broken text now."""
    try:
        backup = agent_list.rebuild(desk.root / "agents.json", rebuilt(desk.place, space_id))
    except agent_list.BadList as error:
        raise Stop("list_works", f"{error}。")
    use_copies(desk.place, space_id)
    return backup and backup.name


# --- the rules


def moved(place: Place, agents: dict, space_id: int) -> dict:
    """The 名單 in another Space. The names stay, and each agent must be connected again.

    An agent that this project made in that Space before gets its numbers back at once (section 2.6)."""
    records, numbers = agent_files.read_records(place.root), {}
    for file, entry in made_entries(place, agents, records).items():
        record = record_in(place, space_id, file, records.get(file))
        if record:
            new = agent_files.list_entry(record)
            numbers[entry["name"]] = {key: new[key] for key in ("app_id", "app_name", "agent_id", "agent_name")}
    nothing = {"app_id": None, "agent_id": None}
    return {**agents, "space_id": space_id,
            "agents": [{**entry, **numbers.get(entry["name"], nothing)} for entry in agents["agents"]]}


def made_entries(place: Place, agents: dict, records: dict) -> dict[str, dict]:
    """{file: its entry of the 名單}, also when only this computer still knows the 建立記錄."""
    found = agent_files.made_here(place.root, agents)
    for file in agent_files.read_all(place.root):
        copy = record_in(place, agents["space_id"], file, records.get(file)) if file not in found else None
        entry = copy and next((entry for entry in agents["agents"] if same_agent(copy, entry)), None)
        if entry:
            found[file] = entry
    return found


def record_in(place: Place, space_id: int, file: str, record) -> dict | None:
    """The 建立記錄 of this file for this Space: the one of the project, or the copy of this computer."""
    found = agent_files.record_to_use(place, {"space_id": space_id}, file, record)
    return found if isinstance(found, dict) and found["space_id"] == space_id else None


def use_copies(place: Place, space_id: int) -> None:
    """The project gets the 建立記錄 of this Space back. When a file is closed, VCStage uses its own copy anyway."""
    for file, record in agent_files.read_records(place.root).items():
        if isinstance(record, dict) and record["space_id"] != space_id:
            copy = record_in(place, space_id, file, record)
            if copy:
                with suppress(OSError):
                    agent_files.write_record(place.root, file, copy)


def rebuilt(place: Place, space_id: int) -> dict:
    """A new 名單 with the agents that this project made in this Space. The student chooses the other ones again."""
    entries: dict[str, dict] = {}
    for file, record in agent_files.read_records(place.root).items():
        here = record_in(place, space_id, file, record)
        if here:   # of two with one name, the second one stays not_listed
            entries.setdefault(here["sent"]["name"], agent_files.list_entry(here))
    return {**empty_list(space_id), "agents": list(entries.values())}
