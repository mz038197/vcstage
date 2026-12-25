"""The Sessions of the PEAS agents on this computer (docs/adr/0014), in .vcstage/peas/chats/<the file of the agent>/:

    <id>.jsonl   what the agent remembers. Only peas-agent-core writes it, and it always replaces the whole file. It keeps
                 all messages: the summary of a long chat is only in the first line, for the model
    <id>.json    what only VCStage knows: the name, and what VCStage itself said in a reply. PEAS never opens it

So no file has two writers, and what the student reads is what the agent remembers, also after a crash.
"""

from __future__ import annotations

import json
import re
import time
from pathlib import Path

from .agent_files import read_json, write_json
from .agent_list import with_file
from .mitac import session_list, without_note

ID = re.compile(r"[0-9a-f]{32}")   # it becomes a part of a path


def chat_file(folder: Path, id: str) -> Path | None:
    """The file of this Session, or None when there is no such Session."""
    file = folder / f"{id}.jsonl"
    return file if ID.fullmatch(id) and (file.exists() or about(file).exists()) else None


def about(file: Path) -> Path:
    return file.with_suffix(".json")


def read_about(file: Path) -> dict | None:
    return read_json(about(file), lambda data: isinstance(data.get("name"), str) and isinstance(data.get("notes", {}), dict))


def create(file: Path, name: str) -> None:
    write_json(about(file), {"name": name, "created": time.time()})


def listed(folder: Path) -> list[dict]:
    """mitac.session_list() of one agent."""
    found = []
    for id in sorted({path.stem for path in (folder.iterdir() if folder.is_dir() else ()) if path.suffix in (".jsonl", ".json")}):
        file = folder / f"{id}.jsonl"
        known = read_about(file)
        found.append({"id": id, "sessionName": known["name"],
                      "lastUpdateTime": (file if file.exists() else about(file)).stat().st_mtime})
    return session_list(found)


def messages(file: Path) -> list[dict]:
    """The 對話記錄, as mitac.chat_history(): [{"role": "user" | "agent", "text"}]. One reply is one message."""
    known, turns = read_about(file) or {}, []   # turns: (the text of the student, the texts of the agent)
    for row in read_rows(file):
        if row.get("role") == "user":
            turns.append((without_note(row["content"]), []))
        elif row.get("role") == "assistant" and row["content"] and turns:
            turns[-1][1].append(row["content"])
    out = []
    for number, (asked, said) in enumerate(turns, start=1):
        said += filter(None, [known.get("notes", {}).get(str(number))])
        out += [{"role": role, "text": text} for role, text in (("user", asked.strip()), ("agent", "\n\n".join(said).strip())) if text]
    return out


def add_note(file: Path, note: str) -> None:
    """VCStage itself said this at the end of the newest reply. The agent does not know it."""
    known = read_about(file)
    if known:
        turns = sum(row.get("role") == "user" for row in read_rows(file))
        write_json(about(file), {**known, "notes": {**known.get("notes", {}), str(turns): note}})


def read_rows(file: Path) -> list[dict]:
    try:
        data = with_file(file.read_bytes)   # fast: on Windows, PEAS cannot replace the file at this moment
    except FileNotFoundError:   # nobody got an answer yet
        return []
    return [json.loads(line) for line in data.decode("utf-8").split("\n") if line.strip()]
