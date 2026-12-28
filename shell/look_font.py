"""A font file of the 外觀 (docs/adr/0023) in stage/look/: which names it can have, and if it is a font. shell/look.py uses it."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from .look_logo import FOLDER

FONT_NAME = r"\w(?:[\w .+-]{0,58}[\w+])?"   # \w: also Chinese. No quote, comma, bracket or backslash, so it stays in its quotes
FILE_NAME = r"[\w(\[][\w .,+()\[\]-]{0,119}"   # more signs than FONT_NAME, as in Inter[opsz,wght].ttf: it does not get into the stylesheet
FILE_LIKE = r"[/\\:%]|\.(?:woff2?|[to]tf|[to]tc|eot)$"   # who writes this means a file, so the message is about files
FONT_KINDS = {"woff2": (b"wOF2",), "woff": (b"wOFF",), "ttf": (b"\x00\x01\x00\x00", b"true", b"OTTO"), "otf": (b"OTTO", b"\x00\x01\x00\x00")}
MOST_FONT_BYTES = 5_000_000


@dataclass(frozen=True)
class FontFile:
    path: Path      # without links
    kind: str       # a key of FONT_KINDS
    version: str    # another one when the content changes


def font_file(stage: Path, name: str) -> FontFile:
    """The font file in stage/look/. Raises ValueError with a text for the screen."""
    kind = name.rpartition(".")[2].lower()
    if kind not in FONT_KINDS or not re.fullmatch(FILE_NAME, name):
        raise ValueError(f"字型檔要放在 stage/{FOLDER}/，這裡只寫檔名，例如 \"my-font.woff2\"。"
                         "可以用 .woff2、.woff、.ttf 和 .otf，不能寫網址或別的資料夾。"
                         "檔名只能有文字、數字、空格和 . , _ + - ( ) [ ]，最多 120 個字。")
    try:
        place = stage.resolve() / FOLDER
        path = (place / name).resolve()
        if path.parent != place:   # also when stage/look itself is a link
            raise ValueError(f"它連到 stage/{FOLDER}/ 外面。請把字型檔本身放進 stage/{FOLDER}/。")
        if not path.is_file():
            raise ValueError(f"stage/{FOLDER}/ 裡沒有這個字型檔。")
        about = path.stat()
        with path.open("rb") as file:
            start = file.read(4)
    except (OSError, RuntimeError):   # RuntimeError: links in a circle, in an older Python
        raise ValueError("這個字型檔現在讀不到。它可能被別的程式鎖住，或沒有讀取的權限。") from None
    if about.st_size > MOST_FONT_BYTES:
        raise ValueError(f"這個字型檔太大了，最大是 {MOST_FONT_BYTES // 1_000_000} MB。中文字型請用電腦裡有的，只寫它的名字。")
    if start not in FONT_KINDS[kind]:
        raise ValueError(f"它的內容不是字型檔（.{kind}）。")
    return FontFile(path, kind, f"{about.st_mtime_ns:x}-{about.st_size:x}")
