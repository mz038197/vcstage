"""The files of the 圖片 in a Session of a PEAS agent (docs/adr/0014): .vcstage/peas/chats/<agent>/<id>.images/<a new name>.jpg,
next to the chat file <id>.jsonl. Only VCStage writes them. The program gets their paths, and peas-agent-core keeps these paths in
the chat file. They start at the project folder, so the images are still there after the student moves the project.

A command of an agent can change the chat file and the folder. So a path from there opens only a file that VCStage itself
could have written for this Session, and no link leads to another place.
"""

from __future__ import annotations

import re
import shutil
import uuid
from contextlib import suppress
from pathlib import Path
from typing import Iterable, Sequence

from .agent_list import with_file
from .chat_images import LARGEST, Image, read

ENDS = {"image/jpeg": ".jpg", "image/png": ".png", "image/webp": ".webp"}   # peas-agent-core knows the format from it
KINDS = {end: mime_type for mime_type, end in ENDS.items()}
NAME = re.compile(r"[0-9a-f]{32}(\.jpg|\.png|\.webp)")


def folder(chat: Path) -> Path:
    return chat.with_suffix(".images")


def in_project(chat: Path, name: str) -> str:
    """The path that the program gets for this image."""
    return (folder(chat) / name).relative_to(chat.parents[4]).as_posix()   # chats, peas, .vcstage and the project are above


def save(chat: Path, images: Sequence[Image]) -> list[str]:
    """Write the images of a new message: their paths, or an OSError. Then keep_only() removes the ones that are written."""
    if not images:
        return []
    if _is_link(folder(chat)):
        folder(chat).unlink()
    folder(chat).mkdir(parents=True, exist_ok=True)
    paths = []
    for image in images:
        name = uuid.uuid4().hex + ENDS[image.mime_type]
        (folder(chat) / name).write_bytes(image.data)
        paths.append(in_project(chat, name))
    return paths


def for_screen(chat: Path, path) -> dict | None:
    """The image at a path of the chat file, or None when nobody can read it, or when it is not of this Session."""
    name = path.rpartition("/")[2] if isinstance(path, str) else ""
    kind = NAME.fullmatch(name)
    if not kind or path != in_project(chat, name):
        return None
    file = folder(chat) / name
    try:
        if _is_link(folder(chat)) or _is_link(file) or file.stat().st_size > LARGEST:
            return None
        image = read(KINDS[kind[1]], with_file(file.read_bytes))
    except OSError:
        return None
    return image and image.for_json()


def keep_only(chat: Path, paths: Iterable) -> None:
    """Remove each image that no message has. It can raise an OSError."""
    if not folder(chat).exists() or _is_link(folder(chat)):
        return
    kept = [path for path in paths if isinstance(path, str)]
    for file in list(folder(chat).iterdir()):
        if NAME.fullmatch(file.name) and in_project(chat, file.name) not in kept:
            with_file(lambda: file.unlink(missing_ok=True))
    with suppress(OSError):   # not empty
        folder(chat).rmdir()


def remove(chat: Path) -> None:
    """All images of this Session. It can raise an OSError."""
    if _is_link(folder(chat)):
        folder(chat).unlink()   # only the link
    elif folder(chat).exists():
        with_file(lambda: shutil.rmtree(folder(chat)))


def _is_link(path: Path) -> bool:
    """Also a junction of Windows, which is_symlink() does not know."""
    return path.resolve() != path.parent.resolve() / path.name
