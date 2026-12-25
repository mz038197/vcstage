"""即時口譯：網頁一邊送聲音，一邊拿到另一種語言的聲音和文字（VC-600）。和 router、網頁的連線在 ai_live.py，
錯誤的說明在 ai.py，金鑰的選法在 ai_access.py。

網頁和 VCStage 之間是一條 WebSocket，VCStage 和 router 之間是另一條。網頁拿不到金鑰。
聲音和文字只在記憶體，不存檔，也不寫進記錄。

網頁送來：{"type": "start"}，可以加上 to、sound 和 original，然後是聲音，最後是 {"type": "stop"}。
沒有人說話時也要一直送聲音，不然 AI 服務會把前後接在一起。
網頁收到：{"type": "started"}、譯文的聲音、{"type": "words", "text", "original"}，最後一定是 {"type": "ended", "code", "message"}。
聲音都是 PCM16、24 kHz、單聲道。sound 是 false 時，網頁不會收到聲音。text 和 original 是到現在為止的全部譯文和原文，
沒有打開原文時 original 是空的。沒有 started 就 ended，是還沒開始就失敗。
結束的 code：stopped、time_limit_reached、no_words、class_ended、replaced，或失敗的 code（共用的在 ai.ERRORS，另外有 unknown_language）。
15 分鐘、3 分鐘沒有新的譯文和下課都由 router 判斷，這裡不計時。
"""

from __future__ import annotations

import asyncio
import base64
import time

from starlette.websockets import WebSocket
from websockets.exceptions import ConnectionClosed

from . import ai, taiwan
from .ai import AiError
from .ai_access import Access, FirstOf
from .ai_live import CHECK_SECONDS, Entry, KeyRefused, Live, RouterLine, answers_to, first

# 能翻成的語言，第一個是預設。代碼原樣送給 router。來自 AI 服務的文件（VC-600）
LANGUAGES = {"en": "英文", "ja": "日文", "ko": "韓文", "zh": "中文", "es": "西班牙文", "fr": "法文", "de": "德文", "pt": "葡萄牙文",
             "it": "義大利文", "ru": "俄文", "hi": "印地文", "id": "印尼文", "vi": "越南文"}
CHINESE = "zh"
SAME_LANGUAGE = {"zh-tw": CHINESE}   # AI 服務只認得 zh

# 等待的上限。估計值。
START_SECONDS = 15.0     # 從按開始到 router 說可以開始，也包括換金鑰和換模型
STOP_SECONDS = 8.0       # 按停止以後，等最後的聲音和文字。router 自己結束時，最多等 AI 服務 5 秒

AGAIN = "再按一次就可以重新開始。"
STOPPED = "stopped", "即時口譯停止了。"
# 開始以後才失敗時的說明。沒有寫的 code 用 ai.ERRORS 的
BROKEN = {
    "network": f"和 AI 服務的連線斷了，所以即時口譯停止了。請檢查網路，{AGAIN}",
    "failed": f"AI 服務出了問題，所以即時口譯停止了。{AGAIN}還是不行就問老師。",
    "too_many": "現在很多人在用，所以即時口譯停止了。請過一下再試。",
    "not_open": "現在沒有開放可以口譯的模型，所以即時口譯停止了。請問老師。",
    # 用哪一把金鑰和怎麼換，要看 agent 來源。再按一次時，Access 會換一把，或說明怎麼換
    "key_rejected": "課堂金鑰不能用了，所以即時口譯停止了。請再按一次，畫面會告訴你怎麼換金鑰；有另一把可以用時，會直接開始。",
}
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
        super().__init__(page, line, clock, ai.CALLING)
        self._begun = asyncio.Event()        # 網頁說了開始
        self._sound: asyncio.Queue[bytes | None] = asyncio.Queue()   # None：網頁按了停止
        self._stop_at: float | None = None
        self._started = False
        self._session: dict = {}             # 網頁說開始以後才有
        self._has_sound, self._has_original, self._to_taiwan = True, False, False
        self._heard = self._text = self._original = ""   # _heard：轉成台灣繁體以前的譯文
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
                self._has_sound, self._has_original = read_sound(told.get("sound")), read_original(told.get("original"))
                language = read_language(told.get("to"))
                self._to_taiwan = language == CHINESE
                self._session = session(language, self._has_original)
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
        if self._to_taiwan:
            await asyncio.to_thread(taiwan.load)   # 第一次要讀檔案，所以不在 event loop
        await self._line.start(self._session)
        self._started = True
        self._for_page.put_nowait({"type": "started"})
        return await first(self._read_router(), self._send_sound())

    async def _read_router(self) -> tuple[str, str]:
        try:
            async for event in self._line.events():
                kind, delta = event.get("type"), str(event.get("delta") or "")
                if kind == "session.closed":   # 只有按了停止以後才會來，後面不會再有東西
                    break
                if kind == "session.output_audio.delta" and delta and self._has_sound:
                    self._for_page.put_nowait(base64.b64decode(delta))
                elif kind == "session.output_transcript.delta" and delta:
                    self._heard += delta   # 每次都轉全部，因為一個詞可以分成兩段來
                    self._text = taiwan.traditional(self._heard) if self._to_taiwan else self._heard
                    self._tell_words()
                elif kind == "session.input_transcript.delta" and delta and self._has_original:
                    self._original += delta
                    self._tell_words()
        except AiError as error:
            if self._stop_at is None:
                code = "key_rejected" if isinstance(error, KeyRefused) else error.code   # 已經開始了，所以不是課堂還沒開始
                raise AiError(code, BROKEN.get(code, error.message)) from None
        return STOPPED   # 使用者已經按了停止，所以斷線不是失敗

    def _tell_words(self) -> None:
        self._for_page.put_nowait({"type": "words", "text": self._text, "original": self._original})

    async def _send_sound(self) -> tuple[str, str]:
        try:
            while (sound := await self._sound.get()) is not None:
                await self._line.send({"type": "session.input_audio_buffer.append", "audio": base64.b64encode(sound).decode()})
            await self._line.send({"type": "session.close"})   # 自己先關連線，就拿不到最後一段
        except ConnectionClosed:
            pass
        await asyncio.Event().wait()   # _read_router 知道什麼時候結束，和原因


def read_language(to) -> str:
    """網頁送來的 to：目標語言的代碼。"""
    if to is None:
        return next(iter(LANGUAGES))
    language = SAME_LANGUAGE.get(to, to) if isinstance(to, str) else None
    if language not in LANGUAGES:
        can = "、".join(f"{code}（{name}）" for code, name in LANGUAGES.items())
        raise AiError("unknown_language", f"不能翻成「{str(to)[:40]}」這個語言。to 可以寫：{can}。")
    return language


def read_sound(sound) -> bool:
    if sound is None:
        return True
    if not isinstance(sound, bool):
        raise AiError("bad_request", "sound 只能是 true（播出翻譯的聲音）或 false（只有文字）。")
    return sound


def read_original(original) -> bool:
    if original is None:
        return False
    if not isinstance(original, bool):
        raise AiError("bad_request", "original 只能是 true（也顯示原文）或 false（只有譯文）。")
    return original


def session(language: str, original: bool) -> dict:
    """router 的 null 是關掉原文。任何物件，也包括空的，都會打開它，而且要多付錢。模型的名稱由 router 自己寫上。"""
    return {"audio": {"input": {"transcription": {} if original else None}, "output": {"language": language}}}


# --- router

TIME_LIMIT = "time_limit_reached", f"即時口譯一次最多 15 分鐘，時間到了，所以即時口譯停止了。{AGAIN}"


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
    begins=answers_to(settings_of),   # router 自己先設定英文、沒有原文。我們的也是這樣時，那個回答也算
    # 來源是 vans_coding_router 的 src/domain/realtime_translation_end.py 和 errors.py。其他的都是 failed，
    # 例如 realtime_translation_too_slow、realtime_translation_check_failed 和 realtime_translation_user_required
    router_codes={
        "realtime_translation_idle": (
            "no_words", f"連續 3 分鐘沒有新的譯文，所以即時口譯停止了。說的就是目標語言時，可能沒有譯文。{AGAIN}"),
        "realtime_translation_time_limit": TIME_LIMIT,
        "realtime_translation_sound_limit": TIME_LIMIT,
        "realtime_translation_class_ended": ("class_ended", "下課了，所以即時口譯停止了。下次上課時可以再用。"),
        "realtime_translation_replaced": (
            "replaced", f"你在別的地方開始了新的即時口譯，所以這裡的即時口譯停止了。{AGAIN}但是另一個會停止。"),
        "realtime_translation_disabled": "not_open",
        "realtime_translation_not_supported": "not_open",   # 開放的都不是 OpenAI 的模型
        "realtime_translation_model_removed": "not_open",
        # router 只在口譯進行中檢查到金鑰失效時送它。課堂沒有在進行時是 class_ended，所以可以把金鑰當成不能用
        "realtime_translation_key_invalid": "key_rejected",
    },
)
