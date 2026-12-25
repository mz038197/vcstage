"""模擬模式的即時通話：不連線，也不要金鑰。AI 的聲音是提示音。網頁每送來 5 秒的聲音，AI 就回答一次。
雙方的文字是固定的，和說的話沒有關係。

和 mock.py 一樣，可以整個刪掉，不影響正式功能。
"""

from __future__ import annotations

import array
import asyncio
import base64
import math
from typing import AsyncIterator

from .ai_live import RATE

ANSWER_AFTER = 5   # 秒
TONE = array.array("h", (round(6000 * math.sin(2 * math.pi * 440 * at / RATE)) for at in range(RATE))).tobytes()   # 1 秒
USER_WORDS = "這是模擬模式裡你說的話。"
AI_WORDS = "這是模擬模式的 AI 說的話。"
PART = 2 * RATE // 10   # 0.1 秒


class MockCallLine:
    """方法和 ai_live.RouterLine 一樣。"""

    def __init__(self):
        self._events: asyncio.Queue[dict] = asyncio.Queue()
        self._heard, self._answers = 0, 0

    async def start(self, _session: dict) -> None:
        pass

    async def send(self, event: dict) -> None:
        if event["type"] == "response.create":
            self._answer()
        elif event["type"] == "input_audio_buffer.append":
            self._heard += len(base64.b64decode(event["audio"]))
            if self._heard >= 2 * RATE * ANSWER_AFTER:
                self._heard = 0
                self._say("conversation.item.input_audio_transcription.completed", item_id=f"mock_user_{self._answers}",
                          transcript=USER_WORDS)
                self._answer()

    def _say(self, kind: str, **fields) -> None:
        self._events.put_nowait({"type": kind, **fields})

    def _answer(self) -> None:
        self._answers += 1
        answer = f"mock_{self._answers}"
        said = {"response_id": answer, "item_id": answer}
        self._say("response.created", response={"id": answer})
        for start in range(0, len(TONE), PART):
            self._say("response.output_audio.delta", **said, delta=base64.b64encode(TONE[start:start + PART]).decode())
        self._say("response.output_audio_transcript.done", **said, transcript=AI_WORDS)

    async def events(self) -> AsyncIterator[dict]:
        while True:
            yield await self._events.get()

    async def close(self) -> None:
        pass
