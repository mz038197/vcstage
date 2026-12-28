"""DESIGN.md in 更新 VCStage and 恢復原本的 (docs/adr/0011 and 0023, VC-752). It belongs to the student: an update adds it
only when nothing has its name. The commands and the small repos are the ones of test_update_vcstage.py."""

import os
import re
from pathlib import Path

import pytest

from test_update_vcstage import VERSION, built, git, section, write  # noqa: F401 (fixtures)
from test_update_vcstage import world as two_versions  # noqa: F401

REPO = Path(__file__).resolve().parent.parent
OURS, NAME = "our style\n", "DESIGN.md"
LOOK = {"stage/look/look.json": "{}\n", "stage/look/logo.svg": "<svg/>\n"}


@pytest.fixture
def world(two_versions):  # noqa: F811
    """The newest publication has a DESIGN.md. The project is older and has none."""
    two_versions.publish({NAME: OURS}, "3")
    return two_versions


def names(world):
    """As the disk has them, because on Windows design.md also answers to DESIGN.md."""
    return [name for name in os.listdir(world.project) if name.casefold() == NAME.casefold()]


def update(world):
    """Each command of an update that needs no answer, and what they say."""
    return [world.ok(command) for command in ("check", "start", "finish")]


# --- a project without the file
def test_an_update_adds_the_file_and_says_so(world):
    for said in update(world):
        assert NAME in section(said, "新增")
    assert world.text(NAME) == OURS
    assert NAME in world.committed() and NAME not in world.committed("HEAD~1")
    assert git(world.project, "status", "--porcelain") == ""


def test_the_file_comes_back_after_the_student_deleted_it(world):
    update(world)
    write(world.project, {NAME: None})
    world.publish({"shell/a.py": "a4\n"}, "4")   # the DESIGN.md of the two versions is the same
    assert NAME in section(update(world)[-1], "新增")
    assert world.text(NAME) == OURS


def test_a_rule_in_gitignore_does_not_keep_the_added_file_out_of_the_update(world):
    write(world.project, {".gitignore": ".vcstage/\n*.md\n"})
    update(world)
    assert NAME in world.committed()


def test_a_version_without_the_file_adds_nothing(world):
    world.publish({NAME: None}, "4")
    assert not [said for said in update(world) if NAME in said]
    assert names(world) == []


def test_a_version_without_the_file_does_not_delete_the_one_of_the_project(world):
    update(world)
    world.publish({NAME: None, "shell/a.py": "a4\n"}, "4")
    assert not [said for said in update(world) if NAME in said]
    assert world.text(NAME) == OURS


# --- something has the name
@pytest.mark.parametrize("name", [NAME, "design.md", "Design.MD"])
@pytest.mark.parametrize("is_ignored", [False, True])
def test_a_file_of_the_student_stays(world, name, is_ignored):
    write(world.project, {name: "my style\r\n"})
    if is_ignored:
        write(world.project, {".gitignore": f".vcstage/\n{name}\n"})
    assert not [said for said in update(world) if NAME in said]
    assert names(world) == [name]
    assert (world.project / name).read_bytes() == b"my style\r\n"
    assert (name in world.committed()) is not is_ignored


def test_the_update_does_not_compare_the_file_that_we_changed(world):
    update(world)
    world.publish({NAME: "our new style\n", "shell/a.py": "a4\n"}, "4")
    assert not [said for said in update(world) if NAME in said]
    assert world.text(NAME) == OURS


@pytest.mark.parametrize("inside", [{}, {"DESIGN.md/小圖.txt": "mine\n"}])
def test_a_folder_with_the_name_stays(world, inside):
    (world.project / NAME).mkdir()
    write(world.project, inside)
    assert not [said for said in update(world) if NAME in said]
    assert (world.project / NAME).is_dir()
    assert {path for path in world.files() if path.startswith(NAME)} == set(inside)


def test_a_link_to_a_file_that_is_gone_stays(world):
    try:
        (world.project / NAME).symlink_to(world.place / "gone.md")
    except OSError:   # Windows needs a permission for a link
        return
    update(world)
    assert (world.project / NAME).is_symlink() and not (world.place / "gone.md").exists()


# --- an update with a question, and an update that goes back
def test_the_file_is_there_after_a_question(world):
    write(world.project, {"stage/db.js": None})
    world.ok("start")
    world.ok("choose", "mine", "stage/db.js")
    assert NAME in section(world.ok("finish"), "新增")
    assert NAME in world.committed()


def test_cancel_takes_the_added_file_away(world):
    before = world.files()
    world.ok("start")
    assert world.text(NAME) == OURS
    world.ok("cancel")
    assert world.files() == before
    assert git(world.project, "status", "--porcelain") == ""


def test_an_app_that_does_not_open_takes_the_added_file_away(world):
    before = world.files()
    world.ok("start")
    world.app_fails()
    assert world.run("finish").returncode == 1
    assert world.files() == before


@pytest.mark.parametrize("command, path", [("start", NAME), ("start", "shell/a.py"), ("finish", VERSION)])
def test_cancel_after_a_crash_takes_the_added_file_away(world, command, path):
    before = world.files()
    if command == "finish":
        world.ok("start")
    world.goes_off_at("open", f"專案/{path}")
    assert world.run(command).returncode == 9
    world.is_on_again()
    world.ok("cancel")
    assert world.files() == before


@pytest.mark.parametrize("command", ["cancel", "finish"])
def test_going_back_does_not_touch_the_file_that_the_student_had(world, command):
    write(world.project, {NAME: "my style\n"})
    world.ok("start")
    write(world.project, {NAME: "my later style\n"})
    world.app_fails()
    world.run(command)
    assert world.text(NAME) == "my later style\n"
    assert world.text("shell/a.py") == "a1\n"


def test_what_the_student_wrote_in_the_added_file_is_saved_before_it_goes(world):
    world.ok("start")
    write(world.project, {NAME: "our style and mine\n"})
    said = world.ok("cancel")
    assert names(world) == []
    assert [Path(line.split("：", 1)[1]).read_bytes() for line in section(said, "已經另外保存")] == [b"our style and mine\n"]


@pytest.mark.parametrize("command", ["cancel", "finish"])
def test_a_folder_that_took_the_place_of_the_added_file_stays(world, command):
    """The folder is of the student, so it does not go away and does not get into the commit of the update."""
    world.ok("start")
    write(world.project, {NAME: None})
    write(world.project, {"DESIGN.md/.env": "SECRET=1\n"})
    world.ok(command)
    assert world.text("DESIGN.md/.env") == "SECRET=1\n"
    assert not [path for path in world.committed() if path.startswith(NAME)]
    assert "已經是最新版" in world.ok("check") if command == "finish" else world.text("shell/a.py") == "a1\n"


# --- 恢復原本的, and the 外觀
def restore(world):
    listed = world.ok("restore-list")
    return listed, world.ok("restore", listed.splitlines()[-1].split()[-1])


@pytest.mark.parametrize("mine", ["my style\n", None])
def test_a_restore_never_adds_or_changes_the_file_or_the_look(world, mine):
    update(world)
    write(world.project, {NAME: mine, **LOOK, "shell/a.py": "broken\n"})
    for said in restore(world):
        assert NAME not in said and "stage/look" not in said
    assert world.text("shell/a.py") == "a2\n"
    assert world.files().get(NAME) == (mine and mine.encode())
    assert {path: world.text(path) for path in LOOK} == LOOK


def test_an_update_never_touches_the_look(world):
    write(world.project, LOOK)
    assert not [said for said in update(world) if "stage/look" in said]
    assert {path: world.text(path) for path in world.files() if path.startswith("stage/look/")} == LOOK


# --- the file that the students get
def test_our_file_has_no_colour_values_and_says_where_they_are():
    text = (REPO / NAME).read_text(encoding="utf-8")
    assert "stage/look/" in text
    assert not re.search(r"#[0-9a-fA-F]{3,8}\b|\b(?:rgb|hsl|oklch)a?\(", text)
