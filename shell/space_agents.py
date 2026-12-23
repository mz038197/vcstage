"""Space 裡其他的: the agents of the Space that this project does not use (docs/design/make-agent.md, 11.2.2).

The student can only use them. This module only reads the platform, and it knows nothing about HTTP entries or .env.

Memory keeps the answers of one login and one Space. KeptReads looks like the client and asks each question one
time, so the two lists of step 2 share their answers. read_space() reads the Space, others() makes the rows, and
find_person() asks the platform again before the chat goes to one of them.
"""

from __future__ import annotations

import threading
import time
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import datetime

from . import agent_state
from .agent_files import CONTROL
from .mitac import AuthError, ForbiddenError, MitacError, NotFoundError
from .my_tools_elsewhere import is_made_by_vcstage
from .project_agents_list import parent_of

KEEP_SECONDS = 60
AT_ONCE = 8         # calls to the platform at the same time
MOST_GROUPS = 20    # agents that are not llm. With more of them, nobody asks for their 子代理
NAME_CHARS, PURPOSE_CHARS = 40, 200

CANNOT_READ = "現在讀不到。"
ONLY_CHAT = "你的帳號只看得到可以聊天的 agent。"
NOT_ALL = "還有沒讀到的。"
NOT_READY = "還沒準備好。按「和它聊」時，會先問你。"
PART = "是別的 agent 的一部分"
TEMPLATE = "範本"


# --- the answers of the platform


class KeptReads:
    """The client of one login, but each question goes to the platform one time, and at most AT_ONCE at a time."""

    KEPT = {"list_apps", "list_all_agents", "get_agent", "parent_agent", "list_sessions"}

    def __init__(self, client):
        self._client, self.since = client, time.monotonic()
        self._answers: dict[tuple, Future] = {}
        self._lock, self._slots = threading.Lock(), threading.BoundedSemaphore(AT_ONCE)

    def __getattr__(self, name: str):
        ask = getattr(self._client, name)
        if name not in self.KEPT:
            return ask

        def once(*args, **more):
            key = (name, args, tuple(sorted((key, value) for key, value in more.items() if key != "step")))
            with self._lock:
                answer, is_new = self._answers.get(key), key not in self._answers
                if is_new:
                    answer = self._answers[key] = Future()
            if is_new:
                try:
                    with self._slots:
                        answer.set_result(ask(*args, **more))
                except BaseException as error:
                    answer.set_exception(error)
            return answer.result()
        return once

    def forget_failures(self) -> None:
        """The next check asks again when the platform gave no clear answer. A 403 and a 404 are clear."""
        with self._lock:
            for key, answer in list(self._answers.items()):
                error = answer.exception() if answer.done() else None
                if error and not isinstance(error, (ForbiddenError, NotFoundError)):
                    del self._answers[key]


@dataclass
class Space:
    """What the platform said about one Space."""

    agents: list[dict]                       # the basic fields. When limited: the Apps
    chat: dict[int, int | None]              # the agents that can chat, and their App. None: nobody knows which App
    parts: set[int] = field(default_factory=set)   # the agents that are a part of another one
    limited: bool = False                    # this account cannot list the agents, only the Apps
    more: bool = False                       # the platform has more agents than it gave
    at: str = field(default_factory=lambda: datetime.now().strftime("%H:%M"))


@dataclass
class Answer:
    """What the last question about the Space gave. failed with a space: an older answer, that is still good to show."""

    space: Space | None
    failed: bool = False
    details: dict | None = None


class Memory:
    """The answers for one login and one Space. Another login or another Space drops them."""

    def __init__(self):
        self._lock = threading.Lock()
        self.forget()

    def forget(self) -> None:
        with self._lock:
            self._owner, self._work, self._reads, self._last = None, None, None, None

    def reads(self, client, space: int, work: object, opened: bool = False, again: bool = False) -> KeptReads:
        """The answers to use now. again: 重新讀取. opened: the student opened the screen, so old answers do not count.
        work: the last result of VCStage's own work. A new one can have changed the platform."""
        with self._lock:
            if self._owner is None or self._owner[0] is not client or self._owner[1] != space:
                self._owner, self._reads, self._last = (client, space), None, None
            is_old = self._reads is not None and opened and time.monotonic() - self._reads.since > KEEP_SECONDS
            if self._reads is None or again or is_old or work is not self._work:
                self._reads, self._work = KeptReads(client), work
            reads = self._reads
        reads.forget_failures()
        return reads

    def remember(self, reads: KeptReads, answer: Answer) -> None:
        with self._lock:
            if reads is self._reads:   # not after a new login, or a newer question
                self._last = answer

    def refresh(self, client, space: int, work: object) -> Space:
        """Ask the platform again for the command list, and keep the answers for step 2 too. An error goes out, and
        then the older answers stay."""
        reads = KeptReads(client)
        found = read_space(reads, space)
        with self._lock:
            self._owner, self._work, self._reads, self._last = (client, space), work, reads, Answer(found)
        return found

    def last_of(self, reads: KeptReads) -> Answer | None:
        with self._lock:
            return self._last if reads is self._reads else None

    def last(self, client, space: int | None) -> Answer | None:
        """The last answer for this login and this Space, or None. It never asks the platform."""
        with self._lock:
            is_same = client is not None and self._owner is not None and self._owner[0] is client \
                and self._owner[1] == space
            return self._last if is_same else None


def ask(memory: Memory, client: KeptReads, space: int) -> Answer:
    """Read the Space, and keep the answer. AuthError goes out."""
    before = memory.last_of(client)
    try:
        answer = Answer(read_space(client, space))
    except AuthError:
        raise
    except MitacError as error:
        is_closed = isinstance(error, (ForbiddenError, NotFoundError))   # the whole Space
        answer = Answer(None if is_closed or before is None else before.space, True, error.details)
    memory.remember(client, answer)
    return answer


def read_space(client, space: int) -> Space:
    """All agents of the Space, and which of them can chat. AuthError and other errors go out."""
    try:
        agents, more = client.list_all_agents(space)
    except ForbiddenError:
        return only_apps(client.list_apps(space))
    apps = client.list_apps(space)
    if apps and not any("parent_agent_id" in app for app in apps):   # maybe the list never says it
        chat = {agent["id"]: None for agent in client.list_all_agents(space, can_chat=True)[0]}
    else:   # of several Apps, the one with the lowest number
        chat = {app["parent_agent_id"]: app["id"] for app in sorted(apps, key=lambda app: app["id"], reverse=True)
                if app.get("parent_agent_id") is not None}
    return Space(agents, chat, parts_of(client, space, agents), more=more)


def only_apps(apps: list[dict]) -> Space:
    """This account cannot list the agents, so each App that can chat takes the place of its agent."""
    if any("parent_agent_id" in app for app in apps):
        apps = [app for app in apps if app.get("parent_agent_id") is not None]
    return Space(apps, {}, limited=True)


def parts_of(client, space: int, agents: list[dict]) -> set[int]:
    groups = [agent["id"] for agent in agents if agent.get("type") not in (None, "llm")]
    if not groups or len(groups) > MOST_GROUPS:
        return set()

    def parts(number: int) -> set[int]:
        try:
            whole = client.get_agent(space, number)
        except AuthError:
            raise
        except MitacError:   # then its parts have no mark
            return set()
        return set(parts_in(whole))

    with ThreadPoolExecutor(max_workers=AT_ONCE) as pool:
        return set().union(*pool.map(parts, groups))


def parts_in(whole: dict) -> list[int]:
    """The numbers of the agents in this whole agent of the platform, in their order, each one time."""
    tools = whole.get("tools")
    return list(dict.fromkeys(numbers_in(whole.get("sub_agent"))
                              + numbers_in(tools.get("agents") if isinstance(tools, dict) else None)))


def numbers_in(value) -> list[int]:
    """The numbers of the agents in this field: one or a list, each one a number or an object."""
    if isinstance(value, dict):   # an agent of the type custom has sub_agent_id
        value = next((value[key] for key in ("sub_agent_id", "agent_id", "id", "agents") if key in value), None)
    if isinstance(value, list):
        return [number for one in value for number in numbers_in(one)]
    return [value] if type(value) is int else []


# --- the rows


def shown(answer: Answer, used: list[dict], work: list[dict]) -> tuple[dict, list[dict]]:
    """The block 「Space 裡其他的」, {"agents", "notes", "failed", "details"}, and the rows that stay above it.

    used: the rows of 「這個專案在用」. work: the half-done work of this project."""
    found, notes = answer.space, []
    if answer.failed:
        notes.append(CANNOT_READ + (f"這是 {found.at} 讀到的。" if found else ""))
    rows, moved = others(found, used, work) if found else ([], [])
    if answer.failed:   # the rows are from an older answer
        rows = [{**row, "agent_state": None} for row in rows]
    if found:
        notes += [text for text, fits in ((ONLY_CHAT, found.limited), (NOT_ALL, found.more)) if fits]
    block = {"agents": rows, "notes": notes, "failed": answer.failed, "details": answer.details}
    return block, [row for row in used if row not in moved]


def others(found: Space, used: list[dict], work: list[dict]) -> tuple[list[dict], list[dict]]:
    """The rows, and the rows of used that moved here: connected agents that no page uses (section 10.2).

    First the moved ones, then who can chat, who cannot yet, the parts of other agents, and the 範本."""
    used = [row for row in used if row["state"] != "other_agent" or row["file"] is None]   # that one is not ours
    work = [item for item in work if item.get("kind") != "prepare"]   # that agent stays in its place
    names = {item.get("platform_name") for item in work} - {None}
    working = {item.get("agent_id") for item in work} - {None}
    rows, moved = [], []
    for agent in found.agents:
        if found.limited:
            agent_id, app_id, can_chat = agent.get("parent_agent_id"), agent["id"], True
        else:
            agent_id, app_id, can_chat = agent["id"], found.chat.get(agent["id"]), agent["id"] in found.chat
        same = [row for row in used if agent_id is not None and row["agent_id"] == agent_id
                or app_id is not None and row["app_id"] == app_id]
        linked = same[0] if same and can_chat and all(may_move(row, agent, found.limited) for row in same) else None
        if agent["name"] in names or agent_id in working or same and not linked:
            continue
        moved += same
        name, purpose = names_of(agent)
        if linked:
            name, purpose = linked["name"], linked["purpose"] or purpose
        is_part, is_template = agent_id in found.parts, agent.get("template") is True
        notes = [f"接上過，名字是「{'」、「'.join(row['name'] for row in same)}」", *linked["notes"]] if linked else []
        notes += [text for text, fits in ((PART, is_part), (TEMPLATE, is_template),
                                          (NOT_READY, not can_chat)) if fits]
        row = {"agent_id": agent_id, "app_id": app_id, "name": name, "purpose": purpose, "notes": notes,
               "can_chat": can_chat, "must_prepare": not can_chat,
               "use_text": use_text(name, agent_id),
               "linked": linked["name"] if linked else None,
               "agent_state": agent_state.of("ready" if can_chat else "not_ready")}
        group = 0 if linked else 4 if is_template else 3 if is_part else 1 if can_chat else 2
        rows.append((group, row))
    return [row for _group, row in sorted(rows, key=lambda pair: pair[0])], moved


def choices(found: Space, used: list[dict], work: list[dict], name: str) -> dict[str, list[dict]]:
    """The agents that can get this name of a page: {"project": [...], "others": [...]}, in the order of step 2.

    used: the rows of 「這個專案在用」. The agent that has the name now is not a choice."""
    others_rows, moved = others(found, used, work)
    agent_of = {app["id"]: app.get("parent_agent_id") for app in found.agents} if found.limited \
        else {app_id: agent_id for agent_id, app_id in found.chat.items()}
    here = set(agent_of.values()) if found.limited else {agent["id"] for agent in found.agents}
    project = []
    for row in used:
        number = row["agent_id"] if row["agent_id"] is not None else agent_of.get(row["app_id"])   # an old 名單
        is_here = number in here if number is not None else row["app_id"] in agent_of
        if row in moved or row["state"] in ("half", "other_space") or not is_here:
            continue
        project.append({"agent_id": number, "app_id": row["app_id"], "name": row["name"], "purpose": row["purpose"],
                        "can_chat": found.limited or number in found.chat})
    fields = ("agent_id", "app_id", "name", "purpose", "can_chat")
    return {"project": [row for row in project if row["name"] != name],
            "others": [{key: row[key] for key in fields} for row in others_rows if row["linked"] != name]}


def may_move(row: dict, agent: dict, limited: bool) -> bool:
    """A connected agent that no page uses, and that has no problem. The 名單 keeps it. A problem stays in sight above."""
    is_same = limited or row["platform_name"] in (None, agent["name"])
    return row["file"] is None and row["listed"] and not row["used"] and row["state"] == "ready" and is_same


def use_text(name: str, agent_id: int | None) -> str:
    """讓網頁用它: what the student gives to the Coding Agent."""
    number = "" if agent_id is None else f"（編號 {agent_id}）"
    return f"請讓我的網頁用 Space 裡的「{name}」{number}。先問我要放在哪一頁。"


def names_of(agent: dict) -> tuple[str, str]:
    """The name and the 用途 that the student sees. Other people wrote them, so they are one short line."""
    name, purpose = str(agent["name"]), str(agent.get("description") or "")
    if is_made_by_vcstage(agent):
        name, _colon, purpose = purpose.partition("：")
    return one_line(name, NAME_CHARS), one_line(purpose, PURPOSE_CHARS)


def one_line(text: str, most: int) -> str:
    text = " ".join(CONTROL.sub(" ", text).split())
    return text if len(text) <= most else text[:most - 1] + "…"


# --- 和它聊


def app_of(client, space: int, agent_id: int, first: set[int] = frozenset()) -> dict | None:
    """The App of this agent, or None. Of several ones: one of first, and then the one with the lowest number."""
    apps = sorted(client.list_apps(space, agent_id=agent_id), key=lambda app: (app["id"] not in first, app["id"]))
    return next((app for app in apps if parent_of(client, space, app, agent_id) == agent_id), None)


def find_person(client, space: int, agent_id: int | None, app_id: int | None) -> dict | None:
    """{name, agent_id, app_id} of an agent of the Space, or None when it cannot chat now. It asks the platform again.

    agent_id None: this account cannot list the agents, so only the App is known. Errors go out."""
    if agent_id is None:
        app = next((app for app in client.list_apps(space) if app["id"] == app_id), None)
        agent_id = app and app.get("parent_agent_id")
    else:
        app = app_of(client, space, agent_id)
    if app is None:
        return None
    source = app
    if agent_id is not None:
        try:
            source = client.get_agent(space, agent_id)
        except ForbiddenError:   # it can chat, but this account cannot read it
            pass
        except NotFoundError:
            return None
    return {"name": names_of(source)[0], "agent_id": agent_id, "app_id": app["id"]}
