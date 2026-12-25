"""即時字幕：網頁一邊送聲音，一邊拿到文字（docs/adr/0015）。共用的部分在 ai.py，金鑰的選法在 ai_access.py。

網頁和 VCStage 之間是一條 WebSocket，VCStage 和 router 之間是另一條。網頁只拿到文字，拿不到金鑰。
聲音和文字只在記憶體，不存檔，也不寫進記錄。

網頁送來：{"type": "start"}，然後是聲音（PCM16、24 kHz、單聲道），最後是 {"type": "stop"}。
網頁收到：{"type": "started"}、{"type": "words", "text", "draft"}，最後一定是 {"type": "ended", "code", "message"}。
沒有 started 就 ended，是還沒開始就失敗。瀏覽器看不到連線被拒絕的原因，所以錯誤都在接受連線以後才送。
"""

from __future__ import annotations

import array
import asyncio
import base64
import json
import logging
import re
import ssl
import time
from contextlib import suppress
from typing import AsyncIterator

import requests
from starlette.websockets import WebSocket, WebSocketDisconnect
from websockets.asyncio.client import ClientConnection, connect
from websockets.exceptions import ConnectionClosed, InvalidMessage, WebSocketException

from . import ai
from .ai import AiError
from .ai_access import Access
from .page_question import PageLeft
from .router_models import AUTO

RATE = 24000             # 每秒幾個聲音的點。每一點 2 個 byte
LANGUAGES = ("zh-tw", "en")

# 找停頓的數字。都是估計值。時間是聲音的長度，不是時鐘。
QUIET = 500              # 音量（0 到 32767）比這個小，就是沒有說話
PAUSE_SECONDS = 0.7      # 說話以後安靜這麼久，這一段就結束
PART_SECONDS = 15.0      # 一直沒有停頓時，這麼久就結束一段
SHORTEST_PART = 0.1      # router 不收更短的一段，所以最後一段太短時補上安靜的聲音
LISTEN_SECONDS = 0.1     # 每次看這麼長的聲音有多大聲

# 等待的上限。估計值。
START_SECONDS = 15.0     # 從連線到 router 說可以開始
STOP_SECONDS = 8.0       # 按停止以後，等最後的文字
CLOSE_SECONDS = 1.0      # 關掉 router 的連線時，等它回答
CHECK_SECONDS = 0.1      # 多久看一次時間

STOPPED = "stopped", "即時字幕停止了。"
clock = time.monotonic   # 測試可以換掉它，所以不用真的等

TRANSCRIPT = "conversation.item.input_audio_transcription."
# websockets 會把金鑰、聲音和文字寫進記錄，所以給它一個什麼都不寫的。不用 getLogger 和 disabled，因為 uvicorn 啟動時會打開它。
SILENT_LOG = logging.Logger("vcstage.captions", logging.CRITICAL + 1)


async def captions(page: WebSocket, access: Access, mock: bool) -> None:
    """一次即時字幕，從網頁連上到結束。mock：模擬模式，不讀金鑰，也不連線。"""
    await page.accept()
    if mock:
        from .mock_captions import MockLine
        line = MockLine()
    else:
        line = RouterLine(access)
    one = Captions(page, line)
    try:
        try:
            code, message = await one.run()
        except AiError as error:
            code, message = error.code, error.message
        finally:
            await line.close()   # 先關掉，網頁知道結束時就可以再開始
        await one.tell_last_words()
        await one.tell(type="ended", code=code, message=message)
        await page.close()
    except (PageLeft, WebSocketDisconnect, RuntimeError):   # RuntimeError：已經斷了還要關
        pass   # 沒有人會收到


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


class Captions:
    """網頁和 router 中間的工作。讀網頁的人只收進來，不等 router，所以網頁離開或按停止時馬上知道。"""

    def __init__(self, page: WebSocket, line):
        self._page, self._line = page, line
        self._words = Words()
        self._told = ("", "")
        self._sound: asyncio.Queue[bytes | None] = asyncio.Queue()   # None：網頁按了停止
        self._begun = asyncio.Event()
        self._started = False
        self._stop_at: float | None = None
        self._commits = 0                    # 送了幾段。每一段都會有文字，或失敗
        self._all_sent = False               # 最後一段也送了
        self._all_said = asyncio.Event()     # 最後一段的文字也來了

    async def run(self) -> tuple[str, str]:
        """回傳結束的 code 和說明。失敗時丟 AiError，網頁離開時丟 PageLeft。"""
        return await first(self._read_page(), self._work(), self._watch_time())

    async def tell(self, **message) -> None:
        try:
            await self._page.send_json(message)
        except (WebSocketDisconnect, RuntimeError):
            raise PageLeft from None

    async def tell_last_words(self) -> None:
        """結束以後，草稿不會再改，所以全部都是定下來的文字。"""
        self._words.end()
        await self._tell_words()

    async def _tell_words(self) -> None:
        now = self._words.shown()
        if now != self._told:
            self._told = now
            await self.tell(type="words", text=now[0], draft=now[1])

    async def _read_page(self):
        while True:
            message = await self._page.receive()
            if message["type"] == "websocket.disconnect":
                raise PageLeft
            sound = message.get("bytes")
            if sound is not None:
                if not self._begun.is_set() or len(sound) % 2:
                    raise AiError("bad_request")
                if self._stop_at is None:
                    self._sound.put_nowait(sound)
                continue
            kind = json_object(message.get("text")).get("type")
            if kind == "start" and not self._begun.is_set():
                self._begun.set()
            elif kind == "stop" and self._begun.is_set():
                if self._stop_at is None:
                    self._stop_at = clock()
                    self._sound.put_nowait(None)
            else:
                raise AiError("bad_request")

    async def _watch_time(self) -> tuple[str, str]:
        while True:
            if self._stop_at is not None and (not self._started or clock() - self._stop_at >= STOP_SECONDS):
                return STOPPED
            await asyncio.sleep(CHECK_SECONDS)

    async def _work(self) -> tuple[str, str]:
        await self._begun.wait()
        await self._line.start(session())
        self._started = True
        await self.tell(type="started")
        return await first(self._read_router(), self._send_sound())

    async def _read_router(self) -> tuple[str, str]:
        try:
            async for event in self._line.events():
                self._words.take(event)
                await self._tell_words()
                self._look_if_all_said()
        except AiError:
            if self._stop_at is None:
                raise
        return STOPPED   # 使用者已經按了停止，所以斷線不是失敗

    async def _send_sound(self) -> tuple[str, str]:
        parts = Parts()
        size = 2 * round(RATE * LISTEN_SECONDS)
        try:
            while (sound := await self._sound.get()) is not None:
                for start in range(0, len(sound), size):
                    piece = sound[start:start + size]
                    await self._append(piece)
                    if parts.ends_with(piece):
                        await self._commit()
            if parts.length:
                missing = round(RATE * SHORTEST_PART) - parts.length
                if missing > 0:
                    await self._append(bytes(2 * missing))
                await self._commit()
        except ConnectionClosed:
            await asyncio.Event().wait()   # _read_router 知道原因，由它結束
        self._all_sent = True
        self._look_if_all_said()
        await self._all_said.wait()
        return STOPPED

    async def _append(self, sound: bytes) -> None:
        await self._line.send({"type": "input_audio_buffer.append", "audio": base64.b64encode(sound).decode()})

    async def _commit(self) -> None:
        self._commits += 1
        await self._line.send({"type": "input_audio_buffer.commit"})

    def _look_if_all_said(self) -> None:
        if self._all_sent and self._words.all_final(self._commits):
            self._all_said.set()


def session() -> dict:
    """router 會自己寫上模型的名稱，所以這裡沒有。"""
    return {"type": "transcription", "audio": {"input": {
        "format": {"type": "audio/pcm", "rate": RATE},
        "transcription": {"languages": list(LANGUAGES)},
        "turn_detection": None,   # gpt-live-transcribe 不會找停頓，所以每個模型都由 Parts 來找
    }}}


def json_object(text) -> dict:
    try:
        data = json.loads(text)
    except (ValueError, TypeError, RecursionError):
        return {}
    return data if isinstance(data, dict) else {}


class Parts:
    """找一段話在哪裡結束。長度用聲音的點算。"""

    def __init__(self):
        self._begin()

    def _begin(self) -> None:
        self.length = 0         # 這一段到現在有多長
        self._counted = 0       # 從開始說話算起。還沒說話時，從這一段的開頭算起
        self._quiet = 0         # 最後安靜了多久
        self._spoken = False

    def ends_with(self, sound: bytes) -> bool:
        """加上這個聲音。True：這一段在這裡結束，下一個聲音是新的一段。"""
        points = len(sound) // 2
        loud = volume(sound) >= QUIET
        if loud and not self._spoken:
            self._spoken, self._counted = True, 0
        self.length += points
        self._counted += points
        self._quiet = 0 if loud else self._quiet + points
        # 聲音很小的人也可能在說話，所以沒有聽到說話時，也會在固定時間結束一段
        if (self._spoken and self._quiet >= RATE * PAUSE_SECONDS) or self._counted >= RATE * PART_SECONDS:
            self._begin()
            return True
        return False


def volume(sound: bytes) -> float:
    points = array.array("h", sound)
    return (sum(point * point for point in points) / max(1, len(points))) ** 0.5


# 這些字的旁邊不加空格：中文、日文，和全形的標點
NO_SPACE = re.compile("[\u2e80-\uabff\uf900-\uffef\U00020000-\U0003ffff]")


class Words:
    """每一段的文字，照說話的順序。router 不保證哪一段先完成，所以用 item_id 排。"""

    def __init__(self):
        self._order: list[str] = []
        self._text: dict[str, str] = {}
        self._final: set[str] = set()

    def take(self, event: dict) -> None:
        kind, item = str(event.get("type")), event.get("item_id")
        if not isinstance(item, str):
            return
        if kind == "input_audio_buffer.committed":
            self._place(item, event.get("previous_item_id"))
        elif kind == TRANSCRIPT + "delta" and item not in self._final:
            self._place(item)
            self._text[item] += str(event.get("delta") or "")
        elif kind == TRANSCRIPT + "completed":
            self._place(item)
            self._text[item] = str(event.get("transcript") or "")
            self._final.add(item)
        elif kind == TRANSCRIPT + "failed":   # 不會再有文字，所以留下草稿
            self._place(item)
            self._final.add(item)

    def _place(self, item: str, previous=None) -> None:
        if isinstance(previous, str) and previous != item:
            self._place(previous)
            if item in self._order and self._order.index(item) < self._order.index(previous):
                self._order.remove(item)
            if item not in self._order:
                self._order.insert(self._order.index(previous) + 1, item)
        elif item not in self._order:
            self._order.append(item)
        self._text.setdefault(item, "")

    def end(self) -> None:
        self._final.update(self._order)

    def all_final(self, count: int) -> bool:
        return len(self._order) >= count and self._final.issuperset(self._order)

    def shown(self) -> tuple[str, str]:
        """(已經定下來的文字, 還可能改的文字)。前面的段落還沒完成時，後面的都還可能移動。兩個接起來就是全部。"""
        whole, settled, open_part = "", 0, False
        for item in self._order:
            text = self._text[item].strip()
            if whole and text and text[0].isalnum() and not NO_SPACE.match(whole[-1]) and not NO_SPACE.match(text[0]):
                whole += " "
            whole += text
            open_part = open_part or item not in self._final
            if not open_part:
                settled = len(whole)
        return whole[:settled], whole[settled:]


# --- router


class DirectConnect(connect):
    """不跟著轉址走，所以不把金鑰和聲音送到別的網址。"""

    def process_redirect(self, exc: Exception) -> Exception:
        return exc


class RouterLine:
    """和 router 的一次即時字幕。用完一定要 close()，還在連線時也可以。"""

    def __init__(self, access: Access):
        self._access = access
        self._connection: ClientConnection | None = None
        self._starting: asyncio.Task | None = None
        self._closed = False

    async def start(self, session: dict) -> None:
        """router 說可以開始才回來。金鑰的選法會讀檔案，所以在別的 thread，連線則在這個 event loop。"""
        loop = asyncio.get_running_loop()

        def with_this_key(key: str) -> None:
            secure = certificates() if ai.ROUTER.startswith("https:") else None
            asyncio.run_coroutine_threadsafe(self._start(key, AUTO, session, secure), loop).result()

        await asyncio.to_thread(self._access.with_key, with_this_key)

    async def _start(self, key: str, model: str, session: dict, secure: ssl.SSLContext | None) -> None:
        if self._closed:   # 讀金鑰的時候，網頁離開了
            raise PageLeft
        self._starting = asyncio.current_task()
        try:
            await asyncio.wait_for(self._open(key, model, session, secure), START_SECONDS)
        except (TimeoutError, asyncio.TimeoutError):   # Python 3.10 的兩個不一樣
            raise AiError("time_limit") from None
        except ConnectionClosed as closed:   # from None：原來的錯誤可能有送出的內容
            raise why_closed(closed) from None
        except (OSError, InvalidMessage):
            raise AiError("network") from None
        except WebSocketException:
            raise AiError("failed") from None

    async def _open(self, key: str, model: str, session: dict, secure: ssl.SSLContext | None) -> None:
        address = "ws" + ai.ROUTER.removeprefix("http") + f"/realtime?model={model}&intent=transcription"
        connection = self._connection = await DirectConnect(
            address, additional_headers={"Authorization": f"Bearer {key}"}, ssl=secure, logger=SILENT_LOG,
            compression=None, open_timeout=None, close_timeout=CLOSE_SECONDS)
        try:
            with suppress(ConnectionClosed):   # router 可能已經拒絕並關閉。原因還沒讀，在下面的 recv()
                await self.send({"type": "session.update", "session": session})
            while True:   # router 先接受連線，再檢查金鑰和模型，所以連上了還不是開始
                event = json_object(await connection.recv())
                if event.get("type") == "error":
                    raise refused(event)
                if event.get("type") == "session.updated":
                    return
        except BaseException:
            await connection.close()
            raise

    async def send(self, event: dict) -> None:
        await self._connection.send(json.dumps(event))

    async def events(self) -> AsyncIterator[dict]:
        """router 送來的事件。連線結束時丟 AiError。一個 error 事件不一定會結束，所以只記住它。"""
        problem = None
        try:
            async for message in self._connection:
                event = json_object(message)
                if event.get("type") == "error":
                    problem = refused(event)
                else:
                    yield event
            raise problem or AiError("network")
        except ConnectionClosed as closed:
            raise problem or why_closed(closed) from None

    async def close(self) -> None:
        self._closed = True
        if self._starting is not None:
            self._starting.cancel()   # 已經做完時沒有作用
            await asyncio.wait([self._starting])
        if self._connection is not None:
            await self._connection.close()


def why_closed(closed: ConnectionClosed) -> AiError:
    """router 關閉時，原因就是它的 code。沒有原因時是斷線。"""
    code = closed.rcvd.reason if closed.rcvd else ""
    return refused({"error": {"code": code}}) if code else AiError("network")


def refused(event: dict) -> AiError:
    """router 的 error 事件。它的原文不給網頁看。invalid_api_key 也可能是課堂還沒開始，所以這裡不說金鑰不對，
    Access 也就不會把連結的金鑰記成過期。"""
    error = event.get("error")
    code = error.get("code") if isinstance(error, dict) else None
    return AiError(ai.ROUTER_CODES.get(str(code), "failed"))


def certificates() -> ssl.SSLContext:
    """這台電腦相信的憑證，加上 requests 用的，所以和其他功能一樣連得到 router。"""
    context = ssl.create_default_context()
    context.load_verify_locations(requests.certs.where())
    return context
