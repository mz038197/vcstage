"""The vcstage skill: one copy, SKILL.md says when to read each file in references/, and the files are there."""

import re
import shutil
import subprocess
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
SKILL = REPO / ".agents" / "skills" / "vcstage"
SETUP = REPO / "SETUP.md"
FILES = [SKILL / "SKILL.md", *sorted((SKILL / "references").glob("*.md"))]


def text_of(path):
    return path.read_text(encoding="utf-8")


def test_the_table_in_skill_md_has_each_reference():
    table = re.findall(r"^\|.*\| `references/([\w-]+\.md)` \|$", text_of(SKILL / "SKILL.md"), re.MULTILINE)
    assert sorted(table) == [path.name for path in FILES[1:]]


@pytest.mark.parametrize("path", [*FILES, SETUP], ids=lambda path: path.name)
def test_each_reference_that_a_file_names_is_there(path):
    assert [name for name in re.findall(r"references/([\w-]+\.md)", text_of(path)) if not (SKILL / "references" / name).is_file()] == []


def test_setup_md_has_the_sentence_for_a_project_without_the_steps():
    sentence = re.search(r"^> .*https://github\.com/mz038197/vcstage-template .*$", text_of(SETUP), re.MULTILINE)
    assert ".agents/skills/vcstage/references/update-vcstage.md" in sentence[0]


def test_the_bash_command_prints_a_clone_path_that_every_program_can_open(tmp_path):
    """Git Bash calls the temporary folder /tmp. Other programs on Windows look for that in C:\\tmp (VC-459)."""
    command = re.search(r"```bash\n\s*(.*mktemp.*)\n", text_of(SKILL / "references" / "update-vcstage.md"))[1]
    subprocess.run(["git", "init", "--quiet", "--bare", str(tmp_path / "template.git")], check=True)
    command = command.replace("https://github.com/mz038197/vcstage-template.git", f"'{(tmp_path / 'template.git').as_posix()}'")
    git = Path(shutil.which("git")).resolve()   # on Windows, "bash" alone can be the one of WSL
    bash = next((str(place / "bin" / "bash.exe") for place in git.parents if (place / "bin" / "bash.exe").is_file()), "bash")
    done = subprocess.run([bash, "-c", command], capture_output=True, check=True)
    clone = Path(done.stdout.decode("utf-8").splitlines()[-1])
    try:
        assert (clone / ".git").is_dir()
    finally:
        shutil.rmtree(clone, ignore_errors=True)


def test_the_skill_has_one_copy():
    assert not (REPO / ".claude" / "skills" / "vcstage").exists()
