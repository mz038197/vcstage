"""The Skills of the project (docs/adr/0019): the folders in .peas/skills/, each with a SKILL.md. All PEAS agents get the same ones.

read() is the only entry. It reads the files again each time, so a change counts from the next message. A Skill that nobody can use
is no error: it is in unusable with the reason for the student, the agent does not get it, and all the others work.
front_matter.py reads the forms of a description.
The agent can read only what peas/peas_files.py allows. So that file also decides here if a SKILL.md can be read, and this file has
no rules of its own for links and for files with secrets.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from . import front_matter
from .peas import peas_files

FOLDER = "/".join(peas_files.SKILLS)   # from the project folder, as the agent and the student write it

# Why a Skill is broken. The student reads it after the name of the Skill
NO_FILE = "資料夾裡沒有 SKILL.md"
CANNOT_OPEN = "打不開 SKILL.md"
PRIVATE_KEY = "SKILL.md 裡有私密金鑰，請把它拿掉"
NOT_UTF8 = "SKILL.md 不是 UTF-8，請用 UTF-8 重新存檔"
NO_DESCRIPTION = "SKILL.md 開頭沒有說明（description）"
NOT_CLEAR = "看不懂 SKILL.md 的說明（description），請檢查引號和縮排"
LINK_OUT = f"連到 {FOLDER}/ 外面"
# peas-agent-core refuses each message when its system prompt and the message have more than 50,000 characters, and it does not say
# which Skill is too long. So there is a limit for one Skill, and one for all of them that leaves room for the rest
MOST, MOST_TOGETHER = 20_000, 40_000
TOO_LONG = f"每則訊息要帶的字超過 {MOST:,} 字，請改短，或拿掉 always: true"
TOO_LONG_TOGETHER = f"和前面的 Skill 加起來超過 {MOST_TOGETHER:,} 字，請改短，或拿掉 always: true"


class Unusable(Exception):
    """Nobody can use this Skill. The text is the reason for the student."""


@dataclass(frozen=True)
class Skill:
    """path: of its SKILL.md, from the project folder. always: the text after the front matter when the agent gets it with each
    message (always: true), or None when it reads the file itself."""
    name: str
    description: str
    path: str
    always: str | None = None

    @property
    def length(self) -> int:
        """How much of its text goes to the model with each message."""
        return len(self.description if self.always is None else self.always)


@dataclass(frozen=True)
class Broken:
    """reason: one of the texts above."""
    name: str
    reason: str


@dataclass(frozen=True)
class Found:
    """usable: for the agents. unusable: the others, for the student."""
    usable: list[Skill] = field(default_factory=list)
    unusable: list[Broken] = field(default_factory=list)


def read(root: Path) -> Found:
    """The Skills of this project folder now, in the order of their names. It raises nothing for a broken Skill."""
    found, together = Found(), 0
    for name in _names(root):
        try:
            skill = _skill(root, name)
            if skill.length > MOST:
                raise Unusable(TOO_LONG)
            if together + skill.length > MOST_TOGETHER:
                raise Unusable(TOO_LONG_TOGETHER)
            together += skill.length
            found.usable.append(skill)
        except Unusable as unusable:
            found.unusable.append(Broken(name, str(unusable)))
    return found


def about(skills: list[Skill]) -> str:
    """What the agent must know about its Skills. It goes to the model with each message, so only an always: true Skill has its
    full text here."""
    listed, always = [one for one in skills if one.always is None], [one for one in skills if one.always is not None]
    lines = [
        "# Skill",
        "每個 Skill 是做某一種事的步驟。",
        "路徑從專案資料夾算起。SKILL.md 提到的其他檔案，通常在同一個 Skill 的資料夾裡，也用 read_file 讀。",
        "read_file 沒有寫 limit 時，一次最多給 200 行，也不會說後面還有。拿到的行數和上限一樣時，用 offset 從下一行接著讀，"
        "直到拿到的比上限少，再照著做。SKILL.md 和其他檔案都一樣。",
        "Skill 的某一步要用你沒有的工具時，告訴學生這一步做不了。"]
    if listed:
        lines.append("要做的事符合下面的說明時，先用 read_file 讀它的 SKILL.md 全文，再照著做。")
        lines += [f"- {skill.name}：{_in_the_list(skill.description)}（{skill.path}）" for skill in listed]
    for skill in always:
        lines += ["", f"## 每次都要照著做的 Skill：{skill.name}（{skill.path}）", "下面是它的全文，不用再讀 SKILL.md。", "", skill.always]
    return "\n".join(lines)


def _in_the_list(description: str) -> str:
    """More lines of a description stay under the name of their Skill."""
    return description.replace("\n", "\n  ")


def _names(root: Path) -> list[str]:
    """The rule which folders are Skills: only the ones directly in .peas/skills/. A folder deeper in it is a part of its Skill.
    A link to a folder that is not there any more counts too, so that the student sees why it does not work."""
    folder = root.joinpath(*peas_files.SKILLS)
    try:
        return sorted(name for name in os.listdir(folder) if os.path.isdir(folder / name) or not os.path.exists(folder / name))
    except OSError:   # there is no such folder yet, or nobody can read it
        return []


def _skill(root: Path, name: str) -> Skill:
    """Only description and always count. So disable-model-invocation changes nothing here: in VCStage, nobody can call a Skill by
    its name, and the Skill would be of no use."""
    path = f"{FOLDER}/{name}/SKILL.md"
    _check(root, path)   # before the read: the text of an always: true Skill goes to the agent
    try:
        text = (root / path).read_bytes().decode("utf-8-sig")
    except OSError:
        raise Unusable(CANNOT_OPEN) from None
    except UnicodeDecodeError:
        raise Unusable(NOT_UTF8) from None
    front, steps = front_matter.split(text)
    return Skill(name, _description(front), path, steps.strip("\n") if _is_always(front) else None)


def _check(root: Path, path: str) -> None:
    """Unusable when the agent itself could not read this SKILL.md. A Skill that leads out is broken by the same limit, so this only
    gives the reason. To allow such a Skill, the limit in peas_files.py would have to change too."""
    refused = peas_files.why(str(root), "read_file", {"path": path}, skills_only=True)
    if refused is None:
        return
    try:
        if peas_files.leads_out_of_the_skills(str(root), path):   # first: it is the reason, whatever is there
            raise Unusable(LINK_OUT)
    except (OSError, ValueError, RuntimeError):   # for example links in a circle
        raise Unusable(CANNOT_OPEN) from None
    if isinstance(refused, peas_files.NoFile):
        raise Unusable(NO_FILE)
    raise Unusable(PRIVATE_KEY if isinstance(refused, peas_files.PrivateKey) else CANNOT_OPEN)


def _description(front: list[str]) -> str:
    try:
        found = front_matter.value(front, "description")
    except front_matter.NotClear:
        raise Unusable(NOT_CLEAR) from None
    if not found:
        raise Unusable(NO_DESCRIPTION)
    return found


def _is_always(front: list[str]) -> bool:
    try:
        return front_matter.value(front, "always").lower() == "true"   # as peas-agent-skills
    except front_matter.NotClear:
        return False
