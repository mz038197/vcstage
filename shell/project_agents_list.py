"""The list of the agents of this project, for step 2 on the right (docs/design/make-agent.md, sections 3 and 15.1).

from_files() reads only the files, so the list is there at once and also without the platform. with_platform() adds
what the platform says. No answer from the platform never means that an agent is gone.
Both only read. BUTTONS has the buttons of each state.
"""

from __future__ import annotations

import json
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from typing import Callable

from . import agent_files, agent_first_tools, agent_state, my_tools_elsewhere
from .agent_compare import is_sent, last_sent, was_changed
from .agent_files import AgentFile, BrokenRecord, Place, Settings
from .agent_tools import TOOLS_UNCLEAR, find_tools
from .agents_order import ordered
from .chat_partner import same_agent
from .mitac import AuthError, ForbiddenError, MitacError, NotFoundError
from .page_agents import EXAMPLE, Found, Page, to_change


# code: (the short name, what the student reads). The first state that fits counts.
MADE_STATES = {
    "record_broken": ("建立記錄壞了", ""),   # the text comes from the file
    "half_deleted": ("刪到一半", "上次沒有刪完。"),
    "half": ("做到一半", "上次沒有做完。按「繼續」，會接著做。"),
    "file_gone": ("Agent 設定不見了", "檔案被刪掉或改名了。請 Coding Agent 找回來。"),
    "broken": ("檔案寫錯", ""),
    "other_space": ("還沒送出", "它在別的 Space。建立後，這個 Space 會多一個新的。"),
    "not_sent": ("還沒送出", "Agent 設定寫好了，還沒有建立。"),
    "no_access": ("你的帳號看不到它", "請問組員，或換一個人聊。"),
    "gone": ("平台上找不到", "它可能被刪掉了。"),
    "other_agent": ("不是同一個", "平台上這個編號是另一個 agent。VCStage 不會動它。"),
    "no_parent": ("", ""),
    "app_gone": ("現在不能聊天", "要先修好才能聊天。"),
    "platform_changed": ("平台上改過了", "平台上的和你上次送出的不一樣。"),
    "half_updated": ("上次沒有更新成功", "已經存進專案，還沒更新到 Agent Builder。"),
    "tools_waiting": ("還沒接上工具", ""),   # the reason is in the notes
    "changed": ("有修改，還沒送出", "檔案改過，還沒更新到 Agent Builder。"),
    "not_listed": ("還沒接上", "平台上有它，但是網頁還找不到它。"),
    "latest": ("", ""),
}
CONNECTED_STATES = {
    "half_deleted": ("刪到一半", "上次沒有刪完。"),
    "not_connected": ("還沒接上", "網頁寫了這個名字，但是還沒有接上。"),
    "not_chosen": ("還沒接上", "這個 Space 裡還沒有選它是誰。"),
    "no_access": ("你的帳號看不到它", "請問組員，或換一個。"),
    "gone": ("平台上找不到", "它可能被刪掉了。"),
    "no_parent": ("", ""),
    "not_ready": ("現在不能聊天", "要先準備好才能聊天。"),
    "other_agent": ("名字不一樣", ""),   # the text has the name on the platform
    "unknown": ("無法確認", "現在連不到平台。"),
    "ready": ("", "別的地方做的。它的個性請到 Agent Builder 改。"),
}
# state: the buttons of a row, as (text, the "do" of the window). "send" is the main button of a row.
# A state that is not here has no button that changes the agent. Only an agent with a 建立記錄 has 修改. An agent from
# somewhere else gets 刪除 in its window (agent_details.py).
EDIT, DELETE = ("修改", "edit"), ("刪除", "delete")
BUTTONS = {
    "not_sent": [("看內容並建立", "send")],
    "other_space": [("看內容並建立", "send")],
    "half": [("繼續", "send")],
    "half_deleted": [("繼續刪除", "delete"), ("接回去", "send")],
    "file_gone": [DELETE],
    "broken": [DELETE],
    "gone": [("重新建立", "send"), DELETE],
    "other_agent": [("建立新的", "send")],
    "app_gone": [("修好它", "send"), DELETE],
    "platform_changed": [("看差別", "send"), DELETE],
    "half_updated": [("再試一次", "send"), EDIT, DELETE],
    "tools_waiting": [("接上工具", "send"), EDIT, DELETE],
    "changed": [("看差別並更新", "send"), EDIT, DELETE],
    "not_listed": [("接上", "send"), DELETE],
    "latest": [EDIT, DELETE],
}
# The buttons of a connected agent, as (text, do, want). want: agent_work.Asked. The first one is the main button.
MAKE, CHOOSE = ("建立 agent", "create", None), ("從 Space 選一個", "connect", "choose")
REPLACE = ("換一個 agent", "connect", "choose")
PUT_BACK = "put_back"
CONNECTED_BUTTONS = {
    "half_deleted": [("繼續刪除", "delete", None), ("接回去", "delete", PUT_BACK)],
    "not_connected": [MAKE, CHOOSE],
    "not_chosen": [CHOOSE, MAKE],
    "no_access": [REPLACE],
    "gone": [REPLACE],
    "no_parent": [REPLACE],
    "not_ready": [("準備好", "connect", "ready")],
    "other_agent": [("是同一個", "connect", "same"), REPLACE],
}
CANNOT_CHAT = {"half_deleted", "no_access", "gone", "app_gone", "no_parent", "not_ready", "not_chosen"}
NO_ANSWER = "現在連不到平台，所以先照專案裡的檔案顯示。"
SPACE_CLOSED = "你的帳號不能用這個專案的 Space，或這個 Space 不在了。請在上面選自己的 Space。"
CANNOT_CHANGE = "你的帳號不能改它。"
NO_TOOLS = "它可以聊天，但是還沒接上工具。"


@dataclass
class Row:
    name: str
    purpose: str
    file: str | None = None    # agents/<file>.md; None: it was made somewhere else
    agent_id: int | None = None
    app_id: int | None = None
    platform_name: str | None = None
    record: dict | None = None
    only_copy: bool = False    # the project has no 建立記錄, so the record is the copy of this computer
    copy: dict | None = None   # of the record, from this computer
    work: dict | None = None   # its half-done work
    settings: Settings | None = None
    reachable: bool = False    # its App is in the Space of the 名單
    states: set[str] = field(default_factory=set)
    text: str = ""             # the reason of a broken file or a broken 建立記錄
    notes: list[str] = field(default_factory=list)
    other_project: bool = False   # VCStage made it for another project
    details: dict | None = None   # the 詳細內容, when the platform gave an error for this agent
    agent_deleted: bool = False   # a half-done 刪除 deleted the agent already
    listed: bool = False       # it is in the 名單
    other_names: tuple[str, ...] = ()   # the other names of its entry: a page can write them too
    app_name: str | None = None   # of the App, when the 名單 has no name of the agent
    pages: tuple[Page, ...] = ()           # they write its name
    unnamed_pages: tuple[Page, ...] = ()   # they write no name, and it is the default
    maybe_pages: tuple[Page, ...] = ()     # they do not say their agent, but have its name as a text
    unloaded_files: tuple[str, ...] = ()   # they write its name, and no page loads them
    answered: bool = False     # the platform answered, also about this agent. Without it there is no Agent 狀態
    on_platform: dict | None = None   # the whole agent, when this account could read it
    provider_gone: bool = False       # it uses a provider that is not in the Space any more, so it cannot chat
    in_space: bool = False     # it is only an agent of the Space: the project has no name and no file for it
    made_by_agent: bool = False       # another agent made it (own_agents.py)
    rename: dict | None = None             # {text, say}: pages still write another name of it (page_agents.to_change)

    @property
    def place(self) -> int | None:
        """The number of its agent in this Space, or None when it has none there. The list has this order (agents_order)."""
        if self.states & {"gone", "other_space"} or self.agent_deleted or self.file is not None and "other_agent" in self.states:
            return None
        return self.agent_id if self.agent_id is not None else (self.work or {}).get("agent_id")   # it is only half made

    def allows(self, code: str, do: str) -> bool:
        """Not each row of the state has the button. Only for an agent of this project."""
        if code == "half_deleted":
            return do == "delete" or not self.agent_deleted
        return do != "delete" or self.record is not None and "other_space" not in self.states

    def missing_parent_action(self) -> str:
        if self.file is not None:
            return "app_gone"
        return "not_ready" if self.agent_id is not None else "no_parent"

    def shown(self) -> dict:
        table = CONNECTED_STATES if self.file is None else MADE_STATES
        code = next(code for code in table if code in self.states)
        label, text = table[code]
        if code == "no_parent":
            text = no_parent_text(self.name)
        action = self.missing_parent_action() if code == "no_parent" else code
        buttons = [{"text": text, "do": do} for text, do in BUTTONS.get(action, []) if self.allows(code, do)] if self.file is not None \
            else [{"text": text, "do": do, "want": want} for text, do, want in CONNECTED_BUTTONS.get(action, [])
                  if want != PUT_BACK or not self.agent_deleted]
        return {"file": self.file, "name": self.name, "purpose": self.purpose, "agent_id": self.agent_id,
                "app_id": self.app_id, "state": code, "agent_state": agent_state.of(code, self.answered, not self.provider_gone),
                "label": label, "text": text or self.text, "notes": self.notes, "details": self.details,
                "can_chat": self.reachable and self.app_id is not None and not self.states & CANNOT_CHAT,
                "other_project": self.other_project, "platform_name": self.platform_name,
                "listed": self.listed, "in_space": self.in_space, "made_by_agent": self.made_by_agent, "place": self.place, "pages": as_json(self.pages),
                "unnamed_pages": as_json(self.unnamed_pages), "maybe_pages": as_json(self.maybe_pages),
                "unloaded_files": list(self.unloaded_files), "rename": self.rename,
                "buttons": [] if CANNOT_CHANGE in self.notes else buttons,
                "to_copy": f"請用 vcstage skill 修好 agents/{self.file}.md。VCStage 說：{self.text}" if code == "broken" else None}


def as_json(pages: tuple[Page, ...]) -> list[dict]:
    return [{"file": page.file, "title": page.title} for page in pages]


def from_files(place: Place, agents: dict | None, found: Found = Found()) -> list[dict]:
    """The list without the platform. agents: the loaded agent 名單, or None. found: what the pages ask.
    OSError: made-agents.json is closed."""
    return ordered([row.shown() for row in with_pages(read_rows(place, agents), agents, found)])


# --- the files


def read_rows(place: Place, agents: dict | None) -> list[Row]:
    """The agents that this project made, sorted by file, and then the connected ones in the order of the 名單. At the end,
    the ones from somewhere else whose 刪除 stopped in the middle."""
    settings, records = agent_files.read_all(place.root), agent_files.read_records(place.root)
    work = {item["file"]: item for item in agent_files.all_work(place) if isinstance(item.get("file"), str)
            and (agents is None or item.get("space_id") == agents["space_id"])}
    entries = agent_files.made_here(place.root, agents) if agents else {}
    rows = []
    for file in sorted({*settings, *records, *work}):
        record = agent_files.record_to_use(place, agents, file, records.get(file))
        if agents and file not in entries and isinstance(record, dict) and record["space_id"] == agents["space_id"]:
            copied = next((entry for entry in agents["agents"] if same_agent(record, entry)), None)
            if copied:
                entries[file] = copied
        row = made_row(place, file, settings.get(file), record, work.get(file), entries.get(file), agents)
        row.only_copy = record is not None and file not in records
        rows.append(row)
    mine = list(entries.values())
    connected = [connected_row(entry) for entry in (agents or {"agents": []})["agents"] if entry not in mine]
    return rows + with_half_deleted(connected, place, agents)


def with_half_deleted(rows: list[Row], place: Place, agents: dict | None) -> list[Row]:
    """Only 繼續刪除 and 接回去 help these agents, so each one has a row, also when it is not in the 名單."""
    rows = list(rows)
    for work in agent_files.all_work(place):
        if work.get("kind") != "delete" or "file" in work or agents and work["space_id"] != agents["space_id"]:
            continue
        row = next((row for row in rows if same_agent(vars(row), work)), None)
        if row is None:
            row = Row(work["sent"]["name"], "", None, work["agent_id"], work["app_id"], work["platform_name"],
                      reachable=True, in_space=True)
            rows.append(row)
        row.agent_id, row.work, row.agent_deleted = work["agent_id"], work, work["agent_deleted"]   # an old 名單 has only the App
        row.states.add("half_deleted")
    return rows


def made_row(place: Place, file: str, agent: AgentFile | None, record, work: dict | None, entry: dict | None,
             agents: dict | None) -> Row:
    good = record if isinstance(record, dict) else None
    settings = agent.settings if agent else None
    sent = good["sent"] if good else {}
    known = entry or sent or (vars(settings) if settings else None) or (work or {}).get("sent") or {}
    row = Row(str(known.get("name") or file), str(known.get("purpose") or ""), file, record=good, settings=settings,
              listed=entry is not None, other_names=tuple((entry or {}).get("other_names", [])))
    row.work = work
    row.made_by_agent = (good or work or {}).get("made_by_agent") is True
    row.agent_deleted = bool(work) and work.get("agent_deleted") is True
    if entry or good:
        numbers = entry or agent_files.list_entry(good)
        row.agent_id, row.app_id = numbers.get("agent_id"), numbers["app_id"]
        row.reachable = bool(entry or agents and good["space_id"] == agents["space_id"])
    if good:
        row.platform_name = good["platform_name"]
        row.copy = agent_files.copy_of(place, file, good)
        first_tools = agent_first_tools.state(good)
        if first_tools == agent_first_tools.WAITING:
            row.states.add("tools_waiting")
            row.notes.append(NO_TOOLS)
        elif first_tools == agent_first_tools.UNCLEAR:
            row.notes.append(TOOLS_UNCLEAR)
    if agent and agent.problem:
        row.text = f"{file}.md：{agent.problem}"
    if isinstance(record, BrokenRecord):
        row.text = str(record)
    row.states |= {code for code, fits in {
        "record_broken": isinstance(record, BrokenRecord),
        "half": bool(work) and work.get("kind") == "make",
        "half_deleted": bool(work) and work.get("kind") == "delete",
        "half_updated": bool(agent) and agent_files.is_saved_version(work, agent.version),
        "file_gone": agent is None,
        "broken": bool(agent and agent.problem),
        "other_space": bool(good and agents) and good["space_id"] != agents["space_id"],
        "not_sent": record is None,
        "changed": bool(good and settings) and not is_sent(settings, good),
        "not_listed": entry is None,
        "latest": True,
    }.items() if fits}
    return row


def connected_row(entry: dict) -> Row:
    return Row(entry["name"], entry["purpose"], None, entry.get("agent_id"), entry["app_id"], entry.get("agent_name"),
               reachable=True, listed=True, states={"ready"} if entry["app_id"] is not None else {"ready", "not_chosen"},
               other_names=tuple(entry.get("other_names", [])),
               app_name=None if entry.get("agent_name") else entry["app_name"])


# --- the pages (sections 10.1 to 10.3)


def with_pages(rows: list[Row], agents: dict | None, found: Found) -> list[Row]:
    """The rows with the pages that ask them. A name that has no row gets one."""
    rows, default = list(rows), (agents or {}).get("default")
    names = dict.fromkeys([*found.names, *found.unloaded])
    for name in names:
        row = row_of(rows, name)
        if row is None:
            row = Row(name, "", states={"not_connected"})
            rows.append(row)
        # two names can belong to one row: the one of the 名單 and the one of its Agent 設定
        row.pages = tuple(dict.fromkeys([*row.pages, *found.names.get(name, ())]))
        row.unloaded_files = tuple(dict.fromkeys([*row.unloaded_files, *found.unloaded.get(name, ())]))
    for row in rows:
        maybe = [page for name in names_of(row) if row_of(rows, name) is row for page in found.maybe(name)]
        old = [name for name in row.other_names if row_of(rows, name) is row
               and not (row.settings and row.settings.name == name)]
        rename = to_change(found, old, row.name)
        row.rename = rename and {"text": rename["text"], "say": rename["say"]}
        row.maybe_pages = tuple(page for page in dict.fromkeys(maybe) if page not in row.pages)
        if default and row.listed and row.name == default:
            row.unnamed_pages = found.unnamed
    return rows


def names_of(row: Row) -> list[str]:
    """The names that can mean this row: the ones of the 名單, and the one that its Agent 設定 has now."""
    return list(dict.fromkeys([row.name, *row.other_names, *([row.settings.name] if row.settings else [])]))


def row_of(rows: list[Row], name: str) -> Row | None:
    """The row of the agent that a page means with this name. The 名單 decides, and then the Agent 設定."""
    listed = next((row for row in rows if row.listed and row.name == name),
                  next((row for row in rows if name in row.other_names), None))
    return listed or next((row for row in rows if row.settings and row.settings.name == name),
                          next((row for row in rows if not row.listed and not row.in_space and row.name == name), None))


def other_pages(agents: dict | None, found: Found) -> dict:
    """The lines under the list: the pages without a name, the pages that do not say it, and the files nobody read.
    say: what the student can tell the Coding Agent. A page that uses agent.list is not here, and a page can also get
    a name of the list from another page."""
    entries = (agents or {"agents": []})["agents"]
    unclear = [one for one in found.unclear if not one.uses_list]
    files = dict.fromkeys(file for one in unclear for file in one.files)
    name = json.dumps(entries[0]["name"] if entries else EXAMPLE, ensure_ascii=False)
    return {
        "unnamed": {"pages": as_json(found.unnamed), "default": agents["default"]} if found.unnamed and entries else None,
        "unclear": {"pages": as_json(tuple(one.page for one in unclear)),
                    "say": f"請看 {'、'.join(files)} 要問的 agent。固定的角色直接寫出名字，例如 agent.ask(問題, {{ agent: {name} }})，"
                           "不要用變數。從 agent.list() 來的名字不用改。"} if unclear else None,
        "unreadable": list(found.unreadable)}


# --- the platform


def with_platform(client, place: Place, agents: dict, why_missing: Callable[[object, int, int], str],
                  my_tools: list[str] | None = None, found: Found = Found()) -> dict:
    """The same list with what the platform says: {"agents": [...], "note": text or None, "details": of the note,
    "no_answer": the platform did not answer}. AuthError goes out.

    why_missing(client, space, app): no_access | not_found | unknown, for an App that is not in the App list.
    my_tools: the names of the 我的工具 of this project that work, or None when nobody knows."""
    rows, space = with_pages(read_rows(place, agents), agents, found), agents["space_id"]
    note, details = ask_platform(client, space, rows, why_missing, my_tools)
    gone = without_provider(client, space, [row.on_platform for row in rows if row.on_platform])
    for row in rows:
        row.provider_gone = row.on_platform is not None and row.on_platform["id"] in gone
    return {"agents": ordered([row.shown() for row in rows]), "note": note, "details": details, "no_answer": note == NO_ANSWER}


def without_provider(client, space: int, agents: list[dict]) -> set[int]:
    """The numbers of these agents whose provider is not in the Space any more. Without an own provider in them, it asks
    nothing. It does not look at the models: that is a slow question for each provider. The window does (agent_model.gone)."""
    used = {agent["id"]: agent["provider_id"] for agent in agents if type(agent.get("provider_id")) is int}
    if not used:
        return set()
    try:
        known = {one["id"] for one in client.list_providers(space)}
    except AuthError:
        raise
    except MitacError:   # nobody knows it
        return set()

    def is_lost(number: int) -> bool:   # the list can be only a part
        try:
            client.read_provider(space, number)
        except AuthError:
            raise
        except NotFoundError:   # only this answer says it
            return True
        except MitacError:
            pass
        return False

    lost = {number for number in set(used.values()) - known if is_lost(number)}
    return {agent for agent, number in used.items() if number in lost}


def ask_platform(client, space: int, rows: list[Row], why_missing: Callable[[object, int, int], str],
                 my_tools: list[str] | None, must_ask: bool = False) -> tuple[str | None, dict | None]:
    """Add what the platform says to these rows. It gives the note above the list and its details.

    must_ask: also when no row is on the platform, to know if it answers now."""
    here = [row for row in rows if row.reachable and row.app_id is not None]
    note = details = None
    for row in rows:
        row.answered = True   # until no_answer()
    if here or must_ask:
        try:
            apps = {app["id"]: app for app in client.list_apps(space)}
        except AuthError:
            raise
        except (ForbiddenError, NotFoundError) as error:
            note, details = SPACE_CLOSED, error.details
            for row in here:
                row.states.add("no_access")
        except MitacError as error:
            note, details = NO_ANSWER, error.details
            for row in here:
                no_answer(row, None)
            for row in rows:
                row.answered = False
        else:
            with ThreadPoolExecutor(max_workers=8) as pool:
                list(pool.map(lambda row: look(client, space, row, apps, why_missing, my_tools), here))
            waiting = [row for row in here if NO_TOOLS in row.notes]
            for choice in {row.record["sent"]["tools"] for row in waiting}:
                reason, tools_details = why_no_tools(client, space, choice)
                for row in [row for row in waiting if row.record["sent"]["tools"] == choice]:
                    row.details = row.details or tools_details
                    row.notes[row.notes.index(NO_TOOLS)] = reason
    return note, details


def problem_on_platform(client, place: Place, agents: dict, name: str, known: str) -> str | None:
    """Why the agent with this name cannot answer: no_access | gone | app_gone | no_parent | not_ready | space_closed, or None when
    the platform does not say it. known: what it just said about the App, no_access or not_found."""
    space = agents["space_id"]
    try:
        row = row_of(read_rows(place, agents), name)
        apps = {app["id"]: app for app in client.list_apps(space)}
        look(client, space, row, apps, lambda *_: known, None)
    except (ForbiddenError, NotFoundError):
        return "space_closed"
    except (MitacError, OSError):   # OSError: another program has made-agents.json
        return None
    return next((state for state in ("no_access", "gone", "app_gone", "no_parent", "not_ready") if state in row.states), None)


def look(client, space: int, row: Row, apps: dict[int, dict], why_missing, my_tools: list[str] | None) -> None:
    """Add the states of one agent that only the platform knows."""
    app = apps.get(row.app_id)
    app_state = "ok" if app else why_missing(client, space, row.app_id)
    not_ready = "not_ready" if row.file is None else "app_gone"
    if app_state == "no_access":
        row.states.add("no_access")
        return
    if app_state == "unknown":
        no_answer(row)
        return
    if row.agent_id is None:   # an old 名單 knows only the App
        if not app:
            row.states.add("gone")
        else:
            look_at_unnamed(client, space, row, app, my_tools)
        return
    try:
        parent = parent_of(client, space, app, row.agent_id) if app else None
        if parent != row.agent_id:
            row.states.add("no_parent" if app and parent is None else not_ready)
    except AuthError:
        raise
    except MitacError as error:   # nobody knows it, so the row stays as the files say
        no_answer(row)
        row.details = error.details
        return
    try:
        agent = client.get_agent(space, row.agent_id)
    except AuthError:
        raise
    except NotFoundError:
        row.states.add("gone")
        if row.only_copy and not row.listed:   # a member deleted it, and git took its files away
            row.states.add("not_sent")
    except ForbiddenError:   # it can chat, but this account cannot read it
        if row.file is not None:
            row.notes.append(CANNOT_CHANGE)
    except MitacError as error:
        no_answer(row)
        row.details = error.details
    else:
        row.on_platform = agent
        look_elsewhere(row, agent, my_tools)
        if row.platform_name and agent.get("name") != row.platform_name:
            has_other_name(row, agent)
        elif row.record:
            record = last_sent(row.record, row.copy, agent)
            if was_changed(agent, record, row.settings):
                row.states.add("platform_changed")
            if row.settings:   # git can put back an old 建立記錄, so the files alone do not say it
                row.states.discard("changed")
                if not is_sent(row.settings, record):
                    row.states.add("changed")


def no_answer(row: Row, note: str | None = NO_ANSWER) -> None:
    """The platform did not answer. An agent of this project shows the state of its file, with a note."""
    row.answered = False
    if row.file is None:
        row.states.add("unknown")
    elif note:
        row.notes.append(note)


def has_other_name(row: Row, item: dict) -> None:
    """The number is there, but with another name on the platform. item: the agent, or the App of an old 名單."""
    row.states.add("other_agent")
    if row.file is None:
        row.text = f"平台上這個編號叫「{str(item.get('name'))[:60]}」。它是同一個嗎？"


def no_parent_text(name: str) -> str:
    return f"現在不能聊天：『{name}』還沒有接上 agent。請換一個 agent，或請老師檢查 Agent Builder 的設定。"


def look_at_unnamed(client, space: int, row: Row, app: dict, my_tools: list[str] | None) -> None:
    """An old 名單 does not say which agent it is, so the App tells. Without an answer the row stays as it is."""
    if row.app_name and app["name"] != row.app_name:
        has_other_name(row, app)
    try:
        agent = client.parent_agent(space, app["id"])
    except AuthError:
        raise
    except NotFoundError:
        row.states.add("no_parent")
        return
    except ForbiddenError:
        return
    except MitacError:
        row.answered = False
        return
    row.agent_id, row.on_platform = agent["id"], agent
    look_elsewhere(row, agent, my_tools)


def look_elsewhere(row: Row, agent: dict, my_tools: list[str] | None) -> None:
    """Only for an agent of somewhere else: the tools of an agent of this project are in this project."""
    if row.file is not None:
        return
    row.other_project = my_tools_elsewhere.is_made_by_vcstage(agent)
    text = my_tools_elsewhere.note(my_tools_elsewhere.has_my_tools(agent), my_tools)
    if text and not row.states & CANNOT_CHAT:
        row.notes.append(text)


def parent_of(client, space: int, app: dict, expected: int) -> int | None:
    """The agent that this App of the App list has, or None.

    An App with no agent has no parent_agent_id. Maybe the list never has it, so then the App itself tells."""
    if "parent_agent_id" in app:
        return app["parent_agent_id"]
    try:
        return client.parent_agent(space, app["id"])["id"]
    except NotFoundError:
        return None
    except ForbiddenError:   # this account cannot read the agent, but it can use the App
        return expected


def why_no_tools(client, space: int, choice: str) -> tuple[str, dict | None]:
    """Why an agent of this Space does not have the tools of its Agent 設定 yet (section 6.4), and the 詳細內容 of an
    error. The 建立記錄 says only that they wait."""
    found = find_tools(client, space, choice)
    return found.reason or NO_TOOLS + "請按「接上工具」。", found.details
