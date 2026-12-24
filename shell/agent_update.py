"""更新 an agent of this project on the platform (docs/design/make-agent.md, sections 6.3 and 6.6), and 再試一次.

find_mine() and read_platform() say if VCStage may change this agent now. Use them before each change: only an agent
with a 建立記錄, found by its number, and never by its name. update() sends the changed fields and reads them back.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, replace

from . import agent_app, agent_files, agent_first_tools, agent_names
from .agent_compare import TITLES, last_sent, platform_texts, texts_now, was_changed
from .agent_files import Settings, same_text
from .agent_tools import Found, find_tools
from .agent_tools_send import Sending, Sent
from .agent_work import (CHOOSE_FIRST, Desk, Plan, Stop, check_file_name, default_model, no_such_file,
                         stops, success, write_agent)
from .mitac import AuthError, MitacClient, MitacError, NetworkError, NotFoundError
from .platform_errors import UPDATE_AGENT


class FirstChange(Stop):
    """Somebody else made the agent, and this computer, folder and account did not choose yet (agent_shared.py)."""

    def __init__(self):
        super().__init__("first_change")


class Missing(Stop):
    """The number of the 建立記錄 has no agent on the platform, or another one (agent_again.py).
    code: gone | other_agent."""


@dataclass(frozen=True)
class Mine:
    """One agent of this project that this computer may change."""
    file: str
    settings: Settings | None   # None: the file is gone (may_be_gone)
    version: str | None         # of the .md file
    record: dict                # its 建立記錄
    work: dict | None           # its half-done work


def find_mine(desk: Desk, file, may_be_gone: bool = False, may_be_first: bool = False, any_file: bool = False) -> Mine:
    """The files of the agent. Stop when it is not of this project, or when another ticket owns its case.

    may_be_gone: 儲存 can go on without the file, because the student has the words.
    may_be_first: only for work that does not change the agent on the platform. Without it, the student must have
    chosen 和組員用同一個 or made the agent here. Else it is a FirstChange.
    any_file: 刪除 does not use the text, so the file can also be gone or broken."""
    if file is None:   # a row with no file was made somewhere else
        raise Stop("not_yours")
    check_file_name(file)
    root, agents = desk.root, desk.agents()
    found = agent_files.read_all(root).get(file)   # also: two files with the same name
    record = agent_files.record_to_use(desk.place, agents, file, agent_files.read_record(root, file))
    work = agent_files.find_work(desk.place, file, agents and agents["space_id"])
    if work and work.get("kind") == "make":
        raise Stop("not_yours", "它還沒有建立完，所以還不能改，也不能刪。請先按「繼續」。")
    if record is None:
        raise Stop("not_yours", "它還沒有建立到 Agent Builder，所以這裡還不能改，也不能刪。") if found else no_such_file(file)
    if work and work.get("kind") != "update":
        raise Stop("half_deleted", "上次沒有刪完。請先在清單按它的名字，再按「繼續刪除」或「接回去」。什麼都沒有改。")
    if agents is not None and record["space_id"] != agents["space_id"]:
        raise Stop("not_yours", "它在別的 Space，所以這裡還不能改，也不能刪。請先按「看內容並建立」。")
    if found is None and not may_be_gone and not any_file:
        raise no_such_file(file)
    if found and found.settings is None and not any_file:
        raise Stop("file_broken", f"{file}.md 不能用：{found.problem}")
    made = agent_files.find_made(desk.place, record["space_id"], file) or {}
    if not may_be_first and made.get("agent_id") != record["agent_id"]:
        raise FirstChange()
    if found is None:
        return Mine(file, None, None, record, work)
    return Mine(file, found.settings, found.version, record, work)


def read_platform(client: MitacClient, record: dict, step: str = UPDATE_AGENT) -> dict:
    """The agent of the 建立記錄 as it is on the platform now, or Missing. A MitacError goes out."""
    try:
        agent = client.get_agent(record["space_id"], record["agent_id"], step)
    except NotFoundError:
        raise Missing("gone")
    if agent.get("name") != record["platform_name"]:
        raise Missing("other_agent")
    return agent


def read_mine(desk: Desk, mine: Mine) -> tuple[Mine, dict]:
    """mine with the 建立記錄 that fits the platform, and the agent there now. A MitacError goes out."""
    agent = read_platform(desk.client, mine.record)
    copy = agent_files.copy_of(desk.place, mine.file, mine.record)
    return replace(mine, record=last_sent(mine.record, copy, agent)), agent


def update(desk: Desk, file: str, record: dict, settings: Settings, agent: dict) -> dict:
    """Send what is different, read it back, and write the files. agent: what the platform has now.
    It sends tools only while the first ones wait. After that, sent.tools stays what these were.

    Without a difference it sends nothing and only writes the files, for example after a PUT with no answer."""
    client, target, found = desk.client, platform_texts(settings), None
    if agent_first_tools.are_connected(record):
        settings = replace(settings, tools=record["sent"]["tools"])
    else:
        found = find_tools(client, record["space_id"], settings.tools, record["mcp_id"])
    changes = changed_texts(record, target, texts_now(agent))
    after = agent
    if changes:
        check_model(client, record["space_id"], agent)
        after = put_and_read_back(client, record, changes, agent)
    different = [title for key, title in TITLES.items()
                 if key in changes and not same_text(after.get(key) or "", target[key])]
    notes = [f"平台存的和你寫的不完全一樣：{'、'.join(different)}。"] if different else []
    record = {**record, "sent": {**record["sent"], **asdict(settings)}, "platform": texts_now(after)}
    tools = send_tools(desk, file, record, agent, found) if found else Sent({})
    name = agent_names.listed_name(desk, record)
    record, app_notes, app_name = agent_app.with_app(desk, {**record, **tools.fields})
    write_agent(client, desk.place, file, record, app_name=app_name)
    return agent_names.with_reminder(desk, name, success(file, record, notes + tools.notes + app_notes, tools.details))


def send_tools(desk: Desk, file: str, record: dict, agent: dict, found: Found) -> Sent:
    """Connect the tools of record["sent"]. The half-done work remembers what the agent had before.

    A new work has no file_version: the file is not the reason for it, so the row does not become half_updated."""
    work = agent_files.find_work(desk.place, file, record["space_id"]) or {
        "kind": "update", "file": file, "space_id": record["space_id"], "agent_id": record["agent_id"],
        "platform_name": record["platform_name"], "sent": record["sent"]}

    def save(**changes) -> None:
        work.update(changes)
        agent_files.put_work(desk.place, work)
    return Sending(desk.client, record["space_id"], record["agent_id"], work, save, record).run(
        agent.get("tools") or {}, record["sent"]["tools"], found)


def changed_texts(record: dict, target: dict[str, str], now: dict[str, str]) -> dict[str, str]:
    """Only the texts to send. The platform can store a text in its own way: the text that was sent last, and that
    nobody changed, is not a change."""
    sent = platform_texts(Settings(**{key: record["sent"][key] for key in agent_files.FIELD_NAMES}))
    return {key: text for key, text in target.items() if not same_text(now[key], text)
            and not (same_text(sent[key], text) and same_text(record["platform"][key], now[key]))}


def check_model(client: MitacClient, space_id: int, agent: dict) -> None:
    """Without a model the agent cannot answer (section 6.5). When nobody can tell, go on: an update keeps the model."""
    if agent.get("provider_id") and agent.get("model_name"):
        return
    try:
        default_model(client, space_id)
    except Stop as stop:
        if stop.code not in ("model_unknown", "too_many"):
            raise


def put_and_read_back(client: MitacClient, record: dict, changes: dict[str, str], before: dict) -> dict:
    space_id, number, no_answer = record["space_id"], record["agent_id"], None
    try:
        client.update_agent(space_id, number, UPDATE_AGENT, **changes)
    except NetworkError as error:   # maybe the platform did it
        no_answer = error
    try:
        after = client.get_agent(space_id, number)
    except AuthError:
        raise
    except MitacError as error:
        raise Stop("not_sure", details=error.details)
    if any(same_text(after.get(key) or "", before.get(key) or "") for key in changes):
        raise Stop("not_sure", details=no_answer.details) if no_answer else Stop("not_applied")
    return after


# --- when the file is saved, and the platform is not updated


def not_updated(stop: Stop) -> Stop:
    """The same Stop for the student whose words are already in the project. 再試一次 is always possible."""
    reason = "登入過期了，請再登入。" if stop.code in ("login_ended", "not_logged_in") else str(stop)
    code = "login_ended" if stop.code == "not_logged_in" else stop.code
    message = reason if code == "not_written" else f"已經存進專案，但是還沒更新到 Agent Builder：{reason}"
    return Stop(code, message, stop.details, saved=True, reason=reason, more=stop.more)


def plan_retry(desk: Desk, mine: Mine) -> Plan:
    """再試一次: the row is half_updated."""
    return Plan("continue", {"file": mine.file, "name": mine.settings.name,
                             "message": "已經存進專案。接下來會更新到 Agent Builder。"},
                {"go_on": lambda desk, plan, _given: retry(desk, plan.file)},
                do="send", kind="update", place=desk.place, file=mine.file, name=mine.settings.name)


def retry(desk: Desk, file: str, agreed: str = "") -> dict:
    """Update the platform with the file that 儲存 wrote."""
    mine = find_mine(desk, file)
    if not agent_files.is_saved_version(mine.work, mine.version):
        raise Stop("file_changed")
    agent_names.check_own(desk, file, mine.record, mine.settings.name, lambda desk, agreed: retry(desk, file, agreed),
                          "send", agreed or mine.work.get("agreed", ""))
    try:
        with stops(desk.client, mine.record["space_id"]):
            mine, agent = read_mine(desk, mine)
            if was_changed(agent, mine.record, mine.settings):
                raise Stop("platform_moved")
            return update(desk, file, mine.record, mine.settings, agent)
    except Stop as stop:
        if stop.code in ("platform_moved", *CHOOSE_FIRST):
            raise
        raise not_updated(stop)
