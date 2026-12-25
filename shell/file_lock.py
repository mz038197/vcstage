"""The lock of a file in .vcstage/, so that two VCStage with the same project folder do not do the same work.

This file must not import mcp: the stage and the 確認視窗 must open also when the tool port cannot start.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import IO


class AlreadyOpen(Exception):
    """Another program has the lock, most often a VCStage with the same project folder. The text is for the student."""


def take_lock(path: Path, why: str = "同一個資料夾已經開著另一個 VCStage。") -> IO:
    """The open lock file. The system frees the lock when this process ends, also after a crash. why: the text of AlreadyOpen."""
    lock = path.open("a+b")
    try:
        if os.name == "nt":
            import msvcrt
            lock.seek(0)   # each process must lock the same byte
            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except (PermissionError, BlockingIOError) as error:
        lock.close()
        raise AlreadyOpen(why) from error
    except BaseException:
        lock.close()
        raise
    return lock
