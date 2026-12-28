"""The logo of the 外觀 (docs/adr/0023): it finds the file in stage/look/ and looks if a browser can show it. shell/look.py uses it.

A Logo keeps the content that was checked, so nobody can change the file between the check and the answer.
"""

from __future__ import annotations

import unicodedata
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from pathlib import Path

FOLDER = "look"   # in stage/
MOST_BYTES = 5_000_000
# An SVG can hold programs. In an <img> and in a tab icon none runs, and with these rules also none when somebody opens its address.
ONLY_AN_IMAGE = {"Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; img-src data:; sandbox",
                 "X-Content-Type-Options": "nosniff"}


class NoLogo(Exception):
    """Why VCStage cannot use it: the end of a sentence for the student."""


@dataclass(frozen=True)
class Logo:
    content: bytes
    kind: str   # the media type, from the content. The end of the file name does not count


def read_logo(stage: Path, given) -> Logo:
    """given: the path in stage/look/, with / between the folders. Raises NoLogo."""
    if not isinstance(given, str) or any(unicodedata.category(one) in ("Cc", "Cs") for one in given):
        raise NoLogo('要寫檔名，例如 "logo.png"')
    try:
        path = inside(stage, given)
        if path.is_dir():
            raise NoLogo("是一個資料夾，不是圖片")
        if not path.is_file():
            raise NoLogo(f"找不到。圖片要放在 stage/{FOLDER}/ 裡")
        with path.open("rb") as file:
            content = file.read(MOST_BYTES + 1)
    except (OSError, RuntimeError, ValueError):   # RuntimeError: links in a circle
        raise NoLogo("現在讀不到。它可能被別的程式鎖住，或沒有讀取的權限") from None
    if len(content) > MOST_BYTES:
        raise NoLogo(f"太大了，最大是 {MOST_BYTES // 1_000_000} MB")
    kind = kind_of(content)
    if not kind:
        raise NoLogo("打不開。它要是完整的 PNG、JPG、WebP 或 SVG 圖片")
    return Logo(content, kind)


def inside(stage: Path, given: str) -> Path:
    """The real place of the file. A path or a link that leads out of stage/look/ raises NoLogo."""
    folder = stage.resolve() / FOLDER
    if not (given.startswith("/") or "\\" in given or ":" in given or ".." in given.split("/")):   # ":" is a drive on Windows
        path = (folder / given).resolve()
        if path.is_relative_to(folder):
            return path
    raise NoLogo(f'不在 stage/{FOLDER}/ 裡。請把圖片放進去，只寫檔名，例如 "logo.png"')


def kind_of(content: bytes) -> str:
    """The media type, or "" when it is not one of the four kinds of image or a part of the file is missing."""
    if content.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png" if content[12:16] == b"IHDR" and b"IEND" in content else ""
    if content.startswith(b"\xff\xd8"):
        return "image/jpeg" if jpg_has_a_size(content) else ""
    if content.startswith(b"RIFF") and content[8:12] == b"WEBP":
        return "image/webp" if len(content) >= 8 + int.from_bytes(content[4:8], "little") else ""
    try:
        root = ET.fromstring(content)
    except (ET.ParseError, LookupError, ValueError):   # LookupError and ValueError: an encoding that nobody knows
        return ""
    return "image/svg+xml" if root.tag == "{http://www.w3.org/2000/svg}svg" else ""


def jpg_has_a_size(content: bytes) -> bool:
    """Go from part to part until the one with the size of the image. A file that only starts like a JPG has none."""
    at = 2
    while at + 4 <= len(content) and content[at] == 0xFF:
        mark = content[at + 1]
        if mark == 0xFF:   # some programs fill the space between two parts
            at += 1
            continue
        if 0xC0 <= mark <= 0xCF and mark not in (0xC4, 0xC8, 0xCC):
            return True
        at += 2 + int.from_bytes(content[at + 2:at + 4], "big")
    return False
