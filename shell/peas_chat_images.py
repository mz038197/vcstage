"""The files of the 圖片 in a Session of a PEAS agent (docs/adr/0014): .vcstage/peas/chats/<agent>/<id>.images/<a new name>.jpg,
next to the chat file <id>.jsonl. Only VCStage writes them. The program gets their paths, and peas-agent-core keeps these paths in
the chat file. They start at the project folder, so the images are still there after the student moves the project.

A 網頁提問 has no chat file (docs/adr/0022). Its images are in .vcstage/peas/page-images/<agent>/<id>.images/, only until it ends.

A path in the chat file opens only an image that VCStage itself could have written for this Session, and never through a link.
"""

from __future__ import annotations

import re
import shutil
import time
import uuid
from contextlib import suppress
from pathlib import Path
from typing import Iterable, Sequence

from .agent_list import with_file
from .chat_images import LARGEST, Image, read

ENDS = {"image/jpeg": ".jpg", "image/png": ".png", "image/webp": ".webp"}   # peas-agent-core knows the format from it
KINDS = {end: mime_type for mime_type, end in ENDS.items()}
NAME = re.compile(r"[0-9a-f]{16}(\.jpg|\.png|\.webp)")

OLD_SECONDS = 10 * 60   # longer than a 網頁提問 can take (page_question.TIME_LIMIT)


def folder(chat: Path) -> Path:
    return chat.with_suffix(".images")


def of_page(root: Path, agent: str, id: str) -> Path:
    """For the functions here: where the chat file of this 網頁提問 would be. Nobody writes that file."""
    return root / ".vcstage" / "peas" / "page-images" / agent / f"{id}.jsonl"


def in_project(chat: Path, name: str) -> str:
    """The path that the program gets for this image."""
    return (folder(chat) / name).relative_to(chat.parents[4]).as_posix()   # chats or page-images, peas, .vcstage and the project


def save(chat: Path, images: Sequence[Image]) -> list[str]:
    """Write the images of a new message: their paths, or an OSError. Then keep_only() removes the ones that are written."""
    if not images:
        return []
    if _is_link(folder(chat)):
        folder(chat).unlink()
    folder(chat).mkdir(parents=True, exist_ok=True)
    paths = []   # short names: Windows limits a path
    for image in images:
        name = uuid.uuid4().hex[:16] + ENDS[image.mime_type]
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


def remove_left_of_pages(root: Path) -> None:
    """VCStage starts: the images of each 網頁提問 that a crash left. The new ones stay, because another VCStage can have the same
    project open. When one cannot go, the next start tries again."""
    for left in root.glob(".vcstage/peas/page-images/*/*.images"):
        with suppress(OSError):
            if time.time() - left.stat().st_mtime >= OLD_SECONDS:
                remove(left.with_suffix(".jsonl"))


def _is_link(path: Path) -> bool:
    """Also a junction of Windows, which is_symlink() does not know."""
    return path.resolve() != path.parent.resolve() / path.name
