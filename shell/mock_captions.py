"""模擬模式的即時字幕：不連線，也不要金鑰。網頁送來的聲音越長，字就越多，內容和說的話沒有關係。

和 mock.py 一樣，可以整個刪掉，不影響正式功能。
"""

from __future__ import annotations

import asyncio
from typing import AsyncIterator

TEXT = "這是模擬模式的字幕。"
SOUNDS_PER_WORD = 3   # 每一個聲音是 0.1 秒


class MockLine:
    """方法和 ai_captions.RouterLine 一樣。"""

    def __init__(self):
        self._events: asyncio.Queue[dict] = asyncio.Queue()
        self._part, self._sounds = 1, 0

    async def start(self, _session: dict) -> None:
        pass

    async def send(self, event: dict) -> None:
        if event["type"] == "input_audio_buffer.commit":
            self._say("completed", transcript=TEXT)
            self._part, self._sounds = self._part + 1, 0
        else:
            self._sounds += 1
            word, rest = divmod(self._sounds, SOUNDS_PER_WORD)
            if not rest and word <= len(TEXT):
                self._say("delta", delta=TEXT[word - 1])

    def _say(self, kind: str, **text) -> None:
        self._events.put_nowait({"type": f"conversation.item.input_audio_transcription.{kind}",
                                 "item_id": f"mock_{self._part}", **text})

    async def events(self) -> AsyncIterator[dict]:
        while True:
            yield await self._events.get()

    async def close(self) -> None:
        pass
