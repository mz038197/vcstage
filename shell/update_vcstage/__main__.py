"""The commands of 更新 VCStage. The Coding Agent runs them in this order: check, start, choose for each
file that waits, finish. cancel goes back. For 恢復原本的: restore-list, and restore when the student agrees."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

if sys.version_info < (3, 11):   # tomllib is new in 3.11. This comes before the imports that need it
    sys.stderr.reconfigure(encoding="utf-8", errors="backslashreplace")
    sys.exit(f"這台電腦的 Python 是 {sys.version_info[0]}.{sys.version_info[1]}，更新程式需要 3.11 以上，所以沒有改任何檔案，"
             "請讓 Coding Agent 把指令開頭的 python 改成 uv run --isolated --no-project --no-config --python 3.13 python，再試一次。")

from progress import (COMBINED, COMMITTING, KEEP_MINE, STARTED, USE_NEW, Progress, exposed_text, put, section, write)
from project import GITIGNORE, Project
from repo import GitError, Stop
from restore import OPEN_RESTORE, STILL_BROKEN, restore, restore_list
from template import (ASK, CHANGES, COMBINE, DELETED, KEPT, NEW, PACKAGES, RENEWED, REPLACED, VERSION, WAITING, File,
                      Template, Version, compare, same)

LOST = "lost"
TITLES = {REPLACED: "換成新版", NEW: "新增", DELETED: "刪除", KEPT: "只有你改過，所以留著",
          RENEWED: "你改過的 vcstage skill，一律用新版", COMBINE: "要合併，因為你和新版都改過",
          ASK: "要問學生，因為不能兩個都要", COMBINED: "合併了你和新版的修改", USE_NEW: "你選了用新版的",
          KEEP_MINE: "你選了留著我的", PACKAGES: "留著你加的 Python 套件",
          LOST: "你加過，但是更新後沒有的 Python 套件"}
HALF_WAY = "上一次更新停在一半，請先執行 cancel 退回更新前，再重新開始。"
OTHER_BRANCH = "開始以後換過 git 的分支，請先切回原來的分支，再試一次。"


def ready(project: Project) -> Progress:
    """The stops that each command of an update has."""
    project.check_ready()
    progress = Progress(project)
    if progress.is_restore() and progress.is_open():
        raise Stop(OPEN_RESTORE)
    return progress


def look(project: Project, template: Template) -> tuple[Version, Version, list[File]]:
    """The version of the project, the newest one, and the files."""
    template.check_ready(project.folder)
    old, new = project.version(template), template.newest()
    return old, new, [] if old.at == new.at else compare(template, old, new, project.folder)


def report(files: list[File]) -> dict[str, list[str]]:
    found = {what: [str(file) for file in files if file.what == what] for what in TITLES}
    return found | {PACKAGES: [text for file in files if file.packages for text in file.packages.kept]}


def listing(found: dict[str, list[str]]) -> list[str]:
    return [line for what, title in TITLES.items() for line in section(title, found.get(what, []))]


def show(found: dict[str, list[str]]) -> None:
    print("\n".join(listing(found)))


def warn(exposed: list[str]) -> None:
    if exposed:
        print(exposed_text(exposed))


def check(project: Project, template: Template) -> None:
    """List what an update does. No file changes."""
    progress = ready(project)
    if progress.is_open():
        raise Stop("上一次更新已經開始，還沒有完成，請執行 finish 完成它，或執行 cancel 退回更新前。"
                   if progress.data["phase"] == STARTED else HALF_WAY)
    old, new, files = look(project, template)
    print(f"現在的版本：{old}\n最新的版本：{new}")
    if old.at == new.at:
        print("已經是最新版，不用更新。")
        return
    show(report(files))
    for file in files:
        if file.path == GITIGNORE and file.what in CHANGES:
            warn(project.exposed(file.ours, file.new))
    print("\n可以更新。沒有改任何檔案。下一步執行 start。")


def start(project: Project, template: Template) -> None:
    """Commit the work of the student, and then change the files that need no answer."""
    progress = ready(project)
    if progress.is_open():
        raise Stop("更新已經開始了，請執行 finish 完成它，或執行 cancel 退回更新前。"
                   if progress.data["phase"] == STARTED else HALF_WAY)
    old, new, files = look(project, template)
    if old.at == new.at:
        print(f"已經是最新版，不用更新：{new}")
        return
    found = report(files)
    waiting = {what: found.pop(what) for what in WAITING}
    left_out = project.commit_student_work("更新 VCStage 以前，先保存現在的樣子",
                                           [file.path for file in files if file.what in (*CHANGES, *WAITING)
                                            and not same(file.ours, file.old)])
    print("已經保存你現在的東西。")
    if left_out:
        print(f"這些沒有放進 commit：{'、'.join(left_out)}")
    try:
        progress.begin([file for file in files if file.what in (*CHANGES, *WAITING)], found, new,
                       next((file.packages for file in files if file.packages), None))
        for file in files:
            if file.what in CHANGES:
                put(project.folder, file.path, file.new, file.is_program)
        progress.move_to(STARTED)
    except BaseException as error:
        if progress.data:
            progress.undo()
        if isinstance(error, OSError):
            raise Stop("有檔案不能換成新版，所以已經全部退回，請關掉正在用專案的程式，再試一次。", str(error)) from error
        raise
    show(found)
    warn(progress.exposed())
    if any(waiting.values()):
        print("\n不用問的檔案已經換好。下面的檔案還要處理。")
        print(waiting_text(waiting, progress))
    else:
        print("\n檔案已經換好。下一步執行 finish。")


def waiting_text(waiting: dict[str, list[str]], progress: Progress) -> str:
    """The files that need the Coding Agent or the student, and what to do with them."""
    lines = [*listing(waiting), "", "三份內容在這些資料夾，檔案的路徑和專案裡一樣（只用來讀，不要改）：",
             *(f"  {line}" for line in progress.contents()), ""]
    if waiting[COMBINE]:
        lines += ["要合併的檔案：直接改專案裡的那個檔案，讓兩邊的修改都在。改好後執行 choose <專案> combined <檔案>。",
                  "合併時有不能兩個都要的地方，才問學生。"]
    if waiting[ASK]:
        lines += ["要問學生的檔案：用白話說兩邊各改了什麼，讓學生選。學生回答以前，不要改這個檔案。"]
    lines += ["學生選「用新版的」時執行 choose <專案> new <檔案>，選「留著我的」時執行 choose <專案> mine <檔案>。",
              "全部處理好以後執行 finish。要放棄這次更新時執行 cancel。"]
    return "\n".join(lines)


def check_started(project: Project, progress: Progress) -> None:
    """choose and finish need an update that start() began completely."""
    if not progress.is_open():
        raise Stop("還沒有開始更新，請先執行 check，再執行 start。")
    if progress.data["phase"] != STARTED:
        raise Stop(HALF_WAY)
    if progress.data["branch"] != project.branch():
        raise Stop(OTHER_BRANCH)


def choose(project: Project, template: Template, answer: str, paths: list[str]) -> None:
    """Hand in combined files, or give the choice of the student. All files are possible, or nothing changes."""
    progress = ready(project)
    check_started(project, progress)
    waiting = {file["path"]: file for file in progress.waiting()}
    paths = list(dict.fromkeys(Path(path).as_posix() for path in paths))
    others = [path for path in paths if path not in waiting]
    if others:
        raise Stop(f"這次更新不用選這些檔案：{'、'.join(others)}，請用 start 列出來的路徑，再試一次。")
    problems = [problem for problem in (progress.why_not(answer, waiting[path]) for path in paths) if problem]
    if problems:
        raise Stop("\n".join(problems))
    saved_before = len(progress.data["saved"])
    for path in paths:
        progress.answer(answer, waiting[path])
    show({answer: paths})
    if progress.data["saved"][saved_before:]:
        print(progress.saved_text(saved_before))
    if GITIGNORE in paths:
        warn(progress.exposed())
    left = progress.not_handled()
    if any(left.values()):
        print("\n還沒處理的檔案：")
        show(left)
    else:
        print("\n全部處理好了。下一步執行 finish。")


def finish(project: Project, template: Template) -> None:
    """Commit the update when VCStage opens. If not, all files of the update go back."""
    progress = ready(project)
    if progress.data and not progress.is_open():   # the program stopped directly after the commit
        print("更新已經完成了。")
        return
    check_started(project, progress)
    left = progress.not_handled()
    if any(left.values()):
        raise Stop("還有檔案沒有處理，所以還沒有 commit，請照下面的說明處理，再執行 finish。",
                   waiting_text(left, progress).lstrip("\n"))
    found, version, paths = progress.data["report"] | progress.answered(), progress.data["version"], progress.paths()
    try:
        found[PACKAGES], found[LOST] = progress.packages()
        if progress.renew_lock():
            print("uv 依照你的套件重新產生了 uv.lock。")
        print("正在確認 VCStage 打得開，可能要幾分鐘。", flush=True)
        problem = project.why_it_does_not_open()
        if problem:
            raise Stop("更新後 VCStage 打不開，所以這次更新的檔案已經全部退回，請讓 Coding Agent 看下面的原因。", problem)
        exposed = progress.exposed()
        progress.move_to(COMMITTING)
        write(project.folder / VERSION, progress.version_file())
        project.commit_only(paths, f"更新 VCStage 到 {version}")
    except BaseException as error:
        if progress.is_open():
            progress.undo()
        if isinstance(error, (OSError, GitError)):
            raise Stop("更新沒有完成，所以已經全部退回，請讓 Coding Agent 看下面的原因，再試一次。",
                       getattr(error, "detail", "") or str(error)) from error
        raise
    progress.close()
    print(f"更新完成，現在的版本：{version}")
    show(found)
    warn(exposed)
    print("\n已經 commit 在這台電腦，還沒有 push。")


def cancel(project: Project, template: Template) -> None:
    """Go back to the state before start. It also works after a program that stopped halfway."""
    project.check_place()
    project.check_closed()
    progress = Progress(project)
    if not progress.is_open():
        raise Stop("沒有正在做的更新，也沒有停在一半的恢復，所以不用退回，要更新時請先執行 check。")
    if progress.data["branch"] != project.branch():
        raise Stop(OTHER_BRANCH)
    before = "恢復前" if progress.is_restore() else "更新前"
    progress.undo()
    print(f"已經退回{before}的樣子。")


COMMANDS = {"check": (check, "列出這次更新會改什麼，不改檔案"),
            "start": (start, "先 commit 學生現在的東西，再換檔案"),
            "choose": (choose, "交回合併好的檔案，或學生選的「用新版的」和「留著我的」"),
            "finish": (finish, "確認 VCStage 打得開，再 commit。打不開就全部退回"),
            "cancel": (cancel, "放棄這次更新，全部退回更新前。恢復停在一半時也用它退回"),
            "restore-list": (restore_list, "恢復原本的第一步：列出學生的哪些修改會不見，不改檔案，並給一個代碼"),
            "restore": (restore, "恢復原本的第二步，學生同意後才執行：先 commit 學生現在的東西，再把範本檔案換回原版。"
                                 f"結束代碼 {STILL_BROKEN}：已經換回並 commit，但是 VCStage 還是打不開")}


def main() -> int:
    for stream in (sys.stdout, sys.stderr):   # a pipe on Windows is not UTF-8 by default
        stream.reconfigure(encoding="utf-8", errors="backslashreplace")
    parser = argparse.ArgumentParser(prog="update_vcstage", description="更新 VCStage：把專案的範本檔案換成最新版。"
                                     "恢復原本的：換回專案這一版的原版")
    commands = parser.add_subparsers(dest="command", required=True)
    for name, (_run, words) in COMMANDS.items():
        command = commands.add_parser(name, help=words, description=words)
        command.add_argument("project", help="專案的資料夾")
        if name == "choose":
            command.add_argument("answer", choices=(COMBINED, USE_NEW, KEEP_MINE),
                                 help="combined：專案裡的檔案已經合併好，new：用新版的，mine：留著我的")
            command.add_argument("paths", nargs="+", metavar="file", help="start 列出來的檔案")
        if name == "restore":
            command.add_argument("code", nargs="?", help="restore-list 最後給的代碼")
    given = parser.parse_args()
    more = [getattr(given, name) for name in ("answer", "paths", "code") if hasattr(given, name)]
    template = Template(Path(__file__).resolve().parents[2])
    try:
        return COMMANDS[given.command][0](Project(Path(given.project).resolve()), template, *more) or 0
    except Stop as stop:
        print(f"{stop}\n\n{stop.detail}" if stop.detail else stop, file=sys.stderr)
        return 1
    except OSError as error:
        print(f"讀寫檔案沒有成功，請關掉正在用專案的程式，再試一次。\n\n{error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
