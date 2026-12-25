"""uv run python -m publish.peas_packages [<package>=<commit> ...]: make shell/peas/packages.txt again, the packages of PEAS.

Example: uv run python -m publish.peas_packages peas-agent-core=<40 letters> peas-agent-mcp=<40 letters>
A package that is not named keeps its commit, and each other package keeps its version. --upgrade takes the newest ones.
It needs a network. The commits must be on GitHub, but on no special branch.
"""

from __future__ import annotations

import argparse
import re
import subprocess
from pathlib import Path

from shell.peas_install import OURS, PACKAGES, PYTHON

FOLDER = PACKAGES.parent
WANTED = FOLDER / "packages.in"   # the four commits, and hatchling: uv builds the four packages with it


def change(text: str, commits: list[str]) -> str:
    """packages.in with other commits: "<package>=<commit>"."""
    for given in commits:
        name, _, commit = given.partition("=")
        if name not in OURS or not re.fullmatch(r"[0-9a-f]{40}", commit):
            raise SystemExit(f"看不懂 {given}。請寫 <套件>=<完整的 commit>，套件是 {'、'.join(OURS)}。")
        text = re.sub(rf"(?m)^({name} @ \S+/archive/)[0-9a-f]{{40}}", rf"\g<1>{commit}", text)
    return text


def without_archive_hashes(text: str) -> str:
    """The commit in the address already fixes the content. GitHub does not promise the same bytes for an archive, and with
    a hash, a change there would stop the installation of each student."""
    return re.sub(r"(?m)^(peas-agent-\S+ @ \S+) \\\n(?: +--hash=\S+(?: \\)?\n)+", r"\1\n", text)


def main() -> None:
    parser = argparse.ArgumentParser(description="重新產生 shell/peas/packages.txt")
    parser.add_argument("commits", nargs="*", metavar="<package>=<commit>")
    parser.add_argument("--upgrade", action="store_true", help="其他的套件也換成最新的版本")
    args = parser.parse_args()
    WANTED.write_text(change(WANTED.read_text(encoding="utf-8"), args.commits), encoding="utf-8", newline="\n")
    # --override: peas-agent-core names a branch for the other three, and our commits must win
    subprocess.run(["uv", "pip", "compile", WANTED.name, "--override", WANTED.name, "--universal", "--python-version", PYTHON,
                    "--generate-hashes", "--no-config", "--no-header", "--no-annotate", "--quiet",
                    *(["--upgrade"] if args.upgrade else []), "-o", PACKAGES.name], cwd=FOLDER, check=True)
    PACKAGES.write_text(without_archive_hashes(PACKAGES.read_text(encoding="utf-8")), encoding="utf-8", newline="\n")
    print(f"完成：{PACKAGES}")


if __name__ == "__main__":
    main()
