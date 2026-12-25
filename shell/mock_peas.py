"""模擬模式的 PEAS：不安裝套件，不連線，也不要金鑰。對話只在記憶體，換來源再換回來時還在。

和 mock.py 一樣，可以整個刪掉，不影響正式功能。
"""

from __future__ import annotations

import threading
from pathlib import Path
from typing import Callable

from . import agent_files
from .mitac import ReplyStream, tool_item
from .mock import MockSessions
from .tool_connection import LIST_TOOL

PRACTICE = {"file": "practice", "name": "練習用 agent（模擬）"}   # 專案還沒有 agent 時，也可以試著聊天


class MockPeas(MockSessions):
    def __init__(self, root: Callable[[], Path]):
        """root：agents/ 所在的資料夾。每次都再讀一次，所以存檔後下一則訊息就用新的名字。"""
        super().__init__()
        self._root = root

    def _check_app(self, _place, _file) -> None:
        """peas_chat.py 已經看過 agent 在不在。"""

    def run_sse(self, place: str, file: str, session_id: str, text: str, after_stop: bool = False) -> ReplyStream:
        stopped = threading.Event()   # close() sets it, so a wait ends at once
        found = agent_files.read_all(self._root()).get(file)
        name = found.settings.name if found and found.settings else PRACTICE["name"]
        reply = f"你好！我是「{name}」，在這台電腦執行（現在是模擬模式，所以我只會說這一句）。"
        return ReplyStream(self._reply(self._session(place, file, session_id), reply, text, stopped, after_stop,
                                       tool=tool_item(LIST_TOOL)), stopped.set)
