"""The tools of a PEAS agent (docs/adr/0014): what the student switches on in the window of the agent, the MCP servers that the
agent gets with one message, and what the student reads when one is missing.

servers() is asked again for each message, because the address, the code and the choices of the student can change. The code
goes only through stdin to the PEAS program (peas/peas_protocol.py): never into a file, a log, an error or a chat.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Protocol

from . import peas_choices
from .agent_work import Stop
from .peas_choices import BadChoices

MY_TOOLS = "my-tools"   # the name of a server is only for VCStage and the PEAS program
MY_TOOLS_NAMES = ["list_my_tools", "use_my_tool"]   # my_tools_mcp.py has them. It imports mcp, so it is not imported here
FROM_PEAS = "X-VCStage-From-PEAS"   # so that the tool port does not take it for VansPod (tool_connection.py)
NEW_AGENT = {"my_tools": True}   # the keys in peas_choices.py, and what a new agent has
MISSING = {   # what the agent cannot use, and what the student can do
    MY_TOOLS: ("我的工具", "請關掉開著這個專案的 VCStage，再執行 uv run app。還是不行就問老師。"),
}


class Port(Protocol):
    """The part of tool_port.ToolPort that counts here."""
    number: int
    code: str


MyToolsPort = Callable[[], tuple[Port | None, str]]   # the open tool port, or None and why it did not open


@dataclass
class Given:
    """servers: "mcp_servers" of a start. notices: what the student must know before the answer."""
    servers: dict[str, dict] = field(default_factory=dict)
    notices: list[str] = field(default_factory=list)


def servers(root: Path, file: str, my_tools_port: MyToolsPort) -> Given:
    """What the agent of this Agent 設定 can use now."""
    given = Given()
    try:
        choices = read(root, file)
    except BadChoices as bad:   # nobody knows what the student switched off
        given.notices.append(f"這次 agent 沒有工具可以用。{bad}")
        return given
    port, why = my_tools_port() if choices["my_tools"] else (None, "")
    if port:
        given.servers[MY_TOOLS] = {"url": f"http://127.0.0.1:{port.number}/mcp", "headers": {"X-VCStage-Code": port.code, FROM_PEAS: "1"},
                                   "tools": MY_TOOLS_NAMES}
    elif why:   # "": nobody opened it yet
        given.notices.append(no_server(MY_TOOLS, why))
    return given


def read(root: Path, file: str) -> dict:
    """The choices of the tools, with the defaults of a new agent, or BadChoices."""
    found = peas_choices.read(root, file)
    choices = {key: found.get(key, default) for key, default in NEW_AGENT.items()}
    for key, value in choices.items():
        if type(value) is not type(NEW_AGENT[key]):
            raise BadChoices(file, f"的 {key} 不對")
    return choices


# --- the window of an agent


def shown(root: Path, file: str, my_tools_port: MyToolsPort) -> dict:
    """The setting "tools" of the window (peas-tools.js): {peas: true, groups, note}. groups: [{name, note, ticks: [{id, name, about, on}]}],
    or None when the student cannot change them here, and note says why."""
    try:
        choices = read(root, file)
    except BadChoices as bad:
        return {"peas": True, "groups": None, "note": str(bad)}
    port, why = my_tools_port()
    return {"peas": True, "note": None, "groups": [
        {"name": "我的工具", "note": no_server(MY_TOOLS, why) if why and not port else None,
         "ticks": [{"id": "my_tools", "name": "可以用我的工具", "about": "你在 tools/ 做的工具，全部一起打開或關掉。",
                    "on": choices["my_tools"]}]}]}


def choices_of(ticks) -> dict:
    """The keys of peas_choices.py from what the window sends: {id of a tick: true or false}. A Stop: not of this window."""
    if not isinstance(ticks, dict) or not ticks or not all(key == "my_tools" and isinstance(on, bool) for key, on in ticks.items()):
        raise Stop("wrong_choice")
    return dict(ticks)


# --- a server that does not connect


def no_server(server: str, why: str) -> str:
    """What the student reads about a server of servers() that does not connect."""
    name, repair = MISSING[server]
    return f"這次接不上「{name}」，所以 agent 不能用它。其他的照常。原因：{why.rstrip('。')}。{repair}"
