"""What the commands of the Coding Agent do in VCStage (docs/design/make-agent.md, section 5). shell/agent.py asks here.

A command has no student in front of it. So it does only what has nothing to choose: decide_send() and agent_link.use()
say that. For everything else it changes nothing, and a WindowRequest opens the 確認視窗 in VCStage. That request agrees
to nothing: it only says which window to open. delete always ends there.

make_agent and delete_agent are of the 內建工具 (shell/builtin_tool.py). The student agreed in VansPod, so they open no window.
shell/agent.py does not have them.
"""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass
from typing import Callable

from . import agent_files, agent_first_tools, agent_link, agent_make, agent_names, own_agents_work, space_agents
from .agent_compare import is_sent
from .agent_files import ALL_TOOLS, file_name_problem
from .agent_work import CHOOSE_FIRST, MESSAGES, Desk, Plan, Stop, no_such_file, stops
from .mitac import MitacClient
from .project_agents import ProjectAgents, plan_of

REQUEST_SECONDS = 600
MOST_LISTED = 100
NOT_MADE = "模擬模式，沒有真的建立。"
TOOLS_STAY = "「工具」那一行改了，但是沒有送出：它只在第一次接上工具時用。要換工具，請學生在「連線設定」點這個 agent 的名字，在視窗裡勾。"
# These need the student. All other codes are an error, and no window helps.
CHOOSE = {"waiting", "name_used", "old_agent_gone", "no_space", *CHOOSE_FIRST}
WHY = {
    "different": "平台上的內容和上次送出的不一樣，要選用哪一種。",
    "shared": "它已經有人建好了，這台電腦第一次改它，要先選。",
    "again": "平台上找不到它，或那個編號是別的 agent。要不要再建一個，由學生決定。",
    "repair": "它現在不能聊天，修好它會在平台多一個項目。",
    "put_back": "它上次刪到一半。",
    "space": "還不知道要用哪一個 Space。",
    "tools": "它第一次用「vans-mcp 全部」，要先看說明。",
    "delete": "要不要刪，由學生決定。",
    "name_used": "這個名字已經有別的 agent 在用。",
    "not_ready": "它還不能聊天，要先準備好。",
}
WHY_OF = {"first_change": "shared", "gone": "again", "other_agent": "again", "no_space": "space"}   # of a code
ROW_FIELDS = ("file", "name", "purpose", "agent_id", "state", "label", "text", "notes", "can_chat", "pages",
              "unnamed_pages", "maybe_pages", "unloaded_files", "rename", "details")
REQUEST_SAYS = {
    "waiting": "還在等學生在 VCStage 選。",
    "expired": "等了 10 分鐘，學生還沒有選，所以不等了。",
    "cancelled": "學生按了取消。",
    "answered": "學生按了，VCStage 正在處理。",
}


class MustChoose(Stop):
    """Nothing changed, because only the student can decide. why: a key of WHY."""

    def __init__(self, why: str):
        super().__init__("waiting", "要由學生選。")
        self.why = why

    def result(self, file: str | None) -> dict:
        return {**super().result(file), "why": self.why}


@dataclass
class Step:
    """One press that the command does in place of the student."""
    plan: Plan
    choice: str
    given: dict
    same_name: list[dict]   # the other agents of the Space with the name that the agent gets now


# --- send


def decide_send(desk: Desk, file: str) -> Step:
    """The press for this file, or MustChoose (section 5.1). The window of the same button decides what there is to do."""
    desk.client   # before anything else: not_logged_in
    plan = plan_of(desk, "send", file)
    if plan.window == "review":
        return decide_review(desk, plan)
    if plan.window == "continue" and asks_all_tools(desk, plan):
        raise MustChoose("tools")
    if plan.window in ("continue", "connect", "equal"):
        return Step(plan, "go_on", {}, [])
    if plan.window == "join" or plan.window == "repair" and plan.show["app_name"] is None:
        return Step(plan, plan.window, {}, [])
    raise MustChoose(plan.window)


def decide_review(desk: Desk, plan: Plan) -> Step:
    show, given, in_space = plan.show, {}, plan.show["in_space"]
    if plan.kind == "make" and show["space_id"] is None:
        if not show["spaces"]:
            raise Stop("space_no_access", "你的帳號還沒有可以用的 Space。請問老師。")
        if len(show["spaces"]) > 1:
            raise MustChoose("space")
        given["space_id"] = show["spaces"][0]["id"]
        in_space = agent_names.in_space(desk, given["space_id"])
    if asks_all_tools(desk, plan):
        raise MustChoose("tools")
    name, before = show["fields"]["name"], show["before"]
    is_new = before is None or before["name"] != name
    return Step(plan, "send", given, [one for one in in_space if one["name"] == name] if is_new else [])


def asks_all_tools(desk: Desk, plan: Plan) -> bool:
    """Would this press be the first one with 「vans-mcp 全部」? The student must read what that means."""
    found = agent_files.read_all(desk.root).get(plan.file)
    if found is None or found.settings is None or found.settings.tools != ALL_TOOLS:
        return False
    agents = desk.agents()
    space = agents and agents["space_id"]
    known = [one for one in agent_files.all_work(desk.place) if one.get("file") == plan.file
             and space in (None, one.get("space_id"))]
    if plan.window == "continue" and any(work.get("agent_asked") for work in known):
        return False   # it goes on with the settings from before
    if plan.kind != "make":   # the 建立記錄 of a new agent is of another one, maybe of another person
        record = agent_files.record_to_use(desk.place, agents, plan.file, agent_files.read_record(desk.root, plan.file))
        if record and agent_first_tools.are_connected(record):
            return False   # this press sends no tools
        known.append(record)
    return ALL_TOOLS not in [one["sent"]["tools"] for one in known if one and "sent" in one]


def is_changed(desk: Desk, file: str) -> bool:
    """Is the file newer than what the platform got? After 繼續 and 修好它."""
    found, record = agent_files.read_all(desk.root).get(file), agent_files.read_record(desk.root, file)
    return bool(found and found.settings and record) and not is_sent(found.settings, record)


def tools_stay(desk: Desk, file: str) -> bool:
    """Does the file have another line 工具 than the first tools that were connected? No command sends it."""
    found, record = agent_files.read_all(desk.root).get(file), agent_files.read_record(desk.root, file)
    return bool(found and found.settings and record) and agent_first_tools.are_connected(record) \
        and found.settings.tools != record["sent"]["tools"]


# --- the requests for a window (section 5.3)


@dataclass
class WindowRequest:
    number: int
    window: dict   # {"do", "file"} or {"do": "connect", "name", "agent_id", "want"}
    at: float
    state: str = "waiting"   # waiting | expired | cancelled | answered
    result: dict | None = None   # of the press


class WindowRequests:
    """Only the newest one, and only in memory. It opens a window and agrees to nothing."""

    def __init__(self, clock: Callable[[], float] = time.monotonic):
        self._clock, self._lock, self._last, self._number = clock, threading.Lock(), None, 0

    def now(self) -> WindowRequest | None:
        with self._lock:
            last = self._last
            if last and last.state == "waiting" and self._clock() - last.at >= REQUEST_SECONDS:
                last.state = "expired"
            return last

    def ask(self, window: dict) -> None:
        with self._lock:
            self._number += 1
            self._last = WindowRequest(self._number, window, self._clock())

    def next_command(self, window: dict) -> None:
        """A new command forgets how the last request ended, and a request for the same agent. Another one still waits."""
        last = self.now()
        with self._lock:
            if last and last is self._last and (last.state != "waiting" or is_same(last.window, window)):
                self._last = None

    def pressed(self, number: int) -> None:
        """The student chose in one browser tab. The others close their window."""
        self._change(number, "answered", None)

    def answered(self, number: int, result: dict) -> None:
        self._change(number, "answered", result)

    def cancelled(self, number: int) -> None:
        """The window closed. After a press that counts only when the student still had something to choose."""
        last = self.now()
        result = last.result if last else None
        if last and (last.state in ("waiting", "expired") or result and (result.get("plan") or result.get("shared"))):
            self._change(number, "cancelled", None)

    def _change(self, number: int, state: str, result: dict | None) -> None:
        with self._lock:
            if self._last and self._last.number == number:
                self._last.state, self._last.result = state, result


def is_same(one: dict, other: dict) -> bool:
    return all(one.get(key) == other.get(key) for key in ("file", "agent_id"))


# --- the commands


class Commands:
    """run() answers one command. Each one blocks, gives a dict, and does not raise for an expected failure.

    rows: the list of this project as the platform says now: server.agents_for_command().
    space: the Space of a project with no agent 名單, or None. url: the address of VCStage for the student.
    before: runs before each command. read_space: asks the platform for list, and step 2 gets the same answer.
    other_source: the commands of the agent 來源 that the project uses now, or None for Agent Builder (peas_commands.py)."""

    def __init__(self, agents: ProjectAgents, rows: Callable[[], dict], space: Callable[[], int | None], url: str,
                 mock: bool = False, before: Callable[[], None] = lambda: None,
                 clock: Callable[[], float] = time.monotonic,
                 read_space: Callable[[MitacClient, int], space_agents.Space] = space_agents.read_space,
                 other_source: Callable[[WindowRequests], dict[str, Callable[[dict], dict]] | None] = lambda _requests: None):
        self._agents, self._rows, self._space, self._url = agents, rows, space, url
        self._mock, self._before, self._read_space, self._other_source = mock, before, read_space, other_source
        self.requests = WindowRequests(clock)
        self._commands = {"status": self._status, "list": self._list, "use": self._use, "send": self._send,
                          "delete": self._delete,
                          "make_agent": lambda given: own_agents_work.make(self._agents, given),
                          "delete_agent": lambda given: own_agents_work.delete(self._agents, given)}

    def knows(self, name: str) -> bool:
        return name in self._commands

    def run(self, name: str, given: dict) -> dict:
        try:
            self._before()
            answer = (self._other_source(self.requests) or self._commands)[name](given)
        except Stop as stop:
            answer = failed(stop.result(None))
        return {**answer, "message": NOT_MADE + answer["message"]} if self._mock else answer

    def request(self) -> dict | None:
        """For the browser: which window to open, or to close when it is not waiting any more."""
        last = self.requests.now()
        return last and {"number": last.number, "state": last.state, **last.window}

    # --- status and list

    def _status(self, given: dict) -> dict:
        file = checked_file(given["file"]) if given.get("file") is not None else None
        listed = self._rows()
        if listed["error"]:
            raise Stop("list_broken", listed["error"])
        rows = [row for row in listed["agents"] if file in (None, row["file"])]
        if file and not rows:
            raise no_such_file(file)
        last = self.requests.now()
        message = "".join([f"這個專案有 {len(rows)} 個 agent。" if file is None else f"這是「{rows[0]['name']}」的狀態。",
                           "" if listed["logged_in"] else "學生還沒登入，所以只看了專案裡的檔案。",
                           listed["note"] or "", *request_says(last)])
        return {"ok": True, "result": "status", "message": message, "logged_in": listed["logged_in"],
                "agents": [{**{key: row[key] for key in ROW_FIELDS}, "made_here": row["file"] is not None} for row in rows],
                "other_pages": listed["pages"], "details": listed["details"],
                "request": about_request(last)}

    def _list(self, given: dict) -> dict:
        words = given["search"].strip().lower() if isinstance(given.get("search"), str) else ""

        def read(desk: Desk) -> dict:
            client = desk.client
            try:
                agents = desk.agents()
            except Stop as stop:
                if stop.code not in ("old_project", "old_agent_gone"):
                    raise
                agents = None   # only to look at the Space
            space = agents["space_id"] if agents else self._space() or only_space(client)
            with stops(client, space):
                found = self._read_space(client, space)
            rows = [row for row in space_rows(desk, agents, space, found)
                    if not words or any(words in str(row[key]).lower() for key in ("agent_id", "name", "platform_name", "purpose"))]
            shown, more = rows[:MOST_LISTED], found.more or len(rows) > MOST_LISTED
            message = f"Space 裡有 {len(rows)} 個{'符合的' if words else ''} agent。" + "".join(
                text for text, fits in ((space_agents.ONLY_CHAT, found.limited),
                                        ("還有沒列出來的。請加上要找的字。", more)) if fits)
            return {"ok": True, "result": "list", "message": message, "space_id": space, "agents": shown, "more": more}
        return self._agents.look(read)

    # --- the commands that change something

    def _send(self, given: dict) -> dict:
        file = checked_file(given.get("file"))
        window = {"do": "send", "file": file}
        self.requests.next_command(window)
        what, step, result = self._send_once(file)
        # An interrupted work goes on with its old content first. Then the file of now is a normal update.
        if result["ok"] and step.plan.window in ("continue", "repair") and self._agents.look(
                lambda desk: {"more": is_changed(desk, file)})["more"]:
            second = self._send_once(file)[2]
            if not second["ok"]:
                return self._ended(second, window)
            notes = [note for note in result["notes"] if note != agent_make.FILE_CHANGED]
            result = {**second, "notes": list(dict.fromkeys([*notes, *second["notes"]]))}
        if not result["ok"]:
            return self._ended(result, window)
        if self._agents.look(lambda desk: {"stay": tools_stay(desk, file)}).get("stay"):
            result = {**result, "notes": [*result["notes"], TOOLS_STAY]}
        return done(what, step, result)

    def _send_once(self, file: str) -> tuple[str, Step | None, dict]:
        """created | updated | unchanged | connected, the step, and the result of the work."""
        steps = []

        def decide(desk: Desk) -> tuple[Plan, str, dict]:
            steps.append(decide_send(desk, file))
            return steps[0].plan, steps[0].choice, steps[0].given
        result = self._agents.press_for_command(decide)
        step = steps[0] if steps else None
        window = step.plan.window if step else ""
        is_same_now = result.get("unchanged") or window == "connect" and result.get("tools_waiting")
        return ("created" if step and step.plan.kind == "make" else "connected" if window in ("join", "repair") else
                "unchanged" if is_same_now else "updated"), step, result

    def _use(self, given: dict) -> dict:
        agent_id, name = given.get("agent_id"), given.get("name")
        if type(agent_id) is not int or not isinstance(name, str):
            raise Stop("refused", "要有 agent 的編號和網頁要寫的名字。")
        window = {"do": "connect", "name": name.strip(), "agent_id": agent_id}
        self.requests.next_command(window)

        def use(desk: Desk) -> dict:
            desk.client
            return agent_link.use(desk, agent_id, name)
        result = self._agents.do("connect", use, "connect", name=name.strip())
        if not result["ok"]:
            asked = result.get("window")   # of agent_link.MustAsk
            return self._ended({**result, "why": asked and ("name_used" if asked.get("want") else "not_ready")}, asked or window)
        return answer_of(result, "connected", f"「{result['name']}」接上了，網頁可以找它了。{MESSAGES['not_yours']}")

    def _delete(self, given: dict) -> dict:
        """Only the window. The plan says before that why VCStage could not delete it."""
        file = checked_file(given.get("file"))
        window = {"do": "delete", "file": file}
        self.requests.next_command(window)
        if self._agents.work()["running"]:
            raise Stop("busy")
        plan = self._agents.plan("delete", file)
        return self._ended({"code": "waiting", "why": "delete", "file": file} if plan["ok"] else plan, window)

    def _ended(self, result: dict, window: dict) -> dict:
        """The answer when nothing was done: an error, or the window for the student."""
        if result["code"] not in CHOOSE:
            return failed(result)
        self.requests.ask(window)
        why = WHY.get(result.get("why") or WHY_OF.get(result["code"]))
        if result["code"] == "name_used":   # the title of the question that the student gets
            why = result["plan"]["title"] + "。" if result.get("plan") else WHY["name_used"]
        return must_choose(window, why or result["message"], self._url)


# --- the answers


def checked_file(file) -> str:
    """The file becomes a part of a path, so it must be only a name."""
    if not isinstance(file, str) or file_name_problem(file):
        raise no_such_file()
    return file


def request_says(last: WindowRequest | None) -> list[str]:
    """How the last window for the student is now, for the message of status."""
    if last is None:
        return []
    return [REQUEST_SAYS[last.state] if last.result is None else
            "學生選好了，已經做完。" if last.result.get("ok") else f"學生按了，但是沒有完成：{last.result['message']}"]


def about_request(last: WindowRequest | None) -> dict | None:
    return last and {**last.window, "state": last.state, "message": request_says(last)[0]}


def must_choose(window: dict, why: str, url: str) -> dict:
    return {"ok": False, "code": "waiting", "file": window.get("file"), "why": why, "url": url,
            "message": f"要由學生選。VCStage 已經準備好視窗。請學生看 {url}，按好以後告訴你。"}


def failed(result: dict) -> dict:
    return {key: result.get(key) for key in ("ok", "code", "message", "file", "details")}


def done(what: str, step: Step, result: dict) -> dict:
    name = result["name"]
    text = {"created": f"「{name}」建好了，網頁可以找它了。請在網頁寫明名字。", "updated": f"「{name}」更新好了。",
            "unchanged": f"「{name}」已經是最新，沒有送出東西。", "connected": f"「{name}」接上了，網頁可以找它了。"}[what]
    if step.plan.window == "connect" and result.get("tools_waiting"):
        text = f"「{name}」還沒有接上工具。"
    numbers = "、".join(str(one["agent_id"]) for one in step.same_name if one["agent_id"] is not None)
    same = [f"Space 裡另外有同名的「{name}」{f'（編號 {numbers}）' if numbers else ''}。"] if step.same_name else []
    return answer_of(result, what, text, same)


def answer_of(result: dict, what: str, text: str, more: list[str] | None = None) -> dict:
    """The reminders come after the message. After 改名 the last one has the files of the pages to change."""
    rename = [f"還有網頁寫著舊名字。{result['rename']['say']}"] if result.get("rename") else []
    return {"ok": True, "result": what, "file": result["file"], "name": result["name"], "agent_id": result["agent_id"],
            "message": "".join([text, *result["notes"], *(more or []), *rename]), "details": result.get("details")}


def only_space(client) -> int:
    """The Space of a project that has none yet: there is nothing to choose when the account has only one."""
    with stops(client):
        spaces = client.list_spaces()
    if len(spaces) != 1:
        raise Stop("no_space", "還沒有選 Space。請學生先在「連線設定」的第 2 步選一個。")
    return spaces[0]["id"]


def space_rows(desk: Desk, agents: dict | None, space: int, found: space_agents.Space) -> list[dict]:
    """The agents of the Space, with only what other people may see: no personality and no tools."""
    ours = {record["agent_id"] for record in agent_files.read_records(desk.root).values()
            if isinstance(record, dict) and record["space_id"] == space}
    entries, rows = (agents or {"agents": []})["agents"], []
    for item in found.agents:   # when limited, these are Apps
        agent_id = item.get("parent_agent_id") if found.limited else item["id"]
        app_id = item["id"] if found.limited else found.chat.get(agent_id)
        entry = next((one for one in entries if agent_id is not None and one.get("agent_id") == agent_id
                      or app_id is not None and one["app_id"] == app_id), None)
        name, purpose = space_agents.names_of(item)
        rows.append({"agent_id": agent_id, "name": name, "platform_name": space_agents.one_line(str(item["name"]), 200),
                     "purpose": purpose, "made_here": agent_id in ours, "used_as": entry and entry["name"],
                     "can_chat": found.limited or agent_id in found.chat, "part_of_other": agent_id in found.parts})
    return rows
