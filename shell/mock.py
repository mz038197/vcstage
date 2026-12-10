"""模擬模式（MITAC_MOCK=1）。不連學校伺服器，用假資料試用介面。

這個檔案和 server.py 裡標了「模擬模式」的幾行可以整段刪掉，不影響正式功能。
MockClient 的方法和 mitac.MitacClient 一樣。
"""

from __future__ import annotations

import threading
import time
import uuid
from datetime import datetime
from typing import Iterator

from shell import db
from shell.mitac import (AUTH_KINDS, ReplyStream, chat_history, delta_item, message_parts, session_list,
                         thinking_item, tool_item)

STEP_SECONDS = 0.05   # 模擬回覆每一段之間的等待
THINK_STEPS = 20      # 每個 agent 動態停留幾段（20 x 0.05 = 1 秒）
MOCK_TOOL = "run_db"  # 模擬 agent 用的假工具名稱

CANNED_REPLY = (
    "你好！我是你在 Agent Builder 上做的 agent（現在是模擬模式）。"
    "我剛剛用 uv run db 在 app.db 的 notes 資料表加了一筆資料。"
    "看看中間的舞台，它應該已經自動更新了。"
)


class MockClient:
    def __init__(self, base_url: str):
        self.base = base_url.rstrip("/") or "http://mock.local"
        self.token: str | None = None
        self.user_id: str | None = None
        # 假的 Session，形狀和平台的一樣：{id: {"id", "sessionName", "lastUpdateTime", "events"}}
        self.sessions: dict[str, dict] = {}
        self.revoked: set[tuple[str, int]] = set()   # 撤銷過的授權：(組名, id)

    def login(self, email: str, password: str) -> str:
        self.token, self.user_id = "mock-token", "mock-user"
        return self.user_id

    def check_connection(self, space_id: int, app_id: int) -> str:
        return "ok"

    def list_spaces(self) -> list[dict]:
        return [{"id": 1, "name": "模擬班級 Space"}, {"id": 2, "name": "模擬社團 Space"}]

    def list_apps(self, space_id: int) -> list[dict]:
        return [{"id": 10 + space_id, "name": f"我的 Agent（Space {space_id}）"},
                {"id": 20 + space_id, "name": "練習用 Agent"}]

    def list_connectable(self, space_id: int) -> dict:
        data = {"w1": [{"server_id": 5, "server_name": "Google Calendar API（模擬）", "connected": False}],
                "mcp": [{"server_id": 3, "server_name": "vans-mcp（模擬）", "connected": True},
                        {"server_id": 4, "server_name": "stage-files（模擬）", "connected": False}]}
        for group, items in data.items():
            for item in items:
                item["connected"] = item["connected"] and (group, item["server_id"]) not in self.revoked
        return data

    def revoke(self, kind: str, item_id: int) -> None:
        self.revoked.add((AUTH_KINDS[kind][0], item_id))

    # 有授權記錄的就當作能用；沒有的回「要授權」，和平台一樣。
    def _connected(self, space_id: int, kind: str, item_id: int) -> bool:
        return any(s["server_id"] == item_id and s["connected"] for s in self.list_connectable(space_id)[kind])

    def check_mcp(self, space_id: int, mcp_id: int) -> dict:
        return {"kind": "healthy" if self._connected(space_id, "mcp", mcp_id) else "credential_required"}

    def check_api(self, space_id: int, server_id: int) -> dict:
        return {"kind": "healthy" if self._connected(space_id, "w1", server_id) else "credential_required"}

    def list_sessions(self, space_id: int, app_id: int) -> list[dict]:
        return session_list(list(self.sessions.values()))

    def session_history(self, space_id: int, app_id: int, session_id: str) -> list[dict]:
        return chat_history(self.sessions.get(session_id, {}).get("events", []))

    def create_session(self, space_id: int, app_id: int, name: str) -> str:
        sid = f"mock-{uuid.uuid4().hex[:8]}"
        self.sessions[sid] = {"id": sid, "sessionName": name, "lastUpdateTime": time.time(), "events": []}
        return sid

    def delete_session(self, space_id: int, app_id: int, session_id: str) -> None:
        self.sessions.pop(session_id, None)

    def run_sse(self, space_id: int, app_id: int, session_id: str, text: str,
                after_stop: bool = False) -> ReplyStream:
        stopped = threading.Event()   # close() sets it, so a wait ends at once
        return ReplyStream(self._reply(session_id, text, stopped, after_stop), stopped.set)

    def _reply(self, session_id: str, text: str, stopped: threading.Event, after_stop: bool) -> Iterator[dict]:
        # agent 動態：先思考，再用一個假工具，再思考，然後才回覆文字
        yield thinking_item()
        if stopped.wait(STEP_SECONDS * THINK_STEPS):
            return
        yield tool_item(MOCK_TOOL)
        add_note(text)  # 模擬 agent 用 uv run db 新增一筆 note
        if stopped.wait(STEP_SECONDS * THINK_STEPS):
            return
        yield thinking_item()
        if stopped.wait(STEP_SECONDS * THINK_STEPS):
            return
        for i in range(0, len(CANNED_REPLY), 3):
            if stopped.wait(STEP_SECONDS):
                return   # 停止的回覆不存進 Session
            yield delta_item(CANNED_REPLY[i:i + 3])
        s = self.sessions.get(session_id)
        if s is not None:
            parts = message_parts(text, after_stop)   # 和平台一樣：存送出的 parts，含停止後的提示
            s["events"] += [{"author": "user", "content": {"role": "user", "parts": parts}},
                            {"author": "mock_agent", "content": {"role": "model", "parts": [{"text": CANNED_REPLY}]}}]
            s["lastUpdateTime"] = time.time()


def add_note(text: str) -> None:
    """Add one row to notes through the database module, as the Remote Agent does with uv run db."""
    stamp = datetime.now().strftime("%H:%M:%S")
    try:
        db.run("INSERT INTO notes (text) VALUES (?)", [f"模擬 agent 在 {stamp} 收到：{text[:30]}"], stage=db.STAGE)
    except db.DbError:
        pass   # 例如學生刪掉了 notes 資料表：模擬回覆照樣完成


__all__ = ["MockClient"]
