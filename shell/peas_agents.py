"""建立, 修改 and 刪除 with the agent 來源 PEAS (docs/adr/0014), and the list of step 2.

An Agent 設定 is all that a PEAS agent needs, so a saved file counts from the next message: there is no 送出 and no login.
PeasAgents has the same functions as ProjectAgents, and its plans have the same form, so the 確認視窗 is the same one.
The plan has source: "peas", because some of its texts are different. It never asks or changes Agent Builder.

    agents/<file>.md          the Agent 設定, for both sources. Its format does not change for PEAS
    agents/<file>.peas.json   what only PEAS keeps of the agent (peas_choices.py). 刪除 takes it away too, so that a new agent with
                              the same file name does not get the choices of the old one

刪除 changes nothing when it cannot do everything: see delete().
"""

from __future__ import annotations

import os
import secrets
import threading
import time
from contextlib import suppress
from dataclasses import asdict
from pathlib import Path
from typing import Callable, ContextManager

from . import (agent_files, agent_list, agent_names, agent_state, my_tools, peas_agreement, peas_choices, peas_docs_window, peas_model,
               peas_tools)
from .agent_files import AgentFile
from .agent_work import Desk, Plan, Stop, check_file_name, no_such_file, not_written, settings_from
from .mitac import MitacError
from .page_agents import Found, to_change
from .peas_chat import PLACE
from .peas_choices import path as extra_path
from .peas_sessions import InUse
from .project_agents_list import Row, row_of, with_pages

PLAN_SECONDS = 600   # as for the plans of ProjectAgents
NO_SEND = "選 PEAS 時不用送出。檔案存好以後，下一則訊息就用新的內容。"
ONLY_AGENT_BUILDER = "這個專案的 agent 來源是 PEAS，沒有 Space，所以不能這樣做。要用 Space 裡的 agent，請先在「連線設定」第 1 步換回 Agent Builder。"
CHANGED = "Agent 設定剛剛改過了，所以沒有刪除。請再看一次。"
CHATS_STAY = "刪不了它的對話，所以什麼都沒有刪。請等一下再按一次。"


# --- the agents


def read_rows(root: Path, found: Found = Found()) -> list[Row]:
    """The agents of the project: each Agent 設定, sorted by file, with the pages that ask it.

    An agent has the name of its Agent 設定. The names of the same agent in the 名單 work too, as with Agent Builder, so
    the pages do not change. row_of(rows, name) gives the agent that a page means."""
    names, default = names_in_list(root)
    rows = []
    for file, one in agent_files.read_all(root).items():
        name = one.settings.name if one.settings else file
        rows.append(Row(name, one.settings.purpose if one.settings else "", file, settings=one.settings, reachable=True,
                        states={"latest"} if one.settings else {"broken", "latest"}, answered=True, listed=True,
                        text="" if one.settings else f"{file}.md：{one.problem}",
                        other_names=tuple(other for other in names.get(file, []) if other != name)))
    asked = row_of(rows, default) if default else None   # who answers the pages that write no name
    return [row for row in with_pages(rows, {"default": asked.name} if asked else None, found) if row.file is not None]


def names_in_list(root: Path) -> tuple[dict[str, list[str]], str]:
    """{file: the names of its agent in the 名單 of Agent Builder}, and the default there. A broken 名單 has none."""
    try:
        agents = agent_list.load(root / "agents.json")
    except agent_list.BadList:
        agents = None
    if agents is None:
        return {}, ""
    return {file: [entry["name"], *entry.get("other_names", [])]
            for file, entry in agent_files.made_here(root, agents).items()}, agents["default"]


def shown(row: Row) -> dict:
    """The row for step 2, with the fields of project_agents_list. app_id is the file: the chat knows the agent by it."""
    works = row.settings is not None
    return {**row.shown(), "app_id": row.file, "can_chat": works, "buttons": buttons_of(row)}


def buttons_of(row: Row) -> list[dict]:
    return [*([{"text": "修改個性", "do": "edit"}] if row.settings else []), {"text": "刪除", "do": "delete"}]


def is_on_agent_builder(root: Path, file: str) -> bool:
    """As far as the project and this computer know. A 建立記錄 that nobody can read counts too, and so does half-done work."""
    if agent_files.record_path(root, file).exists():
        return True
    here = os.path.normcase(os.path.abspath(root))
    made = agent_files.read_made(root)
    return any(item.get("file") == file and isinstance(item.get("folder"), str) and os.path.normcase(item["folder"]) == here
               for part in ("agents", "work") for item in made[part])


# --- the actions


class PeasAgents:
    """One work at a time, as ProjectAgents.

    pages: which page asks which agent now. partner: the file of the 聊天對象, or None.
    delete_chats(file): all chats of the agent on this computer, or none and an error.
    no_reply(file): nobody answers for this agent while it is open, or a Stop.
    open_models: the models of this class session (peas_model.open_with_link), or a MitacError.
    closed: why PEAS does not work here, or None. is_busy: does a work of Agent Builder still run?
    my_tools_port: the open tool port, or why there is none. link_problem: why the linked key does not work, or None.
    project_root: the project folder with the Skills and the 參考資料, when it is not root (模擬模式)."""

    def __init__(self, root: Path, pages: Callable[[], Found], partner: Callable[[], str | None],
                 delete_chats: Callable[[str], None], no_reply: Callable[[str], ContextManager],
                 open_models: Callable[[], list[str]], closed: Callable[[], str | None] = lambda: None,
                 is_busy: Callable[[], bool] = lambda: False,
                 clock: Callable[[], float] = time.monotonic, my_tools_port: peas_tools.MyToolsPort = lambda: (None, ""),
                 link_problem: Callable[[], str | None] = lambda: None, project_root: Path | None = None):
        self._my_tools_port, self._link_problem, self._project_root = my_tools_port, link_problem, project_root or root
        self._root, self._pages, self._partner, self._delete_chats = root, pages, partner, delete_chats
        self._open_models = open_models
        self._no_reply, self._closed, self._is_busy, self._clock = no_reply, closed, is_busy, clock
        self._lock = threading.Lock()   # held for the whole work
        self._last: dict | None = None
        self._plans: dict[str, tuple[float, Plan]] = {}
        self._plans_lock = threading.Lock()

    def rows(self) -> list[Row]:
        return read_rows(self._root, self._pages())

    def work(self) -> dict:
        return {"running": None, "last": self._last}   # each work is over in a moment

    def models(self, _provider_id: int) -> dict:
        return Stop("wrong_choice").result(None)

    def plan(self, do: str, file: str | None = None, **_asked) -> dict:
        """What the window shows. It changes nothing."""
        try:
            return self._shown(self._plan_of(do, file))
        except Stop as stop:
            return stop.result(None)
        except OSError:   # another program has made-agents.json
            return Stop("not_written", "現在讀不到專案的檔案。請關掉正在使用它們的程式，再試一次。").result(None)

    def answer(self, plan_id: str, choice: str, given: dict) -> dict:
        """The button that the student pressed in the window of this plan."""
        with self._plans_lock:
            end, plan = self._plans.get(plan_id, (0.0, None))
        if plan is None or end <= self._clock():
            return Stop("plan_old").result(None)
        if choice not in plan.choices:
            return Stop("wrong_choice").result(None)
        if self._is_busy() or not self._lock.acquire(blocking=False):
            return Stop("busy").result(None)
        try:
            self._check_open()
            result = plan.choices[choice](self, plan, given)
        except Stop as stop:
            result = stop.result(None)
            if stop.plan:
                result["plan"] = self._shown(stop.plan)
        except OSError as error:
            result = not_written(error).result(None)
        finally:
            self._lock.release()
        self._last = {**result, "do": plan.do, "kind": plan.kind}
        return {**result, "kind": plan.kind}

    def _check_open(self) -> None:
        why = self._closed()
        if why:
            raise Stop("source_closed", why)

    def _plan_of(self, do: str, file: str | None) -> Plan:
        self._check_open()
        if do == "send":
            raise Stop("no_send", NO_SEND)
        if do not in PLANS:
            raise Stop("only_agent_builder", ONLY_AGENT_BUILDER)
        return PLANS[do](self, file)

    def _shown(self, plan: Plan) -> dict:
        plan_id, now = secrets.token_urlsafe(16), self._clock()
        with self._plans_lock:
            self._plans = {key: (end, one) for key, (end, one) in self._plans.items() if end > now}
            self._plans[plan_id] = now + PLAN_SECONDS, plan
        tool = next((tool.title for tool in my_tools.find_tools(self._root)
                     if not tool.broken and tool.title != tool.tool_name), None)
        return {"ok": True, "do": plan.do, "plan_id": plan_id, "window": plan.window, "kind": plan.kind, "source": PLACE,
                "my_tool": tool, **plan.show}

    def _row(self, file: str | None) -> Row:
        if file is None:   # a window for an agent of the Space
            raise Stop("only_agent_builder", ONLY_AGENT_BUILDER)
        check_file_name(file)
        row = next((row for row in self.rows() if row.file == file), None)
        if row is None:
            raise no_such_file(file)
        return row

    def _file(self, file: str) -> AgentFile:
        """The Agent 設定 as it is now."""
        one = agent_files.read_all(self._root).get(file)
        if one is None:
            raise no_such_file(file)
        return one

    def _check_name(self, name: str, file: str | None = None) -> None:
        Desk(self._root, None, lambda: None, time.sleep).check_file_names(name, file)

    # --- the window of one agent

    def plan_agent(self, file: str | None) -> Plan:
        row = self._row(file)
        listed = shown(row)
        is_broken = listed["state"] == "broken"
        model = None if is_broken else peas_model.for_window(self._root, file, self._open_models)
        return self._new_plan("agent", "look", file, row.name, {"agent": {
            "name": row.name, "purpose": row.purpose, "agent_id": None, "file": file,
            "agent_state": agent_state.of(listed["state"]), "unhealthy": None, "fix": None,
            "next": {"label": listed["label"], "text": listed["text"], "buttons": []} if is_broken else None,
            "about": None, "notes": row.notes, "details": None, "to_copy": listed["to_copy"], "rename": row.rename,
            **{key: listed[key] for key in ("pages", "unnamed_pages", "maybe_pages", "unloaded_files")},
            "use_text": None if is_broken else f"請讓我的網頁用「{row.name}」。先問我要放在哪一頁。",
            "mine": [{"text": one["text"], "ask": {"do": one["do"], "file": file}} for one in listed["buttons"]],
            # The right side of the window. type "llm" opens it, for the settings that agent.js knows (SETTINGS).
            "type": None if is_broken else "llm", "members": None, "model": model, "unknown_save": None,
            "tools": None if is_broken else peas_tools.shown(self._root, file, self._my_tools_port, self._link_problem(),
                                                                self._project_root),
            "docs": None if is_broken else peas_docs_window.shown(self._project_root)}},
            {} if is_broken else {"save": PeasAgents.save_choices}, model=model)

    def save_choices(self, plan: Plan, given: dict) -> dict:
        """儲存 in the window of the agent. given["changes"] has only the settings that the student changed, so the others cannot
        stop it. All of them go into agents/<file>.peas.json at once, and they count from the next message."""
        changes = given.get("changes")
        if not isinstance(changes, dict) or not changes or not changes.keys() <= {"model", "tools"}:
            raise Stop("wrong_choice")
        new, seen, agrees = {}, plan.seen["model"], False
        if "model" in changes:
            new["model"] = peas_model.check(changes["model"], seen)
        if "tools" in changes:
            ticks, agrees = peas_tools.choices_of(self._root, plan.file, changes["tools"])
            new.update(ticks)
        self._file(plan.file)   # it is still there
        try:
            if "tools" in changes:   # each tick is on or off, so there are never two different new values
                peas_tools.read(self._root, plan.file)
            if "model" in changes and peas_model.choice(self._root, plan.file) not in (seen["chosen"], new["model"]):
                # the student sees what is there now
                raise Stop("choices_changed", "剛剛有人改過這個 agent 的模型，所以沒有儲存。請再看一次。", plan=self.plan_agent(plan.file))
            if agrees:   # first: without it, no tick is saved
                peas_agreement.give(self._root, plan.file)
            if new:
                peas_choices.change(self._root, plan.file, new)
        except peas_choices.BadChoices as bad:   # nobody writes over it
            raise Stop("not_written", f"沒有儲存。{bad}")
        return self._result(plan.file, plan.name)

    # --- 建立

    def plan_create(self, _file: str | None) -> Plan:
        return self._new_plan("create", "make", None, "", {"fields": {}, "in_space": []}, {"make": PeasAgents.make})

    def make(self, _plan: Plan, given: dict) -> dict:
        settings = settings_from(given["fields"])
        self._check_name(settings.name)
        return self._result(agent_files.create(self._root, settings), settings.name)

    # --- 修改

    def plan_edit(self, file: str | None, window: str = "edit") -> Plan:
        row, one = self._row(file), self._file(file)
        if one.settings is None:
            raise Stop("file_broken", f"{file}.md：{one.problem}請 Coding Agent 修好它。")
        found = self._pages()
        names = []
        for name in (row.name, *row.other_names):
            pages, maybe, _files = agent_names.written_in(found, [name])
            names.append({"name": name, "pages": [page.title for page in pages], "maybe": [page.title for page in maybe]})
        fields = {key: text for key, text in asdict(one.settings).items() if key != "tools"}
        return self._new_plan(window, "update", file, row.name, {
            "fields": fields, "unsent": False, "notes": [], "names": names, "in_space": [], "number": None,
            "unclear": [unclear.page.title for unclear in found.unclear]}, {"save": PeasAgents.save}, version=one.version)

    def save(self, plan: Plan, given: dict) -> dict:
        now = self._file(plan.file)
        if now.version != plan.seen["version"]:   # the student sees what is there now, and the typed words stay
            raise Stop("file_changed", "Agent 設定剛剛改過了，所以沒有儲存。請再看一次。", plan=self.plan_edit(plan.file, "typed"))
        # The first tools of Agent Builder. The window does not show them, so they stay
        settings = settings_from({**given["fields"], "tools": now.settings.tools})
        self._check_name(settings.name, plan.file)
        try:
            agent_files.replace(self._root, plan.file, settings, plan.seen["version"])
        except agent_files.FileChanged:
            raise Stop("file_changed", plan=self.plan_edit(plan.file, "typed"))
        result = self._result(plan.file, settings.name)
        rename = to_change(self._pages(), [plan.name], settings.name) if settings.name != plan.name else None
        if rename:
            count = len(rename["pages"])
            text = f"還有 {count} 頁寫著舊名字。" if count else "可能還有網頁寫著舊名字。"
            result["rename"] = {"text": text + "請複製這句話，貼給 Coding Agent：", "say": rename["say"]}
        return result

    # --- 刪除

    def plan_delete(self, file: str | None) -> Plan:
        row = self._row(file)
        self._check_only_here(row)
        found = self._pages()
        return self._new_plan("peas_delete", "delete", file, row.name, {
            "pages": [page.title for page in row.pages], "unnamed": len(row.unnamed_pages),
            "unclear": [one.page.title for one in found.unclear if one.page not in row.pages],
            "is_partner": self._partner() == file}, {"delete": PeasAgents.delete}, version=self._file(file).version)

    def _check_only_here(self, row: Row) -> None:
        if is_on_agent_builder(self._root, row.file):
            raise Stop("on_agent_builder", f"「{row.name}」在 Agent Builder 也有，所以什麼都沒有刪。"
                                           "請先在「連線設定」第 1 步換回 Agent Builder，再刪除它。")

    def delete(self, plan: Plan, _given: dict) -> dict:
        """The files first go to another folder, which can fail and does no harm. The chats cannot come back, so they go
        next. When one of these fails, each file goes back. Only then the files are really gone."""
        with self._no_reply(plan.file):
            row = self._row(plan.file)
            self._check_only_here(row)
            if self._file(plan.file).version != plan.seen["version"]:
                raise Stop("file_changed", CHANGED, plan=self.plan_delete(plan.file))
            moved: list[tuple[Path, Path]] = []
            agreed = peas_agreement.has(self._root, plan.file)
            try:
                self._put_away(plan.file, moved)
                peas_agreement.forget(self._root, plan.file)   # a new agent with this file name must ask again
                try:
                    self._delete_chats(plan.file)
                except InUse as elsewhere:   # another VCStage
                    raise Stop("chat_running", str(elsewhere))
                except (MitacError, OSError):
                    raise Stop("not_written", CHATS_STAY)
            except BaseException:
                if agreed:
                    with suppress(OSError):   # then it asks the student again
                        peas_agreement.give(self._root, plan.file)
                put_back(moved)
                raise
        for _path, away in moved:
            with suppress(OSError):   # no agent any more. The folder is not in git
                agent_list.with_file(away.unlink)
        return {**self._result(plan.file, row.name), "app_id": None}

    def _put_away(self, file: str, moved: list[tuple[Path, Path]]) -> None:
        """moved gets each file at once: when the next one fails, it must go back."""
        for path in (extra_path(self._root, file), agent_files.settings_path(self._root, file)):
            away = self._root / ".vcstage" / "deleted-agents" / path.name
            if path.exists():
                away.parent.mkdir(parents=True, exist_ok=True)
                agent_list.with_file(lambda: os.replace(path, away))
                moved.append((path, away))

    # --- what each plan and each result has

    def _new_plan(self, window: str, kind: str, file: str | None, name: str, show: dict, choices: dict,
                  **seen) -> Plan:
        do = {"peas_delete": "delete", "typed": "edit"}.get(window, window)
        place = agent_files.Place("", "", self._root)   # no platform and no account
        return Plan(window, {"file": file, "name": name, **show}, choices, do, kind, place, file, name, seen)

    @staticmethod
    def _result(file: str, name: str) -> dict:
        return {"ok": True, "file": file, "name": name, "agent_id": None, "app_id": file, "notes": []}


def put_back(moved: list[tuple[Path, Path]]) -> None:
    """A file that somebody wrote again in the meantime stays. Then, or when it does not work, the old one is still in away."""
    lost = []
    for path, away in moved:
        try:
            if not path.exists():
                agent_list.with_file(lambda: os.replace(away, path))
        except OSError:   # the other files still go back
            lost.append(path.name)
    if lost:
        raise Stop("not_written", f"沒有刪完，而且放不回 {'、'.join(lost)}。"
                                  "它在 .vcstage/deleted-agents/，請 Coding Agent 把它放回 agents/。")


PLANS: dict[str, Callable[[PeasAgents, str | None], Plan]] = {
    "agent": PeasAgents.plan_agent, "create": PeasAgents.plan_create, "edit": PeasAgents.plan_edit,
    "delete": PeasAgents.plan_delete}
