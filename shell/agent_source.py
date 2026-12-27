"""The agent 來源: where the agents of this project run, Agent Builder or PEAS (docs/adr/0014).

The choice is in agent-source.json, next to agents.json and in git, so the members of a group use the same one. A project
without the file uses Agent Builder. Read the file again for each use: a git pull can change it while VCStage runs.
A change of the source changes only this file. This module knows nothing about HTTP.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from .agent_list import replace_file, with_file
from .agent_work import Stop

AGENT_BUILDER, PEAS = "agent_builder", "peas"
FILE = "agent-source.json"
# What the right side shows for each source. The screen asks for these words (sourceHas in util.js), never for the source.
FEATURES = {
    AGENT_BUILDER: ("login", "space", "agent_list", "tool_links", "images"),
    # login: step 1 has the login. space: the project has a Space. agent_list: step 2 has the list, and the 確認視窗 opens.
    # tool_links: step 3 has the tools of the Space
    # images: the student can send 圖片 in the chat
    # router_link: step 3 has vans-mcp, with 連結 and 撤銷 (router_link.py)
    PEAS: ("agent_list", "router_link", "images"),
}


@dataclass(frozen=True)
class Chosen:
    id: str
    problem: str | None = None   # why nobody knows what the project chose. Then it is Agent Builder


def path(root: Path) -> Path:
    return root / FILE


def load(root: Path) -> Chosen:
    try:
        data = json.loads(with_file(path(root).read_bytes).decode("utf-8-sig"))
    except FileNotFoundError:
        return Chosen(AGENT_BUILDER)
    except (OSError, ValueError, RecursionError):   # bad JSON, a git conflict and bad UTF-8 are each a ValueError
        data = None
    found = data.get("source") if isinstance(data, dict) else None
    if isinstance(found, str) and found in FEATURES:
        return Chosen(found)
    return Chosen(AGENT_BUILDER, f"看不懂 {FILE}，所以先用 Agent Builder。請再選一次。")


def check(source: str, closed: dict[str, str]) -> None:
    """Raises a Stop when nobody can choose this source now. closed: these sources, and why."""
    if source not in FEATURES:
        raise Stop("no_such_source", "沒有這種 agent 來源。請再選一次。")
    if source in closed:
        raise Stop("source_closed", closed[source])


def choose(root: Path, source: str, closed: dict[str, str]) -> None:
    """Write the choice of the student."""
    check(source, closed)
    if load(root) == Chosen(source):
        return
    try:
        replace_file(path(root), (json.dumps({"source": source}, indent=2) + "\n").encode("utf-8"))
    except OSError as error:
        raise Stop("not_written", f"寫不了 {FILE}（{error.strerror}）。請關掉正在使用這個檔案的程式，再試一次。")


def for_screen(chosen: Chosen, closed: dict[str, str]) -> dict:
    """The part "source" of /api/status."""
    return {"id": chosen.id, "features": list(FEATURES[chosen.id]), "problem": chosen.problem, "closed": closed}
