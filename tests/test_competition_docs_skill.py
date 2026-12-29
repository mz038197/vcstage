"""The competition-docs skill in VCStage (VC-778): students get the copy from vanscoding-skills, and 更新 VCStage brings it."""

import hashlib
import json
from pathlib import Path

from test_update_vcstage import built, section, world, write  # noqa: F401 (fixture)

REPO = Path(__file__).resolve().parent.parent
SKILL = REPO / ".agents" / "skills" / "competition-docs"
LOCK = json.loads((Path(__file__).with_name("competition_docs_skill.json")).read_text(encoding="utf-8"))
SETUP = REPO / "SETUP.md"
AGENTS = REPO / "AGENTS.md"
DOCS = ".agents/skills/competition-docs/"
STUDENT = {"比賽文件/進度.md": "進度：學生寫的\n", "比賽文件/共用答案.md": "一句話：學生的作品\n"}


def text_of(path):
    return path.read_text(encoding="utf-8")


def digest(path):
    data = path.read_bytes()
    if b"\0" not in data:
        data = data.replace(b"\r\n", b"\n")
    return hashlib.sha256(data).hexdigest()


def skill_files():
    return sorted(path.relative_to(SKILL).as_posix() for path in SKILL.rglob("*") if path.is_file())


def part_of(path, heading):
    return text_of(path).split(f"\n{heading}\n")[1].split("\n## ")[0]


# --- the copy in this repo


def test_the_skill_is_the_recorded_copy_from_vanscoding_skills():
    assert SKILL.is_dir()
    assert not (REPO / ".claude" / "skills" / "competition-docs").exists()
    assert skill_files() == sorted(LOCK["files"])
    assert {name: digest(SKILL / name) for name in skill_files()} == LOCK["files"]
    assert f'version: "{LOCK["version"]}"' in text_of(SKILL / "SKILL.md")
    told = text_of(AGENTS)
    assert LOCK["commit"] in told and LOCK["version"] in told and LOCK["path"] in told
    assert "competition-docs" in told and "vanscoding-skills" in told


def test_setup_md_tells_the_student_how_to_start():
    told = part_of(SETUP, "## 比賽文件")
    students = text_of(SETUP).split("\n## 給老師")[0]
    assert "我要準備育秀盃" in told
    assert "不用另外安裝" in told or "不用另外裝" in told
    assert "`.agents/skills/competition-docs/`" in told
    assert "`比賽文件/`" in told
    assert "我要準備育秀盃" in students


# --- 更新 VCStage


def publish_skill(world, files, number="3"):
    world.publish({DOCS + path: text for path, text in files.items()}, number)


def test_an_old_project_gets_the_skill_with_an_update(world):
    files = {"SKILL.md": "docs1\n", "scripts/competition_docs.py": "print(1)\n"}
    publish_skill(world, files)
    said = world.ok("check")
    assert set(DOCS + path for path in files) <= set(section(said, "新增"))
    world.ok("start")
    world.ok("finish")
    for path, text in files.items():
        assert world.text(DOCS + path) == text


def test_an_update_replaces_the_skill_the_student_installed_and_keeps_their_documents(world):
    files = {"SKILL.md": "docs-new\n", "scripts/competition_docs.py": "print(2)\n"}
    publish_skill(world, files)
    write(world.project, {DOCS + "SKILL.md": "docs-old\n", DOCS + "scripts/competition_docs.py": "print(0)\n",
                          DOCS + "old.md": "from npx\n", **STUDENT})
    world.commit()
    said = world.ok("check")
    asked = section(said, "要問學生")
    assert not [line for line in asked if line.startswith(DOCS)]
    assert not [line for line in section(said, "要合併") if line.startswith(DOCS)]
    world.ok("start")
    world.ok("finish")
    for path, text in files.items():
        assert world.text(DOCS + path) == text
    for path, text in STUDENT.items():
        assert world.text(path) == text
    copies = [path for path in world.project.rglob("SKILL.md")
              if path.parent.name == "competition-docs" and ".git" not in path.parts]
    assert len(copies) == 1


def test_an_update_removes_the_claude_copy_of_the_skill_the_student_installed(world):
    files = {"SKILL.md": "docs-new\n", "scripts/competition_docs.py": "print(2)\n"}
    publish_skill(world, files)
    write(world.project, {".claude/skills/competition-docs/SKILL.md": "docs-old\n",
                          ".claude/skills/competition-docs/scripts/competition_docs.py": "print(0)\n", **STUDENT})
    world.commit()
    said = world.ok("check")
    assert ".claude/skills/competition-docs/SKILL.md" in section(said, "刪除")
    world.ok("start")
    world.ok("finish")
    assert not (world.project / ".claude/skills/competition-docs").exists()
    for path, text in files.items():
        assert world.text(DOCS + path) == text
    for path, text in STUDENT.items():
        assert world.text(path) == text
    copies = [path for path in world.project.rglob("SKILL.md")
              if path.parent.name == "competition-docs" and ".git" not in path.parts]
    assert len(copies) == 1
