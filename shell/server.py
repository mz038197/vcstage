"""殼層（後端）：FastAPI 路由。可以改；改完重新執行 uv run app 才會生效。

啟動：uv run app      （選項：--host 0.0.0.0、--port 8790、--no-browser）
密碼和 token 只放在記憶體（STATE），不寫檔。.env 只寫 Base URL、Email 和空白的 VCR_API_KEY（shell/env_key.py）。
這個專案的 agent 寫在 agents.json（shell/agent_list.py）。
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import shutil
import sys
import threading
import uuid
import webbrowser
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager, contextmanager
from dataclasses import replace
from pathlib import Path
from typing import Any

import uvicorn
from dotenv import load_dotenv, set_key
from fastapi import FastAPI, HTTPException, Request, Response, WebSocket
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, field_validator

from . import (agent_command, agent_details, agent_files, agent_list, agent_source, agent_window, agents_that_stay, chat_images,
               ai_call, ai_captions, ai_interpret, ai_listen, ai_speak,
               chat_partner, db, env_key, look, my_tools,
               my_tools_page, page_hint,
               page_agent_list, page_question, my_tools_elsewhere, own_agents, page_question_cleanup, peas_agents, peas_chat, peas_chat_images, peas_client,
               peas_commands, peas_docs,
               peas_install, peas_model, peas_page, project_agents_list, router_link, router_models,
               space_agents, ai_decide, refused_images)
from .agent_work import Stop
from .ai import AiError
from .ai_access import Access
from .answering import Answering
from .chat_source import ApiError, ChatSource, Ids, no_agent
from .mitac import (AUTH_KINDS, AuthError, ForbiddenError, MitacClient, MitacError, NetworkError,
                    NotFoundError, auth_state, chat_history, connect_links)
from .my_tool_calls import MyToolCalls
from .page_agents import Found, PageAgents
from .page_question import PAGE_PREFIX, PageLeft, PageQuestionError, WaitingPage
from .peas import peas_images
from .project_agents import ProjectAgents
from .stage_version import QuestionHold, StageVersion
from .this_computer import ThisComputerOnly
from .tool_connection import ToolConnection

ROOT = Path(__file__).resolve().parent.parent
STATIC = Path(__file__).resolve().parent / "static"
STAGE = ROOT / "stage"
ENV_FILE = ROOT / ".env"
AGENTS_FILE = ROOT / "agents.json"
DEFAULT_PORT = 8790
POLL_SECONDS = 1.0
PEAS_CLOSED: str | None = None   # why nobody can choose PEAS in this version, or None

load_dotenv(ENV_FILE)
MOCK = os.getenv("MITAC_MOCK") == "1"  # 模擬模式


def make_client(base_url: str):
    if MOCK:  # 模擬模式
        from . import mock
        return mock.MockClient(base_url, mock.AGENTS, project_space())
    return MitacClient(base_url)


class State:
    """全部只在記憶體。伺服器重啟後 client 會是 None，前端要請學生再輸入密碼。"""

    client = None
    chat_session: str | None = None
    chat_session_app: tuple | None = None   # (chat_session, the ids of its App): another App drops the Session
    # 停止 (docs/adr/0005). The browser gives each reply in the Session a reply_id, and 停止 sends the same id.
    # Not the settings test: it has no reply_id.
    reply: tuple[str, object] | None = None   # (reply_id, reply stream) of the reply that runs now
    ended_reply: tuple[str, object] | None = None   # the last reply that ended: its 停止 can come after its end
    refused_messages = refused_images.RefusedMessages()   # the messages that the next one takes out of their Session on Agent Builder
    messages: int = 0   # how many messages of the chat on the right have no complete answer yet (see MessageAnswered)
    stopped_reply: str | None = None   # a 停止 that came before its reply stream started
    tools_page: my_tools_page.PagePort | None = None   # the 我的工具 page (docs/adr/0009)
    tools_page_problem: str = "「我的工具」的畫面沒有啟動。"   # what the menu shows when there is no tools_page
    tool_port: object | None = None   # the open tool port of 我的工具 (tool_port.ToolPort), or None
    tool_port_problem: str = ""   # why there is none
    peas: object | None = None   # the client of PEAS (chat_source.ChatClient). It keeps its chats after a change of the source
    peas_packages: peas_install.PeasInstall = peas_install.PeasInstall()   # the packages of PEAS (docs/adr/0014)
    agents: ProjectAgents | None = None   # 建立, 修改 and so on (docs/adr/0010)
    peas_agents: peas_agents.PeasAgents | None = None   # the same for PEAS (docs/adr/0014)
    commands: agent_command.Commands | None = None   # what the Coding Agent asks with shell/agent.py
    agent_window: agent_window.WindowPort | None = None   # the 確認視窗
    router_link = router_link.RouterLink()   # 連結 of vans-mcp. Its return needs the port of agent_window
    router_link_problem: str = "現在還不能連結。請過一下再試。"   # why nobody can press 連結 here, "" when it works
    agent_window_problem: str = "「建立 agent」的視窗沒有啟動。"   # what step 2 shows when there is no agent_window


STATE = State()
SPACE_MEMORY = space_agents.Memory()   # what the platform said about the agents of the Space, for step 2
PAGE_HINT = page_hint.PageHint()   # 「這個網頁需要…」 on the right
MY_TOOL_CALLS = MyToolCalls()   # 停止 tells it which calls it ended, and the tool port refuses them
ANSWERING = Answering()   # the Apps that answer the chat, a page or a test now: nobody can delete their agent
PEAS_LOCK = threading.Lock()   # for STATE.peas
REPLY_LOCK = threading.Lock()   # for STATE.reply, STATE.stopped_reply and STATE.messages


def env(name: str) -> str:
    return os.getenv(name, "").strip()


def save_env(**values) -> None:
    if not MOCK:   # 模擬模式: only in the memory, so the real address and Email stay in the file
        ENV_FILE.touch(exist_ok=True)
    for key, value in values.items():
        if not MOCK:
            set_key(str(ENV_FILE), key, str(value), quote_mode="never")
        os.environ[key] = str(value)


def require_client():
    if not STATE.client or not STATE.client.token:
        raise HTTPException(401, "尚未登入，請打開右邊的「連線設定」登入。")
    return STATE.client


def this_place() -> agent_files.Place:
    """The platform, the account and the project folder of this moment."""
    return agent_files.Place(env("MITAC_BASE_URL"), env("MITAC_EMAIL"), AGENTS_FILE.parent)


def chat_agent(agents: dict, remember: bool = True) -> dict | None:
    """The 聊天對象: the agent of the chat on the right, its connection state and its tests, or None (chat_partner.find)."""
    return chat_partner.find(this_place(), agents, remember and bool(STATE.client and STATE.client.token),
                             lambda: rows_from_files(agents))


def rows_from_files(agents: dict) -> list[dict]:
    """The list of step 2 as the files say, or [] when another program has made-agents.json."""
    try:
        return project_agents_list.from_files(this_place(), agents, pages_now())
    except OSError:
        return []


def require_ids() -> tuple[int, int]:
    """The Space and the App of the agent of the chat. Each call reads agents.json again."""
    agents = read_agents()
    if agents is None:
        return old_project_ids()
    agent = chat_agent(agents)
    if agent is None:
        raise no_agent()
    if agent["state"] == chat_partner.GONE:
        raise partner_gone(400, agent["name"])
    if agent["app_id"] is None:
        raise HTTPException(400, f"「{agent['name']}」還不能聊天。請打開「連線設定」，看第 2 步的說明。")
    return agents["space_id"], agent["app_id"]


def old_project_ids() -> tuple[int, int]:
    """The Space and the App in .env, for an old project with no agent 名單."""
    space, app_id = env("MITAC_SPACE_ID"), env("MITAC_APP_ID")
    if not space or not app_id:
        raise no_agent()
    return int(space), int(app_id)


def require_space() -> int:
    """The Space of the project. It needs no agent."""
    agents = read_agents()
    space = agents["space_id"] if agents else env("MITAC_SPACE_ID")
    if not space:
        raise HTTPException(400, "還沒有選 Space，請打開「連線設定」完成第 2 步。")
    return int(space)


def project_space() -> int | None:
    """模擬模式: the Space of the project, or None."""
    try:
        return require_space()
    except (HTTPException, ValueError):
        return None


def read_agents() -> dict | None:
    """The agent 名單, or None when the project has none. A broken one is a 400, and .env does not take its place."""
    try:
        return agent_list.load(AGENTS_FILE)
    except agent_list.BrokenFile as e:
        raise HTTPException(400, f"agent 名單（agents.json）壞了：{e}。請打開「連線設定」。")


def partner_gone(status: int, name: str, details: dict | None = None) -> ApiError:
    """The student cannot chat with this agent any more, and must choose another one. VCStage never does that."""
    reason = f"你的帳號看不到「{name}」。" if status == 403 else f"「{name}」不在了。"
    return ApiError(status, f"{reason}請換一個人聊，或打開「連線設定」。", "partner_gone", details)


def chat_problem(status: int, details: dict | None = None) -> ApiError:
    """Why the agent of the chat does not work, when the platform answered 403 or 404 for its App."""
    try:
        agents = agent_list.load(AGENTS_FILE)
    except agent_list.BrokenFile:   # it broke after the call started
        agents = None
    agent = chat_agent(agents) if agents else None
    if agent:
        return partner_gone(status, agent["name"], details)
    # an old project with no agent 名單, or the list broke after the call started
    reason = "你的帳號看不到現在的 agent" if status == 403 else "平台上找不到現在的 agent"
    return ApiError(status, f"{reason}，請換一個人聊，或打開「連線設定」。", details=details)


def call_chat(source: ChatSource, fn, *args):
    """call() for a call where a 403 or a 404 can only mean the App of the agent of the chat, not one Session."""
    try:
        return call_source(source, fn, *args)
    except HTTPException as e:
        if e.status_code not in (403, 404):
            raise
        raise source.problem(e.status_code, getattr(e, "details", None))


def apps_of_project() -> list[tuple[int, int]]:
    """The Space and the App of each agent in the agent 名單 and of the 聊天對象 (測試連線 also makes temporary
    Sessions), or the one App of .env when there is no list."""
    agents = read_agents()
    if agents is None:
        return [old_project_ids()]
    found = [*agents["agents"], *filter(None, [chat_agent(agents)])]
    return list(dict.fromkeys((agents["space_id"], agent["app_id"]) for agent in found if agent["app_id"] is not None))


def chat_ids(source: ChatSource) -> Ids:
    """The agent of the chat on the right. It drops the open Session when the chat has another agent or App now."""
    ids = source.ids()
    session_id, session_ids = STATE.chat_session_app or (None, None)
    if session_id == STATE.chat_session and session_ids != ids:
        STATE.chat_session = None
    return ids


def use_session(session_id: str, ids: Ids) -> None:
    STATE.chat_session, STATE.chat_session_app = session_id, (session_id, ids)


def call(fn, *args):
    """把 MitacError 轉成 HTTP 錯誤。401 時清掉記憶體裡的登入狀態。"""
    return call_source(AGENT_BUILDER, fn, *args)


def call_source(source: ChatSource, fn, *args):
    """The same as call(), for a client of this source."""
    try:
        return fn(*args)
    except AuthError as e:
        source.login_ended()
        raise ApiError(401, str(e), details=e.details)
    except MitacError as e:
        status = {ForbiddenError: 403, NotFoundError: 404, NetworkError: 502}.get(type(e), 500)
        raise ApiError(status, str(e), details=e.details)


class AgentBuilderChat:
    """The chat with a Remote Agent (chat_source.ChatSource)."""

    IMAGES_REFUSED = "agent 沒有回答。這個模型可能看不懂圖片。請問老師。"   # not each student can change the model there
    KEEPS_REFUSED = True

    def client(self):
        return require_client()

    def ids(self) -> Ids:
        return require_ids()

    def status(self) -> dict:
        c, list_error, agent, space, app_id, none, partner = STATE.client, None, "", "", "", False, None
        try:
            agents = read_agents()
            if agents is None:   # an old project, or a new one
                space, app_id = env("MITAC_SPACE_ID"), env("MITAC_APP_ID")
                none = not (space and app_id)
            else:
                space, chosen = agents["space_id"], chat_agent(agents)
                agent, app_id, none = (chosen["name"], chosen["app_id"], False) if chosen else ("", "", True)
                partner = chosen and chosen["state"]
                if partner == chat_partner.GONE:
                    app_id = ""
        except HTTPException as e:
            list_error = e.detail
        return {
            "logged_in": bool(c and c.token),
            "base_url": env("MITAC_BASE_URL"),
            "email": env("MITAC_EMAIL"),
            "space_id": str(space),
            "app_id": "" if app_id is None else str(app_id),
            "agent": agent,   # the name of the agent of the chat, "" without an agent 名單
            "partner": partner,   # ok | gone | replaced (chat_partner.find), or None
            "no_agent": none,   # nobody to chat with: the right side says what to do
            "list_error": list_error,   # why agents.json cannot be used, or None
        }

    def connection(self) -> str:
        c = STATE.client
        if not (c and c.token):
            return "setup"
        try:
            space, app_id = require_ids()
        except HTTPException as e:   # no agent, a 聊天對象 that is gone, an agent with no App, or a broken agent 名單
            return {"no_agent": "no_agent", "partner_gone": "app_missing"}.get(getattr(e, "code", None), "setup")
        state = c.check_connection(space, app_id)
        if state == "relogin":
            self.login_ended()
        return state

    def people(self) -> dict:
        agents = read_agents()
        if agents is None:   # an old project: the App of .env, without a name
            return {"partner": None, "agents": []}
        return {"partner": chat_agent(agents), "agents": menu_of_the_chat(agents)}

    def problem(self, status: int, details: dict | None = None) -> ApiError:
        return chat_problem(status, details)

    def login_ended(self) -> None:
        STATE.client, STATE.chat_session = None, None


AGENT_BUILDER = AgentBuilderChat()


def chat_source() -> ChatSource:
    """The source of this project. An entry asks only one time: the choice can change while it runs."""
    root = AGENTS_FILE.parent
    if agent_source.load(root).id != agent_source.PEAS:
        return AGENT_BUILDER
    if not MOCK:
        why = why_peas_cannot_run()
        return peas_chat.PeasChat(root, None if why else peas(make_real_peas), closed=why or "", needs_link=True)
    from . import mock_peas   # 模擬模式
    return peas_chat.PeasChat(root, peas(mock_peas.MockPeas), mock_peas.PRACTICE)


def why_peas_cannot_run() -> str | None:
    """Why no PEAS agent can answer on this computer, or None. The chat, a 網頁提問 and the Coding Agent get the same reason.
    The windows ask why_peas_is_closed(): to make or change an agent, the packages are not necessary."""
    if MOCK:
        return None
    return peas_chat.CLOSED if PEAS_CLOSED else peas_install.python(AGENTS_FILE.parent)[1]


def link_problem() -> str | None:
    """Why the linked key does not work, or None. 模擬模式 links nothing."""
    return None if MOCK else router_link.linked_key(AGENTS_FILE.parent).problem


def peas(make):
    """The one client of PEAS. It has the chats and the running program. make: its class or a function that makes it, for the first call."""
    with PEAS_LOCK:
        if STATE.peas is None:
            STATE.peas = make(lambda: AGENTS_FILE.parent)
        return STATE.peas


def make_real_peas(root) -> peas_client.RealPeas:
    return peas_client.RealPeas(root, my_tools_port)


def my_tools_port() -> tuple:
    """The open tool port of now, or None and why it did not open."""
    return STATE.tool_port, STATE.tool_port_problem


def close_peas() -> None:
    """VCStage closes. A second call does nothing."""
    with PEAS_LOCK:
        client, STATE.peas = STATE.peas, None
    if isinstance(client, peas_client.RealPeas):
        client.close()


def closed_sources() -> dict[str, str]:
    """The sources that the student cannot choose now, and why."""
    return {} if MOCK or not PEAS_CLOSED else {agent_source.PEAS: PEAS_CLOSED}


def needs_peas_packages() -> bool:
    """模擬模式 has a PEAS of its own, and it installs nothing."""
    return not MOCK and not PEAS_CLOSED


def switch_to_peas() -> None:
    """The installation is complete: now the project gets the source that the student chose."""
    with no_reply():
        if STATE.peas_packages.wanted:   # not when the student chose Agent Builder in the meantime
            agent_source.choose(AGENTS_FILE.parent, agent_source.PEAS, closed_sources())
    check_project_files()


def uses_agent_builder() -> bool:
    return chat_source() is AGENT_BUILDER


# --- stage watcher: poll mtimes, bump a version number when anything changes.
# The watcher polls about once a second. After an agent reply the page also asks
# /api/stage/check, which looks at stage/ at once. Both share one version number,
# so the page shows each change once, whichever report comes first.
# During a 網頁提問 the new number waits (stage_version.py).
STAGE_VERSION = StageVersion()
STAGE_LAST: dict = {}
STAGE_SEEN: set[str] = set()   # each file that was in a snapshot before
STAGE_LOCK = threading.Lock()


def stage_snapshot() -> dict:
    """The stage files, without app.db and its side files: a data change must not reload the page."""
    snap = {}
    database = db.database_file(STAGE)
    skip = {database} | {database.with_name(database.name + side) for side in ("-journal", "-wal", "-shm")}
    for p in STAGE.rglob("*"):
        try:
            if p in skip:
                continue
            if p.is_file():
                st = p.stat()
                snap[str(p)] = (st.st_mtime_ns, st.st_size)
        except OSError:
            pass
    return snap


def reload_snapshot() -> dict:
    """The stage files that make the stage load again. A change in stage/look/ does not: each window sees it by itself, and puts
    the new 外觀 on without a reload (look.version, static/js/look-live.js)."""
    look_folder = os.path.normcase(STAGE / look.FOLDER) + os.sep
    return {path: stamp for path, stamp in stage_snapshot().items() if not os.path.normcase(path).startswith(look_folder)}


def has_only_new_images(before: dict, now: dict) -> bool:
    """Is each difference a new image of an agent? One that was here before and comes back is a change."""
    return before.items() <= now.items() and all(
        path not in STAGE_SEEN and peas_images.is_saved(AGENTS_FILE.parent, Path(path), now[path]) for path in now.keys() - before.keys())


def check_stage() -> int:
    """Compare stage/ with the last snapshot. Bump the version when anything changed, but not for a new image that an agent
    saved: no page needs it yet, and a page that loads again loses what the student typed. Return the published version."""
    global STAGE_LAST
    with STAGE_LOCK:
        now = reload_snapshot()
        if now != STAGE_LAST:
            if not has_only_new_images(STAGE_LAST, now):
                STAGE_VERSION.files_changed()
            STAGE_SEEN.update(STAGE_LAST, now)
            STAGE_LAST = now
        return STAGE_VERSION.published()


# --- database watcher: the stage watcher skips app.db. A change of its change time
# (from the page, uv run db, the Remote Agent or an outside tool) bumps DB_VERSION,
# and the event stream sends db-change. The stage page redraws through db.watch, with no reload.
DB_VERSION = 0
DB_LAST: tuple | None = None
DB_LOCK = threading.Lock()


def db_snapshot() -> tuple | None:
    try:
        st = db.database_file(STAGE).stat()
        return (st.st_mtime_ns, st.st_size)
    except OSError:
        return None


def check_db(force: bool = False) -> int:
    """Compare app.db with the last snapshot. Bump the version when it changed, or when force is set."""
    global DB_VERSION, DB_LAST
    with DB_LOCK:
        now = db_snapshot()
        if force or now != DB_LAST:
            DB_LAST = now
            DB_VERSION += 1
        return DB_VERSION


# --- agents watcher: agents/, the agent 名單, the 聊天對象, which page asks which agent, the hint and 連結. A change bumps
# AGENTS_VERSION, and the event stream sends agents-change with only this number: classmates can read the stream.
# The right side then reads GET /api/project-agents. The stage does not reload (docs/design/make-agent.md, section 4.3).
PAGE_AGENTS = PageAgents()
AGENTS_VERSION = 0
AGENTS_LAST: tuple | None = None
AGENTS_LOCK = threading.Lock()


def pages_now() -> Found:
    """Which page asks which agent, from the files of this moment."""
    return PAGE_AGENTS.scan(STAGE, stage_snapshot())


def agents_snapshot() -> tuple:
    root, stamps = AGENTS_FILE.parent, {}
    # made-agents.json: a work that stopped half-way changes only this one, and its row has 繼續 then
    for path in (AGENTS_FILE, agent_source.path(root), agent_files.chat_path(root), peas_chat.chat_path(root),
                 peas_install.ready_path(root),
                 agent_files.made_path(root), *(root / "agents").glob("*")):
        try:
            st = path.stat()
            stamps[str(path)] = (st.st_mtime_ns, st.st_size)
        except OSError:
            pass
    return stamps, pages_now(), PAGE_HINT.number, window_request(), router_link.linked_key(root).state


def window_request() -> dict | None:
    """The window that the Coding Agent asked for (agent_command.Commands.request)."""
    return STATE.commands.request() if STATE.commands else None


def check_project_files() -> int:
    """Compare the files of the agents and the pages with the last snapshot. Bump the version when anything changed."""
    global AGENTS_VERSION, AGENTS_LAST
    with AGENTS_LOCK:
        copy_for_mock()
        now = agents_snapshot()
        if now != AGENTS_LAST:
            AGENTS_LAST = now
            AGENTS_VERSION += 1
        return AGENTS_VERSION


async def watch_stage() -> None:
    global STAGE_LAST, DB_LAST, AGENTS_LAST
    said: set[str] = set()

    async def look(read, before=None):
        """One failed look must not end the watcher, for example when a file goes away in this moment."""
        try:
            return await asyncio.to_thread(read)
        except Exception as error:
            text = f"{read.__name__}: {type(error).__name__}"
            if text not in said:   # each second would fill the terminal
                said.add(text)
                print(f"\n  現在看不到檔案的改變，等一下再試（{text}）。")
            return before
    STAGE_LAST = await look(reload_snapshot, STAGE_LAST)   # the start is version 0, no change
    DB_LAST = await look(db_snapshot)
    AGENTS_LAST = await look(agents_snapshot)
    while True:
        await asyncio.sleep(POLL_SECONDS)
        for check in (check_stage, check_db, check_project_files):
            await look(check)


@asynccontextmanager
async def lifespan(_app):
    task = asyncio.create_task(watch_stage())
    threading.Thread(target=peas_chat_images.remove_left_of_pages, args=(AGENTS_FILE.parent,), daemon=True).start()
    yield
    task.cancel()
    await asyncio.to_thread(close_peas)


class AnswerSent:
    """ASGI middleware: tells STAGE_VERSION when the response of a 網頁提問 was sent, also after an error.

    agent_ask cannot see this moment, because the response leaves after it returns."""

    def __init__(self, app):
        self._app = app

    async def __call__(self, scope, receive, send) -> None:
        if scope["type"] != "http" or scope["path"] != "/api/agent/ask":
            await self._app(scope, receive, send)
            return
        hold = QuestionHold(STAGE_VERSION)
        scope.setdefault("state", {})["hold"] = hold   # request.state.hold
        try:
            await self._app(scope, receive, send)
        finally:
            hold.answer_sent()


class MessageAnswered:
    """ASGI middleware: takes a message of the chat on the right out of STATE.messages when its answer ended,
    also after an error, or when the browser left before the reply stream started. The same for ANSWERING."""

    def __init__(self, app):
        self._app = app

    async def __call__(self, scope, receive, send) -> None:
        if scope["type"] != "http" or scope["path"] != "/api/chat":
            await self._app(scope, receive, send)
            return
        state = scope.setdefault("state", {})   # request.state
        try:
            await self._app(scope, receive, send)
        finally:
            if state.get("answering"):
                ANSWERING.end(*state["answering"])
            if state.get("message_counted"):
                with REPLY_LOCK:
                    STATE.messages -= 1


app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
app.add_middleware(AnswerSent)
app.add_middleware(MessageAnswered)
# Each entry below accepts only this computer, except the open list in this_computer.py (docs/adr/0007).
app.add_middleware(ThisComputerOnly)


class NoCacheStatic(StaticFiles):
    async def get_response(self, path, scope):
        resp = await super().get_response(path, scope)
        resp.headers["Cache-Control"] = "no-store"
        return resp


class LookNoCache(NoCacheStatic, look.LookStatic):
    """shell/static with the stylesheet, the name and the tab icon of the 外觀."""


class StageNoCache(NoCacheStatic, look.StageStatic):
    pass


app.mount("/static", LookNoCache(lambda: STAGE, directory=STATIC), name="static")
app.mount("/stage", StageNoCache(directory=STAGE, html=True), name="stage")


@app.get("/")
def index():
    return FileResponse(STATIC / "index.html", headers={"Cache-Control": "no-store"})


# --- the 外觀 (docs/adr/0023): what is wrong in its file. The rest is in /static/look.css, look-icon and look-name.json
@app.get("/api/look")
def look_problem():
    return look.read(STAGE).for_screen()


# --- status / settings
@app.get("/api/status")
def status():
    root = AGENTS_FILE.parent
    source = agent_source.for_screen(agent_source.load(root), closed_sources())
    install = STATE.peas_packages.for_screen(root) if needs_peas_packages() else None
    return {"mock": MOCK, "source": {**source, "install": install}, **chat_source().status()}


class SourceBody(BaseModel):
    source: str
    confirmed: bool = False   # the student read which agents do not work with PEAS


@app.post("/api/agent-source")
def choose_agent_source(body: SourceBody):
    """選 agent 來源 (docs/adr/0014). The agents, the 聊天對象 and the chats of the other source stay.
    installing: the packages of PEAS are not here yet. The source changes when they are."""
    root = AGENTS_FILE.parent
    with as_api_error(), no_reply():
        agent_source.check(body.source, closed_sources())
        if body.source == agent_source.PEAS != agent_source.load(root).id and not body.confirmed:
            ask_about_agents_that_stay()   # before the installation, which changes the source at its end
        if body.source == agent_source.PEAS and needs_peas_packages() and peas_install.python(root)[0] is None:
            STATE.peas_packages.start(root, switch_to_peas)
            return {"ok": True, "installing": True}
        STATE.peas_packages.forget()
        agent_source.choose(root, body.source, closed_sources())
    check_project_files()
    return {"ok": True, "installing": False}


def ask_about_agents_that_stay() -> None:
    """The code agents_stay is a question, with the agents. The next call has the answer: confirmed."""
    try:
        agents = agent_list.load(AGENTS_FILE)
    except agent_list.BrokenFile:
        raise agents_that_stay.list_is_broken()
    try:
        partner = chat_agent(agents, remember=False) if agents else None
        agents_that_stay.ask_first(this_place(), agents, pages_now(),
                                   partner if partner and partner["state"] != chat_partner.GONE else None,
                                   old_app() is not None)
    except OSError as e:
        raise ApiError(500, f"讀不到 .vcstage/made-agents.json（{e.strerror}）。請關掉正在使用它的程式，再試一次。")


@app.get("/api/connection")
def connection():
    """連線狀態：現在問一次平台和選好的 App。/api/status 只看記憶體，這裡才真的連線。"""
    return {"state": chat_source().connection()}


class LoginBody(BaseModel):
    base_url: str
    email: str
    password: str


@app.post("/api/login")
def login(body: LoginBody):
    base = body.base_url.strip().rstrip("/")
    if not base or not body.email.strip() or not body.password:
        raise HTTPException(400, "請填 Base URL、Email 和密碼。")
    client = make_client(base)
    call(client.login, body.email.strip(), body.password)
    STATE.client, STATE.chat_session = client, None
    SPACE_MEMORY.forget()
    PAGE_HINT.close()   # it was for the last login
    save_env(MITAC_BASE_URL=base, MITAC_EMAIL=body.email.strip())  # 不存密碼
    page_question_cleanup.start(client, apps_of_project)
    return {"ok": True}


@app.post("/api/logout")
def logout():
    # 「用別的帳號登入」：忘掉這個帳號。沒有 Email，對話框就不會要求舊帳號的密碼。
    # Base URL、Space、App 留著，換帳號時通常不變。
    STATE.client, STATE.chat_session = None, None
    SPACE_MEMORY.forget()
    save_env(MITAC_EMAIL="")
    return {"ok": True}


@app.get("/api/spaces")
def spaces():
    c = require_client()
    return {"spaces": call(c.list_spaces)}


def missing_app_state(client, space: int, app_id: int) -> str:
    """Why the App list of this account does not have this App (agent_details.why_missing). An old login ends."""
    return call(agent_details.why_missing, client, space, app_id)


# --- the agents of this project, and the 聊天對象 (docs/design/make-agent.md, sections 3, 4.3 and 11.5)
# These entries change nothing on the platform. 建立, 修改 and 繼續 are only on the port of the 確認視窗 (agent_window.py).
@app.get("/api/project-agents")
def project_agents():
    """The list in step 2, from the files only. error: why agents.json cannot be used, or None.
    window: the address of the 確認視窗, or the problem that stopped it. made: the last agent that it made, for 和它聊.
    pages: the pages that name no agent (project_agents_list.other_pages), or None with an error.
    needed: the hint of the newest page that nobody could answer, or None.
    limits: why some agents of the Space are maybe not in the list. The other agents of the Space are in agents since the
    last check of the platform.
    request: the window that the Coding Agent asked for, or None. Each tab opens it while its state is waiting.
    The order of agents: agents_order. no_answer: the platform did not answer."""
    if not uses_agent_builder():
        return peas_list()

    def from_files(place: agent_files.Place, found: dict | None, pages: Found) -> dict:
        listed = {"agents": project_agents_list.from_files(place, found, pages), "note": None}
        space = found["space_id"] if found else project_space()
        answer = SPACE_MEMORY.last(STATE.client, space)
        return with_space(listed, place, space, found, answer) if answer else listed
    return list_of_agents(from_files)


def peas_list() -> dict:
    """The same answer for PEAS: the agents that have an Agent 設定, and nothing of Agent Builder."""
    found = pages_now()
    rows = peas_agents.read_rows(AGENTS_FILE.parent, found)
    names = {"agents": [{"name": row.name} for row in rows if row.settings], "default": ""}
    return {"agents": [peas_agents.shown(row) for row in rows], "note": None, "details": None, "limits": [], "error": None,
            "no_answer": False, "pages": {**project_agents_list.other_pages(names, found), "unnamed": None},
            "needed": needed_from_peas(),
            "request": window_request(), "window": window_state(STATE.peas_agents)}


def with_space(listed: dict, place: agent_files.Place, space: int, found: dict | None,
               answer: space_agents.Answer) -> dict:
    """The one list of step 2: the agents of the project and the other ones of the Space."""
    work = [item for item in agent_files.all_work(place) if item.get("space_id") == space]
    client = STATE.client   # another thread can end the login
    return space_agents.one_list(answer, listed, work, client.unhealthy_in(space) if client else set())


@app.get("/api/project-agents/check")
def check_project_agents(opened: bool = False, again: bool = False):
    """The same list with what the platform says, also about the other agents of the Space (space_agents.one_list).
    note: the platform did not answer, or the Space is closed. It checks the health of no agent. It only knows what the
    last health check of the 確認視窗 said.

    The platform gets no question again while the answers are in the memory. opened: the student opened 連線設定, so
    answers of more than 60 seconds do not count. again: 再試一次."""
    if not uses_agent_builder():
        return peas_list()   # there is no platform to ask
    c = require_client()

    def checked(place: agent_files.Place, found: dict | None, pages: Found) -> dict:
        space = found["space_id"] if found else project_space()
        if space is None:
            return {"agents": project_agents_list.from_files(place, found, pages), "note": None}
        reads, (number, need) = space_reads(c, space, opened, again), PAGE_HINT.now()
        with ThreadPoolExecutor(max_workers=1) as pool:   # the project and the Space do not wait for each other
            pool.submit(reads.list_all_agents, space)
            listed = {"agents": project_agents_list.from_files(place, found, pages), "note": None} if found is None \
                else call(project_agents_list.with_platform, reads, place, found, missing_app_state, my_tool_titles(),
                          pages)
        if need and listed["note"] is None and page_hint.solved(need, listed["agents"]):
            PAGE_HINT.close(number)
        return with_space(listed, place, space, found, call(space_agents.ask, SPACE_MEMORY, reads, space))
    return list_of_agents(checked)


def space_reads(client, space: int, opened: bool = False, again: bool = False) -> space_agents.KeptReads:
    return SPACE_MEMORY.reads(client, space, last_work(), opened, again)


def last_work() -> dict | None:
    """After a new work of VCStage the platform can be different, so the kept answers do not count."""
    return STATE.agents.work()["last"] if STATE.agents else None


def read_space_again(client, space: int) -> space_agents.Space:
    """The command list always asks the platform. 連線設定 then shows the same."""
    return SPACE_MEMORY.refresh(client, space, last_work())


def my_tool_titles() -> list[str] | None:
    return agent_details.tool_titles(ROOT)


def needed_by_page(agents: dict | None) -> dict | None:
    """The hint 「這個網頁需要…」 for the right side (page_hint.shown) with its number, or None. A solved one goes away."""
    number, need = PAGE_HINT.now()
    if need is None or not (STATE.client and STATE.client.token):
        return None
    return with_number(page_hint.shown(need, this_place(), agents, old_app()), number, need.checked)


def needed_from_peas() -> dict | None:
    """The same for PEAS. It needs no login, and the files say all."""
    number, need = PAGE_HINT.now()
    return with_number(peas_page.shown(need, AGENTS_FILE.parent), number, False) if need else None


def with_number(hint: dict | None, number: int, ask_platform: bool) -> dict | None:
    if hint is None:
        PAGE_HINT.close(number)
        return None
    return {**hint, "number": number, "ask_platform": ask_platform}


def old_app() -> int | None:
    try:
        return old_project_ids()[1]
    except HTTPException:
        return None


class HintBody(BaseModel):
    number: int


@app.post("/api/project-agents/needed/close")
def close_hint(body: HintBody):
    """先不要. A newer hint stays."""
    PAGE_HINT.close(body.number)
    check_project_files()
    return {"ok": True}


# --- the Space of the agent 名單 (sections 11.1 and 11.2). Nothing on the platform changes.
class SpaceBody(BaseModel):
    space_id: int
    confirmed: bool = False     # 換過去: the student read that the agents must be connected again
    without_old: bool = False   # 繼續: the old project goes on without the agent of .env


@contextmanager
def no_reply():
    """Nobody answers now, and no message of the chat starts while this is open."""
    with REPLY_LOCK:
        if STATE.messages or STATE.reply is not None or ANSWERING.is_any():
            raise Stop("chat_running", "它正在回答。請等一下再換。")
        yield


@contextmanager
def as_api_error():
    """A Stop of ProjectAgents becomes the answer of an entry here."""
    try:
        yield
    except Stop as stop:
        status = {"not_logged_in": 401, "login_ended": 401, "old_project": 502, "not_written": 500, "list_broken": 400}
        raise ApiError(status.get(stop.code, 409), str(stop), stop.code, stop.details, stop.more)


def use_space(space_id: int, confirmed: bool = False, without_old: bool = False) -> None:
    """The codes agents_move and old_agent_gone are questions. The next call has the answer: confirmed, without_old."""
    with as_api_error():
        STATE.agents.choose_space(space_id, confirmed, without_old, no_reply())


@app.post("/api/project-agents/space")
def choose_space(body: SpaceBody):
    """選 Space. The names of the 名單 stay, and its agents must be connected again."""
    require_client()
    with as_api_error(), no_reply():   # before the questions
        pass
    use_space(body.space_id, body.confirmed, body.without_old)
    SPACE_MEMORY.forget()
    check_project_files()
    return {"ok": True}


class RebuildBody(BaseModel):
    space_id: int


@app.post("/api/project-agents/rebuild")
def rebuild_list(body: RebuildBody):
    """重新建立名單. backup: the name of the file with the broken text, or None when there was no file."""
    require_client()
    with as_api_error():
        backup = STATE.agents.rebuild(body.space_id)
    SPACE_MEMORY.forget()
    check_project_files()
    return {"ok": True, "backup": backup}


def old_project() -> tuple[int, int | None] | None:
    """The Space of .env, and the App of an old project."""
    space, app_id = env("MITAC_SPACE_ID"), env("MITAC_APP_ID")
    return (int(space), int(app_id) if app_id else None) if space else None


def forget_old_project() -> None:
    if env("MITAC_SPACE_ID") or env("MITAC_APP_ID"):
        try:
            save_env(MITAC_SPACE_ID="", MITAC_APP_ID="")
        except OSError:   # another program has .env. The next work tries again
            pass


def window_state(agents: ProjectAgents | peas_agents.PeasAgents | None) -> dict:
    """The part "window" of the list. agents: who does the work in it, for this source."""
    last = agents and agents.work()["last"] or {}
    return {"url": STATE.agent_window.url if STATE.agent_window else None,
            "problem": None if STATE.agent_window else STATE.agent_window_problem,
            "made": {"name": last["name"], "app_id": last["app_id"],
                     **({"in_space": True, "agent_id": last["agent_id"]} if last.get("in_space") else {})}
            if last.get("ok") else None}


def list_of_agents(read) -> dict:
    last, window = STATE.agents and STATE.agents.work()["last"] or {}, window_state(STATE.agents)
    try:
        found = read_agents()
    except HTTPException as e:
        return {"agents": [], "note": None, "details": None, "limits": [], "error": e.detail, "window": window,
                "no_answer": False, "pages": None, "needed": None, "request": window_request()}
    pages = pages_now()
    try:
        answer = {"details": None, "limits": [], "no_answer": False,
                  **read(this_place(), found, pages), "error": None, "window": window,
                  "pages": project_agents_list.other_pages(found, pages), "needed": needed_by_page(found),
                  "request": window_request()}
    except OSError as e:
        raise HTTPException(500, f"讀不到 .vcstage/made-agents.json（{e.strerror}）。請關掉正在使用它的程式，再試一次。")
    for agent in answer["agents"]:   # why the last work with this agent stopped, also after the window is closed
        if agent["file"] is None or agent["file"] != last.get("file"):
            continue
        stopped = agent["state"] in ("half", "half_updated", "half_deleted") and not last["ok"]
        if stopped:
            agent["notes"].append(last.get("reason") or last["message"])
        if stopped or agent["state"] == "tools_waiting" and last["ok"]:   # else no words of the row belong to the details
            agent["details"] = agent["details"] or last.get("details")
    return answer


def agents_for_command() -> dict:
    """The list for the command status, as the platform says now. Without a login (logged_in) only from the files.
    A Stop when the files cannot be read."""
    client = STATE.client

    def from_files(place: agent_files.Place, found: dict | None, pages: Found) -> dict:
        return {"agents": project_agents_list.from_files(place, found, pages), "note": None}

    def checked(place: agent_files.Place, found: dict | None, pages: Found) -> dict:
        return from_files(place, found, pages) if found is None else call(
            project_agents_list.with_platform, client, place, found, missing_app_state, my_tool_titles(), pages)
    try:
        if client and client.token:
            try:
                return {**list_of_agents(checked), "logged_in": True}
            except HTTPException as e:
                if e.status_code != 401:
                    raise
        return {**list_of_agents(from_files), "logged_in": False}
    except HTTPException as e:
        raise Stop("not_read", e.detail)


class UnnamedBody(BaseModel):
    name: str


@app.post("/api/project-agents/unnamed")
def choose_for_unnamed_pages(body: UnnamedBody):
    """改問別人: who the pages without a name ask. It changes only the default of the agent 名單."""
    require_client()

    def change(agents: dict | None) -> dict:
        chosen = agent_list.find(agents, body.name) if agents else None
        if chosen is None:
            raise ApiError(404, "這個專案沒有這個 agent 了。請再選一次。", "no_such_agent")
        if chosen["app_id"] is None:
            raise ApiError(409, f"「{chosen['name']}」還沒有接上，網頁問不到它。請選別的。", "not_connected")
        return {**agents, "default": chosen["name"]}
    try:
        agent_list.update(AGENTS_FILE, change)
    except agent_list.BadList as e:
        raise HTTPException(400, f"沒有改，因為 agents.json 壞了：{e}。請打開「連線設定」。")
    except OSError as e:
        raise ApiError(500, f"寫不了 agents.json（{e.strerror}）。請關掉正在使用這個檔案的程式，再試一次。", "not_written")
    return {"ok": True}


def forget_login(client) -> None:
    """The platform does not accept this login any more. The student can have a new one by now."""
    if STATE.client is client:
        STATE.client, STATE.chat_session = None, None


def start_agent_window(stage_port: int):
    """Open the 確認視窗 (docs/adr/0010). When it cannot start, step 2 says why; the stage opens anyway."""
    STATE.agents = agents = ProjectAgents(
        AGENTS_FILE.parent, client=lambda: STATE.client,
        old_project=old_project, login_ended=forget_login,
        pages=pages_now, is_answering=ANSWERING.is_busy, forget_old=forget_old_project,
        images_of=STATE.refused_messages.images_of)
    url = f"http://127.0.0.1:{stage_port}/"
    STATE.peas_agents = in_peas = make_peas_agents()
    peas = peas_commands.PeasCommands(in_peas, why_peas_cannot_run, link_problem, url)
    commands = agent_command.Commands(agents, agents_for_command, project_space, url,
                                      mock=MOCK, before=copy_for_mock, read_space=read_space_again,
                                      other_source=lambda requests: None if uses_agent_builder() else peas.commands(requests))

    def of_source(name: str):
        """The function of the source that the project uses now. A plan of the other one is too old then."""
        return lambda *given, **more: getattr(agents if uses_agent_builder() else in_peas, name)(*given, **more)
    STATE.agent_window = STATE.commands = None
    STATE.router_link_problem = ""
    try:
        # ROOT, not the copy of 模擬模式: the commands look for agent.key in the project
        STATE.agent_window = agent_window.start(ROOT, stage_port, agent_window.AgentWork(
            **{name: of_source(name) for name in ("plan", "answer", "models", "work")}), commands,
            returned=lambda query: STATE.router_link.finish(AGENTS_FILE.parent, query),
            docs_root=lambda: None if uses_agent_builder() else ROOT)   # as project_root of make_peas_agents()
        STATE.commands = commands
    except agent_window.AlreadyOpen as error:
        STATE.agent_window_problem, STATE.router_link_problem = str(error), router_link.ELSEWHERE
    except Exception as error:
        STATE.agent_window_problem = f"「建立 agent」的視窗沒有啟動：{error}"
        STATE.router_link_problem = f"現在不能連結，因為 VCStage 的一個連接埠沒有啟動：{error}"
    if STATE.agent_window is None:
        print(f"\n  {STATE.agent_window_problem}\n  舞台和對話照常能用。")
    return STATE.agent_window


def why_peas_is_closed() -> str | None:
    return closed_sources().get(agent_source.PEAS)


def make_peas_agents() -> peas_agents.PeasAgents:
    def partner() -> str | None:
        """The file of the 聊天對象, for the window of 刪除."""
        return (chat_source().people()["partner"] or {}).get("app_id")

    def delete_chats(file: str) -> None:
        try:
            client = chat_source().client()
        except ApiError as closed:   # for example, this computer does not have the packages of PEAS
            raise Stop("source_closed", f"{closed.detail}所以什麼都沒有刪。")
        client.delete_chats(peas_chat.PLACE, file)
        if STATE.chat_session_app and STATE.chat_session_app[1] == (peas_chat.PLACE, file):   # the open one is gone too
            STATE.chat_session = None

    @contextmanager
    def no_reply_of(file: str):
        with REPLY_LOCK:   # a message that comes now waits, and then its agent is gone
            if STATE.messages:
                raise Stop("chat_running", "右邊正在回答。請等它說完，再刪除。")
            if ANSWERING.is_busy(peas_chat.PLACE, {file}):   # a 網頁提問
                raise Stop("chat_running")
            yield

    def open_models() -> list[str]:
        return [router_models.AUTO] if MOCK else peas_model.open_with_link(AGENTS_FILE.parent)   # 模擬模式 asks nobody
    return peas_agents.PeasAgents(
        AGENTS_FILE.parent, pages_now, partner, delete_chats, no_reply_of, open_models, why_peas_is_closed,
        is_busy=lambda: bool(STATE.agents and STATE.agents.work()["running"]), my_tools_port=my_tools_port,
        link_problem=link_problem, project_root=ROOT)   # 模擬模式 has only a copy of the agents, without the Skills and the 參考資料


def copy_for_mock() -> None:
    if MOCK:   # 模擬模式: the Coding Agent writes in the project, and VCStage works with the copy
        from . import mock
        mock.copy_new_settings(ROOT, AGENTS_FILE.parent)


@app.get("/api/chat/partner")
def get_partner():
    """The 聊天對象, and each agent of the project. new: only when partner.state is replaced.
    why: why nobody can chat with this agent, as the files say, or None."""
    return chat_source().people()


def menu_of_the_chat(agents: dict) -> list[dict]:
    rows = rows_from_files(agents)
    if not rows:
        return [{**one, "why": None if one["app_id"] is not None else "現在不能聊天"}
                for one in chat_partner.everyone(AGENTS_FILE.parent, agents)]
    return [{"name": row["name"], "agent_id": row["agent_id"], "app_id": row["app_id"],
             "why": None if row["can_chat"] else row["label"] or "現在不能聊天"} for row in rows]


@app.get("/api/chat/partner/tools")
def partner_tools():
    """What the 聊天對象 finds with 我的工具 here: {"note": text or None}. Only for an agent of somewhere else.
    It asks the platform one time for this agent, when step 2 did not read it before."""
    if not uses_agent_builder():
        return {"note": None}
    c, agents = require_client(), read_agents()
    partner = chat_agent(agents) if agents else None
    if not partner or partner["state"] == chat_partner.GONE or partner["app_id"] is None:
        return {"note": None}
    records = agent_files.read_records(AGENTS_FILE.parent).values()
    if any(isinstance(record, dict) and chat_partner.same_agent(record, partner) for record in records):
        return {"note": None}   # this project made it, so its tools are here
    space, reads = agents["space_id"], space_reads(c, agents["space_id"])
    try:
        whole = call(reads.parent_agent, space, partner["app_id"]) if partner["agent_id"] is None \
            else call(reads.get_agent, space, partner["agent_id"])
    except HTTPException as e:
        if e.status_code == 401:
            raise
        return {"note": None}   # no guess
    return {"note": my_tools_elsewhere.note(my_tools_elsewhere.has_my_tools(whole), my_tool_titles())}


class PartnerBody(BaseModel):
    app_id: int | str | None = None   # a text for PEAS: the file of its Agent 設定
    name: str | None = None
    in_space: bool = False   # an agent of the Space that the project does not have: agent_id tells which one, or app_id when nobody knows it
    agent_id: int | None = None
    without_old: bool = False   # as in SpaceBody


@app.post("/api/chat/partner")
def set_partner(body: PartnerBody):
    """和它聊: it writes only .vcstage/chat.json. The next call of the chat drops the open Session (chat_ids)."""
    source = chat_source()
    if source is not AGENT_BUILDER:
        with REPLY_LOCK:
            refuse_during_reply()
            return {"ok": True, "partner": source.choose(body.app_id, body.name)}
    c = require_client()
    wanted, space = person_in_space(c, body) if body.in_space else (None, None)
    if wanted and read_agents() is None:   # the first 名單. The pages without a name still ask the old agent
        use_space(space, without_old=body.without_old)
    with REPLY_LOCK:   # a message counts from its start, so its agent cannot change
        refuse_during_reply()
        agents = read_agents()
        if not wanted and body.app_id is None:
            refuse_without_app(agents, body.name)
        try:
            if wanted:
                chosen = agents and agents["space_id"] == space and \
                    chat_partner.choose_from_space(this_place(), agents, wanted)
            else:
                chosen = agents and chat_partner.choose(this_place(), agents, body.app_id, body.name)
        except OSError as e:
            raise ApiError(500, f"寫不了 .vcstage/chat.json（{e.strerror}）。請關掉正在使用它的程式，再試一次。", "not_written")
    if not chosen:
        raise ApiError(404, "這個專案沒有這個 agent 了。請再選一次。", "no_such_agent")
    return {"ok": True, "partner": {**chosen, "state": chat_partner.OK}}


def refuse_without_app(agents: dict | None, name: str | None) -> None:
    """No App: nobody can chat with this agent now, and the menu of the chat does not offer it."""
    people = chat_partner.everyone(AGENTS_FILE.parent, agents) if agents else []
    if any(one["name"] == name and one["app_id"] is None for one in people):
        raise ApiError(409, f"「{name}」現在不能聊天。請到「連線設定」的第 2 步，看它要先做什麼。", "not_prepared")
    raise ApiError(404, "這個專案沒有這個 agent 了。請再選一次。", "no_such_agent")


def refuse_during_reply() -> None:
    if STATE.messages or STATE.reply is not None:
        raise ApiError(409, "它正在回答。等它說完，或先按「停止」，才能換人。", "chat_running")


def person_in_space(client, body: PartnerBody) -> tuple[dict, int]:
    """The agent of the Space that the student chose, as the platform says now, and its Space."""
    refuse_during_reply()
    space = require_space()
    found = call(space_agents.find_person, client, space, body.agent_id, body.app_id)
    if found is None:
        raise ApiError(409, "它還不能聊天，要先準備好。請再按一次「和它聊」。", "not_prepared")
    return found, space


@app.get("/api/oauth_links")
def oauth_links():
    """這個 Space 裡要授權的 MCP Server 和 API 工具，以及每一項的授權還能不能用。
    connected 只表示有授權記錄；state 來自實際檢查（docs/adr/0003）。API 工具的檢查會真的呼叫一個只讀的工具。"""
    c = require_client()
    space = require_space()
    try:
        data = call(c.list_connectable, space)
    except HTTPException as e:
        if e.status_code == 403:
            raise HTTPException(403, "這個帳號不是這個 Space 的成員，看不到要授權的工具。請問老師。")
        if e.status_code == 404:
            raise HTTPException(404, "找不到這個 Space。請回到第 2 步，重新選擇 Space 和 agent。")
        raise
    links = connect_links(c.base, data)
    checks = [(item, c.check_mcp if kind == "mcp" else c.check_api) for kind in links for item in links[kind]]
    if checks:
        with ThreadPoolExecutor(max_workers=8) as pool:
            results = list(pool.map(lambda ic: check_one(ic[1], space, ic[0]["id"]), checks))
        for (item, _), check in zip(checks, results):
            item["state"] = auth_state(item["connected"], check)
    return {"platform_url": c.base, **links}


class RevokeBody(BaseModel):
    kind: str   # "mcp" | "api"
    id: int


@app.post("/api/oauth_revoke")
def oauth_revoke(body: RevokeBody):
    """撤銷這個帳號對一項 MCP 工具或 API 工具的授權。之後要用這個工具，得再連結一次。"""
    c = require_client()
    if body.kind not in AUTH_KINDS:
        raise HTTPException(400, f"不認得的工具種類：{body.kind}。")
    call(c.revoke, body.kind, body.id)
    return {"ok": True}


# --- 連結 of vans-mcp for PEAS (docs/adr/0014). No answer has the key.
@app.get("/api/router-link")
def router_link_state():
    """state: ok | none | expired | unknown, after a question to the router. closed: why nobody can press 連結 here, or ""."""
    return {"state": router_link.NONE if MOCK else router_link.check(AGENTS_FILE.parent), "closed": STATE.router_link_problem}


@app.post("/api/router-link/start")
def start_router_link():
    """連結. url: the page of the router, for a new tab."""
    with as_api_error():
        if MOCK:
            raise Stop("mock", "模擬模式不用授權。")
        if "router_link" not in agent_source.FEATURES[agent_source.load(AGENTS_FILE.parent).id]:
            raise Stop("other_source", "這個專案的 agent 來源不是 PEAS，所以不用連結。")
        if STATE.agent_window is None:
            raise Stop("link_closed", STATE.router_link_problem)
        return {"url": STATE.router_link.start(STATE.agent_window.url.rstrip("/") + router_link.RETURN_PATH)}


@app.post("/api/router-link/revoke")
def revoke_router_link():
    """撤銷. It deletes only the key on this computer."""
    with as_api_error():
        STATE.router_link.revoke(AGENTS_FILE.parent)
    return {"ok": True}


def check_one(run_check, space: int, item_id: int) -> dict:
    """授權還能不能用（docs/adr/0003）。只有 401 會往外丟；其他問題都算「無法確認」。"""
    try:
        return call(run_check, space, item_id)
    except HTTPException as e:
        if e.status_code == 401:
            raise
    except Exception:   # 平台回了沒看過的格式：退回只看授權記錄，不讓第 3 步壞掉
        pass
    return {"kind": "cannot_check"}


# --- chat
# The platform gives the same 404 when only the Session is gone and when the App is deleted.
SESSION_OR_APP_GONE = ("找不到這個對話，也可能是這個 agent 已經不在了。請按「新對話」再試一次。"
                       "還是不行時，請換一個人聊。")


def sse_error(text: str, code: str, details: dict | None = None, failure: refused_images.Failure | None = None) -> str:
    """An error for the right side. details: the 詳細內容, or None. failure: what it means for a message with 圖片. None: the
    message did not get to the agent. Only the fields that say something go to the browser."""
    more = {} if failure is None else {"goes_back": failure.goes_back, "refused_gone": failure.refused_gone or None,
                                       "not_kept": failure.not_kept or None}
    return sse({"error": text, "code": code, **({"details": details} if details else {}),
                **{name: value for name, value in more.items() if value is not None}})


def sse(obj: dict) -> str:
    return f"data: {json.dumps(obj, ensure_ascii=False)}\n\n"


def chat_code(e: HTTPException) -> str:
    """The code of an error for the chat: partner_gone means that the student must choose another agent, and bad_images
    that nobody can send the 圖片 of this message."""
    code = getattr(e, "code", None)
    return code if code in ("partner_gone", "bad_images") else "config"


def session_or_agent_gone(source: ChatSource, client, space, app_id, throwaway: bool) -> tuple[str, str]:
    """(the text, the code) after a 404 for a message. The list of the Sessions tells if the agent is there. The
    Session of the settings test is new, so there only the agent can be gone."""
    status = 404
    if not throwaway:
        try:
            client.list_sessions(space, app_id)
            return SESSION_OR_APP_GONE, "config"
        except (ForbiddenError, NotFoundError) as e:
            status = 403 if isinstance(e, ForbiddenError) else 404
        except MitacError:   # nobody knows it
            return SESSION_OR_APP_GONE, "config"
    problem = source.problem(status)
    return problem.detail, chat_code(problem)


def usual_error(source: ChatSource, client, space, app_id, throwaway: bool, error: MitacError) -> tuple[str, str]:
    """(the text, the code) of an error for a message."""
    if isinstance(error, AuthError):
        return str(error), "auth"
    if isinstance(error, NetworkError):
        return str(error), "network"
    if isinstance(error, ForbiddenError):
        problem = source.problem(403)
        return problem.detail, chat_code(problem)
    if isinstance(error, NotFoundError):
        return session_or_agent_gone(source, client, space, app_id, throwaway)
    return str(error), "agent"


def for_browser(item: dict) -> dict:
    """The reply item with the text of its agent 動態, when the agent uses a 我的工具 or the 參考資料."""
    if item.get("activity") != "tool":
        return item
    shown = {"activity": "tool", "tool": item["tool"]}
    text = my_tools.activity_text(item["tool"], item.get("tool_name"), ROOT) or peas_docs.ACTIVITY.get(item["tool"])
    return {**shown, "text": text} if text else shown


def stream_reply(client, space, app_id, session_id: str, text: str, throwaway: bool = False,
                 reply_id: str | None = None, after_stop: bool = False, source: ChatSource = AGENT_BUILDER,
                 images: list[chat_images.Image] | None = None, old_images: bool = False):
    """source: where client comes from.
    throwaway: the Session of the settings test. Delete it after the reply,
    so it does not sit at the top of the 對話清單.
    reply_id: the id of this reply for 停止. A 停止 that came before this point closes the stream
    before its first read, so the connection to the platform never opens.
    after_stop: put the note after 停止 before the text (VC-109).
    images: the 圖片 of this message. old_images: the chat has 圖片 in earlier messages."""
    stream = None
    sending = refused_images.Sending(STATE.refused_messages, source, client, (space, app_id, session_id), text, images or [],
                                     after_stop, old_images)
    try:
        stream = client.run_sse(space, app_id, session_id, text, **sending.start())   # no connection yet
        if reply_id is not None and not throwaway:
            with REPLY_LOCK:
                stopped = STATE.stopped_reply == reply_id
                STATE.stopped_reply = None   # an older id cannot stop a later reply
                STATE.reply = None if stopped else (reply_id, stream)
            if stopped:
                stream.close()
        for item in stream:
            sending.saw(item)
            yield sse(for_browser(item))
        if not stream.closed:   # after 停止: no error and no done (docs/adr/0005)
            sending.done()
            yield sse({"done": True})
    except MitacError as e:
        if isinstance(e, AuthError):
            source.login_ended()
        failure = sending.failed(e, used_tool=stream is not None and stream.used_tool())
        text, code = (failure.text, "agent") if failure.text else usual_error(source, client, space, app_id, throwaway, e)
        yield sse_error(text + failure.more, code, e.details, failure)
    finally:
        sending.end()
        if stream is not None:
            with REPLY_LOCK:
                if STATE.reply is not None and STATE.reply[1] is stream:
                    STATE.ended_reply, STATE.reply = STATE.reply, None
            if stream.closed:   # 停止: an event can still arrive between its close() and this line
                MY_TOOL_CALLS.stop(stream.take_open_calls())
            stream.close()   # 瀏覽器斷線時，也關掉和平台的連線
        if throwaway:
            try:
                client.delete_session(space, app_id, session_id)
            except MitacError:
                pass   # only a leftover test Session in the list


class ReplyResponse(StreamingResponse):
    """The answer of /api/chat. When it ends, it closes stream_reply() at once. After the browser left in the middle
    of a reply, Python can do that much later, and STATE.reply stays until then."""

    def __init__(self, reply, **options):
        super().__init__(reply, **options)
        self._reply = reply

    async def __call__(self, scope, receive, send) -> None:
        try:
            await super().__call__(scope, receive, send)
        finally:
            await run_in_threadpool(self._reply.close)   # it can call the platform


def error_stream(e: HTTPException) -> StreamingResponse:
    # 403 and 404: this account cannot use the App of the agent
    code = {401: "auth", 400: chat_code(e), 403: chat_code(e), 404: chat_code(e), 409: "partner_changed",
            502: "network"}.get(e.status_code, "agent")
    return StreamingResponse(iter([sse_error(e.detail, code, getattr(e, "details", None))]),
                             media_type="text/event-stream")


class ChatBody(BaseModel):
    message: str
    test: bool = False  # 連線設定第 4 步：用一個新的 Session，不影響右邊的對話
    reply_id: str | None = None   # the browser's id of this reply; 停止 sends the same id
    after_stop: bool = False   # the last turn was stopped: the Remote Agent gets the note (VC-109)
    app_id: int | str | None = None   # the App, or for PEAS the file, of the 聊天對象 on the screen. Another tab can have changed it
    old_images: bool = False   # the chat on the screen has 圖片 in earlier messages. The model gets them again
    images: Any = None   # the 圖片: [{"mime_type", "data": base64}]. chat_images.check() looks at them, so the student gets its text


class StopBody(BaseModel):
    reply_id: str


# --- 對話清單（docs/adr/0002）：對話記錄只存在平台上，這裡只記住目前用哪一個 Session。
SESSION_NAME_LEN = 20   # Session 名稱 = 學生的第一句話，最多這麼多字


class SessionBody(BaseModel):
    session_id: str


@app.get("/api/sessions")
def sessions():
    source = chat_source()
    c = source.client()
    space, app_id = chat_ids(source)
    found = call_chat(source, c.list_sessions, space, app_id)
    # 不給臨時 Session：右邊會打開最新的 Session，可能剛好是網頁提問的（docs/adr/0008）
    return {"sessions": [s for s in found if not s["id"].startswith(PAGE_PREFIX)], "current": STATE.chat_session}


@app.post("/api/session/open")
def open_session(body: SessionBody):
    """接著一個舊的 Session 聊。回傳它的對話記錄。"""
    source = chat_source()
    c = source.client()
    space, app_id = chat_ids(source)
    key = (space, app_id, body.session_id)
    if STATE.refused_messages.waits(key):   # the student must know that the last one goes away
        events = call_source(source, c.session_events, *key)
        messages, notice = chat_history(events), STATE.refused_messages.notice(key, events)
    else:
        messages, notice = call_source(source, c.session_history, *key), None
    use_session(body.session_id, (space, app_id))
    return {"messages": messages, **({"notice": notice} if notice else {})}


@app.post("/api/session/new")
def new_session():
    STATE.chat_session = None  # 下一則訊息會建立新的 Session
    return {"ok": True}


# VCStage possibly could not read the messages, so it does not say that there was a 圖片.
IMAGES_CAN_STAY = "對話刪掉了。裡面如果有圖片，圖片可能還在 Agent Builder。不想留著的話，請告訴老師。"


@app.post("/api/session/delete")
def delete_session(body: SessionBody):
    source = chat_source()
    c = source.client()
    space, app_id = chat_ids(source)
    more = STATE.refused_messages.images_of((space, app_id, body.session_id))   # only Agent Builder has some
    images_gone = c.delete_images(space, app_id, body.session_id, **({"more": more} if more else {}))
    call_source(source, c.delete_session, space, app_id, body.session_id)
    STATE.refused_messages.forget((space, app_id, body.session_id))
    if STATE.chat_session == body.session_id:
        STATE.chat_session = None
    return {"ok": True} if images_gone else {"ok": True, "notice": IMAGES_CAN_STAY}


def images_of(body: ChatBody) -> list[chat_images.Image]:
    try:
        return chat_images.check(body.images)
    except chat_images.BadImages as e:
        raise ApiError(400, str(e), "bad_images") from e


@app.post("/api/chat")
def chat(body: ChatBody, request: Request):
    source = chat_source()
    if not body.test:   # no 測試連線 from now on, also while the first message makes its Session
        with REPLY_LOCK:
            STATE.messages += 1
            request.state.message_counted = True
    try:
        c = source.client()
        space, app_id = chat_ids(source)
        ANSWERING.start(space, app_id)
        request.state.answering = (space, app_id)
        if body.app_id is not None and body.app_id != app_id:
            raise ApiError(409, "你在另一個分頁換人了。請再看一次和誰聊。", "partner_changed")
        after_stop = body.after_stop and not body.test   # no note for the settings test
        images = [] if body.test else images_of(body)   # before a new Session
        message = chat_images.text_of(body.message, images)
        if body.test:
            own_id = () if source is AGENT_BUILDER else (PAGE_PREFIX + uuid.uuid4().hex,)   # with it, PEAS keeps nothing
            session_id = call_chat(source, c.create_session, space, app_id, "設定測試", *own_id)
        else:
            if not STATE.chat_session:
                after_stop = False   # no note for the first message of a new Session
                name = " ".join(message.split())[:SESSION_NAME_LEN] or "舞台對話"
                use_session(call_chat(source, c.create_session, space, app_id, name), (space, app_id))
            session_id = STATE.chat_session
    except HTTPException as e:
        return error_stream(e)
    return ReplyResponse(stream_reply(c, space, app_id, session_id, message, throwaway=body.test,
                                      reply_id=body.reply_id, after_stop=after_stop, source=source, images=images,
                                      old_images=body.old_images),
                         media_type="text/event-stream",
                         headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"})


@app.post("/api/chat/stop")
def chat_stop(body: StopBody):
    """停止 (docs/adr/0005): close the connection of the reply with this reply_id. The platform may still finish it.
    If that reply stream did not start yet (for example, the first message still makes the Session),
    remember the id. Then the reply ends when it starts. Only the newest such id is kept.
    The 我的工具 calls of the reply that wait for the student do not run any more (docs/adr/0006)."""
    with REPLY_LOCK:
        if STATE.reply is not None and STATE.reply[0] == body.reply_id:
            stream = STATE.reply[1]
        else:
            STATE.stopped_reply = body.reply_id
            ended = STATE.ended_reply   # the browser closes its connection before it sends the stop
            stream = ended[1] if ended is not None and ended[0] == body.reply_id else None
    if stream is not None:
        stream.close()
        MY_TOOL_CALLS.stop(stream.take_open_calls())
    return {"ok": True}


# --- 網頁提問（docs/adr/0008）：stage/agent.js 呼叫這裡。流程在 page_question.py。
class AskBody(BaseModel):
    question: str = ""
    agent: str | None = None
    images: Any = None   # the 圖片, as in ChatBody

    @field_validator("agent", mode="before")
    @classmethod
    def name_as_text(cls, agent):
        """{agent: 5} asks for the name "5", so the page gets agent_not_found and not the 422 of FastAPI."""
        return None if agent is None else str(agent)


def agents_for_question() -> dict | None:
    try:
        return read_agents()
    except HTTPException as e:
        # The reason can have the names of other agents, so only the right side shows it.
        raise PageQuestionError("list_broken", "agent 名單（agents.json）壞了。請打開右邊的「連線設定」。") from e


def agent_for_question(agents: dict | None, name: str | None) -> tuple[str | None, int, int]:
    """這次要問的 Remote Agent：(名字, Space, App)。沒寫名字時是預設 agent。不可以偷偷換成別的。"""
    need = page_hint.Need(name, unnamed=name is None)
    if agents is None:   # 舊專案：只有 .env 的 App，它沒有名字，所以不可以用它代替網頁寫的名字
        if name is not None:
            raise page_hint.CannotAsk(
                "agent_not_created" if page_hint.has_no_agent_yet(this_place(), None, name) else "no_list", need)
        try:
            return None, *old_project_ids()
        except HTTPException:
            raise page_hint.CannotAsk("no_list", need)
    agent = agent_list.default_agent(agents) if name is None else agent_list.find(agents, name)
    if agent is None and name is None:
        raise page_hint.CannotAsk("no_name", need)
    if agent is None:
        is_new = page_hint.has_no_agent_yet(this_place(), agents, name)
        raise page_hint.CannotAsk("agent_not_created" if is_new else "agent_not_found", need)
    if agent["app_id"] is None:
        raise page_hint.CannotAsk("agent_no_app", replace(need, name=name or agent["name"]))
    return agent["name"], agents["space_id"], agent["app_id"]


def why_not(client, agents: dict | None, name: str | None, app_id: int, error: PageQuestionError) -> page_hint.CannotAsk:
    """The platform refused the App of this question with a 403 or a 404. Ask it what is wrong with the agent."""
    code, asked, state = error.code, name, None
    refused = "no_access" if code == "agent_no_access" else "gone"
    if agents is not None:
        asked = agents["default"] if name is None else name
        state = project_agents_list.problem_on_platform(client, this_place(), agents, asked,
                                                        "no_access" if refused == "no_access" else "not_found")
        code = {"gone": "agent_not_found", "no_access": "agent_no_access", "app_gone": "agent_no_app",
                "no_parent": "agent_no_app", "not_ready": "agent_no_app"}.get(state, code)
    details = getattr(error.__cause__, "details", None)
    return page_hint.CannotAsk(code, page_hint.Need(asked, name is None, app_id, state or refused, state is not None,
                                                    details))


def show_hint(need: page_hint.Need | None) -> None:
    if need is None:
        return
    if need.app_id is not None:
        SPACE_MEMORY.forget()   # the platform says something new about this agent
    PAGE_HINT.show(need)
    check_project_files()   # do not wait for the watcher


@app.post("/api/agent/ask")
async def agent_ask(body: AskBody, request: Request):
    page = WaitingPage(request.is_disconnected)
    try:
        images = await page.run(chat_images.check, body.images)
    except chat_images.BadImages as e:
        raise PageQuestionError("bad_images", str(e)) from e
    question = chat_images.text_of(body.question, images)
    if not question.strip():
        raise PageQuestionError("empty_question")
    source = await page.run(chat_source)   # one time: never an agent of the other source in silence
    if source is not AGENT_BUILDER:
        return await ask_peas(source, body, question, images, page, request)
    c = STATE.client
    if not c or not c.token:
        raise PageQuestionError("not_logged_in")
    agents = await page.run(agents_for_question)   # a read of the file can wait for another program
    written = None if body.agent is None else body.agent.strip()
    try:
        name, space, app_id = await page.run(agent_for_question, agents, written)
        try:
            with ANSWERING.hold(space, app_id):
                answer = await page_question.ask(c, space, app_id, question, page, request.state.hold.start,
                                                 images=images, images_refused=source.IMAGES_REFUSED)
        except PageQuestionError as e:
            if e.code == "not_logged_in" and STATE.client is c:   # 等回答時，學生可能已經重新登入
                STATE.client, STATE.chat_session = None, None
            if e.code in ("agent_no_access", "agent_not_found"):
                raise await page.run(why_not, c, agents, written, app_id, e) from e
            raise
    except page_hint.CannotAsk as e:
        if STATE.client is c:   # not for another login that came during the question
            await run_in_threadpool(show_hint, e.need)
        raise
    PAGE_HINT.answered(app_id)
    return {"answer": answer, "agent": name}


async def ask_peas(source: ChatSource, body: AskBody, question: str, images: list[chat_images.Image], page: WaitingPage,
                   request: Request) -> dict:
    """agent_ask() for the agent 來源 PEAS. The agent has no tools of 這台電腦 here (peas_client.Run._start)."""
    try:
        client = source.client()
    except ApiError as closed:   # for example, this computer does not have the packages. The right side says the same
        raise PageQuestionError("source_closed", closed.detail) from closed
    written = None if body.agent is None else body.agent.strip()
    try:
        agent = await page.run(peas_page.agent_for, AGENTS_FILE.parent, written)
        try:
            with ANSWERING.hold(peas_chat.PLACE, agent.file):
                answer = await page_question.ask(client, peas_chat.PLACE, agent.file, question, page,
                                                 request.state.hold.start, images=images,
                                                 images_refused=source.IMAGES_REFUSED)
        except PageQuestionError as e:
            if e.code == "not_logged_in":   # PEAS has no login. The cause says how to get a key
                raise PageQuestionError("not_linked", str(e.__cause__)) from e
            if e.code == "agent_not_found":   # its Agent 設定 went away in this moment
                raise page_hint.CannotAsk(e.code, page_hint.Need(written or agent.name, unnamed=written is None)) from e
            raise
    except page_hint.CannotAsk as e:
        await run_in_threadpool(show_hint, e.need)
        raise
    return {"answer": answer, "agent": agent.name}


@app.get("/api/agent/list")
def agent_list_for_page():
    """agent.list: the agents that a page can ask, as the files of the project say. It asks no platform and needs no login."""
    try:
        if agent_source.load(AGENTS_FILE.parent).id == agent_source.PEAS:
            return {"agents": page_agent_list.from_peas(AGENTS_FILE.parent)}
        return {"agents": page_agent_list.from_agent_builder(this_place(), agents_for_question())}
    except OSError as e:   # another program has a file of the project
        raise PageQuestionError("agent_error", "現在讀不到 agent 清單。請過一下再試。") from e


@app.exception_handler(PageLeft)
async def page_left(_req, _exc: PageLeft):
    return Response(status_code=204)   # 沒有人會收到


@app.exception_handler(PageQuestionError)
async def page_question_error(_req, exc: PageQuestionError):
    return JSONResponse({"error": exc.message, "code": exc.code}, status_code=exc.status)


# --- 朗讀、語音輸入、即時字幕、即時通話、即時口譯和決策（docs/adr/0012、0015 和 0016）：stage/ai.js 呼叫這裡。每一種的流程在自己的檔案，共用的在 ai.py。
def ai_access() -> Access:
    return Access(AGENTS_FILE.parent, ENV_FILE)


@app.post("/api/ai/speak")
async def ai_speak_text(request: Request):
    return Response(await ai_speak.speak(request, ai_access(), MOCK), media_type="audio/wav")


@app.post("/api/ai/listen")
async def ai_listen_text(request: Request):
    return {"text": await ai_listen.listen(request, ai_access(), MOCK)}


@app.exception_handler(AiError)
async def ai_error(_req, exc: AiError):
    return JSONResponse({"error": exc.message, "code": exc.code}, status_code=exc.status)


@app.post("/api/ai/decide")
async def ai_decide_text(request: Request):
    return await ai_decide.decide(request, ai_access(), MOCK)


@app.websocket("/api/ai/captions")   # 即時字幕（docs/adr/0015）
async def ai_live_captions(page: WebSocket):
    await ai_captions.captions(page, ai_access(), MOCK)


@app.websocket("/api/ai/interpret")   # 即時口譯（VC-600）
async def ai_live_interpret(page: WebSocket):
    await ai_interpret.interpret(page, ai_access(), MOCK)


@app.websocket("/api/ai/call")   # 即時通話（docs/adr/0016）
async def ai_live_call(page: WebSocket):
    await ai_call.call(page, ai_access(), ROOT, MOCK)


# --- database: the stage's db.js calls this. All database rules are in shell/db.py (docs/adr/0004).
# The endpoint is open also with --host 0.0.0.0, so people on the same network can change the rows.
class SqlBody(BaseModel):
    sql: str
    params: list = []


@app.post("/api/db/sql")
def db_sql(body: SqlBody):
    try:
        result = db.run(body.sql, body.params, stage=STAGE)
    except db.DbError as e:
        return JSONResponse({"detail": str(e), "sql": body.sql}, status_code=400)
    if "changes" in result:   # also a change with RETURNING, which gives rows too
        STAGE_VERSION.page_saved()
        check_db(force=True)   # send db-change at once, not at the next poll
    return result


# --- 我的工具 (docs/adr/0009): only the address. The entries for the tools are on the port of the page itself.
@app.get("/api/my-tools/page")
def tools_page():
    if STATE.tools_page is None:
        return {"ok": False, "error": "not_started", "message": STATE.tools_page_problem}
    return {"ok": True, "url": STATE.tools_page.url}


# --- stage change events
@app.post("/api/stage/check")
def stage_check():
    """hold: a page asks an agent or saves the answer now, so a reload must wait (stage_version.py)."""
    return {"version": check_stage(), "hold": STAGE_VERSION.holds()}


@app.get("/api/stage/events")
async def stage_events(request: Request):
    async def gen():
        seen, db_seen, agents_seen = STAGE_VERSION.published(), DB_VERSION, AGENTS_VERSION
        yield "retry: 2000\n\n"
        # "hello" gives the current version on every connect, also after a server
        # restart, when the version starts again at 0.
        yield f"event: hello\ndata: {seen}\n\n"
        while True:
            if await request.is_disconnected():
                break
            published = STAGE_VERSION.published()
            if published != seen:
                seen = published
                yield f"event: change\ndata: {seen}\n\n"
            if DB_VERSION != db_seen:
                db_seen = DB_VERSION
                yield f"event: db-change\ndata: {db_seen}\n\n"
            if AGENTS_VERSION != agents_seen:
                agents_seen = AGENTS_VERSION
                yield f"event: agents-change\ndata: {agents_seen}\n\n"
            await asyncio.sleep(0.3)

    return StreamingResponse(gen(), media_type="text/event-stream", headers={"Cache-Control": "no-store"})


@app.exception_handler(HTTPException)
async def http_error(_req, exc: HTTPException):
    more = {"code": getattr(exc, "code", None), "details": getattr(exc, "details", None)}
    return JSONResponse({"error": exc.detail, **(getattr(exc, "more", None) or {}),
                         **{key: value for key, value in more.items() if value}},
                        status_code=exc.status_code)


def reset_database() -> None:
    """uv run app --reset-db: warn, then rebuild app.db from the Migrations (docs/adr/0004)."""
    for stream in (sys.stdout, sys.stderr):   # a pipe on Windows is not UTF-8 by default, as in db_cli
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    print("\n  注意：資料庫裡的資料會全部清空，只留下 Migration 裡的資料。"
          "\n  git 只找得回 commit 過的資料：在下一次 commit 之前，執行 git checkout HEAD -- stage/db/app.db。"
          "\n  上一次 commit 以後新增或修改的資料，git 找不回來，只能用你重建前複製的 stage/db/ 資料夾。\n")
    try:
        db.reset()
    except db.DbError as error:
        raise SystemExit(f"  重建失敗：{error}")
    print("  完成：已經依照 Migration 重建 stage/db/app.db。執行 uv run app 開始使用。\n")


def start_tool_port() -> tuple:
    """Open the tool port of 我的工具 (docs/adr/0006): (port, ""). When it cannot start, say why and give
    (None, reason); the stage opens anyway."""
    try:
        from . import tool_port   # here, so that a missing package does not stop the stage
        STATE.tool_port, STATE.tool_port_problem = tool_port.start(
            ROOT, MY_TOOL_CALLS, lambda answer: own_agents.with_names(answer, this_place())), ""
    except Exception as error:
        print(f"\n  「我的工具」沒有啟動：{error}\n  舞台和對話照常能用。")
        STATE.tool_port, STATE.tool_port_problem = None, str(error) or type(error).__name__
    return STATE.tool_port, STATE.tool_port_problem


def why_no_connection_test() -> str | None:
    """Why the student cannot use 測試連線 now, or None."""
    if not uses_agent_builder():
        return "這個專案的 agent 來源是 PEAS。這個測試只能測 Agent Builder 的 agent。"
    if not STATE.client or not STATE.client.token:
        return "還沒登入。請先打開右邊的「連線設定」登入。"
    if STATE.messages or STATE.reply is not None:
        return "右邊正在回覆。請等它回答完再測。"
    return None


def who_gets_the_connection_test() -> str | None:
    """The name of the 聊天對象, or None: an old project has no names, and the test itself says what is wrong."""
    try:
        agents = read_agents()
    except HTTPException:
        return None
    agent = agents and chat_agent(agents, remember=False)
    return agent["name"] if agent and agent["state"] != chat_partner.GONE and agent["app_id"] is not None else None


async def ask_for_connection_test(question: str, page: WaitingPage, on_start, on_item) -> None:
    """Ask the agent of the chat once for 測試連線, in a temporary Session. It runs on the thread of the 我的工具 page."""
    c = STATE.client
    if not c or not c.token:
        raise PageQuestionError("not_logged_in")
    try:
        space, app_id = await page.run(require_ids)
    except HTTPException as e:   # no agent, one that is gone, one with no App, or a broken agent 名單
        raise PageQuestionError("no_chat_agent", e.detail) from e
    try:
        with ANSWERING.hold(space, app_id):
            await page_question.ask(c, space, app_id, question, page, on_start, on_item)
    except PageQuestionError as e:
        if e.code == "not_logged_in" and STATE.client is c:   # the student can have a new login by now
            STATE.client, STATE.chat_session = None, None
        if e.code in ("agent_no_access", "agent_not_found"):
            raise PageQuestionError(e.code, (await page.run(chat_problem, e.status)).detail) from e
        raise


def start_tools_page(stage_port: int, connection: ToolConnection):
    """Open the 我的工具 page (docs/adr/0009). When it cannot start, the menu says why; the stage opens anyway."""
    try:
        STATE.tools_page = my_tools_page.start(ROOT, stage_port, connection)
    except Exception as error:
        STATE.tools_page = None
        STATE.tools_page_problem = f"「我的工具」的畫面沒有啟動：{error}"
        print(f"\n  {STATE.tools_page_problem}\n  舞台和對話照常能用。")
    return STATE.tools_page


def main() -> None:
    global AGENTS_FILE
    parser = argparse.ArgumentParser(description="VCStage：Agent Builder 學生專案")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT)
    parser.add_argument("--no-browser", action="store_true", help="不要自動開瀏覽器")
    parser.add_argument("--reset-db", action="store_true",
                        help="清空資料庫，依照 Migration 重建 stage/db/app.db，然後結束")
    args = parser.parse_args()
    if args.reset_db:
        reset_database()
        return
    if MOCK:   # 模擬模式: a copy of the files of the agents, so the project does not change
        from . import mock
        AGENTS_FILE = mock.copy_agents(ROOT) / "agents.json"
    else:
        env_key.add_line(ENV_FILE)
    tool_port, problem = start_tool_port()
    connection = ToolConnection(tool_port, problem, why_no_connection_test, ask_for_connection_test,
                                who_gets_the_connection_test, uses_agent_builder)
    ports = [port for port in (tool_port, start_tools_page(args.port, connection), start_agent_window(args.port))
             if port is not None]
    url = f"http://127.0.0.1:{args.port}/"
    print(f"\n  打開瀏覽器：{url}" + ("   （模擬模式）" if MOCK else "") + "\n  按 Ctrl+C 結束\n")
    if not args.no_browser:
        threading.Timer(1.2, lambda: webbrowser.open(url)).start()
    try:
        uvicorn.run(app, host=args.host, port=args.port, log_level="warning",
                    timeout_graceful_shutdown=1)
    finally:
        close_peas()   # also when the end of the server did not come to lifespan()
        for port in ports:
            port.stop()
        if MOCK:   # 模擬模式
            shutil.rmtree(AGENTS_FILE.parent, ignore_errors=True)


if __name__ == "__main__":
    main()
