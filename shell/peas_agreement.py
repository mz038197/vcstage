"""The student agreed on this computer that one PEAS agent uses 這台電腦 (docs/adr/0014). peas_tools.py asks for each message.

    .vcstage/peas-agreed.json   {file of the agent: a seal}. Not in git
    KEY_FILE                    a random key of this user on this computer, outside the project. It makes the seals

The seal is for one agent in one project folder. So a line that somebody writes into the file, the line of another agent and a
copy of the project on another computer are no agreement. Only the 確認視窗 calls give().

The limit: a program that runs as the student can read the key and make a seal. Such a program can do without the agent
all that the agent could do.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import secrets
import threading
from pathlib import Path

from .agent_files import read_json, write_json

KEY_FILE = Path.home() / ".vcstage" / "agreement.key"
LOCK = threading.Lock()


def path(root: Path) -> Path:
    return root / ".vcstage" / "peas-agreed.json"


def has(root: Path, file: str) -> bool:
    """Did the student agree here? Without an answer: no."""
    try:
        seal, key = _read(root).get(file), KEY_FILE.read_bytes()
    except OSError:
        return False
    return isinstance(seal, str) and len(key) == 32 and hmac.compare_digest(seal.encode(), _seal(key, root, file).encode())


def give(root: Path, file: str) -> None:
    """The student agreed. An OSError: it is not written."""
    with LOCK:
        write_json(path(root), {**_read(root), file: _seal(_key(), root, file)})


def forget(root: Path, file: str) -> None:
    """The agent goes away. An OSError: the agreement is still there."""
    with LOCK:
        agreed = _read(root)
        if agreed.pop(file, None) is not None:
            write_json(path(root), agreed)


def _read(root: Path) -> dict:
    return read_json(path(root), lambda _data: True) or {}


def _key() -> bytes:
    """The key of this computer. The first agreement makes it, and so does one after somebody broke the file."""
    try:
        key = KEY_FILE.read_bytes()
        if len(key) == 32:
            return key
    except FileNotFoundError:
        pass
    key = secrets.token_bytes(32)
    KEY_FILE.parent.mkdir(parents=True, exist_ok=True)
    with open(os.open(KEY_FILE, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | getattr(os, "O_BINARY", 0), 0o600), "wb") as new:
        new.write(key)
    return key


def _seal(key: bytes, root: Path, file: str) -> str:
    words = json.dumps([os.path.normcase(os.path.realpath(root)), file])
    return hmac.new(key, words.encode(), hashlib.sha256).hexdigest()
