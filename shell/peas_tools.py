"""The MCP servers that a PEAS agent gets with one message (docs/adr/0014), and what the student reads when one is missing.

servers() is asked again for each message, because the address, the code and the choices of the student can change. The code
goes only through stdin to the PEAS program (peas/peas_protocol.py): never into a file, a log, an error or a chat.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Protocol

MY_TOOLS = "my-tools"   # the name of a server is only for VCStage and the PEAS program
MY_TOOLS_NAMES = ["list_my_tools", "use_my_tool"]   # my_tools_mcp.py has them. It imports mcp, so it is not imported here
FROM_PEAS = "X-VCStage-From-PEAS"   # so that the tool port does not take it for VansPod (tool_connection.py)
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
    port, why = my_tools_port()
    if port:
        given.servers[MY_TOOLS] = {"url": f"http://127.0.0.1:{port.number}/mcp", "headers": {"X-VCStage-Code": port.code, FROM_PEAS: "1"},
                                   "tools": MY_TOOLS_NAMES}
    elif why:   # "": nobody opened it yet
        given.notices.append(no_server(MY_TOOLS, why))
    return given


def no_server(server: str, why: str) -> str:
    """What the student reads about a server of servers() that does not connect."""
    name, repair = MISSING[server]
    return f"這次接不上「{name}」，所以 agent 不能用它。其他的照常。原因：{why.rstrip('。')}。{repair}"
