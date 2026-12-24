"""The tools of an agent on the platform (docs/design/make-agent.md, section 6.4): which vans-mcp, and what to add.

These rules send nothing. agent_tools_send.py sends the tools.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable
from urllib.parse import urlsplit

from .agent_files import ALL_TOOLS
from .mitac import AuthError, MitacClient, MitacError

VANS_MCP_HOST = "mcp.vanscoding.com"   # the teacher chooses the name of the MCP server, so only its address counts
MY_TOOL_NAMES = ["list_my_tools", "use_my_tool"]

# Why the agent has no tools (section 6.4). It can chat.
NO_VANS_MCP = "這個 Space 沒有 vans-mcp，所以它只能聊天。請問老師。"
NOT_AUTHORIZED = "它可以聊天，但是還沒接上工具。請先做第 3 步授權，再按「接上工具」。"
NO_MY_TOOLS = "vans-mcp 的工具清單裡沒有「我的工具」，所以它只能聊天。請等一下再按「接上工具」。還是不行時，請問老師。"
NOTHING_OPEN = "你的帳號在 vans-mcp 沒有可以用的工具，所以它只能聊天。請問老師。"
TOOLS_UNREACHABLE = "它可以聊天，但是現在接不上工具。請等一下再按「接上工具」。"
TOOLS_NOT_STORED = "它可以聊天，但是平台沒有存下工具。請等一下再按「接上工具」。"
TOOLS_TAKEN_OUT = "它可以聊天，但是沒有工具：接上工具以後平台說它不能聊天，所以 VCStage 拿掉了工具。請等一下再按「接上工具」。"
TOOLS_PUT_BACK = "它可以聊天，但是工具沒有換：換了以後平台說它不能聊天，所以 VCStage 放回原來的工具。請等一下再按「接上工具」。"
TOOLS_UNCLEAR = "它在平台上接了 vans-mcp，但是沒有寫是哪些工具，所以 VCStage 沒有改。要換的話，請在它的視窗勾要用的工具。"
# The tools are there.
NEEDS_CONFIRMATION = "你在平台打開了人工確認，所以網頁不能用它的工具。"
STILL_UNHEALTHY = "工具接上了，但是平台說它不能聊天。請到 Agent Builder 看一下，或問老師。"
HEALTH_UNKNOWN = "工具接上了，但是平台沒有回答它能不能聊天。請和它說一句話試試看。"


def host_of(url) -> str | None:
    try:
        return urlsplit(url).hostname if isinstance(url, str) else None
    except ValueError:
        return None


def find_vans_mcp(client: MitacClient, space_id: int, used: int | None = None) -> int | None:
    """The vans-mcp of the Space, or None. Of several: the used one, then one that this account authorized, then the
    lowest number (section 6.4)."""
    numbers = sorted(server["id"] for server in client.list_mcp_servers(space_id)
                     if host_of(server.get("url")) == VANS_MCP_HOST)
    if not numbers or used in numbers:
        return used if numbers else None
    if len(numbers) == 1:
        return numbers[0]
    items = client.list_connectable(space_id).get("mcp") or []
    connected = {item.get("server_id") for item in items if isinstance(item, dict) and item.get("connected")}
    return next((number for number in numbers if number in connected), numbers[0])


@dataclass(frozen=True)
class Found:
    """What to connect now: names of the server mcp_id. Or the reason why there is nothing to connect.

    code: need_auth or tools_unreachable, when nobody knows the tools."""
    mcp_id: int | None = None
    names: tuple[str, ...] = ()
    reason: str | None = None
    code: str | None = None
    details: dict | None = None


def find_tools(client: MitacClient, space_id: int, choice: str, used: int | None = None) -> Found:
    """The tools for 我的工具 or vans-mcp 全部 (choice). Only what this account can use now. AuthError goes out."""
    try:
        mcp_id = find_vans_mcp(client, space_id, used)
        if mcp_id is None:
            return Found(reason=NO_VANS_MCP)
        names = tuple(dict.fromkeys(client.list_mcp_tools(space_id, mcp_id)))
    except AuthError:
        raise
    except MitacError as error:
        if error.status == 428:
            return Found(reason=NOT_AUTHORIZED, code="need_auth")
        return Found(reason=TOOLS_UNREACHABLE, code="tools_unreachable", details=error.details)
    if choice == ALL_TOOLS:
        return Found(mcp_id, names) if names else Found(reason=NOTHING_OPEN)
    return Found(mcp_id, tuple(MY_TOOL_NAMES)) if set(MY_TOOL_NAMES) <= set(names) else Found(reason=NO_MY_TOOLS)


# --- the tools of an agent: {"mcps": [{"mcp_id": 3, "tool_filter": ["list_my_tools"]}], ...}


def entry_of(tools: dict, mcp_id: int | None) -> dict | None:
    return next((entry for entry in tools.get("mcps") or [] if entry.get("mcp_id") == mcp_id), None)


def names_in(tools: dict, mcp_id: int | None) -> list[str]:
    return (entry_of(tools, mcp_id) or {}).get("tool_filter") or []


def needs_confirmation(tools: dict, mcp_id: int | None) -> bool:
    return bool((entry_of(tools, mcp_id) or {}).get("require_confirmation"))


@dataclass(frozen=True)
class Merged:
    tools: dict               # all the tools of the agent, for the PUT
    added: tuple[str, ...]    # the wanted names that are of VCStage. The ones that the student added are not here
    made_entry: bool          # VCStage made the entry of vans-mcp


def merge(tools: dict, mcp_id: int, wanted: Iterable[str], ours: Iterable[str] = (),
          made_entry: bool = False) -> Merged | None:
    """The tools of an agent with the wanted names, and without the other ones of ours.

    ours: what VCStage added before. All other tools and settings stay as they are.
    None when its vans-mcp does not say which tools it has: that can mean all of them, or none. For the same reason,
    the result never has a new empty tool_filter."""
    wanted, ours = tuple(wanted), set(ours)
    entries, mine = tools.get("mcps") or [], entry_of(tools, mcp_id)
    if mine is None:
        if not wanted:
            return Merged(tools, (), False)
        return Merged({**tools, "mcps": [*entries, {"mcp_id": mcp_id, "tool_filter": list(wanted)}]}, wanted, True)
    before = mine.get("tool_filter")
    if not before:
        return None
    names = [name for name in before if name not in ours or name in wanted]
    names += [name for name in wanted if name not in names]
    if not names and not made_entry:   # the entry is of the student, and it cannot be empty
        return Merged(tools, (), False)
    new = [{**mine, "tool_filter": names}] if names else []
    return Merged({**tools, "mcps": [one for entry in entries for one in (new if entry is mine else [entry])]},
                  tuple(name for name in wanted if name in ours or name not in before), made_entry and bool(names))


def without(tools: dict, mcp_id: int, names: Iterable[str]) -> dict:
    """The tools without these names of one server. An entry with nothing left goes away."""
    merged = merge(tools, mcp_id, (), names, made_entry=True)
    return merged.tools if merged else tools


def lost_tools(before: dict, after: dict) -> list[str]:
    """What the agent had before and has no more, as text for the student."""
    lost = []
    for kind, items in before.items():
        left = after.get(kind) or []
        if not isinstance(items, list) or not isinstance(left, list):
            if items and items != left:
                lost.append(kind)
            continue
        for item in items:
            if kind == "mcps":
                same = next((entry for entry in left if entry.get("mcp_id") == item.get("mcp_id")), None)
                names = item.get("tool_filter") or []
                if same is None:
                    lost += names or [f"MCP {item.get('mcp_id')}"]
                elif same.get("tool_filter"):
                    lost += [name for name in names if name not in same["tool_filter"]]
            elif item not in left:
                lost.append(str(item.get("name") or kind) if isinstance(item, dict) else f"{kind} {item}")
    return lost
