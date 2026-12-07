"""模擬模式（MITAC_MOCK=1）。不連學校伺服器，用假資料試用介面。

這個檔案和 server.py 裡標了「模擬模式」的幾行可以整段刪掉，不影響正式功能。
MockClient 的方法和 mitac.MitacClient 一樣。
"""

from __future__ import annotations

import json
import time
import uuid
from datetime import datetime
from pathlib import Path
from typing import Iterator

from shell.mitac import chat_history, session_list

EXAMPLE_JSON = Path(__file__).resolve().parent.parent / "stage" / "data" / "example.json"

CANNED_REPLY = (
    "你好！我是你在 Agent Builder 上做的 agent（現在是模擬模式）。"
    "我剛剛用 MCP 讀了 stage/AGENT.md，並在 stage/data/example.json 加了一筆資料。"
    "看看中間的舞台，它應該已經自動更新了。"
)


class MockClient:
    def __init__(self, base_url: str):
        self.base = base_url.rstrip("/") or "http://mock.local"
        self.token: str | None = None
        self.user_id: str | None = None
        # 假的 Session，形狀和平台的一樣：{id: {"id", "sessionName", "lastUpdateTime", "events"}}
        self.sessions: dict[str, dict] = {}

    def login(self, email: str, password: str) -> str:
        self.token, self.user_id = "mock-token", "mock-user"
        return self.user_id

    def list_spaces(self) -> list[dict]:
        return [{"id": 1, "name": "模擬班級 Space"}, {"id": 2, "name": "模擬社團 Space"}]

    def list_apps(self, space_id: int) -> list[dict]:
        return [{"id": 10 + space_id, "name": f"我的 Agent（Space {space_id}）"},
                {"id": 20 + space_id, "name": "練習用 Agent"}]

    def list_connectable(self, space_id: int) -> dict:
        return {"w1": [{"server_id": 5, "server_name": "Google Calendar API（模擬）", "connected": False}],
                "mcp": [{"server_id": 3, "server_name": "vans-mcp（模擬）", "connected": True},
                        {"server_id": 4, "server_name": "stage-files（模擬）", "connected": False}]}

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

    def run_sse(self, space_id: int, app_id: int, session_id: str, text: str) -> Iterator[str]:
        for i in range(0, len(CANNED_REPLY), 3):
            if i == 30:
                touch_example_json(text)  # 模擬 agent 透過 MCP 改了舞台資料
            time.sleep(0.05)
            yield CANNED_REPLY[i:i + 3]
        s = self.sessions.get(session_id)
        if s is not None:
            s["events"] += [{"author": "user", "content": {"role": "user", "parts": [{"text": text}]}},
                            {"author": "mock_agent", "content": {"role": "model", "parts": [{"text": CANNED_REPLY}]}}]
            s["lastUpdateTime"] = time.time()


def touch_example_json(text: str) -> None:
    try:
        data = json.loads(EXAMPLE_JSON.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        data = {"title": "舞台資料", "items": []}
    items = data.get("items") or []
    stamp = datetime.now().strftime("%H:%M:%S")
    items.append({"text": f"模擬 agent 在 {stamp} 收到：{text[:30]}"})
    data["items"] = items[-5:]
    EXAMPLE_JSON.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


__all__ = ["MockClient"]
