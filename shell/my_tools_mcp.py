"""The MCP server of 我的工具: the shared tools for agents (docs/adr/0006).

A thin adapter on shell/my_tools.py. It does not know how the caller connects, so each door can use it.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Callable

import anyio.to_thread
import mcp_types as types
from mcp.server import Server
from mcp.shared.exceptions import MCPError

from . import my_tools
from .my_tool_calls import MyToolCalls
from .peas_tools import FROM_PEAS

CALL_ID = "vcstage/call_id"   # in the _meta of use_my_tool: the call_id that /check gave

INSTRUCTIONS = ("這裡是使用者在這個專案裡的「我的工具」。先用 list_my_tools 看清單，再用 use_my_tool 執行其中一個。\n"
                "新增或修改工具以前，先讀專案裡的 vcstage skill（.agents/skills/vcstage/SKILL.md），照裡面的規則寫。")

LIST_MY_TOOLS = types.Tool(
    name="list_my_tools",
    description="列出使用者在這個專案裡的「我的工具」：英文名字、中文名稱、用途和要填的值。這個工具只看清單，不執行任何工具。",
    input_schema={"type": "object", "properties": {}},
    annotations=types.ToolAnnotations(title="看我的工具清單", read_only_hint=True),
)

USE_MY_TOOL = types.Tool(
    name="use_my_tool",
    description="執行使用者的一個「我的工具」。先用 list_my_tools 看有哪些工具。缺少值的時候問使用者，不要自己填。"
                "回答裡的 ok 是 false 時，表示沒有做完：把 message 告訴使用者，不要自己重試。",
    input_schema={
        "type": "object",
        "properties": {
            "tool_name": {"type": "string", "description": "工具的英文名字，也就是清單裡的 tool_name，例如 add_note"},
            "values": {"type": "object", "additionalProperties": True,
                       "description": "要填的值：英文名字和值，例如 {\"text\": \"買牛奶\"}。不用填值時給 {}"},
        },
        "required": ["tool_name"],
    },
    annotations=types.ToolAnnotations(title="使用我的工具", read_only_hint=False),
)


def make_server(root: Path, calls: MyToolCalls | None = None, finish: Callable[[dict], dict] | None = None) -> Server:
    """calls: refuse a call that the student stopped. The stdio door has none: 停止 is for the Remote Agent.
    finish: the last change of the list. Only with it, the agents get the 內建工具 (docs/adr/0024), but never a PEAS agent."""
    def has_builtin(context) -> bool:
        return finish is not None and FROM_PEAS not in context.request.headers

    def read_list(builtin: bool) -> dict:
        found = my_tools.list_my_tools(root, builtin)
        return finish(found) if builtin else found

    def use(call_id, tool_name, values, builtin: bool) -> dict:
        def run() -> dict:
            return my_tools.use_my_tool(tool_name, values, root, builtin)
        return run() if calls is None else calls.use(call_id, tool_name, values, run)

    async def list_tools(_context, _params) -> types.ListToolsResult:
        return types.ListToolsResult(tools=[LIST_MY_TOOLS, USE_MY_TOOL])

    async def call_tool(context, params: types.CallToolRequestParams) -> types.CallToolResult:
        if params.name == LIST_MY_TOOLS.name:
            return answer(await anyio.to_thread.run_sync(read_list, has_builtin(context)))
        if params.name == USE_MY_TOOL.name:
            given = params.arguments or {}
            return answer(await anyio.to_thread.run_sync(
                use, (params.meta or {}).get(CALL_ID), given.get("tool_name"), given.get("values"), has_builtin(context)))
        raise MCPError(types.INVALID_PARAMS, f"Unknown tool: {params.name}")

    return Server("my-tools", instructions=INSTRUCTIONS, on_list_tools=list_tools, on_call_tool=call_tool)


def answer(result: dict) -> types.CallToolResult:
    """The object, and the same object as text for a client that reads only text."""
    return types.CallToolResult(content=[types.TextContent(text=json.dumps(result, ensure_ascii=False))],
                                structured_content=result)
