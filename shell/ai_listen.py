"""語音輸入：把網頁的一段錄音變成文字（docs/adr/0012）。共用的部分在 ai.py。錄音只在記憶體，不存檔。"""

from __future__ import annotations

from starlette.requests import ClientDisconnect

from . import ai
from .ai import AiError
from .ai_access import Access
from .page_question import PageLeft

# 網頁的錄音格式: 檔名的副檔名。AI 服務看副檔名和格式。
FORMATS = {"audio/webm": "webm", "audio/mp4": "mp4", "audio/ogg": "ogg", "audio/wav": "wav"}
OTHER_NAMES = {"audio/x-wav": "audio/wav", "audio/wave": "audio/wav", "audio/vnd.wave": "audio/wav"}

LIMIT_MB = 10


async def listen(request, access: Access, mock: bool) -> str:
    """body 是錄音，Content-Type 是它的格式。回傳文字。mock：模擬模式，不讀金鑰，也不連線。"""
    kind = request.headers.get("content-type", "").partition(";")[0].strip().lower()   # 不看後面的 codecs
    kind = OTHER_NAMES.get(kind, kind)
    if kind not in FORMATS:
        raise AiError("unknown_format", f"不能用這種錄音格式。可以用：{'、'.join(FORMATS.values())}。", 415)
    recording = await read_recording(request)
    if not recording:
        raise AiError("empty_recording", "錄音是空的，請再錄一次。")
    if mock:
        if ai.MICROPHONE.locked():
            raise AiError("busy")
        return "這是模擬模式的文字。"
    return await ai.ask_router(request, ai.MICROPHONE, access, "/audio/transcriptions", read_text,
                               data={},
                               files={"file": (f"recording.{FORMATS[kind]}", recording, kind)})


async def read_recording(request) -> bytes:
    """一邊收一邊看大小，因為 Content-Length 可以沒有。"""
    recording = bytearray()
    try:
        async for part in request.stream():
            recording += part
            if len(recording) > LIMIT_MB * 1024 * 1024:
                raise AiError("too_long", f"錄音太大了，最多 {LIMIT_MB} MB。請錄短一點。")
    except ClientDisconnect:
        raise PageLeft from None
    return bytes(recording)


def read_text(response) -> str:
    """router 不檢查 AI 服務的回覆，所以 text 可能沒有，或是空的。"""
    try:
        answer = response.json()
    except ValueError:
        raise AiError("failed") from None
    if not isinstance(answer, dict) or answer.get("error"):
        raise AiError("failed")
    text = answer.get("text")
    if text is None:
        text = ""
    if not isinstance(text, str):
        raise AiError("failed")
    if not text.strip():
        raise AiError("no_sound", "沒有聽到聲音，請靠近麥克風再說一次。", 422)
    return text.strip()
