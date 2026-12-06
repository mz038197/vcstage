"""Agent Builder（神通）API client。所有對平台的呼叫都在這個檔案。

對照 API 文件 v1.2.2：
    Ch.3  POST /api/v1/auth/login
    Ch.10 GET  /api/v1/spaces
    Ch.11 GET  /api/v1/spaces/{space}/apps
    Ch.15 POST /api/v1/spaces/{space}/apps/{app}/users/{user}/sessions
    Ch.14 POST /api/v1/spaces/{space}/apps/{app}/run_sse
    Ch.8  GET  /api/v1/identity/oauth/connectable?space_id=<id>（Space 成員就能用，不用 Admin）
    Ch.8  {BASE}/api/v1/identity/oauth/connect?server_id=<id>       API 工具的授權連結
    Ch.9  {BASE}/api/v1/identity/mcp/oauth/connect?mcp_id=<id>      MCP Server 的授權連結

邏輯來自 agentic_ai_vans/scripts/mitac_minimal_chat.py 和 mitac_mcp_connect_links.py。
token 只放在記憶體，不寫檔。
"""

from __future__ import annotations

import json
import uuid
from typing import Iterator

import requests

# 要授權的兩種工具：(connectable 回應裡的組名, 授權連結)。平台把 API 工具叫做 "w1"。
AUTH_KINDS = {
    "mcp": ("mcp", "/api/v1/identity/mcp/oauth/connect?mcp_id="),
    "api": ("w1", "/api/v1/identity/oauth/connect?server_id="),
}


class MitacError(Exception):
    """平台回了錯誤。message 是給學生看的中文說明。"""


class AuthError(MitacError):
    """401：沒登入、密碼錯，或 token 過期。"""


class ForbiddenError(MitacError):
    """403：沒有權限。"""


class NotFoundError(MitacError):
    """404：找不到，例如 Space 已經刪掉。"""


class NetworkError(MitacError):
    """連不到伺服器。"""


def connect_links(base: str, connectable: dict) -> dict:
    """把 connectable 的回應變成畫面用的兩組連結：{"mcp": [...], "api": [...]}。
    每一項是 {"name", "url", "connected"}。沒有 server_id 的項目略過。"""
    out = {}
    for kind, (group, connect_url) in AUTH_KINDS.items():
        out[kind] = [{"name": s.get("server_name") or f"#{s['server_id']}",
                      "url": f"{base}{connect_url}{s['server_id']}",
                      "connected": bool(s.get("connected"))}
                     for s in (connectable.get(group) or []) if isinstance(s, dict) and "server_id" in s]
    return out


class MitacClient:
    def __init__(self, base_url: str):
        self.base = base_url.rstrip("/")
        self.token: str | None = None
        self.user_id: str | None = None

    # --- helpers
    @property
    def headers(self) -> dict:
        return {"Authorization": f"Bearer {self.token}"} if self.token else {}

    def _request(self, method: str, path: str, **kw) -> requests.Response:
        kw.setdefault("timeout", 30)
        try:
            resp = requests.request(method, f"{self.base}{path}", headers=self.headers, **kw)
        except requests.RequestException as e:
            raise NetworkError(f"連不到伺服器 {self.base}：{e.__class__.__name__}") from e
        self._check(resp)
        return resp

    @staticmethod
    def _check(resp: requests.Response) -> None:
        if resp.status_code == 401:
            raise AuthError("登入已失效，請重新登入。")
        if resp.status_code == 403:
            raise ForbiddenError("沒有權限（403）。")
        if resp.status_code == 404:
            raise NotFoundError("找不到（404）。")
        if resp.status_code >= 400:
            raise MitacError(f"伺服器回傳錯誤 {resp.status_code}：{resp.text[:200]}")

    # --- Ch.3
    def login(self, email: str, password: str) -> str:
        try:
            resp = requests.post(
                f"{self.base}/api/v1/auth/login",
                json={"email": email, "password": password},
                timeout=30,
            )
        except requests.RequestException as e:
            raise NetworkError(f"連不到伺服器 {self.base}：{e.__class__.__name__}") from e
        if resp.status_code == 401:
            raise AuthError("登入失敗：帳號或密碼錯誤。")
        if resp.status_code == 403:
            raise ForbiddenError("登入失敗：帳號尚未啟用或已停權。")
        self._check(resp)
        data = resp.json()
        self.token, self.user_id = data["access_token"], str(data["user_id"])
        return self.user_id

    # --- Ch.10 / Ch.11
    def list_spaces(self) -> list[dict]:
        return self._request("GET", "/api/v1/spaces").json().get("spaces", [])

    def list_apps(self, space_id: int) -> list[dict]:
        return self._request("GET", f"/api/v1/spaces/{space_id}/apps").json().get("apps", [])

    # --- Ch.8：這個 Space 裡要使用者自己授權的 MCP Server 和 API 工具，以及這個帳號授權過沒有。
    # 回應：{"w1": [{"server_id", "server_name", "connected"}], "mcp": [...]}
    def list_connectable(self, space_id: int) -> dict:
        resp = self._request("GET", "/api/v1/identity/oauth/connectable", params={"space_id": space_id})
        try:
            data = resp.json()
        except ValueError:
            data = None
        if not isinstance(data, dict):
            raise MitacError("平台回傳的授權清單格式不對。")
        return data

    # --- Ch.15
    def create_session(self, space_id: int, app_id: int) -> str:
        resp = self._request(
            "POST",
            f"/api/v1/spaces/{space_id}/apps/{app_id}/users/{self.user_id}/sessions",
            json={"session_id": f"stage-{uuid.uuid4().hex[:12]}", "session_name": "舞台對話"},
        )
        return resp.json()["id"]

    # --- Ch.14
    def run_sse(self, space_id: int, app_id: int, session_id: str, text: str) -> Iterator[str]:
        """一段一段產生 agent 回覆的文字。

        規則（同 mitac_minimal_chat.py）：
        - 只看 event: display 的事件（thinking / hide 跳過）。
        - streaming 時只送 partial 增量；已送過增量，就跳過最後的完整事件。
        - 跳過 thought part。
        - 事件裡有 error 就丟 MitacError。
        """
        payload = {
            "user_id": self.user_id,  # 伺服器會以登入者覆寫
            "session_id": session_id,
            "new_message": {"role": "user", "parts": [{"text": text}]},
            "streaming": True,
        }
        try:
            resp = requests.post(
                f"{self.base}/api/v1/spaces/{space_id}/apps/{app_id}/run_sse",
                headers=self.headers,
                json=payload,
                stream=True,
                timeout=(30, 300),
            )
        except requests.RequestException as e:
            raise NetworkError(f"連不到伺服器 {self.base}：{e.__class__.__name__}") from e
        with resp:
            self._check(resp)
            resp.encoding = "utf-8"
            sent_partial = False
            display_mode = "display"
            try:
                for line in resp.iter_lines(decode_unicode=True):
                    if not line:
                        display_mode = "display"  # 空行 = 一個事件結束
                        continue
                    if line.startswith("event: "):
                        display_mode = line[len("event: "):].strip()
                        continue
                    if not line.startswith("data: "):
                        continue
                    try:
                        event = json.loads(line[len("data: "):])
                    except json.JSONDecodeError:
                        continue
                    if "error" in event:
                        raise MitacError(f"Agent 回報錯誤：{event['error']}（{event.get('error_type')}）")
                    if display_mode != "display":
                        continue
                    is_partial = bool(event.get("partial"))
                    if not is_partial and sent_partial:
                        continue  # 完整事件會重複整段文字
                    for part in (event.get("content") or {}).get("parts") or []:
                        if part.get("thought"):
                            continue
                        if part.get("text"):
                            yield part["text"]
                            sent_partial = sent_partial or is_partial
            except requests.RequestException as e:
                raise NetworkError(f"串流中斷：{e.__class__.__name__}") from e
