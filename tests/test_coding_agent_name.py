"""No file in git names Claude Code (VC-409): students also use Codex and other tools, so the name is Coding Agent.

Only the repo of the teacher has this check. .gitattributes keeps it out of the download zip.
"""

import re
import subprocess
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent

# A file that must have the word, with the reason.
ALLOWED = {
    "tests/test_coding_agent_name.py": "The check has to name the word that it looks for.",
}


# Spaces, one line break, "-" or "_" can be between the two parts. "Claude Codex" is not the word.
WORD = re.compile(r"claude(?:[-_]|[^\S\n]*\n?[^\S\n]*)code(?![a-z])", re.IGNORECASE)


def places_with_the_word(repo):
    """Each place in the files that git tracks, as "file:line"."""
    listed = subprocess.run(["git", "-C", repo, "ls-files", "-z"], check=True, capture_output=True).stdout
    places = []
    for name in listed.decode("utf-8").split("\0"):
        path = repo / name
        if name in ALLOWED or not path.is_file():  # A deleted file stays in the list until the commit.
            continue
        text = path.read_text(encoding="utf-8", errors="replace")
        places += [f"{name}:{text.count(chr(10), 0, found.start()) + 1}" for found in WORD.finditer(text)]
    return places


def git_repo(folder, files):
    subprocess.run(["git", "init", "-q", folder], check=True)
    for name, text in files.items():
        path = folder / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    subprocess.run(["git", "-C", folder, "add", "-A"], check=True)
    return folder


def test_no_file_in_git_has_the_word():
    places = places_with_the_word(REPO)
    assert not places, "這些地方寫了「Claude Code」，請改用「Coding Agent」：\n" + "\n".join(places)


@pytest.mark.parametrize("word", ["Claude Code", "claude code", "ClaudeCode", "claude-code", "CLAUDE_CODE", "Claude\nCode"])
def test_the_word_is_found_with_its_file_and_line(tmp_path, word):
    repo = git_repo(tmp_path, {"docs/說明.md": f"# 說明\n\n請用 {word} 打開專案。\n"})
    assert places_with_the_word(repo) == ["docs/說明.md:3"]


@pytest.mark.parametrize("text", [
    "這份 skill 在 `.claude/skills/vcstage/`。",
    "老師的檔案是 CLAUDE.md。",
    "請 Coding Agent 修改網頁。",
    "可以用 Claude Codex 或其他工具。",
    "- Claude\n- code",
])
def test_a_similar_text_is_not_found(tmp_path, text):
    assert places_with_the_word(git_repo(tmp_path, {"README.md": text})) == []


def test_a_file_that_is_not_in_git_is_not_read(tmp_path):
    repo = git_repo(tmp_path, {"README.md": "Coding Agent"})
    (repo / "my-notes.md").write_text("Claude Code", encoding="utf-8")
    assert places_with_the_word(repo) == []
