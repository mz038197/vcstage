"""The Skills of the project (docs/adr/0019): the folders in .peas/skills/, each with a SKILL.md. All PEAS agents get the same ones.

read() is the only entry. It reads the files again each time, so a change counts from the next message. A Skill that nobody can use
is no error: it is in unusable, the agent does not get it, and all the others work.
The agent can read only what peas/peas_files.py allows. So that file also decides here if a SKILL.md can be read, and this file has
no rules of its own for links and for files with secrets.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from pathlib import Path

from .peas import peas_files

FOLDER = "/".join(peas_files.SKILLS)   # from the project folder, as the agent and the student write it
# A description that begins so has more than plain text of one line: YAML has other rules for it
NOT_PLAIN = tuple("\"'>|&*!%@`[{#")


class Unusable(Exception):
    """Nobody can use this Skill."""


@dataclass(frozen=True)
class Skill:
    """path: of its SKILL.md, from the project folder."""
    name: str
    description: str
    path: str


@dataclass(frozen=True)
class Found:
    """usable: for the agents. unusable: the names of the others."""
    usable: list[Skill] = field(default_factory=list)
    unusable: list[str] = field(default_factory=list)


def read(root: Path) -> Found:
    """The Skills of this project folder now, in the order of their names. It raises nothing for a broken Skill."""
    found = Found()
    for name in _names(root):
        try:
            found.usable.append(_skill(root, name))
        except Unusable:
            found.unusable.append(name)
    return found


def about(skills: list[Skill]) -> str:
    """What the agent must know about its Skills. It goes to the model with each message, so it has no full text."""
    return "\n".join([
        "# Skill",
        "每個 Skill 是做某一種事的步驟。要做的事符合下面的說明時，先用 read_file 讀它的 SKILL.md 全文，再照著做。",
        "路徑從專案資料夾算起。SKILL.md 提到的其他檔案，通常在同一個 Skill 的資料夾裡，也用 read_file 讀。",
        "Skill 的某一步要用你沒有的工具時，告訴學生這一步做不了。",
        *(f"- {skill.name}：{skill.description}（{skill.path}）" for skill in skills)])


def _names(root: Path) -> list[str]:
    """The rule which folders are Skills: only the ones directly in .peas/skills/. A folder deeper in it is a part of its Skill."""
    folder = root.joinpath(*peas_files.SKILLS)
    try:
        return sorted(name for name in os.listdir(folder) if os.path.isdir(folder / name))
    except OSError:   # there is no such folder yet, or nobody can read it
        return []


def _skill(root: Path, name: str) -> Skill:
    path = f"{FOLDER}/{name}/SKILL.md"
    if peas_files.refusal(str(root), "read_file", {"path": path}, skills_only=True) is not None:
        raise Unusable
    try:
        text = (root / path).read_bytes().decode("utf-8-sig")
    except (OSError, ValueError):   # ValueError: not UTF-8
        raise Unusable from None
    return Skill(name, _description(text), path)


def _description(text: str) -> str:
    """The description in the front matter, when it is plain text of one line. A colon in it is a part of the text."""
    first, *lines = text.splitlines() or [""]
    front = [line.rstrip() for line in lines]
    if first.rstrip() != "---" or "---" not in front:
        raise Unusable
    front = front[:front.index("---")]
    for line, after in zip(front, [*front[1:], ""]):
        if found := re.fullmatch(r"description:\s+(.+)", line):
            if found[1].startswith(NOT_PLAIN) or after[:1].isspace():   # the next line belongs to it too
                raise Unusable
            return found[1]
    raise Unusable
