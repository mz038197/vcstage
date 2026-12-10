"""Agent Builder（神通）API client。所有對平台的呼叫都在這個檔案。

對照 API 文件 v1.2.2：
    Ch.3  POST /api/v1/auth/login
    Ch.28 GET  /api/v1/version                       平台在不在線（公開，一定回 200）
    Ch.11 GET  /api/v1/spaces/{space}/apps/{app}/health   選的 App 能不能用（健康時 204）
    Ch.10 GET  /api/v1/spaces
    Ch.11 GET  /api/v1/spaces/{space}/apps
    Ch.15 GET  /api/v1/spaces/{space}/apps/{app}/users/{user}/sessions              我在這個 App 的 Session
    Ch.15 POST /api/v1/spaces/{space}/apps/{app}/users/{user}/sessions
    Ch.15 GET  /api/v1/spaces/{space}/apps/{app}/users/{user}/sessions/{id}/events  一個 Session 的對話記錄
    Ch.15 DELETE /api/v1/spaces/{space}/apps/{app}/users/{user}/sessions/{id}
    Ch.14 POST /api/v1/spaces/{space}/apps/{app}/run_sse
    Ch.8  GET  /api/v1/identity/oauth/connectable?space_id=<id>（Space 成員就能用，不用 Admin）
    Ch.8  {BASE}/api/v1/identity/oauth/connect?server_id=<id>       API 工具的授權連結
    Ch.9  {BASE}/api/v1/identity/mcp/oauth/connect?mcp_id=<id>      MCP Server 的授權連結
    Ch.8  DELETE /api/v1/identity/oauth/connections/{server_id}     撤銷 API 工具的授權
    Ch.9  DELETE /api/v1/identity/mcp/oauth/connections/{mcp_id}    撤銷 MCP Server 的授權
    Ch.17 GET  /api/v1/spaces/{space}/mcp_servers/health?mcp_id=<id>   MCP 授權還能不能用
    Ch.19 GET  /api/v1/spaces/{space}/api_servers/{id}/tools
    Ch.19 POST /api/v1/spaces/{space}/api_servers/{id}/tools/{tool}/test  API 工具授權還能不能用
          （文件說 Ch.17 / Ch.19 限 Admin，但學生帳號實測叫得動，見 docs/adr/0003）

邏輯來自 agentic_ai_vans/scripts/mitac_minimal_chat.py 和 mitac_mcp_connect_links.py。
token 只放在記憶體，不寫檔。
"""

from __future__ import annotations

import json
import socket
import uuid
from typing import Callable, Iterator

import requests

# 要授權的兩種工具：(connectable 回應裡的組名, 授權連結, 撤銷授權的路徑)。平台把 API 工具叫做 "w1"。
# 撤銷是軟刪除，而且冪等：沒有授權也回 204。
AUTH_KINDS = {
    "mcp": ("mcp", "/api/v1/identity/mcp/oauth/connect?mcp_id=", "/api/v1/identity/mcp/oauth/connections/"),
    "api": ("w1", "/api/v1/identity/oauth/connect?server_id=", "/api/v1/identity/oauth/connections/"),
}

# 停止之後，下一則訊息前面的提示（docs/adr/0005）。學生看不到它：chat_history 會濾掉。
AFTER_STOP_NOTE = ("（系統提示：使用者按了停止，中斷了上面所有還沒有回答完的問題，包括上一則訊息。"
                   "這些問題現在都不需要回答，也不要補寫。只回答下面這則訊息。"
                   "如果這則訊息要你接著回答之前的問題，就照它做。）")
AFTER_STOP_PREFIX = AFTER_STOP_NOTE + "\n\n"   # 提示和空行，放在學生文字的前面


def message_parts(text: str, after_stop: bool = False) -> list[dict]:
    """送給 Remote Agent 的 new_message.parts：只有一個 part。
    after_stop 時，提示、空行、學生文字在同一個 part（平台的 agent 不讀第二個 part，見 docs/adr/0005）。"""
    return [{"text": AFTER_STOP_PREFIX + text if after_stop else text}]


def without_note(text: str) -> str:
    """拿掉提示。現在的格式：提示和空行在學生文字的最前面，在同一個 part。
    舊的格式：整個 part 就是提示，學生文字在第二個 part。spec 要求也濾掉舊的格式，
    因為真伺服器測試（VC-111）留下的 Session 裡有這種 part。"""
    if text == AFTER_STOP_NOTE:
        return ""
    return text.removeprefix(AFTER_STOP_PREFIX)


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


class ReplyStream:
    """agent 的一次回覆，一項一項讀。每一項的形狀就是送給瀏覽器的一則 SSE 訊息，
    例如 {"delta": "<文字>"}。錯誤照樣是例外（MitacError）。

    close() 可以從別的 thread 呼叫，讀到一半也會馬上結束，而且不算錯誤。
    Python 不能從別的 thread 關掉正在跑的 generator，所以 close() 呼叫 on_close，
    例如關掉和平台的 HTTP 回應。
    """

    def __init__(self, items: Iterator[dict], on_close: Callable[[], None] = lambda: None):
        self._items, self._on_close, self.closed = items, on_close, False

    def __iter__(self) -> "ReplyStream":
        return self

    def __next__(self) -> dict:
        if self.closed:
            raise StopIteration
        try:
            return next(self._items)
        except StopIteration:
            raise
        except Exception:
            if self.closed:   # 讀取失敗是因為 close() 關掉了回應
                raise StopIteration from None
            raise

    def close(self) -> None:
        self.closed = True
        self._on_close()


def connect_links(base: str, connectable: dict) -> dict:
    """把 connectable 的回應變成畫面用的兩組連結：{"mcp": [...], "api": [...]}。
    每一項是 {"id", "name", "url", "connected"}。沒有 server_id 的項目略過。"""
    out = {}
    for kind, (group, connect_url, _) in AUTH_KINDS.items():
        out[kind] = [{"id": s["server_id"], "name": s.get("server_name") or f"#{s['server_id']}",
                      "url": f"{base}{connect_url}{s['server_id']}",
                      "connected": bool(s.get("connected"))}
                     for s in (connectable.get(group) or []) if isinstance(s, dict) and "server_id" in s]
    return out


def session_list(sessions: list[dict]) -> list[dict]:
    """對話清單：[{"id", "name", "updated"}]，最新的在最前面。沒有名稱的 Session 顯示 id。"""
    out = [{"id": s["id"], "name": s.get("sessionName") or s["id"], "updated": s.get("lastUpdateTime") or 0}
           for s in sessions if isinstance(s, dict) and s.get("id")]
    return sorted(out, key=lambda s: s["updated"], reverse=True)


def chat_history(events: list[dict]) -> list[dict]:
    """把平台的 Session events 變成對話記錄：[{"role": "user" | "agent", "text"}]。

    只留學生的文字和 agent 的文字（docs/adr/0002）。略過 thought、functionCall、
    functionResponse 和空的事件。functionResponse 的 role 也是 "user"，所以用 author 分。
    同一次回覆裡 agent 的幾段文字併成一則。學生的文字裡，停止後的提示（AFTER_STOP_NOTE）不顯示。
    """
    out: list[dict] = []
    for ev in events:
        role = "user" if ev.get("author") == "user" else "agent"
        parts = ((ev.get("content") or {}).get("parts")) or []
        texts = [p["text"] for p in parts
                 if isinstance(p, dict) and isinstance(p.get("text"), str) and not p.get("thought")]
        if role == "user":
            texts = [without_note(t) for t in texts]
        text = "\n\n".join(t.strip() for t in texts if t.strip())
        if not text:
            continue
        if role == "agent" and out and out[-1]["role"] == "agent":
            out[-1]["text"] += "\n\n" + text
        else:
            out.append({"role": role, "text": text})
    return out


# --- 授權還能不能用（docs/adr/0003）
# connectable 的 connected 只表示「有授權記錄」。要知道授權還能不能用，得實際檢查：
#   MCP Server：健康檢查。API 工具：測試一個只讀（GET）的工具。
# 檢查結果 {"kind": ...}：healthy | credential_required | refresh_failed
#                        | upstream_error | unreachable | cannot_check

def check_from_mcp_health(status: int, body) -> dict:
    """GET mcp_servers/health?mcp_id= 的回應。不論結果，平台都回 200，要看 body。"""
    h = body[0] if status == 200 and isinstance(body, list) and body and isinstance(body[0], dict) else None
    if h is None:
        return {"kind": "cannot_check"}
    error_type = (h.get("metadata") or {}).get("error_type")
    if h.get("status") == "healthy":
        return {"kind": "healthy"}
    if error_type == "CredentialRequired":
        return {"kind": "credential_required"}
    if error_type == "OAuthRefreshError":
        return {"kind": "refresh_failed"}
    return {"kind": "unreachable"}


def check_from_tool_test(status: int, body) -> dict:
    """POST api_servers/{id}/tools/{tool}/test 的回應。
    success: true 不代表能用：沒有授權時，錯誤放在 body_preview 裡。"""
    if status != 200 or not isinstance(body, dict):
        return {"kind": "cannot_check"}
    if '"CredentialRequired"' in str(body.get("body_preview") or ""):
        return {"kind": "credential_required"}
    return {"kind": "healthy" if body.get("success") else "upstream_error"}


def pick_test_tool(tools: list[dict]) -> int | None:
    """測授權用的工具：GET、不用輸入、沒有停用。測試會真的呼叫它一次，所以只挑只讀的工具。"""
    for t in tools:
        if (isinstance(t, dict) and str(t.get("http_method", "")).upper() == "GET"
                and not t.get("input_schema") and not t.get("deprecated") and t.get("id") is not None):
            return t["id"]
    return None


def auth_state(connected: bool, check: dict) -> str:
    """一項工具的狀態，畫面用它決定標籤和按鈕：
    ok 正常 | none 未授權 | expired 授權失效 | broken 工具故障 | unknown 已授權過（無法確認）"""
    kind = check.get("kind")
    if kind == "healthy":
        return "ok"
    if kind == "refresh_failed":
        return "expired"
    if kind in ("upstream_error", "unreachable"):
        return "broken"
    if kind == "credential_required":
        return "expired" if connected else "none"
    return "unknown" if connected else "none"


CONNECTION_TIMEOUT = 5     # 秒。/version 只回版本號，平台在線就很快
APP_HEALTH_TIMEOUT = 10    # 秒。App 健康檢查會檢查父代理和子代理鏈，比較慢


def connection_from(version_status: int | None, app_status: int | None) -> str:
    """連線狀態：學生現在能不能和 agent 對話。None 表示那次呼叫沒有回應（逾時或連不上）。"""
    if version_status != 200:   # /version 是公開的，平台在線就一定回 200
        return "unreachable"
    if app_status in (200, 204):
        return "ok"
    if app_status == 401:
        return "relogin"
    if app_status == 400:
        return "agent_broken"
    if app_status in (403, 404):
        return "app_missing"
    return "unknown"   # App 健康檢查逾時，或回了其他錯誤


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

    # --- Ch.28 / Ch.11：連線狀態。逾時要短，學生不用等。
    def _status_of(self, path: str, timeout: float) -> int | None:
        try:
            return requests.get(f"{self.base}{path}", headers=self.headers, timeout=timeout).status_code
        except requests.RequestException:
            return None

    def check_connection(self, space_id: int, app_id: int) -> str:
        version = self._status_of("/api/v1/version", CONNECTION_TIMEOUT)
        if version != 200:   # 平台不在線：不用再問 App
            return connection_from(version, None)
        app = self._status_of(f"/api/v1/spaces/{space_id}/apps/{app_id}/health", APP_HEALTH_TIMEOUT)
        return connection_from(version, app)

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

    # --- Ch.8 / Ch.9：撤銷自己的一項授權。kind 是 "mcp" 或 "api"。
    def revoke(self, kind: str, item_id: int) -> None:
        self._request("DELETE", f"{AUTH_KINDS[kind][2]}{item_id}")

    # --- Ch.15：只能讀寫自己的 Session，不用 Admin。
    def _sessions_path(self, space_id: int, app_id: int) -> str:
        return f"/api/v1/spaces/{space_id}/apps/{app_id}/users/{self.user_id}/sessions"

    def list_sessions(self, space_id: int, app_id: int) -> list[dict]:
        return session_list(self._request("GET", self._sessions_path(space_id, app_id)).json().get("sessions", []))

    def session_history(self, space_id: int, app_id: int, session_id: str) -> list[dict]:
        data = self._request("GET", f"{self._sessions_path(space_id, app_id)}/{session_id}/events").json()
        return chat_history(data.get("events") or [])

    def create_session(self, space_id: int, app_id: int, name: str) -> str:
        resp = self._request(
            "POST", self._sessions_path(space_id, app_id),
            json={"session_id": f"stage-{uuid.uuid4().hex[:12]}", "session_name": name},
        )
        return resp.json()["id"]

    def delete_session(self, space_id: int, app_id: int, session_id: str) -> None:
        self._request("DELETE", f"{self._sessions_path(space_id, app_id)}/{session_id}")

    # --- Ch.17 / Ch.19：授權還能不能用。只回檢查結果，不丟例外（401 和連不到除外）。
    def _probe(self, method: str, path: str, **kw) -> tuple[int, object]:
        kw.setdefault("timeout", 70)   # 工具測試在平台上最多 60 秒
        try:
            resp = requests.request(method, f"{self.base}{path}", headers=self.headers, **kw)
        except requests.RequestException as e:
            raise NetworkError(f"連不到伺服器 {self.base}：{e.__class__.__name__}") from e
        if resp.status_code == 401:
            raise AuthError("登入已失效，請重新登入。")
        try:
            return resp.status_code, resp.json()
        except ValueError:
            return resp.status_code, None

    def check_mcp(self, space_id: int, mcp_id: int) -> dict:
        return check_from_mcp_health(*self._probe(
            "GET", f"/api/v1/spaces/{space_id}/mcp_servers/health", params={"mcp_id": mcp_id}))

    def check_api(self, space_id: int, server_id: int) -> dict:
        """測試一個只讀的工具。這會真的呼叫那個工具一次。"""
        status, tools = self._probe("GET", f"/api/v1/spaces/{space_id}/api_servers/{server_id}/tools")
        tool_id = pick_test_tool(tools) if status == 200 and isinstance(tools, list) else None
        if tool_id is None:
            return {"kind": "cannot_check"}
        return check_from_tool_test(*self._probe(
            "POST", f"/api/v1/spaces/{space_id}/api_servers/{server_id}/tools/{tool_id}/test", json={"args": {}}))

    # --- Ch.14
    def run_sse(self, space_id: int, app_id: int, session_id: str, text: str,
                after_stop: bool = False) -> ReplyStream:
        """agent 的回覆，是一個 ReplyStream。事件的規則見 reply_items。
        第一次讀它的時候，才開和平台的連線。after_stop：在文字前面放停止後的提示。"""
        payload = {
            "user_id": self.user_id,  # 伺服器會以登入者覆寫
            "session_id": session_id,
            "new_message": {"role": "user", "parts": message_parts(text, after_stop)},
            "streaming": True,
        }
        responses: list[requests.Response] = []

        def close() -> None:
            for resp in responses:
                shutdown_socket(resp)   # 先做這一步：在 Windows，只有 resp.close() 會等讀取結束
                resp.close()

        def items() -> Iterator[dict]:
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
            responses.append(resp)
            if stream.closed:   # 送出請求的時候，close() 來了
                resp.close()
                return
            with resp:
                self._check(resp)
                resp.encoding = "utf-8"
                try:
                    yield from reply_items(resp.iter_lines(decode_unicode=True))
                except requests.RequestException as e:
                    raise NetworkError(f"串流中斷：{e.__class__.__name__}") from e

        stream = ReplyStream(items(), close)
        return stream


def shutdown_socket(resp) -> None:
    """結束一個已經在等這個回應的讀取，從別的 thread 呼叫也可以。

    在 Windows，從別的 thread 呼叫 resp.close() 會等那個讀取結束，shutdown() 也叫不醒它。
    關掉作業系統的 socket 才叫得醒它。在 Linux，shutdown() 就叫得醒它（VC-106）。所以兩個都做。
    先 detach()，之後 Python 才不會再關一次同一個 socket 編號。
    回應沒有開著的 socket（例如測試裡的假回應）就什麼都不做。

    HTTPS 的 sock 是 ssl.SSLSocket。它沒有自己的 detach()，用的是 socket.socket.detach()：
    只把物件標成已關閉，交出編號，不做 TLS 的關閉握手，所以不會卡住。
    SSLSocket.shutdown() 也先放掉 TLS 物件，所以正在等的讀取醒來時，只會丟 OSError 或 ValueError，
    ReplyStream 把 close() 之後的錯誤當成正常結束。"""
    sock = getattr(getattr(getattr(resp, "raw", None), "connection", None), "sock", None)
    if sock is None or sock.fileno() == -1:
        return
    try:
        sock.shutdown(socket.SHUT_RDWR)
    except OSError:
        pass   # 對方已經關了
    try:
        socket.close(sock.detach())
    except OSError:
        pass


def reply_items(lines: Iterator[str]) -> Iterator[dict]:
    """把 run_sse 的 SSE 行變成回覆的項目：{"delta": "<文字>"}，或 agent 動態
    {"activity": "thinking"} / {"activity": "tool", "tool": "<functionCall.name>"}。

    規則（VC-103）：
    - event: display：text → delta；thought → thinking；functionCall → tool；functionResponse → thinking。
    - event: thinking：每個 part 都只給 agent 動態，text 不會變成 delta。
    - event: hide 和不認得的 event：什麼都不給。
    - streaming 時 partial 事件一段一段送文字和 thought，最後的完整事件會重複它們。
      同一個 author 送過 partial 之後，跳過它完整事件的 text 和 thought，但照樣處理 functionCall 和 functionResponse。
    - 和上一個一樣的 agent 動態不再送。
    - 事件裡有 error 就丟 MitacError。
    """
    sent_partial: set[str] = set()   # 送過 partial 事件的 author
    last_activity: dict | None = None
    display_mode = "display"
    for line in lines:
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
        if display_mode not in ("display", "thinking"):
            continue   # hide，或平台以後加的模式
        is_partial = bool(event.get("partial"))
        author = event.get("author") or ""
        for part in (event.get("content") or {}).get("parts") or []:
            item = _part_item(part, display_mode, skip_text=not is_partial and author in sent_partial)
            if item is None:
                continue
            if is_partial:
                sent_partial.add(author)
            if "activity" in item:
                if item == last_activity:
                    continue
                last_activity = item
            else:
                last_activity = None   # 文字之後，下一個 agent 動態要再顯示
            yield item


def _part_item(part: dict, display_mode: str, skip_text: bool) -> dict | None:
    """平台事件的一個 part 變成回覆的一個項目，或 None。"""
    if part.get("functionCall"):
        return tool_item(part["functionCall"].get("name") or "")
    if part.get("functionResponse"):
        return thinking_item()
    if skip_text:
        return None   # 完整事件重複 partial 送過的 text 和 thought
    if part.get("thought"):
        return thinking_item()
    if part.get("text"):
        return thinking_item() if display_mode == "thinking" else delta_item(part["text"])
    return None


# 回覆項目的形狀只寫在這裡。mitac.py 和 mock.py 都用這三個。
def delta_item(text: str) -> dict:
    """回覆的一段文字。"""
    return {"delta": text}


def thinking_item() -> dict:
    """agent 動態：思考中。"""
    return {"activity": "thinking"}


def tool_item(name: str) -> dict:
    """agent 動態：使用工具，name 是工具名稱。"""
    return {"activity": "tool", "tool": name}
