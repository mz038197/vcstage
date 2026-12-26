"""朗讀、語音輸入、即時字幕、即時通話、即時口譯和決策共用的部分：讀課堂金鑰、呼叫 router、換成中文說明（docs/adr/0012、0015 和 0016）。
用哪一把金鑰和哪一個模型在 ai_access.py。

每一種功能有自己的檔案（例如 ai_speak.py）：檢查網頁送來的內容，用 ask_router() 問一次，再檢查回覆。
即時字幕、即時通話和即時口譯不用 ask_router()，因為它們是一直開著的連線（ai_live.py、ai_captions.py、ai_call.py 和
ai_interpret.py）。
HTTP 入口在 server.py。課堂金鑰和 router 的原文都不可以出現在回覆、錯誤或記錄。
"""

from __future__ import annotations

import asyncio
import io
import socket
import threading
import time
from functools import partial
from pathlib import Path
from typing import Callable

import requests
from dotenv import dotenv_values

from .mitac import SocketAdapter, shutdown_socket
from .page_question import PageLeft

ROUTER = "https://ai.vanscoding.com/v1"
PORTAL = "https://ai.vanscoding.com/portal"   # 學生在這裡拿課堂金鑰
KEY_NAME = "VCR_API_KEY"   # .env 的那一格
TIME_LIMIT = 60.0          # 秒，一次呼叫最多等這麼久
CHECK_SECONDS = 0.1        # 等待時，多久看一次網頁還在不在、有沒有超過時間
MICROPHONE = threading.Lock()   # 語音輸入、即時字幕、即時通話和即時口譯共用，所以不會同時用麥克風，各自也一次一個
CALLING = threading.Event()     # 即時通話或即時口譯進行中。朗讀要看它，因為兩個 AI 的聲音不可以一起播，朗讀也不可以又被翻譯

# code: (HTTP 狀態, 給使用者看的說明)。只放幾種功能都會用到的。一種功能自己的 code 寫在它的檔案。
ERRORS = {
    "bad_request": (400, "網頁送來的內容格式不對。"),
    "key_missing": (400, f"還沒有課堂金鑰。請到 {PORTAL} 拿金鑰，貼到 .env 的 {KEY_NAME}，存檔後再試一次。"),
    "key_rejected": (401, f"課堂金鑰不對或過期了。請到 {PORTAL} 拿這次上課的金鑰，換掉 .env 的 {KEY_NAME}，存檔後再試一次。"),
    "class_not_started": (403, "課堂還沒開始，所以還不能用。請等上課後再試。"),
    "not_open": (403, "老師還沒開放這個功能，請問老師。"),
    "too_long": (413, "內容太長了，請縮短後再試。"),
    "busy": (409, "上一個還沒做完，請等一下。"),
    "too_many": (429, "現在很多人在用，請過一下再試。"),
    "time_limit": (504, "等太久了，還沒有結果。請過一下再試。"),
    "network": (502, "連不到 AI 服務。請檢查網路，再試一次。"),
    "failed": (502, "AI 服務沒有給出可以用的結果。請過一下再試，還是不行就問老師。"),
}

# router 拒絕時的 code，和沒有 code 時的 HTTP 狀態。來源是 vans_coding_router 的 src/domain/errors.py。
# 要的模型和老師的設定不合時，是 model_not_allowed，例如「學生自選」時送 vcr-auto。
ROUTER_CODES = {
    "api_key_not_started": "class_not_started",
    "tts_disabled": "not_open",
    "speech_transcription_disabled": "not_open",
    "decision_disabled": "not_open",
    "upstream_busy": "too_many",
}
ROUTER_STATUS = {401: "key_rejected", 413: "too_long", 429: "too_many", 504: "time_limit"}


class AiError(Exception):
    """沒有結果。message 是給使用者看的中文說明，code 給程式判斷。
    code 不在 ERRORS 時，要自己給 message 和 status。"""

    def __init__(self, code: str, message: str | None = None, status: int = 400):
        self.code = code
        self.status, text = ERRORS.get(code, (status, None))
        self.message = message or text
        super().__init__(self.message)


class ModelNotAllowed(AiError):
    """router 不讓這堂課用這個模型。它還沒有開始工作，所以可以換一個模型再送。"""

    def __init__(self):
        super().__init__("not_open")


async def read_json(request) -> dict:
    """網頁送來的 JSON 物件。不用 FastAPI 的檢查，因為它的錯誤沒有 error 和 code。"""
    try:
        body = await request.json()
    except ValueError:
        body = None
    if not isinstance(body, dict):
        raise AiError("bad_request")
    return body


async def ask_router(request, in_progress: threading.Lock, access, path: str,
                     read: Callable[[requests.Response], object], only=None, **content):
    """用 POST 問 router，回傳 read(回覆)。失敗時丟 AiError，網頁離開時丟 PageLeft。
    只有 router 拒絕金鑰或模型時，access 才換一個再送。其他的失敗不會自動重試。

    in_progress：每一種功能自己的 Lock，所以同一種一次一個，第二個馬上得到 busy。語音輸入的是 MICROPHONE。
    read：只收到 HTTP 200 的回覆。內容不對時，由它丟 AiError("failed")。它在別的 thread 執行。
    access：ai_access.Access。它加上金鑰和模型。only：ai_access.OnlyModel，「學生自選」時只能用這個模型。
    content：requests.post 的 json，或 data 和 files，不寫 model。"""
    if not in_progress.acquire(blocking=False):
        raise AiError("busy")
    ends = time.monotonic() + TIME_LIMIT
    call = RouterCall(lambda send: read(access.ask(send, path, only, content)))
    try:
        while not await asyncio.to_thread(call.finished.wait, CHECK_SECONDS):
            if time.monotonic() >= ends:
                raise AiError("time_limit")
            if await request.is_disconnected():
                raise PageLeft
        return call.result()
    finally:
        call.close()
        in_progress.release()


def read_key(env_file: Path) -> str:
    """.env 檔案現在的課堂金鑰。不看環境變數，因為那是啟動時的舊值。"""
    try:
        text = env_file.read_text(encoding="utf-8-sig", errors="replace")
    except OSError:   # 沒有 .env
        text = ""
    key = (dotenv_values(stream=io.StringIO(text), interpolate=False).get(KEY_NAME) or "").strip()
    if not key:
        raise AiError("key_missing")
    if not key.isascii() or not key.isprintable() or " " in key:   # 不能放進 header，requests 的錯誤會寫出它
        raise AiError("key_rejected")
    return key


class RouterCall:
    """一次呼叫，在自己的 thread 裡跑。close() 關掉連線，所以那個 thread 不會繼續等。"""

    def __init__(self, work: Callable):
        self.finished = threading.Event()
        self._sockets: list[socket.socket] = []
        self._closed = False
        self._answer, self._error = None, None
        threading.Thread(target=self._run, args=(work,), daemon=True).start()

    def result(self):
        """finished 以後才可以呼叫。"""
        if self._error is not None:
            raise self._error
        return self._answer

    def close(self) -> None:
        self._closed = True
        for sock in self._sockets:
            shutdown_socket(sock)

    def _run(self, work: Callable) -> None:
        try:
            self._answer = work(partial(send, connected=self._connected))
        except Exception as error:   # 也包括沒想到的錯誤：result() 會在等待的那一邊丟出來
            self._error = error
        finally:
            self.finished.set()

    def _connected(self, sock: socket.socket) -> None:
        self._sockets.append(sock)
        if self._closed:   # 連線的時候，close() 來了，所以不要送
            raise ConnectionAbortedError("close() was called")


def send(method: str, key: str, path: str, connected: Callable[[socket.socket], None] = lambda _sock: None,
         timeout: float | None = None, **content) -> requests.Response:
    """用這把金鑰問 router 一次。不是 HTTP 200 時丟 AiError。connected：連線以後，拿到它的 socket。"""
    def with_key(request):   # 用 auth，requests 才不會換成 .netrc 的帳號
        request.headers["Authorization"] = f"Bearer {key}"
        return request

    # from None：requests 的錯誤裡有送出的請求
    try:
        with requests.Session() as http:
            for scheme in ("http://", "https://"):
                http.mount(scheme, SocketAdapter(connected))
            response = http.request(method, ROUTER + path, auth=with_key, timeout=timeout or TIME_LIMIT,
                                    allow_redirects=False,   # 不把金鑰和內容送到別的網址
                                    **content)
    except requests.ConnectTimeout:
        raise AiError("network") from None
    except requests.Timeout:
        raise AiError("time_limit") from None
    except (requests.ConnectionError, requests.exceptions.ChunkedEncodingError):
        raise AiError("network") from None
    except requests.RequestException:
        raise AiError("failed") from None
    if response.status_code != 200:
        raise why_refused(response)
    return response


def why_refused(response: requests.Response) -> AiError:
    """router 的錯誤是 {"error": {"message", "type", "param", "code"}}。上游的錯誤和 503 常常沒有 code。"""
    try:
        code = response.json()["error"]["code"]
    except (ValueError, KeyError, TypeError):
        code = None
    if code == "model_not_allowed":
        return ModelNotAllowed()
    return AiError(ROUTER_CODES.get(str(code)) or ROUTER_STATUS.get(response.status_code, "failed"))
