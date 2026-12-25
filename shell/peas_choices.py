"""What the student chose for one PEAS agent: agents/<file>.peas.json, in git next to its Agent 設定 (docs/adr/0014).

One JSON object. A key that is not there has its default. This module does not know the keys: who uses one also checks it.
    model      the id of a model at the router (peas_model.py)
    my_tools   true or false: 我的工具 (peas_tools.py)
    files, commands   true or false: 這台電腦 (peas_tools.py). It also needs the agreement of the student (peas_agreement.py)
    vans_mcp   the names of the ticked tools of vans-mcp (peas_vans_mcp.py)
The Coding Agent and git can change the file too, so read it again for each use.
"""

from __future__ import annotations

import json
import threading
from pathlib import Path

from .agent_files import write_json
from .agent_list import with_file

LOCK = threading.Lock()   # one change at a time


class BadChoices(Exception):
    """The file cannot be used. The text is for the student."""

    def __init__(self, file: str, why: str):
        super().__init__(f"agents/{file}.peas.json {why}。請 Coding Agent 修好它。")


def path(root: Path, file: str) -> Path:
    return root / "agents" / f"{file}.peas.json"


def read(root: Path, file: str) -> dict:
    """The choices, {} when the student chose nothing yet, or BadChoices."""
    try:
        found = json.loads(with_file(path(root, file).read_bytes).decode("utf-8-sig"))
    except FileNotFoundError:
        return {}
    except OSError as error:
        raise BadChoices(file, f"現在讀不到（{error.strerror}）") from error
    except (ValueError, RecursionError) as error:   # bad UTF-8 too, and the marks of a git conflict
        raise BadChoices(file, "不是正確的 JSON") from error
    if not isinstance(found, dict):
        raise BadChoices(file, "的內容不是一個 JSON 物件")
    return found


def change(root: Path, file: str, changes: dict) -> None:
    """Write these keys. The other ones stay. None takes a key away. A function gets the value of now, or None, and gives the new
    one. A file that nobody can read stays as it is: BadChoices. An OSError: not written."""
    with LOCK:
        data = read(root, file)
        data.update({key: value(data.get(key)) if callable(value) else value for key, value in changes.items()})
        write_json(path(root, file), {key: value for key, value in data.items() if value is not None})
