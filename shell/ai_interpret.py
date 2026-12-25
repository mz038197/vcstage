"""即時口譯：網頁一邊送聲音，一邊拿到另一種語言的聲音和文字（VC-600）。和 router、網頁的連線在 ai_live.py，
錯誤的說明在 ai.py，金鑰的選法在 ai_access.py。

網頁和 VCStage 之間是一條 WebSocket，VCStage 和 router 之間是另一條。網頁拿不到金鑰。
聲音和文字只在記憶體，不存檔，也不寫進記錄。

網頁送來：{"type": "start"}，然後是聲音，最後是 {"type": "stop"}。沒有人說話時也要一直送聲音，不然 AI 服務會把前後接在一起。
網頁收到：{"type": "started"}、譯文的聲音、{"type": "words", "text", "original"}，最後一定是 {"type": "ended", "code", "message"}。
聲音都是 PCM16、24 kHz、單聲道。text 是到現在為止的全部譯文。沒有 started 就 ended，是還沒開始就失敗。

時間的上限由 router 計時，所以這裡沒有。
"""

from __future__ import annotations

import asyncio
import base64
import time

from starlette.websockets import WebSocket
from websockets.exceptions import ConnectionClosed

from .ai import AiError
from .ai_access import Access, FirstOf
from .ai_live import CHECK_SECONDS, Entry, Live, RouterLine, answers_to, first

LANGUAGE = "en"   # 目標語言

# 等待的上限。估計值。
START_SECONDS = 15.0     # 從按開始到 router 說可以開始，也包括換金鑰和換模型
STOP_SECONDS = 8.0       # 按停止以後，等最後的聲音和文字。router 自己結束時，最多等 AI 服務 5 秒

STOPPED = "stopped", "即時口譯停止了。"
clock = time.monotonic   # 測試可以換掉它，所以不用真的等


async def interpret(page: WebSocket, access: Access, mock: bool) -> None:
    """一次即時口譯，從網頁連上到結束。mock：模擬模式，不讀金鑰，也不連線。"""
    if mock:
        from .mock_interpret import MockLine
        line = MockLine()
    else:
        line = RouterLine(access, ENTRY, START_SECONDS, clock)
    await Interpretation(page, line, clock).hold()


class Interpretation(Live):
    """給網頁的東西先排隊，所以網頁收得慢時，仍然一直收 router 的事件：超過 8 MB 沒有收，router 會結束口譯。"""

    def __init__(self, page: WebSocket, line, clock):
        super().__init__(page, line, clock)
        self._begun = asyncio.Event()        # 網頁說了開始
        self._sound: asyncio.Queue[bytes | None] = asyncio.Queue()   # None：網頁按了停止
        self._stop_at: float | None = None
        self._started = False
        self._text = ""
        self._for_page: asyncio.Queue[bytes | dict | None] = asyncio.Queue()   # 聲音或訊息。None：沒有了
        self._telling: asyncio.Task | None = None

    async def hold(self) -> None:
        self._telling = asyncio.create_task(self._tell_page())
        try:
            await super().hold()
        finally:
            self._telling.cancel()
            await asyncio.gather(self._telling, return_exceptions=True)

    async def run(self) -> tuple[str, str]:
        return await first(self._read_page(), self._work(), self._watch_stop())

    async def _tell_page(self) -> None:
        while (one := await self._for_page.get()) is not None:
            if isinstance(one, bytes):
                await self.tell_sound(one)
            else:
                await self.tell(**one)

    async def tell_the_rest(self) -> None:
        self._for_page.put_nowait(None)
        await self._telling

    async def _read_page(self):
        async for told in self.from_page():
            is_sound = isinstance(told, bytes)
            kind = None if is_sound else told.get("type")
            if self._begun.is_set() == (kind == "start"):   # 第一個一定是 start，而且只有一個
                raise AiError("bad_request")
            if kind == "start":
                self._begun.set()
            elif is_sound:
                if self._stop_at is None:
                    self._sound.put_nowait(told)
            elif kind == "stop":
                if self._stop_at is None:
                    self._stop_at = clock()
                    self._sound.put_nowait(None)
            else:
                raise AiError("bad_request")

    async def _watch_stop(self) -> tuple[str, str]:
        while True:
            if self._stop_at is not None and (not self._started or clock() - self._stop_at >= STOP_SECONDS):
                return STOPPED
            await asyncio.sleep(CHECK_SECONDS)

    async def _work(self) -> tuple[str, str]:
        await self._begun.wait()
        await self._microphone.take()
        await self._line.start(session(LANGUAGE))
        self._started = True
        self._for_page.put_nowait({"type": "started"})
        return await first(self._read_router(), self._send_sound())

    async def _read_router(self) -> tuple[str, str]:
        try:
            async for event in self._line.events():
                kind, delta = event.get("type"), str(event.get("delta") or "")
                if kind == "session.closed":   # 只有按了停止以後才會來，後面不會再有東西
                    break
                if kind == "session.output_audio.delta" and delta:
                    self._for_page.put_nowait(base64.b64decode(delta))
                elif kind == "session.output_transcript.delta" and delta:
                    self._text += delta
                    self._for_page.put_nowait({"type": "words", "text": self._text, "original": ""})
        except AiError:
            if self._stop_at is None:
                raise
        return STOPPED   # 使用者已經按了停止，所以斷線不是失敗

    async def _send_sound(self) -> tuple[str, str]:
        try:
            while (sound := await self._sound.get()) is not None:
                await self._line.send({"type": "session.input_audio_buffer.append", "audio": base64.b64encode(sound).decode()})
            await self._line.send({"type": "session.close"})   # 自己先關連線，就拿不到最後一段
        except ConnectionClosed:
            pass
        await asyncio.Event().wait()   # _read_router 知道什麼時候結束，和原因


def session(language: str) -> dict:
    """router 的 null 是關掉原文。任何物件，也包括空的，都會打開它，而且要多付錢。"""
    return {"audio": {"input": {"transcription": None}, "output": {"language": language}}}


# --- router


def settings_of(session) -> tuple:
    """(目標語言, 原文是不是開的)：session() 寫的，或 router 回答的。"""
    def value(*names):
        found = session
        for name in ("audio", *names):
            found = found.get(name) if isinstance(found, dict) else None
        return found

    return value("output", "language"), value("input", "transcription") is not None


ENTRY = Entry(
    path="/realtime/translations",
    models="/realtime/translations/models",
    only=FirstOf("openai"),   # router 只能用 OpenAI 的模型做即時口譯
    begins=answers_to(settings_of),   # router 自己的設定和我們的一樣（英文、沒有原文），所以它的回答也算
)
