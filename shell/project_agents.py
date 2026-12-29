"""The actions with the agents of this project: which one, one at a time, and what the window shows after F5
(docs/design/make-agent.md, sections 4.2 and 6.1).

    agent_work.py     what each action needs: Desk, Plan, Stop, the texts of the errors, the files at the end
    agent_make.py     建立 and 繼續
    agent_edit.py     修改, and 儲存
    agent_update.py   更新 the agent on the platform, and 再試一次
    agent_versions.py 看差別: the file and the platform are not the same
    agent_compare.py  the rules for that
    agent_names.py    改名, and what the student must read when another agent has the name
    agent_connect.py  接上工具
    agent_shared.py   the first change of an agent that somebody else made: 和組員用同一個 or 建立自己的
    agent_again.py    重新建立, when the platform does not have the agent any more
    agent_repair.py   修好它: the agent has no App any more. Also 接上: it is not in the 名單
    agent_app.py      which App the agent has now
    agent_delete.py   刪除, 繼續刪除 and 接回去. agent_delete_check.py: may VCStage delete this agent now
    agent_send.py     which of them the button of a row starts, from the state of the agent
    agent_first_tools.py  are the first tools connected? After that the platform holds the tools
    agent_tools.py    the rules for the tools of an agent. agent_tools_send.py sends them
    agent_link.py     接上: a name of a page gets an agent of the Space. Also 是同一個, and the rules of the command use
    agent_ready.py    準備好: an agent of the Space that cannot chat yet gets its App
    agent_details.py  the window of one agent. Its buttons open the windows of the others
    agent_save.py     儲存 in that window, for each agent of the Space. agent_ticks.py: the tools that the student ticks.
                      agent_model.py: the provider and the model
    agent_space.py    選 Space, 換 Space and 重新建立名單. They have no window
    agent_command.py  the commands of the Coding Agent. It stands on top of this module

A new action is a new file with a function that gives a Plan, and one line in PLANS (or in agent_send.WINDOWS).
The plan has the choices of the student, so nothing else changes here. This module knows nothing about HTTP entries
or .env.
"""

from __future__ import annotations

import secrets
import threading
import time
from dataclasses import replace
from pathlib import Path
from typing import Callable, ContextManager

from . import (agent_again, agent_delete, agent_details, agent_edit, agent_files, agent_link, agent_make, agent_send,
               agent_shared, agent_space, my_tools, project_agents_list)
from .agent_update import FirstChange, Missing
from .agent_work import CHOOSE_FIRST, Asked, Desk, Plan, Stop, stops
from .mitac import MitacClient
from .page_agents import Found

MAKE, EDIT = "＋ 建立 agent", "修改"   # the buttons of step 2 that are not "send" of a row
SEE_CHANGES = project_agents_list.BUTTONS["platform_changed"][0][0]
PLAN_SECONDS = 600   # a plan is good for 10 minutes, and only in memory
PLANS: dict[str, Callable[[Desk, str | None], Plan]] = {
    "create": agent_make.plan_create,
    "edit": agent_edit.plan,
    "send": agent_send.plan,
    "connect": agent_link.plan,
    "delete": agent_delete.plan,
    "agent": agent_details.plan,
}


def plan_of(desk: Desk, do: str, file: str | None) -> Plan:
    """The plan of this action, or of the window that must come before it."""
    try:
        try:
            plan = PLANS[do](desk, file)
        except FirstChange:
            plan = agent_shared.plan(desk, do, file)
    except Missing as stop:
        plan = agent_again.plan(desk, do, file, stop.code)
    return replace(plan, asked=desk.asked)


class ProjectAgents:
    """One work at a time. Each function can take minutes, so call it in a thread.

    client: gives the login of the student, or None.
    old_project: the Space and the App of .env, or None. The App can be None. They count only without an agent 名單.
    forget_old: takes them out of .env, because the project has a 名單 now.
    login_ended: gets the client whose login the platform does not accept any more.
    pages: which page asks which agent now.
    is_answering: is_answering(space, apps), does one of these Apps answer the chat, a page or a test now?"""

    def __init__(self, root: Path, client: Callable[[], MitacClient | None], old_project: Callable[[], tuple[int, int | None] | None],
                 login_ended: Callable[[MitacClient], None], sleep: Callable[[float], None] = time.sleep,
                 clock: Callable[[], float] = time.monotonic, pages: Callable[[], Found] = Found,
                 is_answering: Callable[[int, set[int]], bool] = lambda _space, _apps: False,
                 forget_old: Callable[[], None] = lambda: None,
                 images_of: Callable[[tuple[int, int, str]], list[str]] = lambda _key: []):
        self._images_of = images_of
        self._root, self._client, self._old_project = root, client, old_project
        self._login_ended, self._sleep, self._clock, self._pages = login_ended, sleep, clock, pages
        self._is_answering, self._forget_old = is_answering, forget_old
        self._lock = threading.Lock()   # held for the whole work
        self._running: dict | None = None
        self._last: dict | None = None
        self._plans: dict[str, tuple[float, Plan]] = {}
        self._unsettled: dict = {}   # Desk.unsettled. A plan ends after 10 minutes, and this does not
        self._plans_lock = threading.Lock()

    def work(self) -> dict:
        """The work that runs now, and the last result. The window reads it again after F5."""
        return {"running": self._running, "last": self._last}

    def plan(self, do: str, file: str | None = None, name: str | None = None, agent_id: int | None = None,
             want: str | None = None, without_old: bool = False, app_id: int | None = None) -> dict:
        """What the window shows before the student presses a button. It changes nothing. name, agent_id, want,
        without_old and app_id: Asked.
        plan_id: for answer(), 10 minutes long."""
        asked = Asked(name, agent_id, want, without_old, app_id)

        def look(desk: Desk) -> Plan:
            if do not in PLANS:
                raise Stop("wrong_choice")
            desk.client   # a window opens only with a login
            return plan_of(replace(desk, asked=asked), do, file)
        try:
            plan = self._run(look)
        except Stop as stop:
            pressed = {"create": MAKE, "edit": EDIT}.get(do)   # a plan changes nothing
            return self._with_next_step(stop.result(None), file, True, pressed)
        return self._shown(plan)

    def models(self, provider_id: int) -> dict:
        """The models of a provider that the student chose in the window of an agent. It changes nothing."""
        try:
            return {"ok": True, **self._run(lambda desk: agent_details.models(desk, provider_id))}
        except Stop as stop:
            return stop.result(None)

    def _shown(self, plan: Plan) -> dict:
        return {"ok": True, "do": plan.do, "plan_id": self._remember(plan), "window": plan.window, "kind": plan.kind,
                "my_tool": self._example_tool(), **plan.show}

    def _example_tool(self) -> str | None:
        """The Chinese name of the first tool of this project, for the text of 我的工具 in the form."""
        return next((tool.title for tool in my_tools.find_tools(self._root)
                     if not tool.broken and tool.title != tool.tool_name), None)

    def answer(self, plan_id: str, choice: str, given: dict) -> dict:
        """The button that the student pressed in the window of this plan. given: fields, space_id, agent_id and app_id.
        When the file or the platform changed since the plan, nothing is sent, and the result has the next "plan"."""
        plan = self._find(plan_id)
        if plan is None:
            return Stop("plan_old").result(None)
        if choice not in plan.choices:
            return Stop("wrong_choice").result(None)

        def press(desk: Desk) -> dict:
            if desk.has_login and desk.place != plan.place:
                raise Stop("plan_old")   # another login since then
            desk = replace(desk, planned=plan.place, asked=plan.asked)
            try:
                return plan.choices[choice](desk, plan, given)
            except Stop as stop:
                if stop.code in ("file_changed", "platform_moved", *CHOOSE_FIRST) and stop.plan is None:
                    stop.plan = plan_of(desk, plan.do, plan.file)   # the student sees what is there now
                if stop.plan:
                    stop.plan = replace(stop.plan, asked=plan.asked)
                raise
        return self.do(plan.do, press, plan.kind, plan.file, plan.name)

    def look(self, read: Callable[[Desk], dict]) -> dict:
        """What read(desk) gives, with the login of now. It must change nothing. A Stop goes out."""
        return self._run(read)

    def press_for_command(self, decide: Callable[[Desk], tuple[Plan, str, dict]]) -> dict:
        """A command of the Coding Agent: decide(desk) looks, and gives the plan, the choice and what answer() needs.
        When it raises a Stop, nothing changes. The press compares everything again, as after a press of the student."""
        if self._running:   # the files of a half-done work say nothing
            return Stop("busy").result(None)
        try:
            plan, choice, given = self._run(decide)
        except Stop as stop:
            return stop.result(None)
        return self.answer(self._remember(plan), choice, given)

    def do(self, do: str, action: Callable[[Desk], dict], kind: str, file: str | None = None, name: str = "") -> dict:
        """One work, from its start to its end. answer() uses it. A command has no plan, so it comes here."""
        if not self._lock.acquire(blocking=False):
            return Stop("busy").result(file)
        try:
            before = self._text_of(file)
            self._running = {"do": do, "file": file, "name": name}
            try:
                result = self._run(action)
            except Stop as stop:
                can_go_on = stop.code not in ("plan_old", "no_such_file")
                result = stop.result(self._running["file"] if can_go_on else None)
                if stop.plan:
                    result["plan"] = self._shown(stop.plan)
                now = self._running["file"]
                result = self._with_next_step(result, now, before == self._text_of(now))
            self._last = {**result, "do": do, "kind": kind}
            return {**result, "kind": kind}
        finally:
            self._running = None
            self._end()

    def _text_of(self, file: str | None) -> bytes | None:
        try:
            return agent_files.bytes_or_none(agent_files.settings_path(self._root, file)) if file else None
        except OSError:
            return None

    def _with_next_step(self, result: dict, file: str | None, unchanged: bool, pressed: str | None = None) -> dict:
        """Only the teacher can help with no_model. So the window also says if the Agent 設定 changed, and which button
        the student presses later: pressed, or the one that the row of the file has now."""
        if result["code"] != "no_model":
            return result

        def button(desk: Desk) -> str:
            rows = project_agents_list.from_files(desk.place, desk.agents())
            row = next((row for row in rows if row["file"] == file), None)
            if row is None:
                return MAKE
            # The files cannot show that the platform changed, so a row without a button for "send" is that one.
            return next((one["text"] for one in row["buttons"] if one["do"] == "send"), SEE_CHANGES)
        try:
            pressed = pressed or (self._run(button) if file else MAKE)
        except Stop:
            pressed = MAKE
        return {**result, "no_model": {**result["no_model"], "unchanged": unchanged, "button": pressed}}

    def _end(self) -> None:
        try:
            if (self._root / "agents.json").is_file():   # without this, a project that loses it later goes back to
                self._forget_old()                       # the old agent in silence
        finally:
            self._lock.release()

    def choose_space(self, space_id: int, confirmed: bool, without_old: bool, no_reply: ContextManager) -> None:
        """選 Space (agent_space.choose). It changes only the files of the project. A Stop says why it did not."""
        self._alone(lambda desk: agent_space.choose(replace(desk, asked=Asked(without_old=without_old)), space_id,
                                                    confirmed, no_reply))

    def rebuild(self, space_id: int) -> str | None:
        """重新建立名單 (agent_space.rebuild)."""
        return self._alone(lambda desk: agent_space.rebuild(desk, space_id))

    def _alone(self, action: Callable[[Desk], str | None]) -> str | None:
        """Not during a work: it adds its agent to the 名單 of the Space in which it started."""
        if not self._lock.acquire(blocking=False):
            raise Stop("busy")
        try:
            return self._run(action)
        finally:
            self._end()

    def _tell(self, **changes) -> None:
        self._running = {**self._running, **changes}

    def _run(self, action: Callable[[Desk], object]):
        """Run the action with the login of now. Each expected failure is a Stop."""
        client = self._client()
        try:
            with stops(client):
                return action(Desk(self._root, client, self._old_project, self._sleep, self._tell,
                                   pages=self._pages, is_answering=self._is_answering, unsettled=self._unsettled,
                                   images_of=self._images_of))
        except Stop as stop:
            if stop.code == "login_ended" and client is not None:
                self._login_ended(client)
            raise

    # --- the plans that a window can still answer

    def _remember(self, plan: Plan) -> str:
        plan_id, now = secrets.token_urlsafe(16), self._clock()
        with self._plans_lock:
            self._plans = {key: (end, one) for key, (end, one) in self._plans.items() if end > now}
            self._plans[plan_id] = now + PLAN_SECONDS, plan
        return plan_id

    def _find(self, plan_id: str) -> Plan | None:
        with self._plans_lock:
            end, plan = self._plans.get(plan_id, (0.0, None))
        return plan if plan is not None and end > self._clock() else None
