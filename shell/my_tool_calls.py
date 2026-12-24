"""Which calls of 我的工具 the student stopped with 停止 (docs/adr/0005 and 0006, VC-410).

VCStage sees one call at two places. The reply of the platform says that the agent makes a call, and then VansPod
asks /check for it. The platform gives VansPod no id, so only the tool and the values connect the two.
A call with a wrong id, or that looks the same as a stopped one, is refused and not run by accident.
Each refusal without an id uses up one entry, and each entry has an end, so no call is blocked for ever.
"""

from __future__ import annotations

import secrets
import threading
import time
from dataclasses import dataclass
from typing import Callable

from . import my_tools

KEEP_SECONDS = 300.0   # vans-mcp-server waits this long for one call. After that, VansPod cannot run it any more
EVENT_DELAY = 2.0      # the /check of a call can arrive a little before VCStage reads its platform event
ARRIVAL_SECONDS = 5.0  # after its platform event, the /check of a call normally arrives in this time

STOPPED_MESSAGE = ("使用者在 VCStage 按了「停止」，所以這次沒有執行工具，資料沒有改。不要自己再試一次。"
                   "使用者還要做的時候，請他再說一次。")
EXPIRED_MESSAGE = "這次呼叫已經過期，所以沒有執行工具，資料沒有改。不要自己再試一次。使用者還要做的時候，請他再說一次。"

WAITING, STARTED, STOPPED, OVER = "waiting", "started", "stopped", "over"


@dataclass
class PlatformCall:
    """One tool call without a result, from the events of a reply."""

    tool: str
    tool_name: str | None   # from the args of use_my_tool, when an event had it
    args: dict | None       # None when no event had them
    seen: float             # time.monotonic() of its first event


@dataclass
class Wanted:
    """The 我的工具 call that a PlatformCall makes. None: the platform did not say it, so it can be each one."""

    tool_name: str | None
    values: dict | None
    since: float   # time.monotonic() of the platform event

    @property
    def known(self) -> int:
        """How much the platform said: more is a more exact match."""
        return (self.tool_name is not None) + (self.values is not None)

    def fits(self, tool_name, values) -> bool:
        return self.tool_name in (None, tool_name) and (self.values is None or filled(self.values) == filled(values))


@dataclass
class OnItsWay:
    """A stopped call whose /check can still come."""

    wanted: Wanted
    until: float


@dataclass
class Check:
    """One /check of VansPod, and what happened to its call after it."""

    id: str
    tool_name: object
    values: object
    at: float
    state: str
    ended: float | None = None   # when the run ended, or when /check said no


class MyToolCalls:
    """The calls that come through the tool port. The Coding Agent and a 試用 do not come here."""

    def __init__(self, now: Callable[[], float] = time.monotonic):
        self._now = now
        self._lock = threading.Lock()
        self._checks: list[Check] = []           # the oldest first
        self._not_arrived: list[OnItsWay] = []

    def check(self, tool_name, values, answer: dict) -> dict:
        """The answer for this /check. A good one gets a call_id, which VansPod gives back to is_stopped() and use()."""
        with self._lock:
            self._forget_old()
            if self._take_not_arrived(tool_name, values):
                names = {key: answer[key] for key in ("tool_name", "title") if key in answer}
                return {**stopped_refusal(), **names}
            now = self._now()
            check = Check(secrets.token_urlsafe(12), tool_name, values, now, WAITING) if answer["ok"] \
                else Check("", tool_name, values, now, OVER, ended=now)
            self._checks.append(check)
        return {**answer, "call_id": check.id} if answer["ok"] else answer

    def is_stopped(self, call_id) -> bool:
        """Also True for a call that VCStage does not know any more, because use() refuses it."""
        with self._lock:
            self._forget_old()
            check = self._find(call_id)
            return check is None or check.state == STOPPED

    def use(self, call_id, tool_name, values, run: Callable[[], dict]) -> dict:
        """Run the call, or refuse it. After the start of the run, 停止 does not end it.
        call_id is None for a VansPod that does not know it."""
        with self._lock:
            self._forget_old()
            check, refusal = self._start(tool_name, values) if call_id is None else self._start_by_id(call_id)
        if refusal is not None:
            return refusal
        try:
            return run()
        finally:
            if check is not None:
                with self._lock:
                    check.state, check.ended = OVER, self._now()

    def stop(self, calls: list[PlatformCall]) -> None:
        """The student stopped the reply that made these calls. All waiting calls that look the same are stopped."""
        with self._lock:
            self._forget_old()
            counted: list[Check] = []
            for wanted in filter(None, map(wanted_of, calls)):
                same = [check for check in self._checks if wanted.fits(check.tool_name, check.values)]
                for check in same:
                    if check.state == WAITING:
                        check.state = STOPPED
                arrived = next((check for check in same if check.at >= wanted.since - EVENT_DELAY
                                and (check.ended is None or check.ended >= wanted.since)
                                and not any(check is other for other in counted)), None)
                if arrived is None:
                    self._not_arrived.append(OnItsWay(wanted, self._now() + KEEP_SECONDS))
                else:   # but this can be the same call of another chat, and then the stopped one is still on its way
                    counted.append(arrived)
                    self._not_arrived.append(OnItsWay(wanted, wanted.since + ARRIVAL_SECONDS))

    def _start_by_id(self, call_id) -> tuple[Check | None, dict | None]:
        """(the check that starts, None), or (None, the refusal)."""
        check = self._find(call_id)
        if check is None or check.state in (STARTED, OVER):
            return None, my_tools.refuse("expired", EXPIRED_MESSAGE)
        if check.state == STOPPED:
            return None, stopped_refusal()
        check.state = STARTED
        return check, None

    def _start(self, tool_name, values) -> tuple[Check | None, dict | None]:
        """The same for a call with no call_id. It can also start with no check: (None, None)."""
        same = [check for check in self._checks
                if check.tool_name == tool_name and filled(check.values) == filled(values)]
        stopped = next((check for check in same if check.state == STOPPED), None)
        if stopped is not None:   # VansPod shows the oldest question first, so this is most likely the stopped call
            stopped.state, stopped.ended = OVER, self._now()
            return None, stopped_refusal()
        if self._take_not_arrived(tool_name, values):
            return None, stopped_refusal()
        waiting = next((check for check in same if check.state == WAITING), None)
        if waiting is not None:
            waiting.state = STARTED
        return waiting, None

    def _take_not_arrived(self, tool_name, values) -> bool:
        found = [item for item in self._not_arrived if item.wanted.fits(tool_name, values)]
        if found:   # an exact one first, and then the one that would block a later call for the longest time
            self._not_arrived.remove(max(found, key=lambda item: (item.wanted.known, item.until)))
        return bool(found)

    def _find(self, call_id) -> Check | None:
        return next((check for check in self._checks if check.id == call_id), None)

    def _forget_old(self) -> None:
        now = self._now()
        self._checks = [check for check in self._checks if check.at > now - KEEP_SECONDS]
        self._not_arrived = [item for item in self._not_arrived if item.until > now]


def stopped_refusal() -> dict:
    return my_tools.refuse("stopped", STOPPED_MESSAGE)


def wanted_of(call: PlatformCall) -> Wanted | None:
    """None when the call is for another tool. Without args, nobody knows the values."""
    if call.tool == "use_my_tool":
        return Wanted(call.tool_name, None if call.args is None else as_object(call.args.get("values")), call.seen)
    if call.tool.startswith(my_tools.DIRECT_PREFIX):
        return Wanted(call.tool.removeprefix(my_tools.DIRECT_PREFIX), call.args, call.seen)
    return None


def as_object(values):
    """No values are the same as {}, as in my_tools.check()."""
    return {} if values is None else values


def filled(values):
    """The values that count: my_tools.check() reads a blank one as a missing one."""
    values = as_object(values)
    return {name: value for name, value in values.items() if not my_tools.is_blank(value)} \
        if isinstance(values, dict) else values
