"""模擬模式（MITAC_MOCK=1）。不連學校伺服器，用假資料試用介面。

這個檔案和 server.py 裡標了「模擬模式」的幾行可以整段刪掉，不影響正式功能。
MockClient 的方法和 mitac.MitacClient 一樣。建立的 agent 只在記憶體，重新啟動就不見了。
agent 的檔案（agents/、agents.json、.vcstage/）用 copy_agents() 的複本，所以專案的檔案不會變
（docs/design/make-agent.md 第 12 節）。

MITAC_MOCK_CASE 選一種情況，用來看平時少見的畫面：
    changed    組員在平台改了剛建立的 agent
    no_right   帳號不能建立、更新和刪除
    no_list    帳號不能列出 agent，只看得到可以聊天的
    many       Space 裡有 60 個 agent
    need_auth  vans-mcp 還沒授權。再登入一次就當作授權好了
    no_model   Space 沒有預設模型
    not_sure   第一次建立時連線斷掉。再試一次會找到它，不會多一個
    used       別的 agent 正在用這裡建立的 agent，所以不能刪除
"""

from __future__ import annotations

import copy
import os
import shutil
import tempfile
import threading
import time
import uuid
from datetime import datetime
from pathlib import Path
from typing import Callable, Iterator, Sequence

from shell import agent_source, db
from shell.agent_list import replace_file
from shell.agent_tools import MY_TOOL_NAMES, VANS_MCP_HOST
from shell.chat_images import Image
from shell.mitac import (AUTH_KINDS, ForbiddenError, MitacError, NetworkError, NotFoundError, ReplyStream, chat_history, delta_item,
                         message_parts, session_list, thinking_item, tool_item)
from shell.platform_errors import (ADD_TOOLS, ATTACH, CHECK_SPACE, CHECK_USE, DELETE_AGENT, MAKE_AGENT, MAKE_APP,
                                   READ_BACK, READ_PROVIDERS, READ_TOOLS, UPDATE_AGENT)
from shell.space_agents import names_of
from shell.tool_connection import LIST_TOOL, QUESTION

STEP_SECONDS = 0.05   # 模擬回覆每一段之間的等待
THINK_STEPS = 20      # 每個 agent 動態停留幾段（20 x 0.05 = 1 秒）
OTHER_APP, DELETED_APP = 76, 81   # 用來試「你的帳號不能用」和「找不到這個 App」
MOCK_TOOL, MOCK_TOOL_NAME = "use_my_tool", "add_note"  # 模擬 agent 用「我的工具」的 tools/add_note.py

CANNED_REPLY = (
    "你好！我是你在 Agent Builder 上做的 agent（現在是模擬模式）。"
    "我剛剛在 app.db 的 notes 資料表加了一筆資料。"
    "看看中間的舞台，它應該已經自動更新了。"
)
PRACTICE_REPLY = (   # 第二個 App 的回覆不同，才看得出是誰在回答
    "嗨，我是練習用 Agent（現在是模擬模式）。"
    "我也在 app.db 的 notes 資料表加了一筆資料。"
)
FIRST_NUMBER = 1000   # 建立的 agent 和 App 從這裡開始，不會和上面的假 App 相同
CASES = ("changed", "no_right", "no_list", "many", "need_auth", "no_model", "not_sure", "used")
MANY = 60             # MITAC_MOCK_CASE=many：Space 裡全部的 agent
VANS_MCP = 3          # 假的 vans-mcp 的編號
MCP_TOOLS = [*zip(MY_TOOL_NAMES, ("看有哪些「我的工具」", "使用「我的工具」")), ("create_event", "新增日曆活動"),
             ("send_email", "寄信")]   # 假的 vans-mcp 的工具：(名字, 說明)
PROVIDERS = {1: ("學校的模型（模擬）", ["mock-model", "mock-model-mini"]),
             2: ("教室的模型（模擬）", [])}   # 編號: (名字, 模型)。第二個讀不到有哪些模型，所以學生自己打名字
GROUP = "tour_group"  # 有子代理的那一個。MITAC_MOCK_CASE=used 時，它也用這裡建立的 agent
WITH_MY_TOOLS = {"mcps": [{"mcp_id": VANS_MCP, "tool_filter": list(MY_TOOL_NAMES)}]}
# 每個 Space 一開始就有的 agent：(平台名字, 說明, 有沒有 App, 其他欄位)。兩個點心師傅是同名的
UNHEALTHY = "weather_reporter"   # 健康檢查說它不能聊天，所以清單和它的視窗都是紅燈
LOST_PROVIDER = "recipe_helper"   # 它的 provider 不見了，所以也是紅燈。在視窗選別的，就會修好
READY_AGENTS = [
    ("quiz_teacher", "出選擇題，也會說明答案", True, {}),
    ("snack_k3f9a2c7", "點心師傅：推薦點心", True, {"tools": WITH_MY_TOOLS}),
    ("snack_b7m2q9xz", "點心師傅：教人做點心", True, {}),
    ("story_writer", "寫三百字的短故事", False, {}),
    ("city_guide", "介紹城市的景點", False, {}),
    (GROUP, "安排一天的行程", True, {"type": "sequential"}),
    ("homework_template", "作業用的範本", False, {"template": True}),
    (UNHEALTHY, "播報今天的天氣", True, {}),
    (LOST_PROVIDER, "用冰箱裡的東西想一道菜", True, {"provider_id": 9, "model_name": "old-model"}),
]


COPIED: dict[Path, int] = {}   # 複本裡的 Agent 設定：上次看到專案的那一個是什麼時候改的


def copy_agents(root: Path) -> Path:
    """一個暫存資料夾，裡面有這個專案的 agents/、agents.json 和 agent 來源。用完要刪掉。"""
    folder = Path(tempfile.mkdtemp(prefix="vcstage-mock-"))
    if (root / "agents").is_dir():
        shutil.copytree(root / "agents", folder / "agents")
        COPIED.update({folder / "agents" / path.name: path.stat().st_mtime_ns for path in (root / "agents").glob("*.md")})
    if (root / "agents.json").is_file():
        shutil.copy2(root / "agents.json", folder / "agents.json")
    if agent_source.path(root).is_file():
        shutil.copy2(agent_source.path(root), agent_source.path(folder))
    return folder


def copy_new_settings(root: Path, folder: Path) -> None:
    """Coding Agent 在專案裡寫的 Agent 設定，放進複本。比複本舊的不動，因為學生可能在視窗裡改過複本。
    學生在視窗裡刪掉的（選 PEAS 時）也不放回來，除非專案的檔案又改了。
    現在讀不到的那一個（剛好被刪掉，或別的程式正在用）先跳過，下一次再試。"""
    for path in (root / "agents").glob("*.md"):
        copied = folder / "agents" / path.name
        try:
            changed = path.stat()
            if changed.st_mtime_ns > copied.stat().st_mtime_ns if copied.exists() else COPIED.get(copied) != changed.st_mtime_ns:
                replace_file(copied, path.read_bytes())
                os.utime(copied, ns=(changed.st_atime_ns, changed.st_mtime_ns))
            COPIED[copied] = changed.st_mtime_ns
        except OSError:
            pass


class MockAgents:
    """假的平台上的 agent 和 App。再登入一次時還在。

    ready：每個 Space 一開始就有 READY_AGENTS。case：CASES 的一種，或空的。"""

    def __init__(self, ready: bool = False, case: str = ""):
        self.ready, self.case = ready, case
        self.asked_auth = False         # need_auth：第一次登入時還沒授權
        self.lost: set[str] = set()     # not_sure：建立時斷線過的平台名字
        self.no_answer = False          # not_sure：下一次找它時也沒有回答
        self._filled: set[int] = set()  # 已經有 READY_AGENTS 的 Space
        self._given: set[int] = set()   # READY_AGENTS 的編號
        self._changed: set[int] = set()   # changed：組員改過的
        self._filling = threading.RLock()
        self.agents: dict[int, dict] = {}   # 每一個都有 "space"
        self.apps: dict[int, dict] = {}
        self._last = FIRST_NUMBER - 1   # 刪掉的編號不再用
        self._lock = threading.Lock()

    def add(self, items: dict[int, dict], new: dict) -> int:
        with self._lock:
            number = self._last = self._last + 1
            items[number] = {**new, "id": number}
            return number

    def fill(self, space_id: int) -> None:
        """第一次用到這個 Space 時，放進 READY_AGENTS。"""
        with self._filling:
            if not self.ready or space_id in self._filled:
                return
            self._filled.add(space_id)
            more = [(f"helper_{n:02}", f"第 {n} 號小幫手", n % 3 != 0, {})
                    for n in range(1, MANY - len(READY_AGENTS) + 1)] if self.case == "many" else []
            numbers = {}
            for name, description, has_app, fields in READY_AGENTS + more:
                number = numbers[name] = self.add(self.agents, {
                    "space": space_id, "type": "llm", "name": name, "description": description,
                    "instruction": f"你的工作：{description}。", **copy.deepcopy(fields)})
                if has_app:
                    self.add(self.apps, {"space": space_id, "name": name, "description": description,
                                         "parent_agent_id": number})
            self.agents[numbers[GROUP]]["sub_agent"] = [{"id": numbers["city_guide"]}]
            self._given |= set(numbers.values())

    def made_here(self, space_id: int) -> list[dict]:
        """不是一開始就有的 agent。"""
        return [agent for number, agent in list(self.agents.items())
                if agent["space"] == space_id and number not in self._given]

    def change_like_a_member(self, space_id: int) -> None:
        """changed：組員在平台改了個性。每個 agent 只改一次，而且要已經可以聊天，所以不會在建立到一半時改。"""
        parents = {app.get("parent_agent_id") for app in list(self.apps.values())}
        for agent in self.made_here(space_id):
            if agent["id"] in parents and agent["id"] not in self._changed:
                self._changed.add(agent["id"])
                agent["instruction"] += "\n每次回答都要說一個笑話。"

    @staticmethod
    def find(items: dict[int, dict], space_id: int, number: int) -> dict:
        item = items.get(number)
        if item is None or item["space"] != space_id:
            raise NotFoundError("找不到（404）。", status=404)
        return copy.deepcopy(item)


def case_from_env() -> str:
    case = os.getenv("MITAC_MOCK_CASE", "").strip()
    if case and case not in CASES:
        print(f"\n  MITAC_MOCK_CASE 沒有「{case}」這一種。可以用：{'、'.join(CASES)}。")
        return ""
    return case


AGENTS = MockAgents(ready=True, case=case_from_env())


class MockSessions:
    """假的 Session 和回覆，只在記憶體。別的類別說哪些 agent 可以用（_check_app）。"""

    def __init__(self):
        # 形狀和平台的一樣：{id: {"id", "sessionName", "lastUpdateTime", "events", "app"}}
        self.sessions: dict[str, dict] = {}

    def _check_app(self, space_id, app_id) -> None:
        raise NotImplementedError

    def list_sessions(self, space_id, app_id) -> list[dict]:
        self._check_app(space_id, app_id)
        return session_list([s for s in self.sessions.values() if s["app"] == (space_id, app_id)])

    def _session(self, space_id, app_id, session_id: str) -> dict | None:
        """這個 App 的 Session。別的 App 的 Session 看不到，和平台一樣。"""
        s = self.sessions.get(session_id)
        return s if s and s["app"] == (space_id, app_id) else None

    def session_history(self, space_id, app_id, session_id: str) -> list[dict]:
        return chat_history((self._session(space_id, app_id, session_id) or {}).get("events", []))

    def create_session(self, space_id, app_id, name: str, session_id: str | None = None) -> str:
        self._check_app(space_id, app_id)
        sid = session_id or f"mock-{uuid.uuid4().hex[:8]}"
        self.sessions[sid] = {"id": sid, "sessionName": name, "lastUpdateTime": time.time(), "events": [],
                              "app": (space_id, app_id)}
        return sid

    def delete_images(self, space_id, app_id, session_id: str) -> bool:
        return True   # 圖片在 events 裡，跟著 Session 一起不見

    def delete_session(self, space_id, app_id, session_id: str) -> None:
        if self._session(space_id, app_id, session_id):
            del self.sessions[session_id]

    def _reply(self, s: dict | None, reply: str, text: str, stopped: threading.Event,
               after_stop: bool, tool: dict | None = None,
               use_tool: Callable[[str], None] = lambda text: None, images: Sequence[Image] = ()) -> Iterator[dict]:
        if text == QUESTION:   # 「測試連線」：只看清單，不新增筆記。模擬模式沒有 VansPod，所以不會接通
            yield tool_item(LIST_TOOL)
            yield delta_item("好")
            return
        asked = {"author": "user", "content": {"role": "user", "parts": kept_parts(message_parts(text, after_stop, images))}}
        if s is not None and images:   # 和平台一樣，停止後圖片還在。沒有圖片的訊息照舊，回答完才存
            s["events"].append(asked)
            s["lastUpdateTime"] = time.time()
        # agent 動態：先思考，再用工具，再思考，然後才回覆文字。沒有 tool 時不用工具。
        yield thinking_item()
        if stopped.wait(STEP_SECONDS * THINK_STEPS):
            return
        if tool:
            yield tool
            use_tool(text)
            if stopped.wait(STEP_SECONDS * THINK_STEPS):
                return
            yield thinking_item()
            if stopped.wait(STEP_SECONDS * THINK_STEPS):
                return
        for i in range(0, len(reply), 3):
            if stopped.wait(STEP_SECONDS):
                return   # 停止的回覆不存進 Session
            yield delta_item(reply[i:i + 3])
        if s is not None:
            s["events"] += [*([] if images else [asked]),
                            {"author": "mock_agent", "content": {"role": "model", "parts": [{"text": reply}]}}]
            s["lastUpdateTime"] = time.time()


def kept_parts(parts: list[dict]) -> list[dict]:
    """平台存下來的 parts：和送出的一樣，含停止後的提示。圖片的名字換成 camelCase，前面多一段文字。"""
    kept = []
    for number, part in enumerate(parts):
        image = part.get("inline_data")
        kept += [part] if image is None else [
            {"text": f'[Uploaded Artifact: "artifact_mock_{number}"]'},
            {"inlineData": {"mimeType": image["mime_type"], "data": image["data"]}}]
    return kept


class MockClient(MockSessions):
    def __init__(self, base_url: str, made: MockAgents | None = None, project_space: int | None = None):
        """project_space：專案的名單裡的 Space。它也在假的平台上，所以已經有名單的專案也可以試。"""
        super().__init__()
        self.base = base_url.rstrip("/") or "http://mock.local"
        self.made, self.project_space = made or MockAgents(), project_space
        self.email: str | None = None
        self.token: str | None = None
        self.user_id: str | None = None
        self.revoked: set[tuple[str, int]] = set()   # 撤銷過的授權：(組名, id)

    def login(self, email: str, password: str) -> str:
        self.email, self.token, self.user_id = email, "mock-token", "mock-user"
        if self.made.case == "need_auth" and not self.made.asked_auth:
            self.made.asked_auth = True
            self.revoked.add(("mcp", VANS_MCP))
        return self.user_id

    def check_connection(self, space_id: int, app_id: int) -> str:
        try:
            self._check_app(space_id, app_id)
        except (ForbiddenError, NotFoundError):
            return "app_missing"
        return "ok"

    def _check_app(self, space_id: int, app_id: int) -> None:
        """和平台一樣：不能用的 App 是 403，找不到的是 404。"""
        self._check_space(space_id)   # 不能用的 Space 也是 403
        if app_id == OTHER_APP:
            raise ForbiddenError("沒有權限（403）。")
        if app_id == DELETED_APP:
            raise NotFoundError("找不到（404）。")

    def list_spaces(self) -> list[dict]:
        spaces = [{"id": 1, "name": "模擬班級 Space"}, {"id": 2, "name": "模擬社團 Space"}]
        if self.project_space not in (None, 1, 2):
            spaces.append({"id": self.project_space, "name": "這個專案的 Space（模擬）"})
        return spaces

    def _check_space(self, space_id: int) -> None:
        if space_id not in [space["id"] for space in self.list_spaces()]:
            raise ForbiddenError("沒有權限（403）。", status=403)
        self.made.fill(space_id)

    def _check_right(self, space_id: int, step: str) -> None:
        self._check_space(space_id)
        if self.made.case == "no_right":
            raise ForbiddenError("沒有權限（403）。", status=403, details=details(step, 403, "Space admin required"))

    def list_apps(self, space_id: int, agent_id: int | None = None, name: str | None = None,
                  step: str = READ_BACK) -> list[dict]:
        self._check_space(space_id)
        if self.made.case == "changed" and agent_id is None and name is None:   # 「連線設定」讀整個 Space 時
            self.made.change_like_a_member(space_id)
        apps = [{"id": 10 + space_id, "name": f"我的 Agent（Space {space_id}）"},
                {"id": 20 + space_id, "name": "練習用 Agent"},
                *(app for app in list(self.made.apps.values()) if app["space"] == space_id)]
        return [app for app in apps if name in (None, app["name"]) and agent_id in (None, app.get("parent_agent_id"))]

    def list_apps_of(self, space_id: int, agent_id: int, step: str = CHECK_USE) -> tuple[list[dict], bool]:
        return self.list_apps(space_id, agent_id=agent_id), False

    # --- 建立 agent（shell/project_agents.py 用的那幾個）
    def get_space(self, space_id: int, step: str = CHECK_SPACE) -> dict:
        self._check_space(space_id)
        name = next(space["name"] for space in self.list_spaces() if space["id"] == space_id)
        model = {} if self.made.case == "no_model" \
            else {"default_llm_provider_id": 1, "default_llm_model_name": "mock-model"}
        return {"id": space_id, "name": name, **model}

    def list_agents(self, space_id: int, name: str | None = None, step: str = MAKE_AGENT) -> list[dict]:
        self._check_space(space_id)
        if self.made.case == "no_list":
            raise ForbiddenError("沒有權限（403）。", status=403, details=details(step, 403, "Space admin required"))
        if name and self.made.no_answer:
            self.made.no_answer = False
            raise NetworkError("沒有回答。", details=details(step, None))
        return [{key: agent[key] for key in ("id", "name", "description", "type", "template") if key in agent}
                for agent in list(self.made.agents.values())
                if agent["space"] == space_id and name in (None, agent["name"])]

    def list_all_agents(self, space_id: int, can_chat: bool = False, step: str = CHECK_SPACE) -> tuple[list[dict], bool]:
        parents = {app.get("parent_agent_id") for app in list(self.made.apps.values())}
        return [agent for agent in self.list_agents(space_id, step=step) if not can_chat or agent["id"] in parents], False

    def get_agent(self, space_id: int, agent_id: int, step: str = READ_BACK) -> dict:
        self._check_space(space_id)
        agent = self.made.find(self.made.agents, space_id, agent_id)
        if self.made.case == "used" and agent["name"] == GROUP:
            agent["sub_agent"] += [{"id": one["id"]} for one in self.made.made_here(space_id)]
        return agent

    def create_agent(self, space_id: int, name: str, description: str, instruction: str,
                     provider_id: int | None = None, model_name: str | None = None, step: str = MAKE_AGENT) -> int:
        self._check_right(space_id, step)
        number = self.made.add(self.made.agents, {"space": space_id, "type": "llm", "name": name,
                                                  "description": description, "instruction": instruction})
        if self.made.case == "not_sure" and name not in self.made.lost:   # 平台做好了，但是回答沒有送到
            self.made.lost.add(name)
            self.made.no_answer = True
            raise NetworkError("沒有回答。", details=details(step, None))
        return number

    def update_agent(self, space_id: int, agent_id: int, step: str = UPDATE_AGENT, **fields) -> None:
        self._check_right(space_id, step)
        self.get_agent(space_id, agent_id)
        self.made.agents[agent_id].update(copy.deepcopy(fields))

    def delete_agent(self, space_id: int, agent_id: int, step: str = DELETE_AGENT) -> None:
        self._check_right(space_id, step)
        self.get_agent(space_id, agent_id)
        if self.list_apps(space_id, agent_id=agent_id):
            raise MitacError("還有人用它。", status=409)
        del self.made.agents[agent_id]

    def unhealthy_in(self, space_id: int) -> set[int]:
        """從一開始就知道，所以清單馬上有三種燈號。真的平台要等視窗檢查過才知道。"""
        return {number for number, agent in list(self.made.agents.items()) if agent["space"] == space_id and not self._can_chat(agent)}

    def remember_health(self, space_id: int, agent_id: int, healthy: bool) -> None:
        """不用記：unhealthy_in() 每次都重新看。"""

    @staticmethod
    def _can_chat(agent: dict) -> bool:
        return agent["name"] != UNHEALTHY and agent.get("provider_id") in (None, *PROVIDERS)

    def agent_is_healthy(self, space_id: int, agent_id: int, step: str = ADD_TOOLS) -> bool:
        return self._can_chat(self.get_agent(space_id, agent_id))

    def get_app(self, space_id: int, app_id: int, step: str = READ_BACK) -> dict:
        if app_id < FIRST_NUMBER:   # 不是在這裡建立的，例如舊專案 .env 裡的 App。它沒有 agent
            self._check_app(space_id, app_id)
            return next((app for app in self.list_apps(space_id) if app["id"] == app_id),
                        {"id": app_id, "name": "這個專案的 agent（模擬）"})
        app = self.made.find(self.made.apps, space_id, app_id)
        parent = app.get("parent_agent_id")
        return {**app, "agents": [] if parent is None else [{"id": parent}]}

    def parent_agent(self, space_id: int, app_id: int, step: str = READ_BACK) -> dict:
        return self.get_agent(space_id, self.get_app(space_id, app_id).get("parent_agent_id"))

    def create_app(self, space_id: int, name: str, description: str, step: str = MAKE_APP) -> int:
        self._check_right(space_id, step)
        return self.made.add(self.made.apps, {"space": space_id, "name": name, "description": description})

    def delete_app(self, space_id: int, app_id: int, step: str = MAKE_APP) -> None:
        self._check_right(space_id, step)
        self.get_app(space_id, app_id)
        del self.made.apps[app_id]

    def attach_agent(self, space_id: int, app_id: int, agent_id: int, step: str = ATTACH) -> None:
        self._check_right(space_id, step)
        self.get_app(space_id, app_id), self.get_agent(space_id, agent_id)
        self.made.apps[app_id]["parent_agent_id"] = agent_id

    def detach_agents(self, space_id: int, app_id: int, step: str = DELETE_AGENT) -> None:
        self._check_right(space_id, step)
        self.get_app(space_id, app_id)
        self.made.apps[app_id].pop("parent_agent_id", None)

    def list_providers(self, space_id: int) -> list[dict]:
        self._check_space(space_id)
        return [{"id": number, "name": name, "type": "ollama"} for number, (name, _models) in PROVIDERS.items()]

    def read_provider(self, space_id: int, provider_id: int) -> dict:
        found = next((one for one in self.list_providers(space_id) if one["id"] == provider_id), None)
        if found is None:
            raise NotFoundError("找不到（404）。", status=404, details=details(READ_PROVIDERS, 404))
        return {**found, "models": list(PROVIDERS[provider_id][1])}

    def list_mcp_servers(self, space_id: int, step: str = READ_TOOLS) -> list[dict]:
        self._check_space(space_id)
        return [{"id": VANS_MCP, "mcp_name": "vans-mcp（模擬）", "url": f"https://{VANS_MCP_HOST}/mcp"},
                {"id": 4, "mcp_name": "stage-files（模擬）", "url": "http://mock.local/mcp"}]

    def list_mcp_tools(self, space_id: int, mcp_id: int, step: str = READ_TOOLS) -> list[str]:
        return [tool["name"] for tool in self.read_mcp_tools(space_id, mcp_id, step)]

    def read_mcp_tools(self, space_id: int, mcp_id: int, step: str = READ_TOOLS) -> list[dict]:
        if not self._connected(space_id, "mcp", mcp_id):
            raise MitacError("還沒有授權。", status=428, details=details(step, 428, "authorization required"))
        return [{"name": name, "about": about} for name, about in MCP_TOOLS]

    def list_connectable(self, space_id: int) -> dict:
        data = {"w1": [{"server_id": 5, "server_name": "Google Calendar API（模擬）", "connected": False}],
                "mcp": [{"server_id": VANS_MCP, "server_name": "vans-mcp（模擬）", "connected": True},
                        {"server_id": 4, "server_name": "stage-files（模擬）", "connected": False}]}
        for group, items in data.items():
            for item in items:
                item["connected"] = item["connected"] and (group, item["server_id"]) not in self.revoked
        return data

    def revoke(self, kind: str, item_id: int) -> None:
        self.revoked.add((AUTH_KINDS[kind][0], item_id))

    # 有授權記錄的就當作能用；沒有的回「要授權」，和平台一樣。
    def _connected(self, space_id: int, kind: str, item_id: int) -> bool:
        return any(s["server_id"] == item_id and s["connected"] for s in self.list_connectable(space_id)[kind])

    def check_mcp(self, space_id: int, mcp_id: int) -> dict:
        return {"kind": "healthy" if self._connected(space_id, "mcp", mcp_id) else "credential_required"}

    def check_api(self, space_id: int, server_id: int) -> dict:
        return {"kind": "healthy" if self._connected(space_id, "w1", server_id) else "credential_required"}

    def run_sse(self, space_id: int, app_id: int, session_id: str, text: str,
                after_stop: bool = False, images: Sequence[Image] = ()) -> ReplyStream:
        stopped = threading.Event()   # close() sets it, so a wait ends at once
        agent = self.made.agents.get(self.made.apps.get(app_id, {}).get("parent_agent_id"))
        s = self._session(space_id, app_id, session_id)
        reply = PRACTICE_REPLY if app_id == 20 + space_id else CANNED_REPLY
        if agent:
            reply = f"你好！我是「{names_of(agent)[0]}」（現在是模擬模式，所以我只會說這一句）。"
        # 這裡建立的 agent 不新增筆記：試著建立 agent 時，專案的檔案一個都不變。
        # 不執行 tools/add_note.py，直接新增一筆 note
        uses = {} if agent else {"tool": tool_item(MOCK_TOOL, MOCK_TOOL_NAME), "use_tool": add_note}
        return ReplyStream(self._reply(s, reply, text, stopped, after_stop, images=images, **uses), stopped.set)


def details(step: str, status: int | None, says: str = "") -> dict:
    """「詳細內容」，和平台的一樣。"""
    return {"step": step, "status": status, "error_type": None, "platform_says": says}


def add_note(text: str) -> None:
    """Add one row to notes through the database module, as tools/add_note.py does."""
    stamp = datetime.now().strftime("%H:%M:%S")
    try:
        db.run("INSERT INTO notes (text) VALUES (?)", [f"模擬 agent 在 {stamp} 收到：{text[:30]}"], stage=db.STAGE)
    except db.DbError:
        pass   # 例如學生刪掉了 notes 資料表：模擬回覆照樣完成


__all__ = ["MockClient"]
