"""How this program runs git. No hook, signature, question or background work of git can stop it or stay behind."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path
from typing import Iterable

SECONDS = 300
SETTINGS = {"core.hooksPath": os.devnull, "commit.gpgSign": "false", "core.fsmonitor": "false", "gc.auto": "0",
            "maintenance.auto": "false", "core.safecrlf": "false", "core.quotePath": "false",
            "i18n.commitEncoding": "utf-8", "http.lowSpeedLimit": "1", "http.lowSpeedTime": "20"}
# These would send git to another repo, for example when a git hook starts this program
OTHER_REPO = ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_OBJECT_DIRECTORY", "GIT_COMMON_DIR", "GIT_NAMESPACE",
              "GIT_PREFIX", "GIT_GLOB_PATHSPECS", "GIT_NOGLOB_PATHSPECS", "GIT_ICASE_PATHSPECS")


class Stop(Exception):
    """Why the program stops: one sentence for the student, with the next step. `detail` can follow it."""

    def __init__(self, text: str, detail: str = ""):
        super().__init__(text)
        self.detail = detail


class GitError(Stop):
    def __init__(self, word: str, message: str):
        super().__init__(f"git {word} 沒有成功，請讓 Coding Agent 照下面 git 的訊息處理，再試一次。", message.strip())


def git(folder: Path, *words: str, given: bytes | None = None, settings: Iterable[str] = ()) -> bytes:
    """The output of git. Paths are names, never patterns."""
    env = {name: value for name, value in os.environ.items() if name.upper() not in OTHER_REPO}
    env |= {"GIT_TERMINAL_PROMPT": "0", "GCM_INTERACTIVE": "never", "GIT_LITERAL_PATHSPECS": "1",
            "GIT_OPTIONAL_LOCKS": "0", "LC_ALL": "C"}
    options = [f"{name}={value}" for name, value in SETTINGS.items()] + list(settings)
    source = {"stdin": subprocess.DEVNULL} if given is None else {"input": given}
    try:
        done = subprocess.run(["git", *(word for option in options for word in ("-c", option)), *words],
                              cwd=folder, env=env, capture_output=True, timeout=SECONDS, **source)
    except FileNotFoundError as error:
        raise Stop("這台電腦找不到 git，請先安裝 git，再試一次。") from error
    except subprocess.TimeoutExpired as error:
        raise GitError(words[0], f"等了 {SECONDS} 秒還沒有做完。") from error
    if done.returncode:
        raise GitError(words[0], text(done.stderr))
    return done.stdout


def text(output: bytes) -> str:
    return output.decode("utf-8", "surrogateescape")


def names(output: bytes) -> list[str]:
    """The items of an output of git with -z."""
    return [text(item) for item in output.split(b"\0") if item]


def listed(paths: Iterable[str]) -> bytes:
    """For --pathspec-from-file=- --pathspec-file-nul."""
    return b"".join(path.encode("utf-8", "surrogateescape") + b"\0" for path in paths)


def is_root(folder: Path) -> bool:
    """Is this folder itself the top of a git repo? A folder inside another repo is not."""
    try:
        top = text(git(folder, "rev-parse", "--show-toplevel")).rstrip("\n")
        return bool(top) and os.path.samefile(top, folder)
    except GitError:
        if (folder / ".git").exists():   # it has its own git, but git cannot use it
            raise
        return False


def head(folder: Path) -> str | None:
    """The last commit, or None in a repo without a commit."""
    try:
        return text(git(folder, "rev-parse", "--verify", "--quiet", "HEAD^{commit}")).strip()
    except GitError:
        return None
