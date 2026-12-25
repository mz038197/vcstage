"""The Sessions of the PEAS agents on this computer (docs/adr/0014), in .vcstage/peas/chats/<the file of the agent>/:

    <id>.jsonl   what the agent remembers. Only peas-agent-core writes it, and it always replaces the whole file. It keeps
                 all messages: the summary of a long chat is only in the first line, for the model
    <id>.json    what only VCStage knows: the name, and what VCStage itself said in a reply. PEAS never opens it

So no file has two writers, and what the student reads is what the agent remembers, also after a crash.
"""

from __future__ import annotations

import json
import re
from contextlib import suppress
from pathlib import Path

from .agent_files import read_json, write_json
from .agent_list import with_file
from .mitac import MitacError, session_list, without_note

ID = re.compile(r"[0-9a-f]{32}")   # it becomes a part of a path
NO_NAME = "（讀不到名稱的對話）"
IN_USE = "讀不了或寫不了這個對話的檔案。請關掉正在使用 .vcstage 資料夾的程式，再試一次。"
BROKEN = ("這個對話的檔案壞了，所以不能打開，也不能接著聊。VCStage 沒有改它，它還在 .vcstage/peas/chats/{folder}/{file}。"
          "其他對話照樣能用，也可以按「新對話」。")


def chat_file(folder: Path, id: str) -> Path | None:
    """The file of this Session, or None when there is no such Session."""
    file = folder / f"{id}.jsonl"
    return file if ID.fullmatch(id) and (file.exists() or about(file).exists()) and not is_hidden(file) else None


def about(file: Path) -> Path:
    return file.with_suffix(".json")


def read_about(file: Path) -> dict | None:
    """None: it is missing or broken. Then the chat still works, without its name and its notes."""
    try:
        return read_json(about(file), is_good)
    except OSError:   # another program uses it
        return None


def is_good(data: dict) -> bool:
    notes = data.get("notes", {})
    return isinstance(data.get("name"), str) and isinstance(notes, dict) and all(isinstance(note, str) for note in notes.values())


def create(file: Path, name: str) -> None:
    write_json(about(file), {"name": name})


def hide(file: Path) -> None:
    """刪除 while a reply still runs. PEAS can write its file again until the reply ends, so the mark stays until remove()."""
    write_json(about(file), {"name": "", "deleted": True})


def is_hidden(file: Path) -> bool:
    return bool((read_about(file) or {}).get("deleted"))


def remove(file: Path) -> None:
    for path in (file, file.with_name(file.name + ".tmp"), about(file)):   # .tmp: a program that ended in the middle of a save
        with_file(lambda: path.unlink(missing_ok=True))


def listed(folder: Path, in_use: set[Path]) -> list[dict]:
    """mitac.session_list() of one agent. A broken chat is in it too: the student must know that it is there.
    in_use: the hidden files that a reply can still write. The other hidden ones are from before a crash, so they go now."""
    try:
        ids = {path.stem for path in folder.iterdir() if path.suffix in (".jsonl", ".json") and ID.fullmatch(path.stem)}
    except FileNotFoundError:   # nobody chatted with it yet
        return []
    except OSError as error:
        raise MitacError(IN_USE) from error
    files = [folder / f"{id}.jsonl" for id in sorted(ids)]
    for file in filter(is_hidden, files):
        if file not in in_use:
            with suppress(OSError):   # the next call tries again
                remove(file)
    return session_list([{"id": file.stem, "sessionName": name_of(file), "lastUpdateTime": updated(file)}
                         for file in files if chat_file(folder, file.stem)])


def name_of(file: Path) -> str:
    known = read_about(file)
    if known:
        return known["name"]
    try:   # as server.py makes it
        first = next((one["text"] for one in messages(file) if one["role"] == "user"), "")
    except MitacError:
        first = ""
    return " ".join(first.split())[:20] or NO_NAME


def updated(file: Path) -> float:
    for path in (file, about(file)):   # the second one: nobody got an answer yet
        try:
            return path.stat().st_mtime
        except OSError:
            pass
    return 0


def messages(file: Path) -> list[dict]:
    """The 對話記錄, as mitac.chat_history(): [{"role": "user" | "agent", "text"}]. One reply is one message."""
    known: dict = read_about(file) or {}
    turns: list[tuple[str, list[str]]] = []   # turns: (the text of the student, the texts of the agent)
    for row in read_rows(file):
        if row.get("role") == "user":
            turns.append((without_note(row["content"]), []))
        elif row.get("role") == "assistant" and row["content"] and turns:
            turns[-1][1].append(row["content"])
    notes, out = known.get("notes", {}), []
    for number, (asked, said) in enumerate(turns, start=1):
        if str(number) in notes:
            said.append(notes[str(number)])
        both = ("user", asked.strip()), ("agent", "\n\n".join(said).strip())
        out += [{"role": role, "text": text} for role, text in both if text]
    return out


def add_note(file: Path, note: str) -> None:
    """VCStage itself said this at the end of the newest reply. The agent does not know it."""
    known = read_about(file)
    if known:
        turns = sum(row.get("role") == "user" for row in read_rows(file))
        write_json(about(file), {**known, "notes": {**known.get("notes", {}), str(turns): note}})


def read_rows(file: Path) -> list[dict]:
    """The lines of peas-agent-core, or a MitacError. It is strict: peas-agent-core leaves out a line that it cannot read, and
    its next save deletes that line. So nobody may go on with such a chat."""
    try:
        data = with_file(file.read_bytes)   # fast: on Windows, PEAS cannot replace the file at this moment
    except FileNotFoundError:   # nobody got an answer yet
        return []
    except OSError as error:
        raise MitacError(IN_USE) from error
    try:
        rows = [json.loads(line) for line in data.decode("utf-8").split("\n") if line.strip()]
    except (ValueError, RecursionError):   # bad UTF-8 is a ValueError too
        rows = []
    if not rows or not is_first(rows[0]) or not all(is_message(row) for row in rows[1:]):
        raise MitacError(BROKEN.format(file=file.name, folder=file.parent.name))
    return rows[1:]


def is_first(row) -> bool:
    return isinstance(row, dict) and row.get("_type") == "metadata"


def is_message(row) -> bool:
    if not isinstance(row, dict) or row.get("role") not in ("user", "assistant", "tool"):
        return False
    if not isinstance(row.get("content"), str):
        return False
    calls = row.get("tool_calls") or []
    return isinstance(calls, list) and all(isinstance(call, dict) and isinstance(call.get("args"), dict) for call in calls)
