"""朗讀：把網頁的一段文字變成 AI 的聲音（docs/adr/0012）。共用的部分在 ai.py。"""

from __future__ import annotations

import io
import math
import struct
import threading
import wave

from . import ai
from .ai import AiError
from .ai_access import Access, OnlyModel

# 聲音和格式只寫在這裡。router 不會替模型換名字和格式。這些只適合 MODEL，
# 老師改用別的模型時，要一起換。
VOICES = ("Kore", "Puck", "Charon", "Aoede")   # 第一個是預設
FORMAT = "wav"
MODEL = "openrouter@google/gemini-3.8-flash-tts"
ONLY = OnlyModel(MODEL, f"現在不能朗讀：老師選了「學生自選」，但沒有開放朗讀用的模型 {MODEL}。請問老師。")

LIMIT = 1000   # 字，文字和語氣各自的上限
IN_PROGRESS = threading.Lock()


async def speak(request, access: Access, mock: bool) -> bytes:
    """網頁送 {text, voice?, tone?}，回傳 WAV。mock：模擬模式，不讀金鑰，也不連線。"""
    body = await ai.read_json(request)
    text, voice, tone = body.get("text"), body.get("voice") or VOICES[0], body.get("tone") or ""
    if not all(isinstance(value, str) for value in (text, voice, tone)):
        raise AiError("bad_request")
    if not text.strip():
        raise AiError("empty_text", "沒有要念的文字。")
    if len(text) > LIMIT:
        raise AiError("too_long", f"要念的文字太長了，最多 {LIMIT} 字。")
    if len(tone) > LIMIT:
        raise AiError("too_long", f"語氣的說明太長了，最多 {LIMIT} 字。")
    if voice not in VOICES:
        raise AiError("unknown_voice", f"沒有「{voice[:40]}」這個聲音。可以用：{'、'.join(VOICES)}。")
    refuse_during_call()
    if mock:
        return fake_sound()
    sent = {"input": text, "voice": voice, "response_format": FORMAT}
    if tone.strip():
        sent["instructions"] = tone
    sound = await ai.ask_router(request, IN_PROGRESS, access, "/audio/speech", read_sound, only=ONLY, json=sent)
    refuse_during_call()   # 準備聲音的時候，別的分頁開始通話或口譯了
    return sound


def refuse_during_call() -> None:
    """即時口譯進行中也一樣。"""
    if ai.CALLING.is_set():
        raise AiError("busy")


def read_sound(response) -> bytes:
    """router 先回 200 才問模型，所以失敗時，聲音的位置是錯誤文字，或聲音後面接著錯誤文字。"""
    sound = response.content
    if sound[:4] != b"RIFF" or sound[8:12] != b"WAVE" or b'data: {"error"' in sound:
        raise AiError("failed")
    return sound


def fake_sound() -> bytes:
    """模擬模式：一秒的提示音。"""
    rate, file = 8000, io.BytesIO()
    with wave.open(file, "wb") as sound:
        sound.setnchannels(1)
        sound.setsampwidth(2)
        sound.setframerate(rate)
        sound.writeframes(b"".join(struct.pack("<h", int(6000 * math.sin(2 * math.pi * 440 * at / rate)))
                                   for at in range(rate)))
    return file.getvalue()
