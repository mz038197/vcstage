"""The tool port: the HTTP door to 我的工具, only for programs on this computer (docs/adr/0006).

start() opens it next to the stage and writes the connection note, .vcstage/connection.key.
VansPod reads the port and the code from the note. The code must not get into a log, an error or an answer.
"""

from __future__ import annotations

import hmac
import json
import os
import secrets
from pathlib import Path
from typing import IO, Callable

import anyio.to_thread
from mcp.server.transport_security import TransportSecuritySettings
from starlette.datastructures import Headers
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.routing import Route

from . import my_tools, my_tools_mcp
from .local_port import LocalPort
from .my_tool_calls import MyToolCalls
from .peas_tools import FROM_PEAS
from .this_computer import host_names_this_computer


class AlreadyOpen(Exception):
    """Another VCStage has this project folder open, and it gives the tools."""


class ToolPort(LocalPort):
    """A running tool port. It holds the lock of the project folder until stop()."""

    def __init__(self, root: Path, lock: IO, calls: MyToolCalls):
        self.code = secrets.token_urlsafe(32)
        self.calls = calls
        self._lock = lock
        self.reached = False   # a request with the right code arrived; tool_connection.py reads and clears it
        app = my_tools_mcp.make_server(root, calls).streamable_http_app(
            stateless_http=True, json_response=True, custom_starlette_routes=[check_route(root, calls), stopped_route(calls)],
            # Guard has the rules for Host and Origin, so they are the same for each path
            transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=False))
        super().__init__(Guard(app, self.code, self._saw_request))

    def _saw_request(self) -> None:
        self.reached = True

    def stop(self) -> None:
        super().stop()
        self._lock.close()


def start(root: Path, calls: MyToolCalls | None = None) -> ToolPort:
    """Open the tool port of this project and write a new connection note. Raises AlreadyOpen for a second start.
    calls: the chat tells it which calls the student stopped."""
    folder = root / ".vcstage"
    folder.mkdir(exist_ok=True)
    lock = take_lock(folder / "tools.lock")
    port = None
    try:
        port = ToolPort(root, lock, calls or MyToolCalls())
        port.run()
        (folder / "connection.key").write_text(json.dumps({"port": port.number, "code": port.code}), encoding="utf-8")
        return port
    except BaseException:
        if port is not None:
            port.stop()
        lock.close()
        raise


def check_route(root: Path, calls: MyToolCalls) -> Route:
    """POST /check: VansPod asks if a call can run, before it asks the student. It is not an MCP tool."""
    def answer(tool_name, values) -> dict:
        return calls.check(tool_name, values, my_tools.check_my_tool(tool_name, values, root))

    async def check(request: Request) -> JSONResponse:
        given = await read_object(request)
        if given is None:
            return JSONResponse(my_tools.invalid_request())
        return JSONResponse(await anyio.to_thread.run_sync(answer, given.get("tool_name"), given.get("values")))

    return Route("/check", check, methods=["POST"])


def stopped_route(calls: MyToolCalls) -> Route:
    """POST /stopped: while the student decides, VansPod asks if the call of this call_id cannot run any more."""
    async def stopped(request: Request) -> JSONResponse:
        given = await read_object(request)
        if given is None or not isinstance(given.get("call_id"), str):
            return JSONResponse(my_tools.refuse("invalid_request", "要求的格式不對。請給 call_id（/check 回答的那個）。"))
        return JSONResponse({"ok": True, "stopped": calls.is_stopped(given["call_id"])})

    return Route("/stopped", stopped, methods=["POST"])


async def read_object(request: Request) -> dict | None:
    """The JSON object in the body, or None when there is another thing."""
    try:
        given = json.loads(await request.body())
    except (ValueError, RecursionError):
        return None
    return given if isinstance(given, dict) else None


def take_lock(path: Path) -> IO:
    """The open lock file. The system frees the lock when this process ends, also after a crash."""
    lock = path.open("a+b")
    try:
        if os.name == "nt":
            import msvcrt
            lock.seek(0)   # each process must lock the same byte
            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except (PermissionError, BlockingIOError) as error:
        lock.close()
        raise AlreadyOpen("同一個資料夾已經開著另一個 VCStage，「我的工具」由先開的 VCStage 提供。") from error
    except BaseException:
        lock.close()
        raise
    return lock


class Guard:
    """ASGI middleware: each request must come from a program on this computer that knows the code.
    It calls on_allowed for each such request that is not of a PEAS agent."""

    def __init__(self, app, code: str, on_allowed: Callable[[], None]):
        self._app, self._on_allowed = app, on_allowed
        self._code = code.encode()

    async def __call__(self, scope, receive, send) -> None:
        refused = None if scope["type"] == "lifespan" else self._refuse(Headers(scope=scope))
        if refused is None and scope["type"] != "lifespan" and FROM_PEAS not in Headers(scope=scope):
            self._on_allowed()
        await (refused or self._app)(scope, receive, send)

    def _refuse(self, headers: Headers) -> JSONResponse | None:
        # A web page always sends Origin with a POST. A Host with another name is a DNS rebinding attack.
        if "origin" in headers or not host_names_this_computer(headers.get("host", "")):
            return refusal(403, "forbidden", "只有這台電腦上的程式可以使用「我的工具」，網站不可以。")
        if not hmac.compare_digest(headers.get("x-vcstage-code", "").encode(), self._code):
            return refusal(401, "wrong_code", "連線代碼不對。請重新讀取 .vcstage/connection.key。")
        return None


def refusal(status: int, error: str, message: str) -> JSONResponse:
    return JSONResponse({"ok": False, "error": error, "message": message}, status_code=status)
