"""The vcstage skill: one copy, SKILL.md says when to read each file in references/, and the files are there."""

import re
import shutil
import subprocess
from pathlib import Path

import pytest

from shell import page_question, peas_agreement, peas_tools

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


def test_each_code_that_a_page_reads_about_is_a_code_of_vcstage():
    comment = text_of(REPO / "stage" / "agent.js").split("const agent =")[0]
    told = set(re.findall(r'"([a-z]+_[a-z_]+)"', comment))
    assert {"not_linked", "source_closed", "agent_not_created"} <= told <= set(page_question.ERRORS)
    skill = text_of(SKILL / "references" / "ask-agent-from-page.md")
    assert {"not_linked", "source_closed"} <= set(re.findall(r"`([a-z]+_[a-z]+)`", skill)) & set(page_question.ERRORS)


def test_the_skill_names_each_choice_of_a_peas_agent():
    told = text_of(SKILL / "references" / "peas-agent.md")
    assert [key for key in ("model", *peas_tools.NEW_AGENT) if f"`{key}`" not in told] == []


def test_the_skill_keeps_the_agreement_for_the_student():
    rules = text_of(SKILL / "SKILL.md")
    agreed = peas_agreement.path(REPO).relative_to(REPO).as_posix()
    key = "~/" + peas_agreement.KEY_FILE.relative_to(Path.home()).as_posix()
    line = next(line for line in rules.splitlines() if agreed in line)
    assert key in line and "學生自己" in line


def test_the_student_reads_about_each_group_of_tools(tmp_path):
    for_students = text_of(SETUP).split("\n## 給老師")[0]
    part = for_students.split("\n### 三組工具\n")[1].split("\n### ")[0]
    groups = [group["name"] for group in peas_tools.shown(tmp_path, "cook", lambda: (None, ""))["groups"]]
    assert len(groups) == 3 and [name for name in groups if f"**{name}**" not in part] == []


@pytest.mark.parametrize("case, shown, not_shown", [
    ("以前在 Agent Builder 選好的 agent，用 PEAS 也可以用", ["直接回答", "沒有提示"], ["一句話", "建立 agent"]),   # C1
    ("以前沒有選過，專案有可以用的 agent", ["一句話", "貼給 Coding Agent"], ["建立 agent"]),   # C2
    ("以前沒有選過，專案也沒有可以用的 agent", ["只有「＋ 建立 agent」"], ["一句話"]),   # C3
    ("以前在 Agent Builder 選好的 agent，專案裡沒有它的 Agent 設定",
     ["這個網頁需要", "「自己建立」", "「打開「連線設定」」"], ["一句話", "直接回答"]),   # C4
    ("以前在 Agent Builder 選好的 agent，它的 Agent 設定寫錯了", ["這個網頁需要", "寫錯了什麼"], ["自己建立", "直接回答"]),   # C5
], ids=["C1", "C2", "C3", "C4", "C5"])
def test_the_student_reads_what_happens_with_peas_when_a_page_names_no_agent(case, shown, not_shown):
    """One case for each row of the table of VC-553. What VCStage does is in test_peas_page_question.py."""
    [text] = re.findall(rf"^  - {case}：(.*)$", text_of(SETUP), re.MULTILINE)
    assert all(words in text for words in shown) and not any(words in text for words in not_shown)


def test_the_skill_has_one_copy():
    assert not (REPO / ".claude" / "skills" / "vcstage").exists()
