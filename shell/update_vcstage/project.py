"""The project of the student: can the update start, which version does it have, and the two commits."""

from __future__ import annotations

import os
import re
import shutil
import tempfile
from pathlib import Path
from typing import Iterable

import app_opens
from repo import GitError, Stop, git, head, is_root, listed, names, text
from template import VERSION, Template, Version, read_version, same

GITIGNORE = ".gitignore"   # the one in the folder of the project. It is a 範本檔案
# Programs make the files in these folders, often thousands
GENERATED = {"node_modules", ".venv", "venv", "__pycache__", ".pytest_cache", ".mypy_cache", ".ruff_cache"}
FROM_LIST = ("--pathspec-from-file=-", "--pathspec-file-nul")
HALF_DONE = ("MERGE_HEAD", "CHERRY_PICK_HEAD", "REVERT_HEAD", "rebase-merge", "rebase-apply", "BISECT_LOG")
# Not a copy with a space in its name: the student can put the secrets into a copy of the example
EXAMPLE = re.compile(r"\.env(rc)?([._-]\w+([.-]\w+)*)?[._-](example|sample|template)")
ONLY_HERE = (".venv", ".vcstage")   # .vcstage has the secret code of 我的工具
NOT_IN_COPY = {".git", ".venv", ".vcstage", "__pycache__", "node_modules"}


def is_env(path: str) -> bool:
    """Each name that starts with .env, in any folder, such as .envrc and ".env - Copy". Not .env.example."""
    return any(part.startswith(".env") and not EXAMPLE.fullmatch(part) for part in path.casefold().split("/"))


def env_names(paths: Iterable[str]) -> list[str]:
    """The ones that is_env() finds. A folder such as .env-old/ is there one time, without its files."""
    found = set()
    for path in filter(is_env, paths):
        parts = path.split("/")
        end = next(number for number, part in enumerate(parts, 1) if is_env(part))
        found.add("/".join(parts[:end]) + ("/" if end < len(parts) else ""))
    return sorted(found)


def stays_out(path: str) -> bool:
    """These files never get into a commit, also when the student changed .gitignore."""
    return is_env(path) or any(part in ONLY_HERE for part in path.casefold().split("/"))


class Project:
    def __init__(self, folder: Path):
        self.folder = folder

    def check_ready(self) -> None:
        """The stops that each command has."""
        self.check_place()
        self.check_closed()
        self.check_git()

    def check_place(self) -> None:
        if not self.folder.is_dir():
            raise Stop(f"找不到資料夾 {self.folder}，請確認專案的位置，再試一次。")
        if not (self.folder / "stage").is_dir() and not (self.folder / VERSION).is_file():
            raise Stop(f"{self.folder} 不是 VCStage 專案，請指定裡面有 stage 的專案資料夾，再試一次。")
        if not is_root(self.folder):
            raise Stop("這個專案沒有自己的 git，所以沒有改任何檔案，請先同意 Coding Agent 在專案資料夾建立 git，再試一次。")

    def check_closed(self) -> None:
        """An open VCStage holds the lock of shell/tool_port.py. The system frees it, also after a crash."""
        try:
            lock = (self.folder / ".vcstage" / "tools.lock").open("r+b")
        except OSError:
            return   # it was never open here
        with lock:
            try:
                if os.name == "nt":
                    import msvcrt
                    msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
                    lock.seek(0)
                    msvcrt.locking(lock.fileno(), msvcrt.LK_UNLCK, 1)
                else:
                    import fcntl
                    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except (PermissionError, BlockingIOError) as error:
                raise Stop("VCStage 還開著，請在執行 uv run app 的視窗按 Ctrl+C 關掉它，再試一次。") from error

    def check_git(self) -> None:
        """Can git take a commit now?"""
        if any((self.git_folder() / name).exists() for name in HALF_DONE) or git(self.folder, "ls-files", "-uz"):
            raise Stop("這個專案有一個合併（或類似的 git 動作）做到一半，請先讓 Coding Agent 把它做完或取消，再試一次。")
        if self.branch() is None:
            raise Stop("這個專案現在不在 git 的分支上，請先讓 Coding Agent 切回平常用的分支，再試一次。")
        try:
            for who in ("AUTHOR", "COMMITTER"):
                git(self.folder, "var", f"GIT_{who}_IDENT", settings=["user.useConfigOnly=true"])
        except GitError as error:
            raise Stop("git 還沒有設定你的名字和 Email，請先設定 git 的 user.name 和 user.email，再試一次。") from error
        env = env_names(self._committed() & self._tracked())
        if env:
            raise Stop(f"git 已經在記錄 {'、'.join(env)}，它不可以進 commit，"
                       "請先讓 Coding Agent 執行 git rm --cached -r 讓 git 不再記錄它（檔案會留著），再試一次。")

    def git_folder(self) -> Path:
        return Path(text(git(self.folder, "rev-parse", "--absolute-git-dir")).rstrip("\n"))

    def branch(self) -> str | None:
        try:
            return text(git(self.folder, "symbolic-ref", "--quiet", "HEAD")).strip()
        except GitError:
            return None

    def version(self, template: Template) -> Version:
        """From the version file, then from the git history, and then the first publication."""
        file = self.folder / VERSION
        if file.is_file():
            found = read_version(file.read_bytes())
            if found:
                return template.find(found["commit"])
        for at in self.history(VERSION):
            try:
                found = read_version(git(self.folder, "show", f"{at}:{VERSION}"))
            except GitError:   # this commit deleted it
                continue
            if found:
                return template.find(found["commit"])
        if file.exists():   # the first publication has no version file, so it is not that one
            raise Stop(f"看不懂專案的版本檔 {VERSION}，所以沒有改任何檔案，請找老師幫忙。")
        return template.first()

    def history(self, path: str) -> list[str]:
        """The commits that changed this file, the newest first."""
        if head(self.folder) is None:
            return []
        return text(git(self.folder, "log", "--full-history", "--format=%H", "--", path)).split()

    def _committed(self) -> set[str]:
        return set(names(git(self.folder, "ls-tree", "-rz", "--name-only", "HEAD"))) if head(self.folder) else set()

    def _tracked(self) -> set[str]:
        return set(names(git(self.folder, "ls-files", "-z")))

    def commit_student_work(self, message: str, always: list[str]) -> list[str]:
        """Commit all that the student has now. Gives the files that stay out and that .gitignore does not name.
        `always`: files that the update can replace. They get into the commit also when .gitignore names them."""
        staged = [path for path in self._tracked() - self._committed() if stays_out(path)]
        if staged:   # the file stays, only git forgets it
            git(self.folder, "update-index", "-z", "--force-remove", "--stdin", given=listed(staged))
        others = names(git(self.folder, "ls-files", "-z", "--others", "--exclude-standard"))
        # "folder/" is another git repo inside the project. It has its own commits
        new = [path for path in others if not path.endswith("/") and not stays_out(path)]
        git(self.folder, "add", "-u")
        if new:
            git(self.folder, "add", *FROM_LIST, given=listed(new))
        ignored = [path for path in always if (self.folder / path).is_file() and not stays_out(path)]
        if ignored:
            git(self.folder, "add", "-f", *FROM_LIST, given=listed(ignored))
        if head(self.folder) is None or names(git(self.folder, "diff", "--cached", "--name-only", "-z", "HEAD")):
            git(self.folder, "commit", "--quiet", "--allow-empty", "-m", message)
        return sorted({*env_names(others), *(path for path in others if path.endswith("/") and not is_env(path))})

    def commit_only(self, paths: list[str], message: str) -> None:
        """Commit these files, and nothing else that changed."""
        known = self._tracked() | self._committed()
        there = [path for path in paths if path in known or (self.folder / path).exists()]
        tracked = self._tracked()
        git(self.folder, "add", "-f", "-A", *FROM_LIST,
            given=listed(path for path in there if path in tracked or (self.folder / path).exists()))
        git(self.folder, "commit", "--quiet", "--only", "-m", message, *FROM_LIST, given=listed(there))

    def last_commit(self) -> str:
        return head(self.folder)

    def not_committed(self, paths: list[str]) -> list[str]:
        """The ones of these files that are not in the last commit as they are now."""
        changed, known = set(names(git(self.folder, "diff", "--name-only", "-z", "HEAD"))), self._committed()
        return [path for path in paths if path in changed or path not in known and (self.folder / path).exists()]

    def unstage(self, paths: list[str]) -> None:
        """git forgets what commit_only() prepared. The files do not change."""
        known = self._tracked() | self._committed()
        paths = [path for path in paths if path in known]
        if paths:
            git(self.folder, "reset", "--quiet", *FROM_LIST, given=listed(paths))

    def exposed(self, before: bytes | None, after: bytes | None) -> list[str]:
        """The files that git ignores with the .gitignore `before` and not with `after`, so the next commit can take them.
        Each file has its own line, because one of them can be a key. Only a generated folder is one line."""
        if same(before, after):
            return []
        paths = names(git(self.folder, "ls-files", "-z", "--others"))
        old, new, found = self._ignored(before, paths), self._ignored(after, paths), {}
        for path, rule in old.items():
            if path not in new:
                found.setdefault((_generated_folder(path), rule), []).append(path)
        lines = []
        for (folder, rule), inside in found.items():
            shown = [f"{folder}/ 裡的 {len(inside)} 個檔案"] if folder else inside
            lines += [f"{what}（這一行：{rule}）" for what in shown]
        return sorted(lines)

    def _ignored(self, gitignore: bytes | None, paths: list[str]) -> dict[str, str]:
        """The ones of these files that git ignores with this .gitignore, and the rule. git reads the rules in an empty
        folder with a copy of each .gitignore, so the project does not change."""
        with tempfile.TemporaryDirectory(prefix="vcstage-rules-", ignore_cleanup_errors=True) as place:
            root, folders = Path(place), set()
            for path in paths:
                if path.endswith("/"):   # another git repo. The rule can be only for folders
                    (root / path).mkdir(parents=True, exist_ok=True)
                while (path := path.rpartition("/")[0]) and path not in folders:
                    folders.add(path)
            for path in (f"{folder}/{GITIGNORE}" for folder in folders):
                if (self.folder / path).is_file():
                    (root / path).parent.mkdir(parents=True, exist_ok=True)
                    shutil.copyfile(self.folder / path, root / path)
            if gitignore is not None:
                (root / GITIGNORE).write_bytes(gitignore)
            try:
                # check-ignore does not take GIT_LITERAL_PATHSPECS. With ./ no name is a pattern
                output = git(root, "--no-literal-pathspecs", "--git-dir", str(self.git_folder()), "--work-tree", ".",
                             "check-ignore", "--no-index", "--verbose", "-z", "--stdin",
                             given=listed(f"./{path}" for path in paths))
            except GitError as error:
                if error.detail:
                    raise GitError("check-ignore", error.detail) from error
                return {}   # no file is ignored
        parts = output.split(b"\0")[:-1]   # source, line, rule, path
        return {text(path).removeprefix("./"): text(rule) for rule, path in zip(parts[2::4], parts[3::4]) if not rule.startswith(b"!")}

    def why_it_does_not_open(self) -> str | None:
        """Try a copy without .env: the app applies Migrations at the start, and the data of the student must not change."""
        with tempfile.TemporaryDirectory(prefix="vcstage-try-", ignore_cleanup_errors=True) as place:
            copy = Path(place) / "project"
            try:
                shutil.copytree(self.folder, copy, ignore=_not_in_copy, ignore_dangling_symlinks=True)
            except (shutil.Error, OSError) as error:
                return f"不能複製專案來試開：{error}"
            try:
                return app_opens.why_it_does_not_open(copy)
            except FileNotFoundError:
                return "這台電腦找不到 uv。"


def _generated_folder(path: str) -> str:
    """The outer generated folder that holds this file, or ""."""
    parts = path.split("/")
    return next(("/".join(parts[:end]) for end in range(1, len(parts)) if parts[end - 1].casefold() in GENERATED), "")


def _not_in_copy(folder: str, inside: list[str]) -> set[str]:
    is_junction = getattr(os.path, "isjunction", lambda _path: False)   # new in Python 3.12
    return {name for name in inside
            if name.casefold() in NOT_IN_COPY or is_env(name) or is_junction(os.path.join(folder, name))
            or os.path.islink(os.path.join(folder, name)) and os.path.isdir(os.path.join(folder, name))}
