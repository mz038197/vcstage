"""修改 an agent of this project, and 儲存 (docs/design/make-agent.md, section 7.6).

save() writes the file before it changes the platform. So the words of the student are safe when the platform fails.
"""

from __future__ import annotations

from contextlib import suppress
from dataclasses import asdict, replace

from . import agent_files, agent_first_tools, agent_names
from .agent_compare import platform_texts, same_texts, texts_now, was_changed
from .agent_files import ALL_TOOLS, Settings
from .agent_make import ALL_TOOLS_WARNING
from .agent_tools import NEEDS_CONFIRMATION, needs_confirmation
from .agent_update import Mine, check_model, find_mine, not_updated, read_mine, update
from .agent_versions import is_unsent, new_plan, plan_different, texts_of
from .agent_work import CHOOSE_FIRST, Desk, Plan, Stop, settings_from, stops


def plan(desk: Desk, file: str | None) -> Plan:
    """The fields have the content of the file. unsent: the file has changes that the platform does not have yet.
    When somebody changed the platform, the student chooses one of the two versions first.
    The window has no tools. While the first ones wait, 儲存 connects the ones of the file."""
    mine = find_mine(desk, file)
    with stops(desk.client, mine.record["space_id"]):
        mine, agent = read_mine(desk, mine)
    if was_changed(agent, mine.record, mine.settings):
        return plan_different(desk, mine, agent, "edit", {"save": save})
    check_model(desk.client, mine.record["space_id"], agent)
    notes = [NEEDS_CONFIRMATION] if needs_confirmation(agent.get("tools") or {}, mine.record["mcp_id"]) else []
    if not agent_first_tools.are_connected(mine.record) and mine.settings.tools == ALL_TOOLS != mine.record["sent"]["tools"]:
        notes.append(ALL_TOOLS_WARNING)
    return new_plan(desk, mine, agent, "edit", "edit", {
        "file": file, "name": mine.settings.name, "fields": texts_of(asdict(mine.settings)), "unsent": is_unsent(mine),
        "notes": notes}, {"save": save})


def save(desk: Desk, plan: Plan, given: dict, agreed: str = "") -> dict:
    """儲存: check the fields, the file and the platform, write the file, and then update the platform.

    It is also 用我打的 and 用專案的 for the typed words: those plans have seen the new file or the new platform.
    agreed: agent_names.check()."""
    typed = settings_from(texts_of(given.get("fields") or {}))
    mine, seen = find_mine(desk, plan.file, may_be_gone=True), plan.seen["settings"]
    tools = (mine.settings or seen).tools if mine.settings or seen else mine.record["sent"]["tools"]
    settings = replace(typed, tools=tools)   # the line 工具 stays, also when it changed since the window opened
    if mine.version != plan.seen["file"] and mine.settings not in (settings, seen and replace(seen, tools=tools)):
        raise file_moved(plan, mine)
    if mine.record["agent_id"] != plan.seen["agent_id"]:   # the 建立記錄 is of another agent now
        raise Stop("plan_old")
    agent_names.check_own(desk, mine.file, mine.record, settings.name,
                          lambda desk, agreed: save(desk, plan, given, agreed), "edit", agreed)
    space_id, late = mine.record["space_id"], None
    try:
        with stops(desk.client, space_id):
            mine, agent = read_mine(desk, mine)
    except Stop as stop:
        if stop.code in CHOOSE_FIRST:   # the platform has another agent or none
            raise
        late = stop   # no answer, or the login ended: the words still go into the file
    else:
        now = texts_now(agent)
        if not same_texts(now, plan.seen["platform"]) and not same_texts(now, platform_texts(settings)):
            here = mine if mine.settings else replace(mine, settings=settings)   # the file is gone
            raise Stop("platform_moved", plan=plan_different(desk, here, agent, "edit", {"save": save}))
    try:
        write_file(desk, mine, settings, agreed)
    except agent_files.FileChanged:   # in this moment
        raise file_moved(plan, find_mine(desk, plan.file, may_be_gone=True))
    if late:
        raise not_updated(late)
    try:
        with stops(desk.client, space_id):
            return update(desk, mine.file, mine.record, settings, agent)
    except Stop as stop:
        raise not_updated(stop)


def file_moved(plan: Plan, mine: Mine) -> Stop:
    """The Coding Agent changed the file while the student typed. The window has both, and mixes nothing.
    fields: the ones of the file, or None when the file is gone."""
    show = {**{key: plan.show[key] for key in agent_names.WINDOW_FIELDS if key in plan.show},
            "file": mine.file, "name": plan.name, "fields": texts_of(asdict(mine.settings)) if mine.settings else None,
            "unsent": mine.settings is not None and is_unsent(mine)}
    return Stop("file_changed", plan=replace(
        plan, window="typed", show=show, choices={"save": save},
        seen={**plan.seen, "file": mine.version, "settings": mine.settings}))


def write_file(desk: Desk, mine: Mine, settings: Settings, agreed: str) -> None:
    """The Agent 設定 and the half-done update. The work goes first, with the version of the new file: when only one
    of the two is written, they do not fit, and the row is not half_updated."""
    same = mine.settings == settings
    version = mine.version if same else agent_files.version_after(desk.root, mine.file, settings)
    agent_files.put_work(desk.place, {
        "kind": "update", "file": mine.file, "space_id": mine.record["space_id"], "agent_id": mine.record["agent_id"],
        "platform_name": mine.record["platform_name"], "sent": asdict(settings), "file_version": version,
        "agreed": agreed})
    if same:
        return
    try:
        agent_files.replace(desk.root, mine.file, settings, mine.version)
    except (OSError, agent_files.FileChanged):
        with suppress(OSError):
            agent_files.put_work(desk.place, mine.work) if mine.work \
                else agent_files.remove_work(desk.place, mine.file, mine.record["space_id"])
        raise
