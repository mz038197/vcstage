"""The line of the 課堂金鑰 in .env (docs/adr/0012): `uv run app` adds it, and it changes nothing else.

The app runs in another process, in a copy of the project. shell.server reads .env when it is imported, so a test that
imports it here would open the .env of this project."""

import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
from dotenv import dotenv_values

from shell import env_key

REPO = Path(__file__).resolve().parent.parent
# `uv run app`, but the stage closes as soon as it is open
APP = """
import sys, uvicorn
uvicorn.run = lambda *args, **options: print("STAGE OPEN")
sys.argv = ["app", "--no-browser"]
from shell import server
server.main()
"""
HELP = ("https://ai.vanscoding.com/portal", "老師的邀請碼", "「複製 API Key」", "貼在 .env", "每次上課", "換新的",
        "不要貼到網頁程式或聊天裡")


@pytest.fixture
def project(tmp_path):
    for name in ("shell", "stage"):
        shutil.copytree(REPO / name, tmp_path / name, ignore=shutil.ignore_patterns("__pycache__", "app.db*"))
    return tmp_path


def open_app(project, **settings):
    """Open VCStage in this project, and give what it printed."""
    env = {name: value for name, value in os.environ.items() if not name.upper().startswith(("MITAC_", "VCR_"))}
    done = subprocess.run([sys.executable, "-c", APP], cwd=project, env={**env, "PYTHONIOENCODING": "utf-8", **settings},
                          stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=60)
    said = done.stdout.decode("utf-8", "replace")
    assert done.returncode == 0 and "STAGE OPEN" in said, said
    return said


def assert_empty_line_with_help(text):
    assert [line for line in text.splitlines() if line.startswith("VCR_API_KEY")] == ["VCR_API_KEY="]
    explanation = text.split("VCR_API_KEY=")[0]
    assert [words for words in HELP if words not in explanation] == []


def test_the_example_has_the_empty_line_with_the_explanation():
    assert_empty_line_with_help((REPO / ".env.example").read_text(encoding="utf-8"))


def test_the_app_makes_env_when_there_is_none(project):
    open_app(project)
    assert_empty_line_with_help((project / ".env").read_text(encoding="utf-8"))
    assert dotenv_values(project / ".env") == {"VCR_API_KEY": ""}


def test_the_app_adds_the_line_one_time_and_keeps_the_rest(project):
    before = "# 我的設定\r\nMITAC_EMAIL=fake@example.com\r\n".encode()
    (project / ".env").write_bytes(before)
    open_app(project)
    after = (project / ".env").read_bytes()
    assert after.startswith(before)
    assert_empty_line_with_help(after.removeprefix(before).decode("utf-8"))
    assert dotenv_values(project / ".env") == {"MITAC_EMAIL": "fake@example.com", "VCR_API_KEY": ""}
    open_app(project)
    assert (project / ".env").read_bytes() == after


@pytest.mark.parametrize("before", [None, b"MITAC_MOCK=1\n"], ids=["no file", "a file"])
def test_mock_mode_writes_no_file(project, before):
    if before:
        (project / ".env").write_bytes(before)
    open_app(project, **({} if before else {"MITAC_MOCK": "1"}))
    assert ((project / ".env").read_bytes() if before else (project / ".env").exists()) == (before or False)


def test_the_app_opens_when_it_cannot_write_env(project):
    file = project / ".env"
    file.write_bytes(b"MITAC_EMAIL=fake@example.com\n")
    file.chmod(0o444)
    try:
        said = open_app(project)
        assert "VCR_API_KEY" in said and ".env.example" in said   # what the student can do
        assert file.read_bytes() == b"MITAC_EMAIL=fake@example.com\n"
    finally:
        file.chmod(0o644)


# --- the file of the student


@pytest.mark.parametrize("before", [
    "VCR_API_KEY=\n", "VCR_API_KEY=fake-1", "A=1\r\nVCR_API_KEY = 'fake-1'\r\nB=2\r\n", "export VCR_API_KEY=fake-1\n",
    "\ufeffVCR_API_KEY=fake-1\n", "VCR_API_KEY\n", 'VCR_API_KEY="fake-1\n', "'VCR_API_KEY'=fake-1\n",
], ids=["empty", "a value", "spaces and quotes", "export", "BOM", "no =", "an open quote", "a quoted name"])
def test_a_line_that_is_there_does_not_change(tmp_path, before):
    file = tmp_path / ".env"
    file.write_bytes(before.encode("utf-8"))
    env_key.add_line(file)
    assert file.read_bytes() == before.encode("utf-8")


@pytest.mark.parametrize("before", ["# VCR_API_KEY=\n", "MY_VCR_API_KEY=1\n", "VCR_API_KEY_OLD=1\n", "A=VCR_API_KEY=1\n"])
def test_another_line_with_the_name_does_not_count(tmp_path, before):
    file = tmp_path / ".env"
    file.write_text(before, encoding="utf-8")
    env_key.add_line(file)
    assert dotenv_values(file)["VCR_API_KEY"] == ""


@pytest.mark.parametrize("before, ending", [
    (b"A=1\r\nB=2", b"\r\n"), (b"A=1\nB=2", b"\n"), (b"\xef\xbb\xbfA=1\r\nB=2\r\n", b"\r\n"),
], ids=["CRLF, no end of line", "LF, no end of line", "BOM"])
def test_the_new_lines_have_the_line_endings_of_the_file(tmp_path, before, ending):
    file = tmp_path / ".env"
    file.write_bytes(before)
    env_key.add_line(file)
    after = file.read_bytes()
    assert after.startswith(before)
    assert set(re.findall(rb"\r\n|\r|\n", after)) == {ending}
    assert dotenv_values(file) == {"A": "1", "B": "2", "VCR_API_KEY": ""}


def test_a_file_that_is_not_utf_8_does_not_change(tmp_path):
    file = tmp_path / ".env"
    before = "# 金鑰\nA=1\n".encode("big5")
    file.write_bytes(before)
    env_key.add_line(file)
    assert file.read_bytes() == before
