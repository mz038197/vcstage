"""準備好: an agent of the Space that cannot chat yet gets its App (docs/design/make-agent.md, sections 7.7 and 11.6).

The student agrees first: plan() only reads. The agent itself never changes, so there is no PUT. The members of a
group share one App. So VCStage uses one that is there, and when two members make one at the same moment, only the one
with the lower number stays. VCStage deletes only an App that this work made and that nobody used yet.
"""

from __future__ import annotations

from typing import Callable

from . import agent_files, space_agents
from .agent_steps import LOOK_AGAIN_SECONDS, NAME_FRONT, NO_ANSWER, Steps, platform_name, prepared_text
from .agent_work import Desk, Plan, Stop, stops
from .chat_partner import same_agent
from .mitac import AuthError, ForbiddenError, MitacError, NotFoundError, TooManyError
from .platform_errors import ATTACH, MAKE_APP

CANNOT = "平台不讓 VCStage 準備它。請到 Agent Builder 幫它準備好，再回來選它。"


def plan(desk: Desk, agents: dict, agent_id: int, name: str | None, connect: Callable[..., dict]) -> Plan:
    """name: the name in the pages that gets the agent at the end, with connect(desk, name, agent_id, app_id).
    None: the student only wants to chat with it. An agent of the 名單 gets the App there too."""
    client, space = desk.client, agents["space_id"]
    with stops(client, space):
        agent = read_agent(client, space, agent_id)
        app = space_agents.app_of(client, space, agent_id, known_apps(agents))
    if app is None and any(isinstance(record, dict) and (record["space_id"], record["agent_id"]) == (space, agent_id)
                           for record in agent_files.read_records(desk.root).values()):
        raise Stop("app_gone")
    for_chat = name is None
    if for_chat:
        entry = next((one for one in agents["agents"] if same_agent(one, {"agent_id": agent_id, "app_id": None})), None)
        if entry and entry not in agent_files.made_here(desk.root, agents).values():
            name = entry["name"]
    work = agent_files.find_prepare(desk.place, space, agent_id) or {}
    app_name = work.get("app_name") or platform_name(agent["name"][:NAME_FRONT])
    title = name or space_agents.names_of(agent)[0]

    def press(desk: Desk, plan: Plan, _given: dict) -> dict:
        return prepare(desk, plan, connect)
    return Plan("ready", {"name": title, "agent_id": agent_id, "app_name": app_name, "for_chat": for_chat,
                          "is_ready": app is not None}, {"ready": press},
                do="connect", kind="prepare", place=desk.place, name=title,
                seen={"space_id": space, "agent_id": agent_id, "agent_name": agent["name"], "app_name": app_name,
                      "is_ready": app is not None, "name": name})


def read_agent(client, space: int, agent_id: int) -> dict:
    try:
        return client.get_agent(space, agent_id, MAKE_APP)
    except NotFoundError as error:
        raise Stop("no_such_agent", "平台上找不到它，可能剛剛被刪掉了。請關掉視窗，再選一個。", error.details)
    except ForbiddenError as error:
        raise Stop("no_access", "你的帳號看不到它。請問組員，或換一個。", error.details)


def known_apps(agents: dict) -> set[int]:
    return {entry["app_id"] for entry in agents["agents"]}


def prepare(desk: Desk, plan: Plan, connect: Callable[..., dict]) -> dict:
    """The student agreed. in_space in the result: the agent is not in the 名單, and only the chat uses it."""
    seen, client, agents = plan.seen, desk.client, desk.list_in_space()
    space, agent_id = seen["space_id"], seen["agent_id"]
    if agents is None or agents["space_id"] != space:
        raise Stop("plan_old")
    with stops(client, space):
        if read_agent(client, space, agent_id)["name"] != seen["agent_name"]:   # another agent has the number now
            raise Stop("plan_old")
        work = agent_files.find_prepare(desk.place, space, agent_id) or {
            "kind": "prepare", "space_id": space, "agent_id": agent_id, "platform_name": seen["agent_name"],
            "app_name": seen["app_name"], "app_id": None}
        preparing = Preparing(desk, work, known_apps(agents))
        app_id = preparing.run(may_make=not seen["is_ready"])
    desk.keep_list(agents)   # the chat goes only to an agent of a project with a 名單
    if seen["name"]:
        result = connect(desk, seen["name"], agent_id)
    else:
        result = {"ok": True, "file": None, "name": plan.name, "space_id": space, "agent_id": agent_id, "app_id": app_id,
                  "notes": [], "in_space": True}
    agent_files.remove_prepare(desk.place, space, agent_id)   # last: until then a second press finds the App again
    return {**result, "notes": [*result["notes"], *preparing.notes]}


def attach(desk: Desk, record: dict, app: dict) -> None:
    """Connect the agent of the record to an App that is there and has no agent. There is no half-done work: a second
    press looks at the App first, and nobody deletes this App."""
    Preparing(desk, {**{key: record[key] for key in ("space_id", "agent_id", "platform_name")},
                     "app_id": app["id"], "app_name": app["name"]}, set())._attach()


def made_app(desk: Desk, work: dict) -> int | None:
    """The App that this half-done 準備好 or 修好它 made, or None. It only reads. Stop: nobody can tell."""
    number = work.get("app_id")
    return Preparing(desk, work, set())._find_app() if number is None and work.get("app_asked") else number


class Preparing(Steps):
    def __init__(self, desk: Desk, work: dict, known: set[int]):
        super().__init__(desk.place, desk.client, work, desk.sleep, prepared_text(work["platform_name"]))
        self._known = known   # the Apps of the 名單 come first
        self.notes: list[str] = []

    def _new_name(self) -> str:
        return platform_name(self._work["platform_name"][:NAME_FRONT])

    def run(self, may_make: bool) -> int:
        """The App of the agent. may_make False: the student saw that it has one, and did not agree to a new one."""
        there = self._app_there()
        if there is not None:
            return self._take(there)
        if not may_make:
            raise Stop("plan_old")
        if not self._client.agent_is_healthy(self._space, self._work["agent_id"], MAKE_APP):
            raise Stop("agent_unhealthy")
        self._make_app()
        there = self._app_there()   # a member of the group was faster
        if there is not None:
            return self._take(there)
        self._attach()
        return self._settle()

    def _app_there(self) -> int | None:
        app = space_agents.app_of(self._client, self._space, self._work["agent_id"], self._known)
        return app and app["id"]

    def _take(self, app_id: int) -> int:
        """Use the App that is there. The one that this work made, and that never got the agent, goes away."""
        try:
            mine = self._work.get("app_id") or (self._find_app() if self._work.get("app_asked") else None)
            if mine not in (None, app_id) and self._parent_of(mine) is None:
                self._delete(mine)
        except (Stop, NotFoundError):   # it is not the one of this work any more, or it is gone
            pass
        return app_id

    def _parent_of(self, app_id: int) -> int | None:
        return self._client.get_app(self._space, app_id, MAKE_APP).get("parent_agent_id")

    def _make_app(self) -> None:
        """Somebody can use the App of an interrupted work for another agent. Then it stays, and this work makes a new one."""
        number = self._work.get("app_id")
        try:
            is_taken = number is not None and self._parent_of(number) not in (None, self._work["agent_id"])
        except NotFoundError:
            is_taken = False
        if is_taken:
            self._save(app_id=None, app_name=self._new_name(), app_asked=False)
        super()._make_app()

    def _attach(self) -> None:
        if self._is_attached():   # it stops when another agent has the App
            return
        try:
            self._client.attach_agent(self._space, self._work["app_id"], self._work["agent_id"])
        except NO_ANSWER as error:
            self._look_twice(self._is_attached, error)
        except (AuthError, TooManyError):
            raise
        except MitacError as error:
            if error.status is not None and error.status < 500:
                raise Stop("cannot_prepare", CANNOT, error.details)
            raise

    def _settle(self) -> int:
        """Two members can make an App at the same moment. The one with the lower number stays."""
        mine = self._work["app_id"]
        for is_last in (False, True):
            older = [app for app in self._client.list_apps(self._space, step=ATTACH) if app["id"] < mine
                     and agent_files.same_text(app.get("description") or "", self._description)]
            parents = {app["id"]: space_agents.parent_of(self._client, self._space, app, self._work["agent_id"])
                       for app in older}
            ready = [app_id for app_id, parent in parents.items() if parent == self._work["agent_id"]]
            if ready:
                if not self._client.list_sessions(self._space, mine):   # nobody can have used it yet. Look anyway
                    self._delete(mine)
                return min(ready)
            if is_last or None not in parents.values():
                break
            self._sleep(LOOK_AGAIN_SECONDS)   # the other one is maybe a moment before its attach
        return mine

    def _delete(self, app_id: int) -> None:
        """It is the App that this work made. When it stays, the agent works anyway, and the student knows it."""
        try:
            self._client.delete_app(self._space, app_id)
        except AuthError:
            raise
        except NotFoundError:
            pass
        except MitacError:
            self.notes.append(f"Agent Builder 多了一個用不到的項目：{self._work['app_name']}。VCStage 拿不掉它。")
