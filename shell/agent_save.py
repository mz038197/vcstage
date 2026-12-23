"""儲存 in the window of an agent (VC-507, docs/adr/0013): change some settings of an agent, wherever somebody made it.

A setting is a Part. The student changes one or more of them, and save() sends all of them in one PUT:

    1. Read the agent again. When a Part changed since the window opened, send nothing: the student sees both versions.
    2. Send only the fields of the changed Parts, made from what the platform has now.
    3. Read it back. When something that nobody changed is missing, put the old settings back.
    4. Check the health. When the agent could chat before and cannot now, put the old settings back.

Only 3 and 4 can put something back, and they look at the platform again after it. No step asks who made the agent.
When nobody knows how a PUT ended, VCStage remembers it for this agent (Sent, in desk.unsettled), also for a new window and
after another login. The next save first ends that one: with 3 and 4, and with no conflict, because nobody else changed the
agent. When the platform has something that is not from that PUT, somebody else did: then VCStage undoes nothing, and the
save says what is not there any more.
A new setting is a new Part in PARTS. The steps do not change.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from typing import Callable

from . import agent_model, agent_ticks
from .agent_work import Desk, Plan, Stop, explain, stops
from .mitac import AuthError, ForbiddenError, MitacClient, MitacError, NetworkError, NotFoundError, TooManyError
from .platform_errors import READ_BACK, UPDATE_AGENT
from .space_agents import is_llm

UNCHANGED = "什麼都沒有變。"
NO_RIGHT = f"你的帳號不能改這個 agent。{UNCHANGED}"
LOGIN_ENDED = f"登入過期了，{UNCHANGED}請再登入，再改一次。"
NOT_SAVED = "平台沒有回答。VCStage 看過了，沒有存進去。請再按一次。"
NOBODY_KNOWS = "登入過期了，所以不知道有沒有存進去。請再登入，再打開它看一次。"
NOT_BACK_LOGIN = "登入過期了，所以還沒有放回原來的設定。請再登入，再按一次「儲存」。"
BACK_UNKNOWN_LOGIN = "登入過期了，所以不知道有沒有放回原來的設定。請再登入，再按一次「儲存」。"
NOT_BACK_NO_RIGHT = "你的帳號不能改這個 agent，所以 VCStage 放不回原來的設定。"
SAVED_NOT_CHECKED = "存好了，但是登入過期了，所以沒有檢查它能不能聊天。請再登入。"
CANNOT_CHAT = "換了以後它不能聊天"   # why the old settings go back
STILL_UNHEALTHY = "存好了，但是它還是不能聊天。請在這個視窗再換別的試試看。還是不行時，請到 Agent Builder 看一下。"
PUT_BACK_UNKNOWN = "VCStage 送出了原來的設定，但是{}，所以不知道有沒有放回去"
NOT_THERE_NOW = "平台上現在沒有：{}。原來有，也不是你在這裡拿掉的。還要用的話，請再加回去。"
# The settings of an agent that can go away, as the student knows them. Each other one is OTHER.
WORDS = {"name": "名字", "description": "用途", "instruction": "個性", "tools": "工具", "provider_id": "模型", "model_name": "模型",
         "sub_agent": "裡面的 agent"}
HEALTH_UNKNOWN = "存好了，但是平台沒有回答它能不能聊天。請和它說一句話試試看。"


@dataclass(frozen=True)
class Part:
    """One setting of an agent. agent: what the platform says about the whole agent."""
    fields: Callable[[dict], dict]          # fields(agent): the fields of the PUT, as the agent has them
    change: Callable[[dict, object], dict]  # change(agent, given): the same fields with the change of the student
    same: Callable[[dict, dict], bool]      # same(agent, other): does the window show the same for both?
    # lost(before, wanted, after): what is gone, and nobody wanted that. {name on the platform: what the student reads}
    lost: Callable[[dict, dict, dict], dict[str, str]]
    different: Callable[[dict, dict], list[str]]        # different(wanted, after): what the platform did not store
    # is_from(before, wanted, now): is all that is there now from one of the two? Something can be missing.
    is_from: Callable[[dict, dict, dict], bool]
    check: Callable[[MitacClient, int, dict], None] = lambda _client, _space, _wanted: None     # a Stop: it cannot work
    saved: Callable[[Desk, int, int], None] = lambda _desk, _space, _agent: None    # the platform has it now


PARTS = {"tools": Part(agent_ticks.fields, agent_ticks.change, agent_ticks.same, agent_ticks.lost, agent_ticks.different,
                       agent_ticks.is_from, saved=agent_ticks.saved),
         "model": Part(agent_model.fields, agent_model.change, agent_model.same, agent_model.lost, agent_model.different,
                       agent_model.is_from, check=agent_model.check)}


@dataclass(frozen=True)
class Sent:
    """A PUT, until VCStage knows how it ended."""
    before: dict
    wanted: dict
    could_chat: bool
    parts: dict[str, Part]
    older: Sent | None        # one of before it, when somebody else also changed the agent. VCStage only says what is gone
    gone: frozenset[str]      # what was gone before this PUT, because of older (the names of Part.lost)

    def is_from_it(self, now: dict) -> bool:
        """Nobody else changed it. Only something of before or wanted can be missing."""
        return all(part.is_from(self.before, self.wanted, now) for part in PARTS.values())


def is_same_in_window(one: dict, other: dict) -> bool:
    return all(part.same(one, other) for part in PARTS.values())


def unknown_save(desk: Desk, space: int, agent: dict) -> str | None:
    """For the window: is there a save whose end nobody knows? "ours": the agent is as that save left it. "others":
    somebody else changed it too."""
    sent = desk.unsettled.get((desk.place, space, agent["id"]))
    return sent and ("ours" if sent.is_from_it(agent) else "others")


def save(desk: Desk, plan: Plan, given: dict) -> dict:
    """given["changes"]: {name of a Part: its change}, only for what the student changed.
    plan.seen: space_id, app_id, agent (the whole one, as the window showed it) and healthy."""
    changes = given.get("changes")
    if not isinstance(changes, dict) or not changes or not changes.keys() <= PARTS.keys():
        raise Stop("wrong_choice")
    seen, space = plan.seen["agent"], plan.seen["space_id"]
    work = Saving(desk.client, space, seen["id"], {name: PARTS[name] for name in changes}, desk.unsettled, (desk.place, space, seen["id"]))
    wanted = work.changed(seen, changes)   # also: is the change one that VCStage understands?
    with stops(desk.client, work.space):
        now = work.read_first()
        sent, is_older_window = work.sent, False
        if sent and sent.is_from_it(now):
            work.older, work.gone = sent.older, sent.gone
            is_older_window = is_same_in_window(seen, sent.before)
            if is_older_window:   # its changes count from before that PUT, and they can take back a part of it
                work.parts = {**sent.parts, **work.parts}
                wanted = now | work.fields(work.changed(sent.before, changes))
            first = replace(work, parts=sent.parts)
            first.look_for_lost(sent.before, wanted if is_older_window else sent.wanted, now)
            if not first.is_same(sent.before, now):   # the platform stored it, or a part of it
                if is_same_in_window(wanted, sent.wanted):   # the same save once more
                    return first.finish(desk, plan, sent.before, now, sent.could_chat, first.different(sent.wanted, now))
                first.check_health(sent.before, sent.could_chat)
                first.tell_saved(desk)
            work.forget()
        elif sent:
            work.older = sent
            work.gone = frozenset(work.lost_with_older(now))
        if is_same_in_window(wanted, now):   # somebody did the same, so VCStage has nothing to put back
            before, after, notes, could_chat = now, now, [], True
        elif not is_older_window and not is_same_in_window(seen, now):   # also a setting that the student did not change
            raise Stop("platform_moved")
        else:
            before = now
            if not is_older_window:
                wanted = work.changed(now, changes)
            work.check(wanted)
            could_chat = work.could_chat()
            after, notes = work.send(before, wanted, could_chat)
        return work.finish(desk, plan, before, after, could_chat, notes)


@dataclass
class Saving:
    client: MitacClient
    space: int
    number: int
    parts: dict[str, Part]   # the ones that the student changed
    unsettled: dict          # desk.unsettled
    key: tuple               # of this agent there
    older: Sent | None = None   # the same two as in Sent
    gone: frozenset[str] = frozenset()

    @property
    def sent(self) -> Sent | None:
        return self.unsettled.get(self.key)

    def forget(self) -> None:
        """VCStage knows how the last PUT ended."""
        self.unsettled.pop(self.key, None)
        if self.older:
            self.unsettled[self.key] = self.older

    def fields(self, agent: dict) -> dict:
        return {key: value for part in self.parts.values() for key, value in part.fields(agent).items()}

    def changed(self, agent: dict, changes: dict) -> dict:
        """The whole agent with the changes of the student."""
        return agent | {key: value for name, part in self.parts.items()
                        for key, value in (part.change(agent, changes[name]) if name in changes else part.fields(agent)).items()}

    def is_same(self, one: dict, other: dict) -> bool:
        return all(part.same(one, other) for part in self.parts.values())

    def lost(self, before: dict, wanted: dict, after: dict) -> dict[str, str]:
        """All that is gone and must stay: {name on the platform: what the student reads}."""
        found = {name: text for part in self.parts.values() for name, text in part.lost(before, wanted, after).items()}
        return found | {name: WORDS.get(name, agent_ticks.OTHER) for name in self.missing(before, after)}

    def missing(self, before: dict, after: dict) -> dict:
        """The other settings that the platform does not have any more."""
        return {key: value for key, value in before.items() if value and not after.get(key) and key not in self.fields(before)}

    def different(self, wanted: dict, after: dict) -> list[str]:
        return [text for part in self.parts.values() for text in part.different(wanted, after)]

    def lost_with_older(self, now: dict) -> dict[str, str]:
        """What went away with the older PUTs, or since then."""
        gone, one = {}, self.older
        while one:
            gone |= replace(self, parts=one.parts).lost(one.before, one.wanted, now)
            one = one.older
        return gone

    def not_there_now(self, after: dict) -> list[str]:
        """Somebody else changed the agent too, so VCStage only says it. Not what the student took away with this save."""
        gone = {name: text for name, text in self.lost_with_older(after).items() if name in self.gone}
        return [NOT_THERE_NOW.format(texts_of(gone))] if gone else []

    # --- the platform

    def read_first(self) -> dict:
        try:
            now = self.client.get_agent(self.space, self.number, UPDATE_AGENT)
        except NotFoundError as error:
            raise Stop("no_such_agent", details=error.details)
        except (AuthError, ForbiddenError) as error:
            raise self.refused(error)
        if not is_llm(now):
            raise Stop("platform_moved")
        return now

    def check(self, wanted: dict) -> None:
        try:
            for part in self.parts.values():
                part.check(self.client, self.space, wanted)
        except AuthError as error:
            raise self.refused(error)

    def send(self, before: dict, wanted: dict, could_chat: bool) -> tuple[dict, list[str]]:
        """The agent after the PUT, and what the student must know. A Stop when the save did not work."""
        problem = None
        self.unsettled[self.key] = Sent(before, wanted, could_chat, self.parts, self.older, self.gone)
        try:
            self.client.update_agent(self.space, self.number, UPDATE_AGENT, **self.fields(wanted))
        except AuthError as error:
            self.forget()
            raise self.refused(error)
        except MitacError as error:   # maybe the platform did it. Look before the student reads anything
            problem = error
        try:
            after = self.client.get_agent(self.space, self.number)
        except AuthError as error:
            raise Stop("login_ended", NOBODY_KNOWS, error.details)
        except MitacError as error:
            raise Stop("not_sure", details=error.details)
        return self.look_at(before, wanted, after, problem)

    def look_at(self, before: dict, wanted: dict, after: dict, problem: MitacError | None = None) -> tuple[dict, list[str]]:
        """The same, when the platform said what it has after the PUT. problem: the error of the PUT."""
        self.look_for_lost(before, wanted, after)
        if self.is_same(before, after):
            self.forget()
            raise self.refused(problem) if problem else Stop("not_applied")
        return after, self.different(wanted, after)

    def look_for_lost(self, before: dict, wanted: dict, after: dict) -> None:
        lost = self.lost(before, wanted, after)
        if lost:
            self.put_back(before, f"平台少了它原來的設定（{texts_of(lost)}）", self.missing(before, after), lost)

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

    def check_health(self, before: dict, could_chat: bool) -> None:
        """Of an earlier PUT, before the next one."""
        if not self.could_chat() and could_chat:
            self.put_back(before, CANNOT_CHAT)

    def tell_saved(self, desk: Desk) -> None:
        for part in self.parts.values():
            part.saved(desk, self.space, self.number)

    def finish(self, desk: Desk, plan: Plan, before: dict, after: dict, could_chat: bool, notes: list[str]) -> dict:
        ended = None
        try:
            healthy = self.is_healthy()
        except AuthError as error:
            healthy, ended = None, error
        if healthy is False and could_chat and not self.is_same(before, after):
            self.put_back(before, CANNOT_CHAT)
        self.tell_saved(desk)
        gone = self.not_there_now(after)
        if ended:
            raise Stop("login_ended", "".join([SAVED_NOT_CHECKED, *gone]), ended.details)
        notes = [*notes, *gone]
        self.unsettled.pop(self.key, None)
        if healthy is not True:
            notes = [*notes, HEALTH_UNKNOWN if healthy is None else STILL_UNHEALTHY]
        return {"ok": True, "file": plan.file, "name": plan.name, "space_id": self.space, "agent_id": self.number,
                "app_id": plan.seen["app_id"], "in_space": True, "notes": notes}

    def put_back(self, before: dict, why: str, more: dict | None = None, lost: dict[str, str] | None = None) -> None:
        """Send the old settings, and look if they are there. It always ends the save: put_back, stuck or login_ended.
        Without a login, and when nobody can read the agent, the next save goes on with it.
        more: other settings that went away. lost: all that went away, for the 詳細內容."""
        problem = None
        try:
            self.client.update_agent(self.space, self.number, UPDATE_AGENT, **self.fields(before), **(more or {}))
        except MitacError as error:   # the next look says what the platform has
            problem = error
        try:
            now, unread = self.client.get_agent(self.space, self.number), None
        except MitacError as error:
            now, unread = None, error
        left = self.lost(before, before, now) if now else {}
        if now and not left and self.is_same(before, now):
            self.forget()
            raise Stop("put_back", f"沒有換：{why}，所以放回原來的設定。", with_names(None, lost))
        details = with_names((problem or unread).details if problem or unread else None, left or lost)
        if isinstance(problem, AuthError):
            raise Stop("login_ended", f"{why}。{NOT_BACK_LOGIN}", details)
        if isinstance(unread, AuthError):
            raise Stop("login_ended", f"{why}。{BACK_UNKNOWN_LOGIN}", details)
        still = f"現在還少：{texts_of(left)}。" if left else ""
        if isinstance(problem, ForbiddenError):
            self.forget()
            raise Stop("stuck", f"{why}。{NOT_BACK_NO_RIGHT}{still}請到 Agent Builder 看一下。", details)
        if unread:
            cause = "你的帳號不能讀這個 agent" if isinstance(unread, ForbiddenError) else "現在讀不到這個 agent"
            raise Stop("stuck", f"{why}。{PUT_BACK_UNKNOWN.format(cause)}。請到 Agent Builder 看一下。", details)
        self.forget()
        raise Stop("stuck", f"{why}，而且 VCStage 放不回原來的設定。{still}請到 Agent Builder 看一下。", details)


def texts_of(lost: dict[str, str]) -> str:
    return "、".join(dict.fromkeys(lost.values()))


def with_names(details: dict | None, lost: dict[str, str] | None) -> dict | None:
    """The 詳細內容 with the names of the lost settings on the platform. Only the names: a value can be private."""
    if not lost:
        return details
    return {**(details or {"step": READ_BACK, "status": 200, "error_type": None, "platform_says": ""}), "missing": "、".join(lost)}
