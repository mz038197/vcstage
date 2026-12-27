"""恢復原本的 (docs/adr/0011, VC-456): the commands restore-list and restore of shell/update_vcstage.

The project is from publication 3, and publication 4 is the newest one. uv is the real one, without a network."""

import json
import os
import shutil
import subprocess

import pytest

from shell.tool_port import take_lock
from test_update_packages import FIRST, add, built, change, packages, uv, versions  # noqa: F401
from test_update_vcstage import (SECRET, SKILL, VERSION, docs_stayed, git, remove_tree, saved, section, world, write,  # noqa: F401
                                 write_docs)

GOES, BACK = "這些檔案會換回原版", "這些檔案不見了"
OWN, PACKAGES = "留著你在 shell/ 新增的檔案", "留著你加的 Python 套件"
STILL_BROKEN = 3


def agree(world):
    """The code that the list gives for the restore."""
    return world.ok("restore-list").splitlines()[-1].split()[-1]


def restore(world, **options):
    done = world.run("restore", agree(world), **options)
    return done.returncode, done.stdout.decode("utf-8"), done.stderr.decode("utf-8")


def restore_ok(world):
    code, said, problem = restore(world)
    assert (code, problem) == (0, "")
    return said


def clean(world):
    return git(world.project, "status", "--porcelain", "-z") == ""


# --- the list, and the agreement
def test_the_list_names_what_goes_away_and_changes_no_file(world):
    write(world.project, {"shell/a.py": "broken\n", "shell/b.py": None, SKILL + "SKILL.md": "skill1\nmine\n",
                          "stage/db.js": "db2\nmine\n", "stage/index.html": "my page\n", "shell/mine/own.py": "x\n",
                          "shell/__pycache__/a.pyc": "x"})
    before = world.state()
    said = world.ok("restore-list")
    assert world.state() == before
    assert "2027-01-03（3333333）" in said and "4444444" not in said
    assert section(said, GOES) == [SKILL + "SKILL.md", "shell/a.py（內容和原版完全不同，可能是你自己的檔案）", "stage/db.js"]
    assert section(said, BACK) == ["shell/b.py"]
    assert section(said, OWN) == ["shell/mine/own.py"]
    assert "vcstage skill" in said and "同意" in said and "index.html" not in said


def test_the_list_tells_how_to_see_the_difference(world):
    write(world.project, {"shell/a.py": "a3\r\nmine\r\n"})
    line = next(line for line in world.ok("restore-list").splitlines() if "git diff" in line)
    words = [part for part in line.replace("<檔案>", "shell/a.py").split('"') if part.strip()]
    done = subprocess.run([*words[0].split(), *words[1:]], cwd=world.place, capture_output=True)
    shown = done.stdout.decode("utf-8").splitlines()
    assert [text.strip() for text in shown if text[0] in "+-" and text[:3] not in ("+++", "---")] == ["+mine"]


def test_a_restore_is_not_possible_without_the_list(world):
    write(world.project, {"shell/a.py": "broken\n"})
    world.stops("restore", "restore-list")
    world.stops("restore", "restore-list", "yes")


@pytest.mark.parametrize("later", [{"shell/a.py": "broken, and more work\n"}, {"shell/b.py": "new work\n"},
                                   {VERSION: "{}"}])
def test_a_change_after_the_list_needs_a_new_agreement(world, later):
    """The student agreed only to the changes in the list."""
    write(world.project, {"shell/a.py": "broken\n"})
    code = agree(world)
    write(world.project, later)
    world.stops("restore", "讓學生看過新的清單", code)
    assert agree(world) != code


def test_other_work_after_the_list_needs_no_new_agreement(world):
    write(world.project, {"shell/a.py": "broken\n"})
    code = agree(world)
    write(world.project, {"stage/index.html": "later\n", "shell/own.py": "x\n"})
    world.commit()
    world.ok("restore", code)
    assert world.text("stage/index.html") == "later\n" and world.text("shell/own.py") == "x\n"


def test_a_project_that_is_as_published_needs_no_restore(world):
    write(world.project, {"stage/index.html": "my page\n", "shell/own.py": "x\n"})
    before = world.state()
    said = world.ok("restore-list")
    assert "不用恢復" in said and "restore <" not in said and section(said, OWN) == ["shell/own.py"]
    assert "不用恢復" in world.ok("restore", "any")
    assert world.state() == before


# --- the restore
def test_all_published_files_go_back_and_the_work_of_the_student_stays(world):
    student = {"stage/index.html": "my page\n", "stage/db/app.db": "my data\n", "tools/add_note.py": "mine\n",
               "tools/my_tool.py": "x\n", "agents.json": "{}\n", "agents/me.md": "me\n", "README.md": "my readme\n",
               ".env": SECRET, "shell/own.py": "own\n", ".agents/skills/mine/SKILL.md": "mine\n",
               SKILL + "own.md": "own\n"}
    write(world.project, {**student, "shell/a.py": "broken\n", "shell/b.py": None, "stage/db.js": "broken\n",
                          "SETUP.md": "x\n", ".gitignore": None, SKILL + "SKILL.md": "mine\n"})
    said = restore_ok(world)
    for path, text in {**student, "shell/a.py": "a3\n", "shell/b.py": "b1\n", "stage/db.js": "db2\n",
                       "SETUP.md": "setup1\n", SKILL + "SKILL.md": "skill1\n",
                       ".gitignore": world.show(".gitignore", "HEAD~2"), VERSION: world.show(VERSION, "HEAD~2")}.items():
        assert world.text(path) == text
    assert section(said, "換回原版的檔案") == [path + "（內容和原版完全不同，可能是你自己的檔案）"
                                       for path in (SKILL + "SKILL.md", "SETUP.md", "shell/a.py", "stage/db.js")]
    assert section(said, "補回來的檔案") == [".gitignore", "shell/b.py"]
    assert section(said, OWN) == ["shell/own.py"]
    assert "打得開了" in said and "push" in said and "secret" not in said
    assert world.log() == ["把 VCStage 恢復成原本的 2027-01-03（3333333）", "恢復原本的 VCStage 以前，先保存現在的樣子", "student"]
    assert world.show("shell/a.py", "HEAD~1") == "broken\n"
    assert not [path for at in ("HEAD", "HEAD~1") for path in world.committed(at) if path.startswith(".env")]
    changed = git(world.project, "show", "--format=", "--name-only", "-z", "HEAD").split("\0")[:-1]
    assert sorted(changed) == [SKILL + "SKILL.md", ".gitignore", "SETUP.md", "shell/a.py", "shell/b.py", "stage/db.js"]
    assert clean(world)
    assert "不用恢復" in world.ok("restore-list")
    assert section(world.ok("check"), "換成新版") == ["pyproject.toml", "shell/a.py", "uv.lock"]   # the update still works


@pytest.mark.parametrize("mine", ["my rules\n", None])
@pytest.mark.parametrize("project", ["new", "from before we had the file"])
def test_a_restore_never_touches_the_agents_file(world, project, mine):
    """It is a file of the student (VC-472)."""
    world.publish({"AGENTS.md": "published\n"}, "5")
    if project == "new":
        world.make_project()
        write(world.project, {"AGENTS.md": mine})
    elif mine:
        write(world.project, {"AGENTS.md": mine})
    original = world.text("shell/a.py")
    write(world.project, {"shell/a.py": "broken\n"})
    assert "AGENTS.md" not in world.ok("restore-list")
    assert "AGENTS.md" not in restore_ok(world)
    assert world.text("shell/a.py") == original
    assert world.files().get("AGENTS.md") == (mine and mine.encode("utf-8"))


def test_a_broken_program_that_is_committed_and_ignored_files_come_back(world):
    write(world.project, {"shell/a.py": "broken\n", "stage/db.js": None, ".gitignore": "shell/\n"})
    world.commit()
    write(world.project, {"shell/a.py": "broken again\n"})
    world.commit()
    restore_ok(world)
    assert world.show("shell/a.py") == "a3\n" and world.show("stage/db.js") == "db2\n"
    assert len(world.log()) == 4 and clean(world)


@pytest.mark.parametrize("damage", ["no shell", "nothing published is left"])
def test_a_project_without_the_program_comes_back(world, damage):
    remove_tree(world.project / "shell")
    if damage != "no shell":
        remove_tree(world.project / ".agents")
        for path in ("stage/db.js", "pyproject.toml", "uv.lock", ".gitignore", "SETUP.md", VERSION):
            (world.project / path).unlink()
        write(world.project, {".env": SECRET, "tools/.env": SECRET, ".venv/x.py": "x\n", ".vcstage/connection.key": "code"})
    if damage == "no shell":
        world.commit()
    restore_ok(world)
    assert world.text("shell/a.py") == "a3\n" and world.text("shell/新的/檔案.py") == "new\n"
    assert world.show(VERSION) == world.text(VERSION) and "3" * 40 in world.text(VERSION)
    assert not [path for at in ("HEAD", "HEAD~1") for path in world.committed(at)
                if ".env" in path or path.startswith(".v")]


@pytest.mark.parametrize("content", [None, "{"])
def test_a_version_file_that_is_gone_or_broken_comes_from_the_git_history(world, content):
    write(world.project, {VERSION: content, "shell/a.py": "broken\n"})
    world.commit()
    said = world.ok("restore-list")
    assert VERSION in section(said, GOES if content else BACK)
    restore_ok(world)
    assert "3" * 40 in world.show(VERSION) and world.text("shell/a.py") == "a3\n"


def test_a_project_from_the_first_publication_gets_no_version_file(world):
    first = git(world.template, "rev-list", "--max-parents=0", "HEAD").strip()
    remove_tree(world.project)
    git(world.place, "clone", "--quiet", str(world.template), str(world.project))
    git(world.project, "checkout", "--quiet", "-B", "main", first)
    remove_tree(world.project / ".git")
    git(world.project, "init", "--quiet")
    world.commit()
    write(world.project, {"shell/a.py": "broken\n"})
    assert "（第一版）" in restore_ok(world)
    assert world.text("shell/a.py") == "a1\n" and VERSION not in world.files()
    write(world.project, {VERSION: "{"})
    world.stops("restore-list", "請找老師")


def test_a_file_of_another_version_is_a_file_of_the_student(world):
    """The student kept it when an update deleted it."""
    write(world.project, {"shell/gone/old.py": "mine\n", "shell/a.py": "broken\n"})
    said = world.ok("restore-list")
    assert section(said, OWN) == ["shell/gone/old.py"] and "old.py" not in "".join(section(said, GOES))
    restore_ok(world)
    assert world.text("shell/gone/old.py") == "mine\n"


def test_line_ends_are_no_change(world):
    write(world.project, {"shell/a.py": "a3\r\n", "shell/b.py": "b1\n", "stage/db.js": "x\r\ndb2\r\n"})
    assert section(world.ok("restore-list"), GOES) == ["stage/db.js"]
    restore_ok(world)
    assert world.files()["stage/db.js"] == b"db2\r\n"


# --- .gitignore
RULES = ".env\n.venv/\n.vcstage/\n__pycache__/\n"   # the published ones
EXPOSED = ".gitignore 換過以後，git 不再擋住這些檔案"


def test_files_that_only_the_student_ignored_are_named_and_not_committed(world):
    write(world.project, {".gitignore": RULES + "gkey.json\n/private/\nnode_modules/\n/venv/\n*.bak\n!keep.bak\n",
                          "gkey.json": SECRET, "tools/gkey.json": SECRET, "private/a.txt": SECRET, "a.bak": "x\n",
                          "keep.bak": "x\n", ".env": SECRET, ".venv/x.py": "x\n", "stage/own/.gitignore": "*.txt\n",
                          "stage/own/safe.txt": SECRET, "shell/a.py": "broken\n"})
    write(world.project, {f"node_modules/p{number}/x.js": "x\n" for number in range(30)})
    write(world.project, {f"venv/Lib/{number}.py": "x\n" for number in range(7)})
    write(world.project, {f"private/key-{number}.pem": SECRET for number in range(8)})   # a key file is never only a number
    lines = ["a.bak（這一行：*.bak）", "gkey.json（這一行：gkey.json）", "private/a.txt（這一行：/private/）",
             *(f"private/key-{number}.pem（這一行：/private/）" for number in range(8)),
             "private/repo/（這一行：/private/）",
             "tools/gkey.json（這一行：gkey.json）", "venv/ 裡的 7 個檔案（這一行：/venv/）"]
    git(world.project, "init", "--quiet", "private/repo")
    listed = section(world.ok("restore-list"), EXPOSED)
    many = [line for line in listed if line.startswith("node_modules/")]
    assert [line for line in listed if line not in many] == lines
    assert len(many) == 1 and "30 個檔案" in many[0] and many[0].endswith("（這一行：node_modules/）")
    said = restore_ok(world)
    assert section(said, EXPOSED) == listed and "金鑰" in said and "加回 .gitignore" in said
    for at in ("HEAD", "HEAD~1"):
        assert not [path for path in world.committed(at) if path.startswith(("gkey", "tools/gkey", "private", "node_", "venv"))]
    assert "keep.bak" in world.committed()


def test_a_gitignore_that_ignores_the_same_files_gives_no_warning(world):
    write(world.project, {".gitignore": "# my words\n" + RULES + "nothing.txt\n", ".env": SECRET, ".venv/x.py": "x\n"})
    assert not section(world.ok("restore-list"), EXPOSED)
    assert not section(restore_ok(world), EXPOSED)


def test_the_warning_comes_again_when_the_program_stopped_after_the_commit(world):
    write(world.project, {".gitignore": RULES + "gkey.json\n", "gkey.json": SECRET})
    code = agree(world)
    world.goes_off_at("os.remove", "/vcstage-update/update.json")
    assert world.run("restore", code).returncode == 9
    world.is_on_again()
    assert section(world.ok("restore", code), EXPOSED) == ["gkey.json（這一行：gkey.json）"]


# --- the app does not open
def test_when_the_app_still_does_not_open_the_published_files_stay_and_are_committed(world):
    write(world.project, {"shell/a.py": "broken\n", "shell/own.py": "x\n"})
    world.app_fails()
    code, said, problem = restore(world)
    assert code == STILL_BROKEN
    assert "ImportError: 壞了" in problem and "請" in problem and "退回" in problem and "Traceback" not in problem
    assert section(said, OWN) == ["shell/own.py"] and "打得開了" not in said
    assert world.show("shell/a.py") == "a3\n" and world.text("shell/a.py") == "a3\n" and clean(world)
    assert "不用恢復" in world.ok("restore-list")


# --- Python packages
def test_added_packages_stay_and_our_other_settings_go_back(world):
    add(world, "graphs==1.0")
    change(world, 'version = "0.1.0"', 'version = "9"')
    change(world, '    "old-one>=1.0",\n', "")
    write(world.project, {"uv.lock": "broken"})
    said = world.ok("restore-list")
    assert section(said, GOES) == ["pyproject.toml"] and section(said, PACKAGES) == ["graphs==1.0"]
    assert "uv.lock 會由 uv" in said
    said = restore_ok(world)
    assert section(said, PACKAGES) == ["graphs==1.0"] and "uv 依照你的套件重新產生了 uv.lock" in said
    assert world.text("pyproject.toml") == FIRST.replace('"old-one>=1.0",\n', '"old-one>=1.0",\n    "graphs==1.0",\n')
    assert versions(world) == {"checks": "1.0", "graphs": "1.0", "old-one": "1.0", "vcstage": "0.1.0", "web": "1.0"}
    uv(world.project, "lock", "--check")
    assert clean(world)


def test_only_added_packages_are_no_change_that_goes_away(world):
    """Nothing is different after the restore, so there is no second commit."""
    add(world, "graphs==1.0")
    before = world.files()
    said = world.ok("restore-list")
    assert not section(said, GOES) and section(said, PACKAGES) == ["graphs==1.0"]
    assert "沒有新的 commit" in restore_ok(world)
    assert world.files() == before
    assert len(world.log()) == 2


def test_a_limit_that_does_not_fit_goes_back(world):
    """Our package in another list of the student. The other package of that list stays."""
    add(world, "--group", "charts", "graphs")
    change(world, 'charts = [\n', 'charts = [\n    "web<1",\n')
    said = world.ok("restore-list")
    assert section(said, GOES) == ["pyproject.toml（套件 web：原版要 web>=1.0，你的是 web<1）"]
    restore_ok(world)
    assert "web<1" not in world.text("pyproject.toml") and "graphs" in versions(world)


@pytest.mark.parametrize("broken", ["[project\n", '[project]\ndependencies = "graphs"\n', None])
def test_a_file_that_nobody_can_read_goes_back_and_the_output_says_where_the_packages_are(world, broken):
    add(world, "graphs==1.0")
    world.commit()
    at = git(world.project, "rev-parse", "HEAD")[:7]
    write(world.project, {"pyproject.toml": broken, "uv.lock": "broken\n"})
    world.commit()
    for said in (world.ok("restore-list"), restore_ok(world)):
        assert "不知道你加過哪些 Python 套件" in said and "graphs==1.0" in said and f"git show {at}:pyproject.toml" in said
    assert world.text("pyproject.toml") == FIRST and world.show("uv.lock") == published_at_3(world, "uv.lock")


def published_at_3(world, path):
    return git(world.template, "show", f"HEAD~1:{path}")


@pytest.fixture
def no_network(built, tmp_path, monkeypatch):
    """uv cannot get the package graphs any more."""
    def go():
        monkeypatch.setenv("UV_CACHE_DIR", str(tmp_path / "empty-cache"))
        for wheel in (built / "packages").glob("graphs-*"):
            wheel.rename(tmp_path / wheel.name)
    yield go
    for wheel in tmp_path.glob("graphs-*"):
        wheel.rename(built / "packages" / wheel.name)


def test_without_a_network_the_lock_of_the_student_stays_when_it_fits(world, no_network):
    """The usual case: only the program is broken. The app can open without a network then."""
    add(world, "graphs==1.0")
    write(world.project, {"shell/a.py": "broken\n"})
    before = world.text("uv.lock")
    no_network()
    said = restore_ok(world)
    assert "留著你原來的那一份" in said and "graphs" in said.split("原因：")[1]
    assert section(said, PACKAGES) == ["graphs==1.0"]
    assert world.text("uv.lock") == before and world.show("shell/a.py") == "a3\n" and clean(world)


def path_without_uv():
    """All programs but uv, because git needs more than its own folder to ask vcstage-template."""
    places = os.pathsep.join(place for place in os.environ["PATH"].split(os.pathsep) if not shutil.which("uv", path=place))
    assert shutil.which("git", path=places) and not shutil.which("uv", path=places)
    return {**os.environ, "PATH": places}


@pytest.mark.parametrize("why", ["no network", "no uv"])
def test_when_nobody_can_make_the_lock_the_program_still_comes_back(world, no_network, why):
    add(world, "graphs==1.0")
    write(world.project, {"shell/a.py": "broken\n", "uv.lock": "broken\n"})
    if why == "no network":
        no_network()
    code, said, problem = restore(world, env=path_without_uv() if why == "no uv" else None)
    assert (code, problem) == (0, "")
    assert "還沒有你加的套件" in said and "請" in said and "uv lock" in said and "全部退回" not in said
    assert ("graphs" if why == "no network" else "找不到 uv") in said.split("原因：")[1]
    assert world.show("shell/a.py") == "a3\n" and '"graphs==1.0"' in world.show("pyproject.toml")
    assert world.show("uv.lock") == published_at_3(world, "uv.lock") and clean(world)


# --- stopped halfway
@pytest.mark.parametrize("event, path", [("open", "學生 專案/shell/a.py"), ("open", "學生 專案/stage/db.js"),
                                         ("open", "學生 專案/uv.lock")])
def test_a_restore_that_stopped_halfway_goes_back_and_works_again(world, event, path):
    write(world.project, {"shell/a.py": "broken\n", "stage/db.js": None, "uv.lock": "broken\n"})
    before, code = world.files(), agree(world)
    world.goes_off_at(event, path)
    assert world.run("restore", code).returncode == 9
    world.is_on_again()
    for command, *more in (("restore-list",), ("restore", code), ("check",), ("start",), ("finish",),
                           ("choose", "new", "shell/a.py")):
        world.stops(command, "恢復停在一半", *more)
    assert "恢復前" in world.ok("cancel")
    assert world.files() == before and clean(world)
    world.ok("restore", code)
    assert world.show("shell/a.py") == "a3\n" and world.show("stage/db.js") == "db2\n"


@pytest.mark.parametrize("next_command", ["restore", "restore-list", "check"])
def test_the_program_stopped_directly_after_the_commit(world, next_command):
    write(world.project, {"shell/a.py": "broken\n"})
    code = agree(world)
    world.goes_off_at("os.remove", "/vcstage-update/update.json")
    assert world.run("restore", code).returncode == 9
    world.is_on_again()
    said = world.ok(next_command, *([code] if next_command == "restore" else []))
    assert {"restore": "已經完成", "restore-list": "不用恢復", "check": "最新的版本"}[next_command] in said
    assert world.log()[0].startswith("把 VCStage 恢復")
    world.stops("cancel", "沒有正在做的更新")


def test_a_restore_that_git_cannot_commit_goes_back(world):
    write(world.project, {"shell/a.py": "broken\n"})
    world.commit()
    before, code = world.files(), agree(world)
    (world.project / ".git/index.lock").write_bytes(b"")
    done = world.run("restore", code)
    said = done.stderr.decode("utf-8")
    assert done.returncode == 1 and "index.lock" in said and "請" in said
    assert world.files() == before


def test_a_file_that_cannot_change_stops_the_restore_and_all_files_go_back(world):
    write(world.project, {"shell/a.py": "broken\n", "stage/db.js": "broken\n"})
    (world.project / "stage/db.js").chmod(0o444)
    before = world.files()
    code, _said, problem = restore(world)
    assert code == 1 and "全部退回恢復前" in problem
    assert world.files() == before


def test_an_edit_during_the_restore_is_saved_before_the_files_go_back(world):
    write(world.project, {"shell/a.py": "broken\n", "stage/db.js": "broken\n"})
    before, code = world.files(), agree(world)
    world.goes_off_at("open", "學生 專案/stage/db.js")
    assert world.run("restore", code).returncode == 9
    world.is_on_again()
    write(world.project, {"shell/a.py": "a3\nnew work\n"})
    copies = saved(world.ok("cancel"))
    assert {path: place.read_bytes() for path, place in copies.items()} == {"shell/a.py": b"a3\nnew work\n"}
    assert world.files() == before


# --- the other stops
def test_an_open_update_stops_a_restore(world):
    world.ok("start")
    for command in ("restore-list", "restore"):
        said = world.stops(command, "更新做到一半", *(["code"] if command == "restore" else []))
        assert "finish" in said and "cancel" in said
    world.ok("cancel")
    assert "不用恢復" in world.ok("restore-list")


def test_the_stops_of_an_update_also_stop_a_restore(world):
    write(world.project, {"shell/a.py": "broken\n", ".vcstage/tools.lock": ""})
    code = agree(world)

    def both(why):
        world.stops("restore-list", why)
        world.stops("restore", why, code)

    with take_lock(world.project / ".vcstage/tools.lock"):
        both("還開著")
    git(world.project, "add", "-f", ".vcstage/tools.lock")   # never in a commit, also when it is staged
    git(world.project, "switch", "--quiet", "--detach")
    both("分支")
    git(world.project, "switch", "--quiet", "main")
    write(world.project, {".env": SECRET})
    git(world.project, "add", "-f", ".env")
    git(world.project, "commit", "--quiet", "-m", "student", "--", ".env")
    both("git rm --cached")
    git(world.project, "rm", "--quiet", "--cached", ".env")
    world.template.rename(world.place / "moved")
    both("確認網路")
    (world.place / "moved").rename(world.template)
    write(world.project, {VERSION: json.dumps({"date": "2027-01-09", "commit": "9" * 40})})
    both("請找老師")
    git(world.project, "checkout", "--quiet", "--", VERSION)
    world.ok("restore", code)
    assert not [path for path in world.committed() if path.startswith((".env", ".vcstage"))]
    remove_tree(world.project / ".git")
    both("沒有自己的 git")


@pytest.mark.parametrize("mine, in_the_way", [({"shell/新的": "a file\n"}, "shell/新的"),
                                              ({"stage/db.js/x.txt": "a folder\n"}, "stage/db.js")])
def test_something_of_the_student_in_the_way_stops_and_is_never_deleted(world, mine, in_the_way):
    if in_the_way == "shell/新的":
        remove_tree(world.project / in_the_way)
    else:
        (world.project / in_the_way).unlink()
    write(world.project, mine)
    assert in_the_way in world.stops("restore-list", "移到別的名字")
    (world.project / in_the_way).rename(world.project / "stage/moved")
    restore_ok(world)
    assert (world.project / "stage/moved").exists() and world.text("shell/新的/檔案.py") == "new\n"


def test_nothing_is_pushed(world):
    remote = world.place / "github.git"
    git(world.place, "init", "--quiet", "--bare", str(remote))
    git(world.project, "remote", "add", "origin", str(remote))
    git(world.project, "push", "--quiet", "-u", "origin", "main")
    before = git(remote, "rev-parse", "main")
    write(world.project, {"shell/a.py": "broken\n"})
    restore_ok(world)
    assert git(remote, "rev-parse", "main") == before


def test_a_restore_never_touches_the_skills_of_the_peas_agents(world):
    """They are files of the student (docs/adr/0019), and the commit before the restore has them."""
    skills = {".peas/skills/check-order/SKILL.md": "---\ndescription: 檢查訂單時用\n---\n1. 讀價錢\n",
              ".peas/skills/check-order/prices.md": "餅乾 30 元\r\n", ".peas/skills/壞掉的/note.txt": "x\n"}
    write(world.project, {**skills, "shell/a.py": "broken\n"})
    assert ".peas" not in world.ok("restore-list")
    assert ".peas" not in restore_ok(world)
    assert world.text("shell/a.py") == "a3\n"
    assert {path: world.files()[path].decode("utf-8") for path in skills} == skills
    assert set(skills) <= set(world.committed("HEAD~1")) & set(world.committed())
    assert clean(world)


def test_a_restore_never_touches_the_reference_files_of_the_peas_agents(world):
    write(world.project, {"shell/a.py": "broken\n"})
    write_docs(world.project)
    assert ".peas" not in world.ok("restore-list")
    assert ".peas" not in restore_ok(world)
    assert world.text("shell/a.py") == "a3\n"
    assert docs_stayed(world) and clean(world)
