"""模擬模式的即時口譯：不連線，也不要金鑰。網頁送來的聲音越長，譯文就越多，內容和說的話沒有關係。沒有聲音可以聽。

和 mock.py 一樣，可以整個刪掉，不影響正式功能。
"""

from __future__ import annotations

import asyncio
from typing import AsyncIterator

WORDS = "This is a translation of the mock mode.".split(" ")
SOUNDS_PER_WORD = 3   # 每一個聲音是 0.1 秒


class MockLine:
    """方法和 ai_live.RouterLine 一樣。"""

    def __init__(self):
        self._events: asyncio.Queue[dict] = asyncio.Queue()
        self._sounds = self._said = 0

    async def start(self, _session: dict) -> None:
        pass

    async def send(self, event: dict) -> None:
        if event["type"] == "session.close":
            while self._said % len(WORDS):   # 說完這一句
                self._say_word()
            self._events.put_nowait({"type": "session.closed"})
        else:
            self._sounds += 1
            if self._sounds % SOUNDS_PER_WORD == 0:
                self._say_word()

    def _say_word(self) -> None:
        word = WORDS[self._said % len(WORDS)]
        self._events.put_nowait({"type": "session.output_transcript.delta", "delta": f" {word}" if self._said else word})
        self._said += 1

    async def events(self) -> AsyncIterator[dict]:
        while True:
            yield await self._events.get()

    async def close(self) -> None:
        pass
