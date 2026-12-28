"""「這個網頁需要…」: the hint on the right after a 網頁提問 that no agent could answer (docs/design/make-agent.md, section 10.4).

The page gets one short text. The right side says which agent the page needs, why nobody can ask it, and what to do.
A page can only make a hint appear. Only the newest one counts, and only in the memory. It never has the question.
This module knows nothing about HTTP entries or .env, and it never asks the platform.
"""

from __future__ import annotations

import threading
from dataclasses import dataclass

from . import agent_files, agent_list
from .agent_files import Place
from .page_question import PageQuestionError
from .project_agents_list import CHOOSE, MAKE, NO_ANSWER, REPLACE, Row, no_parent_text, read_rows, row_of

BAD_NAME = "現在問不到這個 agent，因為網頁寫的名字不能用。請 Coding Agent 改網頁裡的名字。"
SPACE_CLOSED = "space_closed"   # the platform refuses the whole Space, not only this agent
OPEN_SETTINGS = {"text": "打開「連線設定」", "do": "settings"}
# state: (text, buttons), when the hint must say more than the row of step 2. The buttons as in project_agents_list.
MADE = {
    "not_sent": ("它還沒有建立。Agent 設定寫好了。", [("看內容並建立", "send", None)]),
    "other_space": ("它在別的 Space。", [("看內容並建立", "send", None)]),
    "not_listed": ("平台上有它，但是網頁還找不到它。", [("接上", "send", None)]),
    "gone": ("平台上找不到它，可能被刪掉了。", [("重新建立", "send", None)]),
    "app_gone": ("要先修好才能聊天。", [("修好它", "send", None)]),
    "no_access": ("你的帳號看不到它。請問組員。", []),
}
CONNECTED = {
    "not_chosen": ("這個 Space 裡還沒有選它是誰。", [CHOOSE, MAKE]),
    "gone": ("平台上找不到它，可能被刪掉了。", [REPLACE]),
    "no_parent": ("", [REPLACE]),
    "not_ready": ("它現在不能聊天，要先準備好。", [("準備好", "connect", "ready")]),
    "no_access": ("你的帳號看不到它。請問組員，或換一個 agent。", [REPLACE]),
}
# The agent is on the platform and only the 名單 does not have it. These states say something else about it.
IN_NO_LIST = {"platform_changed", "half_updated", "tools_waiting", "changed", "latest"}


@dataclass(frozen=True)
class Need:
    """What a page needed. name: what the page wrote, or the name of the 預設 agent, or None when nobody knows a name.

    app_id and state: only when the platform refused this App. checked: the platform said the state itself, so a later
    check can also say that the problem is solved."""
    name: str | None
    unnamed: bool = False      # the page wrote no name
    app_id: int | None = None
    state: str | None = None   # gone | no_access | app_gone | no_parent | not_ready | space_closed
    checked: bool = False
    details: dict | None = None


class CannotAsk(PageQuestionError):
    """Nobody can answer this page, and the right side says why. need is None when the page gets no hint."""

    def __init__(self, code: str, need: Need):
        written = None if need.unnamed else need.name
        bad = written is not None and agent_files.name_problem(written) is not None   # the page wrote it, so check it
        self.need = None if bad else need
        # The page wrote no name: it does not learn the one of the 預設 agent. The right side shows it.
        named = written is not None and code != "no_list"
        super().__init__(code, BAD_NAME if bad else f"現在問不到「{need.name}」。請看右邊的說明。" if named else None)


class PageHint:
    """The newest need. number changes with each new hint and when the hint goes away."""

    def __init__(self):
        self._lock = threading.Lock()
        self.number, self.need = 0, None

    def show(self, need: Need) -> None:
        with self._lock:
            self.number, self.need = self.number + 1, need

    def close(self, number: int | None = None) -> None:
        """number: only when this one is still the newest."""
        with self._lock:
            if self.need is not None and number in (None, self.number):
                self.number, self.need = self.number + 1, None

    def answered(self, app_id: int) -> None:
        """This App answered a page, so it is not the problem any more."""
        number, need = self.now()
        if need and need.app_id == app_id:
            self.close(number)

    def now(self) -> tuple[int, Need | None]:
        with self._lock:
            return self.number, self.need


def shown(need: Need, place: Place, agents: dict | None, old_app: int | None) -> dict | None:
    """What the right side shows: {title, text, say, details, buttons, agent}, or None when the problem is solved.

    agent: {file, name} of its row in step 2, or None when the page needs no certain agent.
    old_app: the App of .env in an old project. It counts only without an agent 名單."""
    if need.unnamed and agents is None:
        if old_app is None:
            return no_name([], is_new=True)
        if need.app_id != old_app:
            return None
        text = "你的帳號看不到現在的 agent。" if need.state == "no_access" else "平台上找不到現在的 agent，可能被刪掉了。"
        return hint("這個網頁現在問不到 agent", text + "請到「連線設定」換一個。", [OPEN_SETTINGS], details=need.details)
    name = agents["default"] if need.unnamed else need.name
    if not name:
        return no_name(agents["agents"])
    row = row_of(read_rows(place, agents), name)
    found = of_name(need, name, row, place, agents)
    return found and {**found, "agent": {"file": row.file if row else None, "name": row.name if row else name}}


def of_name(need: Need, name: str, row: Row | None, place: Place, agents: dict | None) -> dict | None:
    entry = agent_list.find(agents, name) if agents else None
    title = f"這個網頁需要「{name}」"
    if entry and entry["app_id"] is not None and entry["app_id"] != need.app_id:
        return None   # the name has an App that nobody complained about
    if entry and entry["app_id"] is not None:
        if need.state == SPACE_CLOSED:
            return hint(title, "你的帳號不能用這個專案的 Space。請到「連線設定」選自己的 Space。", [OPEN_SETTINGS],
                        details=need.details)
        return of_row(title, row, need.state, need.details)
    if row is not None:
        state = row.shown()["state"]
        return of_row(title, row, "not_listed" if entry is None and row.record and state in IN_NO_LIST else state)
    problem = agent_files.problem_of_name(place.root, name)
    if problem:
        return hint(title, f"它的 Agent 設定寫錯了：{problem}")
    return hint(title, "專案裡還沒有它。請複製這句話，貼給 Coding Agent：",
                [{"text": "複製這句話", "do": "copy"}, {"text": "自己建立", "do": "create", "name": name}],
                say=f"我的網頁需要一個 agent，名字叫「{name}」。先看 Space 裡有沒有合適的，再問我要用現成的還是做新的。")


def of_row(title: str, row: Row, state: str, details: dict | None = None) -> dict:
    table, as_listed = (CONNECTED if row.file is None else MADE), row.shown()
    if state == "no_parent":
        text, buttons = no_parent_text(row.name), table[row.missing_parent_action()][1]
    elif state in table:
        text, buttons = table[state]
    else:
        text = f"它的 Agent 設定寫錯了：{row.text}" if state == "broken" else as_listed["text"]
        buttons = [(one["text"], one["do"], one.get("want")) for one in as_listed["buttons"]
                   if one["do"] not in ("edit", "delete")]
    return hint(title, text, [{"text": text, "do": do, "want": want, "file": row.file,
                               "name": row.name if row.file is None else None}
                              for text, do, want in buttons], details=details)


def no_name(entries: list[dict], is_new: bool = False) -> dict:
    """is_new: the first agent of a new 名單 is also the one for these pages. Later the student must choose it."""
    return hint("這個網頁沒有寫要問誰。", "請選一個 agent 來回答它。" if entries else "這個專案還沒有 agent。",
                [{"text": "選一個", "do": "choose"} if entries else
                 {"text": "＋ 建立 agent", "do": "create", "is_last_step": is_new}])


def hint(title: str, text: str, buttons: list[dict] = (), say: str | None = None, details: dict | None = None) -> dict:
    """is_last_step: after this button the page can ask, so the window sends the student back to the page."""
    return {"title": title, "text": text, "say": say, "details": details, "agent": None,
            "buttons": [{"file": None, "name": None, "agent_id": None, "want": None, "is_last_step": True, **button}
                        for button in buttons]}


def solved(need: Need, rows: list[dict]) -> bool:
    """Does this check of the platform say that the agent works now? rows: of project_agents_list.with_platform()."""
    return need.checked and any(row["listed"] and row["app_id"] == need.app_id and row["can_chat"]
                                and row["state"] != "unknown" and NO_ANSWER not in row["notes"] for row in rows)


def has_no_agent_yet(place: Place, agents: dict | None, name: str) -> bool:
    """The project has an Agent 設定 with this name, and this Space has no agent of it. The name is not in the 名單."""
    try:
        row = row_of(read_rows(place, agents), name)
    except OSError:   # another program has made-agents.json
        return False
    if row is None:
        return agent_files.problem_of_name(place.root, name) is not None
    return row.file is not None and (row.record is None or bool(row.states & {"broken", "other_space"}))
