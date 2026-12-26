"""即時通話：使用者在網頁上和 AI 用聲音對話（docs/adr/0016）。和 router 的連線、網頁那一邊的順序在 ai_live.py，
工具在 ai_call_tools.py，錯誤的說明在 ai.py，金鑰的選法在 ai_access.py。

網頁和 VCStage 之間是一條 WebSocket，VCStage 和 router 之間是另一條。網頁的訊息不會原樣轉給 router。
聲音只在記憶體，不存檔，也不寫進記錄。兩個方向的聲音都是 PCM16、24 kHz、單聲道，用二進位的訊息送。

網頁送來：
  {"type": "start", "instructions"}，可以加上 greeting、words、languages、voice 和 tools，然後是麥克風的聲音
  {"type": "heard", "item", "ms"}：回答 interrupted。AI 的這一句只播到 ms 毫秒。沒有在播時不送
  {"type": "tool_result", "id", "ok"}：回答 run_tool。ok 是 true 時可以有 result，是給 AI 的文字。
    ok 是 false 時有 message，是失敗的原因。沒有要求過的、第二次的和太晚的結果不算，通話會繼續
  {"type": "stop"}：掛斷
網頁收到：
  {"type": "started"}：接通了
  {"type": "speaking", "item"}：後面的聲音是 AI 的這一句
  {"type": "interrupted"}：使用者開始說話，馬上丟掉還沒播的聲音
  {"type": "words", "turns"}：雙方到現在的全部文字，照對話的順序。每一句是 {"who": "user" 或 "ai", "text", "done"}。
    done 是 true 時，這一句不會再有新的字。words 是 false 時不送。languages 有台灣中文，而且沒有日文或其他中文時，
    字會轉成台灣繁體（taiwan.py）。不寫 languages 時也會轉。工具的值和結果不轉
  {"type": "tool", "name", "title", "state"}：AI 用工具。state 是 started、done 或 failed。failed 時還有 message，是完整的原因
  {"type": "run_tool", "id", "name", "values"}：請網頁執行它自己的功能，再用同一個 id 送 tool_result
  {"type": "ended", "code", "message"}：最後一定是這個
結束的 code：stopped、time_limit_reached、no_activity、class_ended、replaced，或失敗的 code。15 分鐘、3 分鐘沒動靜和下課
都由 router 判斷，這裡不計時。沒有 started 就 ended，是還沒接通就失敗。
"""

from __future__ import annotations

import asyncio
import base64
import time
from collections import defaultdict
from functools import lru_cache
from pathlib import Path

from starlette.websockets import WebSocket
from websockets.exceptions import ConnectionClosed

from . import ai, taiwan
from .ai import AiError
from .ai_access import Access, FirstOf
from .ai_call_tools import CallTool, PageRuns, ToolCalls, read_tools
from .ai_captions import is_for_taiwan, read_languages
from .ai_live import RATE, TRANSCRIPT, Entry, InOrder, Live, RouterLine, answers_to, first, sound_event

# AI 說什麼語言。只寫在這裡。VCStage 不讀懂學生寫的 instructions，由 AI 照這個規則判斷。
# 學生指定的語言寫在平常的語言前面：先寫「平常用台灣中文」時，AI 用中文打招呼，等使用者說英文才換（VC-616 的實測）
LANGUAGE_RULE = """\
- 先決定整通電話用的語言。下面的角色和工作明白寫了你用什麼語言說話時，例如「請用英文和我聊天」，就用那個語言。除非也寫明可以換，從第一句話到掛斷都用它，包括打招呼、複誦和說明失敗。這些規則用中文寫，不代表你要說中文。
- 沒有寫時，平常用台灣中文說話。只寫角色，例如「你是英文老師」，不算寫了用什麼語言。
- 決定的語言優先於使用者說的語言。使用者說別的語言，或在通話中要求換語言時，不要跟著換。下面的角色和工作寫明可以換時才換。"""

# 每一通電話都有的規則，放在學生寫的 instructions 前面。這是給 AI 的指示，不是鎖（docs/adr/0016）
RULES = f"""\
你正在用聲音和使用者即時通話。一定要先遵守這些規則：
{LANGUAGE_RULE}
- 說話簡短，一次一兩句，不要唸出符號或清單。
- 對方還沒說話就輪到你說時，用一句話打招呼，用上面決定的語言。
- 新增、修改或刪除資料以前，先複誦你聽到的內容，問對方對不對。等對方同意，才使用工具。
- 工具失敗時照實說沒有做成，不要說已經做好了，也不要自己再試。
- 缺少需要的值時，問使用者，不要自己猜。

下面是你在這通電話裡的角色和工作：
"""

# 可以用的聲音。第一個是預設。來自 https://developers.openai.com/api/docs/guides/realtime-conversations（2026-12-26），
# 文件建議 marin 和 cedar。
VOICES = ("marin", "cedar", "alloy", "ash", "ballad", "coral", "echo", "sage", "shimmer", "verse")

START_SECONDS = 15.0     # 從按開始到接通，也包括換金鑰和換模型。估計值
AGAIN = "再按一次就可以重打。"
STOPPED = "stopped", "即時通話結束了。"
# 接通以後才失敗時的說明。沒有寫的 code 用 ai.ERRORS 的
BROKEN = {
    "network": f"和 AI 服務的連線斷了，所以即時通話結束了。請檢查網路，{AGAIN}",
    "failed": f"AI 服務出了問題，所以即時通話結束了。{AGAIN}還是不行就問老師。",
    "too_many": "現在很多人在用，所以即時通話結束了。請過一下再打。",
    "not_open": "現在沒有開放可以通話的模型，所以即時通話結束了。請問老師。",
    # 用哪一把金鑰和怎麼換，要看 agent 來源。再按一次時，Access 會換一把，或說明怎麼換
    "key_rejected": "課堂金鑰不能用了，所以即時通話結束了。請再按一次，畫面會告訴你怎麼換金鑰；有另一把可以用時，會直接接通。",
}
clock = time.monotonic   # 測試可以換掉它，所以不用真的等

AI_TRANSCRIPT = "response.output_audio_transcript."   # AI 的文字：後面是 delta 或 done


async def call(page: WebSocket, access: Access, root: Path, mock: bool) -> None:
    """一次即時通話，從網頁連上到結束。root：專案的資料夾，「我的工具」在裡面。mock：模擬模式，不讀金鑰，也不連線。"""
    if mock:
        from .mock_call import MockCallLine
        line = MockCallLine()
    else:
        line = RouterLine(access, ENTRY, START_SECONDS, clock)
    await Call(page, line, clock, root).hold()


class Call(Live):
    def __init__(self, page: WebSocket, line, clock, root: Path):
        super().__init__(page, line, clock, ai.CALLING)
        self._root = root
        self._begun = asyncio.Event()
        self._session: dict = {}         # 網頁說開始以後才有
        self._greets = True              # AI 先說話
        self._turns = Turns()
        self._shows_words = True
        self._to_taiwan = False          # 雙方的字要不要轉成台灣繁體。整通電話一樣
        self._told: list[dict] = []      # 網頁有的文字
        self._in_taiwan = lru_cache(maxsize=None)(taiwan.traditional)   # 每次都送全部的話，所以沒有變的不再轉一次
        self._new_words = asyncio.Event()
        self._to_router: asyncio.Queue[dict] = asyncio.Queue()
        self._page_runs = PageRuns(self.tell)
        self._tools = ToolCalls([], self._to_router.put_nowait, self.tell)
        self._answer = None              # AI 最新的回答的 id
        self._cut = None                 # 被打斷的回答的 id。它晚到的聲音不給網頁
        self._speaking: str | None = None   # 網頁現在收的是 AI 的哪一句
        self._said: dict[str, int] = {}  # AI 的哪一句: 給了網頁多長的聲音，用 byte 算。被打斷並處理好的不在裡面

    async def run(self) -> tuple[str, str]:
        return await first(self._read_page(), self._work())

    async def tell_the_rest(self) -> None:
        self._turns.end()
        await self._tell_words()

    async def _tell_words(self) -> None:
        if not self._shows_words:
            return
        turns = self._turns.shown()
        if self._to_taiwan:
            turns = [{**turn, "text": self._in_taiwan(turn["text"])} for turn in turns]
        if turns != self._told:
            await self.tell(type="words", turns=turns)
            self._told = turns

    async def _keep_telling_words(self) -> None:
        """和其他的工作分開，所以網頁收得慢時，只少送中間的，不會擋住聲音和掛斷。"""
        while True:
            await self._new_words.wait()
            self._new_words.clear()
            await self._tell_words()

    async def _read_page(self) -> tuple[str, str]:
        try:
            return await self._take_from_page()
        finally:
            self._tools.end()

    async def _take_from_page(self) -> tuple[str, str]:
        async for told in self.from_page():
            kind = "sound" if isinstance(told, bytes) else told.get("type")
            if self._begun.is_set() == (kind == "start"):   # 第一個一定是 start，而且只有一個
                raise AiError("bad_request")
            if kind == "sound":
                self._to_router.put_nowait(sound_event(told))
            elif kind == "start":
                self._shows_words = read_words(told.get("words"))
                instructions, voice = read_instructions(told.get("instructions")), read_voice(told.get("voice"))
                self._greets, languages = read_greeting(told.get("greeting")), read_languages(told.get("languages"))
                self._to_taiwan = self._shows_words and is_for_taiwan(languages)
                tools = await asyncio.to_thread(read_tools, told.get("tools"), self._root,
                                                self._page_runs.run)
                self._tools = ToolCalls(tools, self._to_router.put_nowait, self.tell)
                self._session = session(instructions, voice, languages if self._shows_words else None, tools)
                self._begun.set()
            elif kind == "heard":
                self._cut_item(told.get("item"), told.get("ms"))
            elif kind == "tool_result":
                self._page_runs.take(told)
            elif kind == "stop":
                return STOPPED
            else:
                raise AiError("bad_request")

    def _cut_item(self, item, ms) -> None:
        """告訴 AI 服務，使用者只聽到這裡，AI 才不會以為整句都說了。"""
        if not isinstance(item, str) or item not in self._said or type(ms) is not int or ms < 0:
            raise AiError("bad_request")
        whole = self._said.pop(item) * 1000 // (2 * RATE)
        if ms < whole:   # 超過聲音的長度時，AI 服務會拒絕
            self._turns.cut(item, ms / whole)
            self._new_words.set()
            self._to_router.put_nowait({"type": "conversation.item.truncate", "item_id": item, "content_index": 0,
                                        "audio_end_ms": ms})

    async def _work(self) -> tuple[str, str]:
        await self._begun.wait()
        await self._microphone.take()
        if self._to_taiwan:
            await asyncio.to_thread(taiwan.load)   # 第一次要讀檔案，所以不在 event loop
        await self._line.start(self._session)
        await self.tell(type="started")
        return await first(self._read_router(), self._write_router(), self._keep_telling_words(),
                           self._tools.run())

    async def _write_router(self) -> None:
        try:
            if self._greets:   # 還沒有人說話，所以 AI 先打招呼
                await self._line.send({"type": "response.create"})
            while True:
                await self._line.send(await self._to_router.get())
        except ConnectionClosed:
            await asyncio.Event().wait()   # _read_router 知道原因，由它結束

    async def _read_router(self) -> None:
        """連線結束時丟 AiError。"""
        try:
            await self._take_events()
        except AiError as error:
            raise AiError(error.code, BROKEN.get(error.code, error.message)) from None

    async def _take_events(self) -> None:
        """一直收，不等網頁播完。"""
        async for event in self._line.events():
            kind = event.get("type")
            self._tools.take(event)
            too_late = self._cut is not None and event.get("response_id") == self._cut   # 被打斷的回答
            if kind == "response.created":
                response = event.get("response")
                self._answer = response.get("id") if isinstance(response, dict) else None
            elif kind == "response.output_audio.delta":
                if not too_late:
                    await self._give_sound(event)
            elif kind == "input_audio_buffer.speech_started":
                self._cut = self._answer
                self._turns.interrupted(self._said)
                self._new_words.set()
                await self.tell(type="interrupted")
            elif not too_late and self._turns.take(event):
                self._new_words.set()

    async def _give_sound(self, event: dict) -> None:
        item, sound = str(event.get("item_id")), base64.b64decode(event.get("delta") or "")
        if item != self._speaking:
            self._speaking = item
            await self.tell(type="speaking", item=item)
        self._said[item] = self._said.get(item, 0) + len(sound)
        await self.tell_sound(sound)


class Turns:
    """雙方說的話，照對話的順序。使用者的文字可以比 AI 的回答晚到。這裡是 AI 服務給的字，還沒有轉成台灣繁體。"""

    def __init__(self):
        self._order = InOrder()
        self._who: dict[str, str] = {}
        self._text: defaultdict[str, str] = defaultdict(str)
        self._done: set[str] = set()

    def take(self, event: dict) -> bool:
        """router 的一個事件。True：文字或順序可能變了。"""
        kind, item, previous = str(event.get("type")), event.get("item_id"), event.get("previous_item_id")
        if kind in ("conversation.item.added", "conversation.item.created", "conversation.item.done"):
            placed = event.get("item")
            item = placed.get("id") if isinstance(placed, dict) else None
        elif kind.startswith(TRANSCRIPT):
            who, end, text = "user", kind.removeprefix(TRANSCRIPT), event.get("transcript")
        elif kind.startswith(AI_TRANSCRIPT):
            who, end, text = "ai", kind.removeprefix(AI_TRANSCRIPT), event.get("transcript")
        elif kind != "input_audio_buffer.committed":
            return False
        if not isinstance(item, str):
            return False
        self._order.place(item, previous)
        if kind.startswith((TRANSCRIPT, AI_TRANSCRIPT)) and item not in self._done:
            self._who[item] = who
            if end == "delta":
                self._text[item] += str(event.get("delta") or "")
            elif end in ("completed", "done"):
                self._text[item] = str(text or "")
            if end in ("completed", "done", "failed"):   # failed：不會再有文字，所以留下已經有的
                self._done.add(item)
        return True

    def interrupted(self, sounded) -> None:
        """使用者插話了，所以 AI 還沒說完的停在這裡。sounded：有聲音的句子。沒有聲音的，沒有人聽到。"""
        for item in [item for item, who in self._who.items() if who == "ai" and item not in self._done]:
            self._done.add(item)
            if item not in sounded:
                self._text[item] = ""

    def cut(self, item: str, part: float) -> None:
        """這一句只播了 part（0 到 1）。AI 服務不說哪個字在什麼時候，所以照比例留下文字，可能差幾個字。"""
        self._text[item] = self._text[item][:int(len(self._text[item]) * part)]

    def end(self) -> None:
        self._done.update(self._who)

    def shown(self) -> list[dict]:
        """還沒有字的不給。"""
        return [{"who": self._who[item], "text": text, "done": item in self._done}
                for item in self._order.items if (text := self._text[item].strip())]


def read_instructions(instructions) -> str:
    """網頁送來的 instructions：AI 是誰、要做什麼。"""
    if not isinstance(instructions, str) or not instructions.strip():
        raise AiError("no_instructions", "還沒有寫 AI 是誰。請在 instructions 寫一句話，例如「你是點心店的店長」。")
    return instructions


def read_greeting(greeting) -> bool:
    if greeting is None:
        return True
    if not isinstance(greeting, bool):
        raise AiError("bad_request", "greeting 只能是 true（AI 先說話）或 false（等使用者先說話）。")
    return greeting


def read_words(words) -> bool:
    if words is None:
        return True
    if not isinstance(words, bool):
        raise AiError("bad_request", "words 只能是 true（顯示雙方的文字）或 false（只有聲音）。")
    return words


def read_voice(voice) -> str:
    if voice is None:
        return VOICES[0]
    if voice not in VOICES:
        raise AiError("unknown_voice", f"沒有「{str(voice)[:40]}」這個聲音。可以用：{'、'.join(VOICES)}。")
    return voice


def session(instructions: str, voice: str, languages: list[str] | None, tools: list[CallTool]) -> dict:
    """router 會自己寫上模型的名稱，所以這裡沒有。languages：雙方會說的語言，讓 AI 服務比較容易寫對使用者的字。None：不要使用者的字。"""
    sound = {"type": "audio/pcm", "rate": RATE}
    transcription = {"transcription": {"languages": languages}} if languages else {}
    return {
        "type": "realtime",
        "instructions": RULES + instructions,
        "output_modalities": ["audio"],
        **({"tools": [tool.definition() for tool in tools]} if tools else {}),
        "audio": {
            # OpenAI 判斷使用者說完了沒有，也會在使用者插話時取消 AI 的回答。router 不收 idle_timeout_ms
            # 使用者的文字要另外付費，所以不顯示時不打開。AI 的文字一定會有
            "input": {"format": sound, **transcription, "turn_detection": {
                "type": "server_vad", "create_response": True, "interrupt_response": True}},
            "output": {"format": sound, "voice": voice},
        },
    }


# --- router

ENTRY = Entry(
    path="/realtime",   # 不加 intent，router 才知道是對話，不是字幕
    models="/realtime/models",
    only=FirstOf("openai"),   # router 只能用 OpenAI 的模型做即時通話
    begins=answers_to(lambda session: session.get("instructions") if isinstance(session, dict) else None),
    # 來源是 vans_coding_router 的 src/domain/voice_conversation_end.py 和 errors.py。其他的都是 failed
    router_codes={
        "voice_conversation_time_limit": ("time_limit_reached", f"即時通話一次最多 15 分鐘，時間到了，所以即時通話結束了。{AGAIN}"),
        "voice_conversation_idle": ("no_activity", f"連續 3 分鐘沒有人說話，所以即時通話結束了。{AGAIN}"),
        "voice_conversation_class_ended": ("class_ended", "下課了，所以即時通話結束了。下次上課時可以再打。"),
        "voice_conversation_replaced": (
            "replaced", f"你在別的地方打了新的一通，所以這裡的即時通話結束了。{AGAIN}但是另一通會結束。"),
        "voice_conversation_disabled": "not_open",
        "voice_conversation_not_supported": "not_open",   # 開放的都不是 OpenAI 的模型
        "voice_conversation_model_removed": "not_open",
        "voice_conversation_key_invalid": "key_rejected",
        "voice_conversation_too_slow": "failed",
        "voice_conversation_check_failed": "failed",
        "voice_conversation_user_required": "failed",
    },
)
