"""The MCP server of the 參考資料 (docs/adr/0020): two tools that only read. It has its own path on the tool port, so VansPod does
not get them.

A thin adapter on shell/peas_docs.py and shell/peas_docs_search.py. Each call reads the files again: one can change during an answer.
"""

from __future__ import annotations

from pathlib import Path

import anyio.to_thread
import mcp_types as types
from mcp.server import Server
from mcp.shared.exceptions import MCPError

from . import peas_docs, peas_docs_search as docs_search

SEARCH = types.Tool(
    name=peas_docs.SEARCH,
    description="用字詞在學生的參考資料裡找段落。給一到幾個可能寫在檔案裡的短詞，例如 [\"請假\", \"缺席\"]，不要給整個問題。"
                "回答有檔案的名字、PDF 的頁碼、位置和原文。",
    input_schema={
        "type": "object",
        "properties": {"words": {"type": "array", "items": {"type": "string"}, "minItems": 1, "maxItems": docs_search.MOST_WORDS,
                                 "description": f"要找的詞，每個最多 {docs_search.LONGEST_WORD} 字"}},
        "required": ["words"],
    },
    annotations=types.ToolAnnotations(title="找參考資料", read_only_hint=True),
)

READ = types.Tool(
    name=peas_docs.READ,
    description="讀一份參考資料的原文。一次讀一段，回答會說後面還有沒有，和接著讀要用的 start。",
    input_schema={
        "type": "object",
        "properties": {"name": {"type": "string", "description": "檔案的名字，不是路徑，例如 班規.txt"},
                       "start": {"type": "integer", "minimum": 1, "default": 1, "description": "從第幾個字開始。不寫就從頭"}},
        "required": ["name"],
    },
    annotations=types.ToolAnnotations(title="讀參考資料", read_only_hint=True),
)


def make_server(root: Path) -> Server:
    def search(given: dict) -> str:
        return docs_search.search(peas_docs.read(root).usable, given.get("words"))

    def read(given: dict) -> str:
        return docs_search.read_part(peas_docs.read(root), given.get("name"), given.get("start", 1))

    tools = {SEARCH.name: search, READ.name: read}

    async def list_tools(_context, _params) -> types.ListToolsResult:
        return types.ListToolsResult(tools=[SEARCH, READ])

    async def call_tool(_context, params: types.CallToolRequestParams) -> types.CallToolResult:
        if params.name not in tools:
            raise MCPError(types.INVALID_PARAMS, f"Unknown tool: {params.name}")
        text = await anyio.to_thread.run_sync(tools[params.name], params.arguments or {})
        return types.CallToolResult(content=[types.TextContent(text=text)])

    return Server("docs", on_list_tools=list_tools, on_call_tool=call_tool)
