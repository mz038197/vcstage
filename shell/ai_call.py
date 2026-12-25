"""即時通話：使用者在網頁上和 AI 用聲音對話（docs/adr/0016）。和 router 的連線、網頁那一邊的順序在 ai_live.py，
錯誤的說明在 ai.py，金鑰的選法在 ai_access.py。

網頁和 VCStage 之間是一條 WebSocket，VCStage 和 router 之間是另一條。網頁的訊息不會原樣轉給 router。
聲音只在記憶體，不存檔，也不寫進記錄。兩個方向的聲音都是 PCM16、24 kHz、單聲道，用二進位的訊息送。

網頁送來：
  {"type": "start", "instructions"}，可以加上 greeting 和 voice，然後是麥克風的聲音
  {"type": "heard", "item", "ms"}：回答 interrupted。AI 的這一句只播到 ms 毫秒。沒有在播時不送
  {"type": "stop"}：掛斷
網頁收到：
  {"type": "started"}：接通了
  {"type": "speaking", "item"}：後面的聲音是 AI 的這一句
  {"type": "interrupted"}：使用者開始說話，馬上丟掉還沒播的聲音
  {"type": "ended", "code", "message"}：最後一定是這個
結束的 code：stopped，或失敗的 code。沒有 started 就 ended，是還沒接通就失敗。
"""

from __future__ import annotations

import asyncio
import base64
import time

from starlette.websockets import WebSocket
from websockets.exceptions import ConnectionClosed

from .ai import AiError
from .ai_access import Access, FirstOf
from .ai_live import RATE, Entry, Live, RouterLine, answers_to, first, sound_event

# 每一通電話都有的規則，放在學生寫的 instructions 前面。這是給 AI 的指示，不是鎖（docs/adr/0016）
RULES = """\
你正在用聲音和使用者即時通話。一定要先遵守這些規則：
- 用台灣中文說話。
- 說話簡短，一次一兩句，不要唸出符號或清單。
- 對方還沒說話就輪到你說時，用一句話打招呼。
- 新增、修改或刪除資料以前，先複誦你聽到的內容，問對方對不對。等對方同意，才使用工具。
- 工具失敗時照實說沒有做成，不要說已經做好了，也不要自己再試。
- 缺少需要的值時，問使用者，不要自己猜。

下面是你在這通電話裡的角色和工作：
"""

# 可以用的聲音。第一個是預設。來自 https://developers.openai.com/api/docs/guides/realtime-conversations（2026-12-26），
# 文件建議 marin 和 cedar。
VOICES = ("marin", "cedar", "alloy", "ash", "ballad", "coral", "echo", "sage", "shimmer", "verse")

START_SECONDS = 15.0     # 從按開始到接通，也包括換金鑰和換模型。估計值
STOPPED = "stopped", "即時通話結束了。"
clock = time.monotonic   # 測試可以換掉它，所以不用真的等


async def call(page: WebSocket, access: Access, mock: bool) -> None:
    """一次即時通話，從網頁連上到結束。mock：模擬模式，不讀金鑰，也不連線。"""
    if mock:
        from .mock_call import MockCallLine
        line = MockCallLine()
    else:
        line = RouterLine(access, ENTRY, START_SECONDS, clock)
    await Call(page, line, clock).hold()


class Call(Live):
    def __init__(self, page: WebSocket, line, clock):
        super().__init__(page, line, clock)
        self._begun = asyncio.Event()
        self._session: dict = {}         # 網頁說開始以後才有
        self._greets = True              # AI 先說話
        self._to_router: asyncio.Queue[dict] = asyncio.Queue()
        self._answer = None              # AI 最新的回答的 id
        self._cut = None                 # 被打斷的回答的 id。它晚到的聲音不給網頁
        self._speaking: str | None = None   # 網頁現在收的是 AI 的哪一句
        self._said: dict[str, int] = {}  # AI 的哪一句: 給了網頁多長的聲音，用 byte 算。被打斷並處理好的不在裡面

    async def run(self) -> tuple[str, str]:
        return await first(self._read_page(), self._work())

    async def _read_page(self) -> tuple[str, str]:
        async for told in self.from_page():
            kind = "sound" if isinstance(told, bytes) else told.get("type")
            if self._begun.is_set() == (kind == "start"):   # 第一個一定是 start，而且只有一個
                raise AiError("bad_request")
            if kind == "sound":
                self._to_router.put_nowait(sound_event(told))
            elif kind == "start":
                self._session = session(read_instructions(told.get("instructions")), read_voice(told.get("voice")))
                self._greets = read_greeting(told.get("greeting"))
                self._begun.set()
            elif kind == "heard":
                self._cut_item(told.get("item"), told.get("ms"))
            elif kind == "stop":
                return STOPPED
            else:
                raise AiError("bad_request")

    def _cut_item(self, item, ms) -> None:
        """告訴 AI 服務，使用者只聽到這裡，AI 才不會以為整句都說了。"""
        if not isinstance(item, str) or item not in self._said or type(ms) is not int or ms < 0:
            raise AiError("bad_request")
        if ms < self._said.pop(item) * 1000 // (2 * RATE):   # 超過聲音的長度時，AI 服務會拒絕
            self._to_router.put_nowait({"type": "conversation.item.truncate", "item_id": item, "content_index": 0,
                                        "audio_end_ms": ms})

    async def _work(self) -> tuple[str, str]:
        await self._begun.wait()
        await self._microphone.take()
        await self._line.start(self._session)
        await self.tell(type="started")
        return await first(self._read_router(), self._write_router())

    async def _write_router(self) -> None:
        try:
            if self._greets:   # 還沒有人說話，所以 AI 先打招呼
                await self._line.send({"type": "response.create"})
            while True:
                await self._line.send(await self._to_router.get())
        except ConnectionClosed:
            await asyncio.Event().wait()   # _read_router 知道原因，由它結束

    async def _read_router(self) -> None:
        """一直收，不等網頁播完。連線結束時丟 AiError。"""
        async for event in self._line.events():
            kind = event.get("type")
            if kind == "response.created":
                response = event.get("response")
                self._answer = response.get("id") if isinstance(response, dict) else None
            elif kind == "response.output_audio.delta" and (self._cut is None or event.get("response_id") != self._cut):
                await self._give_sound(event)
            elif kind == "input_audio_buffer.speech_started":
                self._cut = self._answer
                await self.tell(type="interrupted")

    async def _give_sound(self, event: dict) -> None:
        item, sound = str(event.get("item_id")), base64.b64decode(event.get("delta") or "")
        if item != self._speaking:
            self._speaking = item
            await self.tell(type="speaking", item=item)
        self._said[item] = self._said.get(item, 0) + len(sound)
        await self.tell_sound(sound)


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


def read_voice(voice) -> str:
    if voice is None:
        return VOICES[0]
    if voice not in VOICES:
        raise AiError("unknown_voice", f"沒有「{str(voice)[:40]}」這個聲音。可以用：{'、'.join(VOICES)}。")
    return voice


def session(instructions: str, voice: str) -> dict:
    """router 會自己寫上模型的名稱，所以這裡沒有。"""
    sound = {"type": "audio/pcm", "rate": RATE}
    return {
        "type": "realtime",
        "instructions": RULES + instructions,
        "output_modalities": ["audio"],
        "audio": {
            # OpenAI 判斷使用者說完了沒有，也會在使用者插話時取消 AI 的回答。router 不收 idle_timeout_ms
            "input": {"format": sound, "turn_detection": {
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
)
