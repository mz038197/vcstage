"""The tools of a PEAS agent (docs/adr/0014): what the student switches on in the window of the agent, the MCP servers that the
agent gets with one message, and what the student reads when one is missing.

servers() is asked again for each message, because the address, the code, the key and the choices of the student can change.
The code and the linked key go only through stdin to the PEAS program (peas/peas_protocol.py): this file never puts them into a
file, a log, an error or a chat.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Protocol

from . import peas_choices, peas_vans_mcp
from .agent_tools import VANS_MCP_HOST
from .agent_work import Stop
from .peas import peas_protocol as protocol
from .peas_choices import BadChoices

MY_TOOLS, VANS_MCP = "my-tools", protocol.VANS_MCP   # the name of a server is only for VCStage and the PEAS program
MY_TOOLS_NAMES = ["list_my_tools", "use_my_tool"]   # my_tools_mcp.py has them. It imports mcp, so it is not imported here
FROM_PEAS = "X-VCStage-From-PEAS"   # so that the tool port does not take it for VansPod (tool_connection.py)
VANS_MCP_URL = f"https://{VANS_MCP_HOST}/mcp/"   # a test puts another address here
NEW_AGENT = {"my_tools": True, "vans_mcp": []}   # the keys in peas_choices.py, and what a new agent has
MISSING = {   # what the agent cannot use, and what the student can do
    MY_TOOLS: ("我的工具", "請關掉開著這個專案的 VCStage，再執行 uv run app。還是不行就問老師。"),
    VANS_MCP: ("vans-mcp", "請檢查網路，再試一次。還是不行就到「連線設定」第 3 步重新連結，或問老師。"),
}


class Port(Protocol):
    """The part of tool_port.ToolPort that counts here."""
    number: int
    code: str


MyToolsPort = Callable[[], tuple[Port | None, str]]   # the open tool port, or None and why it did not open


@dataclass
class Given:
    """servers: "mcp_servers" of a start. notices: what the student must know before the answer.
    about: what the agent must know about its tools."""
    servers: dict[str, dict] = field(default_factory=dict)
    notices: list[str] = field(default_factory=list)
    about: list[str] = field(default_factory=list)


def servers(root: Path, file: str, my_tools_port: MyToolsPort, key: str) -> Given:
    """What the agent of this Agent 設定 can use now. key: the linked one (router_link.py). Only vans-mcp gets it."""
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
    ticked = peas_vans_mcp.known(choices["vans_mcp"])
    if ticked:
        given.servers[VANS_MCP] = {"url": VANS_MCP_URL, "headers": {"Authorization": f"Bearer {key}"}, "tools": ticked}
        given.about.append(peas_vans_mcp.ABOUT)
    return given


def read(root: Path, file: str) -> dict:
    """The choices of the tools, with the defaults of a new agent, or BadChoices."""
    found = peas_choices.read(root, file)
    choices = {key: found.get(key, default) for key, default in NEW_AGENT.items()}
    for key, value in choices.items():
        if type(value) is not type(NEW_AGENT[key]):
            raise BadChoices(file, f"的 {key} 不對")
    if not all(isinstance(one, str) for one in choices["vans_mcp"]):
        raise BadChoices(file, "的 vans_mcp 不對")
    return choices


# --- the window of an agent


def shown(root: Path, file: str, my_tools_port: MyToolsPort, link_problem: str | None = None) -> dict:
    """The setting "tools" of the window (peas-tools.js): {peas: true, groups, note}. groups:
    [{name, note, ticks: [{id, name, about, on, warning}]}], or None when the student cannot change them here, and note says why.
    warning: what the student reads when they tick it, or None. link_problem: why the linked key does not work, or None."""
    try:
        choices = read(root, file)
    except BadChoices as bad:
        return {"peas": True, "groups": None, "note": str(bad)}
    port, why = my_tools_port()
    return {"peas": True, "note": None, "groups": [
        {"name": "我的工具", "note": no_server(MY_TOOLS, why) if why and not port else None,
         "ticks": [{"id": "my_tools", "name": "可以用我的工具", "about": "你在 tools/ 做的工具，全部一起打開或關掉。",
                    "warning": None, "on": choices["my_tools"]}]},
        {"name": VANS_MCP, "note": (link_problem or "") + peas_vans_mcp.NOTE, "ticks": peas_vans_mcp.ticks(choices["vans_mcp"])}]}


def choices_of(ticks) -> dict:
    """The changes for peas_choices.py from what the window sends: {id of a tick: true or false}. A Stop: not of this window."""
    if not isinstance(ticks, dict) or not ticks or not all(isinstance(on, bool) for on in ticks.values()):
        raise Stop("wrong_choice")
    vans_mcp = {id: on for id, on in ticks.items() if id in peas_vans_mcp.IDS}
    new = {id: on for id, on in ticks.items() if id not in vans_mcp}
    if not new.keys() <= {"my_tools"}:
        raise Stop("wrong_choice")
    if vans_mcp:
        new["vans_mcp"] = lambda before: peas_vans_mcp.with_changes(before or [], vans_mcp)
    return new


# --- a server that does not connect


def no_server(server: str, why: str) -> str:
    """What the student reads about a server of servers() that does not connect."""
    name, repair = MISSING[server]
    return f"這次接不上「{name}」，所以 agent 不能用它。其他的照常。原因：{why.rstrip('。')}。{repair}"


def no_tools(server: str, ids: list[str]) -> str:
    """What the student reads about tools that servers() named and the server does not have."""
    names = "、".join(f"「{peas_vans_mcp.name_of(id)}」" for id in ids)
    return f"「{MISSING[server][0]}」現在沒有{names}，所以 agent 不能用。其他的照常。請告訴老師。"
