"""uv run python -m publish.template: copy the files of the student from vcstage to vcstage-template.

It lists what changes, makes the copy in a temporary folder, and checks it there. Only --push publishes it.
It reads the files from a commit and not from the folder, so .env, agents.json and unfinished work never go along.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

from shell.update_vcstage.app_opens import why_it_does_not_open

REPO = Path(__file__).resolve().parent.parent
LIST = "publish/student-files.txt"
TEMPLATE = "https://github.com/mz038197/vcstage-template.git"
VERSION = "vcstage-version.json"   # only in the student copy: the date and the full vcstage commit (docs/adr/0011)
AGENTS = "AGENTS.md"
STUDENT_AGENTS = "publish/student-AGENTS.md"   # the AGENTS.md of the students. The one in the root here is for us
MERGED = "origin/master"
TEACHER = re.compile(r"\n## 給老師\n.*?(?=\n## |\Z)", re.DOTALL)
CHANGES = {"A": "新增", "M": "修改", "D": "刪除", "T": "修改"}


class PublishError(Exception):
    """Why the copy cannot go to the students."""


def git(folder: Path, *words: str, text: str | None = None) -> str:
    done = subprocess.run(["git", *words], cwd=folder, input=None if text is None else text.encode("utf-8"),
                          capture_output=True)
    if done.returncode:
        raise PublishError(f"git {words[0]} 失敗：{done.stderr.decode('utf-8', 'replace').strip()}")
    return done.stdout.decode("utf-8")


def today() -> str:
    """The date in Taiwan, also on GitHub, where the clock is UTC."""
    return datetime.now(timezone(timedelta(hours=8))).date().isoformat()


def rules_in(text: str) -> list[str]:
    return [line.strip() for line in text.splitlines() if line.strip() and not line.startswith("#")]


def fits(path: str, rule: str) -> bool:
    return path.startswith(rule) if rule.endswith("/") else path == rule


def is_listed(path: str, rules: list[str]) -> bool:
    return (any(fits(path, rule) for rule in rules if not rule.startswith("!"))
            and not any(fits(path, rule[1:]) for rule in rules if rule.startswith("!")))


def without_teacher_section(setup: str) -> str:
    student, count = TEACHER.subn("", setup)
    if count != 1:
        raise PublishError(f"SETUP.md 要剛好有一段「給老師」，現在有 {count} 段。")
    return student.rstrip("\n") + "\n"


def only_other_case(copy: Path, paths: list[str]) -> list[str]:
    """The files whose name in an earlier publication had other upper and lower case.

    On Windows both names are one file. So an update of a project from that publication would delete the file."""
    earlier = git(copy, "log", "--format=", "--name-only", "--no-renames", "-z").split("\0")
    names = {path.casefold(): path for path in earlier if path}
    return [f"{path}（以前是 {names[path.casefold()]}）" for path in paths if names.get(path.casefold(), path) != path]


def build(source: Path, commit: str, copy: Path, date: str) -> list[str]:
    """Make the next commit of the clone `copy` from the listed files, the AGENTS.md of the student and a new version file.

    Gives the changed files without the version file: a new version file alone makes no commit."""
    rules = rules_in(git(source, "show", f"{commit}:{LIST}"))
    entries = dict(reversed(line.split("\t", 1)) for line in git(source, "ls-tree", "-rz", commit).split("\0") if line)
    if any(rule.removeprefix("!").rstrip("/").casefold() == AGENTS.casefold() for rule in rules):
        raise PublishError(f"清單不能寫根目錄的 {AGENTS}：那一份是開發用的。學生的那一份從 {STUDENT_AGENTS} 來，"
                           f"會自動放進去。請把這一行從 {LIST} 拿掉。")
    unused = [rule for rule in rules if not any(fits(path, rule.removeprefix("!")) for path in entries)]
    if unused:   # after a rename, "!" would let the files through
        raise PublishError(f"清單裡的這幾行找不到檔案，請改 {LIST}：{'、'.join(unused)}")
    listed = {path: entry.replace(" blob ", " ") for path, entry in entries.items() if is_listed(path, rules)}
    if "SETUP.md" in listed:
        setup = without_teacher_section(git(source, "show", f"{commit}:SETUP.md"))
        listed["SETUP.md"] = "100644 " + git(copy, "hash-object", "-w", "--stdin", text=setup).strip()
    if STUDENT_AGENTS not in entries:
        raise PublishError(f"找不到 {STUDENT_AGENTS}，學生那份沒有 {AGENTS} 的內容。")
    listed[AGENTS] = entries[STUDENT_AGENTS].replace(" blob ", " ")
    git(copy, "fetch", "--quiet", "--no-tags", str(source), commit)   # the contents of the files
    git(copy, "read-tree", "--empty")
    git(copy, "update-index", "-z", "--index-info", text="".join(f"{entry}\t{path}\0" for path, entry in listed.items()))
    before = "HEAD" if git(copy, "for-each-ref", "refs/remotes/origin") else git(copy, "mktree", text="").strip()
    parts = git(copy, "diff", "--cached", "--name-status", "--no-renames", "-z", before, "--", ".",
                f":(exclude){VERSION}").split("\0")[:-1]
    changes = [f"{CHANGES[state]}  {path}" for state, path in zip(parts[::2], parts[1::2])]
    if changes:
        renamed = only_other_case(copy, list(listed)) if before == "HEAD" else []
        if renamed:
            raise PublishError("這些檔案和以前發布過的只差大小寫，學生在 Windows 更新時檔案會不見，"
                               f"請換一個名字：{'、'.join(renamed)}")
        version = json.dumps({"date": date, "commit": commit}, indent=2) + "\n"
        blob = git(copy, "hash-object", "-w", "--stdin", text=version).strip()
        git(copy, "update-index", "--add", "--cacheinfo", f"100644,{blob},{VERSION}")
        git(copy, "commit", "--quiet", "-m", f"VCStage {commit[:7]}")
    return changes


def problems_in(folder: Path, rules: list[str]) -> list[str]:
    """What is wrong with the files of the student copy."""
    found = []
    for path in git(folder, "ls-files", "-z").split("\0")[:-1]:
        content = (folder / path).read_bytes()
        if path not in (VERSION, AGENTS) and not is_listed(path, rules):
            found.append(f"{path} 不在清單裡")
        if b"claude code" in content.lower():
            found.append(f"{path} 寫著「Claude Code」")
        if path == "SETUP.md" and "給老師".encode() in content:
            found.append("SETUP.md 還有「給老師」")
    return found


def problem_with_agents_file(folder: Path, source: Path, commit: str) -> str | None:
    """The student must get exactly our file for students. Git compares it, so the line ends of Windows do not count."""
    ours, theirs = (git(place, "ls-tree", at, "--", path).split("\t")[0]
                    for place, at, path in ((source, commit, STUDENT_AGENTS), (folder, "HEAD", AGENTS)))
    if not theirs:
        return f"沒有 {AGENTS}"
    return None if theirs == ours else f"{AGENTS} 和 {STUDENT_AGENTS} 不一樣"


def check(folder: Path, source: Path, commit: str) -> None:
    """Check the student copy in `folder`, made from this commit of vcstage."""
    problems = problems_in(folder, rules_in(git(source, "show", f"{commit}:{LIST}")))
    if wrong_agents := problem_with_agents_file(folder, source, commit):
        problems.append(wrong_agents)
    problem = None if problems else why_it_does_not_open(folder)
    if problems or problem:
        raise PublishError("\n".join(problems or [problem]))


def check_published(source: Path, ref: str, template: str) -> None:
    """Check what a student gets now, after the publication of `ref`."""
    commit = git(source, "rev-parse", "--verify", f"{ref}^{{commit}}").strip()
    with tempfile.TemporaryDirectory(prefix="vcstage-published-", ignore_cleanup_errors=True) as place:
        published = Path(place) / "published"
        try:
            git(source, "clone", "--quiet", template, str(published))
            if json.loads(git(published, "show", f"HEAD:{VERSION}"))["commit"] != commit:
                raise PublishError(f"學生那份不是從 vcstage {commit[:7]} 來的。")
            check(published, source, commit)
        except PublishError as error:
            raise PublishError(f"已經發布，但是發布後的檢查沒有通過，請馬上處理：\n{error}") from error
    print("已經發布，發布後的檢查也通過。")


def publish(source: Path, ref: str, template: str, push: bool, save: Path | None = None) -> list[str]:
    """List, copy and check. Gives the changed files.

    With push, also publish. With save, write the checked copy to that file (a git bundle), so that a place
    that runs no code of this repo can publish it: only that place needs the key."""
    commit = git(source, "rev-parse", "--verify", f"{ref}^{{commit}}").strip()
    if (push or save) and git(source, "rev-list", "--max-count=1", commit, f"^{MERGED}"):
        raise PublishError(f"{commit[:7]} 還沒合併到 {MERGED}，不能發布。")
    with tempfile.TemporaryDirectory(prefix="vcstage-template-", ignore_cleanup_errors=True) as place:
        copy, fresh = (Path(place) / name for name in ("copy", "fresh"))
        git(source, "clone", "--quiet", "--no-checkout", template, str(copy))
        if not git(copy, "for-each-ref", "refs/remotes/origin"):   # the first time, vcstage-template is empty
            git(copy, "symbolic-ref", "HEAD", "refs/heads/main")
        date = today()
        changes = build(source, commit, copy, date)
        print(f"\n從 vcstage {commit[:7]} 到 {template}，{len(changes)} 個檔案會改變：")
        print("\n".join(f"  {line}" for line in changes))
        if changes:
            print(f"另外，版本檔 {VERSION} 會寫：{date}，{commit}")
        git(source, "clone", "--quiet", str(copy), str(fresh))
        try:
            check(fresh, source, commit)
        except PublishError as error:
            raise PublishError(f"檢查沒有通過，{'沒有發布' if changes else '學生現在拿到的就是這一份'}：\n{error}") from error
        print("\n檢查通過：沒有清單以外的檔案，uv run app 打得開。")
        if not changes:   # the check ran on what the students get now
            print("學生那份已經一樣，不用發布。")
        elif push:   # the checked commit itself, so the students get what the check saw
            git(copy, "push", "--quiet", "origin", "HEAD")
            check_published(source, commit, template)
        elif save:
            git(copy, "bundle", "create", "--quiet", str(save.resolve()), "HEAD")
            print(f"還沒發布。檢查過的那一份在 {save}。")
        else:
            to = "" if template == TEMPLATE else f' --to "{template}"'
            print(f"還沒發布。要發布時執行：uv run python -m publish.template --ref {commit}{to} --push")
        return changes


def main() -> None:
    for stream in (sys.stdout, sys.stderr):   # a pipe on Windows is not UTF-8 by default
        stream.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="把學生需要的檔案從 vcstage 複製到 vcstage-template")
    parser.add_argument("--ref", help=f"要發布的 commit（預設 {MERGED}）")
    parser.add_argument("--to", default=TEMPLATE, help="學生的 repo")
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--push", action="store_true", help="真的發布。沒有這個選項時，只列出改變和檢查")
    action.add_argument("--save", type=Path, metavar="FILE",
                        help="給發布的 workflow 用：不發布，把檢查過的那一份存成 git bundle。沒有改變時不存")
    action.add_argument("--published", action="store_true", help="給發布的 workflow 用：只檢查 --ref 發布後學生拿到的那一份")
    args = parser.parse_args()
    if args.push and not args.ref:   # the newest commit can have changes that nobody saw in the list
        parser.error("--push 要和 --ref 一起用。先不加 --push 執行一次，看完清單，再執行最後印出來的指令。")
    if args.published and not args.ref:
        parser.error("--published 要和 --ref 一起用。")
    try:
        git(REPO, "fetch", "--quiet", "origin")
        if args.published:
            check_published(REPO, args.ref, args.to)
        else:
            publish(REPO, args.ref or MERGED, args.to, args.push, args.save)
    except (PublishError, FileNotFoundError) as error:   # FileNotFoundError: no git or no uv
        raise SystemExit(f"\n{error}")


if __name__ == "__main__":
    main()
