"""恢復原本的: put the published 範本檔案 of the version that the project has back (docs/adr/0011).

restore_list() says which changes go away, changes no file in the project, and gives a code. restore() needs this code,
so it cannot be the first step, and it stops when the student changed one of these files after the list."""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import sys
from dataclasses import dataclass
from pathlib import Path

from packages import LOCK, PYPROJECT, find, is_readable, lock, merge, needs_same_lock
from progress import COMMITTING, Progress, exposed_text, put, section, write
from project import GITIGNORE, NOT_IN_COPY, Project, stays_out
from repo import GitError, Stop, git
from template import (NEW, REPLACED, SKILL, VERSION, File, Template, Version, in_the_way, is_text, same, unix,
                      with_line_ends_of)

STILL_BROKEN = 3   # the exit code when the published files are back and committed, but VCStage does not open
ORIGINALS = "vcstage-original"
EXPOSED = "exposed"
OPEN_UPDATE = "有一個更新做到一半，所以還不能恢復，請先執行 finish 完成更新，或執行 cancel 退回更新前，再執行 restore-list。"
OPEN_RESTORE = "上一次恢復停在一半，請先執行 cancel 退回恢復前，再執行 restore-list。"
WHERE_TO_LOOK = "請讓 Coding Agent 從留著的東西找原因，例如加過的 Python 套件、shell/ 裡新增的檔案、網頁和工具。學生同意後才改。"


@dataclass(frozen=True)
class Original:
    """What 恢復原本的 does with one project."""
    version: Version
    files: list[File]       # the files that change, without uv.lock when uv must make it
    lock: File | None       # uv makes this uv.lock again, because the student has more packages than we
    pyproject: bytes | None      # as it is after the restore
    added: tuple[str, ...]       # the names of the packages of the student
    lost_packages: str      # why nobody can read them, and where to look
    own: list[str]          # the files that the student added in shell/
    exposed: list[str]      # the files that only the .gitignore of the student kept out of git

    def code(self) -> str:
        """Another one when one of the changes that go away is another one."""
        seen = [[file.path, file.ours is not None and hashlib.sha256(unix(file.ours)).hexdigest()] for file in self.files]
        return hashlib.sha256(json.dumps([self.version.at, seen]).encode()).hexdigest()[:10]

    def changed(self) -> list[str]:
        return [str(file) for file in self.files if file.what == REPLACED]

    def deleted(self) -> list[str]:
        return [str(file) for file in self.files if file.what == NEW]

    def what_stays(self) -> list[str]:
        kept, gone = find(self.pyproject or b"", list(self.added))
        return [*section("留著你加的 Python 套件", kept), *section("你加過，但是不能自動加回去的 Python 套件", gone),
                *(["", self.lost_packages] if self.lost_packages else []),
                *section("留著你在 shell/ 新增的檔案", self.own)]


def look_back(project: Project, template: Template) -> Original:
    """Compare the project with its own version. No file changes here."""
    template.check_ready(project.folder)
    version = project.version(template)
    published = template.files(version)
    contents = template.contents({blob for _mode, blob in published.values()})
    blockers = dict.fromkeys(filter(None, (in_the_way(project.folder, path) for path in published)))
    if blockers:
        raise Stop(f"專案裡的 {'、'.join(blockers)} 擋住了範本檔案，所以沒有改任何檔案，"
                   "請先讓 Coding Agent 把它移到別的名字，再試一次。")
    files, made_lock, pyproject, added, lost = [], None, None, (), ""
    for path, (mode, blob) in sorted(published.items()):   # pyproject.toml comes before uv.lock
        original, student, why = contents[blob], _read(project.folder / path), ""
        content = original
        if path == PYPROJECT:
            if student is None or not is_readable(student):
                lost = _where_the_packages_are(project, original, student)
            elif not same(student, original):
                packages = merge(original, student, original, "原版")
                added, why = packages.added, packages.conflict
                # only added packages: nothing in this file goes away, so it stays as the student wrote it
                content = student if packages.is_only_packages and added and not why else packages.result
            pyproject = content
        content = with_line_ends_of(content, student)
        file = File(path, NEW if student is None else REPLACED, original, student, content, mode == "100755",
                    why or _is_another_file(student, original))
        if path == LOCK and pyproject is not None and not needs_same_lock(pyproject, contents[published[PYPROJECT][1]]):
            made_lock = file
        elif not same(student, content):
            files.append(file)
    student = _read(project.folder / VERSION)
    if version.content and not same(student, version.content):
        files.append(File(VERSION, NEW if student is None else REPLACED, None, student,
                          with_line_ends_of(version.content, student)))
    exposed = [line for file in files if file.path == GITIGNORE for line in project.exposed(file.ours, file.new)]
    return Original(version, files, made_lock, pyproject, added, lost, _own_files_in_shell(project.folder, published),
                    exposed)


def _read(place: Path) -> bytes | None:
    return place.read_bytes() if place.exists() else None


def _is_another_file(student: bytes | None, original: bytes) -> str:
    """The student can use the name of a 範本檔案 for a file of their own."""
    if not student or not original or not is_text(student) or not is_text(original):
        return ""
    mine, ours = ({line.strip() for line in content.splitlines()} - {b""} for content in (student, original))
    return "" if mine & ours or not mine else "內容和原版完全不同，可能是你自己的檔案"


def _where_the_packages_are(project: Project, original: bytes, student: bytes | None) -> str:
    """pyproject.toml is broken or missing. The last one in the git history that somebody can read has the packages."""
    why = f"{PYPROJECT} {'不見了' if student is None else '壞到讀不出來'}，所以不知道你加過哪些 Python 套件，不能自動留著。"
    for at in project.history(PYPROJECT):
        try:
            content = git(project.folder, "show", f"{at}:{PYPROJECT}")
        except GitError:   # this commit deleted it
            continue
        if is_readable(content):
            packages = merge(original, content, original)
            there = find(content, list(packages.added))[0]
            if not there:
                return f"{why}git 歷史裡最後一份讀得出來的（{at[:7]}）沒有加過套件。"
            return "\n".join((f"{why}git 歷史裡最後一份讀得出來的（{at[:7]}）有這些套件，恢復以後可以用 uv add 加回去：",
                              *(f"  {name}" for name in there), f"要看那一份：git show {at[:7]}:{PYPROJECT}"))
    return f"{why}git 歷史裡也沒有讀得出來的，請看這個檔案原來的內容，或問學生加過什麼。"


def _own_files_in_shell(project: Path, published: dict) -> list[str]:
    known, found = {os.path.normcase(path) for path in published}, []
    for folder, inside, files in os.walk(project / "shell"):
        inside[:] = [name for name in inside if name.casefold() not in NOT_IN_COPY]
        paths = [(Path(folder) / name).relative_to(project).as_posix() for name in files]
        found += [path for path in paths if os.path.normcase(path) not in known and not stays_out(path)]
    return sorted(found)


def restore_list(project: Project, template: Template) -> None:
    """Say which changes of the student go away. No file of the project changes."""
    progress = project_ready(project)
    if progress.data and progress.is_open():
        raise Stop(OPEN_RESTORE if progress.is_restore() else OPEN_UPDATE)
    original = look_back(project, template)
    print(f"現在的版本：{original.version}\n恢復的是這一版的原版，不是最新版。")
    if not original.files and not original.lock:
        print("範本檔案都和原版一樣，所以不用恢復。沒有改任何檔案。")
        print("\n".join(original.what_stays()))
        print(f"\nVCStage 還是有問題時，{WHERE_TO_LOOK}")
        return
    lines = [*section("這些檔案會換回原版，你在裡面的修改會不見", original.changed()),
             *section("這些檔案不見了，會補回來", original.deleted())]
    if any(file.path.startswith(SKILL) and file.what == REPLACED for file in original.files):
        lines += ["上面也有你改過的 vcstage skill，它是 AI 讀的規則。"]
    if original.lock:
        lines += ["", f"{LOCK} 會由 uv 依照你的套件重新產生。"]
    lines += original.what_stays()
    if original.exposed:
        lines += [exposed_text(original.exposed)]
    if original.changed():
        place = _write_originals(template, original)
        lines += ["", f"原版在這個資料夾，檔案的路徑和專案裡一樣（只用來讀）：{place}",
                  "要看一個檔案會不見的修改（- 是原版，+ 是學生的）：",
                  f'  git diff --no-index --ignore-cr-at-eol -- "{place.as_posix()}/<檔案>" '
                  f'"{project.folder.as_posix()}/<檔案>"']
    print("\n".join(lines))
    print("\n沒有改任何檔案。請先用白話告訴學生哪些修改會不見。學生同意以後，才執行：")
    print(f"  restore <專案> {original.code()}")


def _write_originals(template: Template, original: Original) -> Path:
    """In the git folder of the clone: the Coding Agent deletes the clone at the end."""
    place = Project(template.folder).git_folder() / ORIGINALS
    shutil.rmtree(place, ignore_errors=True)
    for file in original.files:
        write(place / file.path, file.new)
    return place


def restore(project: Project, template: Template, code: str | None) -> int:
    """Commit the work of the student, put the published files back, and commit them, also when VCStage does not open."""
    progress = project_ready(project)
    if progress.data:
        was_restore, exposed = progress.is_restore(), progress.data["report"].get(EXPOSED, [])
        if progress.is_open():
            raise Stop(OPEN_RESTORE if was_restore else OPEN_UPDATE)
        if was_restore:   # the program stopped directly after the commit
            print("上一次恢復已經完成，也 commit 了。請執行 uv run app 看看打不打得開。")
            print(exposed_text(exposed))
            return 0
    if not code:
        raise Stop("還沒有列出哪些修改會不見，所以沒有改任何檔案，請先執行 restore-list，學生同意後再恢復。")
    original = look_back(project, template)
    if not original.files and not original.lock:
        print("範本檔案都和原版一樣，所以不用恢復。沒有改任何檔案。")
        return 0
    if code != original.code():
        raise Stop("這個代碼和專案現在的樣子不合，可能列出以後檔案又改過，所以沒有改任何檔案，"
                   "請重新執行 restore-list，讓學生看過新的清單再同意。")
    files = [*original.files, *([original.lock] if original.lock else [])]
    left_out = project.commit_student_work("恢復原本的 VCStage 以前，先保存現在的樣子", [file.path for file in files])
    before = project.last_commit()
    print("已經保存你現在的東西。")
    if left_out:
        print(f"這些沒有放進 commit：{'、'.join(left_out)}")
    restored, lock_words, problem, is_new = original.changed(), "", None, False
    try:
        progress.begin([file for file in files if file.path != VERSION], {EXPOSED: original.exposed},
                       original.version, None, is_restore=True)
        for file in files:
            put(project.folder, file.path, file.new, file.is_program)
        if original.lock:
            lock_words = _make_lock(project, original)
        print("正在確認 VCStage 打得開，可能要幾分鐘。", flush=True)
        problem = project.why_it_does_not_open()
        progress.move_to(COMMITTING)
        is_new = bool(project.not_committed(progress.paths()))
        if is_new:
            project.commit_only(progress.paths(), f"把 VCStage 恢復成原本的 {original.version}")
    except BaseException as error:
        if progress.data and progress.is_open():
            progress.undo()
        if isinstance(error, (OSError, GitError)):
            raise Stop("恢復沒有完成，所以已經全部退回恢復前，請關掉正在用專案的程式，看下面的原因，再試一次。",
                       getattr(error, "detail", "") or str(error)) from error
        raise
    progress.close()
    print(f"範本檔案已經恢復成這一版的原版：{original.version}")
    print("\n".join([*section("換回原版的檔案", restored), *section("補回來的檔案", original.deleted()),
                     *(["", lock_words] if lock_words else []), *original.what_stays(), "",
                     f"換回以前的內容還在 git 裡，要看時執行：git show {before[:7]}:<檔案>",
                     "已經 commit 在這台電腦，還沒有 push。" if is_new else "檔案和上一個 commit 一樣，所以沒有新的 commit。",
                     "" if problem else "VCStage 打得開了。", exposed_text(original.exposed)]).rstrip("\n"), flush=True)
    if problem:
        print(f"VCStage 還是打不開。原版的檔案留著，沒有退回。{WHERE_TO_LOOK}\n\n{problem}", file=sys.stderr)
        return STILL_BROKEN
    return 0


def _make_lock(project: Project, original: Original) -> str:
    """The packages of the student stay, also when uv cannot make uv.lock again, for example without a network."""
    student = original.lock.ours
    try:
        lock(project.folder, original.lock.old, student, list(original.added))
        return f"uv 依照你的套件重新產生了 {LOCK}。"
    except Stop as error:
        why = error.detail or str(error).split("，")[0]
    if student is not None:
        try:   # uv needs no network for a uv.lock that fits
            lock(project.folder, student, None, [])
            return (f"uv 現在不能重新產生 {LOCK}，所以留著你原來的那一份。它和你的套件合得起來，但是沒有換回原版。"
                    f"\n原因：{why}")
        except Stop:
            pass
    write(project.folder / LOCK, original.lock.new)
    return (f"{LOCK} 換回了原版，但是裡面還沒有你加的套件，因為 uv 現在不能重新產生它。"
            f"請確認網路和下面的原因，在專案資料夾執行 uv lock，再 commit {LOCK}。\n原因：{why}")


def project_ready(project: Project) -> Progress:
    project.check_ready()
    return Progress(project)
