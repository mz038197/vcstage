"""Only this computer: the check for the entries that use the student's account (docs/adr/0007).

"This computer" is the one that runs uv run app. Each entry of the stage server is closed to other computers and to
other web sites, except the open list below. So a new entry is closed until someone adds it to the list.
This file must not import mcp: the stage must open also when the tool part cannot start.
"""

from __future__ import annotations

import re

from starlette.datastructures import Headers
from starlette.responses import JSONResponse

# Classmates use these with uv run app --host 0.0.0.0 (docs/adr/0004).
OPEN_ENTRIES = {("GET", "/"), ("POST", "/api/db/sql"), ("POST", "/api/stage/check"), ("GET", "/api/stage/events")}
OPEN_FOLDERS = ("/static", "/stage")


def host_names_this_computer(host: str) -> bool:
    """True when this Host header is 127.0.0.1 or localhost, with or without a port.

    It checks only this header. That alone does not prove that a request comes from this computer.
    The stage server uses from_this_computer(). The tool port also listens only on 127.0.0.1 and asks for the code.
    """
    return re.fullmatch(r"(127\.0\.0\.1|localhost)(:\d+)?", host, re.I) is not None


def from_this_computer(scope) -> bool:
    """True when the student's own VCStage page, or a program on this computer, sent this request."""
    headers = Headers(scope=scope)
    host = headers.get("host", "")
    return (
        (scope.get("client") or ("",))[0] in ("127.0.0.1", "::1")
        and host_names_this_computer(host)
        and all(origin == f"http://{host}".lower() for origin in headers.getlist("origin"))
        and all(site in ("same-origin", "none") for site in headers.getlist("sec-fetch-site"))
        and not any(name == "forwarded" or name.startswith("x-forwarded-") for name in headers.keys())
    )


def is_open(scope) -> bool:
    if scope["type"] != "http":   # a WebSocket: a browser sends it from each web site, and the open list has none
        return False
    path = scope["path"]
    return (scope.get("method"), path) in OPEN_ENTRIES or any(
        path == folder or path.startswith(folder + "/") for folder in OPEN_FOLDERS)


class ThisComputerOnly:
    """ASGI middleware around the stage server. It answers 403 before an entry runs."""

    def __init__(self, app):
        self._app = app

    async def __call__(self, scope, receive, send) -> None:
        allowed = scope["type"] == "lifespan" or is_open(scope) or from_this_computer(scope)
        await (self._app if allowed else refusal(scope))(scope, receive, send)


def refusal(scope) -> JSONResponse:
    url = f"http://127.0.0.1:{scope['server'][1]}/"   # the port that VCStage listens on, not the port in Host
    use = "用朗讀、語音輸入、即時字幕、即時通話、即時口譯和決策" if scope["path"].startswith("/api/ai/") else "聊天、問 agent 和改設定"
    return JSONResponse({
        "error": f"只有開這個專案的電腦可以{use}。如果這就是那台電腦，請改開 {url}。",
        "code": "not_this_computer",
        "url": url,
    }, status_code=403)
