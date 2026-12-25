"""即時字幕：網頁一邊送聲音，一邊拿到文字（docs/adr/0015）。共用的部分在 ai.py，金鑰的選法在 ai_access.py。

網頁和 VCStage 之間是一條 WebSocket，VCStage 和 router 之間是另一條。網頁只拿到文字，拿不到金鑰。
聲音和文字只在記憶體，不存檔，也不寫進記錄。

網頁送來：{"type": "start"}，可以加上 languages 和 keywords，然後是聲音（PCM16、24 kHz、單聲道），最後是 {"type": "stop"}。
網頁收到：{"type": "started"}、{"type": "words", "text", "draft"}，最後一定是 {"type": "ended", "code", "message"}。
結束的 code：stopped、time_limit_reached、no_words，或失敗的 code（共用的在 ai.ERRORS，另外有 wrong_languages 和 wrong_keywords）。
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

from . import ai, taiwan
from .ai import AiError, ModelNotAllowed
from .ai_access import Access, FirstOf, with_model
from .page_question import PageLeft

RATE = 24000             # 每秒幾個聲音的點。每一點 2 個 byte
LANGUAGES = ("zh-tw", "en")   # 網頁沒有寫時

# 網頁可以給的語言和難聽懂的字。格式來自 https://developers.openai.com/api/docs/guides/realtime-transcription（2026-12-26）：
# 語言是 ISO 639-1 或 639-3 的代碼，只有 zh 可以加地區。關鍵字不可以有 < 和 >，也不可以換行。
# 文件沒有寫數量和長度的上限，所以下面三個數字是估計值。AI 服務不認識的代碼由它自己拒絕。
LANGUAGE = re.compile(r"[a-z]{2,3}|zh-[a-z]{2}")
NOT_IN_KEYWORD = "<>\r\n"
MOST_LANGUAGES = 10
MOST_KEYWORDS = 100
LONGEST_KEYWORD = 50     # 字
# 有這些語言時，字不轉成台灣繁體，因為日文和其他中文的字會被改壞。zh 和 zh-（地區）在 is_for_taiwan 裡
OTHER_CHINESE_CHARACTERS = {"ja", "jpn", "chi", "zho", "cmn", "yue", "wuu", "nan", "hak", "gan", "hsn", "lzh",
                            "cdo", "cjy", "cpx", "csp", "czh", "czo", "mnp"}

# 自動停的時間，從 router 開始聽算起。網頁不能改（docs/adr/0015）
LIMIT_SECONDS = 15 * 60
NO_WORDS_SECONDS = 3 * 60   # 從最後一次有新的字算起

# 找停頓的數字。都是估計值。時間是聲音的長度，不是時鐘。
QUIET = 500              # 音量（0 到 32767）比這個小，就是沒有說話
PAUSE_SECONDS = 0.7      # 說話以後安靜這麼久，這一段就結束
PART_SECONDS = 15.0      # 一直沒有停頓時，這麼久就結束一段
SHORTEST_PART = 0.1      # router 不收更短的一段，所以最後一段太短時補上安靜的聲音
LISTEN_SECONDS = 0.1     # 每次看這麼長的聲音有多大聲

# 等待的上限。估計值。
START_SECONDS = 15.0     # 從按開始到 router 說可以開始，也包括換金鑰和換模型
STOP_SECONDS = 8.0       # 按停止以後，等最後的文字
CLOSE_SECONDS = 0.5      # 關掉 router 的連線時，等它回答。要比 VCStage 關閉時等的 1 秒短
FREE_SECONDS = 1.0       # 麥克風有人用時，等這麼久才說 busy，因為前一個可能正在結束
CHECK_SECONDS = 0.1      # 多久看一次時間

# 一次最多送這麼長的聲音給 router。網頁送得比說話快時，時鐘擋不住費用。
# 開始以前等著的聲音也算進去，所以正常的網頁一定先到 LIMIT_SECONDS。
MOST_SOUND_SECONDS = LIMIT_SECONDS + START_SECONDS

AGAIN = "再按一次就可以重新開始。"
STOPPED = "stopped", "即時字幕停止了。"
TIME_LIMIT = "time_limit_reached", f"即時字幕一次最多 {LIMIT_SECONDS // 60} 分鐘，時間到了，所以停止了。{AGAIN}"
NO_WORDS = "no_words", f"連續 {NO_WORDS_SECONDS // 60} 分鐘沒有新的字，所以即時字幕停止了。{AGAIN}"
# 開始以後才失敗時的說明。其他的 code 用 ai.ERRORS 的
BROKEN = {
    "network": f"和 AI 服務的連線斷了，所以即時字幕停止了。請檢查網路，{AGAIN}",
    "failed": f"AI 服務出了問題，所以即時字幕停止了。{AGAIN}還是不行就問老師。",
}
clock = time.monotonic   # 測試可以換掉它，所以不用真的等

MODELS = "/realtime/transcription/models"   # 即時字幕的模型清單
ONLY = FirstOf("openai")                     # router 只能用 OpenAI 的模型做即時字幕
# router 拒絕即時字幕時的 code，加在 ai.ROUTER_CODES 後面。來源是 vans_coding_router 的 api_router.py（_REALTIME_CLOSES）。
# 其他的都是 failed，例如 invalid_model_id、upstream_unavailable、upstream_error 和 realtime_proxy_error。
ROUTER_CODES = {
    **ai.ROUTER_CODES,
    "realtime_transcription_disabled": "not_open",
    "realtime_transcription_not_supported": "not_open",   # 開放的都不是 OpenAI 的模型
    "speech_transcription_not_supported": "not_open",
}
# 記住的模型現在不能用。第二個是老師把它從即時字幕移到語音對話
OTHER_MODEL = ("model_not_allowed", "voice_conversation_no_captions")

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
        finally:   # 先關掉，網頁知道結束時就可以再開始
            try:
                await line.close()
            finally:
                one.free_microphone()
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
        self._to_taiwan = False
        self._told = ("", "")
        self._heard = ""                     # 轉成台灣繁體以前的字
        self._sound: asyncio.Queue[bytes | None] = asyncio.Queue()   # None：網頁按了停止
        self._begun = asyncio.Event()
        self._session: dict = {}             # 網頁說開始以後才有
        self._keywords: list[str] = []
        self._has_microphone = False
        self._started_at: float | None = None
        self._new_words_at = 0.0
        self._stop_at: float | None = None
        self._sent = 0                       # 送了多長的聲音，用點算
        self._commits = 0                    # 送了幾段。每一段都會有文字，或失敗
        self._all_sent = False               # 最後一段也送了
        self._all_said = asyncio.Event()     # 最後一段的文字也來了

    async def run(self) -> tuple[str, str]:
        """回傳結束的 code 和說明。失敗時丟 AiError，網頁離開時丟 PageLeft。"""
        return await first(self._read_page(), self._work(), self._watch_time())

    def free_microphone(self) -> None:
        if self._has_microphone:
            self._has_microphone = False
            ai.MICROPHONE.release()

    async def _take_microphone(self) -> None:
        ends = clock() + FREE_SECONDS
        while not ai.MICROPHONE.acquire(blocking=False):
            if clock() >= ends:
                raise AiError("busy")
            await asyncio.sleep(CHECK_SECONDS)
        self._has_microphone = True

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
        heard = "".join(now)
        if heard != self._heard:             # 草稿只是定下來，或轉換改了前面的字時，沒有新的字
            self._heard, self._new_words_at = heard, clock()
        if self._to_taiwan:
            now = in_taiwan(*now, self._keywords)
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
            told = json_object(message.get("text"))
            kind = told.get("type")
            if kind == "start" and not self._begun.is_set():
                languages, self._keywords = read_languages(told.get("languages")), read_keywords(told.get("keywords"))
                self._to_taiwan = is_for_taiwan(languages)
                self._session = session(languages, self._keywords)
                self._begun.set()
            elif kind == "stop" and self._begun.is_set():
                if self._stop_at is None:
                    self._stop_at = clock()
                    self._sound.put_nowait(None)
            else:
                raise AiError("bad_request")

    async def _watch_time(self) -> tuple[str, str]:
        """和其他的工作分開，所以 router 或網頁很慢時，也會準時結束。"""
        while True:
            now, stopping = clock(), self._stop_at is not None
            if stopping and (self._started_at is None or now - self._stop_at >= STOP_SECONDS):
                return STOPPED
            if self._started_at is not None:
                if now - self._started_at >= LIMIT_SECONDS:
                    return STOPPED if stopping else TIME_LIMIT
                if now - self._new_words_at >= NO_WORDS_SECONDS and not stopping:
                    return NO_WORDS
            await asyncio.sleep(CHECK_SECONDS)

    async def _work(self) -> tuple[str, str]:
        await self._begun.wait()
        await self._take_microphone()
        if self._to_taiwan:
            await asyncio.to_thread(taiwan.load)   # 第一次要讀檔案，所以不在 event loop
        await self._line.start(self._session)
        self._started_at = self._new_words_at = clock()
        await self.tell(type="started")
        return await first(self._read_router(), self._send_sound())

    async def _read_router(self) -> tuple[str, str]:
        try:
            async for event in self._line.events():
                self._words.take(event)
                await self._tell_words()
                self._look_if_all_said()
        except AiError as error:
            if self._stop_at is None:
                raise AiError(error.code, BROKEN.get(error.code)) from None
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
        self._sent += len(sound) // 2
        if self._sent > RATE * MOST_SOUND_SECONDS:
            raise AiError(*TIME_LIMIT)
        await self._line.send({"type": "input_audio_buffer.append", "audio": base64.b64encode(sound).decode()})

    async def _commit(self) -> None:
        self._commits += 1
        await self._line.send({"type": "input_audio_buffer.commit"})

    def _look_if_all_said(self) -> None:
        if self._all_sent and self._words.all_final(self._commits):
            self._all_said.set()


def read_languages(languages) -> list[str]:
    """網頁送來的語言。沒有寫時用 LANGUAGES。"""
    if languages is None:
        return list(LANGUAGES)
    check_list(languages, "wrong_languages", "語言", '["zh-tw", "en"]', MOST_LANGUAGES)
    if not languages:
        raise AiError("wrong_languages", "語言至少要有 1 個。不寫 languages 時，聽中文和英文。")
    if not all(LANGUAGE.fullmatch(language) for language in languages):
        raise AiError("wrong_languages", "語言要寫代碼，而且全部小寫，例如 zh-tw（台灣中文）、en（英文）、ja（日文）。只有中文可以加地區。")
    return languages


def read_keywords(keywords) -> list[str]:
    """網頁送來的人名、地名和其他難聽懂的字。"""
    if keywords is None:
        return []
    check_list(keywords, "wrong_keywords", "關鍵字", '["九份", "芋圓"]', MOST_KEYWORDS)
    if not all(word.strip() for word in keywords):
        raise AiError("wrong_keywords", "關鍵字不可以是空白。")
    if any(sign in word for word in keywords for sign in NOT_IN_KEYWORD):
        raise AiError("wrong_keywords", "關鍵字不可以有 < 或 >，也不可以換行。")
    if any(len(word) > LONGEST_KEYWORD for word in keywords):
        raise AiError("wrong_keywords", f"關鍵字太長了，每一個最多 {LONGEST_KEYWORD} 字。")
    return keywords


def is_for_taiwan(languages: list[str]) -> bool:
    """字要不要轉成台灣繁體：有台灣中文，而且沒有日文或其他中文。"""
    return "zh-tw" in languages and not any(
        language in OTHER_CHINESE_CHARACTERS or language.startswith("zh") and language != "zh-tw" for language in languages)


def in_taiwan(text: str, draft: str, keywords: list[str]) -> tuple[str, str]:
    """兩個一起轉，因為一個詞可以跨過中間，分開轉會錯。"""
    settled, whole = taiwan.traditional(text, keywords), taiwan.traditional(text + draft, keywords)
    if whole.startswith(settled):
        return settled, whole[len(settled):]
    return settled, taiwan.traditional(draft, keywords)   # 後面的字改變了前面的。草稿定下來時，會再一起轉


def check_list(values, code: str, word: str, example: str, most: int) -> None:
    if not isinstance(values, list) or not all(isinstance(value, str) for value in values):
        raise AiError(code, f"{word}要寫成文字的清單，例如 {example}。")
    if len(values) > most:
        raise AiError(code, f"{word}太多了，最多 {most} 個。")


def session(languages: list[str], keywords: list[str]) -> dict:
    """router 會自己寫上模型的名稱，所以這裡沒有。"""
    return {"type": "transcription", "audio": {"input": {
        "format": {"type": "audio/pcm", "rate": RATE},
        "transcription": {"languages": languages, **({"keywords": keywords} if keywords else {})},
        "turn_detection": None,   # gpt-live-transcribe 不會找停頓，所以每個模型都由 Parts 來找
    }}}


def languages_of(session) -> list | None:
    """session() 寫的語言，或 router 回答的設定裡的。沒有時是 None。"""
    for name in ("audio", "input", "transcription", "languages"):
        session = session.get(name) if isinstance(session, dict) else None
    return session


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
        self._call: ai.RouterCall | None = None
        self._closed = False

    async def start(self, session: dict) -> None:
        """router 說可以開始才回來。金鑰和模型的選法會讀檔案，也會用 HTTP 問 router，所以在別的 thread，連線則在這個
        event loop。只有 router 在開始以前拒絕金鑰或模型時，才換一個再連線。"""
        loop = asyncio.get_running_loop()
        ends = clock() + START_SECONDS

        def choose_and_start(send) -> None:
            secure = certificates() if ai.ROUTER.startswith("https:") else None

            def with_this_key(key: str) -> None:
                try:
                    with_model(send, key, MODELS, ONLY, lambda model: asyncio.run_coroutine_threadsafe(
                        self._start(key, model, session, secure), loop).result())
                except KeyRefused:
                    send("GET", key, MODELS)   # WebSocket 不說為什麼，HTTP 會：金鑰不對，或課堂還沒開始
                    raise

            self._access.with_key(with_this_key)

        call = self._call = ai.RouterCall(choose_and_start)
        while not await asyncio.to_thread(call.finished.wait, CHECK_SECONDS):
            if clock() >= ends:
                raise AiError("time_limit")
        call.result()

    async def _start(self, key: str, model: str, session: dict, secure: ssl.SSLContext | None) -> None:
        if self._closed:   # 讀金鑰的時候，網頁離開了
            raise PageLeft
        self._starting = asyncio.current_task()
        try:
            await self._open(key, model, session, secure)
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
            accepted = 0
            while True:   # router 先接受連線，再檢查金鑰和模型，所以連上了還不是開始
                event = json_object(await connection.recv())
                if event.get("type") == "error":
                    raise refused(event)
                if event.get("type") == "session.updated":
                    # router 會先送自己的設定（只有模型的名稱），也會轉來它的回答，所以第一個通常不是我們的。
                    # 不只看語言，因為 AI 服務可能用別的寫法回答。
                    accepted += 1
                    if accepted == 2 or languages_of(event.get("session")) == languages_of(session):
                        return
        except BaseException:
            await shut(connection)
            raise

    async def send(self, event: dict) -> None:
        await self._connection.send(json.dumps(event))

    async def events(self) -> AsyncIterator[dict]:
        """router 送來的事件。連線結束時丟 AiError。router 結束時先送 error，再關閉。
        沒有關閉的 error 是 AI 服務的，字幕還會繼續，所以只在它是最後一個事件時才算。"""
        problem = None
        try:
            async for message in self._connection:
                event = json_object(message)
                if event.get("type") == "error":
                    problem = refused(event)
                else:
                    problem = None
                    yield event
            raise problem or AiError("network")
        except ConnectionClosed as closed:
            raise problem or why_closed(closed) from None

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


class KeyRefused(AiError):
    """router 的 invalid_api_key：金鑰不對、過期，或課堂還沒開始。還不知道是哪一種，所以 code 不是 key_rejected，
    Access 也就不會把連結的金鑰記成過期。"""

    def __init__(self):
        super().__init__("failed")


def why_closed(closed: ConnectionClosed) -> AiError:
    """router 關閉時，原因就是它的 code。沒有原因時是斷線。"""
    code = closed.rcvd.reason if closed.rcvd else ""
    return refused({"error": {"code": code}}) if code else AiError("network")


def refused(event: dict) -> AiError:
    """router 的 error 事件。它的原文不給網頁看。"""
    error = event.get("error")
    code = str(error.get("code")) if isinstance(error, dict) else ""
    if code == "invalid_api_key":
        return KeyRefused()
    if code in OTHER_MODEL:
        return ModelNotAllowed()
    return AiError(ROUTER_CODES.get(code, "failed"))


def certificates() -> ssl.SSLContext:
    """這台電腦相信的憑證，加上 requests 用的，所以和其他功能一樣連得到 router。"""
    context = ssl.create_default_context()
    context.load_verify_locations(requests.certs.where())
    return context
