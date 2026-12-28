"""登入後，在背景清一次留下來的臨時 Session（docs/design/page-question.md 第 3.3 節）。

VCStage 當掉、斷網或刪不掉網頁傳的圖片時，臨時 Session 會留在平台，學生看不到也刪不掉。
清理失敗時只是略過：學生不用知道，登入狀態也不變。下次登入會再清一次。
"""

from __future__ import annotations

import threading
import time
from typing import Callable, Iterable

from .page_question import PAGE_PREFIX

THREAD_NAME = "page-question-cleanup"
# 比一次提問的上限（3 分鐘）長，所以不會刪到另一台電腦正在用的 Session。
# 這台電腦的時鐘快 7 分鐘以上時，不保證。
OLD_SECONDS = 10 * 60


def start(client, find_apps: Callable[[], Iterable[tuple[int, int]]]) -> None:
    """馬上回來，登入不用等。find_apps 在背景才呼叫，回傳要清的 App：(Space, App)。"""
    threading.Thread(target=_clean, args=(client, find_apps), name=THREAD_NAME, daemon=True).start()


def _clean(client, find_apps: Callable[[], Iterable[tuple[int, int]]]) -> None:
    # 這裡接住所有的 Exception，不只 MitacError：平台也可能回沒看過的格式。
    try:
        apps = list(dict.fromkeys(find_apps()))   # 兩個 agent 可以用同一個 App
    except Exception:
        return   # 例如名單壞掉：不知道要清哪些 App，就都不清
    for space, app_id in apps:
        now = time.time()   # 讀清單以前的時間：刪除很慢時，後面的 Session 也不會被算得太舊
        try:
            sessions = client.list_sessions(space, app_id)
        except Exception:
            continue
        for session in sessions:
            try:
                # 先刪圖片。圖片可能還在時，留著 Session 到再下一次登入：只有它的事件有圖片的名字（docs/adr/0022）。
                if _is_leftover(session, now) and client.delete_images(space, app_id, session["id"]):
                    client.delete_session(space, app_id, session["id"])
            except Exception:
                pass


def _is_leftover(session: dict, now: float) -> bool:
    updated = session["updated"]   # 平台沒有給時間時是 0。不知道多舊，所以不刪
    return session["id"].startswith(PAGE_PREFIX) and bool(updated) and now - updated >= OLD_SECONDS
