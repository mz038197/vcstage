"""The 確認視窗: the window in which the student makes and changes an agent, on a port of its own (docs/adr/0010).

start() opens it next to the stage, and VCStage shows it in a frame on top of everything. The rules for the agents
are in shell/project_agents.py: the main program gives its functions to start(). This file must not import mcp:
the window opens also when the tool port cannot start.

The address is url + "#do=create", or with a file: url + "#do=edit&file=agent_k3f9". "send" goes on with half done work.
"agent" shows one agent (agent_details.py): it has a file, a name, or the number of an agent or of its App.
"connect" has a name, the number of an agent, or both: url + "#do=connect&name=出題老師&agent_id=88" (agent_work.Asked).
&agent=3: the Coding Agent asked for this window, with the request of this number (agent_command.WindowRequests). It is
only a text for the student: it does not agree to anything.
&page=1: the student came from the hint of a page, and at the end the window sends the student back to the page.
The window asks for a plan, and the button of the student answers it with the plan_id. The window tells VCStage only
"agent-window:" and one of these words: pressed, done, close, chat, checked, step3#… and now#…
(tell() in shell/static/agent-window/window.js).

The same port has the entries for the commands of the Coding Agent, /command/... (agent_command.py). They need the code
of .vcstage/agent.key and refuse each Origin, so no web page can use them. The code opens nothing under /window/, and it
must not get into a log, an error or an answer.

The browser also comes back here from the page of the router after 連結 (router_link.RETURN_PATH). Another site sends it, so
this one GET needs no Origin of ours: router_link.py accepts only the return of the newest 連結, one time.
"""

from __future__ import annotations

import hmac
import json
import secrets
from contextlib import suppress
from dataclasses import dataclass
from functools import partial
from html import escape
from pathlib import Path
from typing import IO, Callable

import anyio.to_thread
from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from starlette.datastructures import Headers

from . import peas_docs, peas_docs_change
from .agent_command import Commands
from .agent_files import file_name_problem
from .agent_work import Stop
from .file_lock import AlreadyOpen, take_lock  # noqa: F401 (start() can raise AlreadyOpen)
from .local_port import LocalPort
from .look import LookStatic
from .my_tools_page import Guard, read_object
from .router_link import RETURN_PATH
from .this_computer import from_this_computer

STATIC = Path(__file__).resolve().parent / "static"
ELSEWHERE = "同一個資料夾已經開著另一個 VCStage。請在先開的那一個操作。"
DocsRoot = Callable[[], Path | None]   # the project folder with the 參考資料, or None when the project uses Agent Builder
Returned = Callable[[list[tuple[str, str]]], None]   # router_link.RouterLink.finish with the names and values of the address


@dataclass(frozen=True)
class AgentWork:
    """What the window can ask for. Each function blocks, gives a dict, and does not raise for an expected failure."""
    plan: Callable[..., dict]     # plan(do, file=None, name=, agent_id=, want=, app_id=): what to show, and its plan_id. It changes nothing
    answer: Callable[..., dict]   # answer(plan_id, choice, given): the button that the student pressed
    models: Callable[[int], dict]   # models(provider_id): the models of a provider of the Space. It changes nothing
    work: Callable[[], dict]      # {"running": ..., "last": ...}: the window shows it after F5


class WindowPort(LocalPort):
    """The running window. It holds the lock of the project folder until stop()."""

    def __init__(self, stage_port: int, agents: AgentWork, lock: IO, key: Path, commands: Commands | None,
                 returned: Returned | None, docs_root: DocsRoot | None, stage: Path):
        self._lock, self._key, self._code = lock, key, secrets.token_urlsafe(32)
        super().__init__(Guard(make_app(agents, commands, returned, docs_root, stage), stage_port,
                               partial(is_allowed, code=self._code), refusal))
        self.url = f"http://127.0.0.1:{self.number}/"

    def run(self) -> None:
        super().run()
        self._key.write_text(json.dumps({"port": self.number, "code": self._code}), encoding="utf-8")

    def stop(self) -> None:
        super().stop()
        with suppress(OSError):   # an old one opens nothing
            self._key.unlink(missing_ok=True)
        self._lock.close()


def start(root: Path, stage_port: int, agents: AgentWork, commands: Commands | None = None,
          returned: Returned | None = None, docs_root: DocsRoot | None = None) -> WindowPort:
    """Open the window of this project, and write agent.key for its commands. Only the VCStage on stage_port can show it.
    Raises AlreadyOpen when another VCStage has the same folder open."""
    folder = root / ".vcstage"
    folder.mkdir(exist_ok=True)
    lock = take_lock(folder / "agent.lock", ELSEWHERE)
    port = None
    try:
        port = WindowPort(stage_port, agents, lock, folder / "agent.key", commands, returned, docs_root, root / "stage")
        port.run()
        return port
    except BaseException:
        if port is not None:
            port.stop()
        lock.close()
        raise


def make_app(agents: AgentWork, commands: Commands | None = None, returned: Returned | None = None,
             docs_root: DocsRoot | None = None, stage: Path | None = None) -> FastAPI:
    """stage: the folder with the 外觀. Without it, the window has the original colours."""
    answers: dict[str, dict | None] = {}   # the request of the window: its answer, or None while the work runs
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    app.mount("/static", LookStatic(stage and (lambda: stage), directory=STATIC))

    @app.get("/")
    def outside():
        """The window without any agent: its script asks for the rest."""
        return FileResponse(STATIC / "agent-window" / "index.html")

    @app.post("/window/plan")
    async def plan(request: Request):
        """What the window shows. A POST, because it can ask the platform: another web site must not start that."""
        given = await read_object(request)
        file = given.get("file")
        if file is not None and not is_file_name(file):
            return no_such_file()
        asked = {key: given[key] for key in ("name", "want") if text(given.get(key))}
        for key in ("agent_id", "app_id"):
            if given.get(key) is not None:
                if type(given[key]) is not int:
                    return wrong_choice()
                asked[key] = given[key]
        if given.get("without_old") is True:
            asked["without_old"] = True
        return await anyio.to_thread.run_sync(lambda: agents.plan(text(given.get("do")), file, **asked))

    @app.post("/window/models")
    async def models(request: Request):
        """The models of the provider that the student just chose: {"provider_id"}. A POST, as /window/plan."""
        number = (await read_object(request)).get("provider_id")
        if type(number) is not int:
            return wrong_choice()
        return await anyio.to_thread.run_sync(agents.models, number)

    @app.post("/window/answer")
    async def answer(request: Request):
        """The button that the student pressed: {"plan_id", "choice"}, and for some choices "fields", "space_id",
        "agent_id", "app_id" or "changes". The plan knows the agent and what each choice does. agent: the number in the address.
        request: a name that the window chose, to find the answer again when it did not arrive.
        The work goes on when the student closes the window."""
        given = await read_object(request)
        if commands and type(given.get("agent")) is int:
            commands.requests.pressed(given["agent"])
            result = await find_answer(given)
            commands.requests.answered(given["agent"], result)
            return result
        return await find_answer(given)

    async def find_answer(given: dict) -> dict:
        name = text(given.get("request"))
        if not name:
            return await do_what_it_asks(given)
        answers[name] = None
        try:
            answers[name] = await do_what_it_asks(given)
        except BaseException:   # an error of VCStage: nothing runs any more
            answers.pop(name, None)
            raise
        return answers[name]

    async def do_what_it_asks(given: dict) -> dict:
        chosen = {"space_id": given.get("space_id"), "agent_id": given.get("agent_id")}
        if "app_id" in given:   # an account that cannot list the agents knows only this number
            chosen["app_id"] = given["app_id"]
        if any(number is not None and type(number) is not int for number in chosen.values()):   # a bool is an int too
            return wrong_choice()
        fields = given.get("fields") if isinstance(given.get("fields"), dict) else {}
        chosen["fields"] = {key: text(value) for key, value in fields.items()}
        if "changes" in given:   # of the window of an agent. agent_save.py checks what is in it
            chosen["changes"] = given["changes"]
        return await anyio.to_thread.run_sync(agents.answer, text(given.get("plan_id")), text(given.get("choice")), chosen)

    @app.get("/window/work")
    def work(request: str | None = None):
        """What runs now, and the last result. With a request, also {"answer": ...} of only this one. The answer is
        None while it runs. The whole "request" is None when VCStage did not get it."""
        if request is None:
            return agents.work()
        mine = {"answer": answers[request]} if request in answers else None
        return {**agents.work(), "request": mine}

    if commands:
        add_commands(app, commands)
    if returned:
        add_return(app, returned)
    if docs_root:
        add_docs(app, docs_root)
    return app


def add_docs(app: FastAPI, docs_root: DocsRoot) -> None:
    """加檔案 and 刪除 of the 參考資料 (peas_docs_change.py). They count at once, so they need no plan."""
    @app.post("/window/docs/add")
    async def add(request: Request, name: str = "", replace: bool = False):
        """The body is the file. replace: the student agreed to 換掉."""
        root = docs_root()
        if root is None:
            return other_source()
        content = await read_at_most(request, peas_docs.MOST_BYTES)
        if content is None:
            return failure("too_large", f"「{name}」不能用：{peas_docs.TOO_LARGE}。")
        return await anyio.to_thread.run_sync(peas_docs_change.add, root, name, content, replace)

    @app.post("/window/docs/delete")
    async def delete(request: Request):
        """{"name": as the window shows it}"""
        name, root = text((await read_object(request)).get("name")), docs_root()
        if root is None:
            return other_source()
        return await anyio.to_thread.run_sync(peas_docs_change.delete, root, name)


async def read_at_most(request: Request, most: int) -> bytes | None:
    """The body, or None as soon as it is larger. The rest does not come in then."""
    content = bytearray()
    async for piece in request.stream():
        content += piece
        if len(content) > most:
            return None
    return bytes(content)


def other_source() -> dict:
    return failure("other_source", "這個專案現在用 Agent Builder，不能用參考資料。請關掉這個視窗。")


def add_return(app: FastAPI, returned: Returned) -> None:
    @app.get(RETURN_PATH)
    def back_from_the_router(request: Request):
        """The end of a 連結, in the tab of the router. The page says only if it worked."""
        try:
            returned(request.query_params.multi_items())
        except Stop as stop:
            return return_page("沒有連結成功", str(stop), 400)
        return return_page("連結好了", "可以關掉這個分頁，回到 VCStage。第 3 步的 vans-mcp 會變成綠燈。", 200)


def return_page(title: str, message: str, status: int) -> HTMLResponse:
    # no-referrer: the code of the router is in the address
    return HTMLResponse(f"""<!doctype html>
<html lang="zh-Hant"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{escape(title)}</title><link rel="icon" href="/static/favicon.svg" type="image/svg+xml">
<link rel="stylesheet" href="/static/css/style.css"><link rel="stylesheet" href="/static/look.css">
<link rel="stylesheet" href="/static/agent-window/window.css"></head>
<body><div class="win" role="main"><h1>{escape(title)}</h1><p>{escape(message)}</p></div></body></html>
""", status_code=status, headers={"Referrer-Policy": "no-referrer"})


def add_commands(app: FastAPI, commands: Commands) -> None:
    @app.post("/window/cancel")
    async def cancel(request: Request):
        """The student closed the window that the Coding Agent asked for: {"agent": the number in the address}."""
        given = await read_object(request)
        if type(given.get("agent")) is int:
            commands.requests.cancelled(given["agent"])
        return {"ok": True}

    @app.post("/command/{name}")
    async def command(name: str, request: Request):
        """shell/agent.py asks here. The work goes on when the command does not wait any more."""
        if not commands.knows(name):
            return JSONResponse(failure("no_such_command", "沒有這個指令。"), status_code=404)
        return await anyio.to_thread.run_sync(commands.run, name, await read_object(request))


def text(value) -> str:
    return value if isinstance(value, str) else ""


def is_file_name(file) -> bool:
    """The file becomes a part of a path, so it must be only a name."""
    return isinstance(file, str) and file_name_problem(file) is None


def wrong_choice() -> dict:
    return failure("wrong_choice", "找不到你選的那一個。請再選一次。")


def no_such_file() -> dict:
    return failure("no_such_file", "agents/ 裡沒有這個檔案。")


def failure(code: str, message: str) -> dict:
    return {"ok": False, "code": code, "message": message, "details": None, "retry": False, "file": None}


def is_allowed(scope, code: str = "") -> bool:
    """docs/design/make-agent.md, section 4.2. The Host must also have the number of this port.
    code: of the commands. Without one, no command can come in."""
    headers = Headers(scope=scope)
    number = scope["server"][1]
    if headers.get("host", "").lower() not in (f"127.0.0.1:{number}", f"localhost:{number}"):
        return False
    if is_command(scope):
        return "origin" not in headers and from_this_computer(scope) and has_code(headers, code)
    if scope["path"] == RETURN_PATH:   # the browser comes from the router, so this is another site
        return scope["method"] == "GET" and (scope.get("client") or ("",))[0] == "127.0.0.1"
    reads = scope["method"] in ("GET", "HEAD")
    if reads and scope["path"] == "/":   # the frame in VCStage opens it from another origin
        return True
    # A browser sends Origin with each POST. from_this_computer() then checks that it is the window itself.
    return from_this_computer(scope) and (reads or "origin" in headers)


def is_command(scope) -> bool:
    return scope["path"].startswith("/command/")


def has_code(headers: Headers, code: str) -> bool:
    return bool(code) and hmac.compare_digest(headers.get("x-vcstage-code", "").encode(), code.encode())


def refusal(scope) -> JSONResponse:
    if is_command(scope):   # it does not say if the code was wrong or something else
        return JSONResponse(failure("forbidden", "只有這個專案的指令可以這樣做。"), status_code=403)
    return JSONResponse(failure("forbidden", "只有這台電腦上 VCStage 的「建立 agent」視窗可以這樣做。"), status_code=403)
