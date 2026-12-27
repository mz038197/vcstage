"""The 圖片 that the student sends to the agent in the chat, for both agent sources.

check() looks at what comes from outside, because the browser is not the only program that can call VCStage. read() looks at
what was sent before: nobody can refuse it any more, so an image that is not usable gives None and keeps its place.
This module knows nothing about HTTP, the platform or files.
"""

from __future__ import annotations

import base64
from dataclasses import dataclass

MOST = 3                      # in one message. The screen has the same number (static/js/chat-images.js)
LARGEST = 20 * 1024 * 1024    # bytes of one image
KINDS = {   # how the content of each kind starts
    "image/jpeg": lambda data: data.startswith(b"\xff\xd8\xff"),
    "image/png": lambda data: data.startswith(b"\x89PNG\r\n\x1a\n"),
    "image/webp": lambda data: data.startswith(b"RIFF") and data[8:12] == b"WEBP",
}
NO_TEXT = "請看這張圖片。"   # the text of a message that has only images. The screen shows the same one (static/js/chat-images.js)
TOO_MANY = f"一則訊息最多 {MOST} 張圖片。請拿掉幾張，再送一次。"
WRONG_KIND = "這種圖片不能用。請另存成 JPG，再選一次。"
TOO_LARGE = f"圖片太大，一張最多 {LARGEST // 1024 // 1024} MB。請換一張小一點的。"
BROKEN = "打不開這張圖片。請換一張，再試一次。"


class BadImages(ValueError):
    """Nobody can send these images. The text is for the student."""


@dataclass(frozen=True)
class Image:
    mime_type: str   # one of KINDS
    data: bytes

    def for_json(self) -> dict:
        """{"mime_type", "data"} with the usual base64: for the screen, and for the platform."""
        return {"mime_type": self.mime_type, "data": base64.b64encode(self.data).decode("ascii")}


def check(given) -> list[Image]:
    """The images of one message, from [{"mime_type", "data": base64}] or None. It raises BadImages."""
    if given is None:
        return []
    if not isinstance(given, list):
        raise BadImages(BROKEN)
    if len(given) > MOST:
        raise BadImages(TOO_MANY)
    return [_check_one(one) for one in given]


def text_of(message: str, images: list[Image]) -> str:
    """The text that the agent gets: a message with images always has one."""
    return NO_TEXT if images and not message.strip() else message


def _check_one(one) -> Image:
    mime_type, data = (one.get("mime_type"), one.get("data")) if isinstance(one, dict) else (None, None)
    if not isinstance(mime_type, str) or not isinstance(data, str):
        raise BadImages(BROKEN)
    if mime_type not in KINDS:
        raise BadImages(WRONG_KIND)
    if len(data) * 3 // 4 > LARGEST + 2:   # before the work of reading it. The end can have two signs with no content
        raise BadImages(TOO_LARGE)
    image = read(mime_type, data)
    if image is None:
        raise BadImages(BROKEN)
    if len(image.data) > LARGEST:
        raise BadImages(TOO_LARGE)
    return image


def read(mime_type, data) -> Image | None:
    """data: bytes, or base64 of both kinds, also without the signs at its end. None when it is not such an image."""
    if isinstance(data, str):
        text = data.rstrip("=").replace("-", "+").replace("_", "/")
        try:
            data = base64.b64decode(text + "=" * (-len(text) % 4), validate=True)
        except ValueError:
            return None
    if not isinstance(data, bytes) or not isinstance(mime_type, str) or mime_type not in KINDS or not KINDS[mime_type](data):
        return None
    return Image(mime_type, data)
