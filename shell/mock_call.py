"""模擬模式的即時通話：不連線，也不要金鑰。AI 的聲音是提示音。網頁每送來 5 秒的聲音，AI 就回答一次，和說的話沒有關係。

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
                self._answer()

    def _answer(self) -> None:
        self._answers += 1
        answer = f"mock_{self._answers}"
        self._events.put_nowait({"type": "response.created", "response": {"id": answer}})
        for start in range(0, len(TONE), PART):
            self._events.put_nowait({"type": "response.output_audio.delta", "response_id": answer, "item_id": answer,
                                     "delta": base64.b64encode(TONE[start:start + PART]).decode()})

    async def events(self) -> AsyncIterator[dict]:
        while True:
            yield await self._events.get()

    async def close(self) -> None:
        pass
