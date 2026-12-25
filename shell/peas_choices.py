"""What the student chose for one PEAS agent: agents/<file>.peas.json, in git (docs/adr/0014).

    {"model": "<a model id of the router>"}

A key that is not there means no choice. Each key belongs to the part of VCStage that knows it: "model" is of peas_model.py.
"""

from __future__ import annotations

import json
import threading
from pathlib import Path

from .agent_files import with_file, write_json
from .agent_work import Stop

EXTRA = ".peas.json"
LOCK = threading.Lock()   # between the read and the write of a change


def extra_path(root: Path, file: str) -> Path:
    return root / "agents" / (file + EXTRA)


def broken(file: str) -> Stop:
    return Stop("choices_broken", f"讀不懂 agents/{file}{EXTRA}，所以不知道你替這個 agent 選了什麼。請 Coding Agent 修好它。")


def read(root: Path, file: str) -> dict:
    """The choices, or {} without the file. A file that nobody can read raises a Stop: its choices are not "no choice"."""
    try:
        data = json.loads(with_file(extra_path(root, file).read_bytes).decode("utf-8-sig"))
    except FileNotFoundError:
        return {}
    except OSError:
        raise Stop("not_written", f"讀不了 agents/{file}{EXTRA}。請關掉正在使用它的程式，再試一次。") from None
    except (ValueError, RecursionError):   # bad JSON and bad UTF-8 are both a ValueError
        raise broken(file) from None
    if not isinstance(data, dict):
        raise broken(file)
    return data


def change(root: Path, file: str, changes: dict) -> None:
    """Write these keys, and keep all others. None takes the key away. Raises a Stop and writes nothing when nobody can read
    the file, and an OSError when nobody can write it."""
    with LOCK:
        data = {**read(root, file), **changes}
        write_json(extra_path(root, file), {key: value for key, value in data.items() if value is not None})
