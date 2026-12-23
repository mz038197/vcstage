"""儲存 in the window of an agent (VC-507, docs/adr/0013): change some settings of an agent, wherever somebody made it.

A setting is a Part. The student changes one or more of them, and save() sends all of them in one PUT:

    1. Read the agent again. When a Part changed since the window opened, send nothing: the student sees both versions.
    2. Send only the fields of the changed Parts, made from what the platform has now.
    3. Read it back. When something that nobody changed is missing, put the old settings back.
    4. Check the health. When the agent could chat before and cannot now, put the old settings back.

Only 3 and 4 can put something back, and they look at the platform again after it. No step asks who made the agent.
A new setting is a new Part in PARTS. The steps do not change.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

from . import agent_model, agent_ticks
from .agent_work import Desk, Plan, Stop, explain, stops
from .mitac import AuthError, ForbiddenError, MitacClient, MitacError, NetworkError, NotFoundError, TooManyError
from .platform_errors import UPDATE_AGENT

UNCHANGED = "什麼都沒有變。"
NO_RIGHT = f"你的帳號不能改這個 agent。{UNCHANGED}"
LOGIN_ENDED = f"登入過期了，{UNCHANGED}請再登入，再改一次。"
NOT_SAVED = "平台沒有回答。VCStage 看過了，沒有存進去。請再按一次。"
NOBODY_KNOWS = "登入過期了，所以不知道有沒有存進去。請再登入，再打開它看一次。"
SAVED_NOT_CHECKED = "存好了，但是登入過期了，所以沒有檢查它能不能聊天。請再登入。"
CANNOT_CHAT = "換了以後它不能聊天"   # why the old settings go back
STILL_UNHEALTHY = "存好了，但是它還是不能聊天。請到 Agent Builder 看一下。"
HEALTH_UNKNOWN = "存好了，但是平台沒有回答它能不能聊天。請和它說一句話試試看。"


@dataclass(frozen=True)
class Part:
    """One setting of an agent. agent: what the platform says about the whole agent."""
    fields: Callable[[dict], dict]          # fields(agent): the fields of the PUT, as the agent has them
    change: Callable[[dict, object], dict]  # change(agent, given): the same fields with the change of the student
    same: Callable[[dict, dict], bool]      # same(agent, other): does the window show the same for both?
    lost: Callable[[dict, dict, dict], list[str]]       # lost(before, wanted, after): what is gone, and nobody wanted that
    different: Callable[[dict, dict], list[str]]        # different(wanted, after): what the platform did not store
    check: Callable[[MitacClient, int, dict], None] = lambda _client, _space, _wanted: None     # a Stop: it cannot work
    saved: Callable[[Desk, int, int], None] = lambda _desk, _space, _agent: None    # the platform has it now


PARTS = {"tools": Part(agent_ticks.fields, agent_ticks.change, agent_ticks.same, agent_ticks.lost, agent_ticks.different,
                       saved=agent_ticks.saved),
         "model": Part(agent_model.fields, agent_model.change, agent_model.same, agent_model.lost, agent_model.different,
                       check=agent_model.check)}


def save(desk: Desk, plan: Plan, given: dict) -> dict:
    """given["changes"]: {name of a Part: its change}, only for what the student changed.
    plan.seen: space_id, app_id, agent (the whole one, as the window showed it) and healthy."""
    changes = given.get("changes")
    if not isinstance(changes, dict) or not changes or not changes.keys() <= PARTS.keys():
        raise Stop("wrong_choice")
    seen = plan.seen["agent"]
    work = Saving(desk.client, plan.seen["space_id"], seen["id"], {name: PARTS[name] for name in changes})
    wanted = work.changed(seen, changes)   # also: is the change one that VCStage understands?
    with stops(desk.client, work.space):
        now = work.read_first()
        is_there = all(part.same(wanted, now) for part in PARTS.values())   # an earlier press, with no answer
        if is_there:
            before, after, notes, could_chat = seen, now, [], plan.seen["healthy"]
        elif not all(part.same(seen, now) for part in PARTS.values()):
            raise Stop("platform_moved")
        else:
            before, wanted = now, work.changed(now, changes)
            work.check(wanted)
            could_chat = work.could_chat()
            after, notes = work.send(before, wanted)
        return work.finish(desk, plan, before, after, could_chat, notes)


@dataclass
class Saving:
    client: MitacClient
    space: int
    number: int
    parts: dict[str, Part]   # the ones that the student changed

    def fields(self, agent: dict) -> dict:
        return {key: value for part in self.parts.values() for key, value in part.fields(agent).items()}

    def changed(self, agent: dict, changes: dict) -> dict:
        """The whole agent with the changes of the student."""
        return agent | {key: value for name, part in self.parts.items() for key, value in part.change(agent, changes[name]).items()}

    def is_same(self, one: dict, other: dict) -> bool:
        return all(part.same(one, other) for part in self.parts.values())

    def lost(self, before: dict, wanted: dict, after: dict) -> list[str]:
        return [text for part in self.parts.values() for text in part.lost(before, wanted, after)]

    def missing(self, before: dict, after: dict) -> dict:
        """The other settings that the platform does not have any more."""
        return {key: value for key, value in before.items() if value and not after.get(key) and key not in self.fields(before)}

    # --- the platform

    def read_first(self) -> dict:
        try:
            now = self.client.get_agent(self.space, self.number, UPDATE_AGENT)
        except NotFoundError as error:
            raise Stop("no_such_agent", details=error.details)
        except (AuthError, ForbiddenError) as error:
            raise self.refused(error)
        if (now.get("type") or "llm") != "llm":
            raise Stop("platform_moved")
        return now

    def check(self, wanted: dict) -> None:
        try:
            for part in self.parts.values():
                part.check(self.client, self.space, wanted)
        except AuthError as error:
            raise self.refused(error)

    def send(self, before: dict, wanted: dict) -> tuple[dict, list[str]]:
        """The agent after the PUT, and what the student must know. A Stop when the save did not work."""
        problem = None
        try:
            self.client.update_agent(self.space, self.number, UPDATE_AGENT, **self.fields(wanted))
        except AuthError as error:
            raise self.refused(error)
        except MitacError as error:   # maybe the platform did it. Look before the student reads anything
            problem = error
        try:
            after = self.client.get_agent(self.space, self.number)
        except AuthError as error:
            raise Stop("login_ended", NOBODY_KNOWS, error.details)
        except MitacError as error:
            raise Stop("not_sure", details=error.details)
        missing = self.missing(before, after)
        lost = [*self.lost(before, wanted, after), *missing]
        if lost:
            self.put_back(before, f"平台少了它原來的設定（{'、'.join(lost)}）", missing)
        if self.is_same(before, after):
            raise self.refused(problem) if problem else Stop("not_applied")
        return after, [text for part in self.parts.values() for text in part.different(wanted, after)]

    def refused(self, error: MitacError) -> Stop:
        """Nothing changed, and why."""
        if isinstance(error, AuthError):
            return Stop("login_ended", LOGIN_ENDED, error.details)
        if isinstance(error, NetworkError):
            return Stop("network", NOT_SAVED, error.details)
        if isinstance(error, ForbiddenError):
            return Stop("no_right", NO_RIGHT, error.details)
        if isinstance(error, TooManyError):
            return Stop("too_many", f"{UNCHANGED}{error}", error.details)
        stop = explain(self.client, self.space, error)
        return Stop(stop.code, f"{UNCHANGED}{stop}", error.details)

    def is_healthy(self) -> bool | None:
        """None: the platform does not say it."""
        try:
            return self.client.agent_is_healthy(self.space, self.number, UPDATE_AGENT)
        except AuthError:
            raise
        except MitacError:
            return None

    def could_chat(self) -> bool:
        """Before the PUT. With no answer it counts as yes: then a bad health after the PUT puts the old settings back."""
        try:
            return self.is_healthy() is not False
        except AuthError as error:
            raise self.refused(error)

    def finish(self, desk: Desk, plan: Plan, before: dict, after: dict, could_chat: bool, notes: list[str]) -> dict:
        ended = None
        try:
            healthy = self.is_healthy()
        except AuthError as error:
            healthy, ended = None, error
        if healthy is False and could_chat and not self.is_same(before, after):
            self.put_back(before, CANNOT_CHAT, {})
        for part in self.parts.values():
            part.saved(desk, self.space, self.number)
        if ended:
            raise Stop("login_ended", SAVED_NOT_CHECKED, ended.details)
        if healthy is not True:
            notes = [*notes, HEALTH_UNKNOWN if healthy is None else STILL_UNHEALTHY]
        return {"ok": True, "file": plan.file, "name": plan.name, "space_id": self.space, "agent_id": self.number,
                "app_id": plan.seen["app_id"], "in_space": True, "notes": notes}

    def put_back(self, before: dict, why: str, more: dict) -> None:
        """Send the old settings, and look if they are there. It always ends the save: put_back, or stuck.
        more: other settings that went away."""
        try:
            self.client.update_agent(self.space, self.number, UPDATE_AGENT, **self.fields(before), **more)
        except MitacError:   # the next look says what the platform has
            pass
        left, details = [], None
        try:
            now = self.client.get_agent(self.space, self.number)
        except MitacError as error:
            details = error.details
        else:
            left = [*self.lost(before, before, now), *self.missing(before, now)]
            if not left and self.is_same(before, now):
                raise Stop("put_back", f"沒有換：{why}，所以放回原來的設定。")
        still = f"現在還少：{'、'.join(left)}。" if left else ""
        raise Stop("stuck", f"{why}，而且 VCStage 放不回原來的設定。{still}請到 Agent Builder 看一下。", details)
