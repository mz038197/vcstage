"""One update, or one 恢復原本的, that is not complete: what it changed, the bytes of each file before it, and the files that still wait
for the Coding Agent or the student.

It is in the git folder of the project, so it never gets into a commit. The old bytes are there before the first file
changes. So undo() also works when the program stopped halfway.

The student can change a file after the program replaced it, and the Coding Agent combines files. Before such work goes
away, a copy goes to another folder in the git folder. Nothing deletes that folder."""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import tempfile
import time
from collections import Counter
from pathlib import Path

from packages import LOCK, PYPROJECT, Merge, find, lock, needs_same_lock, why_not_toml
from project import GITIGNORE, Project
from repo import GitError, Stop, git, head
from template import (ASK, COMBINE, DESIGN, VERSION, WAITING, File, Version, in_the_way, is_text, same, unix,
                      with_line_ends_of)

FOLDER, SAVED = "vcstage-update", "vcstage-saved"
CHANGING, STARTED, COMMITTING = "changing", "started", "committing"
COMBINED, USE_NEW, KEEP_MINE = "combined", "new", "mine"   # the answers for a file that waits
SIDES = {"old": "舊版", "mine": "學生的", "new": "新版"}   # the folders with the three contents of these files
PUBLISHED = "published.toml"   # our pyproject.toml without the packages of the student
WITH_MINE = "with-mine"        # the result of KEEP_MINE, when it is not the file from before
MARKER = re.compile(rb"^(<{7}|\|{7}|={7}|>{7})( .*)?$")


def section(title: str, items: list[str]) -> list[str]:
    return ["", f"{title}（{len(items)} 個）：", *(f"  {item}" for item in items)] if items else []


def exposed_text(exposed: list[str]) -> str:
    """The warning that a later commit can take files that hold a secret."""
    return "\n".join([*section(".gitignore 換過以後，git 不再擋住這些檔案", exposed),
                      "以後的 commit 和 push 會帶走它們。裡面有密碼或金鑰時，別人就看得到。",
                      "請告訴學生是哪些檔案，並在下一次 commit 以前，問他要不要把這些行加回 .gitignore。"] if exposed else [])


def has_change(side: bytes, old: bytes, other: bytes) -> bool:
    """Does this side already have what the other side changed in the old version? git knows it when it can combine the
    two. If not, the lines decide, and the place of a line does not count."""
    combined = combine(side, old, other)
    if combined is not None:
        return combined == unix(side)
    here, before, there = (Counter(line for line in unix(content).split(b"\n") if line.strip()) for content in (side, old, other))
    added, gone = there - before, before - there
    return bool(added or gone) and all(here[line] >= there[line] for line in added) \
        and all(here[line] <= there[line] for line in gone)


def combine(side: bytes, old: bytes, other: bytes) -> bytes | None:
    """The two sides together as git makes it, or None when both changed the same place."""
    with tempfile.TemporaryDirectory(prefix="vcstage-combine-", ignore_cleanup_errors=True) as place:
        for name, content in (("side", side), ("old", old), ("other", other)):
            (Path(place) / name).write_bytes(unix(content))
        try:
            return git(Path(place), "merge-file", "-p", "--quiet", "side", "old", "other")
        except GitError:   # the exit code is the number of places
            return None


def mark(content: bytes) -> str:
    return hashlib.sha256(unix(content)).hexdigest()


class Progress:
    def __init__(self, project: Project):
        self.project = project
        self.folder = project.git_folder() / FOLDER
        self.note = self.folder / "update.json"
        self.data = json.loads(self.note.read_text(encoding="utf-8")) if self.note.is_file() else None

    def is_open(self) -> bool:
        """False also when the commit was there and only the note was left. Then the note goes away."""
        if self.data and self.data["phase"] == COMMITTING and self._is_committed():
            self.close()
        return self.data is not None

    def _is_committed(self) -> bool:
        if head(self.project.folder) == self.data["head"]:
            return False
        if self.is_restore():   # the version file is the same as before
            return not self.project.not_committed(self.paths())
        try:
            return same(git(self.project.folder, "show", f"HEAD:{VERSION}"), self.version_file())
        except GitError:
            return False

    def is_restore(self) -> bool:
        return bool(self.data and self.data["is_restore"])

    def version_file(self) -> bytes:
        return (self.folder / "version").read_bytes()

    def begin(self, files: list[File], report: dict[str, list[str]], new: Version,
              packages: Merge | None, is_restore: bool = False) -> None:
        """Keep the bytes of these files and of the version file. Nothing in the project changes yet."""
        shutil.rmtree(self.folder, ignore_errors=True)   # from a program that stopped before it changed a file
        self.folder.mkdir(exist_ok=True)
        (self.folder / "version").write_bytes(new.content)
        if packages:
            (self.folder / PUBLISHED).write_bytes(packages.published)
        kept = []
        for number, file in enumerate([*files, File(VERSION, "", None, None, None)]):
            place = self.project.folder / file.path
            exists = place.is_file()
            if exists:
                (self.folder / f"before-{number}").write_bytes(place.read_bytes())
            known = [place.read_bytes() if exists else None, new.content if file.path == VERSION else file.new]
            with_mine = file.packages.with_mine if file.what == ASK and file.packages else None
            if with_mine is not None:
                known.append(with_mine)
                write(self.folder / WITH_MINE / file.path, with_line_ends_of(with_mine, file.ours))
            if file.what in WAITING or file.path == LOCK:
                old = file.old and with_line_ends_of(file.old, file.ours)   # so a comparison shows only real changes
                for side, content in zip(SIDES, (old, file.ours, file.new)):
                    if content is not None:
                        write(self.folder / side / file.path, content)
            # "ours": can the update have changed this file? A question changes it only after the answer
            kept.append({"path": file.path, "existed": exists, "mode": place.stat().st_mode if exists else None,
                         "new_folders": self._missing_folders(place), "what": file.what, "title": str(file),
                         "is_program": file.is_program, "ours": file.what != ASK, "answer": None,
                         "with_mine": with_mine is not None,
                         # what is in the file when nobody worked in it later
                         "known": [mark(content) for content in known if content is not None]})
        self.data = {"phase": CHANGING, "is_restore": is_restore, "branch": self.project.branch(), "head": head(self.project.folder),
                     "version": str(new), "files": kept, "report": report, "saved": [],
                     "packages": list(packages.added) if packages else []}
        self._write()

    def _missing_folders(self, place: Path) -> list[str]:
        return [parent.relative_to(self.project.folder).as_posix() for parent in place.parents
                if self.project.folder in parent.parents and not parent.exists()]

    def move_to(self, phase: str) -> None:
        self.data["phase"] = phase
        self._write()

    def _write(self) -> None:
        new = self.note.with_suffix(".new")
        with new.open("w", encoding="utf-8") as file:
            json.dump(self.data, file, ensure_ascii=False, indent=1)
            file.flush()
            os.fsync(file.fileno())
        os.replace(new, self.note)

    def paths(self) -> list[str]:
        """What the update commits. A file that the student keeps is not in it."""
        return [file["path"] for file in self._ours()
                if file["answer"] != KEEP_MINE or file["with_mine"]]

    def _ours(self) -> list[dict]:
        """The files that the update can have changed. A folder that the student made in the place of the added DESIGN.md
        is not one: it must not go away, and the files in it must not get into the commit of the update."""
        return [file for file in self.data["files"] if file["ours"]
                and not (file["path"] == DESIGN and (self.project.folder / DESIGN).is_dir())]

    def waiting(self) -> list[dict]:
        """The files that need an answer, also when they have one."""
        return [file for file in self.data["files"] if file["what"] in WAITING]

    def not_handled(self) -> dict[str, list[str]]:
        """The files without an answer, and the combined files that are not correct any more."""
        found = {COMBINE: [], ASK: []}
        for file in self.waiting():
            why = self._why_not_combined(file) if file["answer"] == COMBINED else ""
            if why or file["answer"] is None:
                found[file["what"]].append(f"{file['title']}（{why}）" if why else file["title"])
        return found

    def answered(self) -> dict[str, list[str]]:
        return {answer: [file["path"] for file in self.waiting() if file["answer"] == answer]
                for answer in (COMBINED, USE_NEW, KEEP_MINE)}

    def contents(self) -> list[str]:
        """Where the Coding Agent finds the three contents."""
        return [f"{name}：{self.folder / side}" for side, name in SIDES.items()]

    def _side(self, side: str, path: str) -> bytes | None:
        place = self.folder / side / path
        return place.read_bytes() if place.is_file() else None

    def _why_not_combined(self, file: dict) -> str:
        """"" when the file in the project can be the result."""
        place = self.project.folder / file["path"]
        if not place.is_file():
            return "檔案不見了"
        content = place.read_bytes()
        if not is_text(content):
            return "不是一般的文字檔"
        old, mine, new = (self._side(side, file["path"]) for side in SIDES)
        if same(content, mine) and not has_change(mine, old, new):
            return "內容和學生原來的一樣，少了新版的修改。學生要這樣時，選 mine（留著我的）"
        if same(content, new) and not has_change(new, old, mine):
            return "內容和新版的一樣，少了學生的修改。學生要這樣時，選 new（用新版的）"
        known = {line for side in (old, mine, new) for line in unix(side).split(b"\n")}
        left = [line for line in unix(content).split(b"\n") if MARKER.match(line) and line not in known]
        if left:
            return f"還有衝突的記號 {left[0].decode('utf-8')}"
        return why_not_toml(content) if file["path"] == PYPROJECT else ""

    def why_not(self, answer: str, file: dict) -> str:
        """Why this answer is not possible now, with the next step. "" when it is."""
        path = file["path"]
        if answer == COMBINED:
            if file["what"] == ASK:
                return f"{path} 不能合併，請讓學生選 new（用新版的）或 mine（留著我的）。"
            why = self._why_not_combined(file)
            return why and f"{path} 還沒有合併好：{why}，請改好專案裡的這個檔案，再試一次。"
        if answer == USE_NEW or file["with_mine"]:
            blocker = in_the_way(self.project.folder, path)
            if blocker and self._side("new", path) is not None:
                return f"專案裡的 {blocker} 擋住了新版的檔案，請先把它移到別的名字，再試一次。"
            if not file["ours"] and not self._is_as_before(file):
                other = "" if file["with_mine"] else "選 mine（留著我的），或"
                return f"{path} 在開始更新以後又改過，換成新版會讓這次的修改不見，請{other}執行 cancel 再重新開始。"
        return ""

    def _is_as_before(self, file: dict) -> bool:
        place = self.project.folder / file["path"]
        if not place.is_file():   # the student can also move a file that was in the way
            return True
        return file["existed"] and place.read_bytes() == self._before(file)

    def _before(self, file: dict) -> bytes:
        return (self.folder / f"before-{self.data['files'].index(file)}").read_bytes()

    def answer(self, answer: str, file: dict) -> None:
        """Do what why_not() allowed. The note comes first, so cancel also works when the program stops halfway."""
        place = self.project.folder / file["path"]
        if answer != COMBINED and file["ours"]:
            self._save([file])
        file["answer"] = None
        if answer == USE_NEW or answer == KEEP_MINE and file["with_mine"]:
            if not file["ours"]:
                file["ours"], file["new_folders"] = True, self._missing_folders(place)
            self._write()
            put(self.project.folder, file["path"], self._side("new" if answer == USE_NEW else WITH_MINE, file["path"]),
                file["is_program"])
        elif answer == KEEP_MINE:
            self._write()
            if file["ours"]:
                self._put_back(file)
                file["ours"] = file["what"] != ASK
        else:
            self._write()
            content, before = place.read_bytes(), self._before(file)
            # An editor can write other line ends, and it can make a new file without the executable bit
            right = with_line_ends_of(unix(content), before)
            if right != content:
                write(place, right)
            os.chmod(place, file["mode"] | (0o111 if file["is_program"] else 0))
        file["answer"] = answer
        self._write()

    def renew_lock(self) -> bool:
        """Make uv.lock fit the pyproject.toml of now. True: uv had to do it."""
        file = next((file for file in self.data["files"] if file["path"] == LOCK and file["what"] not in WAITING), None)
        published, place = self.folder / PUBLISHED, self.project.folder / PYPROJECT
        if not file or not published.is_file():
            return False
        ours = self._side("new", LOCK)
        if not place.is_file() or needs_same_lock(place.read_bytes(), published.read_bytes()):
            write(self.project.folder / LOCK, ours)
            return False
        lock(self.project.folder, ours, self._side("mine", LOCK), self.data["packages"])
        return True

    def exposed(self) -> list[str]:
        """The files that .gitignore kept out of git before the update and does not keep out now."""
        file = next((file for file in self.data["files"] if file["path"] == GITIGNORE), None)
        if not file:
            return []
        place = self.project.folder / GITIGNORE
        return self.project.exposed(self._before(file) if file["existed"] else None,
                                    place.read_bytes() if place.is_file() else None)

    def packages(self) -> tuple[list[str], list[str]]:
        """The packages that the student added: the ones that stay, and the names that are gone."""
        place = self.project.folder / PYPROJECT
        return find(place.read_bytes() if place.is_file() else b"", self.data["packages"])

    def _save(self, files: list[dict]) -> None:
        """Copy the work that somebody did in these files after the program wrote them. The note comes after the copies."""
        later = {}
        for file in files:
            path, place = file["path"], self.project.folder / file["path"]
            if path == LOCK or not place.is_file():   # uv makes uv.lock, and nobody writes it by hand
                continue
            content = place.read_bytes()
            if content and mark(content) not in file["known"] and not any(
                    copy["path"] == path and same(self._copy(copy), content) for copy in self.data["saved"]):
                later[path] = content
        if later:
            folder = self._new_folder_for_copies()
            for path, content in later.items():
                write(folder / path, content)
            # From the git folder, because the student can rename the project before the update is complete
            self.data["saved"] += [{"path": path, "place": (folder / path).relative_to(self.folder.parent).as_posix()}
                                   for path in later]
            self._write()

    def _copy(self, copy: dict) -> bytes | None:
        """None: somebody moved or deleted it."""
        place = self.folder.parent / copy["place"]
        return place.read_bytes() if place.is_file() else None

    def saved_text(self, first: int = 0) -> str:
        """Where the copies are, from this number on. A copy can have the place of an earlier one that somebody deleted."""
        lines = [f"{copy['path']}：{self.folder.parent / copy['place']}"
                 for copy in self.data["saved"][first:] if self._copy(copy) is not None]
        return "\n".join(section("已經另外保存開始以後改過的內容和合併的結果，不會進 commit", list(dict.fromkeys(lines))))

    def _new_folder_for_copies(self) -> Path:
        name, number = time.strftime("%Y%m%d-%H%M%S"), 1
        while True:
            folder = self.folder.parent / SAVED / (name if number == 1 else f"{name}-{number}")
            try:
                folder.mkdir(parents=True)
                return folder
            except FileExistsError:
                if not folder.is_dir():
                    raise
                number += 1

    def undo(self) -> None:
        """Each file of this update gets the bytes from before it. No other file changes. Later work is saved first."""
        failed = []
        ours = self._ours()
        try:
            self._save(ours)
        except OSError as error:
            raise Stop("有檔案在開始以後又改過，但是不能另外保存，所以還沒有退回，請關掉正在用專案的程式，再執行 cancel。",
                       str(error)) from error
        for file in ours:
            try:
                self._put_back(file)
            except OSError:
                failed.append(file["path"])
        if saved := self.saved_text():
            print(saved, flush=True)
        if failed:
            raise Stop(f"這些檔案還沒有退回：{'、'.join(failed)}，請關掉正在用它們的程式，再執行 cancel。")
        try:
            self.project.unstage([file["path"] for file in ours])
        except GitError:
            pass   # the files are back. The next commit of the student takes the files, not this
        self.close()

    def _put_back(self, file: dict) -> None:
        place = self.project.folder / file["path"]
        if file["existed"]:
            before = self._before(file)
            if not place.is_file() or place.read_bytes() != before:
                write(place, before)
            if place.stat().st_mode != file["mode"]:
                os.chmod(place, file["mode"])
            return
        remove(place)
        for folder in file["new_folders"]:   # the inner one first
            remove_empty(self.project.folder / folder)

    def close(self) -> None:
        self.note.unlink(missing_ok=True)   # first: without the note there is no update
        shutil.rmtree(self.folder, ignore_errors=True)
        self.data = None


def put(folder: Path, path: str, content: bytes | None, is_program: bool) -> None:
    """Give a file of the project its new content. None: delete it, and the folders that are empty then."""
    place = folder / path
    if content is None:
        remove(place)
        for parent in place.parents:
            if folder in parent.parents:
                remove_empty(parent)
        return
    write(place, content)
    if is_program:
        place.chmod(place.stat().st_mode | 0o111)


def write(place: Path, content: bytes) -> None:
    place.parent.mkdir(parents=True, exist_ok=True)
    place.write_bytes(content)


def remove(place: Path) -> None:
    place.unlink(missing_ok=True)


def remove_empty(folder: Path) -> None:
    try:
        folder.rmdir()
    except OSError:
        pass   # the student has something in it
