"""vcstage-template: its versions, which files are 範本檔案, and what a new version means for each file (docs/adr/0011)."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from packages import LOCK, PYPROJECT, Merge, merge
from repo import GitError, Stop, git, head, is_root, names, text

VERSION = "vcstage-version.json"
FOLDERS = ("shell/", ".agents/skills/")
SKILL = ".agents/skills/vcstage/"   # the project always gets the new one, because it protects the data of the student
DOCS = ".agents/skills/competition-docs/"   # a student can already have this skill from npx. The first update puts ours there
CLAUDE_DOCS = ".claude/skills/competition-docs"   # npx can put a second copy here. The update takes that copy away
FILES = {"stage/db.js", "stage/agent.js", "stage/ai.js", "SETUP.md", "tools/README.md", "agents/README.md", "pyproject.toml",
         "uv.lock", ".mcp.json", ".gitignore", ".gitattributes", ".env.example"}
DESIGN = "DESIGN.md"   # a file of the student, not a 範本檔案. An update only adds it (docs/adr/0023)
ASK_TEACHER = "所以沒有改任何檔案，請找老師幫忙。"
GET_AGAIN = "請把 vcstage-template 重新完整 clone 到新的暫存資料夾，再從那裡執行。"


def is_template_file(path: str) -> bool:
    """The table of docs/adr/0011, for a path that a version of vcstage-template has.
    The version file is also a 範本檔案, but nobody compares it: the program writes it at the end."""
    return path in FILES or path.startswith(FOLDERS)


@dataclass(frozen=True)
class Version:
    at: str           # the commit in vcstage-template
    commit: str       # the commit in vcstage, "" for the first publication
    date: str
    content: bytes    # the version file, b"" for the first publication

    def __str__(self) -> str:
        return f"{self.date}（{self.commit[:7]}）" if self.commit else f"{self.date}（第一版）"


def read_version(content: bytes) -> dict | None:
    """The version file, or None when it is broken."""
    try:
        found = json.loads(content.decode("utf-8-sig"))
        return found if isinstance(found["commit"], str) and found["commit"] and isinstance(found["date"], str) else None
    except (ValueError, KeyError, TypeError):
        return None


class Template:
    """The clone of vcstage-template that holds this program."""

    def __init__(self, folder: Path):
        self.folder = folder

    def check_ready(self, project: Path) -> None:
        """Is it the newest and complete vcstage-template, outside the project?"""
        if project == self.folder:
            raise Stop("這是專案自己的更新程式，請把最新的 vcstage-template clone 到專案外面的暫存資料夾，再從那裡執行。")
        if not is_root(self.folder) or not head(self.folder) \
                or text(git(self.folder, "rev-parse", "--is-shallow-repository")).strip() != "false":
            raise Stop(f"這一份 vcstage-template 不完整，{GET_AGAIN}")
        try:
            newest = text(git(self.folder, "ls-remote", "origin", "HEAD", settings=["credential.helper="])).split()
        except GitError as error:
            raise Stop("連不到 vcstage-template，所以沒有改任何檔案，請確認網路，再試一次。", error.detail) from error
        if newest[:1] != [head(self.folder)]:
            raise Stop(f"這一份 vcstage-template 不是最新的，{GET_AGAIN}")

    def newest(self) -> Version:
        found = self._version_at(head(self.folder))
        if found is None:
            raise Stop(f"最新的 vcstage-template 沒有版本檔，{ASK_TEACHER}")
        return found

    def first(self) -> Version:
        """The first publication (ddbaa84). It is the only one without a version file."""
        at = text(git(self.folder, "rev-list", "--max-parents=0", "HEAD")).split()[-1]
        if self._version_at(at):
            raise Stop(f"vcstage-template 裡找不到第一版，{ASK_TEACHER}")
        return Version(at, "", text(git(self.folder, "log", "-1", "--format=%cs", at)).strip(), b"")

    def find(self, commit: str) -> Version:
        """The publication of this vcstage commit."""
        for at in text(git(self.folder, "log", "--full-history", "--format=%H", "--", VERSION)).split():
            found = self._version_at(at)
            if found and found.commit == commit:
                return found
        raise Stop(f"vcstage-template 沒有你的專案寫的版本（{commit[:7]}），{ASK_TEACHER}")

    def _version_at(self, at: str) -> Version | None:
        try:
            content = git(self.folder, "show", f"{at}:{VERSION}")
        except GitError:   # this publication has no version file
            return None
        found = read_version(content)
        return found and Version(at, found["commit"], found["date"], content)

    def files(self, version: Version) -> dict[str, tuple[str, str]]:
        """The 範本檔案 of one version: path -> (mode, blob)."""
        found = {}
        for line in names(git(self.folder, "ls-tree", "-rz", version.at)):
            entry, path = line.split("\t", 1)
            mode, kind, blob = entry.split()
            if kind == "blob" and is_template_file(path):
                found[path] = (mode, blob)
        return found

    def design(self, version: Version) -> bytes | None:
        """The DESIGN.md of one version. None: this version has no such file."""
        is_there = names(git(self.folder, "ls-tree", "-z", "--name-only", version.at, "--", DESIGN))
        return git(self.folder, "show", f"{version.at}:{DESIGN}") if is_there else None

    def contents(self, blobs: set[str]) -> dict[str, bytes]:
        output, found, place = git(self.folder, "cat-file", "--batch", given="".join(f"{blob}\n" for blob in blobs).encode()), {}, 0
        while place < len(output):
            end = output.index(b"\n", place)
            blob, _kind, size = output[place:end].decode().split()
            found[blob] = output[end + 1:end + 1 + int(size)]
            place = end + 2 + int(size)
        return found


# What happens to a file. The CHANGES need no work of the Coding Agent. The WAITING files need it: it combines COMBINE,
# and it asks the student about ASK, because the two sides cannot both stay.
NEW, REPLACED, DELETED, RENEWED, KEPT = "added", "replaced", "deleted", "renewed", "kept"
COMBINE, ASK = "combine", "ask"
PACKAGES = "packages"   # the student only added packages, and we did not change the file. So it stays
CHANGES = (NEW, REPLACED, DELETED, RENEWED)
WAITING = (COMBINE, ASK)


@dataclass(frozen=True)
class File:
    """One 範本檔案 with its three versions. None: there is no such file."""
    path: str
    what: str
    old: bytes | None
    ours: bytes | None    # of the student
    new: bytes | None     # what goes into the project, with the line ends of the student
    is_program: bool = False
    why: str = ""         # why the student must choose
    packages: Merge | None = None   # for a pyproject.toml that the student changed

    def __str__(self) -> str:
        return f"{self.path}（{self.why}）" if self.why else self.path


def same(one: bytes | None, other: bytes | None) -> bool:
    """Equal, also when only the line ends differ."""
    return one == other or None not in (one, other) and unix(one) == unix(other)


def unix(content: bytes) -> bytes:
    return content if b"\0" in content else content.replace(b"\r\n", b"\n")


def is_text(content: bytes) -> bool:
    try:
        return "\0" not in content.decode("utf-8")
    except UnicodeDecodeError:
        return False


def in_the_way(project: Path, path: str) -> str | None:
    """A folder with the name of this file, or a file with the name of one of its folders."""
    place = project / path
    found = [place] if place.is_dir() else [parent for parent in place.parents
                                            if project in parent.parents and parent.is_file()]
    return found[0].relative_to(project).as_posix() if found else None


def is_name_free(project: Path, name: str) -> bool:
    """Nothing in the folder of the project has this name: no file, folder or link, also not with other upper and lower
    case. On Windows that is the same name, and a project can move from one computer to another."""
    return name.casefold() not in (there.name.casefold() for there in project.iterdir())


def why_not_combine(old: bytes | None, student: bytes | None, new: bytes | None) -> str:
    """"" when the Coding Agent can combine the two sides."""
    if new is None:
        return "新版刪掉了，但是你改過"
    if old is None:
        return "新版的新檔案，和你的檔案同名"
    if student is None:
        return "你刪掉了，但是新版改過"
    return "" if all(map(is_text, (old, student, new))) else "不是一般的文字檔，不能合併"


def with_line_ends_of(content: bytes, other: bytes | None) -> bytes:
    if other is None or b"\r\n" not in other or b"\0" in content or b"\0" in other:
        return content
    return unix(content).replace(b"\n", b"\r\n")


def what_with_packages(what: str, packages: Merge) -> tuple[str, str]:
    """Added packages alone need no work and no question, only two version limits that cannot both be true."""
    if what == KEPT:
        return PACKAGES if packages.is_only_packages and packages.kept else KEPT, ""
    if what != COMBINE:
        return what, ""
    if packages.is_only_packages:
        return (ASK, f"{packages.conflict}。其他內容都用新版，也留著你的其他套件") if packages.conflict else (REPLACED, "")
    return COMBINE, "。".join(filter(None, ("新版那一份已經加上你的套件" if packages.kept else "", packages.conflict)))


def compare(template: Template, old: Version, new: Version, project: Path) -> list[File]:
    """Each 範本檔案 that the update changes, that the student changed, or both. Also DESIGN.md when the project gets it.
    No file changes here."""
    before, after = template.files(old), template.files(new)
    contents = template.contents({blob for _mode, blob in (*before.values(), *after.values())})
    found, student_changed_pyproject, we_changed_pyproject = [], False, False
    for path in sorted(before.keys() | after.keys()):   # pyproject.toml comes before uv.lock
        old_file, new_file = (contents[side[path][1]] if path in side else None for side in (before, after))
        place = project / path
        is_folder = place.is_dir()   # the student uses the name for a folder
        blocker = in_the_way(project, path)
        student = place.read_bytes() if place.exists() and not is_folder else None
        why, packages = "", None
        if path.startswith(SKILL):
            if blocker and new_file is not None:
                raise Stop(f"專案裡的 {blocker} 擋住了 vcstage skill 的檔案，所以沒有改任何檔案，"
                           "請先讓 Coding Agent 把它移到別的名字，再試一次。")
            what = None if same(student, new_file) else RENEWED if not same(student, old_file) else \
                NEW if old_file is None else DELETED if new_file is None else REPLACED
        elif path.startswith(DOCS) and old_file is None and new_file is not None:
            if blocker:
                raise Stop(f"專案裡的 {blocker} 擋住了 competition-docs skill 的檔案，所以沒有改任何檔案，"
                           "請先讓 Coding Agent 把它移到別的名字，再試一次。")
            what = None if same(student, new_file) else NEW if student is None else REPLACED
        elif path == LOCK and new_file is not None and not blocker:
            # Nobody combines this file. finish lets uv make it again when the packages are not only ours
            if student_changed_pyproject and student is not None and not we_changed_pyproject and same(old_file, new_file):
                what = None
            else:
                what = None if same(student, new_file) and not student_changed_pyproject else \
                    NEW if student is None else REPLACED
        elif same(old_file, new_file):
            what = None if same(student, old_file) and not is_folder else KEPT
        elif is_folder:
            what = ASK if new_file is not None else None
        elif same(student, new_file):
            what = None
        elif not same(student, old_file) or blocker:
            what = ASK if why_not_combine(old_file, student, new_file) else COMBINE
        else:
            what = NEW if old_file is None else DELETED if new_file is None else REPLACED
        if path == PYPROJECT and not same(student, old_file) and not same(student, new_file):
            student_changed_pyproject, we_changed_pyproject = True, not same(old_file, new_file)
            if None not in (old_file, student, new_file):
                packages = merge(old_file, student, new_file)
                what, why = what_with_packages(what, packages)
                new_file = packages.result
        if what == ASK and not why:
            why = why_not_combine(old_file, student, new_file)
        if what:
            content = None if new_file is None else with_line_ends_of(new_file, student)
            found.append(File(path, what, old_file, student, content, path in after and after[path][0] == "100755", why,
                              packages))
    design = template.design(new) if is_name_free(project, DESIGN) else None
    if design is not None:
        found.append(File(DESIGN, NEW, None, None, design))
    if any(path.startswith(DOCS) for path in after):
        found.extend(claude_docs_to_remove(project))
    return found


def claude_docs_to_remove(project: Path) -> list[File]:
    """The second copy that npx can leave in .claude/skills/. After the update the project keeps only ours."""
    place = project / CLAUDE_DOCS
    if place.is_symlink() or place.is_file():
        student = place.read_bytes() if place.is_file() and not place.is_symlink() else None
        return [File(CLAUDE_DOCS, DELETED, None, student, None)]
    if not place.is_dir():
        return []
    found = []
    for path in sorted(place.rglob("*")):
        if path.is_file() and not path.is_symlink():
            found.append(File(path.relative_to(project).as_posix(), DELETED, None, path.read_bytes(), None))
    return found
