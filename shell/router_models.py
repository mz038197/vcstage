"""router 的模型清單：這把課堂金鑰現在可以用哪些模型（docs/adr/0014）。

每一種模型有自己的清單，都是同樣的格式。朗讀、語音輸入和決策的清單在它的路徑後面加 /models，即時字幕的在 ai_captions.py，即時通話的在 ai_call.py，
即時口譯的在 ai_interpret.py。
老師選「自動」時，清單只有 AUTO，沒有開放任何模型時也一樣。老師選「學生自選」時，是開放的模型，照老師排的順序，可以是空的。
"""

from __future__ import annotations

from typing import Callable

import requests

from .ai import AiError

AUTO = "vcr-auto"   # 由 router 照老師的設定選模型。「學生自選」時，router 拒絕它


def open_models(get: Callable[[str], requests.Response], path: str) -> list[str]:
    """get(path)：用課堂金鑰做 GET，不是 HTTP 200 時丟 AiError（例如 ai.send）。看不懂清單時也丟 AiError。"""
    try:
        names = [model["id"] for model in get(path).json()["data"]]
    except (ValueError, LookupError, TypeError, RecursionError):
        raise AiError("failed") from None
    if not all(isinstance(name, str) and name for name in names):
        raise AiError("failed")
    return names
