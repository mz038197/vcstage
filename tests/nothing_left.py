"""After each test, find a reply, a page question, a thread, or shared settings that the test left."""

import sys
import threading
import time

WAIT_SECONDS = 1.0     # a thread often ends a little later
CLEAN_SECONDS = 12.0   # a silent fake platform ends a reply in about 10 seconds

_held = {"reply": None, "stream": None}


def snapshot() -> dict:
    """Shared settings and threads before the other fixtures of this test."""
    server = sys.modules.get("shell.server")
    saved = {"threads": _thread_ids(), "server": server}
    if not server:
        return saved
    from shell import page_question
    saved.update(state=dict(vars(server.STATE)), root=server.ROOT, env=server.ENV_FILE,
                 agents=server.AGENTS_FILE, hint=server.PAGE_HINT, lock=page_question.IN_PROGRESS.locked())
    return saved


def remember() -> None:
    """Keep the reply that is still open after the fixtures of the test. Restore puts STATE.reply back later."""
    server = sys.modules.get("shell.server")
    reply = server.STATE.reply if server else None
    _held["reply"], _held["stream"] = reply, reply[1] if reply else None


def wait_and_find(saved: dict) -> list[str]:
    """Wait at most WAIT_SECONDS, then say what is still left."""
    end = time.monotonic() + WAIT_SECONDS
    while True:
        found = find(saved)
        if not found or time.monotonic() >= end:
            return found
        time.sleep(0.05)


def find(saved: dict) -> list[str]:
    found = []
    server = sys.modules.get("shell.server") or saved.get("server")
    stream = _held["stream"]
    if stream is not None and hasattr(stream, "closed") and not stream.closed:
        found.append("回覆還開著")
    elif server and server.STATE.reply is not None:
        found.append("回覆還開著")
    extra = [thread for thread in threading.enumerate()
             if thread.ident not in saved["threads"] and thread.is_alive()]
    if extra:
        names = "、".join(thread.name for thread in extra)
        if any(thread.name == "page-question-cleanup" for thread in extra):
            found.append(f"背景執行緒還活著（網頁提問清理：{names}）")
        elif stream is not None or _held["reply"] is not None:
            found.append(f"回覆的執行緒還活著（{names}）")
        else:
            found.append(f"背景執行緒還活著（{names}）")
    if not server:
        return found
    from shell import page_question
    if page_question.IN_PROGRESS.locked():
        found.append("網頁提問還在跑（提問的鎖還沒放開）")
    if saved.get("state") is not None:
        now = dict(vars(server.STATE))
        if now != saved["state"]:
            found.append("STATE 沒有還原")
        if server.ROOT != saved["root"]:
            found.append("ROOT 沒有還原")
        if server.ENV_FILE != saved["env"]:
            found.append("ENV_FILE 沒有還原")
        if server.AGENTS_FILE != saved["agents"]:
            found.append("AGENTS_FILE 沒有還原")
        if server.PAGE_HINT is not saved["hint"]:
            found.append("PAGE_HINT 沒有還原")
        if page_question.IN_PROGRESS.locked() != saved["lock"]:
            found.append("提問的鎖沒有還原")
    return found


def clean(saved: dict) -> None:
    """Close a reply that stayed open, then wait. Later tests can run. This does not hide a failure."""
    server = sys.modules.get("shell.server")
    stream = _held["stream"]
    if stream is None and server and server.STATE.reply is not None:
        stream = server.STATE.reply[1]
    if stream is not None and hasattr(stream, "close"):
        stream.close()
    end = time.monotonic() + CLEAN_SECONDS
    while time.monotonic() < end:
        extra = [thread for thread in threading.enumerate()
                 if thread.ident not in saved["threads"] and thread.is_alive()]
        locked = False
        if server:
            from shell import page_question
            locked = page_question.IN_PROGRESS.locked()
        if not extra and not locked:
            break
        time.sleep(0.05)
    if server and saved.get("state") is not None:
        for name in list(vars(server.STATE)):
            if name not in saved["state"]:
                delattr(server.STATE, name)
        for name, value in saved["state"].items():
            setattr(server.STATE, name, value)
        server.ROOT, server.ENV_FILE = saved["root"], saved["env"]
        server.AGENTS_FILE, server.PAGE_HINT = saved["agents"], saved["hint"]
    _held["reply"], _held["stream"] = None, None


def _thread_ids() -> set:
    return {thread.ident for thread in threading.enumerate() if thread.ident is not None}
