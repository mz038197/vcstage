"""Send the tools of an agent to the platform, read them back, and undo it when it breaks something
(docs/design/make-agent.md, section 6.4). Only for the first tools: of a new agent, or later while they still wait.

A problem with the tools is a note, because the agent can still chat. Only what nobody knows is a Stop.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable

from . import agent_first_tools
from .agent_files import ALL_TOOLS
from .agent_tools import (HEALTH_UNKNOWN, MY_TOOL_NAMES, NEEDS_CONFIRMATION, STILL_UNHEALTHY, TOOLS_NOT_STORED,
                          TOOLS_PUT_BACK, TOOLS_TAKEN_OUT, TOOLS_UNCLEAR, TOOLS_UNREACHABLE, Found, Merged, entry_of,
                          find_tools, lost_tools, merge, names_in, needs_confirmation, without)
from .agent_work import Stop
from .mitac import AuthError, MitacClient, MitacError
from .platform_errors import ADD_TOOLS


def check_tools(client: MitacClient, space_id: int, choice: str, used: int | None = None) -> Found:
    """find_tools() for a student who chooses now. vans-mcp 全部 is a list of names, so without the list nothing may
    be sent: a Stop with need_auth or tools_unreachable."""
    found = find_tools(client, space_id, choice, used)
    if choice == ALL_TOOLS and found.code:
        raise Stop(found.code, details=found.details)
    return found


@dataclass
class Sent:
    """fields: what the 建立記錄 says about the tools."""
    fields: dict
    notes: list[str] = field(default_factory=list)
    details: dict | None = None   # why the tools are not there, from the platform


class Sending:
    """One try to connect the tools.

    work: the half-done work, and save(**changes) writes it. Before a PUT it gets
        tools_before, was_healthy                     the agent from before, to undo the PUT
        mcp_id, tool_names, made_mcp_entry            what VCStage has in the agent after it
        tools_choice, tools_wanted                    what this PUT is for
        tools_refused                                 the agent cannot chat with it
    record: the 建立記錄 of an agent that has one. It says what VCStage added before this work."""

    def __init__(self, client: MitacClient, space_id: int, agent_id: int, work: dict, save: Callable[..., None],
                 record: dict | None = None):
        self._client, self._space, self._agent = client, space_id, agent_id
        self._work, self._save, self._record = work, save, record or {}
        self._notes: list[str] = []
        self._details: dict | None = None

    def run(self, now: dict, choice: str, found: Found, was_healthy: bool | None = None) -> Sent:
        """now: the tools of the agent. was_healthy: None when nobody looked yet."""
        work = self._work
        same_choice = "tools_before" in work and work.get("tools_choice", choice) == choice
        if work.get("tools_refused"):   # an earlier try broke the agent
            now = self._take_out(now, only_ours=True)
            if same_choice:
                return self._end(now, work["mcp_id"], waiting=True)
            self._save(tools_refused=False)
            self._notes.clear()
        elif same_choice:
            wanted = tuple(work.get("tools_wanted", MY_TOOL_NAMES))
            if has_all(now, work["mcp_id"], wanted):   # look at them, also when the tool list cannot be read now
                found = Found(work["mcp_id"], wanted)
        if found.mcp_id is None:
            self._notes.append(found.reason)
            self._details = found.details
            return self._end(now, self._record.get("mcp_id"), waiting=True)
        mcp_id = found.mcp_id
        merged = merge(now, mcp_id, found.names, self._ours(mcp_id), self._made_entry(mcp_id))
        if merged is None:   # a person connected vans-mcp on the platform, so nothing waits
            self._notes.append(TOOLS_UNCLEAR)
            return self._end({}, None, waiting=False, how=agent_first_tools.UNCLEAR)
        if merged.tools != now:
            now = self._change(now, merged, choice, found, was_healthy)
            if not has_all(now, mcp_id, found.names):
                return self._end(now, mcp_id, waiting=True)
        return self._check_health(now, mcp_id)

    def _change(self, now: dict, merged: Merged, choice: str, found: Found, was_healthy: bool | None) -> dict:
        """Send the merged tools. It gives the tools that the platform has then."""
        mcp_id, ours, before = found.mcp_id, self._ours(found.mcp_id), now
        if "tools_before" in self._work and self._work["mcp_id"] == mcp_id:   # an earlier try did not come to its end
            before = without(now, mcp_id, self._new_names())
            was_healthy = self._work.get("was_healthy", True)
        elif was_healthy is None:
            was_healthy = self._is_healthy() is not False   # with no answer, put back what was there
        self._save(mcp_id=mcp_id, tool_names=list(dict.fromkeys([*ours, *merged.added])), tools_before=before,
                   made_mcp_entry=merged.made_entry, was_healthy=was_healthy, tools_choice=choice,
                   tools_wanted=list(found.names))
        problem = self._put(merged.tools)
        after = self._read()
        removed = [name for name in ours if name not in found.names]
        stays = without(now, mcp_id, removed)   # what no PUT may lose
        lost = lost_tools(stays, after)
        if lost:
            self._put(now)
            after = self._read()
            still = lost_tools(stays, after)
            self._notes.append(f"接上工具時，平台少了它原來的工具：{'、'.join(lost)}。" + (
                f"現在還少：{'、'.join(still)}。請到 Agent Builder 加回去。" if still else "VCStage 已經放回去了。"))
        left = [name for name in removed if name in names_in(after, mcp_id)]
        is_wrong = True
        if not has_all(after, mcp_id, found.names):
            self._notes.append(TOOLS_UNREACHABLE if problem else TOOLS_NOT_STORED)
        elif left:
            self._notes.append(f"平台沒有拿掉這些工具：{'、'.join(left)}。請到 Agent Builder 拿掉。")
        else:
            is_wrong = False
        self._details = problem.details if problem and is_wrong else None
        return after

    def _check_health(self, now: dict, mcp_id: int) -> Sent:
        healthy = self._is_healthy()
        if healthy is None:
            self._notes.append(HEALTH_UNKNOWN)
        elif not healthy and "tools_before" in self._work and self._work.get("was_healthy", True):
            self._save(tools_refused=True)
            return self._end(self._take_out(now), mcp_id, waiting=True)
        elif not healthy:
            self._notes.append(STILL_UNHEALTHY)
        if needs_confirmation(now, mcp_id):
            self._notes.append(NEEDS_CONFIRMATION)
        return self._end(now, mcp_id, waiting=False)

    def _take_out(self, now: dict, only_ours: bool = False) -> dict:
        """Put back the tools from before, because the agent cannot chat with the new ones.

        only_ours: some time went by. When the student took the new ones out already, change nothing."""
        before, mcp_id, new = self._work["tools_before"], self._work["mcp_id"], self._new_names()
        if not only_ours or has_any(now, mcp_id, new):
            self._put(before)
            now = self._read()
            if has_any(now, mcp_id, new):
                raise Stop("tools_stuck")
            lost = lost_tools(before, now)
            if lost:
                self._notes.append(f"放回原來的工具以後，平台還少了：{'、'.join(lost)}。請到 Agent Builder 加回去。")
        self._notes.append(TOOLS_PUT_BACK if self._record.get("mcp_id") == mcp_id else TOOLS_TAKEN_OUT)
        return now

    # --- what is of VCStage

    def _new_names(self) -> list[str]:
        """What the last PUT of this work added."""
        old = names_in(self._work["tools_before"], self._work["mcp_id"])
        return [name for name in self._work["tool_names"] if name not in old]

    def _ours(self, mcp_id: int | None) -> list[str]:
        """The names that VCStage added to this server of the agent, and not the student."""
        return list(dict.fromkeys(name for source in self._sources(mcp_id) for name in source["tool_names"]))

    def _made_entry(self, mcp_id: int | None) -> bool:
        return any(source.get("made_mcp_entry") for source in self._sources(mcp_id))

    def _sources(self, mcp_id: int | None) -> list[dict]:
        """The work counts only after its PUT: before that, its names are only a plan."""
        sources = [self._record, *([self._work] if "tools_before" in self._work else [])]
        return [source for source in sources if mcp_id is not None and source.get("mcp_id") == mcp_id]

    def _end(self, now: dict, mcp_id: int | None, waiting: bool, how: str = agent_first_tools.CONNECTED) -> Sent:
        """The 建立記錄 says what the platform really has."""
        names = [name for name in self._ours(mcp_id) if name in names_in(now, mcp_id)]
        is_there = entry_of(now, mcp_id) is not None and (bool(names) or not waiting)
        return Sent({"mcp_id": mcp_id if is_there else None, "tool_names": names,
                     "made_mcp_entry": is_there and self._made_entry(mcp_id), "tools_waiting": waiting,
                     "first_tools": agent_first_tools.WAITING if waiting else how},
                    self._notes, self._details)

    # --- the platform

    def _is_healthy(self) -> bool | None:
        """None: the platform does not say it."""
        try:
            return self._client.agent_is_healthy(self._space, self._agent)
        except AuthError:
            raise
        except MitacError:
            return None

    def _read(self) -> dict:
        try:
            return self._client.get_agent(self._space, self._agent, step=ADD_TOOLS).get("tools") or {}
        except AuthError:
            raise
        except MitacError as error:
            raise Stop("not_sure", details=error.details)

    def _put(self, tools: dict) -> MitacError | None:
        """Send all the tools. It gives the error: the caller reads the agent to see what the platform did."""
        try:   # mcps is always there: a PUT with no list could change nothing
            self._client.update_agent(self._space, self._agent, ADD_TOOLS, tools={"mcps": [], **tools})
        except AuthError:
            raise
        except MitacError as error:
            return error
        return None


def has_all(tools: dict, mcp_id: int, names) -> bool:
    return set(names) <= set(names_in(tools, mcp_id))


def has_any(tools: dict, mcp_id: int, names) -> bool:
    return bool(set(names) & set(names_in(tools, mcp_id)))
