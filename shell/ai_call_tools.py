"""即時通話裡的工具：網頁列出的清單，和 AI 的呼叫怎麼執行（docs/adr/0016）。通話的其他部分在 ai_call.py。

read_tools() 在連線以前檢查網頁的清單。它只讀檔案，不執行工具。清單裡的文字是「我的工具」的英文名字。
ToolCalls 執行 AI 的呼叫，不管是哪一種工具：一次一個、照順序、同一個 call_id 只執行一次。
同一個工具、同樣的值還沒做完時又被叫一次，就不再做，AI 馬上知道正在做。
一種工具只要做出 CallTool，它的 use() 回答和 my_tools.use_my_tool 一樣的物件。

給 AI 的文字都在 text_for_ai()，沒有檔名、行號和程式的原文。完整的原因只給網頁。兩種都不寫進記錄。
"""

from __future__ import annotations

import asyncio
import json
import re
from collections import Counter
from dataclasses import dataclass
from functools import partial
from pathlib import Path
from typing import Awaitable, Callable, Iterable

from . import my_tools
from .ai import AiError

RESULT_CHARS = 2000   # 給 AI 的結果最多幾個字。每次回答都會重送前面的對話，所以長的結果會一直花錢。估計值
CUT = "…（結果太長，後面還有，但是這裡沒有）"
NAME = re.compile(r"[A-Za-z0-9_-]{1,64}")   # AI 服務收的工具名字

FAILED = "沒有做成。它可能已經做了一部分，不要自己再試。請告訴使用者沒有做成。"
CANNOT_USE = "這個工具現在不能用，所以沒有執行。請告訴使用者沒有做成。"
DOING = "同樣的內容正在做，還沒做完，所以沒有再做一次。不要再呼叫，做完以後你會收到結果。"
UNREADABLE = "要填的值讀不懂，所以沒有執行。請用 JSON 物件重新填值。"
# 執行以前的檢查給的說明，AI 要照它問使用者或改值。這些說明沒有檔名和行號，所以原樣給 AI
FOR_THE_AI = ("missing_values", "unknown_values", "wrong_type")
OTHERS = {"tool_not_found": CANNOT_USE, "tool_broken": CANNOT_USE, "invalid_request": UNREADABLE}   # 其他的都是 FAILED

JSON_TYPES = {"text": "string", "integer": "integer", "decimal": "number", "yes_no": "boolean"}


@dataclass(frozen=True)
class CallTool:
    """AI 在這通電話可以用的一個工具。"""
    name: str          # 英文名字，AI 用它呼叫
    title: str         # 中文名稱，給網頁看
    purpose: str
    values: tuple[dict, ...]   # 要填的值，和 my_tools.describe_value() 一樣：name、label、type 和 required
    use: Callable[[dict], Awaitable[dict]]   # 執行，不可以擋住 event loop。回答和 my_tools.use_my_tool 一樣

    def definition(self) -> dict:
        """給 AI 服務的定義。"""
        about = self.title if not self.purpose else f"{self.title}：{self.purpose}"
        return {"type": "function", "name": self.name, "description": about, "parameters": {
            "type": "object",
            "properties": {value["name"]: {"type": JSON_TYPES[value["type"]], "description": value["label"]}
                           for value in self.values},
            "required": [value["name"] for value in self.values if value["required"]],
            "additionalProperties": False,
        }}


# --- 清單


def read_tools(tools, root: Path) -> list[CallTool]:
    """網頁送來的 tools。有一個不能用時，整通電話就不開始。會讀檔案，所以不要在 event loop 裡呼叫。"""
    if tools is None:
        return []
    if not isinstance(tools, list):
        raise wrong("tools 要是一個清單，例如 [\"order_snack\"]。")
    found = {tool.tool_name: tool for tool in my_tools.find_tools(root)} if tools else {}
    listed = [read_tool(tool, found, root) for tool in tools]
    twice = [name for name, count in Counter(tool.name for tool in listed).items() if count > 1]
    if twice:
        raise wrong(f"tools 裡的名字不可以重複：{'、'.join(twice)}。")
    return listed


def read_tool(tool, found: dict[str, my_tools.MyTool], root: Path) -> CallTool:
    if isinstance(tool, dict):
        raise wrong("通話現在還不能用網頁自己的功能。tools 裡只能寫「我的工具」的英文名字，例如 \"order_snack\"。")
    if not isinstance(tool, str):
        raise wrong("tools 裡的每一個都要是「我的工具」的英文名字，用引號包起來，例如 \"order_snack\"。")
    return read_my_tool(tool, found, root)


def read_my_tool(name: str, found: dict[str, my_tools.MyTool], root: Path) -> CallTool:
    tool = found.get(name)
    if tool is None:
        others = f"現有的工具：{'、'.join(other.names for other in found.values())}。" if found else my_tools.NO_TOOLS
        raise wrong(f"沒有英文名字是「{name[:64]}」的「我的工具」。{others}")
    if tool.broken:
        raise wrong(f"工具「{tool.names}」現在不能用。tools/{tool.path.name} 第 {tool.broken.line} 行：{tool.broken.reason}"
                    "請把這段話告訴 Coding Agent。")
    if not NAME.fullmatch(name):
        raise wrong(f"工具「{tool.names}」的英文名字不能給 AI 服務用。"
                    "它最多 64 個字，只能有英文字母、數字、_ 和 -。請 Coding Agent 換一個短的名字。")

    async def use(values: dict) -> dict:
        # 在別的 thread。取消等待時，已經開始的會做完，還沒開始的不會開始
        return await asyncio.to_thread(partial(my_tools.use_my_tool, name, values, root))

    return CallTool(name, tool.title, tool.purpose, tuple(map(my_tools.describe_value, tool.values)), use)


def wrong(message: str) -> AiError:
    return AiError("wrong_tools", message)


# --- 執行


@dataclass(frozen=True)
class Call:
    """AI 的一個呼叫。"""
    call_id: str
    name: str
    values: dict | None   # None：讀不懂

    def repeats(self, other: Call) -> bool:
        """同一個工具，填的值也一樣。寫的順序不算，沒有填和空白也一樣，因為工具拿到的值相同。"""
        return (self.values is not None and other.values is not None and self.name == other.name
                and filled(self.values) == filled(other.values))


def filled(values: dict) -> dict:
    return {name: value for name, value in values.items() if not my_tools.is_blank(value)}


class ToolCalls:
    """AI 的呼叫，從 router 的事件到結果。take() 收每一個事件，run() 執行，一直到通話結束。
    send(event)：給 router。tell(...)：給網頁。"""

    def __init__(self, tools: Iterable[CallTool], send: Callable[[dict], None], tell: Callable[..., Awaitable[None]]):
        self._tools = {tool.name: tool for tool in tools}
        self._send, self._tell = send, tell
        self._answers: asyncio.Queue[list[Call]] = asyncio.Queue()   # 每一次回答裡要做的呼叫
        self._unfinished: list[Call] = []   # 在做或在等，AI 還沒有結果
        self._seen: set[str] = set()     # 執行過，或在等的 call_id
        self._next = NextAnswer(send)

    def take(self, event: dict) -> None:
        """中途就來的呼叫不算，因為這次回答還可能被取消。"""
        response = event.get("response")
        if (event.get("type") == "response.done" and isinstance(response, dict)
                and response.get("status") == "completed" and not self._next.interrupted):
            self._accept(response.get("output") or [])
        self._next.take(event)

    def _accept(self, output: list) -> None:
        calls, repeated = [], None
        for item in output:
            if not isinstance(item, dict) or item.get("type") != "function_call":
                continue
            call_id = item.get("call_id")
            if not isinstance(call_id, str) or call_id in self._seen:
                continue
            self._seen.add(call_id)
            call = Call(call_id, str(item.get("name")), read_values(item.get("arguments")))
            if call.name in self._tools and any(map(call.repeats, self._unfinished)):
                self._give(call, DOING)
                repeated = call_id
            else:
                self._unfinished.append(call)
                calls.append(call)
        if calls:
            self._answers.put_nowait(calls)
        elif repeated:   # 不等正在做的工具，AI 現在就可以說
            self._next.want(repeated)

    def _give(self, call: Call, output: str) -> None:
        self._send({"type": "conversation.item.create", "item": {
            "type": "function_call_output", "call_id": call.call_id, "output": output}})

    async def run(self) -> None:
        while True:
            for call in await self._answers.get():
                self._give(call, await self._use(call.name, call.values))
                self._unfinished.remove(call)
            if self._answers.empty():
                self._next.want(call.call_id)

    async def _use(self, name: str, values: dict | None) -> str:
        """做一個呼叫，回傳給 AI 的文字。"""
        tool = self._tools.get(name)
        if tool is None:   # 專案裡有這個工具時也一樣，所以說明不提專案
            return f"這通電話沒有「{name[:64]}」這個工具，所以沒有執行。請不要再用這個名字。"
        await self._tell(type="tool", name=name, title=tool.title, state="started")
        if values is None:
            answer = my_tools.refuse("invalid_request", f"AI 給「{tool.title}」填的值讀不懂，所以沒有執行。")
        else:
            try:
                answer = await tool.use(values)
            except Exception as error:   # 一個工具出錯時，通話要繼續
                answer = my_tools.refuse("tool_failed", f"工具「{tool.title}」執行時出錯：{error}")
        if answer["ok"]:
            await self._tell(type="tool", name=name, title=tool.title, state="done")
        else:
            await self._tell(type="tool", name=name, title=tool.title, state="failed", message=answer["message"])
        return text_for_ai(answer)


def read_values(arguments) -> dict | None:
    """AI 填的值，或 None：不是 JSON 物件。沒有要填的值時，AI 可能什麼都不寫。"""
    if arguments is None or arguments == "":
        return {}
    try:
        values = json.loads(arguments)
    except (ValueError, TypeError, RecursionError):
        return None
    return values if isinstance(values, dict) else None


def text_for_ai(answer: dict) -> str:
    """AI 知道做完了沒有。answer 是 use_my_tool 的回答。"""
    if not answer["ok"]:
        return answer["message"] if answer["error"] in FOR_THE_AI else OTHERS.get(answer["error"], FAILED)
    result = answer.get("result")
    if result is None or result == "":
        return "做完了。"
    text = result if isinstance(result, str) else json.dumps(result, ensure_ascii=False)
    return "做完了。結果：" + (text if len(text) <= RESULT_CHARS else text[:RESULT_CHARS - len(CUT)] + CUT)


class NextAnswer:
    """工具做完以後，請 AI 再說一次。AI 服務一次只能有一個回答，而且使用者說完話時，它自己就會開始一個。
    所以這裡等到沒有回答，使用者也沒有在說話，才送 response.create。別的回答已經知道結果時，就不用再送。"""

    def __init__(self, send: Callable[[dict], None]):
        self._send = send
        self._open = False           # 有一個回答在進行
        self._user_speaks = False    # 或剛說完，AI 服務馬上會開始回答
        self.interrupted = False     # 進行中的回答被使用者打斷了
        self._wanted = False         # 有結果，AI 還沒說
        self._last: str | None = None   # 最後一個結果的 call_id
        self._arrived = False        # AI 服務收到最後一個結果了
        self._knows = False          # 最新的回答開始時，已經有這個結果
        self._asked = 0              # 送了幾次。最後一次的 event_id 有這個號碼

    def want(self, last: str) -> None:
        self._last, self._wanted, self._arrived, self._knows = last, True, False, False
        self._ask()

    def take(self, event: dict) -> None:
        kind = event.get("type")
        if kind == "response.created":
            self._open, self._user_speaks, self.interrupted = True, False, False
            self._knows = self._arrived
            if self._knows:
                self._wanted = False
        elif kind == "response.done":
            self._open = self.interrupted = False
            self._ask()
        elif kind == "input_audio_buffer.speech_started":
            self._user_speaks, self.interrupted = True, self._open
        elif kind in ("conversation.item.added", "conversation.item.created", "conversation.item.done"):
            item = event.get("item")
            if isinstance(item, dict) and item.get("type") == "function_call_output" and item.get("call_id") == self._last:
                self._arrived = True
        elif kind == "refused" and event.get("event_id") == self._event_id() and self._open and not self._knows:
            self._wanted = True   # AI 服務剛好自己開始了一個。等它說完再送

    def _ask(self) -> None:
        if self._wanted and not self._open and not self._user_speaks:
            self._wanted = False
            self._asked += 1
            self._send({"type": "response.create", "event_id": self._event_id()})

    def _event_id(self) -> str:
        return f"after_tools_{self._asked}"
