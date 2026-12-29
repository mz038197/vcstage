"""儲存 in the window of an agent (VC-507, docs/adr/0013): change some settings of an agent, wherever somebody made it.

A setting is a Part. The student changes one or more of them, and save() sends all of them in one PUT:

    1. Read the agent again. When a Part changed since the window opened, send nothing: the student sees both versions.
    2. Send only the fields of the changed Parts, made from what the platform has now.
    3. Read it back. When something that nobody changed is missing, put the old settings back.
    4. Check the health. When the agent could chat before and cannot now, put the old settings back.

Only 3 and 4 can put something back, and they look at the platform again after it. No step asks who made the agent.
VCStage remembers a PUT (Sent, in desk.unsettled) in three cases: nobody knows if it arrived, VCStage did not see the old
settings back after it, or the login ended before the health check. It keeps one for each agent and account.
The next press of the same window ends it first, with 3 and 4 (Saving.settle). Each other window undoes nothing.
It says which old settings are missing or different now (note_of_unknown_save), when it opens or before it saves. Then its save is a usual one.
A new setting is a new Part in PARTS. The steps do not change.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Callable

from . import agent_model, agent_ticks
from .agent_work import Desk, Plan, Stop, explain, stops
from .mitac import AuthError, ForbiddenError, MitacClient, MitacError, NetworkError, NotFoundError, TooManyError
from .platform_errors import READ_BACK, UPDATE_AGENT
from .space_agents import is_llm

UNCHANGED = "什麼都沒有變。"
ONLY_EARLIER = "這次改的沒有存進去，上次存好的設定還在。"   # instead of UNCHANGED, when an earlier change of this window is on the platform
EARLIER_UNKNOWN = "這次改的沒有存進去，上次儲存的結果還不知道。"   # the same, when the earlier PUT of this window is still in desk.unsettled
NO_RIGHT = "你的帳號不能改這個 agent。{}"
LOGIN_ENDED = "登入過期了，{}請再登入，再改一次。"
NOT_SAVED = "平台沒有回答。VCStage 看過了，{}請再按一次。"
NOT_APPLIED = f"平台說收到了，但是{ONLY_EARLIER}請等一下再按一次。"
NOBODY_KNOWS = "登入過期了，所以不知道有沒有存進去。請再登入，再打開這個 agent 看一次。"
NOT_BACK_LOGIN = "登入過期了，所以還沒有放回原來的設定。請再登入，再打開這個 agent 看一次。"
BACK_UNKNOWN_LOGIN = "登入過期了，所以不知道有沒有放回原來的設定。請再登入，再打開這個 agent 看一次。"
NOT_BACK_NO_RIGHT = "你的帳號不能改這個 agent，所以 VCStage 放不回原來的設定。"
SAVED_NOT_CHECKED = "存好了，但是登入過期了，所以沒有檢查它能不能聊天。請再登入。"
CANNOT_CHAT = "換了以後它不能聊天"   # why the old settings go back
STILL_UNHEALTHY = "存好了，但是它還是不能聊天。請在這個視窗再換別的試試看。還是不行時，請到 Agent Builder 看一下。"
PUT_BACK_UNKNOWN = "VCStage 送出了原來的設定，但是{}，所以不知道有沒有放回去"
# What another window says about a save whose end nobody knows.
END_UNKNOWN = "上次儲存的時候，VCStage 沒有看到結果。"
NOT_BACK = "上次儲存的時候，{}。VCStage 沒有看到原來的設定放回去，現在的也和原來的不一樣。"
OLD_ONES = "原來的是：{}。請在這裡換回來，再儲存。"
CHOOSE_AGAIN = "這些原來有，現在沒有：{}。要用的話，請在這裡再選一次，再儲存。"
NO_NAMES = "{}原來沒有寫用哪些工具，這裡不能換回來。請到 Agent Builder 看一下。"
ADD_THERE = "這些原來有，現在沒有：{}。要用的話，請到 Agent Builder 加回去。"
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
    # lost(before, wanted, after, groups): what is gone, and nobody wanted that. {name on the platform: what the student reads}
    # groups, here and below: groups_of() the window, for the name of an MCP
    lost: Callable[[dict, dict, dict, list[dict]], dict[str, str]]
    different: Callable[[dict, dict, list[dict]], list[str]]   # different(wanted, after, groups): what the platform did not store
    # is_from(before, wanted, now): is all that is there now from one of the two? A tool can be missing.
    is_from: Callable[[dict, dict, dict], bool]
    in_window: Callable[[dict, list[dict]], set[str]]   # in_window(agent, groups): the names in lost() that the student can choose again here
    old: Callable[[dict, dict, list[dict]], list[str]]  # old(before, now, groups): what was different before, in words
    check: Callable[[MitacClient, int, dict], None] = lambda _client, _space, _wanted: None     # a Stop: it cannot work
    saved: Callable[[Desk, int, int], None] = lambda _desk, _space, _agent: None    # the platform has it now


PARTS = {"tools": Part(agent_ticks.fields, agent_ticks.change, agent_ticks.same, agent_ticks.lost, agent_ticks.different,
                       agent_ticks.is_from, agent_ticks.in_window, agent_ticks.old, saved=agent_ticks.saved),
         "model": Part(agent_model.fields, agent_model.change, agent_model.same, agent_model.lost, agent_model.different,
                       agent_model.is_from, agent_model.in_window, agent_model.old, check=agent_model.check)}


@dataclass(frozen=True)
class Sent:
    """A PUT that did not come to a known good end: nobody knows if it arrived, VCStage did not see the old settings back
    after it (not_back), or the login ended before its health check."""
    plan: Plan        # of the window that sent it
    base: dict        # the agent from which the changes of this window count
    before: dict
    wanted: dict
    could_chat: bool
    parts: dict[str, Part]
    has_earlier: bool       # is an earlier change of this window in before?
    not_back: str = ""      # why the old settings should go back, when VCStage did not see them there
    unchecked: Sent | None = None   # the first earlier PUT of this window that is in before, when nobody said if the agent can chat with it

    def is_from_it(self, now: dict) -> bool:
        """Has the platform only values of before and wanted? Else somebody else changed the agent."""
        return all(part.is_from(self.before, self.wanted, now) for part in PARTS.values())


@dataclass(frozen=True)
class Known:
    """What a window knows after its earlier PUT ended, in plan.seen["known"]. Its next press starts here."""
    base: dict      # as in Sent
    agent: dict     # what the platform had then
    parts: dict[str, Part]
    has_earlier: bool   # is a change of this window in agent?
    unchecked: Sent | None = None   # as in Sent

    def is_still(self, now: dict) -> bool:
        """Has the platform the same tools and model, also the ones that the window does not show?"""
        old, new = ([part.fields(agent) for part in PARTS.values()] for agent in (self.agent, now))
        return agent_ticks.covers(old, new) and agent_ticks.covers(new, old)


def key_of(desk: Desk, space: int, number: int) -> tuple:
    """Of an agent in desk.unsettled. Another account has its own entry."""
    return desk.place, space, number


def is_same_in_window(one: dict, other: dict) -> bool:
    return all(part.same(one, other) for part in PARTS.values())


def groups_of(plan: Plan) -> list[dict]:
    """The MCP groups that the window shows (agent_ticks.groups)."""
    return (plan.show["agent"].get("tools") or {}).get("groups") or []


def note_of_unknown_save(desk: Desk, space: int, now: dict) -> str | None:
    """What a window says about the save in desk.unsettled, when it opens and before it saves. None: there is nothing to say.
    It does not say who took something away, because nobody knows that. After a put-back that VCStage did not see, it also says
    what is different. When all the old settings are back then, it forgets the save."""
    sent = desk.unsettled.get(key_of(desk, space, now["id"]))
    if sent is None:
        return None
    kept = sent.before if sent.not_back else sent.wanted   # what the agent should have now
    groups = groups_of(sent.plan)
    gone = lost_of(sent.parts, sent.before, kept, now, groups)
    in_window = {name for part in PARTS.values() for name in part.in_window(sent.before, groups)}
    here = {name: text for name, text in gone.items() if name in in_window}
    there = {name: text for name, text in gone.items() if name not in here}
    old = [text for part in PARTS.values() for text in part.old(sent.before, now, groups)] if sent.not_back else []
    unsaid = agent_ticks.had_no_names(sent.before, now, groups) if sent.not_back else []
    if not gone and not old and not unsaid:
        if sent.not_back and is_same_in_window(sent.before, now):
            del desk.unsettled[key_of(desk, space, now["id"])]
        return None
    again = [OLD_ONES.format("，".join(old))] if old else [CHOOSE_AGAIN.format(texts_of(here))] if here else []
    return "".join([NOT_BACK.format(sent.not_back) if sent.not_back else END_UNKNOWN, *again,
                    *([NO_NAMES.format("、".join(unsaid))] if unsaid else []),
                    *([ADD_THERE.format(texts_of(there))] if there else [])])


def save(desk: Desk, plan: Plan, given: dict) -> dict:
    """given["changes"]: {name of a Part: its change}, only for what the student changed.
    plan.seen: space_id, app_id, agent (the whole one, as the window showed it) and healthy.
    save() adds known (Known), and is_open: a PUT of this window has an end that the window does not know."""
    changes = given.get("changes")
    if not isinstance(changes, dict) or not changes or not changes.keys() <= PARTS.keys():
        raise Stop("wrong_choice")
    seen = plan.seen["agent"]
    work = Saving(desk, plan, {name: PARTS[name] for name in changes})
    wanted = work.changed(seen, changes)   # also: is the change one that VCStage understands?
    with stops(desk.client, work.space):
        now = work.read_first()
        sent = desk.unsettled.get(work.key)
        if sent and sent.plan is plan:
            return work.save_again(sent, now, changes)
        note = note_of_unknown_save(desk, work.space, now)
        if note and note != plan.show["agent"].get("unknown_save"):   # the student did not read it yet
            raise Stop("platform_moved")
        if "known" in plan.seen:
            return work.save_from(plan.seen["known"], now, changes)
        if is_same_in_window(wanted, now):   # somebody else did the same, so VCStage has nothing to put back
            return work.finish(now, now, True, [])
        if not is_same_in_window(seen, now):   # also a setting that the student did not change
            raise Stop("platform_moved")
        return work.send(now, now, work.changed(now, changes))


@dataclass
class Saving:
    desk: Desk
    plan: Plan
    parts: dict[str, Part]      # the ones that the student changed
    open_put: Sent | None = None    # the PUT that VCStage works on now
    has_earlier: bool = False       # is an earlier change of this window on the platform?
    unchecked: Sent | None = None   # as in Sent

    def __post_init__(self) -> None:
        if "known" in self.plan.seen:
            self.has_earlier, self.unchecked = self.plan.seen["known"].has_earlier, self.plan.seen["known"].unchecked

    @property
    def unchanged(self) -> str:
        """What a press that saved nothing left on the platform."""
        return ONLY_EARLIER if self.has_earlier else UNCHANGED

    @property
    def client(self) -> MitacClient:
        return self.desk.client

    @property
    def space(self) -> int:
        return self.plan.seen["space_id"]

    @property
    def number(self) -> int:
        return self.plan.seen["agent"]["id"]

    @property
    def key(self) -> tuple:
        return key_of(self.desk, self.space, self.number)

    def remember(self, not_back: str = "") -> None:
        """The open PUT has no known good end (Sent). It takes the place of an older one. not_back: see Sent."""
        if self.open_put:
            self.desk.unsettled[self.key] = replace(self.open_put, not_back=not_back)
            self.plan.seen["is_open"] = True   # also when another save takes its place in unsettled

    def forget(self) -> None:
        self.desk.unsettled.pop(self.key, None)

    # --- the next press of a window whose last PUT has no known end

    def save_again(self, sent: Sent, now: dict, changes: dict) -> dict:
        """End the earlier PUT first. Then save what the student wants now, when that is something else."""
        if not sent.is_from_it(now):
            raise Stop("platform_moved")
        self.unchecked = sent.unchecked
        self.parts = {**sent.parts, **self.parts}   # the student can also take back a part of the earlier change
        wanted = self.changed(sent.base, changes)
        is_stored = self.settle(sent, now, wanted)
        self.has_earlier = sent.has_earlier or is_stored
        wanted = now | self.fields(wanted)   # what somebody changed outside of the window stays
        if is_stored and is_same_in_window(wanted, sent.wanted):   # the same press once more
            return self.finish(sent.before, now, sent.could_chat, self.different(wanted, now))
        if is_stored:
            self.end_well(sent)
        self.know(sent.base, now, self.has_earlier)
        return self.save_from(self.plan.seen["known"], now, changes)

    def know(self, base: dict, now: dict, has_earlier: bool) -> None:
        self.plan.seen["known"] = Known(base, now, self.parts, has_earlier, self.unchecked)

    def save_from(self, known: Known, now: dict, changes: dict) -> dict:
        """A press after the earlier PUT of this window ended."""
        self.open_put = None
        self.parts = {**known.parts, **self.parts}
        wanted = now | self.fields(self.changed(known.base, changes))
        if is_same_in_window(wanted, now):
            return self.finish(now, now, True, [])
        if not known.is_still(now):
            raise Stop("platform_moved")
        return self.send(known.base, now, wanted)

    def settle(self, sent: Sent, now: dict, wanted: dict) -> bool:
        """Did the earlier PUT arrive? Something that it lost goes back, and that ends this press too."""
        self.open_put = sent
        self.forget()
        self.look_for_lost(sent.before, wanted, now)
        return not all(part.same(sent.before, now) for part in sent.parts.values())

    def end_well(self, sent: Sent) -> None:
        """The health check of the earlier PUT, before another one."""
        healthy = self.health_before_put()
        if healthy is False and sent.could_chat:
            self.put_back_chat()
        if healthy is None and sent.could_chat:
            self.unchecked = sent.unchecked or sent
        else:
            self.unchecked = None
        self.tell_saved()

    # --- the settings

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
        return lost_of(self.parts, before, wanted, after, groups_of(self.plan))

    def missing(self, before: dict, after: dict) -> dict:
        """The other settings that the platform does not have any more."""
        return missing_of(self.parts, before, after)

    def different(self, wanted: dict, after: dict) -> list[str]:
        return [text for part in self.parts.values() for text in part.different(wanted, after, groups_of(self.plan))]

    # --- the platform

    def read_first(self) -> dict:
        try:
            now = self.client.get_agent(self.space, self.number, UPDATE_AGENT)
        except NotFoundError as error:
            raise Stop("no_such_agent", details=error.details)
        except (AuthError, ForbiddenError) as error:
            raise self.refused(error, EARLIER_UNKNOWN if self.plan.seen.get("is_open") else None)
        self.plan.seen["is_open"] = False   # what comes next looks at it. remember() sets it again
        if not is_llm(now):
            raise Stop("platform_moved")
        return now

    def check(self, wanted: dict) -> None:
        try:
            for part in self.parts.values():
                part.check(self.client, self.space, wanted)
        except AuthError as error:
            raise self.refused(error)
        except Stop as stop:
            raise Stop(stop.code, f"{stop}{self.unchanged}", stop.details)

    def send(self, base: dict, before: dict, wanted: dict) -> dict:
        """The PUT, and all that comes after it. base: see Sent. A Stop when the save did not work."""
        self.check(wanted)
        healthy, problem = self.health_before_put(), None
        could_chat = healthy is not False   # no answer counts as yes: then a bad health after the PUT puts the old settings back
        if self.unchecked and not could_chat:   # it is the earlier PUT that is bad
            self.open_put = self.unchecked
            self.put_back_chat()
        if healthy:
            self.unchecked = None
        try:
            self.client.update_agent(self.space, self.number, UPDATE_AGENT, **self.fields(wanted))
        except AuthError as error:
            raise self.refused(error)
        except MitacError as error:   # maybe the platform did it. Look before the student reads anything
            problem = error
        self.open_put = Sent(self.plan, base, before, wanted, could_chat, self.parts, self.has_earlier, unchecked=self.unchecked)
        try:
            after = self.client.get_agent(self.space, self.number)
        except AuthError as error:
            self.remember()
            raise Stop("login_ended", NOBODY_KNOWS, error.details)
        except MitacError as error:
            self.remember()
            raise Stop("not_sure", details=error.details)
        self.look_for_lost(before, wanted, after)
        if self.is_same(before, after):
            raise self.refused(problem) if problem else Stop("not_applied", NOT_APPLIED if self.has_earlier else None)
        return self.finish(before, after, could_chat, self.different(wanted, after))

    def look_for_lost(self, before: dict, wanted: dict, after: dict) -> None:
        lost = self.lost(before, wanted, after)
        if lost:
            more = {name: value for part in PARTS.values() if part.lost(before, wanted, after, groups_of(self.plan))
                    for name, value in part.fields(before).items()}
            self.put_back(before, f"平台少了它原來的設定（{texts_of(lost)}）", more | self.missing(before, after), lost)

    def refused(self, error: MitacError, left: str | None = None) -> Stop:
        """This press changed nothing, and why. left: what is on the platform now, in words."""
        left = left or self.unchanged
        if isinstance(error, AuthError):
            return Stop("login_ended", LOGIN_ENDED.format(left), error.details)
        if isinstance(error, NetworkError):
            return Stop("network", NOT_SAVED.format(ONLY_EARLIER if self.has_earlier else "沒有存進去。"), error.details)
        if isinstance(error, ForbiddenError):
            return Stop("no_right", NO_RIGHT.format(left), error.details)
        if isinstance(error, TooManyError):
            return Stop("too_many", f"{left}{error}", error.details)
        stop = explain(self.client, self.space, error)
        return Stop(stop.code, f"{left}{stop}", error.details)

    def is_healthy(self) -> bool | None:
        """None: the platform does not say it. When VCStage knew that it cannot chat with the open PUT, no answer changes nothing."""
        try:
            return self.client.agent_is_healthy(self.space, self.number, UPDATE_AGENT)
        except MitacError as error:
            if self.open_put and self.open_put.not_back == CANNOT_CHAT:
                return False
            if isinstance(error, AuthError):
                raise
            return None

    def health_before_put(self) -> bool | None:
        """As is_healthy()."""
        try:
            return self.is_healthy()
        except AuthError as error:
            self.remember()   # of an earlier PUT, whose health nobody knows now
            raise self.refused(error)

    def tell_saved(self) -> None:
        for part in self.parts.values():
            part.saved(self.desk, self.space, self.number)

    def finish(self, before: dict, after: dict, could_chat: bool, notes: list[str]) -> dict:
        ended = None
        try:
            healthy = self.is_healthy()
        except AuthError as error:
            healthy, ended = None, error
        if healthy is False and could_chat and not self.is_same(before, after):
            self.put_back_chat()
        self.tell_saved()
        if ended:
            self.remember()
            raise Stop("login_ended", SAVED_NOT_CHECKED, ended.details)
        self.forget()
        if healthy is not True:
            notes = [*notes, HEALTH_UNKNOWN if healthy is None else STILL_UNHEALTHY]
        return {"ok": True, "file": self.plan.file, "name": self.plan.name, "space_id": self.space, "agent_id": self.number,
                "app_id": self.plan.seen["app_id"], "in_space": True, "notes": notes}

    def put_back_chat(self) -> None:
        """The agent cannot chat with the open PUT. When nobody said if it could with an earlier one, that one goes back too."""
        first = self.open_put.unchecked
        if first:
            self.open_put = replace(self.open_put, before=first.before, has_earlier=first.has_earlier, unchecked=None)
        self.unchecked = None
        self.put_back(self.open_put.before, CANNOT_CHAT)

    def put_back(self, before: dict, why: str, more: dict | None = None, lost: dict[str, str] | None = None) -> None:
        """Send the old settings, and look if they are there. It always ends the save: put_back, stuck or login_ended.
        When VCStage does not see the old settings there, it remembers the PUT.
        more: other settings that went away. lost: all that went away, for the 詳細內容."""
        problem = None
        try:
            self.client.update_agent(self.space, self.number, UPDATE_AGENT, **{**(more or {}), **self.fields(before)})
        except MitacError as error:   # the next look says what the platform has
            problem = error
        try:
            now, unread = self.client.get_agent(self.space, self.number), None
        except MitacError as error:
            now, unread = None, error
        left = self.lost(before, before, now) if now else {}
        if now and not left and self.is_same(before, now):
            if self.open_put.base is not before or "known" in self.plan.seen:   # the window showed something older
                self.know(self.open_put.base, now, self.open_put.has_earlier)
            said = f"這次沒有換：{why}，所以放回上次存好的設定。" if self.open_put.has_earlier else f"沒有換：{why}，所以放回原來的設定。"
            raise Stop("put_back", said, with_names(None, lost))
        details = with_names((problem or unread).details if problem or unread else None, left or lost)
        self.remember(why)
        if isinstance(problem, AuthError):
            raise Stop("login_ended", f"{why}。{NOT_BACK_LOGIN}", details)
        if isinstance(unread, AuthError):
            raise Stop("login_ended", f"{why}。{BACK_UNKNOWN_LOGIN}", details)
        still = f"現在還少：{texts_of(left)}。" if left else ""
        if isinstance(problem, ForbiddenError):
            raise Stop("stuck", f"{why}。{NOT_BACK_NO_RIGHT}{still}請到 Agent Builder 看一下。", details)
        if unread:
            cause = "你的帳號不能讀這個 agent" if isinstance(unread, ForbiddenError) else "現在讀不到這個 agent"
            raise Stop("stuck", f"{why}。{PUT_BACK_UNKNOWN.format(cause)}。請到 Agent Builder 看一下。", details)
        raise Stop("stuck", f"{why}，而且 VCStage 放不回原來的設定。{still}請到 Agent Builder 看一下。", details)


def lost_of(parts: dict[str, Part], before: dict, wanted: dict, after: dict, groups: list[dict]) -> dict[str, str]:
    """parts: the ones of the save. A save of the model can lose tools too."""
    found = {name: text for part in PARTS.values() for name, text in part.lost(before, wanted, after, groups).items()}
    return found | {name: WORDS.get(name, agent_ticks.OTHER) for name in missing_of(parts, before, after)}


def missing_of(parts: dict[str, Part], before: dict, after: dict) -> dict:
    mine = {name for part in parts.values() for name in part.fields(before)}
    return {name: value for name, value in before.items() if value and not after.get(name) and name not in mine}


def texts_of(lost: dict[str, str]) -> str:
    return "、".join(dict.fromkeys(lost.values()))


def with_names(details: dict | None, lost: dict[str, str] | None) -> dict | None:
    """The 詳細內容 with the names of the lost settings on the platform. Only the names: a value can be private."""
    if not lost:
        return details
    return {**(details or {"step": READ_BACK, "status": 200, "error_type": None, "platform_says": ""}), "missing": "、".join(lost)}
