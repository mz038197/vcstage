"""Did a pull request already pass the workflow Tests with exactly the files of this commit?

    python tests/tested_before.py   run=<number of that run>, or "run=" when the tests must run

The workflow Tests asks this after a push to master. It needs GH_TOKEN and GITHUB_REPOSITORY.
A pull request that passed leaves an artifact with the name tested-<tree>. The tree is git's hash of all the files and
their names, so the same tree is the same content. The artifact alone proves nothing: a fork can also make one with this
name. GitHub itself says which repo and which workflow the run belongs to, and a run of a fork never counts.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from typing import Callable

WORKFLOW = ".github/workflows/tests.yml"


def run_with(tree: str, repo: str, github: Callable[[str], dict]) -> int | None:
    """The run of a pull request of this repo that passed with these files."""
    mark = f"tested-{tree}"
    for artifact in github(f"repos/{repo}/actions/artifacts?name={mark}&per_page=100")["artifacts"]:
        if artifact["name"] != mark or artifact["expired"]:
            continue
        run = github(f"repos/{repo}/actions/runs/{artifact['workflow_run']['id']}")
        if (run["event"] == "pull_request" and run["status"] == "completed" and run["conclusion"] == "success"
                and run["path"] == WORKFLOW and run["repository"]["full_name"] == repo
                and (run["head_repository"] or {}).get("full_name") == repo):
            return run["id"]
    return None


def answer(tree: str, repo: str, github: Callable[[str], dict]) -> str:
    try:
        return f"run={run_with(tree, repo, github) or ''}"
    except (OSError, ValueError, LookupError, TypeError, subprocess.SubprocessError) as error:
        print(f"GitHub gave no answer, so the tests run: {error!r}", file=sys.stderr)
        return "run="


def ask_github(path: str) -> dict:
    return json.loads(subprocess.run(["gh", "api", path], capture_output=True, check=True, timeout=60).stdout)


if __name__ == "__main__":
    head = subprocess.run(["git", "rev-parse", "HEAD^{tree}"], capture_output=True, check=True, text=True).stdout.strip()
    print(answer(head, os.environ["GITHUB_REPOSITORY"], ask_github))
