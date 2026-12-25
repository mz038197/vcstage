"""The tools of a PEAS agent (docs/adr/0014): what the student switches on in the window of the agent, the MCP servers and the
builtin tools of peas-agent-core that the agent gets with one message, and what the student reads when one is missing.

這台電腦 is only for an agent whose warning the student agreed to on this computer (peas_agreement.py). The ticks come with
git, and the Coding Agent can change them, so a tick alone is not enough. Its file tools also have limits: peas/peas_files.py.

servers() is asked again for each message, because the address, the code and the choices of the student can change. The code
goes only through stdin to the PEAS program (peas/peas_protocol.py): never into a file, a log, an error or a chat.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Protocol

from . import peas_agreement, peas_choices
from .agent_work import Stop
from .peas_choices import BadChoices

MY_TOOLS = "my-tools"   # the name of a server is only for VCStage and the PEAS program
MY_TOOLS_NAMES = ["list_my_tools", "use_my_tool"]   # my_tools_mcp.py has them. It imports mcp, so it is not imported here
FROM_PEAS = "X-VCStage-From-PEAS"   # so that the tool port does not take it for VansPod (tool_connection.py)
NEW_AGENT = {"my_tools": True, "files": False, "commands": False}   # the keys in peas_choices.py, and what a new agent has
# 這台電腦: the tick, and the builtin tools of peas-agent-core that it gives. The other ones, such as its web tools, are for nobody
THIS_COMPUTER = {"files": ["read_file", "write_file", "edit_file", "list_dir"], "commands": ["exec"]}
WARNING = ("agent 用這些工具以前不會再問你。執行指令可能會刪掉或改掉專案外的檔案，也讀得到放密鑰的檔案，例如 .env。"
           "讀寫檔案可以改這個專案的程式和設定，包括這裡的勾選。網頁、檔案或別人的訊息裡的文字，也可能讓 agent 這樣做。"
           "這是你自己的電腦，要由你自己承擔。")
NOT_AGREED = "這個 agent 勾了「這台電腦」的工具，但是你在這台電腦還沒有看過警告並同意，所以這次它不能用這些工具。"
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
    """servers and builtin_tools: "mcp_servers" and "builtin_tools" of a start. notices: what the student must know before the
    answer. asks: the student did not agree to 這台電腦 yet (NOT_AGREED)."""
    servers: dict[str, dict] = field(default_factory=dict)
    builtin_tools: list[str] = field(default_factory=list)
    asks: bool = False
    notices: list[str] = field(default_factory=list)


def servers(root: Path, file: str, my_tools_port: MyToolsPort, *, this_computer: bool) -> Given:
    """What the agent of this Agent 設定 can use now.
    this_computer: True only for the chat with the student. A 網頁提問 never gets these tools, also when they are ticked."""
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
    ticked = [tool for key, names in THIS_COMPUTER.items() if choices[key] for tool in names]
    if this_computer and ticked:
        if peas_agreement.has(root, file):
            given.builtin_tools = ticked
        else:
            given.asks = True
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
    or None when the student cannot change them here, and note says why. A group with a warning: {text, agreed}, and the student
    must agree one time before a tick of it counts."""
    try:
        choices = read(root, file)
    except BadChoices as bad:
        return {"peas": True, "groups": None, "note": str(bad)}
    port, why = my_tools_port()
    return {"peas": True, "note": None, "groups": [
        {"name": "我的工具", "note": no_server(MY_TOOLS, why) if why and not port else None,
         "ticks": [{"id": "my_tools", "name": "可以用我的工具", "about": "你在 tools/ 做的工具，全部一起打開或關掉。",
                    "on": choices["my_tools"]}]},
        {"name": "這台電腦", "note": None, "warning": {"text": WARNING, "agreed": peas_agreement.has(root, file)},
         "ticks": [{"id": "files", "name": "讀寫檔案", "about": "只有這個專案裡的檔案。放密鑰的檔案不行，例如 .env。", "on": choices["files"]},
                   {"id": "commands", "name": "執行指令", "about": "在這台電腦執行指令，不限於這個專案。", "on": choices["commands"]}]}]}


def choices_of(root: Path, file: str, ticks) -> tuple[dict, bool]:
    """What the window sends: {id of a tick: true or false}, and agree: true when the student agreed to the warning now.
    Gives the keys of peas_choices.py, and if the student agreed now. A Stop: not of this window, or an agreement is missing."""
    if not isinstance(ticks, dict) or not ticks or not all(key in (*NEW_AGENT, "agree") and isinstance(on, bool) for key, on in ticks.items()):
        raise Stop("wrong_choice")
    choices, agrees = {key: on for key, on in ticks.items() if key != "agree"}, ticks.get("agree", False)
    if "agree" in ticks and not agrees:
        raise Stop("wrong_choice")
    if any(choices.get(key) for key in THIS_COMPUTER) and not agrees and not peas_agreement.has(root, file):
        raise Stop("not_agreed", "還沒有儲存。要用「這台電腦」的工具，請先看警告，再勾「我看過了，我同意」。")
    return choices, agrees


# --- a server that does not connect


def no_server(server: str, why: str) -> str:
    """What the student reads about a server of servers() that does not connect."""
    name, repair = MISSING[server]
    return f"這次接不上「{name}」，所以 agent 不能用它。其他的照常。原因：{why.rstrip('。')}。{repair}"
