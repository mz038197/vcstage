"""殼層（後端）：FastAPI 路由。可以改；改完重新執行 uv run app 才會生效。

啟動：uv run app      （選項：--host 0.0.0.0、--port 8790、--no-browser）
密碼和 token 只放在記憶體（STATE），不寫檔。.env 只寫 Base URL、Email、Space ID、App ID。
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
import threading
import webbrowser
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager
from pathlib import Path

import uvicorn
from dotenv import load_dotenv, set_key
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import db
from .mitac import (AUTH_KINDS, AuthError, ForbiddenError, MitacClient, MitacError, NetworkError,
                    NotFoundError, auth_state, connect_links)

ROOT = Path(__file__).resolve().parent.parent
STATIC = Path(__file__).resolve().parent / "static"
STAGE = ROOT / "stage"
ENV_FILE = ROOT / ".env"
DEFAULT_PORT = 8790
POLL_SECONDS = 1.0

load_dotenv(ENV_FILE)
MOCK = os.getenv("MITAC_MOCK") == "1"  # 模擬模式


def make_client(base_url: str):
    if MOCK:  # 模擬模式
        from .mock import MockClient
        return MockClient(base_url)
    return MitacClient(base_url)


class State:
    """全部只在記憶體。伺服器重啟後 client 會是 None，前端要請學生再輸入密碼。"""

    client = None
    chat_session: str | None = None
    # 停止 (docs/adr/0005). The browser gives each reply in the Session a reply_id, and 停止 sends the same id.
    # Not the settings test: it has no reply_id.
    reply: tuple[str, object] | None = None   # (reply_id, reply stream) of the reply that runs now
    stopped_reply: str | None = None   # a 停止 that came before its reply stream started


STATE = State()
REPLY_LOCK = threading.Lock()   # for STATE.reply and STATE.stopped_reply


def env(name: str) -> str:
    return os.getenv(name, "").strip()


def save_env(**values) -> None:
    ENV_FILE.touch(exist_ok=True)
    for key, value in values.items():
        set_key(str(ENV_FILE), key, str(value), quote_mode="never")
        os.environ[key] = str(value)


def require_client():
    if not STATE.client or not STATE.client.token:
        raise HTTPException(401, "尚未登入，請打開右邊的「Agent 設定」登入。")
    return STATE.client


def require_ids() -> tuple[int, int]:
    space, app_id = env("MITAC_SPACE_ID"), env("MITAC_APP_ID")
    if not space or not app_id:
        raise HTTPException(400, "還沒選 Space 和 App，請打開「Agent 設定」完成第 2 步。")
    return int(space), int(app_id)


def call(fn, *args):
    """把 MitacError 轉成 HTTP 錯誤。401 時清掉記憶體裡的登入狀態。"""
    try:
        return fn(*args)
    except AuthError as e:
        STATE.client, STATE.chat_session = None, None
        raise HTTPException(401, str(e))
    except ForbiddenError as e:
        raise HTTPException(403, str(e))
    except NotFoundError as e:
        raise HTTPException(404, str(e))
    except NetworkError as e:
        raise HTTPException(502, str(e))
    except MitacError as e:
        raise HTTPException(500, str(e))


# --- stage watcher: poll mtimes, bump a version number when anything changes.
# The watcher polls about once a second. After an agent reply the page also asks
# /api/stage/check, which looks at stage/ at once. Both share one version number,
# so the page shows each change once, whichever report comes first.
STAGE_VERSION = 0
STAGE_LAST: dict = {}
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


def check_stage() -> int:
    """Compare stage/ with the last snapshot. Bump the version when anything changed."""
    global STAGE_VERSION, STAGE_LAST
    with STAGE_LOCK:
        now = stage_snapshot()
        if now != STAGE_LAST:
            STAGE_LAST = now
            STAGE_VERSION += 1
        return STAGE_VERSION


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


async def watch_stage() -> None:
    global STAGE_LAST, DB_LAST
    STAGE_LAST = await asyncio.to_thread(stage_snapshot)   # the start is version 0, no change
    DB_LAST = await asyncio.to_thread(db_snapshot)
    while True:
        await asyncio.sleep(POLL_SECONDS)
        await asyncio.to_thread(check_stage)
        await asyncio.to_thread(check_db)


@asynccontextmanager
async def lifespan(_app):
    task = asyncio.create_task(watch_stage())
    yield
    task.cancel()


app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None)


class NoCacheStatic(StaticFiles):
    async def get_response(self, path, scope):
        resp = await super().get_response(path, scope)
        resp.headers["Cache-Control"] = "no-store"
        return resp


app.mount("/static", NoCacheStatic(directory=STATIC), name="static")
app.mount("/stage", NoCacheStatic(directory=STAGE, html=True), name="stage")


@app.get("/")
def index():
    return FileResponse(STATIC / "index.html", headers={"Cache-Control": "no-store"})


# --- status / settings
@app.get("/api/status")
def status():
    c = STATE.client
    return {
        "mock": MOCK,
        "logged_in": bool(c and c.token),
        "base_url": env("MITAC_BASE_URL"),
        "email": env("MITAC_EMAIL"),
        "space_id": env("MITAC_SPACE_ID"),
        "app_id": env("MITAC_APP_ID"),
    }


@app.get("/api/connection")
def connection():
    """連線狀態：現在問一次平台和選好的 App。/api/status 只看記憶體，這裡才真的連線。"""
    c, space, app_id = STATE.client, env("MITAC_SPACE_ID"), env("MITAC_APP_ID")
    if not (c and c.token and space and app_id):
        return {"state": "setup"}
    state = c.check_connection(int(space), int(app_id))
    if state == "relogin":
        STATE.client, STATE.chat_session = None, None
    return {"state": state}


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
    save_env(MITAC_BASE_URL=base, MITAC_EMAIL=body.email.strip())  # 不存密碼
    return {"ok": True}


@app.post("/api/logout")
def logout():
    # 「用別的帳號登入」：忘掉這個帳號。沒有 Email，對話框就不會要求舊帳號的密碼。
    # Base URL、Space、App 留著，換帳號時通常不變。
    STATE.client, STATE.chat_session = None, None
    save_env(MITAC_EMAIL="")
    return {"ok": True}


@app.get("/api/spaces")
def spaces():
    c = require_client()
    return {"spaces": call(c.list_spaces)}


@app.get("/api/apps")
def apps(space_id: int):
    c = require_client()
    return {"apps": call(c.list_apps, space_id)}


class SelectBody(BaseModel):
    space_id: int
    app_id: int


@app.post("/api/select")
def select(body: SelectBody):
    save_env(MITAC_SPACE_ID=body.space_id, MITAC_APP_ID=body.app_id)
    STATE.chat_session = None
    return {"ok": True}


@app.get("/api/oauth_links")
def oauth_links():
    """這個 Space 裡要授權的 MCP Server 和 API 工具，以及每一項的授權還能不能用。
    connected 只表示有授權記錄；state 來自實際檢查（docs/adr/0003）。API 工具的檢查會真的呼叫一個只讀的工具。"""
    c = require_client()
    space, _ = require_ids()
    try:
        data = call(c.list_connectable, space)
    except HTTPException as e:
        if e.status_code == 403:
            raise HTTPException(403, "這個帳號不是這個 Space 的成員，看不到要授權的工具。請問老師。")
        if e.status_code == 404:
            raise HTTPException(404, "找不到這個 Space。請回到第 2 步，重新選擇 Space 和 App。")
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
    """撤銷這個帳號對一項 MCP 工具或 API 工具的授權。之後要用這個工具，得重新授權。"""
    c = require_client()
    if body.kind not in AUTH_KINDS:
        raise HTTPException(400, f"不認得的工具種類：{body.kind}。")
    call(c.revoke, body.kind, body.id)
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
def sse(obj: dict) -> str:
    return f"data: {json.dumps(obj, ensure_ascii=False)}\n\n"


def stream_reply(client, space: int, app_id: int, session_id: str, text: str, throwaway: bool = False,
                 reply_id: str | None = None, after_stop: bool = False):
    """throwaway: the Session of the settings test. Delete it after the reply,
    so it does not sit at the top of the 對話清單.
    reply_id: the id of this reply for 停止. A 停止 that came before this point closes the stream
    before its first read, so the connection to the platform never opens.
    after_stop: put the note after 停止 before the text (VC-109)."""
    stream = None
    try:
        stream = client.run_sse(space, app_id, session_id, text, after_stop=after_stop)   # no connection yet
        if reply_id is not None and not throwaway:
            with REPLY_LOCK:
                stopped = STATE.stopped_reply == reply_id
                STATE.stopped_reply = None   # an older id cannot stop a later reply
                STATE.reply = None if stopped else (reply_id, stream)
            if stopped:
                stream.close()
        for item in stream:
            yield sse(item)
        if not stream.closed:   # after 停止: no error and no done (docs/adr/0005)
            yield sse({"done": True})
    except AuthError as e:
        STATE.client, STATE.chat_session = None, None
        yield sse({"error": str(e), "code": "auth"})
    except NetworkError as e:
        yield sse({"error": str(e), "code": "network"})
    except MitacError as e:
        yield sse({"error": str(e), "code": "agent"})
    finally:
        if stream is not None:
            with REPLY_LOCK:
                if STATE.reply is not None and STATE.reply[1] is stream:
                    STATE.reply = None
            stream.close()   # 瀏覽器斷線時，也關掉和平台的連線
        if throwaway:
            try:
                client.delete_session(space, app_id, session_id)
            except MitacError:
                pass   # only a leftover test Session in the list


def error_stream(e: HTTPException) -> StreamingResponse:
    code = {401: "auth", 400: "config", 502: "network"}.get(e.status_code, "agent")
    return StreamingResponse(iter([sse({"error": e.detail, "code": code})]), media_type="text/event-stream")


class ChatBody(BaseModel):
    message: str
    test: bool = False  # Agent 設定第 4 步：用一個新的 Session，不影響右邊的對話
    reply_id: str | None = None   # the browser's id of this reply; 停止 sends the same id
    after_stop: bool = False   # the last turn was stopped: the Remote Agent gets the note (VC-109)


class StopBody(BaseModel):
    reply_id: str


# --- 對話清單（docs/adr/0002）：對話記錄只存在平台上，這裡只記住目前用哪一個 Session。
SESSION_NAME_LEN = 20   # Session 名稱 = 學生的第一句話，最多這麼多字


class SessionBody(BaseModel):
    session_id: str


@app.get("/api/sessions")
def sessions():
    c = require_client()
    space, app_id = require_ids()
    return {"sessions": call(c.list_sessions, space, app_id), "current": STATE.chat_session}


@app.post("/api/session/open")
def open_session(body: SessionBody):
    """接著一個舊的 Session 聊。回傳它的對話記錄。"""
    c = require_client()
    space, app_id = require_ids()
    messages = call(c.session_history, space, app_id, body.session_id)
    STATE.chat_session = body.session_id
    return {"messages": messages}


@app.post("/api/session/new")
def new_session():
    STATE.chat_session = None  # 下一則訊息會建立新的 Session
    return {"ok": True}


@app.post("/api/session/delete")
def delete_session(body: SessionBody):
    c = require_client()
    space, app_id = require_ids()
    call(c.delete_session, space, app_id, body.session_id)
    if STATE.chat_session == body.session_id:
        STATE.chat_session = None
    return {"ok": True}


@app.post("/api/chat")
def chat(body: ChatBody):
    try:
        c = require_client()
        space, app_id = require_ids()
        after_stop = body.after_stop and not body.test   # no note for the settings test
        if body.test:
            session_id = call(c.create_session, space, app_id, "設定測試")
        else:
            if not STATE.chat_session:
                after_stop = False   # no note for the first message of a new Session
                name = " ".join(body.message.split())[:SESSION_NAME_LEN] or "舞台對話"
                STATE.chat_session = call(c.create_session, space, app_id, name)
            session_id = STATE.chat_session
    except HTTPException as e:
        return error_stream(e)
    return StreamingResponse(stream_reply(c, space, app_id, session_id, body.message, throwaway=body.test,
                                          reply_id=body.reply_id, after_stop=after_stop),
                             media_type="text/event-stream",
                             headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"})


@app.post("/api/chat/stop")
def chat_stop(body: StopBody):
    """停止 (docs/adr/0005): close the connection of the reply with this reply_id. The platform may still finish it.
    If that reply stream did not start yet (for example, the first message still makes the Session),
    remember the id. Then the reply ends when it starts. Only the newest such id is kept."""
    with REPLY_LOCK:
        if STATE.reply is not None and STATE.reply[0] == body.reply_id:
            stream = STATE.reply[1]
        else:
            stream, STATE.stopped_reply = None, body.reply_id
    if stream is not None:
        stream.close()
    return {"ok": True}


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
        check_db(force=True)   # send db-change at once, not at the next poll
    return result


# --- stage change events
@app.post("/api/stage/check")
def stage_check():
    return {"version": check_stage()}


@app.get("/api/stage/events")
async def stage_events(request: Request):
    async def gen():
        seen, db_seen = STAGE_VERSION, DB_VERSION
        yield "retry: 2000\n\n"
        # "hello" gives the current version on every connect, also after a server
        # restart, when the version starts again at 0.
        yield f"event: hello\ndata: {seen}\n\n"
        while True:
            if await request.is_disconnected():
                break
            if STAGE_VERSION != seen:
                seen = STAGE_VERSION
                yield f"event: change\ndata: {seen}\n\n"
            if DB_VERSION != db_seen:
                db_seen = DB_VERSION
                yield f"event: db-change\ndata: {db_seen}\n\n"
            await asyncio.sleep(0.3)

    return StreamingResponse(gen(), media_type="text/event-stream", headers={"Cache-Control": "no-store"})


@app.exception_handler(HTTPException)
async def http_error(_req, exc: HTTPException):
    return JSONResponse({"error": exc.detail}, status_code=exc.status_code)


def reset_database() -> None:
    """uv run app --reset-db: warn, then rebuild app.db from the Migrations (docs/adr/0004)."""
    for stream in (sys.stdout, sys.stderr):   # a pipe on Windows is not UTF-8 by default, as in db_cli
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    print("\n  注意：資料庫裡的資料會全部清空，只留下 Migration 裡的資料。"
          "\n  要救回舊資料：git checkout -- stage/db/app.db（在 commit 之前）。\n")
    try:
        db.reset()
    except db.DbError as error:
        raise SystemExit(f"  重建失敗：{error}")
    print("  完成：已經依照 Migration 重建 stage/db/app.db。執行 uv run app 開始使用。\n")


def main() -> None:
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
    url = f"http://127.0.0.1:{args.port}/"
    print(f"\n  打開瀏覽器：{url}" + ("   （模擬模式）" if MOCK else "") + "\n  按 Ctrl+C 結束\n")
    if not args.no_browser:
        threading.Timer(1.2, lambda: webbrowser.open(url)).start()
    uvicorn.run(app, host=args.host, port=args.port, log_level="warning",
                timeout_graceful_shutdown=1)


if __name__ == "__main__":
    main()
