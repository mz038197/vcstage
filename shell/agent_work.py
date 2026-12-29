"""What each action with an agent of this project needs: why it stops, its plan, and the files at its end.

An action is one file: agent_make.py, agent_edit.py, agent_update.py, agent_send.py. It imports this one, and
project_agents.py calls it. This module knows nothing about HTTP entries or .env.
"""

from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Callable, Iterable

from . import agent_files, agent_list, old_project
from .agent_files import MY_TOOLS, Place, Settings
from .chat_partner import same_agent
from .mitac import (AuthError, BadAnswerError, ForbiddenError, MitacClient, MitacError, NetworkError, NotFoundError,
                    TooManyError)
from .page_agents import Found

MESSAGES = {
    "not_logged_in": "還沒登入。請先打開右邊的「連線設定」登入。",
    "login_ended": "登入過期了。請再登入，再按一次。做好的部分會留著。",
    "busy": "正在處理另一個 agent。請等一下。",
    "fields_wrong": "有欄位要改。請看欄位下面的說明。",
    "old_project": "現在讀不到這個專案原來的 agent，所以什麼都沒有改。請等一下再按一次。",
    "old_agent_gone": "這個專案原來的 agent 不能用了。要不帶它繼續嗎？",
    "agents_move": "換 Space 以後，這個專案的 agent 要重新接上。",
    "space_changed": "這個專案剛剛換了 Space，所以停下來了。請關掉視窗，再看一次清單。",
    "space_no_access": "你的帳號不能用這個 Space。請在第 2 步選自己的 Space。",
    "space_gone": "找不到這個 Space。請在第 2 步選自己的 Space。",
    "no_right": "你的帳號現在不能建立或更新 agent，請告訴老師。",
    "no_model": "這個 Space 還沒有設定模型，請告訴老師。",
    "model_unknown": "現在看不到這個 Space 有沒有設定模型，所以沒有建立。請等一下再按一次。",
    "agent_unhealthy": "平台說它還不能聊天。請到 Agent Builder 看一下，或問老師。",
    "network": "連不到 Agent Builder。請檢查網路，再按一次。",
    "not_sure": "連線斷了，不知道平台有沒有做完。請等一下再按一次，VCStage 會先檢查。",
    "not_applied": "平台說收到了，但是內容沒有變。請等一下再按一次。",
    "file_changed": "Agent 設定剛剛改過了，所以沒有送出。請再看一次。",
    "platform_moved": "平台上的內容剛剛改過了，所以沒有送出。請再看一次。",
    "name_used": "這個名字已經有人用，要先由學生選。什麼都沒有改。",

    "first_change": "它已經有人建好了，這台電腦第一次改它，所以要先選。什麼都沒有改。",
    "gone": "平台上找不到它，可能被刪掉了。什麼都沒有改。",
    "other_agent": "平台上這個編號是另一個 agent。VCStage 不會動它，什麼都沒有改。",
    "plan_old": "這個視窗開太久了。請再看一次。",
    "no_such_agent": "找不到這個 agent。它可能被刪掉了。請關掉視窗，再看一次清單。",
    "wrong_choice": "找不到你選的那一個。請再選一次。",
    "app_gone": "它是這個專案做的，要先修好才能聊天。請在清單按它的名字，再按「修好它」。",
    "not_yours": "它是別的地方做的，所以這裡不能改它的名字、用途和個性，也不能刪。要改請到 Agent Builder。",
    "need_auth": "「vans-mcp 全部」要先授權，所以什麼都沒有送。請先做第 3 步授權，或改選「我的工具」。",
    "tools_unreachable": "現在讀不到 vans-mcp 有哪些工具，所以什麼都沒有送。請等一下再按一次，或改選「我的工具」。",
    "tools_stuck": "接上工具以後它不能聊天，而且 VCStage 拿不掉工具。請到 Agent Builder 拿掉它的 vans-mcp。",
    "chat_running": "它正在回答。請等它說完，再刪除。",
    "app_has_others": "它在 Agent Builder 裡和別的 agent 放在一起，所以沒有刪除。請到 Agent Builder 處理。",
    "used_by_others": "還有別的地方在用它。請先在 Agent Builder 拿掉。",
    "cannot_check": "VCStage 查不到有沒有別人在用它，所以沒有刪除。請到 Agent Builder 刪，或問老師。",
    "cannot_tell": "現在不能確定有沒有別人在用它，所以沒有刪除。請等一下再試。",
    "half_deleted": "沒有刪掉，但是它現在不能聊天。請按「繼續刪除」，或按「接回去」。",
}
# The student can press again with no other step first.
RETRY = {"busy", "no_model", "model_unknown", "agent_unhealthy", "too_many", "network", "not_sure", "platform_error",
         "not_written", "not_applied", "tools_stuck", "tools_unreachable", "old_project", "chat_running", "cannot_tell"}
# The student must choose something else first, so another window comes (project_agents.plan_of).
CHOOSE_FIRST = {"first_change", "gone", "other_agent"}


class Stop(Exception):
    """The work stops here. The student sees the message, and can open the details."""

    def __init__(self, code: str, message: str | None = None, details: dict | None = None,
                 fields: dict[str, str] | None = None, saved: bool = False, reason: str | None = None,
                 plan: Plan | None = None, more: dict | None = None):
        """saved: the words of the student are in the project already, so only 再試一次 is left to do.
        reason: the message without what the row of the agent says anyway.
        plan: what the student sees next, to choose between two versions.
        more: other fields of the result."""
        super().__init__(message or MESSAGES[code])
        self.code, self.details, self.fields, self.saved, self.reason = code, details, fields, saved, reason
        self.plan, self.more = plan, more or {}

    def result(self, file: str | None) -> dict:
        return {"ok": False, "code": self.code, "message": str(self), "details": self.details,
                "retry": self.saved or self.code in RETRY, "file": file, **self.more,
                **({"fields": self.fields} if self.fields else {}),
                **({"saved": True, "reason": self.reason} if self.saved else {})}


def cannot_match(name: str) -> Stop:
    return Stop("cannot_match", f"平台上有一個 {name}，但是和剛才送出的不一樣，所以停下來，什麼都沒有改。"
                                "請到 Agent Builder 看一下，或問老師。")


def name_taken(name: str) -> Stop:
    return Stop("name_taken", f"這個專案已經有另一個「{name}」。請換一個名字。")


def not_written(error: OSError) -> Stop:
    file = Path(str(error.filename)).name.removesuffix(".tmp") if error.filename else "檔案"
    return Stop("not_written", f"寫不了 {file}。請關掉正在使用它的程式，再按一次。")


def explain(client: MitacClient, space_id: int | None, error: MitacError) -> Stop:
    """The Stop for an error of the platform. space_id is None when the call was not about one Space."""
    code, message = "platform_error", f"平台出錯了（{error.status}）。請等一下再按一次。"
    if isinstance(error, AuthError):
        code, message = "login_ended", None
    elif isinstance(error, NetworkError):
        code, message = "network", None
    elif isinstance(error, TooManyError):
        code, message = "too_many", str(error)
    elif isinstance(error, ForbiddenError):
        code, message = "no_right", None
        try:   # the whole Space, or only the right to make an agent?
            if space_id is not None:
                client.list_apps(space_id)
        except ForbiddenError:
            code = "space_no_access"
        except MitacError:
            pass
    elif isinstance(error, BadAnswerError):
        message = str(error)
    elif error.status in (400, 409, 422):
        says = ((error.details or {}).get("platform_says") or "平台沒有說原因").replace("\n", "；").rstrip("。.")
        code, message = "refused", f"平台不接受這份內容：{says}。"
    return Stop(code, message, error.details)


@contextmanager
def stops(client: MitacClient | None, space_id: int | None = None):
    """Each expected failure inside becomes a Stop, with the text for the student."""
    try:
        yield
    except MitacError as error:
        raise explain(client, space_id, error)
    except agent_files.BrokenRecord as error:
        raise Stop("record_broken", str(error))
    except agent_list.BadList as error:
        raise Stop("list_broken", f"agent 名單（agents.json）壞了：{error}。請打開「連線設定」。")
    except OSError as error:
        raise not_written(error)


@dataclass(frozen=True)
class Asked:
    """What the address of the window says next to the file. Nobody checked it yet.

    name: the name that a page writes. agent_id: an agent of the Space. want: the button of the row, for connect.
    without_old: the old project goes on without its agent, because this account cannot use it any more.
    app_id: an agent of the Space, for an account that cannot list the agents. Only the window of an agent reads it."""
    name: str | None = None
    agent_id: int | None = None
    want: str | None = None
    without_old: bool = False
    app_id: int | None = None


@dataclass(frozen=True)
class Plan:
    """What the student sees before the press, and what a press can do (section 6.1). A plan changes nothing.

    window: which window shows it (shell/static/agent-window/). show: what that window needs.
    choices: the buttons, {choice: function(desk, plan, given)}. given has the fields, space_id and agent_id.
    seen: the version of the file and of the content on the platform. The choice compares them with the ones of then.
    kind: what the work does, make or update. The window needs it for the text of the result."""
    window: str
    show: dict
    choices: dict[str, Callable[[Desk, Plan, dict], dict]]
    do: str
    kind: str
    place: Place
    file: str | None = None
    name: str = ""
    seen: dict = field(default_factory=dict)
    asked: Asked = Asked()   # what the plan was for. ProjectAgents.plan() writes it


@dataclass(frozen=True)
class Desk:
    """What one action works with: the project, and the login of the moment in which it started.

    Another login in the middle does not change the work. tell(file=, name=) is for the running work in the window."""
    root: Path
    login: MitacClient | None
    old_project: Callable[[], tuple[int, int | None] | None]   # the Space and the App of .env, for no 名單
    sleep: Callable[[float], None]
    tell: Callable[..., None] = lambda **_: None
    planned: Place | None = None   # of the plan that the student answers. It counts when the login ended since then
    asked: Asked = Asked()   # for a plan, and for the answer to it
    pages: Callable[[], Found] = Found   # which page asks which agent now
    is_answering: Callable[[int, set[int]], bool] = lambda _space, _apps: False   # one of these Apps answers now
    images_of: Callable[[tuple[int, int, str]], list[str]] = lambda _key: []
    unsettled: dict = field(default_factory=dict)   # agent_save.key_of(): its last PUT that did not come to a known good end (agent_save.Sent)

    @property
    def has_login(self) -> bool:
        return self.login is not None and bool(self.login.token)

    @property
    def client(self) -> MitacClient:
        if not self.has_login:
            raise Stop("not_logged_in")
        return self.login

    @property
    def place(self) -> Place:
        if self.planned and not self.has_login:
            return self.planned
        return Place(self.client.base, self.client.email or "", self.root)

    def agents(self) -> dict | None:
        """The agent 名單, or None for a new project.

        An old project gets the one that it will have: with its agent (old_project.py). keep_list() writes it."""
        agents = agent_list.load(self.root / "agents.json")
        space_id, app_id = self.old_project() or (None, None)
        if agents is not None or app_id is None or self.asked.without_old:
            return agents
        try:
            agents = old_project.first_list(self.client, space_id, app_id)
        except AuthError:
            raise
        except MitacError as error:
            raise Stop("old_project", details=error.details)
        if agents is None:
            raise Stop("old_agent_gone")
        return agents

    def list_in_space(self) -> dict | None:
        """agents(), and an empty 名單 when the project has only a Space. None: nobody chose a Space yet."""
        agents, old = self.agents(), self.old_project()
        return old_project.empty_list(old[0]) if agents is None and old else agents

    def keep_list(self, agents: dict | None) -> None:
        """Write the first 名單 of an old project, before the work that adds to it. agents: from agents()."""
        if agents is not None:
            agent_list.update(self.root / "agents.json", lambda now: now or agents)

    def check_file_names(self, name: str, own_file: str | None = None) -> None:
        """No other Agent 設定 has this name. Its agent is maybe not on the platform yet."""
        for path in agent_files.md_files(self.root):   # not read_all: it hides two files with the same name
            settings = agent_files.read_one(path).settings
            if settings and path.stem != own_file and settings.name == name:
                raise name_taken(name)


def no_such_file(file: str | None = None) -> Stop:
    return Stop("no_such_file", f"agents/ 裡沒有 {file}.md。" if file else "agents/ 裡沒有這個檔案。")


def check_file_name(file) -> None:
    """The file becomes a part of a path, so it must be only a name."""
    if not isinstance(file, str) or agent_files.file_name_problem(file):
        raise no_such_file()


def settings_from(fields: dict) -> Settings:
    """The Agent 設定 that the student typed. Stop says what is wrong with each field."""
    texts = {key: value if isinstance(value := fields.get(key), str) else ""
             for key in ("name", "purpose", "personality", "tools")}
    settings = agent_files.clean(Settings(**{**texts, "tools": texts["tools"] or MY_TOOLS}))
    wrong = agent_files.problems(settings)
    if wrong:
        raise Stop("fields_wrong", fields=wrong)
    return settings


def with_chosen_tools(settings: Settings, given: dict) -> Settings:
    """The settings of a file, with the 工具 that the student chose in the window that showed it."""
    chosen = replace(settings, tools=(given.get("fields") or {}).get("tools") or settings.tools)
    wrong = agent_files.problems(chosen)
    if wrong:
        raise Stop("fields_wrong", fields=wrong)
    return chosen


def write_tools(desk: Desk, file: str, seen, settings: Settings) -> None:
    """Put the chosen 工具 into the file. seen: its version and its settings from before."""
    if settings.tools != seen.settings.tools:
        try:
            agent_files.change_tools(desk.root, file, settings.tools, seen.version)
        except agent_files.FileChanged:
            raise Stop("file_changed")


def success(file: str, record: dict, notes: list[str], details: dict | None = None) -> dict:
    """details: why something in the notes did not work, from the platform."""
    return {"ok": True, "file": file, "name": record["sent"]["name"], "space_id": record["space_id"],
            "agent_id": record["agent_id"], "app_id": record["app_id"], "notes": notes,
            **({"details": details} if details else {})}


def default_model(client: MitacClient, space_id: int) -> tuple[int, str]:
    """The default provider and model of the Space. Without them a new agent cannot answer (section 6.5)."""
    for last in (False, True):
        try:
            space = client.get_space(space_id)
            break
        except ForbiddenError as error:
            raise Stop("space_no_access", details=error.details)
        except NotFoundError as error:
            raise Stop("space_gone", details=error.details)
        except (AuthError, TooManyError) as error:
            raise explain(client, space_id, error)
        except MitacError as error:
            if last:
                raise Stop("model_unknown", details=error.details)
    provider, model = space.get("default_llm_provider_id"), space.get("default_llm_model_name")
    if not provider or not model:
        name = f"是「{space['name']}」，編號 {space_id}" if space.get("name") else f"的編號是 {space_id}"
        title = f"{space['name']}（{space_id}）" if space.get("name") else f"編號 {space_id}"
        raise Stop("no_model", f"{MESSAGES['no_model']}Space {name}。",   # the student tells it to the teacher
                   more={"no_model": {"space": title}})
    return provider, model


# --- the end of an action: the files of the project


def write_agent(client: MitacClient, place: Place, file: str, record: dict, replaces: dict | None = None,
                agreed: str = "", app_name: str | None = None) -> None:
    """The files, and then the work is done. The work goes last: until then the next press writes the rest."""
    write_files(client, place, file, record, replaces, agreed, app_name)
    agent_files.remove_work(place, file, record["space_id"])


def write_files(client: MitacClient, place: Place, file: str, record: dict, replaces: dict | None = None,
                agreed: str = "", app_name: str | None = None) -> None:
    """The 建立記錄, the agent 名單 and made-agents.json. replaces: the numbers of the agent that a new one takes the
    place of. Its entry in the 名單 becomes the one of the new agent. agreed and app_name: see with_agent()."""
    root = place.root
    parents = parents_of(client, record["space_id"], agent_list.load(root / "agents.json"))
    # git can bring another 建立記錄 during the work. The entry of that agent is also the one of this file.
    before = [one for one in (replaces, agent_files.read_record(root, file)) if one]
    agent_files.write_record(root, file, record)
    agent_list.update(root / "agents.json", lambda agents: with_agent(agents, record, parents, before, agreed, app_name))
    agent_files.put_made(place, file, record)


def parents_of(client: MitacClient, space_id: int, agents: dict | None) -> dict[int, dict]:
    """The agents of the old entries that have only an App: {app_id: its new fields} (section 2.5).

    A problem here stops nothing: the next write of the 名單 tries again."""
    found: dict[int, dict] = {}
    for entry in agents["agents"] if agents and agents["space_id"] == space_id else []:
        if entry["app_id"] is None or entry.get("agent_id") is not None:
            continue
        try:
            parent = client.parent_agent(space_id, entry["app_id"])
        except (AuthError, NetworkError, TooManyError):
            break   # the next ones would fail too, and the student waits
        except MitacError:
            continue
        if isinstance(parent.get("name"), str):
            found[entry["app_id"]] = {"agent_id": parent["id"], "agent_name": parent["name"]}
    return found


def with_agent(agents: dict | None, record: dict, parents: dict[int, dict], before: Iterable[dict] = (),
               agreed: str = "", app_name: str | None = None) -> dict:
    """The agent 名單 with the agent of the record. Only the first agent of a new 名單 is also the default.

    After 改名 the old name becomes one of its other names, and the default follows. The name is no other name of
    another agent any more: agent_names.check() asked the student before the work.
    before: the numbers of the agents whose entry the new one takes over. agreed: agent_list.key_of() of the connected
    agent that a new one takes the place of. Without it, a name that another agent has is a Stop.
    app_name: of the App on the platform. The 建立記錄 has only the name of the App that VCStage made (agent_app.py)."""
    new = agent_files.list_entry(record)
    if app_name:
        new["app_name"] = app_name
    name = new["name"]
    if agents is None:
        return {"space_id": record["space_id"], "default": name, "agents": [new]}
    if agents["space_id"] != record["space_id"]:   # it changed during the work
        raise Stop("space_changed")
    entries = [{**entry, **parents.get(entry["app_id"], {})} if entry.get("agent_id") is None else entry
               for entry in agents["agents"]]
    mine = next((number for one in (new, *before) for number, entry in enumerate(entries) if same_agent(one, entry)), None)
    if mine is None:   # the entry of this file from before another Space. It has no numbers now
        old_names = {one["sent"]["name"] for one in before if "sent" in one and one["space_id"] != record["space_id"]}
        mine = next((number for number, entry in enumerate(entries)
                     if entry["app_id"] is None and entry["name"] in old_names), None)
    place = next((number for number, entry in enumerate(entries) if entry["name"] == name and number != mine), None)
    there, default = entries[place] if place is not None else None, agents["default"]
    if there and there["app_id"] is not None and (mine is not None or agent_list.key_of(there, name) != agreed):
        raise name_taken(name)
    entries = [entry if number == mine else agent_list.without_name(entry, name) for number, entry in enumerate(entries)]
    if mine is not None:
        old = entries[mine]
        if not app_name and old["app_id"] == new["app_id"]:
            new["app_name"] = old["app_name"]
        others = [old["name"], *old.get("other_names", []), *(there or {}).get("other_names", [])]
        entries[mine] = agent_list.with_other_names({**old, **new}, others)
        if default == old["name"]:
            default = name
        if there:   # a name that had no agent yet
            del entries[place]
    elif there:
        entries[place] = {**there, **new}
    else:
        entries.append(new)
    return {**agents, "default": default, "agents": entries}
