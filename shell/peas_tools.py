"""The tools of a PEAS agent (docs/adr/0014): what the student switches on in the window of the agent, the MCP servers and the
builtin tools of peas-agent-core that the agent gets with one message, and what the student reads when one is missing.

這台電腦 is only for an agent whose warning the student agreed to on this computer (peas_agreement.py). The ticks come with
git, and the Coding Agent can change them, so a tick alone is not enough. Its file tools also have limits: peas/peas_files.py.
The Skills need no tick (docs/adr/0019): with one, each agent gets read_file, but only for the files of the Skills.
The 參考資料 need no tick either (docs/adr/0020): with one, each agent gets the two tools of peas_docs_mcp.py.

servers() is asked again for each message, because the address, the code, the key and the choices of the student can change.
The code and the linked key go only through stdin to the PEAS program (peas/peas_protocol.py): this file never puts them into a
file, a log, an error or a chat.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Protocol

from . import peas_agreement, peas_choices, peas_docs, peas_skills, peas_vans_mcp
from .agent_tools import VANS_MCP_HOST
from .agent_work import Stop
from .peas import peas_protocol as protocol
from .peas_choices import BadChoices

MY_TOOLS, DOCS, VANS_MCP = "my-tools", "docs", protocol.VANS_MCP   # the name of a server is only for VCStage and the PEAS program
MY_TOOLS_NAMES = ["list_my_tools", "use_my_tool"]   # my_tools_mcp.py has them. It imports mcp, so it is not imported here
DOCS_PATH = "/docs/mcp"   # on the tool port. VansPod does not know it
FROM_PEAS = "X-VCStage-From-PEAS"   # so that the tool port does not take it for VansPod (tool_connection.py)
VANS_MCP_URL = f"https://{VANS_MCP_HOST}/mcp/"   # a test puts another address here
# The keys in peas_choices.py, and what a new agent has
NEW_AGENT = {"my_tools": True, "files": False, "commands": False, "vans_mcp": []}
READ = "read_file"   # the only builtin tool that an agent can also get without 這台電腦
# 這台電腦: the tick, and the builtin tools of peas-agent-core that it gives. The other ones, such as its web tools, are for nobody
THIS_COMPUTER = {"files": [READ, "write_file", "edit_file", "list_dir"], "commands": ["exec"]}
WARNING = ("agent 用這些工具以前不會再問你。執行指令可能會刪掉或改掉專案外的檔案，也讀得到放密鑰的檔案，例如 .env。"
           "讀寫檔案可以改這個專案的程式和設定，包括這裡的勾選。網頁、檔案或別人的訊息裡的文字，也可能讓 agent 這樣做。"
           "這是你自己的電腦，要由你自己承擔。")
NOT_AGREED = "這個 agent 勾了「這台電腦」的工具，但是你在這台電腦還沒有看過警告並同意，所以這次它不能用這些工具。"
OPEN_AGAIN = "請關掉開著這個專案的 VCStage，再執行 uv run app。還是不行就問老師。"
NO_SKILL = f"還沒有，可以放在 {peas_skills.FOLDER}/"
MISSING = {   # what the agent cannot use, and what the student can do
    MY_TOOLS: ("我的工具", OPEN_AGAIN),
    DOCS: ("參考資料", OPEN_AGAIN),
    VANS_MCP: ("vans-mcp", "請檢查網路，再試一次。還是不行就到「連線設定」第 3 步重新連結，或問老師。"),
}


class Port(Protocol):
    """The part of tool_port.ToolPort that counts here."""
    number: int
    code: str


MyToolsPort = Callable[[], tuple[Port | None, str]]   # the open tool port, or None and why it did not open


@dataclass
class Given:
    """servers, builtin_tools and file_limit: "mcp_servers", "builtin_tools" and "file_limit" of a start. notices: what the
    student must know before the answer. asks: the student did not agree to 這台電腦 yet (NOT_AGREED). about: what the agent must know about its tools."""
    servers: dict[str, dict] = field(default_factory=dict)
    builtin_tools: list[str] = field(default_factory=list)
    file_limit: str = protocol.ONLY_SKILLS
    asks: bool = False
    notices: list[str] = field(default_factory=list)
    about: list[str] = field(default_factory=list)


def servers(root: Path, file: str, my_tools_port: MyToolsPort, key: str, *, this_computer: bool) -> Given:
    """What the agent of this Agent 設定 can use now. key: the linked one (router_link.py). Only vans-mcp gets it.
    this_computer: True only for the chat with the student. A 網頁提問 never gets these tools, also when they are ticked.
    The Skills and the 參考資料 do not depend on the choices, so a broken file of the choices does not take them away."""
    given = _chosen(root, file, my_tools_port, key, this_computer)
    skills = peas_skills.read(root).usable
    if skills:
        given.about.append(peas_skills.about(skills))
        if READ not in given.builtin_tools:   # then file_limit is ONLY_SKILLS
            given.builtin_tools = [READ, *given.builtin_tools]
    docs = peas_docs.read(root).usable
    if docs:
        port, why = my_tools_port()
        if port:
            given.servers[DOCS] = _on_the_tool_port(port, DOCS_PATH, [peas_docs.SEARCH, peas_docs.READ])
            given.about.append(peas_docs.about(docs))
        elif why:   # "": nobody opened it yet
            given.notices.append(no_server(DOCS, why))
    return given


def _on_the_tool_port(port: Port, path: str, tools: list[str]) -> dict:
    return {"url": f"http://127.0.0.1:{port.number}{path}", "headers": {"X-VCStage-Code": port.code, FROM_PEAS: "1"}, "tools": tools}


def _chosen(root: Path, file: str, my_tools_port: MyToolsPort, key: str, this_computer: bool) -> Given:
    """What the student switched on for this agent."""
    given = Given()
    try:
        choices = read(root, file)
    except BadChoices as bad:   # nobody knows what the student switched off
        given.notices.append(f"這次 agent 不能用你勾選的工具。{bad}")
        return given
    port, why = my_tools_port() if choices["my_tools"] else (None, "")
    if port:
        given.servers[MY_TOOLS] = _on_the_tool_port(port, "/mcp", MY_TOOLS_NAMES)
    elif why:   # "": nobody opened it yet
        given.notices.append(no_server(MY_TOOLS, why))
    ticked = [tool for key, names in THIS_COMPUTER.items() if choices[key] for tool in names]
    if this_computer and ticked:
        if peas_agreement.has(root, file):
            given.builtin_tools = ticked
            if choices["files"]:
                given.file_limit = protocol.PROJECT
        else:
            given.asks = True
    known = peas_vans_mcp.known(choices["vans_mcp"])
    if known:
        given.servers[VANS_MCP] = {"url": VANS_MCP_URL, "headers": {"Authorization": f"Bearer {key}"}, "tools": known}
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


def shown(root: Path, file: str, my_tools_port: MyToolsPort, link_problem: str | None = None,
          skills_root: Path | None = None) -> dict:
    """The setting "tools" of the window (peas-tools.js): {peas: true, groups, note, skills}. groups:
    [{name, note, ticks: [{id, name, about, on, warning}]}], or None when the student cannot change them here, and note says why.
    warning: what the student reads when they tick it, or None. link_problem: why the linked key does not work, or None.
    A group can have a warning too: {text, agreed}. The student must agree to it one time before a tick of the group counts.
    skills: _shown_skills(), also when nobody can read the ticks. skills_root: the project folder with the Skills, when it is not root."""
    skills = _shown_skills(skills_root or root)
    try:
        choices = read(root, file)
    except BadChoices as bad:
        return {"peas": True, "groups": None, "note": str(bad), "skills": skills}
    port, why = my_tools_port()
    return {"peas": True, "note": None, "skills": skills, "groups": [
        {"name": "我的工具", "note": no_server(MY_TOOLS, why) if why and not port else None,
         "ticks": [{"id": "my_tools", "name": "可以用我的工具", "about": "",
                    "warning": None, "on": choices["my_tools"]}]},
        {"name": "這台電腦", "note": None, "warning": {"text": WARNING, "agreed": peas_agreement.has(root, file)},
         "ticks": [{"id": "files", "name": "讀寫檔案", "about": "只限這個專案",
                    "warning": None, "on": choices["files"]},
                   {"id": "commands", "name": "執行指令", "about": "不限於這個專案",
                    "warning": None, "on": choices["commands"]}]},
        {"name": VANS_MCP, "note": link_problem, "ticks": peas_vans_mcp.ticks(choices["vans_mcp"])}]}


def _shown_skills(root: Path) -> dict:
    """The Skill line, the same for each agent: {names, broken: [{name, reason}], note}. note: the text when there is no Skill, or None."""
    found = peas_skills.read(root)
    return {"names": [name_for_window(one.name) for one in found.usable],
            "broken": [{"name": name_for_window(one.name), "reason": one.reason} for one in found.unusable],
            "note": None if found.usable or found.unusable else NO_SKILL}


def name_for_window(name: str) -> str:
    """A file or a folder can have a name that is no text, and the window could not open with it."""
    return name.encode("utf-8", "replace").decode("utf-8")


def choices_of(root: Path, file: str, ticks) -> tuple[dict, bool]:
    """What the window sends: {id of a tick: true or false}, and agree: true when the student agreed to the warning now.
    Gives the changes for peas_choices.py, and if the student agreed now. A Stop: not of this window, or an agreement is missing."""
    if not isinstance(ticks, dict) or not ticks or not all(isinstance(on, bool) for on in ticks.values()):
        raise Stop("wrong_choice")
    vans_mcp = {id: on for id, on in ticks.items() if id in peas_vans_mcp.IDS}
    new = {id: on for id, on in ticks.items() if id not in vans_mcp and id != "agree"}
    agrees = ticks.get("agree", False)
    if not new.keys() <= {"my_tools", *THIS_COMPUTER} or ("agree" in ticks and not agrees):
        raise Stop("wrong_choice")
    if any(new.get(key) for key in THIS_COMPUTER) and not agrees and not peas_agreement.has(root, file):
        raise Stop("not_agreed", "還沒有儲存。要用「這台電腦」的工具，請先看警告，再勾「我看過了，我同意」。")
    if vans_mcp:
        new["vans_mcp"] = lambda before: peas_vans_mcp.with_changes(before or [], vans_mcp)
    return new, agrees


# --- a server that does not connect


def no_server(server: str, why: str) -> str:
    """What the student reads about a server of servers() that does not connect."""
    name, repair = MISSING[server]
    why = why.replace(f"「{MISSING[MY_TOOLS][0]}」", f"「{name}」")   # they are on the same port, and its reason names only 我的工具
    return f"這次接不上「{name}」，所以 agent 不能用它。其他的照常。原因：{why.rstrip('。')}。{repair}"


def no_tools(server: str, ids: list[str]) -> str:
    """What the student reads about tools that servers() named and the server does not have."""
    names = "、".join(f"「{peas_vans_mcp.name_of(id)}」" for id in ids)
    return f"「{MISSING[server][0]}」現在沒有{names}，所以 agent 不能用。其他的照常。請告訴老師。"
