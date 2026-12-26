"""The line of the 課堂金鑰, VCR_API_KEY, in .env (docs/adr/0012).

`uv run app` adds it, empty and with an explanation, so the student sees where the key goes. It only adds text at the
end of the file. The student fills in the value, and this module never prints or changes it.
"""

from __future__ import annotations

import os
import re
from pathlib import Path

# The same text is in .env.example. No quotes: with an open quote in the file before it, they would make one long value.
LINES = """\
# 課堂金鑰：網頁的朗讀、語音輸入、即時字幕、即時通話、即時口譯和決策會用到
# 1. 到 https://ai.vanscoding.com/portal 輸入老師的邀請碼，按「複製 API Key」
# 2. 貼在 .env 這一行的 = 後面，然後存檔
# 每次上課都要換新的。不要貼到網頁程式或聊天裡
VCR_API_KEY=
"""
# Also a line that dotenv cannot read, such as one with an open quote: the student wrote something there
HAS_LINE = re.compile(r"^[^\S\n]*(export[^\S\n]+)?'?VCR_API_KEY'?[^\S\n]*(=|$)", re.MULTILINE)


def add_line(file: Path) -> None:
    """Add the empty line when .env does not have it. When that is not possible, say so; VCStage opens anyway."""
    try:
        before = file.read_bytes().decode("utf-8") if file.exists() else ""
        if HAS_LINE.search(before.removeprefix("\ufeff").replace("\r\n", "\n").replace("\r", "\n")):
            return
        ending = "\r\n" if "\r\n" in before else "\n" if "\n" in before else os.linesep
        between = "" if not before else "\n" if before.endswith(("\n", "\r")) else "\n\n"
        with file.open("ab") as out:   # only at the end, so what the student has there stays as it is
            out.write((between + LINES).replace("\n", ending).encode("utf-8"))
    except (OSError, UnicodeDecodeError):
        print("\n  沒辦法在 .env 加上 VCR_API_KEY 這一行。請照 .env.example 的說明自己加。\n  舞台和對話照常能用。")
