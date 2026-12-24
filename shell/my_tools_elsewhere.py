"""An agent that was made somewhere else: did VCStage make it, and what does it find with 我的工具 in this project (docs/design/make-agent.md, section 11.7).

Such an agent has only list_my_tools and use_my_tool. The tools themselves are in tools/ of the project that is open
on this computer, so the same agent finds other tools here. These rules ask nobody and read no file.
"""

from __future__ import annotations

import re

from .agent_files import LIMITS

MADE_BY_VCSTAGE = re.compile(r"_[a-z0-9]{8}$")   # the end of the name on the platform
USE_TOOL = "use_my_tool"
MOST_NAMES = 3


def is_made_by_vcstage(agent: dict) -> bool:
    """VCStage makes the name pirate_shop_k3f9a2c7 with the description 名字：用途."""
    front, colon, _rest = str(agent.get("description") or "").partition("：")
    return bool(colon and 0 < len(front.strip()) <= LIMITS["name"] and MADE_BY_VCSTAGE.search(str(agent["name"])))


def has_my_tools(agent: dict) -> bool | None:
    """Does this whole agent of the platform have 我的工具? None: one of its MCP servers does not say which tools."""
    tools = agent.get("tools")
    entries = tools.get("mcps") if isinstance(tools, dict) else None
    filters = [entry.get("tool_filter") if isinstance(entry, dict) else None for entry in entries or []]
    if any(isinstance(names, list) and USE_TOOL in names for names in filters):
        return True
    return None if not all(filters) else False


def note(has: bool | None, titles: list[str] | None) -> str | None:
    """What the student reads, or None. titles: the 我的工具 of this project that work, or None when nobody knows."""
    if not has or titles is None:   # never a guess
        return None
    if not titles:
        return "可以聊天。它在別的專案用的「我的工具」，這個專案沒有。"
    more = f" 等 {len(titles)} 個" if len(titles) > MOST_NAMES else ""
    return f"可以聊天。「我的工具」只找得到這個專案的：{'、'.join(titles[:MOST_NAMES])}{more}。"
