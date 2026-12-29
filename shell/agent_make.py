"""建立 an agent, and 繼續 after an interruption (docs/design/make-agent.md, sections 6.2, 6.4 and 6.5).

make() writes the Agent 設定 and half-done work (.vcstage/made-agents.json) before it asks the platform for anything.
The work has the name of the agent on the platform. So after an interruption, resume() finds what is already there
and does not make a second one. Nothing here changes or deletes an agent that this work did not make.
"""

from __future__ import annotations

from dataclasses import asdict
from typing import Callable

from . import agent_files, agent_first_tools, agent_link, agent_list, agent_names, chat_partner
from .agent_compare import is_sent
from .agent_files import ALL_TOOLS, Place, same_text
from .agent_steps import NO_ANSWER, Steps, is_refusal, made_names, platform_name
from .agent_tools import find_tools
from .agent_tools_send import Sending, check_tools
from .agent_update import Mine
from .agent_work import (Desk, Plan, Stop, cannot_match, check_file_name, default_model, explain, no_such_file,
                         settings_from, stops, success, with_chosen_tools, write_agent, write_tools)
from .mitac import AuthError, MitacError, NetworkError, NotFoundError
from .old_project import empty_list
from .platform_errors import ATTACH, MAKE_AGENT, MAKE_APP

MODEL_WRITTEN = "平台要寫明模型，所以寫了現在的預設。老師以後換模型時，它不會跟著換。"
ALL_TOOLS_WARNING = "它的工具現在是「vans-mcp 全部」。小心：日曆、寄信和傳 Discord 訊息，VansPod 都不會跳出來問你。"
FILE_CHANGED = "Agent 設定在中斷以後改過。平台上是改以前的內容，所以還要再更新一次。"


# --- the plans


def plan_create(desk: Desk, _file: str | None) -> Plan:
    """in_space: the agents of the Space, for a name that one of them has: 用那一個 or 再做一個. Without a 名單 nobody
    knows the Space yet, so 建立 asks."""
    def plan(space_id: int | None, spaces: list[dict]) -> Plan:
        in_space = agent_names.in_space(desk, space_id) if space_id is not None else []
        return Plan("create", {"space_id": space_id, "spaces": spaces, "fields": {"name": wanted}, "in_space": in_space},
                    {"make": lambda desk, _plan, given: make(desk, given.get("fields") or {}, given.get("space_id")),
                     "use": use_that_one}, do="create", kind="make", place=desk.place)
    wanted = desk.asked.name or ""   # a name that a page writes. The student can change it
    if agent_files.name_problem(wanted):
        wanted = ""
    return plan(*space_to_use(desk, desk.agents()))


def use_that_one(desk: Desk, _plan: Plan, given: dict, is_first: bool = False) -> dict:
    """用那一個: nothing new is made. The agent of the Space gets the name that the student typed."""
    return agent_link.connect(desk, (given.get("fields") or {}).get("name") or "", given.get("agent_id"),
                              given.get("app_id"), is_first=is_first)


def plan_written(desk: Desk, file: str) -> Plan:
    """看內容並建立: the file is there, for example from the Coding Agent, and VCStage never sent it.
    Also for an agent of another Space: this Space gets its own one."""
    found, agents = written_file(desk, file), desk.agents()
    name = found.settings.name
    # the press asks when another agent can lose the name
    agent_names.owner_of(desk, agents, name, may_replace=not waiting_entry(desk, agents, file))
    desk.check_file_names(name, file)
    space_id, spaces = space_to_use(desk, agents)
    in_space = agent_names.in_space(desk, space_id) if space_id is not None else []
    return Plan("review", {"file": file, "name": name, "fields": asdict(found.settings), "before": None,
                           "space_id": space_id, "spaces": spaces, "in_space": in_space},
                {"send": make_written}, do="send", kind="make", place=desk.place, file=file, name=name,
                seen={"file": found.version})


def waiting_entry(desk: Desk, agents: dict | None, file: str) -> dict | None:
    """The entry that this file had in another Space. It has no agent here, and the new agent gets it, also after 改名."""
    entry = agent_files.made_here(desk.root, agents).get(file) if agents else None
    return entry if entry and entry["app_id"] is None else None


def written_file(desk: Desk, file: str) -> agent_files.AgentFile:
    """An Agent 設定 that VCStage can send as it is."""
    found = agent_files.read_all(desk.root).get(file)
    if found is None:
        raise no_such_file(file)
    if found.settings is None:
        raise Stop("file_broken", f"{file}.md 不能用：{found.problem}")
    return found


def space_to_use(desk: Desk, agents: dict | None) -> tuple[int | None, list[dict]]:
    """The Space of the 名單. Without a 名單: None, and the Spaces that the student can choose."""
    if agents is not None:
        default_model(desk.client, agents["space_id"])
        return agents["space_id"], []
    try:
        return None, [{"id": space["id"], "name": space.get("name") or f"#{space['id']}"}
                      for space in desk.client.list_spaces()]
    except MitacError as error:
        raise explain(desk.client, None, error)
    except (ValueError, KeyError, TypeError, AttributeError):
        raise Stop("platform_error", "平台回傳的 Space 清單格式不對。請等一下再試一次。")


def plan_resume(desk: Desk, file: str) -> Plan:
    """繼續: the row is half done."""
    work = half_done(desk.root, desk.place, desk.agents(), file)
    message = "agent 已經在 Agent Builder 建好了。接下來會讓它可以聊天，再放進 agent 名單。" if work.get("agent_id") \
        else "會在 Agent Builder 建立它，再放進 agent 名單。"
    now = agent_files.read_one(agent_files.settings_path(desk.root, file)).settings
    if now and now.tools == ALL_TOOLS != work["sent"]["tools"] and not work.get("agent_asked"):   # resume() takes the file
        message += ALL_TOOLS_WARNING
    return Plan("continue", {"file": file, "name": work["sent"]["name"], "message": message},
                {"go_on": lambda desk, plan, _given: resume(desk, plan.file)},
                do="send", kind="make", place=desk.place, file=file, name=work["sent"]["name"])


# --- 建立 and 繼續


def make(desk: Desk, fields: dict, space_id: int | None = None, agreed: str = "", one_more: bool = False,
         by_agent: bool = False) -> dict:
    """建立. space_id: the Space that the student chose, when the project has no agent 名單 yet.
    agreed: agent_names.check(). one_more: 再做一個, for a name that an agent of the Space has.
    by_agent: another agent makes it (own_agents_work.py)."""
    place, settings, agents = desk.place, settings_from(fields), desk.agents()
    desk.tell(name=settings.name)
    space_id = chosen_space(desk, agents, space_id)
    agent_names.check(desk, agents, settings.name, lambda desk, agreed: make(desk, fields, space_id, agreed, one_more),
                      do="create", kind="make", agreed=agreed)
    desk.check_file_names(settings.name)
    if agents is None:   # before the file: with a wrong Space the student can still choose another one
        default_model(desk.client, space_id)
        if not one_more:   # the window did not know the Space
            ask_one_more(desk, fields, space_id, settings.name)
    if settings.tools == ALL_TOOLS:   # before the file: the student can still choose 我的工具
        check_tools(desk.client, space_id, settings.tools)
    desk.keep_list(agents)
    file = agent_files.create(desk.root, settings)
    work = {**new_work(file, space_id, settings, agreed), **made_by(by_agent)}
    try:
        agent_files.put_work(place, work)
    except OSError:
        agent_files.settings_path(desk.root, file).unlink(missing_ok=True)   # nobody could go on with it
        raise
    desk.tell(file=file)
    return send(desk, work)


def ask_one_more(desk: Desk, fields: dict, space_id: int, name: str) -> None:
    same = [one for one in agent_names.in_space(desk, space_id) if one["name"] == name]
    if not same:
        return
    numbers = "、".join(str(one["agent_id"]) for one in same if one["agent_id"] is not None)
    text = f"它是編號 {numbers}。" if numbers else ""
    buttons = [{"text": "用那一個" if len(same) == 1 else f"用編號 {one['agent_id'] or one['app_id']}", "choice": "use",
                "agent_id": one["agent_id"], "app_id": one["app_id"]} for one in same]

    def use(desk: Desk, plan: Plan, given: dict) -> dict:
        # the press chose the Space too, so the project uses it from now on
        agent_list.update(desk.root / "agents.json", lambda now: now or empty_list(space_id))
        return use_that_one(desk, plan, {**given, "fields": fields}, is_first=True)
    raise Stop("name_used", plan=Plan(
        "ask", {"name": name, "title": f"這個 Space 已經有「{name}」", "text": text + "要用那一個，還是再做一個？",
                "buttons": [*buttons, {"text": "再做一個", "choice": "yes"}]},
        {"use": use, "yes": lambda desk, _plan, _given: make(desk, fields, space_id, one_more=True)},
        do="create", kind="make", place=desk.place, name=name))


def make_written(desk: Desk, plan: Plan, given: dict, agreed: str = "") -> dict:
    """送出 of 看內容並建立. The student saw this version of the file."""
    found, place, agents = written_file(desk, plan.file), desk.place, desk.agents()
    record = agent_files.record_to_use(place, agents, plan.file, agent_files.read_record(desk.root, plan.file))
    space_now = agents and agents["space_id"]
    is_here = isinstance(record, dict) and space_now in (None, record["space_id"])
    if found.version != plan.seen["file"] or is_here or agent_files.find_work(place, plan.file, space_now):
        raise Stop("file_changed")   # with a 建立記錄 or half-done work, a new agent would be the second one
    space_id = chosen_space(desk, agents, given.get("space_id"))
    agent_names.check(desk, agents, found.settings.name, lambda desk, agreed: make_written(desk, plan, given, agreed),
                      do="send", kind="make", agreed=agreed, may_replace=not waiting_entry(desk, agents, plan.file),
                      file=plan.file)
    desk.check_file_names(found.settings.name, plan.file)
    if agents is None:
        default_model(desk.client, space_id)
    settings = with_chosen_tools(found.settings, given)
    if settings.tools == ALL_TOOLS:
        check_tools(desk.client, space_id, settings.tools)
    desk.keep_list(agents)
    write_tools(desk, plan.file, found, settings)
    work = new_work(plan.file, space_id, settings, agreed)
    agent_files.put_work(place, work)
    return send(desk, work)


def make_in_place(desk: Desk, plan: Plan, mine: Mine, given: dict, action: Callable[..., dict], agreed: str = "",
                  old_app: int | None = None, by_agent: bool = False) -> dict:
    """A new agent for a file whose 建立記錄 has another one: 建立自己的 (agent_shared.py) and 重新建立 (agent_again.py).

    The old agent does not change. The 建立記錄 and the 名單 change only at the end. given["fields"]: the words that the
    student typed in 修改 before this window. action(desk, plan, given, agreed): the press, to do it again after the question of agent_names.check().
    old_app: the new agent gets this App when VCStage made it and it has no agent. by_agent: as in make()."""
    record, place = mine.record, desk.place
    settings = mine.settings   # 修改 has no tools, so the line of the file stays
    if given.get("fields"):
        settings = settings_from({**given["fields"], "tools": settings.tools})
    agent_names.check_own(desk, mine.file, record, settings.name,
                          lambda desk, agreed: action(desk, plan, given, agreed), plan.do, agreed, kind="make")
    replaces = {key: record[key] for key in ("agent_id", "app_id")}
    if settings.tools == ALL_TOOLS:   # before anything is written: the student can still choose 我的工具
        check_tools(desk.client, record["space_id"], settings.tools)
    if settings != mine.settings:
        try:
            agent_files.replace(desk.root, mine.file, settings, mine.version)
        except agent_files.FileChanged:
            raise Stop("file_changed")
    work = {**new_work(mine.file, record["space_id"], settings, agreed), "replaces": replaces, "old_app": old_app,
            "old_app_names": sorted(made_names(record)), **made_by(by_agent)}
    agent_files.remove_work(place, mine.file, record["space_id"])   # an update of the old agent. put_work would keep its fields
    agent_files.put_work(place, work)
    try:
        with stops(desk.client, record["space_id"]):
            return send(desk, work)
    except Stop as stop:   # the row is half done now, so 再試一次 goes on with this work
        raise Stop(stop.code, str(stop), stop.details, saved=True, reason=str(stop), more=stop.more)


def new_work(file: str, space_id: int, settings: agent_files.Settings, agreed: str) -> dict:
    return {**({"agreed": agreed} if agreed else {}),   # 繼續 must not ask again
            "kind": "make", "file": file, "space_id": space_id, "platform_name": platform_name(file),
            "sent": asdict(settings), "mcp_id": None, "tool_names": [], "agent_id": None, "app_id": None}


def made_by(agent: bool) -> dict:
    """The field of the work and of the 建立記錄. An agent that the student made has none, as in an older VCStage."""
    return {"made_by_agent": True} if agent else {}


def chosen_space(desk: Desk, agents: dict | None, space_id: int | None) -> int:
    """The Space for a new agent."""
    if agents is not None:
        if space_id not in (None, agents["space_id"]):
            raise Stop("space_changed")
        space_id = agents["space_id"]
    elif space_id is None:
        raise Stop("fields_wrong", fields={"space_id": "請選一個 Space。"})
    return space_id


def resume(desk: Desk, file: str, agreed: str = "") -> dict:
    """繼續 the half-done work for agents/<file>.md."""
    place, agents = desk.place, desk.agents()
    done = already_done(desk.root, place, agents, file)
    if done:
        return done
    work = half_done(desk.root, place, agents, file)
    now = agent_files.read_one(agent_files.settings_path(desk.root, file)).settings
    if not work.get("agent_asked"):   # the platform has nothing yet, so the file of now counts
        if now:
            work["sent"] = asdict(now)
        desk.check_file_names(work["sent"]["name"], file)
    agreed, replaces = agreed or work.get("agreed", ""), work.get("replaces")
    # the entry of the 名單 is still the one of the old agent, but not when only the last step is left
    known = next((one for one in (work, replaces) if one and agent_names.entry_of(agents, one)), work)
    agent_names.check(desk, agents, work["sent"]["name"], lambda desk, agreed: resume(desk, file, agreed),
                      do="send", kind="make", agreed=agreed, new=known,
                      may_replace=not replaces and not waiting_entry(desk, agents, file), file=file)
    if agreed:
        work["agreed"] = agreed
    desk.tell(name=work["sent"]["name"])
    desk.keep_list(agents)
    result = send(desk, work)
    if now and not is_sent(now, agent_files.read_record(desk.root, file)):
        result["notes"].append(FILE_CHANGED)
    return result


def send(desk: Desk, work: dict) -> dict:
    try:
        return Making(desk, work).run()
    except MitacError as error:
        raise explain(desk.client, work["space_id"], error)


def half_done(root, place: Place, agents: dict | None, file: str | None) -> dict:
    """The half-done 建立 of this computer, account and Space. Nobody else can go on with it."""
    check_file_name(file)
    work = agent_files.find_work(place, file, agents and agents["space_id"])
    if work is None:
        if agent_files.read_record(root, file) is None and not agent_files.settings_path(root, file).exists():
            raise no_such_file(file)
        raise Stop("plan_old")   # the work ended since the student saw the row, or it is not of this login
    if work.get("kind") != "make":
        raise Stop("plan_old")
    return work


def already_done(root, place: Place, agents: dict | None, file: str) -> dict | None:
    """The result when nothing is left to do, for example after a second press of 繼續."""
    if agents is None or agent_files.file_name_problem(file) \
            or agent_files.find_work(place, file, agents["space_id"]):
        return None
    record = agent_files.read_record(root, file)
    now = agent_files.read_one(agent_files.settings_path(root, file)).settings
    if record is None or now is None or not agent_first_tools.are_connected(record) \
            or record["space_id"] != agents["space_id"] or not agent_files.find_made(place, record["space_id"], file) \
            or file not in agent_files.made_here(root, agents) \
            or not is_sent(now, record):
        return None
    return success(file, record, [])


class Making(Steps):
    """One 建立 on the platform, from the start or from the place where the last one stopped (section 6.2).

    It writes each step to the half-done work. A MitacError or a Stop ends it, and the work stays."""

    def __init__(self, desk: Desk, work: dict):
        self._desk, self._sent = desk, work["sent"]
        super().__init__(desk.place, desk.client, work, desk.sleep, f"{self._sent['name']}：{self._sent['purpose']}")
        self._notes: list[str] = []

    def run(self) -> dict:
        self._model = default_model(self._client, self._space)
        choice = self._sent["tools"]
        look = find_tools if self._work.get("agent_asked") else check_tools
        found = look(self._client, self._space, choice, self._work.get("mcp_id"))
        if "tools_before" not in self._work:   # else it says which vans-mcp this work sent to the agent
            self._save(mcp_id=found.mcp_id, tool_names=list(found.names))
        self._make_agent()
        self._make_app()
        self._attach()
        agent = self._read_agent()
        self._compare(agent)
        tools = Sending(self._client, self._space, agent["id"], self._work, self._save).run(
            agent.get("tools") or {}, choice, found, was_healthy=True)   # the platform just attached it
        self._notes += tools.notes
        if self._work.get("model_written"):
            self._notes.append(MODEL_WRITTEN)
        record = self._record(agent, tools.fields)
        replaces = self._work.get("replaces")
        waiting = waiting_entry(self._desk, self._desk.agents(), self._work["file"])
        name = agent_names.listed_name(self._desk, replaces) if replaces else waiting and waiting["name"]
        write_agent(self._client, self._place, self._work["file"], record, replaces, self._work.get("agreed", ""))
        if replaces and self._work.get("old_app") is not None:   # 重新建立. After 建立自己的 the chat stays with the old one
            try:
                chat_partner.follow(self._place, replaces, record)
            except OSError:
                pass   # the agent is ready. The chat shows 和新的聊
        return agent_names.with_reminder(self._desk, name, success(self._work["file"], record, self._notes, tools.details))

    # --- the agent and the App

    def _make_agent(self) -> None:
        number = self._work.get("agent_id")
        if number is not None:
            try:
                if self._client.get_agent(self._space, number, MAKE_AGENT).get("name") != self._work["platform_name"]:
                    raise cannot_match(self._work["platform_name"])
                return
            except NotFoundError:   # somebody deleted it. _make_once looks for it once more before a new one
                self._save(agent_id=None)
        self._make_once("agent", "platform_name", self._post_agent, self._find_agent)

    def _post_agent(self) -> int:
        def post(*model) -> int:
            return self._client.create_agent(self._space, self._work["platform_name"], self._description,
                                             self._sent["personality"], *model)
        if not self._work.get("model_written"):
            try:
                return post()
            except MitacError as error:
                if error.status not in (400, 422):
                    raise
            self._save(model_written=True)   # maybe the platform does not accept an agent with no model
        try:
            return post(*self._model)
        except MitacError as error:
            if is_refusal(error):
                self._save(model_written=False)
            raise

    def _find_agent(self) -> int | None:
        name = self._work["platform_name"]
        found = [item for item in self._client.list_agents(self._space, name) if item["name"] == name]
        if not found:
            return None
        if len(found) == 1:
            agent = self._client.get_agent(self._space, found[0]["id"], MAKE_AGENT)
            if not self._different(agent):
                return agent["id"]
        raise cannot_match(name)

    def _make_app(self) -> None:
        """重新建立 keeps the App of the agent that is gone, but only when VCStage made it and it has no agent. Look each
        time: another agent can get it while the work is half done."""
        old = self._work.get("old_app")
        if old is not None and self._work.get("app_id") in (None, old) and not self._work.get("app_asked"):
            app = self._free_app(old)
            self._save(app_id=app and app["id"], app_name=app["name"] if app else self._work["platform_name"])
        super()._make_app()

    def _free_app(self, number: int) -> dict | None:
        try:
            app = self._client.get_app(self._space, number, MAKE_APP)
        except NotFoundError:
            return None
        parent = app.get("parent_agent_id")
        is_free = parent is None and app["name"] in self._work.get("old_app_names", ())   # the number is not enough
        return app if is_free or parent == self._work["agent_id"] else None

    def _attach(self) -> None:
        if self._is_attached():
            return
        for last in (False, True):
            try:
                self._client.attach_agent(self._space, self._work["app_id"], self._work["agent_id"])
                return
            except NO_ANSWER as error:
                self._look_twice(self._is_attached, error)
                return
            except MitacError as error:
                if error.status != 400:
                    raise
                if last:
                    raise Stop("agent_unhealthy", details=error.details)
            self._write_model()

    def _write_model(self) -> None:
        """This work made the agent, and it has no tools yet. No other PUT can have the model."""
        self._save(model_written=True)
        try:
            self._client.update_agent(self._space, self._work["agent_id"], ATTACH,
                                      provider_id=self._model[0], model_name=self._model[1])
        except NetworkError as error:
            raise Stop("not_sure", details=error.details)
        except MitacError as error:
            if is_refusal(error):
                self._save(model_written=False)
            raise

    # --- read back (section 6.6)

    def _read_agent(self, **more) -> dict:
        try:
            return self._client.get_agent(self._space, self._work["agent_id"], **more)
        except AuthError:
            raise
        except MitacError as error:
            raise Stop("not_sure", details=error.details)

    def _different(self, agent: dict) -> list[str]:
        """The fields that are not the same as what VCStage sent."""
        return [title for title, key, sent in (("名字和用途", "description", self._description),
                                               ("個性", "instruction", self._sent["personality"]))
                if not same_text(agent.get(key) or "", sent)]

    def _compare(self, agent: dict) -> None:
        if not (agent.get("description") or "").strip() or not (agent.get("instruction") or "").strip():
            raise Stop("not_applied")   # empty, as before the POST
        different = self._different(agent)
        if different:
            self._notes.append(f"平台存的和你寫的不完全一樣：{'、'.join(different)}。")

    # --- the files of the project

    def _record(self, agent: dict, tools: dict) -> dict:
        work = self._work
        return {
            "version": agent_files.RECORD_VERSION, "space_id": self._space, "agent_id": work["agent_id"],
            "platform_name": work["platform_name"], "app_id": work["app_id"], "sent": self._sent,
            **({"app_name": work["app_name"]} if work["app_name"] != work["platform_name"] else {}),
            "platform": {"description": agent["description"], "instruction": agent["instruction"]},
            **made_by(work.get("made_by_agent") is True),
            **tools,
        }
