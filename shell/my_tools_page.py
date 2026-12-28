"""The 我的工具 page: the student's own door to 我的工具, on a port of its own (docs/adr/0009).

start() opens it next to the stage, and VCStage shows it in a frame in the middle. The rules for the tools
are in shell/my_tools.py. This file must not import mcp: the page opens also when the tool port cannot start.

A new entry goes into make_app(). An entry that changes a file or runs a tool must be a POST: Guard refuses each
request that is not a GET when it has no Origin, so the entry needs no check of its own.
"""

from __future__ import annotations

import json
from pathlib import Path

import anyio.to_thread
from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse, Response
from starlette.datastructures import Headers, MutableHeaders

from . import my_tools
from .local_port import LocalPort
from .look import LookStatic
from .page_question import PageLeft
from .this_computer import from_this_computer, host_names_this_computer
from .tool_connection import ToolConnection

STATIC = Path(__file__).resolve().parent / "static"


def start(root: Path, stage_port: int, connection: ToolConnection | None = None) -> PagePort:
    """Open the page for the tools of this project. Only the VCStage on stage_port can show it.
    Without a connection, the page has no entries for the 工具連線."""
    page = PagePort(root, stage_port, connection)
    try:
        page.run()
        return page
    except BaseException:
        page.stop()
        raise


class PagePort(LocalPort):
    def __init__(self, root: Path, stage_port: int, connection: ToolConnection | None):
        super().__init__(Guard(make_app(root, connection), stage_port))
        self.url = f"http://127.0.0.1:{self.number}/"


def make_app(root: Path, connection: ToolConnection | None = None) -> FastAPI:
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    app.mount("/static", LookStatic(lambda: root / "stage", directory=STATIC))

    @app.get("/")
    def outside():
        """The page without any tool: its script asks for the tools."""
        return FileResponse(STATIC / "tools" / "index.html")

    @app.get("/api/tools")
    def tools():
        return my_tools.list_with_programs(root)

    @app.post("/api/tools/try")
    async def try_tool(request: Request):
        """試用: run the saved tool, as a call of the agent does."""
        given = await read_object(request)
        return await anyio.to_thread.run_sync(
            my_tools.try_my_tool, given.get("tool_name"), given.get("values"), root)

    @app.post("/api/tools/check")
    async def check_text(request: Request):
        """A text that is not saved: is it a good program? Nothing runs, and no file changes."""
        given = await read_object(request)
        return await anyio.to_thread.run_sync(
            my_tools.check_text, given.get("tool_name"), given.get("text"), root)

    @app.post("/api/tools/save")
    async def save_text(request: Request):
        """version: the one in the list when the student began to change the program."""
        given = await read_object(request)
        return await anyio.to_thread.run_sync(
            my_tools.save_text, given.get("tool_name"), given.get("text"), given.get("version"), root)

    @app.post("/api/tools/restore")
    async def restore_previous(request: Request):
        """version: the one of the program that the student sees."""
        given = await read_object(request)
        return await anyio.to_thread.run_sync(
            my_tools.restore_previous, given.get("tool_name"), given.get("version"), root)

    if connection is not None:
        add_connection(app, connection)
    return app


def add_connection(app: FastAPI, connection: ToolConnection) -> None:
    @app.get("/api/connection")
    def connection_state():
        return connection.state()

    @app.post("/api/connection/test")
    async def connection_test(request: Request):
        return await connection.test(request.is_disconnected)

    @app.exception_handler(PageLeft)
    async def page_left(_request, _error: PageLeft):
        return Response(status_code=204)   # nobody gets it


async def read_object(request: Request) -> dict:
    """The JSON object in the body, or an empty one: then my_tools says in Chinese what is missing."""
    try:
        given = json.loads(await request.body())
    except (ValueError, RecursionError):
        return {}
    return given if isinstance(given, dict) else {}


class Guard:
    """ASGI middleware with the rules of docs/design/my-tools-page.md, section 9, for each entry of the page.
    shell/agent_window.py uses it with its own rule and its own refusal."""

    def __init__(self, app, stage_port: int, rule=None, refuse=None):
        self._app, self._rule, self._refuse = app, rule or is_allowed, refuse or refusal
        stage = " ".join(f"http://{host}:{stage_port}" for host in ("127.0.0.1", "localhost"))
        self._policy = ("default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self'; font-src 'self'; connect-src 'self'; "
                        f"base-uri 'none'; form-action 'none'; frame-ancestors {stage}")

    async def __call__(self, scope, receive, send) -> None:
        async def send_with_policy(message) -> None:
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                headers.append("Content-Security-Policy", self._policy)   # an image can have a policy of its own: both count
                headers["X-Content-Type-Options"] = "nosniff"
                headers["Cache-Control"] = "no-store"
            await send(message)

        allowed = scope["type"] == "lifespan" or self._rule(scope)
        await (self._app if allowed else self._refuse(scope))(scope, receive, send_with_policy)


def is_allowed(scope) -> bool:
    headers = Headers(scope=scope)
    reads = scope.get("method") in ("GET", "HEAD")
    if reads and scope["path"] == "/":   # the frame in VCStage opens it from another origin
        return host_names_this_computer(headers.get("host", ""))
    # A browser sends Origin with each POST. from_this_computer() then checks that it is the page itself.
    return from_this_computer(scope) and (reads or "origin" in headers)


def refusal(_scope) -> JSONResponse:
    return JSONResponse({"ok": False, "error": "forbidden",
                         "message": "只有這台電腦上 VCStage 的「我的工具」畫面可以這樣做。"}, status_code=403)
