"""The Sessions of the PEAS agents on this computer (docs/adr/0014), in .vcstage/peas/chats/<the file of the agent>/:

    <id>.jsonl   what the agent remembers. Only peas-agent-core writes it, and it always replaces the whole file. It keeps
                 all messages: the summary of a long chat is only in the first line, for the model
    <id>.images/ the 圖片 that the student sent. Only VCStage writes them (shell/peas_chat_images.py)
    <id>.json    what only VCStage knows: the name, and what VCStage itself said in a reply. PEAS never opens it

So no file has two writers, and what the student reads is what the agent remembers, also after a crash.

Another VCStage can have the same project open. So a reply holds the lock of its chat, from before the read until after the last
write, and 刪除 needs that lock too: .vcstage/peas/chat-locks/<id>.lock. The system frees it when VCStage ends, also after a
crash. The PEAS program ends then too, but possibly a moment later. When it saves in that moment, it can only be the reply that
the crash cut off: it is in the chat, or the next reply writes over it. No reply that the student got to its end is lost.
"""

from __future__ import annotations

import json
import re
import time
from contextlib import contextmanager, suppress
from pathlib import Path
from typing import IO, Iterator

from . import peas_chat_images
from .agent_files import read_json, write_json
from .agent_list import RETRY_SECONDS, with_file
from .file_lock import AlreadyOpen, take_lock
from .mitac import MitacError, session_list, without_note

ID = re.compile(r"[0-9a-f]{32}")   # it becomes a part of a path
NO_NAME = "（讀不到名稱的對話）"
IN_USE = "讀不了或寫不了這個對話的檔案。請關掉正在使用 .vcstage 資料夾的程式，再試一次。"
BROKEN = ("這個對話的檔案壞了，所以不能打開，也不能接著聊。VCStage 沒有改它，它還在 .vcstage/peas/chats/{folder}/{file}。"
          "其他對話照樣能用，也可以按「新對話」。")
ANSWERS_ELSEWHERE = "另一個 VCStage 視窗正在用這個對話。請等它回答完，再試一次，或按「新對話」。"


class InUse(MitacError):
    """Another VCStage has the lock."""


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
    peas_chat_images.remove(file)   # first: when it fails, the Session is still in the list, so the student can try again
    for path in (file, file.with_name(file.name + ".tmp"), about(file)):   # .tmp: a program that ended in the middle of a save
        with_file(lambda: path.unlink(missing_ok=True))


# --- one writer, also with a second VCStage


def lock(file: Path, wait: bool = True) -> IO:
    """The lock of this chat, for free(), or an InUse. It never waits for a reply, only for a short look of another program."""
    return _lock(file.parent, file.stem, wait)


def free(file: Path, held: IO) -> None:
    held.close()
    if not file.exists() and not about(file).exists():   # its id never comes back
        with suppress(OSError):
            _lock_path(file.parent, file.stem).unlink()


@contextmanager
def door(folder: Path) -> Iterator[None]:
    """For a moment, no reply of this agent starts in any VCStage."""
    held = _lock(folder, f"agent-{folder.name}")
    try:
        yield
    finally:
        held.close()


def _lock_path(folder: Path, name: str) -> Path:
    return folder.parent.parent / "chat-locks" / f"{name}.lock"   # not in the folder: 刪除 of the agent renames that one


def _lock(folder: Path, name: str, wait: bool = True) -> IO:
    path = _lock_path(folder, name)
    for seconds in (*(RETRY_SECONDS if wait else ()), None):
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            return take_lock(path)
        except AlreadyOpen as error:
            if seconds is None:
                raise InUse(ANSWERS_ELSEWHERE) from error
        except OSError as error:
            if seconds is None:
                raise MitacError(IN_USE) from error
        time.sleep(seconds)


# --- the list and the messages


def files_in(folder: Path) -> list[Path]:
    """All chats of one agent, also the hidden ones."""
    try:
        ids = {path.stem for path in folder.iterdir() if path.suffix in (".jsonl", ".json") and ID.fullmatch(path.stem)}
    except FileNotFoundError:   # nobody chatted with it yet
        return []
    except OSError as error:
        raise MitacError(IN_USE) from error
    return [folder / f"{id}.jsonl" for id in sorted(ids)]


def listed(folder: Path) -> list[dict]:
    """mitac.session_list() of one agent. A broken chat is in it too: the student must know that it is there."""
    files = files_in(folder)
    for file in filter(is_hidden, files):   # from before a crash, or a reply still runs. That one has the lock
        with suppress(MitacError, OSError):   # the next call tries again
            held = lock(file, wait=False)
            try:
                remove(file)
            finally:
                free(file, held)
    return session_list([{"id": file.stem, "sessionName": name_of(file), "lastUpdateTime": updated(file)}
                         for file in files if chat_file(folder, file.stem)])


def name_of(file: Path) -> str:
    known = read_about(file)
    if known:
        return known["name"]
    try:   # as server.py makes it
        texts = (without_note(row["content"]).strip() for row in read_rows(file) if row["role"] == "user")
        first = next(filter(None, texts), "")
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
    """The 對話記錄, as mitac.chat_history(): [{"role": "user" | "agent", "text"}]. One reply is one message.
    A message with 圖片 also has "images": [{"mime_type", "data"} | None]. None: nobody can read this one."""
    known: dict = read_about(file) or {}
    turns: list[tuple[str, list, list[str]]] = []   # (the text of the student, the paths of the images, the texts of the agent)
    for row in read_rows(file):
        if row.get("role") == "user":
            turns.append((without_note(row["content"]), image_paths(row), []))
        elif row.get("role") == "assistant" and row["content"] and turns:
            turns[-1][2].append(row["content"])
    notes, out = known.get("notes", {}), []
    for number, (asked, paths, said) in enumerate(turns, start=1):
        if str(number) in notes:
            said.append(notes[str(number)])
        images = [peas_chat_images.for_screen(file, path) for path in paths]
        if images or asked.strip():
            out.append({"role": "user", "text": asked.strip(), **({"images": images} if images else {})})
        if answer := "\n\n".join(said).strip():
            out.append({"role": "agent", "text": answer})
    return out


def image_paths(row: dict) -> list:
    """What the row of a student says about its images: one is in image_path, and more are in images. It can be no path at all."""
    images = row.get("images")
    if isinstance(images, list):
        return [one.get("path") if isinstance(one, dict) else None for one in images]
    return [row["image_path"]] if row.get("image_path") else []


def has_images(file: Path, paths: list[str]) -> bool:
    """Is the message with these new images in the chat? No, when nobody can read the chat."""
    try:
        return any(path in paths for row in read_rows(file) for path in image_paths(row))
    except MitacError:
        return False


def remove_unused_images(file: Path) -> None:
    """After a reply: the images of a message that is not in the chat. Also the ones that a crash left. It can raise a MitacError
    or an OSError, and then the next reply does it."""
    if peas_chat_images.folder(file).exists():
        peas_chat_images.keep_only(file, [path for row in read_rows(file) for path in image_paths(row)])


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
