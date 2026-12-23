"""The file and the platform are not the same: show it, and do what the student chooses
(docs/design/make-agent.md, sections 7.1 and 7.2). Nothing is written over before the press.

plan() is for 看差別並更新 and 看差別. It decides from the files and the platform, not from the button.
"""

from __future__ import annotations

from dataclasses import asdict, replace

from . import agent_app, agent_connect, agent_files, agent_first_tools, agent_names, agent_repair
from .agent_compare import (from_platform, has_settings, is_sent, not_usable_reason, same_texts, texts_now,
                            tools_are_sent, was_changed)
from .agent_tools_send import check_tools
from .agent_update import Mine, find_mine, plan_retry, read_mine, update
from .agent_work import CHOOSE_FIRST, Desk, Plan, Stop, stops, success, with_chosen_tools, write_agent, write_tools


def plan(desk: Desk, file: str) -> Plan:
    mine = find_mine(desk, file)
    half = agent_files.is_saved_version(mine.work, mine.version)
    # 接上工具 sends only the tools, so a file that changed gets 看差別 (section 4.2)
    go_on = plan_retry(desk, mine) if half else agent_connect.plan(desk, file) \
        if not agent_first_tools.are_connected(mine.record) and is_sent(mine.settings, mine.record) else None
    try:
        with stops(desk.client, mine.record["space_id"]):
            mine, agent = read_mine(desk, mine)
    except Stop as stop:
        if go_on and stop.code not in CHOOSE_FIRST:
            return go_on   # the press says why it does not work
        raise
    repair = agent_repair.plan(desk, mine)
    if repair:
        return repair
    if was_changed(agent, mine.record, mine.settings):
        return plan_different(desk, mine, agent, "send")
    if go_on:
        return go_on
    sent = {key: mine.record["sent"][key] for key in agent_files.FIELD_NAMES}   # maybe of the copy now
    # only the first tools can be chosen here
    fields, sent = (texts_of(one) if agent_first_tools.are_connected(mine.record) else one
                    for one in (asdict(mine.settings), sent))
    show = {"file": file, "name": mine.settings.name, "fields": fields}
    if is_sent(mine.settings, mine.record) and not is_listed(desk, mine.record):
        return agent_repair.plan_join(desk, mine)
    same_text_on_both = has_settings(agent, mine.record, mine.settings) and tools_are_sent(mine.settings, mine.record)
    if is_sent(mine.settings, mine.record) or same_text_on_both:
        return new_plan(desk, mine, agent, "send", "equal", show, {"go_on": keep_both})
    return new_plan(desk, mine, agent, "send", "review", {**show, "before": sent}, {"send": send_reviewed})


def texts_of(fields: dict) -> dict:
    """The fields without the tools, for a window that says nothing about them."""
    return {key: text for key, text in fields.items() if key != "tools"}


def is_listed(desk: Desk, record: dict) -> bool:
    return agent_app.entry_of(desk, record) is not None


def plan_different(desk: Desk, mine: Mine, agent: dict, do: str, more: dict | None = None) -> Plan:
    """The two versions. more: other choices, for the words that the student typed."""
    show = {"file": mine.file, "name": mine.settings.name, "fields": texts_of(asdict(mine.settings)),
            "platform": texts_of(asdict(from_platform(agent, mine.record, mine.settings))), "unsent": is_unsent(mine)}
    return new_plan(desk, mine, agent, do, "different", show,
                    {"use_project": use_project, "use_platform": use_platform, **(more or {})})


def new_plan(desk: Desk, mine: Mine, agent: dict, do: str, window: str, show: dict, choices: dict) -> Plan:
    """show gets agent_names.for_window()."""
    show = {**agent_names.for_window(desk, mine.record, mine.settings.name), **show}
    return Plan(window, show, choices, do=do, kind="update", place=desk.place, file=mine.file, name=mine.settings.name,
                seen={"file": mine.version, "settings": mine.settings, "agent_id": mine.record["agent_id"],
                      "platform": texts_now(agent)})


def is_unsent(mine: Mine) -> bool:
    """Does the file have something that the platform did not get yet?"""
    return mine.work is not None or not is_sent(mine.settings, mine.record)


# --- the choices


def look_again(desk: Desk, plan: Plan) -> tuple[Mine, dict]:
    """The files and the platform of now. They must be what the student saw."""
    mine = find_mine(desk, plan.file)
    if mine.version != plan.seen["file"]:
        raise Stop("file_changed")
    if mine.record["agent_id"] != plan.seen["agent_id"]:
        raise Stop("platform_moved")
    with stops(desk.client, mine.record["space_id"]):
        mine, agent = read_mine(desk, mine)
    if not same_texts(texts_now(agent), plan.seen["platform"]):
        raise Stop("platform_moved")
    return mine, agent


def check_name(desk: Desk, action, plan: Plan, given: dict, mine: Mine, name: str, agreed: str) -> None:
    agent_names.check_own(desk, mine.file, mine.record, name, lambda desk, agreed: action(desk, plan, given, agreed),
                          plan.do, agreed)


def use_project(desk: Desk, plan: Plan, given: dict, agreed: str = "") -> dict:
    """用專案的: the platform gets what the file says."""
    mine, agent = look_again(desk, plan)
    check_name(desk, use_project, plan, given, mine, mine.settings.name, agreed)
    return send_file(desk, mine, agent)


def send_reviewed(desk: Desk, plan: Plan, given: dict, agreed: str = "") -> dict:
    """送出 of 看差別並更新. While the first tools wait, the student can choose other ones in this
    window: they go into the file first."""
    mine, agent = look_again(desk, plan)
    may_choose = not agent_first_tools.are_connected(mine.record)
    settings = with_chosen_tools(mine.settings, given) if may_choose else mine.settings
    check_name(desk, send_reviewed, plan, given, mine, settings.name, agreed)
    if may_choose and settings.tools != mine.record["sent"]["tools"]:
        with stops(desk.client, mine.record["space_id"]):
            check_tools(desk.client, mine.record["space_id"], settings.tools, mine.record["mcp_id"])
    write_tools(desk, mine.file, mine, settings)
    return send_file(desk, replace(mine, settings=settings), agent)


def send_file(desk: Desk, mine: Mine, agent: dict) -> dict:
    with stops(desk.client, mine.record["space_id"]):
        result = update(desk, mine.file, mine.record, mine.settings, agent)
    return {**result, "used": "project"}


def use_platform(desk: Desk, plan: Plan, given: dict, agreed: str = "") -> dict:
    """用平台的: the file gets what the platform says. The platform gets nothing."""
    mine, agent = look_again(desk, plan)
    settings = agent_files.clean(from_platform(agent, mine.record, mine.settings))
    reason = not_usable_reason(agent, settings)
    if reason:
        raise Stop("platform_text_not_usable", f"平台上的內容不能放進 Agent 設定：{reason}。"
                                               "請先在平台改好，或選「用專案的」。")
    check_name(desk, use_platform, plan, given, mine, settings.name, agreed)
    previous = None
    if settings != mine.settings:
        try:
            agent_files.replace(desk.root, mine.file, settings, mine.version)
        except agent_files.FileChanged:
            raise Stop("file_changed")
        previous = f".vcstage/previous-agents/{mine.file}.md"
    return {**write_as_it_is(desk, mine, settings, agent), "used": "platform", "previous": previous}


def keep_both(desk: Desk, plan: Plan, _given: dict) -> dict:
    """The two are the same already, so only the 建立記錄 can be old."""
    mine, agent = look_again(desk, plan)
    return {**write_as_it_is(desk, mine, mine.settings, agent), "unchanged": True}


def write_as_it_is(desk: Desk, mine: Mine, settings: agent_files.Settings, agent: dict) -> dict:
    """The 建立記錄 of what the platform has now. The 工具 of the file were maybe never sent, so sent.tools stays."""
    old = mine.record
    record = {**old, "sent": {**old["sent"], **asdict(settings), "tools": old["sent"]["tools"]},
              "platform": texts_now(agent)}
    name = agent_names.listed_name(desk, record)
    record, notes, app_name = agent_app.with_app(desk, record)
    write_agent(desk.client, desk.place, mine.file, record, app_name=app_name)
    return agent_names.with_reminder(desk, name, success(mine.file, record, notes))
