"""The first tools of an agent: are they connected? (docs/design/make-agent.md, section 6.4)

The line 工具 of the Agent 設定 counts only until then. After that the platform holds the tools: no update sends them,
and nobody compares them. Only rules about one 建立記錄: agent_files.end_first_tools() writes the end into the files.

first_tools in the 建立記錄 says it. An older VCStage does not write the field, but it keeps it. So tools_waiting
stays right for the older one, and state() reads both.
"""

from __future__ import annotations

WAITING = "waiting"       # 接上工具 is possible
CONNECTED = "connected"   # VCStage connected them, or the agent had them already
UNCLEAR = "unclear"       # the agent has vans-mcp, and the platform does not say with which tools
CHOSEN = "chosen"         # the student saved the tools in the window of the agent
FIELDS = ("mcp_id", "tool_names", "made_mcp_entry", "tools_waiting", "first_tools")   # of the 建立記錄, about the tools


def state(record: dict) -> str:
    known = record.get("first_tools")
    if record["tools_waiting"]:
        # Without the field, an older VCStage wrote it. It also waited after a change of the tools that did not work,
        # and then the agent still has tool_names. So its first tools were connected before.
        return known or (CONNECTED if record["tool_names"] else WAITING)
    if known in (None, WAITING):   # an older VCStage connected them
        return UNCLEAR if record["mcp_id"] is None else CONNECTED
    return known


def are_connected(record: dict) -> bool:
    """Is it over? Then the line 工具 does not count any more, also when somebody takes the tools out later."""
    return state(record) != WAITING


def ended(record: dict, how: str = CHOSEN) -> dict:
    """The same 建立記錄, and 接上工具 is over."""
    return {**record, "tools_waiting": False, "first_tools": how}
