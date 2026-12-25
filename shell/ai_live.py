"""一直開著連線的聲音功能（即時字幕、即時通話和即時口譯）共用的部分：和 router 的 WebSocket、麥克風的鎖，和網頁那一邊從連上到結束的順序
（docs/adr/0015）。金鑰和模型的選法在 ai_access.py，錯誤的說明在 ai.py。

每一種功能用 Entry 寫出它在 router 的入口：網址、模型清單、什麼時候算開始，和 router 的 code。
開始的設定，和結束時的說明文字，也由每一種功能自己給。中間的工作是 Live 的子類別。
聲音、文字、課堂金鑰和 router 的原文都不可以出現在記錄。
"""

from __future__ import annotations

import asyncio
import base64
import json
import logging
import ssl
import threading
from contextlib import suppress
from dataclasses import dataclass, field
from typing import AsyncIterator, Callable, Mapping
from urllib.parse import urlencode

import requests
from starlette.websockets import WebSocket, WebSocketDisconnect
from websockets.asyncio.client import ClientConnection, connect
from websockets.exceptions import ConnectionClosed, InvalidMessage, WebSocketException

from . import ai
from .ai import AiError, ModelNotAllowed
from .ai_access import Access, FirstOf, with_model
from .page_question import PageLeft

TRANSCRIPT = "conversation.item.input_audio_transcription."   # 使用者的文字：後面是 delta、completed 或 failed
RATE = 24000             # 每秒幾個聲音的點。每一點 2 個 byte（PCM16、單聲道）

MOST_BYTES = 16 * 1024 * 1024   # router 的一個事件最多這麼大，和 router 從 OpenAI 收的上限一樣。聲音可以很長

# 等待的上限。估計值。
CLOSE_SECONDS = 0.5      # 關掉 router 的連線時，等它回答。要比 VCStage 關閉時等的 1 秒短
FREE_SECONDS = 1.0       # 麥克風有人用時，等這麼久才說 busy，因為前一個可能正在結束
CHECK_SECONDS = 0.1      # 多久看一次時間

# websockets 會把金鑰、聲音和文字寫進記錄，所以給它一個什麼都不寫的。不用 getLogger 和 disabled，因為 uvicorn 啟動時會打開它。
SILENT_LOG = logging.Logger("vcstage.live", logging.CRITICAL + 1)


@dataclass(frozen=True)
class Entry:
    """一種功能在 router 的入口。"""
    path: str            # 加在 ai.ROUTER 後面
    models: str          # 模型清單的路徑
    only: FirstOf        # 「學生自選」時用哪一個模型
    # begins(送出的設定)：給這一次連線一個新的檢查。它看 router 的每一個事件，回傳 True 時就是開始了
    begins: Callable[[dict], Callable[[dict], bool]]
    query: Mapping[str, str] = field(default_factory=dict)          # 網址的參數，不寫 model
    # router 的 code: 我們的 code，加在 ai.ROUTER_CODES 後面。code 不在 ai.ERRORS 時，寫成 (code, 說明)
    router_codes: Mapping[str, str | tuple[str, str]] = field(default_factory=dict)
    other_model: tuple[str, ...] = ()   # 除了 model_not_allowed，還有哪些 code 是現在不能用這個模型

    def address(self, model: str) -> str:
        return f"ws{ai.ROUTER.removeprefix('http')}{self.path}?{urlencode({'model': model, **self.query}, safe='@/:')}"

    def refused(self, event: dict) -> AiError:
        """router 的 error 事件。它的原文不給網頁看。"""
        error = event.get("error")
        code = str(error.get("code")) if isinstance(error, dict) else ""
        if code == "invalid_api_key":
            return KeyRefused()
        if code == "model_not_allowed" or code in self.other_model:
            return ModelNotAllowed()
        ours = {**ai.ROUTER_CODES, **self.router_codes}.get(code, "failed")
        return AiError(ours) if isinstance(ours, str) else AiError(*ours)

    def why_closed(self, closed: ConnectionClosed) -> AiError:
        """router 關閉時，原因就是它的 code。沒有原因時是斷線。"""
        code = closed.rcvd.reason if closed.rcvd else ""
        return self.refused({"error": {"code": code}}) if code else AiError("network")


class KeyRefused(AiError):
    """router 的 invalid_api_key：金鑰不對、過期，或課堂還沒開始。還不知道是哪一種，所以 code 不是 key_rejected，
    Access 也就不會把連結的金鑰記成過期。"""

    def __init__(self):
        super().__init__("failed")


class Microphone:
    """一次即時的功能拿著 ai.MICROPHONE。最後一定要 free()，沒有拿到時也可以。clock：看時間的函式。
    running：拿著的時候要打開的 Event，可以不寫。"""

    def __init__(self, clock: Callable[[], float], running: threading.Event | None = None):
        self._clock = clock
        self._running = running or threading.Event()
        self._taken = False

    async def take(self) -> None:
        ends = self._clock() + FREE_SECONDS
        while not ai.MICROPHONE.acquire(blocking=False):
            if self._clock() >= ends:
                raise AiError("busy")
            await asyncio.sleep(CHECK_SECONDS)
        self._taken = True
        self._running.set()

    def free(self) -> None:
        if self._taken:
            self._taken = False
            self._running.clear()
            ai.MICROPHONE.release()


class Live:
    """一次即時的功能：網頁和 router 中間的工作。每一種功能繼承它，寫 run()。line：RouterLine，或模擬模式的。
    running：進行中要打開的 Event，讓其他功能知道。可以不寫。"""

    def __init__(self, page: WebSocket, line, clock: Callable[[], float], running: threading.Event | None = None):
        self._page, self._line, self._microphone = page, line, Microphone(clock, running)

    async def run(self) -> tuple[str, str]:
        """回傳結束的 code 和說明。失敗時丟 AiError，網頁離開時丟 PageLeft。"""
        raise NotImplementedError

    async def tell_the_rest(self) -> None:
        """已經關掉了，但是網頁還沒收到 ended。在這裡送最後的內容。"""

    async def hold(self) -> None:
        """從網頁連上到結束。"""
        await self._page.accept()
        try:
            try:
                code, message = await self.run()
            except AiError as error:
                code, message = error.code, error.message
            finally:   # 先關掉，網頁知道結束時就可以再開始
                try:
                    await self._line.close()
                finally:
                    self._microphone.free()
            await self.tell_the_rest()
            await self.tell(type="ended", code=code, message=message)
            await self._page.close()
        except (PageLeft, WebSocketDisconnect, RuntimeError):   # RuntimeError：已經斷了還要關
            pass   # 沒有人會收到

    async def tell(self, **message) -> None:
        await self._to_page(self._page.send_json(message))

    async def tell_sound(self, sound: bytes) -> None:
        await self._to_page(self._page.send_bytes(sound))

    async def _to_page(self, sending) -> None:
        try:
            await sending
        except (WebSocketDisconnect, RuntimeError):
            raise PageLeft from None

    async def from_page(self) -> AsyncIterator[bytes | dict]:
        """網頁送來的聲音和訊息。讀的人不可以等 router，這樣網頁離開或按停止時馬上知道。"""
        while True:
            message = await self._page.receive()
            if message["type"] == "websocket.disconnect":
                raise PageLeft
            sound = message.get("bytes")
            if sound is not None and len(sound) % 2:
                raise AiError("bad_request")
            yield json_object(message.get("text")) if sound is None else sound


class DirectConnect(connect):
    """不跟著轉址走，所以不把金鑰和聲音送到別的網址。"""

    def process_redirect(self, exc: Exception) -> Exception:
        return exc


class RouterLine:
    """和 router 的一次連線。用完一定要 close()，還在連線時也可以。
    start_seconds：start() 最多等這麼久，也包括換金鑰和換模型。clock：看時間的函式。"""

    def __init__(self, access: Access, entry: Entry, start_seconds: float, clock: Callable[[], float]):
        self._access, self._entry = access, entry
        self._start_seconds, self._clock = start_seconds, clock
        self._connection: ClientConnection | None = None
        self._starting: asyncio.Task | None = None
        self._call: ai.RouterCall | None = None
        self._closed = False

    async def start(self, session: dict) -> None:
        """router 說可以開始才回來。金鑰和模型的選法會讀檔案，也會用 HTTP 問 router，所以在別的 thread，連線則在這個
        event loop。只有 router 在開始以前拒絕金鑰或模型時，才換一個再連線。"""
        loop = asyncio.get_running_loop()
        ends = self._clock() + self._start_seconds
        models = self._entry.models

        def choose_and_start(send) -> None:
            secure = certificates() if ai.ROUTER.startswith("https:") else None

            def with_this_key(key: str) -> None:
                try:
                    with_model(send, key, models, self._entry.only, lambda model: asyncio.run_coroutine_threadsafe(
                        self._start(key, model, session, secure), loop).result())
                except KeyRefused:
                    send("GET", key, models)   # WebSocket 不說為什麼，HTTP 會：金鑰不對，或課堂還沒開始
                    raise

            self._access.with_key(with_this_key)

        call = self._call = ai.RouterCall(choose_and_start)
        while not await asyncio.to_thread(call.finished.wait, CHECK_SECONDS):
            if self._clock() >= ends:
                raise AiError("time_limit")
        call.result()

    async def _start(self, key: str, model: str, session: dict, secure: ssl.SSLContext | None) -> None:
        if self._closed:   # 讀金鑰的時候，網頁離開了
            raise PageLeft
        self._starting = asyncio.current_task()
        try:
            await self._open(key, model, session, secure)
        except ConnectionClosed as closed:   # from None：原來的錯誤可能有送出的內容
            raise self._entry.why_closed(closed) from None
        except (OSError, InvalidMessage):
            raise AiError("network") from None
        except WebSocketException:
            raise AiError("failed") from None

    async def _open(self, key: str, model: str, session: dict, secure: ssl.SSLContext | None) -> None:
        connection = self._connection = await DirectConnect(
            self._entry.address(model), additional_headers={"Authorization": f"Bearer {key}"}, ssl=secure,
            logger=SILENT_LOG, compression=None, max_size=MOST_BYTES, open_timeout=None, close_timeout=CLOSE_SECONDS)
        try:
            with suppress(ConnectionClosed):   # router 可能已經拒絕並關閉。原因還沒讀，在下面的 recv()
                await self.send({"type": "session.update", "session": session})
            begun = self._entry.begins(session)
            while True:   # router 先接受連線，再檢查金鑰和模型，所以連上了還不是開始
                event = json_object(await connection.recv())
                if event.get("type") == "error":
                    raise self._entry.refused(event)
                if begun(event):
                    return
        except BaseException:
            await shut(connection)
            raise

    async def send(self, event: dict) -> None:
        await self._connection.send(json.dumps(event))

    async def events(self) -> AsyncIterator[dict]:
        """router 送來的事件。連線結束時丟 AiError。router 結束時先送 error，再關閉。
        沒有關閉的 error 是 AI 服務的，連線還會繼續，所以只在它是最後一個事件時才算。
        我們送的事件有 event_id，而且被拒絕時，給 {"type": "refused", "event_id"}。原文不給。"""
        problem = None
        try:
            async for message in self._connection:
                event = json_object(message)
                if event.get("type") == "error":
                    problem = self._entry.refused(event)
                    error = event.get("error")
                    if isinstance(error, dict) and error.get("event_id"):
                        yield {"type": "refused", "event_id": error["event_id"]}
                else:
                    problem = None
                    yield event
            raise problem or AiError("network")
        except ConnectionClosed as closed:
            raise problem or self._entry.why_closed(closed) from None

    async def close(self) -> None:
        self._closed = True
        if self._call is not None:
            self._call.close()
        if self._starting is not None:
            self._starting.cancel()   # 已經做完時沒有作用
            await asyncio.wait([self._starting])
        if self._connection is not None:
            await shut(self._connection)


async def shut(connection: ClientConnection) -> None:
    """router 不讀也不回答時，close() 會一直等，所以時間到了就直接切斷。"""
    try:
        await asyncio.wait_for(connection.close(), CLOSE_SECONDS)
    except (TimeoutError, asyncio.TimeoutError):   # Python 3.10 的兩個不一樣
        pass
    finally:
        connection.transport.abort()


def sound_event(sound: bytes) -> dict:
    """把麥克風的聲音送給 router 的事件。"""
    return {"type": "input_audio_buffer.append", "audio": base64.b64encode(sound).decode()}


class InOrder:
    """對話的每一句（item）的 id，照說話的順序。AI 服務不保證哪一句的文字先來，所以用它說的「前一句」來排。"""

    def __init__(self):
        self.items: list[str] = []

    def place(self, item: str, previous=None) -> None:
        """previous：前一句的 id。不知道時不寫，新的一句就先放在最後。"""
        if isinstance(previous, str) and previous != item:
            self.place(previous)
            if item in self.items and self.items.index(item) < self.items.index(previous):
                self.items.remove(item)
            if item not in self.items:
                self.items.insert(self.items.index(previous) + 1, item)
        elif item not in self.items:
            self.items.append(item)


def answers_to(read: Callable[[object], object]) -> Callable[[dict], Callable[[dict], bool]]:
    """給 Entry.begins：看 router 的事件，直到它回答了我們的設定。read(設定)：設定裡只有我們會寫的部分。
    router 會先送自己的設定，也會轉來它的回答，所以第一個 session.updated 通常不是我們的。
    不只比內容，因為 AI 服務可能用別的寫法回答。"""
    def begins(sent: dict) -> Callable[[dict], bool]:
        accepted = 0

        def begun(event: dict) -> bool:
            nonlocal accepted
            if event.get("type") != "session.updated":
                return False
            accepted += 1
            return accepted == 2 or read(event.get("session")) == read(sent)

        return begun

    return begins


def certificates() -> ssl.SSLContext:
    """這台電腦相信的憑證，加上 requests 用的，所以和其他功能一樣連得到 router。"""
    context = ssl.create_default_context()
    context.load_verify_locations(requests.certs.where())
    return context


def json_object(text) -> dict:
    """網頁或 router 的一個訊息。不是 JSON 物件時是空的。"""
    try:
        data = json.loads(text)
    except (ValueError, TypeError, RecursionError):
        return {}
    return data if isinstance(data, dict) else {}


async def first(*works):
    """同時做，回傳先做完的那一個的結果（或丟出它的錯誤），並停止其他的。同時做完時，前面的優先。"""
    tasks = [asyncio.create_task(work) for work in works]
    try:
        await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        return next(task for task in tasks if task.done()).result()
    finally:
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
