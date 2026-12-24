"""The agents of the Space: what the platform says about them, and the one list of step 2 with all of them (docs/adr/0013).

This module only reads the platform, and it knows nothing about HTTP entries or .env.

Memory keeps the answers of one login and one Space. KeptReads looks like the client and asks each question one
time, so the project and the Space share their answers. read_space() reads the Space, one_list() makes the rows, and
find_person() asks the platform again before the chat goes to one of them.
"""

from __future__ import annotations

import threading
import time
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import datetime

from . import agent_state, agents_order
from .agent_files import CONTROL
from .mitac import AuthError, ForbiddenError, MitacError, NotFoundError
from .my_tools_elsewhere import is_made_by_vcstage
from .project_agents_list import SPACE_CLOSED, Row, parent_of

KEEP_SECONDS = 60
AT_ONCE = 8         # calls to the platform at the same time
MOST_GROUPS = 20    # agents that are not llm. With more of them, nobody asks for their 子代理
NAME_CHARS, PURPOSE_CHARS = 40, 200

CANNOT_READ = "現在讀不到。"
ONLY_CHAT = "你的帳號只看得到可以聊天的 agent。"
NOT_ALL = "還有沒讀到的。"


# --- the answers of the platform


class KeptReads:
    """The client of one login, but each question goes to the platform one time, and at most AT_ONCE at a time."""

    KEPT = {"list_apps", "list_all_agents", "get_agent", "parent_agent", "list_sessions", "list_providers", "read_provider"}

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
    closed: bool = False   # the platform did answer: this account cannot use the Space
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
        """The answers to use now. again: 再試一次. opened: the student opened the screen, so old answers do not count.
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
        answer = Answer(read_space(client, space, with_parts=False))
    except AuthError:
        raise
    except MitacError as error:
        is_closed = isinstance(error, (ForbiddenError, NotFoundError))   # the whole Space
        answer = Answer(None if is_closed or before is None else before.space, True, is_closed, error.details)
    memory.remember(client, answer)
    return answer


def read_space(client, space: int, with_parts: bool = True) -> Space:
    """All agents of the Space, and which of them can chat. AuthError and other errors go out.
    with_parts: also which ones are a part of another agent. This needs one more question for each group."""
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
    return Space(agents, chat, parts_of(client, space, agents) if with_parts else set(), more=more)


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


def is_llm(whole: dict) -> bool:
    """Not an agent that consists of other agents. The platform can leave the type out."""
    return (whole.get("type") or "llm") == "llm"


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


def one_list(answer: Answer, listed: dict, work: list[dict], unhealthy: set[int] = frozenset()) -> dict:
    """The list of step 2: the rows of the project (listed["agents"]) and the other agents of the Space, in their order.

    listed: what project_agents_list says. work: the half-done work of this project. unhealthy: the agents for which the
    last health check said no. limits: why some agents are maybe not there. Without an answer no row has a light."""
    found, no_answer = answer.space, listed.get("no_answer", False) or answer.failed and not answer.closed
    rows, note = [*listed["agents"], *(others(found, listed["agents"], work) if found else [])], listed["note"]
    for row in rows:
        row["place"] = place_in(found, row)
        if no_answer:
            row["agent_state"] = None
        elif row["agent_state"] and row["place"] in unhealthy:
            row["agent_state"] = agent_state.FAILED
    if no_answer:
        note = CANNOT_READ + (f"這是 {found.at} 讀到的。" if answer.failed and found else "")
    elif answer.closed:
        note = SPACE_CLOSED
    return {**listed, "agents": agents_order.ordered(rows), "note": note, "no_answer": no_answer,
            "details": listed.get("details") or answer.details, "limits": limits_of(found) if found else []}


def limits_of(found: Space) -> list[str]:
    return [text for text, fits in ((ONLY_CHAT, found.limited), (NOT_ALL, found.more)) if fits]


def place_in(found: Space | None, row: dict) -> int | None:
    """row["place"], as the list of the Space knows it. A list that is not complete does not say that an agent is gone."""
    if found is None:
        return row["place"]
    if row["place"] is None and row["agent_id"] is None:   # an old 名單 knows only the App
        return agents_of_apps(found).get(row["app_id"])
    is_complete = not found.limited and not found.more
    return None if is_complete and row["place"] not in {agent["id"] for agent in found.agents} else row["place"]


def agents_of_apps(found: Space) -> dict[int, int | None]:
    """{App: its agent}, for the Apps that can chat."""
    return {app["id"]: app.get("parent_agent_id") for app in found.agents} if found.limited \
        else {app_id: agent_id for agent_id, app_id in found.chat.items() if app_id is not None}


def others(found: Space, used: list[dict], work: list[dict]) -> list[dict]:
    """A row for each agent of the Space that has none in used, the rows of the project."""
    used = [row for row in used if row["state"] != "other_agent" or row["file"] is None]   # that one is not ours
    work = [item for item in work if item.get("kind") != "prepare"]   # it is not a row of the project
    names = {item.get("platform_name") for item in work} - {None}
    taken = {item.get("agent_id") for item in work} | {row["agent_id"] for row in used}
    apps, rows = {row["app_id"] for row in used}, []
    for agent in found.agents:
        if found.limited:
            agent_id, app_id, can_chat = agent.get("parent_agent_id"), agent["id"], True
        else:
            agent_id, app_id, can_chat = agent["id"], found.chat.get(agent["id"]), agent["id"] in found.chat
        if agent["name"] in names or agent_id is not None and agent_id in taken or app_id is not None and app_id in apps:
            continue
        name, purpose = names_of(agent)
        row = Row(name, purpose, None, agent_id, app_id, states={"ready"} if can_chat else {"ready", "not_ready"},
                  reachable=True, answered=True, in_space=True)
        rows.append({**row.shown(), "can_chat": can_chat})   # also when nobody knows its App
    return rows


def choices(found: Space, used: list[dict], work: list[dict], name: str) -> list[dict]:
    """The agents that can get this name of a page, in the order of the list of step 2.

    used: the rows of the project. The agent that has the name now is not a choice."""
    apps, here = agents_of_apps(found), {agent["id"] for agent in found.agents}
    here, can_chat = (set(apps.values()), set(apps.values())) if found.limited else (here, set(found.chat))
    rows = []
    for row in one_list(Answer(found), {"agents": used, "note": None}, work)["agents"]:
        number = row["agent_id"] if row["agent_id"] is not None else row["place"]
        is_here = number in here if number is not None else row["app_id"] in apps
        if row["name"] == name and not row["in_space"] or row["state"] in ("half", "other_space") or not is_here:
            continue
        rows.append({"agent_id": number, "app_id": row["app_id"], "name": row["name"], "purpose": row["purpose"],
                     "can_chat": found.limited or number in can_chat})
    return rows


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
