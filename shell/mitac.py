"""Agent Builder（神通）API client。所有對平台的呼叫都在這個檔案。

對照 API 文件 v1.2.2：
    Ch.3  POST /api/v1/auth/login
    Ch.28 GET  /api/v1/version                       平台在不在線（公開，一定回 200）
    Ch.11 GET  /api/v1/spaces/{space}/apps/{app}/health   選的 App 能不能用（健康時 204）
    Ch.10 GET  /api/v1/spaces、/api/v1/spaces/{space}     一個 Space 有它的預設模型
    Ch.11 GET、POST /api/v1/spaces/{space}/apps
    Ch.11 GET  /api/v1/spaces/{space}/apps/{app}、.../parent_agent
    Ch.11 POST /api/v1/spaces/{space}/apps/{app}/attach_agent、.../detach_agents
    Ch.11 DELETE /api/v1/spaces/{space}/apps/{app}
    Ch.12 GET、POST /api/v1/spaces/{space}/agents
    Ch.12 GET、PUT  /api/v1/spaces/{space}/agents/{agent}     PUT 只改有送的欄位
    Ch.12 DELETE /api/v1/spaces/{space}/agents/{agent}        還有 App 接著它時是 409
    Ch.12 GET  /api/v1/spaces/{space}/agents/{agent}/health
    Ch.13 GET  /api/v1/spaces/{space}/providers、.../{id}     單一 provider 的回應裡有明文的金鑰
    Ch.17 GET  /api/v1/spaces/{space}/mcp_servers、.../{id}/tools
    Ch.15 GET  /api/v1/spaces/{space}/apps/{app}/users/{user}/sessions              我在這個 App 的 Session
    Ch.15 POST /api/v1/spaces/{space}/apps/{app}/users/{user}/sessions
    Ch.15 GET  /api/v1/spaces/{space}/apps/{app}/users/{user}/sessions/{id}/events  一個 Session 的對話記錄
    Ch.15 DELETE /api/v1/spaces/{space}/apps/{app}/users/{user}/sessions/{id}
    Ch.16 DELETE /api/v1/spaces/{space}/apps/{app}/users/{user}/sessions/{id}/artifacts/{name}  一張圖片，所有版本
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
import re
import socket
import threading
import time
import uuid
from typing import Callable, Iterator, Sequence
from urllib.parse import quote

import requests
from requests.adapters import HTTPAdapter

from . import chat_images, platform_errors
from .my_tool_calls import PlatformCall
from .platform_errors import (ADD_TOOLS, ATTACH, CHAT, CHECK_SPACE, CHECK_USE, DELETE_AGENT, MAKE_AGENT, MAKE_APP,
                              READ_BACK, READ_PROVIDERS, READ_TOOLS, UPDATE_AGENT)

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


# 平台在學生的每張圖片前面加的文字 part。它的結尾沒有文件，所以只看開頭和雙引號裡的名字。
PLATFORM_IMAGE_TEXT = re.compile(r'\[Uploaded Artifact:[^"\n]*"([^"\n]+)"[^\n]*')


def message_parts(text: str, after_stop: bool = False, images: Sequence[chat_images.Image] = ()) -> list[dict]:
    """送給 Remote Agent 的 new_message.parts：一個文字 part，後面每張圖片一個 part。
    after_stop 時，提示、空行、學生文字在同一個 part（平台的 agent 不讀第二個文字 part，見 docs/adr/0005）。"""
    return [{"text": AFTER_STOP_PREFIX + text if after_stop else text},
            *({"inline_data": image.for_json()} for image in images)]


def without_note(text: str) -> str:
    """拿掉提示。現在的格式：提示和空行在學生文字的最前面，在同一個 part。
    舊的格式：整個 part 就是提示，學生文字在第二個 part。spec 要求也濾掉舊的格式，
    因為真伺服器測試（VC-111）留下的 Session 裡有這種 part。"""
    if text == AFTER_STOP_NOTE:
        return ""
    return text.removeprefix(AFTER_STOP_PREFIX)


# 給學生看的說明：一句白話和下一步。平台的文字只在 details。
NO_ANSWER = "連不到 Agent Builder。請檢查網路，再試一次。"
REPLY_FAILED = "agent 沒有回答完。請等一下再試一次。"
TOOLS_FAILED = "它的工具現在不能用。請看「連線設定」第 3 步的授權。"
TOOL_ERRORS = ("MCPConnectionError", "MCPAuthenticationError", "CredentialRequired")
REWIND_NOT_FOUND = "RewindInvocationNotFound"
# agent 的錯誤裡，原因不是圖片的（Ch.14 和 LiteLLM 的名字）。其他的可能是模型不收圖片：不同的模型服務給的名字不一樣。
NOT_THE_IMAGES = (*TOOL_ERRORS, "AgentHealthCheckError", "KeyError", "JSONDecodeError", "CancelledError", "MaxTokensError",
                  "MAX_TOKENS", "ContextWindowExceededError", "RateLimitError", "AuthenticationError", "PermissionDeniedError",
                  "Timeout", "APIConnectionError", "ServiceUnavailableError", "InternalServerError", "Hosted_vllmException")


class MitacError(Exception):
    """平台回了錯誤。message 是給學生看的中文說明，沒有平台的文字。

    status 是 HTTP 狀態碼，沒有收到回答時是 None。判斷時用 status 和 error_type，不看英文的 detail。
    details 是「詳細內容」（platform_errors.details），已經拿掉密碼和 token。不可以給舞台。
    not_begun 是 True 時，agent 一定還沒有開始做。
    of_agent：平台收下了訊息，然後說 agent 或模型失敗了。maybe_images：模型可能不收這個對話裡的圖片。
    kept：訊息還是留在對話裡了，所以不可以再送一次。not_sent：沒有連上平台，所以它沒有收到這則訊息。"""
    not_begun = of_agent = maybe_images = kept = not_sent = False

    def __init__(self, message: str, status: int | None = None, error_type: str | None = None,
                 details: dict | None = None):
        super().__init__(message)
        self.status, self.error_type, self.details = status, error_type, details


class AuthError(MitacError):
    """401：沒登入、密碼錯，或 token 過期。"""


class ForbiddenError(MitacError):
    """403：沒有權限。"""


class NotFoundError(MitacError):
    """404：找不到，例如 Space 已經刪掉。"""


class TooManyError(MitacError):
    """429：太多人同時用。seconds 是平台說要等的秒數，沒有說時是 None。"""

    def __init__(self, message: str, seconds: int | None = None, **more):
        super().__init__(message, **more)
        self.seconds = seconds


class NetworkError(MitacError):
    """沒有收到回答：連不到、逾時或斷線。平台可能已經做完了。"""


class BadAnswerError(MitacError):
    """平台說成功了，但是回答的格式不對。要做的事可能已經做完了。"""


class ReplyStream:
    """agent 的一次回覆，一項一項讀。每一項的形狀就是送給瀏覽器的一則 SSE 訊息，
    例如 {"delta": "<文字>"}。錯誤照樣是例外（MitacError）。

    close() 可以從別的 thread 呼叫，讀到一半也會馬上結束，而且不算錯誤。
    Python 不能從別的 thread 關掉正在跑的 generator，所以 close() 呼叫 on_close，
    例如關掉和平台的 HTTP 回應。

    take_open_calls() 給還沒有結果的工具呼叫。每個呼叫只給一次，從別的 thread 呼叫也可以。
    """

    def __init__(self, items: Iterator[dict], on_close: Callable[[], None] = lambda: None,
                 take_open_calls: Callable[[], list[PlatformCall]] = list, used_tool: Callable[[], bool] = lambda: False):
        """used_tool：agent 用過工具了嗎？藏起來的呼叫也算，它不在項目裡。"""
        self._items, self._on_close, self.closed = items, on_close, False
        self.take_open_calls, self.used_tool = take_open_calls, used_tool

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


def from_agent(error: MitacError, answer) -> MitacError:
    """The same error, and it says if the agent failed. answer: the JSON of the platform. Only such a failure has "error"
    (Ch.14). A refusal of the platform itself has "detail"."""
    error.of_agent = isinstance(answer, dict) and bool(answer.get("error")) and error.error_type != REWIND_NOT_FOUND
    error.maybe_images = error.of_agent and error.error_type not in NOT_THE_IMAGES
    return error


def json_body(resp: requests.Response):
    """The JSON of a response, or None when the body is not JSON."""
    try:
        return resp.json()
    except ValueError:
        return None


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


def is_other_user(item: dict, user_id: str | None) -> bool:
    """這個 Session 是別人的嗎？平台沒有寫 userId 時，算自己的：路徑已經是自己的。"""
    return user_id is not None and item.get("userId") is not None and str(item["userId"]) != user_id


def session_list(sessions: list[dict]) -> list[dict]:
    """對話清單：[{"id", "name", "updated"}]，最新的在最前面。沒有名稱的 Session 顯示 id。"""
    out = [{"id": s["id"], "name": s.get("sessionName") or s["id"], "updated": s.get("lastUpdateTime") or 0}
           for s in sessions if isinstance(s, dict) and s.get("id")]
    return sorted(out, key=lambda s: s["updated"], reverse=True)


def chat_history(events: list[dict]) -> list[dict]:
    """把平台的 Session events 變成對話記錄：[{"role": "user" | "agent", "text"}]。
    學生的訊息有圖片時，多一個 "images"：[{"mime_type", "data"} | None]。None 是讀不到的圖片，它也佔一個位置。

    只留學生的文字和 agent 的文字（docs/adr/0002）。略過 thought、functionCall、
    functionResponse 和空的事件。functionResponse 的 role 也是 "user"，所以用 author 分。
    同一次回覆裡 agent 的幾段文字併成一則。學生的文字裡，停止後的提示（AFTER_STOP_NOTE）不顯示。
    """
    out: list[dict] = []
    for ev in events:
        role = "user" if ev.get("author") == "user" else "agent"
        parts = ((ev.get("content") or {}).get("parts")) or []
        images = []
        if role == "user":
            parts, images, _ = without_images(parts)
        texts = [p["text"] for p in parts
                 if isinstance(p, dict) and isinstance(p.get("text"), str) and not p.get("thought")]
        if role == "user":
            texts = [without_note(t) for t in texts]
        text = "\n\n".join(t.strip() for t in texts if t.strip())
        if not text and not images:
            continue
        if role == "agent" and out and out[-1]["role"] == "agent":
            out[-1]["text"] += "\n\n" + text
        else:
            out.append({"role": role, "text": text, **({"images": images} if images else {})})
    return out


def image_names(events: list) -> list[str]:
    """學生的圖片在平台上的名字（artifact）。agent 的檔案和學生的其他檔案不在裡面。"""
    names = [name for ev in events if isinstance(ev, dict) and ev.get("author") == "user"
             for name in without_images(((ev.get("content") or {}).get("parts")) or [])[2]]
    return list(dict.fromkeys(names))


def without_images(parts: list) -> tuple[list, list[dict | None], list[str]]:
    """(其他的 part, 圖片, 圖片在平台上的名字)，從學生的一則訊息分出來。平台加的文字不留下來。

    學生可以打一樣的字。VCStage 的學生文字一定是第一個 part，平台的文字後面才是圖片，所以用位置分。"""
    is_image = [isinstance(part, dict) and "inlineData" in part and _can_be_image(part["inlineData"]) for part in parts]
    if not any(is_image):
        return parts, [], []
    others, images, names = [], [], []
    for number, part in enumerate(parts):
        before_image = is_image[number + 1] if number + 1 < len(parts) else False
        if is_image[number]:
            data = part["inlineData"] if isinstance(part["inlineData"], dict) else {}
            image = chat_images.read(data.get("mimeType"), data.get("data"))
            images.append(image and image.for_json())
        elif (number or before_image) and (name := _platform_image_name(part)):
            if before_image:
                names.append(name)
            elif not _has_file(parts, number + 1):   # 平台沒有給它的圖片
                names.append(name)
                images.append(None)
        else:
            others.append(part)
    return others, images, names


def _can_be_image(data) -> bool:
    """不是圖片的檔案（例如從平台的網頁傳的 PDF）會寫自己是什麼。"""
    kind = data.get("mimeType") if isinstance(data, dict) else None
    return not isinstance(kind, str) or kind.startswith("image/")


def _platform_image_name(part) -> str | None:
    text = part.get("text") if isinstance(part, dict) else None
    found = PLATFORM_IMAGE_TEXT.fullmatch(text.strip()) if isinstance(text, str) else None
    return found and found[1]


def _has_file(parts: list, number: int) -> bool:
    return number < len(parts) and isinstance(parts[number], dict) and "inlineData" in parts[number]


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
    if error_type in ("CredentialRequired", "MCPAuthenticationError"):   # 後者：伺服器不收這個 token，要再連結
        return {"kind": "credential_required"}
    if error_type == "OAuthRefreshError":
        return {"kind": "refresh_failed"}
    return {"kind": "unreachable"}


def check_from_tool_test(status: int, body) -> dict:
    """POST api_servers/{id}/tools/{tool}/test 的回應。
    success: true 不代表能用：沒有授權時，錯誤放在 body_preview 裡。"""
    if status != 200 or not isinstance(body, dict):
        return {"kind": "cannot_check"}
    preview = str(body.get("body_preview") or "")
    if '"CredentialRequired"' in preview or (not body.get("success") and "Status Code: 401" in preview):
        return {"kind": "credential_required"}   # 401：API 不收這個 token，要再連結
    return {"kind": "healthy" if body.get("success") else "upstream_error"}


def pick_test_tool(tools: list[dict]) -> int | None:
    """測授權用的工具：GET、不用輸入、沒有停用。測試會真的呼叫它一次，所以只挑只讀的工具。"""
    for t in tools:
        if (isinstance(t, dict) and str(t.get("http_method", "")).upper() == "GET"
                and not t.get("input_schema") and not t.get("deprecated") and t.get("id") is not None):
            return t["id"]
    return None


def auth_state(connected: bool, check: dict) -> str:
    """一項工具的狀態，畫面用它決定燈號和按鈕（settings.js 的 AUTH_STATE）：
    ok 能用 | none 還沒連結 | expired 連結失效，要再連結 | broken 無法使用 | unknown 無法確認"""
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
PROVIDER_TIMEOUT = 15     # 秒。讀一個 provider 時，平台會去問模型服務有哪些模型
APP_HEALTH_TIMEOUT = 10    # 秒。App 健康檢查會檢查父代理和子代理鏈，比較慢
IMAGE_TIMEOUT = 15         # 秒。刪對話以前，讀它的事件或刪一張圖片
IMAGES_SECONDS = 45        # 秒。過了以後不再刪圖片：平台沒有回答時，學生不用等每一張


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
        self._unhealthy: set[tuple[int, int]] = set()   # (Space, agent)：最近一次健康檢查說不能聊天的
        self._health_lock = threading.Lock()   # 視窗在檢查時，清單也在讀
        self.other_sessions: set[str] = set()   # 清單裡別人的 Session：不顯示、不打開，也不刪除
        self.email: str | None = None   # 登入的 Email：從平台的錯誤文字裡拿掉它

    # --- helpers
    @property
    def headers(self) -> dict:
        return {"Authorization": f"Bearer {self.token}"} if self.token else {}

    def _request(self, method: str, path: str, step: str | None = None, **kw) -> requests.Response:
        """step 是哪一步（platform_errors），給「詳細內容」用。沒有 step 時，錯誤沒有 details。"""
        kw.setdefault("timeout", 30)
        try:
            resp = requests.request(method, f"{self.base}{path}", headers=self.headers, **kw)
        except requests.RequestException as e:
            raise self._no_answer(step) from e
        self._check(resp, step)
        return resp

    def _details(self, step: str | None, status: int | None, body: bytes = b"", error_type: str | None = None):
        return step and platform_errors.details(step, status, body, error_type, (self.email, self.token))

    def _no_answer(self, step: str | None) -> NetworkError:
        return NetworkError(NO_ANSWER, details=self._details(step, None))

    def _bad_answer(self, message: str, step: str, resp: requests.Response) -> BadAnswerError:
        return BadAnswerError(message, status=resp.status_code,
                              details=self._details(step, resp.status_code, resp.content))

    def _check(self, resp: requests.Response, step: str | None = None) -> None:
        status = resp.status_code
        if status < 400:
            return
        error, answer = self._error_of(resp, step)
        raise from_agent(error, answer) if step == CHAT else error

    def _error_of(self, resp: requests.Response, step: str | None) -> tuple[MitacError, object]:
        """（錯誤, 平台回答的 JSON）"""
        status = resp.status_code
        try:
            body = resp.content
        except requests.RequestException:   # 錯誤的內容讀到一半斷線：狀態碼就夠了
            body = b""
        answer = platform_errors.read_answer(body)
        error_type = platform_errors.error_type_of(answer)
        more = {"status": status, "error_type": error_type, "details": self._details(step, status, body)}
        if status == 401:
            return AuthError("登入已失效，請重新登入。", **more), answer
        if step == CHAT and error_type in TOOL_ERRORS:
            return MitacError(TOOLS_FAILED, **more), answer
        if status == 403:
            return ForbiddenError("沒有權限（403）。", **more), answer
        if status == 404:
            return NotFoundError("找不到（404）。", **more), answer
        if status == 429:
            wait = resp.headers.get("Retry-After", "")   # 秒數，或一個日期。日期不用
            seconds = int(wait) if wait.isdecimal() else None
            return TooManyError(f"現在很多人在用，請過 {seconds} 秒再試。" if seconds else "現在很多人在用，請過一下再試。",
                                seconds, **more), answer
        return MitacError(f"平台出錯了（{status}）。請等一下再試一次。", **more), answer

    # --- Ch.3
    def login(self, email: str, password: str) -> str:
        try:
            resp = requests.post(
                f"{self.base}/api/v1/auth/login",
                json={"email": email, "password": password},
                timeout=30,
            )
        except requests.RequestException as e:
            raise self._no_answer(None) from e
        if resp.status_code == 401:
            raise AuthError("登入失敗：帳號或密碼錯誤。")
        if resp.status_code == 403:
            raise ForbiddenError("登入失敗：帳號尚未啟用或已停權。")
        self._check(resp)   # 沒有 step：密碼不留著，所以沒辦法從平台的文字裡拿掉它
        data = resp.json()
        self.email = email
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
        return self._request("GET", "/api/v1/spaces", CHECK_SPACE).json().get("spaces", [])

    def list_apps(self, space_id: int, agent_id: int | None = None, name: str | None = None,
                  step: str = CHECK_SPACE) -> list[dict]:
        """agent_id：只要掛了這個 agent 的 App。name 的過濾不一定是完全相同，所以呼叫的人要自己再比一次。"""
        return self._read_list(f"/api/v1/spaces/{space_id}/apps", "apps", step, "平台回傳的清單格式不對。",
                               agent_id=agent_id, name=name)

    def list_apps_of(self, space_id: int, agent_id: int, step: str = CHECK_USE) -> tuple[list[dict], bool]:
        """掛了這個 agent 的 App，和平台是不是還有沒給的。"""
        return self._read_page(f"/api/v1/spaces/{space_id}/apps", "apps", step, "平台回傳的清單格式不對。",
                               agent_id=agent_id)

    def _read_list(self, path: str, field: str, step: str, message: str, **filters) -> list[dict]:
        return self._read_page(path, field, step, message, **filters)[0]

    def _read_page(self, path: str, field: str, step: str, message: str, **filters) -> tuple[list[dict], bool]:
        """一份清單，和平台是不是還有沒給的（回應裡有總數，而且比較多）。"""
        params = {key: value for key, value in filters.items() if value is not None}
        resp = self._request("GET", path, step, **({"params": params} if params else {}))
        data = json_body(resp)
        items = data.get(field) if isinstance(data, dict) else None
        if not isinstance(items, list) or not all(isinstance(i, dict) and {"id", "name"} <= i.keys() for i in items):
            raise self._bad_answer(message, step, resp)
        totals = [data[key] for key in ("total", "total_count", "count") if type(data.get(key)) is int]
        return items, max(totals, default=0) > len(items)

    # --- Ch.10 / Ch.11 / Ch.12 / Ch.17：建立 agent 和讀回來（docs/design/make-agent.md 第 6 節）。
    # step 可以換，因為同一個呼叫會用在不同的步驟。POST 沒有收到回答時不會自己再試：會多出一個。
    def _read_item(self, method: str, path: str, step: str, **kw) -> dict:
        """一個有 id 的物件。"""
        resp = self._request(method, path, step, **kw)
        data = json_body(resp)
        if not isinstance(data, dict) or type(data.get("id")) is not int:
            raise self._bad_answer("平台回傳的格式不對。請等一下再試一次。", step, resp)
        return data

    def get_space(self, space_id: int, step: str = CHECK_SPACE) -> dict:
        """有 default_llm_provider_id 和 default_llm_model_name。沒有設定時是 null，或沒有這個欄位。"""
        return self._read_item("GET", f"/api/v1/spaces/{space_id}", step)

    def list_agents(self, space_id: int, name: str | None = None, step: str = MAKE_AGENT) -> list[dict]:
        """只有基本欄位，沒有 instruction 和 tools。name 的過濾不一定是完全相同，所以呼叫的人要自己再比一次。"""
        return self._read_list(f"/api/v1/spaces/{space_id}/agents", "agents", step,
                               "平台回傳的 agent 清單格式不對。", name=name)

    def list_all_agents(self, space_id: int, can_chat: bool = False, step: str = CHECK_SPACE) -> tuple[list[dict], bool]:
        """Space 裡全部的 agent，只有基本欄位，和平台是不是還有沒給的。can_chat：只要已經有 App 的。"""
        return self._read_page(f"/api/v1/spaces/{space_id}/agents", "agents", step,
                               "平台回傳的 agent 清單格式不對。", parent="true" if can_chat else None)

    def get_agent(self, space_id: int, agent_id: int, step: str = READ_BACK) -> dict:
        """完整的 agent。沒有設定的欄位不會出現，例如 tools、provider_id。"""
        return self._read_item("GET", f"/api/v1/spaces/{space_id}/agents/{agent_id}", step)

    def create_agent(self, space_id: int, name: str, description: str, instruction: str,
                     provider_id: int | None = None, model_name: str | None = None, step: str = MAKE_AGENT) -> int:
        """新的 agent 的編號。沒有給模型時不送那兩個欄位：平台在執行時用 Space 的預設。"""
        body = {"type": "llm", "name": name, "description": description, "instruction": instruction}
        if provider_id is not None:
            body.update(provider_id=provider_id, model_name=model_name)
        return self._read_item("POST", f"/api/v1/spaces/{space_id}/agents", step, json=body)["id"]

    def update_agent(self, space_id: int, agent_id: int, step: str = UPDATE_AGENT, **fields) -> None:
        """只送給的欄位，例如 instruction="…" 或 tools={…}。其他的設定不變。"""
        self._request("PUT", f"/api/v1/spaces/{space_id}/agents/{agent_id}", step, json=fields)
        self.remember_health(space_id, agent_id, True)   # 以前的檢查結果是舊設定的

    def delete_agent(self, space_id: int, agent_id: int, step: str = DELETE_AGENT) -> None:
        """刪掉 agent，救不回來。先用 agent_delete_check.py 確定它是這個專案做的，而且沒有別的地方在用它。"""
        self._request("DELETE", f"/api/v1/spaces/{space_id}/agents/{agent_id}", step)

    def agent_is_healthy(self, space_id: int, agent_id: int, step: str = ADD_TOOLS) -> bool:
        """平台說 agent 可不可以執行。400 是不可以。其他的錯誤和沒有回答，照樣是例外：那時不知道。"""
        try:
            self._request("GET", f"/api/v1/spaces/{space_id}/agents/{agent_id}/health", step)
        except MitacError as e:
            if e.status == 400:
                self.remember_health(space_id, agent_id, False)
                return False
            raise
        self.remember_health(space_id, agent_id, True)
        return True

    def remember_health(self, space_id: int, agent_id: int, healthy: bool) -> None:
        with self._health_lock:
            (self._unhealthy.discard if healthy else self._unhealthy.add)((space_id, agent_id))

    def unhealthy_in(self, space_id: int) -> set[int]:
        """這個 Space 裡，最近一次檢查說不能聊天的 agent。"""
        with self._health_lock:
            return {agent for space, agent in self._unhealthy if space == space_id}

    def get_app(self, space_id: int, app_id: int, step: str = READ_BACK) -> dict:
        """parent_agent_id 是它接的 agent。沒有接時，沒有這個欄位。"""
        return self._read_item("GET", f"/api/v1/spaces/{space_id}/apps/{app_id}", step)

    def parent_agent(self, space_id: int, app_id: int, step: str = READ_BACK) -> dict:
        """App 接的 agent，完整的設定。App 不在，或沒有接 agent 時，都是 NotFoundError。"""
        return self._read_item("GET", f"/api/v1/spaces/{space_id}/apps/{app_id}/parent_agent", step)

    def create_app(self, space_id: int, name: str, description: str, step: str = MAKE_APP) -> int:
        """新的 App 的編號。它還沒有接 agent。"""
        return self._read_item("POST", f"/api/v1/spaces/{space_id}/apps", step,
                               json={"name": name, "description": description})["id"]

    def delete_app(self, space_id: int, app_id: int, step: str = MAKE_APP) -> None:
        """刪掉 App。先確定它是 VCStage 自己建的，因為刪了就救不回來。"""
        self._request("DELETE", f"/api/v1/spaces/{space_id}/apps/{app_id}", step)

    def attach_agent(self, space_id: int, app_id: int, agent_id: int, step: str = ATTACH) -> None:
        """把 agent 接上 App。平台會先檢查 agent，不能執行時是 400。"""
        self._request("POST", f"/api/v1/spaces/{space_id}/apps/{app_id}/attach_agent", step, json={"agent_id": agent_id})

    def detach_agents(self, space_id: int, app_id: int, step: str = DELETE_AGENT) -> None:
        """解除 App 接的全部 agent，不只一個。先確定裡面沒有別的 agent。"""
        self._request("POST", f"/api/v1/spaces/{space_id}/apps/{app_id}/detach_agents", step)

    def list_mcp_servers(self, space_id: int, step: str = READ_TOOLS) -> list[dict]:
        """每一項有 id、mcp_name 和 url。"""
        resp = self._request("GET", f"/api/v1/spaces/{space_id}/mcp_servers", step)
        data = json_body(resp)
        if not isinstance(data, list) or not all(isinstance(item, dict) and "id" in item for item in data):
            raise self._bad_answer("平台回傳的 MCP 清單格式不對。", step, resp)
        return data

    def list_mcp_tools(self, space_id: int, mcp_id: int, step: str = READ_TOOLS) -> list[str]:
        """這個帳號現在用得到的工具名字。還沒有授權時是 status 428 的 MitacError。"""
        return [tool["name"] for tool in self.read_mcp_tools(space_id, mcp_id, step)]

    def read_mcp_tools(self, space_id: int, mcp_id: int, step: str = READ_TOOLS) -> list[dict]:
        """同一份清單，每一個是 {"name", "about"}。about 是 MCP Server 寫的說明，可以是空的。"""
        resp = self._request("GET", f"/api/v1/spaces/{space_id}/mcp_servers/{mcp_id}/tools", step)
        data = json_body(resp)
        tools = data.get("tools") if isinstance(data, dict) else None
        if not isinstance(tools, list) or not all(isinstance(t, dict) and isinstance(t.get("name"), str) for t in tools):
            raise self._bad_answer("平台回傳的工具清單格式不對。", step, resp)
        return [{"name": tool["name"], "about": tool["description"] if isinstance(tool.get("description"), str) else ""}
                for tool in tools]

    # --- Ch.13：provider。單一 provider 的回應裡有明文的金鑰（api_key），還有 base_url。它們不可以離開這三個函式，
    # 所以錯誤的 details 只有步驟和狀態碼，沒有平台的文字，也沒有 error_type。
    def list_providers(self, space_id: int) -> list[dict]:
        """每一項只有 id、name 和 type。"""
        status, data = self._read_with_key(f"/api/v1/spaces/{space_id}/providers")
        items = data.get("providers") if isinstance(data, dict) else None
        if not isinstance(items, list) or not all(map(self._is_provider, items)):
            raise self._bad_provider(status)
        return [self._without_key(item) for item in items]

    def read_provider(self, space_id: int, provider_id: int) -> dict:
        """只有 id、name、type 和 models。models 是模型的名字，平台問不到時是空的。"""
        status, data = self._read_with_key(f"/api/v1/spaces/{space_id}/providers/{provider_id}")
        if not self._is_provider(data):
            raise self._bad_provider(status)
        models = data.get("available_models")
        return {**self._without_key(data), "models": [name for name in models if isinstance(name, str) and name]
                if isinstance(models, list) else []}

    def _read_with_key(self, path: str) -> tuple[int, object]:
        try:
            resp = self._request("GET", path, timeout=PROVIDER_TIMEOUT)   # 沒有 step：平台的文字不會進 details
        except MitacError as error:
            error.error_type, error.details = None, platform_errors.details(READ_PROVIDERS, error.status)
            raise
        return resp.status_code, json_body(resp)

    @staticmethod
    def _bad_provider(status: int) -> BadAnswerError:
        return BadAnswerError("平台回傳的 provider 格式不對。", status=status, details=platform_errors.details(READ_PROVIDERS, status))

    @staticmethod
    def _is_provider(item) -> bool:
        return isinstance(item, dict) and type(item.get("id")) is int and isinstance(item.get("name"), str)

    @staticmethod
    def _without_key(item: dict) -> dict:
        return {"id": item["id"], "name": item["name"], "type": item["type"] if isinstance(item.get("type"), str) else ""}

    # --- Ch.8：這個 Space 裡要使用者自己授權的 MCP Server 和 API 工具，以及這個帳號授權過沒有。
    # 回應：{"w1": [{"server_id", "server_name", "connected"}], "mcp": [...]}
    def list_connectable(self, space_id: int) -> dict:
        resp = self._request("GET", "/api/v1/identity/oauth/connectable", READ_TOOLS, params={"space_id": space_id})
        data = json_body(resp)
        if not isinstance(data, dict):
            raise self._bad_answer("平台回傳的授權清單格式不對。", READ_TOOLS, resp)
        return data

    # --- Ch.8 / Ch.9：撤銷自己的一項授權。kind 是 "mcp" 或 "api"。
    def revoke(self, kind: str, item_id: int) -> None:
        self._request("DELETE", f"{AUTH_KINDS[kind][2]}{item_id}")

    # --- Ch.15：只能讀寫自己的 Session，不用 Admin。
    def _sessions_path(self, space_id: int, app_id: int) -> str:
        return f"/api/v1/spaces/{space_id}/apps/{app_id}/users/{self.user_id}/sessions"

    def list_sessions(self, space_id: int, app_id: int) -> list[dict]:
        found = self._request("GET", self._sessions_path(space_id, app_id), CHAT).json().get("sessions", [])
        others = {s["id"] for s in found if isinstance(s, dict) and s.get("id") and is_other_user(s, self.user_id)}
        self.other_sessions |= others
        return [s for s in session_list(found) if s["id"] not in others]

    def _check_mine(self, session_id: str) -> None:
        if session_id in self.other_sessions:
            raise NotFoundError("找不到這個對話。")

    def session_history(self, space_id: int, app_id: int, session_id: str) -> list[dict]:
        return chat_history(self.session_events(space_id, app_id, session_id))

    def session_events(self, space_id: int, app_id: int, session_id: str, **kw) -> list[dict]:
        """一個 Session 的事件，照平台的格式。"""
        self._check_mine(session_id)
        resp = self._request("GET", f"{self._sessions_path(space_id, app_id)}/{session_id}/events", CHAT, **kw)
        data = json_body(resp)
        events = (data.get("events") or []) if isinstance(data, dict) else None
        if not isinstance(events, list):
            raise self._bad_answer("平台回傳的對話記錄格式不對。", CHAT, resp)
        if is_other_user(data, self.user_id):
            self.other_sessions.add(session_id)
            self._check_mine(session_id)
        return events

    def create_session(self, space_id: int, app_id: int, name: str, session_id: str | None = None) -> str:
        """session_id：自己指定 ID。網頁提問用 page- 開頭的 ID（docs/adr/0008）。"""
        wanted = session_id or f"stage-{uuid.uuid4().hex[:12]}"
        resp = self._request("POST", self._sessions_path(space_id, app_id), CHAT,
                             json={"session_id": wanted, "session_name": name})
        data = json_body(resp)
        made = data.get("id") if isinstance(data, dict) else None
        if not isinstance(made, str) or not made:
            def delete() -> None:
                try:
                    self.delete_session(space_id, app_id, wanted)
                except MitacError:
                    pass   # the error below is the one that counts
            # The platform may have made it. In the background: the student does not wait for the delete.
            threading.Thread(target=delete, daemon=True).start()
            raise self._bad_answer("平台回傳的 Session 格式不對。", CHAT, resp)
        return made

    def delete_images(self, space_id: int, app_id: int, session_id: str, more: Sequence[str] = ()) -> bool:
        """刪掉學生在這個 Session 傳的圖片。平台刪 Session 時不會刪它們，所以要先呼叫這個（VC-696）。

        False 是圖片可能還在平台。它不丟 MitacError：接著刪 Session 時，那個錯誤才是給學生看的。
        讀事件失敗時再讀一次。有圖片刪不掉時，剩下的再刪一次。
        more：倒帶可能拿掉的圖片的名字。它們不一定在事件裡（refused_images.py）。"""
        end = time.monotonic() + IMAGES_SECONDS
        try:
            try:
                events = self.session_events(space_id, app_id, session_id, timeout=IMAGE_TIMEOUT)
            except AuthError:
                raise
            except MitacError:
                try:
                    events = self.session_events(space_id, app_id, session_id, timeout=IMAGE_TIMEOUT)
                except AuthError:
                    raise
                except MitacError:
                    events = None   # 不知道裡面有沒有圖片
            left = list(dict.fromkeys([*image_names(events or []), *more]))
            for _ in range(2):
                left = [name for name in left
                        if time.monotonic() >= end or not self._delete_image(space_id, app_id, session_id, name)]
            return events is not None and not left
        except MitacError:   # 登入過期：再試也沒有用
            return False

    def delete_images_later(self, space_id: int, app_id: int, session_id: str, names: list[str],
                            gone: Callable[[str], None]) -> None:
        """倒帶以後，被拒絕的圖片不在事件裡了，所以 delete_images 找不到它們。學生不用等，刪不掉時也不說。
        gone：每刪掉一張，就用它的名字呼叫一次。"""
        def delete() -> None:
            try:
                for name in names:
                    if self._delete_image(space_id, app_id, session_id, name):
                        gone(name)
            except MitacError:   # 登入過期
                pass
        if names:
            threading.Thread(target=delete, daemon=True).start()

    def _delete_image(self, space_id: int, app_id: int, session_id: str, name: str) -> bool:
        path = f"{self._sessions_path(space_id, app_id)}/{session_id}/artifacts/{quote(name, safe='')}"
        try:
            self._request("DELETE", path, CHAT, timeout=IMAGE_TIMEOUT)
        except AuthError:
            raise
        except NotFoundError:   # 已經不在
            pass
        except MitacError:
            return False
        return True

    def delete_session(self, space_id: int, app_id: int, session_id: str) -> None:
        self._check_mine(session_id)
        self._request("DELETE", f"{self._sessions_path(space_id, app_id)}/{session_id}", CHAT)

    # --- Ch.17 / Ch.19：授權還能不能用。只回檢查結果，不丟例外（401 和連不到除外）。
    def _probe(self, method: str, path: str, **kw) -> tuple[int, object]:
        kw.setdefault("timeout", 70)   # 工具測試在平台上最多 60 秒
        try:
            resp = requests.request(method, f"{self.base}{path}", headers=self.headers, **kw)
        except requests.RequestException as e:
            raise self._no_answer(READ_TOOLS) from e
        if resp.status_code == 401:
            self._check(resp, READ_TOOLS)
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
                after_stop: bool = False, images: Sequence[chat_images.Image] = (), rewind: str | None = None) -> ReplyStream:
        """agent 的回覆，是一個 ReplyStream。事件的規則見 reply_items。
        第一次讀它的時候，才開和平台的連線。after_stop：在文字前面放停止後的提示。images：這則訊息的圖片。
        rewind：平台先把這個 invocation id 的訊息和它後面的都拿掉（refused_images.py）。"""
        payload = {
            "user_id": self.user_id,  # 伺服器會以登入者覆寫
            "session_id": session_id,
            "new_message": {"role": "user", "parts": message_parts(text, after_stop, images)},
            "streaming": True,
            **({"rewind_before_invocation_id": rewind} if rewind else {}),
        }
        sockets: list[socket.socket] = []
        responses: list[requests.Response] = []

        def connected(sock: socket.socket) -> None:
            sockets.append(sock)
            if stream.closed:   # 連線的時候，close() 來了：問題還沒有送出，所以不要送
                raise ConnectionAbortedError("close() 已經呼叫過")

        def close() -> None:
            for sock in sockets:
                shutdown_socket(sock)   # 先做這一步：在 Windows，只有 resp.close() 會等讀取結束
            for resp in responses:
                resp.close()

        def items() -> Iterator[dict]:
            try:
                with requests.Session() as http:   # 和 requests.post 一樣，但是記住 socket
                    for scheme in ("http://", "https://"):
                        http.mount(scheme, SocketAdapter(connected))
                    resp = http.post(
                        f"{self.base}/api/v1/spaces/{space_id}/apps/{app_id}/run_sse",
                        headers=self.headers,
                        json=payload,
                        stream=True,
                        timeout=(30, 300),
                    )
            except requests.RequestException as e:
                error = self._no_answer(CHAT)
                error.not_sent = not sockets
                raise error from e
            responses.append(resp)
            if stream.closed:   # 送出請求的時候，close() 來了
                resp.close()
                return
            with resp:
                self._check(resp, CHAT)
                resp.encoding = "utf-8"
                try:
                    yield from reply_items(resp.iter_lines(decode_unicode=True), calls, (self.email, self.token))
                except requests.RequestException as e:
                    raise self._no_answer(CHAT) from e

        calls = OpenCalls()
        stream = ReplyStream(items(), close, calls.take, lambda: calls.used)
        return stream


class SocketAdapter(HTTPAdapter):
    """每次連上平台時，在送出要求以前呼叫 on_connect(socket)。

    平台等到第一段回答才送出 header（Ch.14），在那以前 requests 不會給我們回應。
    agent 想很久時，只有這個 socket 可以用來關掉連線。"""

    def __init__(self, on_connect: Callable[[socket.socket], None]):
        super().__init__()
        self._on_connect = on_connect

    def get_connection_with_tls_context(self, *args, **kw):
        pool, on_connect = super().get_connection_with_tls_context(*args, **kw), self._on_connect

        class Connection(pool.ConnectionCls):
            def connect(self):
                super().connect()
                on_connect(self.sock)   # HTTPS 時，這是握手以後的 SSLSocket

        pool.ConnectionCls = Connection
        return pool


def shutdown_socket(sock: socket.socket) -> None:
    """結束一個正在用這個 socket 的讀取，從別的 thread 呼叫也可以。還在等 header 時也可以。

    在 Windows，從別的 thread 呼叫 Response.close() 會等那個讀取結束，shutdown() 也叫不醒它。
    關掉作業系統的 socket 才叫得醒它。在 Linux，shutdown() 就叫得醒它（VC-106）。所以兩個都做。
    先 detach()，之後 Python 才不會再關一次同一個 socket 編號。
    socket 已經關了就什麼都不做。

    HTTPS 的 sock 是 ssl.SSLSocket。它沒有自己的 detach()，用的是 socket.socket.detach()：
    只把物件標成已關閉，交出編號，不做 TLS 的關閉握手，所以不會卡住。
    SSLSocket.shutdown() 也先放掉 TLS 物件，所以正在等的讀取醒來時，只會丟 OSError 或 ValueError，
    ReplyStream 把 close() 之後的錯誤當成正常結束。"""
    if sock.fileno() == -1:
        return
    try:
        sock.shutdown(socket.SHUT_RDWR)
    except OSError:
        pass   # 對方已經關了
    try:
        socket.close(sock.detach())
    except OSError:
        pass


def reply_items(lines: Iterator[str], calls: OpenCalls | None = None,
                secrets: tuple[str | None, ...] = ()) -> Iterator[dict]:
    """把 run_sse 的 SSE 行變成回覆的項目：{"delta": "<文字>"}，或 agent 動態
    {"activity": "thinking"} / {"activity": "tool", "tool": "<functionCall.name>"}，
    參數裡有 tool_name 時，多一個 "tool_name"。其他參數不帶出來。

    規則（VC-103）：
    - event: display：text → delta；thought → thinking；functionCall → tool；functionResponse → thinking。
    - event: thinking：每個 part 都只給 agent 動態，text 不會變成 delta。
    - event: hide 和不認得的 event：什麼都不給。
    - streaming 時 partial 事件一段一段送文字和 thought，最後的完整事件會重複它們。
      同一個 author 送過 partial 之後，跳過它完整事件的 text 和 thought，但照樣處理 functionCall 和 functionResponse。
    - 同一次工具呼叫的事件可以來好幾次，後面的可能少了名字或參數。少的用前面的補（OpenCalls）。
    - 和上一個一樣的 agent 動態不再送。
    - 事件裡有 error 就丟 MitacError。secrets 是要從它的 details 拿掉的文字。
    """
    sent_partial: set[str] = set()   # 送過 partial 事件的 author
    last_activity: dict | None = None
    calls = calls or OpenCalls()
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
            error_type = platform_errors.error_type_of(event)
            raise from_agent(MitacError(
                TOOLS_FAILED if error_type in TOOL_ERRORS else REPLY_FAILED, error_type=error_type,
                details=platform_errors.details(CHAT, None, json.dumps(event).encode(), secrets=secrets)), event)
        hidden = display_mode not in ("display", "thinking")   # hide，或平台以後加的模式
        is_partial = bool(event.get("partial"))
        author = event.get("author") or ""
        calls.next_event()
        for part in (event.get("content") or {}).get("parts") or []:
            if part.get("functionResponse"):   # 藏起來的結果也讓呼叫結束
                calls.end(part["functionResponse"].get("id"), part["functionResponse"].get("name"))
            if hidden and not part.get("functionCall"):   # 藏起來的呼叫也要記住：停止時它也要停
                continue
            item = _part_item(part, display_mode, skip_text=not is_partial and author in sent_partial)
            if item is None:
                continue
            if part.get("functionCall"):
                item = calls.complete(part["functionCall"].get("id"), author, item, part["functionCall"].get("args"))
            if hidden:
                continue
            if is_partial:
                sent_partial.add(author)
            if item is None:
                continue
            if "activity" in item:
                if item == last_activity:
                    continue
                last_activity = item
            else:
                last_activity = None   # 文字之後，下一個 agent 動態要再顯示
            yield item


class OpenCalls:
    """一則回覆裡還沒有結果的工具呼叫。同一次呼叫的事件少了名字或 tool_name 時，從這裡補。
    按「停止」時，另一個 thread 用 take() 拿走它們。

    平台文件沒有寫 functionCall 有沒有 id。兩邊都有 id 時，只看 id。
    不然就看已經知道的 author、名字和 tool_name 有沒有不同。同一個事件裡的是不同的呼叫。
    """

    def __init__(self):
        self._open: list[dict] = []   # {"id", "author", "event", "tool", "tool_name", "args", "seen"}，新的在後面
        self._event = 0
        self.used = False   # 有過一次呼叫，也算藏起來的和沒有名字的
        self._lock = threading.Lock()

    def next_event(self) -> None:
        self._event += 1

    def take(self) -> list[PlatformCall]:
        """拿走現在還沒有結果的呼叫。"""
        with self._lock:
            taken, self._open = self._open, []
        return [PlatformCall(call["tool"], call["tool_name"], call["args"], call["seen"]) for call in taken]

    def complete(self, call_id, author: str, item: dict, args=None) -> dict | None:
        """補好的 tool_item()，或 None：還不知道工具的名字，所以什麼都不顯示。"""
        name, tool_name = item["tool"], item.get("tool_name")
        self.used = True
        tool = name or ("use_my_tool" if tool_name else "")   # tool_name 是 use_my_tool 的參數
        with self._lock:
            call = next((call for call in reversed(self._open) if call["event"] != self._event
                         and self._fits(call, call_id, author=author, tool=tool, tool_name=tool_name)), None)
            if call is None:
                call = {"id": None, "author": author, "tool": tool, "tool_name": None, "args": None,
                        "seen": time.monotonic()}
                self._open.append(call)
            call.update(id=call_id or call["id"], tool=name or call["tool"] or tool,
                        tool_name=tool_name or call["tool_name"], event=self._event)
            if isinstance(args, dict) and (args or call["args"] is None):
                call["args"] = args
        return tool_item(call["tool"], call["tool_name"]) if call["tool"] else None

    def end(self, call_id, name: str | None) -> None:
        """工具有結果了，它的呼叫就結束。沒有 id 時看名字：同名的都結束。連名字也沒有時，全部結束。"""
        with self._lock:
            self._open = [call for call in self._open if not self._fits(call, call_id, tool=name)]

    @staticmethod
    def _fits(call: dict, call_id, **known) -> bool:
        if call["id"] and call_id:
            return call["id"] == call_id
        return all(not value or not call[key] or call[key] == value for key, value in known.items())


def _part_item(part: dict, display_mode: str, skip_text: bool) -> dict | None:
    """平台事件的一個 part 變成回覆的一個項目，或 None。"""
    if part.get("functionCall"):
        args = part["functionCall"].get("args")   # 平台文件沒有寫，所以可能沒有
        return tool_item(part["functionCall"].get("name") or "",
                         args.get("tool_name") if isinstance(args, dict) else None)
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


def tool_item(name: str, tool_name: str | None = None) -> dict:
    """agent 動態：使用工具，name 是工具名稱。tool_name 是參數裡的「我的工具」英文名字。"""
    item = {"activity": "tool", "tool": name}
    return {**item, "tool_name": tool_name} if tool_name and isinstance(tool_name, str) else item
