"""Files in git do not name Claude Code (VC-409): students also use Codex and other tools, so the name is Coding Agent.

Only the texts in ALLOWED and this file have the word. publish/template.py checks only the student copy, and it finds only
the words with one space between them. This test checks all the other files in git too, and it also finds "claude-code".
Students do not get this test, so it does not check their text.
"""

import re
import subprocess
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent

THIS_FILE = "tests/test_coding_agent_name.py"   # it has to name the word that it looks for

# The only texts that can have the word: the file, the text, and the reason. The rest of the file is still checked.
ALLOWED = [
    ("AGENTS.md", 'no file has the words "Claude Code"', "It tells what the publish tool checks."),
    ("AGENTS.md", "`git-guardrails-claude-code`", "It is the name of a skill of Matt Pocock."),
    ("publish/template.py", 'b"claude code" in content.lower()', "The publish tool looks for the word."),
    ("publish/template.py", "寫著「Claude Code」", "The message of the publish tool names the word that it found."),
    ("tests/test_publish_template.py", '"for Claude Code\\n"', "The test gives the publish tool a file with the word."),
]


# Spaces, one line break, "-" or "_" can be between the two parts. "Claude Codex" is not the word.
WORD = re.compile(r"claude(?:[-_]|[^\S\n]*\n?[^\S\n]*)code(?![a-z])", re.IGNORECASE)


def places_with_the_word(repo, allowed=()):
    """Each place in the files that git tracks, as "file:line", without the allowed texts."""
    listed = subprocess.run(["git", "-C", repo, "ls-files", "-z"], check=True, capture_output=True).stdout
    places = []
    for name in listed.decode("utf-8").split("\0"):
        path = repo / name
        if name == THIS_FILE or not path.is_file():  # A deleted file stays in the list until the commit.
            continue
        text = path.read_text(encoding="utf-8", errors="replace")
        for file, words, _ in allowed:
            if file == name:
                text = text.replace(words, "\0" * len(words))   # an allowed text is in one line, so the lines stay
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
    places = places_with_the_word(REPO, ALLOWED)
    assert not places, "這些地方寫了「Claude Code」，請改用「Coding Agent」：\n" + "\n".join(places)


@pytest.mark.parametrize("file, words, reason", ALLOWED)
def test_each_exception_is_still_necessary(file, words, reason):
    assert WORD.search(words) and reason
    assert words in (REPO / file).read_text(encoding="utf-8"), f"{file} 已經沒有這段文字，請把這個例外拿掉：{words}"


def test_an_exception_allows_only_its_own_text_in_its_own_file(tmp_path):
    skill = "`git-guardrails-claude-code`"
    repo = git_repo(tmp_path, {"AGENTS.md": f"{skill}\n{skill} 和 Claude Code\n", "README.md": f"{skill}\n"})
    assert places_with_the_word(repo, [("AGENTS.md", skill, "a name")]) == ["AGENTS.md:2", "README.md:1"]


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
