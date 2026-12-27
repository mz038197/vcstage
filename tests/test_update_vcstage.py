"""更新 VCStage (docs/adr/0011, VC-453): the commands of shell/update_vcstage, run as the Coding Agent runs them.

vcstage-template and the project are small git repos in a temporary folder. The clone of the template has the real
program. Only app_opens.py is a fake one, so the product has no switch for the tests."""

import json
import os
import shutil
import stat
import subprocess
import sys
from pathlib import Path

import pytest

from shell.tool_port import take_lock

REPO = Path(__file__).resolve().parent.parent
PROGRAM = REPO / "shell" / "update_vcstage"
VERSION = "vcstage-version.json"
SECRET = "MITAC_EMAIL=secret@example.com\n"
FAKE_OPENS = '''
import json, os, sys, time
from pathlib import Path

ASIDE = Path(__file__).resolve().parents[3]


def why_it_does_not_open(folder):
    """Do what the app does at the start: write in the folder. Then give the answer of the test."""
    files = {path.relative_to(folder).as_posix(): path.read_bytes().decode("utf-8", "replace")
             for path in folder.rglob("*") if path.is_file()}
    (ASIDE / "tried.json").write_text(json.dumps([str(folder), files]), encoding="utf-8")
    for path in ("stage/db/app.db", "agents.json", "uv.lock", ".vcstage/tools.lock"):
        (folder / path).parent.mkdir(exist_ok=True, parents=True)
        (folder / path).write_bytes(b"changed by the app")
    answer = ASIDE / "problem.txt"
    return answer.read_text(encoding="utf-8") if answer.exists() else None


def die(event, given):
    """The computer goes off when the program writes or deletes this file."""
    if event == STOP[0] and STOP[1] in str(given[0]).replace(os.sep, "/") and (event != "open" or "w" in str(given[1])):
        os._exit(9)


if (ASIDE / "stop.json").exists():
    STOP = json.loads((ASIDE / "stop.json").read_text(encoding="utf-8"))
    sys.addaudithook(die)
if (ASIDE / "clock.txt").exists():   # all copies get the same time in their name
    time.strftime = lambda *_given: "20270101-120000"
'''
FIRST = {"shell/a.py": "a1\n", "shell/b.py": "b1\n", "shell/gone/old.py": "old\n", "shell/same.py": "same\n",
         "stage/db.js": "db1\n", "stage/index.html": "page1\n", "stage/db/app.db": "data\n", "tools/README.md": "tools1\n",
         "tools/add_note.py": "note1\n", "README.md": "readme1\n", "SETUP.md": "setup1\n",
         ".agents/skills/vcstage/SKILL.md": "skill1\n", ".gitignore": ".env\n.venv/\n.vcstage/\n__pycache__/\n"}
SECOND = {"shell/a.py": "a2\n", "shell/gone/old.py": None, "shell/新的/檔案.py": "new\n", "stage/db.js": "db2\n",
          "stage/index.html": "page2\n", "tools/add_note.py": "note2\n", "README.md": "readme2\n"}


def git(folder, *words):
    done = subprocess.run(["git", *words], cwd=folder, capture_output=True, check=True)
    return done.stdout.decode("utf-8")


def write(folder, files):
    for path, text in files.items():
        file = folder / path
        if text is None:
            file.unlink()
            continue
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_bytes(text.encode("utf-8"))


class World:
    """vcstage-template with two publications, a fresh clone of it, and a project from the first one."""

    def __init__(self, place):
        self.place, self.template, self.project = place, place / "template", place / "學生 專案"
        self.clone = place / "fresh" / "clone"

    def build(self):
        self.template.mkdir()
        git(self.template, "init", "--quiet")
        shutil.copytree(PROGRAM, self.template / "shell" / "update_vcstage", ignore=shutil.ignore_patterns("__pycache__"))
        write(self.template, {**FIRST, "shell/update_vcstage/app_opens.py": FAKE_OPENS})
        self.publish({})
        self.make_project()
        self.publish(SECOND, "2")

    def publish(self, files, number=None):
        """A publication, with the version file of vcstage commit 222… for number "2"."""
        write(self.template, files)
        if number:
            write(self.template, {VERSION: json.dumps({"date": f"2027-01-0{number}", "commit": number * 40}) + "\n"})
        git(self.template, "add", "-A")
        git(self.template, "commit", "--quiet", "-m", "VCStage")
        self.get_clone()

    def get_clone(self):
        if self.clone.exists():
            remove_tree(self.clone)
        git(self.place, "clone", "--quiet", str(self.template), str(self.clone))

    def make_project(self):
        """As 「Use this template」 does: the files of the newest publication, with a new history."""
        if self.project.exists():
            remove_tree(self.project)
        git(self.place, "clone", "--quiet", str(self.template), str(self.project))
        remove_tree(self.project / ".git")
        git(self.project, "init", "--quiet")
        self.commit()

    def commit(self):
        git(self.project, "add", "-A")
        git(self.project, "commit", "--quiet", "-m", "student")

    def run(self, command, *more, env=None, project=None):
        # -I: the program needs nothing from the folder or the .venv that the test runs in
        return subprocess.run([sys._base_executable, "-I", str(self.clone / "shell" / "update_vcstage"), command,
                               str(project or self.project), *more], cwd=self.place, capture_output=True, env=env, timeout=120)

    def ok(self, command, *more):
        done = self.run(command, *more)
        assert done.returncode == 0, done.stderr.decode("utf-8")
        assert done.stderr == b""
        return done.stdout.decode("utf-8")

    def stops(self, command, why, *more, **options):
        """The command stops: it gives the reason and the next step, and it changes nothing in the project."""
        before = self.state()
        done = self.run(command, *more, **options)
        said = done.stderr.decode("utf-8")
        assert done.returncode == 1, done.stdout.decode("utf-8") + said
        assert why in said and "請" in said and "Traceback" not in said
        assert self.state() == before
        return said

    def files(self):
        return {path.relative_to(self.project).as_posix(): path.read_bytes() for path in self.project.rglob("*")
                if path.is_file() and ".git" not in path.relative_to(self.project).parts
                and path.name != "tools.lock"}   # nobody can read it when the app is open

    def state(self):
        folders = {path for path in self.project.rglob("*") if path.is_dir() and ".git" not in path.parts}
        return self.files(), folders, self.log(), git(self.project, "status", "--porcelain", "-z") if self.log() else ""

    def log(self):
        done = subprocess.run(["git", "log", "--format=%s"], cwd=self.project, capture_output=True)
        return done.stdout.decode("utf-8").splitlines()

    def text(self, path):
        return self.files()[path].decode("utf-8").replace("\r\n", "\n")

    def committed(self, at="HEAD"):
        return git(self.project, "ls-tree", "-r", "-z", "--name-only", at).split("\0")[:-1]

    def show(self, path, at="HEAD"):
        return git(self.project, "show", f"{at}:{path}")

    def app_fails(self, why="ImportError: 壞了"):
        (self.place / "fresh" / "problem.txt").write_text(why, encoding="utf-8")

    def goes_off_at(self, event, path):
        (self.place / "fresh" / "stop.json").write_text(json.dumps([event, path]), encoding="utf-8")

    def is_on_again(self):
        (self.place / "fresh" / "stop.json").unlink()


def remove_tree(folder):
    for path in folder.rglob("*"):   # git makes its files read-only
        if path.is_file():
            path.chmod(stat.S_IWRITE | stat.S_IREAD)
    shutil.rmtree(folder)


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    """One world for all tests. Each test gets a copy, because git is slow on Windows."""
    place = tmp_path_factory.mktemp("built")
    with pytest.MonkeyPatch.context() as patch:
        only_the_git_settings_of(place, patch)
        world = World(place)
        world.build()
        make_small(world)
    return place


def make_small(world):
    """Fewer files, because each test copies them: one pack for each repo, and no examples of git hooks."""
    for repo in (world.template, world.clone, world.project):
        git(repo, "repack", "-a", "-d", "--quiet")
        shutil.rmtree(repo / ".git" / "hooks")


@pytest.fixture
def world(built, tmp_path, monkeypatch):
    place = tmp_path / "world"
    shutil.copytree(built, place)
    only_the_git_settings_of(place, monkeypatch)
    world = World(place)
    git(world.clone, "remote", "set-url", "origin", str(world.template))
    return world


def only_the_git_settings_of(place, monkeypatch):
    config = place / "gitconfig"
    config.write_text("[user]\nname = Test\nemail = test@example.com\n[init]\ndefaultBranch = main\n"
                      "[core]\nautocrlf = true\nsafecrlf = false\n", encoding="utf-8")
    for name in [name for name in os.environ if name.startswith("GIT_")]:
        monkeypatch.delenv(name)
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(config))
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    monkeypatch.setenv("GIT_CEILING_DIRECTORIES", str(place))


def section(output, title):
    """The files below one title."""
    lines = output.splitlines()
    at = [number for number, line in enumerate(lines) if line.startswith(title)]
    if not at:
        return []
    found = []
    for line in lines[at[0] + 1:]:
        if not line.startswith("  "):
            break
        found.append(line.strip())
    return found


# --- check
def test_check_lists_the_versions_and_what_happens_to_each_file(world):
    write(world.project, {"shell/b.py": "mine\n", "shell/my_own.py": "x\n"})
    before = world.state()
    said = world.ok("check")
    assert "現在的版本：" in said and "（第一版）" in said
    assert "最新的版本：2027-01-02（2222222）" in said
    assert section(said, "換成新版") == ["shell/a.py", "stage/db.js"]
    assert section(said, "新增") == ["shell/新的/檔案.py"]
    assert section(said, "刪除") == ["shell/gone/old.py"]
    assert section(said, "只有你改過") == ["shell/b.py"]
    for path in ("stage/index.html", "tools/add_note.py", "README.md", "my_own", "same.py"):
        assert path not in said
    assert world.state() == before


def test_an_old_project_gets_ai_js_and_a_restore_puts_it_back(world):
    write(world.template, {"stage/ai.js": "ai1\n",
                           VERSION: json.dumps({"date": "2027-01-03", "commit": "3" * 40}) + "\n"})
    git(world.template, "add", "-A")
    git(world.template, "commit", "--quiet", "-m", "VCStage")
    world.get_clone()
    assert section(world.ok("check"), "新增") == ["shell/新的/檔案.py", "stage/ai.js"]
    world.ok("start")
    world.ok("finish")
    assert world.text("stage/ai.js") == "ai1\n"
    write(world.project, {"stage/ai.js": None})
    code = world.ok("restore-list").splitlines()[-1].split()[-1]
    assert section(world.ok("restore", code), "補回來的檔案") == ["stage/ai.js"]
    assert world.text("stage/ai.js") == "ai1\n"


def test_check_says_that_the_project_has_the_newest_version(world):
    world.make_project()
    write(world.project, {"shell/b.py": "mine\n"})
    for command in ("check", "start"):
        before = world.state()
        assert "已經是最新版" in world.ok(command)
        assert world.state() == before


def test_line_ends_are_no_change(world):
    """The project has CRLF, the clone has LF."""
    for path, content in world.files().items():
        (world.project / path).write_bytes(content.replace(b"\r\n", b"\n").replace(b"\n", b"\r\n"))
    git(world.place, "config", "--file", "gitconfig", "core.autocrlf", "false")
    world.get_clone()
    said = world.ok("check")
    assert section(said, "換成新版") == ["shell/a.py", "stage/db.js"]
    assert "只有你改過" not in said
    world.ok("start")
    assert world.files()["shell/a.py"] == b"a2\r\n"


# --- start and finish
def test_an_update_replaces_only_the_files_that_only_we_changed(world):
    student = {"shell/b.py": "mine\n", "shell/my_own.py": "x\n", "stage/index.html": "my page\n",
               "stage/我的.html": "me\n", "agents.json": "{}\n", "README.md": "my readme\n"}
    write(world.project, student)
    write(world.project, {"shell/same.py": None})
    world.ok("start")
    said = world.ok("finish")
    for path, text in {**student, "shell/a.py": "a2\n", "stage/db.js": "db2\n", "shell/新的/檔案.py": "new\n",
                       "tools/add_note.py": "note1\n", "stage/db/app.db": "data\n"}.items():
        assert world.text(path) == text
    assert not (world.project / "shell/gone").exists()
    assert not (world.project / "shell/same.py").exists()
    assert json.loads(world.text(VERSION)) == {"date": "2027-01-02", "commit": "2" * 40}
    assert "2027-01-02（2222222）" in said and "push" in said
    assert section(said, "換成新版") == ["shell/a.py", "stage/db.js"]
    assert section(said, "只有你改過") == ["shell/b.py", "shell/same.py"]
    assert section(said, "新增") == ["shell/新的/檔案.py"]
    assert "已經是最新版" in world.ok("check")


@pytest.mark.parametrize("mine", ["my rules\n", None])
@pytest.mark.parametrize("project", ["new", "from before we had the file"])
def test_an_update_never_touches_the_agents_file(world, project, mine):
    """It is a file of the student (VC-472)."""
    if project == "new":
        world.publish({"AGENTS.md": "published\n"}, "3")
        world.make_project()
        write(world.project, {"AGENTS.md": mine})
    elif mine:
        write(world.project, {"AGENTS.md": mine})
    world.publish({"AGENTS.md": "published again\n", "shell/a.py": "a4\n"}, "4")
    before = world.files().get("AGENTS.md")
    for command in ("check", "start", "finish"):
        assert "AGENTS.md" not in world.ok(command)
    assert world.text("shell/a.py") == "a4\n"
    assert world.files().get("AGENTS.md") == before == (mine and mine.encode("utf-8"))


def test_the_work_of_the_student_is_in_the_first_commit_and_the_update_in_the_second(world):
    write(world.project, {"stage/index.html": "my page\n", "stage/我的.html": "me\n"})
    world.ok("start")
    assert world.log() == ["更新 VCStage 以前，先保存現在的樣子", "student"]
    assert world.show("stage/我的.html") == "me\n"
    assert world.show("shell/a.py") == "a1\n"
    write(world.project, {"stage/我的.html": "while the update runs\n"})
    world.ok("finish")
    assert world.log()[0] == "更新 VCStage 到 2027-01-02（2222222）"
    assert len(world.log()) == 3
    changed = git(world.project, "show", "--format=", "--name-only", "--no-renames", "-z", "HEAD").split("\0")[:-1]
    assert sorted(changed) == sorted(["shell/a.py", "stage/db.js", "shell/新的/檔案.py", "shell/gone/old.py", VERSION])
    assert git(world.project, "status", "--porcelain", "-z") == " M stage/我的.html\0"


def test_nothing_to_commit_makes_no_commit_before_the_update(world):
    world.ok("start")
    assert world.log() == ["student"]


def test_a_project_without_a_commit_gets_an_update(world):
    remove_tree(world.project / ".git")
    git(world.project, "init", "--quiet")
    world.ok("start")
    world.ok("finish")
    assert len(world.log()) == 2
    assert world.show("shell/a.py", "HEAD~1") == "a1\n"


def test_an_update_that_git_cannot_commit_goes_back(world):
    world.ok("start")
    before = world.files()
    (world.project / ".git/index.lock").write_bytes(b"")   # another git works in the project
    done = world.run("finish")
    said = done.stderr.decode("utf-8")
    assert done.returncode == 1 and "已經全部退回" in said and "index.lock" in said
    assert world.files() != before and world.text("shell/a.py") == "a1\n"


def test_an_ignored_template_file_also_gets_into_the_update_commit(world):
    write(world.project, {".gitignore": "shell/\n"})
    world.ok("start")
    world.ok("finish")
    assert "shell/新的/檔案.py" in world.committed()


# --- files that both sides changed
def test_check_and_start_separate_what_to_combine_and_what_to_ask(world):
    write(world.project, {"shell/a.py": "mine\n", "stage/db.js": None, "shell/gone/old.py": "mine\n",
                          "shell/新的/檔案.py": "my file\n", "stage/index.html": "my page\n"})
    before = world.files()
    for command in ("check", "start"):
        said = world.ok(command)
        assert section(said, "要合併") == ["shell/a.py"]
        assert section(said, "要問學生") == [
            "shell/gone/old.py（新版刪掉了，但是你改過）", "shell/新的/檔案.py（新版的新檔案，和你的檔案同名）",
            "stage/db.js（你刪掉了，但是新版改過）"]
        assert "老師" not in said
        assert world.files() == before


def test_a_file_that_is_not_text_is_a_question(world):
    write(world.project, {"shell/a.py": "mine\0\n"})
    assert section(world.ok("check"), "要問學生") == ["shell/a.py（不是一般的文字檔，不能合併）"]


def contents(said):
    """The three folders that the output names."""
    return {line.split("：")[0]: Path(line.split("：", 1)[1]) for line in section(said, "三份內容")}


def test_the_three_contents_are_easy_to_read_and_never_in_a_commit(world):
    write(world.project, {"shell/a.py": "mine\r\n"})
    folders = contents(world.ok("start"))
    assert {name: (folder / "shell/a.py").read_bytes() for name, folder in folders.items()} == {
        "舊版": b"a1\r\n", "學生的": b"mine\r\n", "新版": b"a2\r\n"}
    write(world.project, {"stage/index.html": "while the update waits\n"})
    world.commit()   # the student commits everything
    write(world.project, {"shell/a.py": "a2 and mine\n"})
    world.ok("choose", "combined", "shell/a.py")
    world.ok("finish")
    assert not [path for at in ("HEAD", "HEAD~1", "HEAD~2") for path in world.committed(at)
                if path not in [*FIRST, *SECOND, VERSION] and not path.startswith("shell/update_vcstage/")]
    assert not [folder for folder in folders.values() if folder.exists()]
    assert git(world.project, "status", "--porcelain") == ""


def test_a_combined_file_gets_into_the_update(world):
    write(world.project, {"shell/a.py": "mine\r\n", "stage/index.html": "my page\n"})
    world.ok("start")
    write(world.project, {"shell/a.py": "a2\nmine\n", "stage/index.html": "later\n"})
    world.ok("choose", "combined", "shell/a.py")
    assert world.files()["shell/a.py"] == b"a2\r\nmine\r\n"   # the line ends of the student
    said = world.ok("finish")
    assert section(said, "合併了") == ["shell/a.py"]
    assert section(said, "換成新版") == ["stage/db.js"]
    assert "要合併" not in said and "要問學生" not in said
    assert world.show("shell/a.py") == "a2\nmine\n" and world.show("shell/a.py", "HEAD~1") == "mine\n"
    assert git(world.project, "status", "--porcelain", "-z") == " M stage/index.html\0"


def test_finish_waits_for_each_file(world):
    write(world.project, {"shell/a.py": "mine\n", "shell/gone/old.py": "mine\n"})
    world.ok("start")
    write(world.project, {"shell/a.py": "edited, but not handed in\n"})
    said = world.stops("finish", "還有檔案沒有處理")
    assert section(said, "要合併") == ["shell/a.py"]
    assert section(said, "要問學生") == ["shell/gone/old.py（新版刪掉了，但是你改過）"]
    assert contents(said)
    world.ok("choose", "combined", "shell/a.py")
    said = world.stops("finish", "還有檔案沒有處理")
    assert "shell/a.py" not in said and "shell/gone/old.py" in said
    world.ok("choose", "mine", "shell/gone/old.py")
    world.ok("finish")


@pytest.mark.parametrize("left", ["<<<<<<< mine\nx\n=======\ny\n>>>>>>> new\n", "x\n=======\ny\n", None])
def test_a_result_with_conflict_markers_or_without_a_file_is_not_handled(world, left):
    write(world.project, {"shell/a.py": "mine\n"})
    world.ok("start")
    write(world.project, {"shell/a.py": left})
    world.stops("choose", "還沒有合併好", "combined", "shell/a.py")
    write(world.project, {"shell/a.py": "both\n"})
    world.ok("choose", "combined", "shell/a.py")
    write(world.project, {"shell/a.py": left})
    assert "shell/a.py" in world.stops("finish", "還有檔案沒有處理")


def test_a_line_that_a_side_already_had_is_no_conflict_marker(world):
    write(world.project, {"shell/a.py": "Title\n=======\n"})
    world.ok("start")
    write(world.project, {"shell/a.py": "Title\n=======\na2\n"})
    world.ok("choose", "combined", "shell/a.py")
    said = world.ok("finish")
    assert section(said, "合併了") == ["shell/a.py"]
    assert world.text("shell/a.py") == "Title\n=======\na2\n"


def test_a_file_that_nobody_combined_is_not_a_result(world):
    """Else our correction never arrives, and nobody hears it."""
    write(world.project, {"shell/a.py": "mine\n"})
    world.ok("start")
    for same_text in ("mine\n", "mine\r\n"):
        write(world.project, {"shell/a.py": same_text})
        assert "留著我的" in world.stops("choose", "mine", "combined", "shell/a.py")
    write(world.project, {"shell/a.py": "a2\n"})
    assert "用新版的" in world.stops("choose", "學生的修改", "combined", "shell/a.py")
    write(world.project, {"shell/a.py": "a2\nmine\n"})
    world.ok("choose", "combined", "shell/a.py")
    write(world.project, {"shell/a.py": "mine\n"})
    assert "留著我的" in world.stops("finish", "還有檔案沒有處理")
    world.ok("choose", "mine", "shell/a.py")
    world.ok("finish")


TWO = "def f():\n    f1\n{}\n# 1\n# 2\n# 3\ndef g():\n    g1\n{}"
IN_F, IN_G = TWO.format("    return\n", ""), TWO.format("", "    return\n")   # the same new line in two places


@pytest.mark.parametrize("old, mine, new, result, missing", [
    (TWO.format("", ""), IN_F, IN_G, "mine", "新版的修改"), (TWO.format("", ""), IN_F, IN_G, "new", "學生的修改"),
    ("a\nx\nx\n", "a\nx\nx\nb\n", "a\nx\nb\n", "mine", "新版的修改"),
    ("a\n", "a\nb\nc\n", "a\nb\n", "mine", ""), ("a\n", "a\nb\n\nc", "a\n\nb\n", "mine", ""),
    ("a\n", "a\nb\n", "a\nb\nc\n", "new", ""), ("a\n", "a\nb\nc\n", "a\nb\n", "new", "學生的修改"),
    ("a\n", "a\nb\n", "a\nb\nc\n", "mine", "新版的修改"), ("a\n", "a\nb\n", "a\nb\nb\n", "mine", "新版的修改"),
    ("a\nbad\n", "a\nbad\nc\n", "a\n", "mine", "新版的修改"), ("a\nbad\n", "a\n", "a\nbad\nc\n", "new", "學生的修改"),
    ("a\nb\n", "a\nb\nc\n", "b\na\n", "mine", "新版的修改")])
def test_a_result_that_equals_one_side_needs_the_change_of_the_other_side(world, old, mine, new, result, missing):
    world.publish({"shell/b.py": old}, "3")
    world.make_project()
    world.publish({"shell/b.py": new}, "4")
    write(world.project, {"shell/b.py": mine})
    world.ok("start")
    write(world.project, {"shell/b.py": {"mine": mine, "new": new}[result]})
    if missing:
        assert f"選 {result}（" in world.stops("choose", missing, "combined", "shell/b.py")
        world.ok("choose", result, "shell/b.py")
    else:
        world.ok("choose", "combined", "shell/b.py")
    world.ok("finish")


def test_the_student_chooses_the_new_version(world):
    paths = ["shell/a.py", "shell/gone/old.py", "shell/新的/檔案.py", "stage/db.js"]
    write(world.project, {"shell/a.py": "mine\n", "stage/db.js": None, "shell/gone/old.py": "mine\n",
                          "shell/新的/檔案.py": "my file\n"})
    world.ok("start")
    world.ok("choose", "new", *paths)
    said = world.ok("finish")
    assert section(said, "你選了用新版的") == paths
    assert section(said, "新增") == []
    assert world.text("shell/a.py") == "a2\n" and world.text("stage/db.js") == "db2\n"
    assert world.text("shell/新的/檔案.py") == "new\n" and not (world.project / "shell/gone").exists()
    assert world.show("shell/新的/檔案.py", "HEAD~1") == "my file\n"
    assert git(world.project, "status", "--porcelain") == ""


def test_the_student_keeps_the_own_files(world):
    paths = ["shell/a.py", "shell/gone/old.py", "shell/新的/檔案.py", "stage/db.js"]
    write(world.project, {"shell/a.py": "mine\n", "stage/db.js": None, "shell/gone/old.py": "mine\n",
                          "shell/新的/檔案.py": "my file\n"})
    before = world.files()
    world.ok("start")
    write(world.project, {"shell/a.py": "half combined\n"})
    world.ok("choose", "new", *paths[1:])   # the student can choose again
    world.ok("choose", "mine", *paths)
    said = world.ok("finish")
    assert section(said, "你選了留著我的") == paths
    assert {path: text for path, text in world.files().items() if path != VERSION} == before
    assert git(world.project, "show", "--format=", "--name-only", "HEAD").split() == [VERSION]
    assert "已經是最新版" in world.ok("check")


def test_an_edit_during_the_wait_is_not_lost(world):
    write(world.project, {"shell/gone/old.py": "mine\n"})
    world.ok("start")
    write(world.project, {"shell/gone/old.py": "mine, later\n"})
    world.stops("choose", "又改過", "new", "shell/gone/old.py")
    world.ok("choose", "mine", "shell/gone/old.py")
    world.app_fails()
    assert world.run("finish").returncode == 1
    assert world.text("shell/gone/old.py") == "mine, later\n"


def test_choose_takes_only_files_of_this_update_and_answers_that_fit(world):
    write(world.project, {"shell/a.py": "mine\n", "shell/gone/old.py": "mine\n"})
    world.stops("choose", "還沒有開始更新", "new", "shell/a.py")
    world.ok("start")
    for path in ("stage/index.html", "stage/db.js", VERSION):
        assert path in world.stops("choose", "不用選", "new", "shell/a.py", path)
    world.stops("choose", "不能合併", "combined", "shell/gone/old.py")
    world.stops("finish", "還有檔案沒有處理")


@pytest.mark.parametrize("mine, in_the_way", [
    ({"shell/新的": "a file, not a folder\n"}, "shell/新的"),
    ({"shell/新的/檔案.py/x.txt": "a folder, not a file\n"}, "shell/新的/檔案.py")])
def test_something_of_the_student_in_the_way_of_a_new_file_is_never_deleted(world, mine, in_the_way):
    write(world.project, mine)
    world.ok("start")
    assert in_the_way in world.stops("choose", "移到別的名字", "new", "shell/新的/檔案.py")
    (world.project / in_the_way).rename(world.project / "shell/moved")
    world.ok("choose", "new", "shell/新的/檔案.py")
    world.ok("choose", "mine", "shell/新的/檔案.py")
    assert not (world.project / in_the_way).exists()
    world.ok("choose", "new", "shell/新的/檔案.py")
    world.ok("finish")
    assert world.show("shell/新的/檔案.py") == "new\n"
    assert (world.project / "shell/moved").exists()


@pytest.mark.parametrize("way", ["cancel", "finish"])
def test_combined_and_chosen_files_go_back_to_the_exact_bytes(world, way):
    write(world.project, {"shell/a.py": "mine\r\nmixed\n", "stage/db.js": None, "shell/gone/old.py": "mine\n",
                          "shell/新的/檔案.py": "my file\n"})
    before = world.files()
    world.ok("start")
    write(world.project, {"shell/a.py": "both\n", "stage/later.html": "later\n"})
    world.ok("choose", "combined", "shell/a.py")
    world.ok("choose", "new", "stage/db.js", "shell/gone/old.py", "shell/新的/檔案.py")
    if way == "finish":
        world.app_fails()
        assert "已經全部退回" in world.run("finish").stderr.decode("utf-8")
    else:
        world.ok("cancel")
    assert world.files() == {**before, "stage/later.html": b"later\n"}
    assert git(world.project, "status", "--porcelain", "-z") == "?? stage/later.html\0"


def test_cancel_takes_back_a_file_that_is_only_half_combined(world):
    write(world.project, {"shell/a.py": "mine\n"})
    before = world.files()
    world.ok("start")
    write(world.project, {"shell/a.py": "<<<<<<< half\n"})
    world.ok("cancel")
    assert world.files() == before


def saved(said):
    """The copies that the program made before the files went back."""
    return {path: Path(place) for path, place in (line.split("：", 1) for line in section(said, "已經另外保存"))}


@pytest.mark.parametrize("way", ["cancel", "finish"])
def test_work_after_start_is_saved_before_the_files_go_back(world, way):
    """Also a new file of ours, a file that we deleted, and a combined file."""
    write(world.project, {"shell/b.py": "mine\n", "shell/same.py": "mine\n"})
    world.publish({"shell/b.py": "b3\n", "shell/same.py": "same3\n"}, "3")
    before = world.files()
    world.ok("start")
    later = {"shell/a.py": "a2\nlater\n", "shell/新的/檔案.py": "later\n", "shell/gone/old.py": "later\n",
             "shell/b.py": "both\n", "stage/db.js": "db2\r\n"}   # only other line ends are no work
    write(world.project, later)
    world.ok("choose", "combined", "shell/b.py")
    world.ok("choose", "mine", "shell/same.py")
    if way == "cancel":
        said = world.ok("cancel")
    else:
        world.app_fails()
        done = world.run("finish")
        assert done.returncode == 1
        said = done.stdout.decode("utf-8")
    copies = saved(said)
    assert {path: place.read_text(encoding="utf-8") for path, place in copies.items()} == {
        path: text for path, text in later.items() if path != "stage/db.js"}
    assert world.files() == before and git(world.project, "status", "--porcelain") == ""
    if way == "finish":
        (world.place / "fresh" / "problem.txt").unlink()
    world.ok("start")   # the next update keeps the copies
    write(world.project, {"shell/a.py": "again\n", "shell/b.py": "both\n"})
    assert saved(world.ok("cancel"))["shell/a.py"] != copies["shell/a.py"]
    assert copies["shell/a.py"].read_text(encoding="utf-8") == "a2\nlater\n"
    assert not [path for path in world.committed() if "saved" in path]


@pytest.mark.parametrize("answer", ["new", "mine"])
def test_a_choice_that_replaces_later_work_saves_it(world, answer):
    write(world.project, {"shell/a.py": "mine\n"})
    world.ok("start")
    write(world.project, {"shell/a.py": "mine and later\n"})
    copies = saved(world.ok("choose", answer, "shell/a.py"))
    assert copies["shell/a.py"].read_text(encoding="utf-8") == "mine and later\n"
    assert not saved(world.ok("choose", "mine", "shell/a.py"))
    assert saved(world.ok("cancel")) == copies   # the student hears it again at the end


@pytest.mark.parametrize("damage", ["renamed", "deleted"])
@pytest.mark.parametrize("way", ["cancel", "finish"])
def test_the_files_go_back_when_the_earlier_copies_are_somewhere_else_or_gone(world, way, damage):
    (world.clone.parent / "clock.txt").touch()   # a deleted copy and the next one can get the same name
    write(world.project, {"shell/a.py": "mine\n"})
    before = world.files()
    world.ok("start")
    write(world.project, {"shell/a.py": "a2\nmine\n"})
    world.ok("choose", "new", "shell/a.py")   # this saves the first copy
    write(world.project, {"shell/a.py": "a2\nmine\n"})
    world.ok("choose", "combined", "shell/a.py")
    if damage == "renamed":
        world.project = world.project.rename(world.place / "新的名字")
    else:
        remove_tree(world.project / ".git" / "vcstage-saved")
    world.app_fails()
    done = world.run(way)
    said = done.stdout.decode("utf-8")
    assert done.returncode == (way == "finish") and world.files() == before
    copies = section(said, "已經另外保存")   # only the copy that is there
    assert [Path(line.split("：", 1)[1]).read_text(encoding="utf-8") for line in copies] == ["a2\nmine\n"]


def test_nothing_goes_back_when_nobody_can_save_the_later_work(world):
    world.ok("start")
    write(world.project, {"shell/a.py": "later\n"})
    place = world.project / ".git" / "vcstage-saved"
    place.write_bytes(b"")   # a file in the place of the folder
    world.stops("cancel", "還沒有退回")
    place.unlink()
    assert "shell/a.py" in saved(world.ok("cancel"))


def test_later_work_stays_saved_when_the_program_stops_during_the_undo(world):
    before = world.files()
    world.ok("start")
    write(world.project, {"shell/a.py": "later\n", "stage/db.js": "later too\n"})
    world.goes_off_at("open", "學生 專案/stage/db.js")
    assert world.run("cancel").returncode == 9   # shell/a.py is back, stage/db.js is not
    world.is_on_again()
    copies = saved(world.ok("cancel"))
    assert {path: place.read_text(encoding="utf-8") for path, place in copies.items()} == {
        "shell/a.py": "later\n", "stage/db.js": "later too\n"}
    assert world.files() == before


@pytest.mark.parametrize("event, path", [("open", "學生 專案/stage/db.js"), ("os.remove", "學生 專案/shell/gone/old.py")])
def test_choose_works_again_after_the_program_stopped_halfway(world, event, path):
    write(world.project, {"stage/db.js": None, "shell/gone/old.py": "mine\n"})
    before, name = world.files(), path.split("/", 1)[1]
    world.ok("start")
    world.goes_off_at(event, path)
    assert world.run("choose", "new", name).returncode == 9
    world.is_on_again()
    assert name in world.stops("finish", "還有檔案沒有處理")
    world.ok("choose", "new", name)
    world.ok("cancel")
    assert world.files() == before


# --- .mcp.json: the tools of the Coding Agent
MY_TOOLS = {"command": "uv", "args": ["run", "--no-sync", "python", "-m", "shell.my_tools_stdio"]}
VANS_MCP = {"type": "http", "url": "https://mcp.vanscoding.com/mcp-oauth", "tools": ["generate_image"]}
STUDENT_SERVER = {"command": "uvx", "args": ["my-weather"]}


def mcp_json(**servers):
    names = {name.replace("_", "-"): server for name, server in servers.items()}
    return json.dumps({"mcpServers": names}, indent=2) + "\n"


@pytest.fixture
def world_before_vans_mcp(world):
    """A project from a publication that has only my-tools. The newest publication has the .mcp.json of this repo."""
    world.publish({".mcp.json": mcp_json(my_tools=MY_TOOLS)}, "3")
    world.make_project()
    world.publish({".mcp.json": (REPO / ".mcp.json").read_text(encoding="utf-8")}, "4")
    return world


def test_an_update_brings_vans_mcp_when_the_student_did_not_change_mcp_json(world_before_vans_mcp):
    world = world_before_vans_mcp
    assert section(world.ok("start"), "換成新版") == [".mcp.json"]
    world.ok("finish")
    assert json.loads(world.text(".mcp.json")) == {"mcpServers": {"my-tools": MY_TOOLS, "vans-mcp": VANS_MCP}}


def test_an_update_keeps_the_own_server_of_the_student_in_mcp_json(world_before_vans_mcp):
    world = world_before_vans_mcp
    write(world.project, {".mcp.json": mcp_json(my_tools=MY_TOOLS, weather=STUDENT_SERVER)})
    assert section(world.ok("start"), "要合併") == [".mcp.json"]
    write(world.project, {".mcp.json": mcp_json(my_tools=MY_TOOLS, vans_mcp=VANS_MCP, weather=STUDENT_SERVER)})
    world.ok("choose", "combined", ".mcp.json")
    assert section(world.ok("finish"), "合併了") == [".mcp.json"]
    assert json.loads(world.show(".mcp.json")) == {
        "mcpServers": {"my-tools": MY_TOOLS, "vans-mcp": VANS_MCP, "weather": STUDENT_SERVER}}


# --- the vcstage skill
SKILL = ".agents/skills/vcstage/"
# 參考資料 (docs/adr/0020): the files of the student as they are, also when nobody can use them
DOCS = {".peas/docs/班規.txt": "遲到三次要打掃\r\n請假\n".encode(), ".peas/docs/手冊.pdf": b"%PDF-1.7\n%\xe2\xe3\xcf\xd3\r\n\x00\xff\n%%EOF\n",
        ".peas/docs/分數.xlsx": b"PK\x03\x04"}


def write_docs(project):
    for path, content in DOCS.items():
        (project / path).parent.mkdir(parents=True, exist_ok=True)
        (project / path).write_bytes(content)


def docs_stayed(world):
    """They have the same bytes in the folder, in the commit before the change and in the one after it. In a commit, git can write
    the line ends of a text in its own way."""
    def is_committed(path, content, at):
        there = subprocess.run(["git", "show", f"{at}:{path}"], cwd=world.project, capture_output=True, check=True).stdout
        return there == content or path.endswith(".txt") and there == content.replace(b"\r\n", b"\n")
    return all((world.project / path).read_bytes() == content and is_committed(path, content, "HEAD~1") and is_committed(path, content, "HEAD")
               for path, content in DOCS.items())


def test_the_vcstage_skill_is_always_the_new_one(world):
    """Also a file that the student changed and we did not, that the student deleted, and that we delete."""
    write(world.template, {SKILL + "gone.md": "gone\n", SKILL + "plain.md": "plain1\n", SKILL + "both.md": "both1\n"})
    world.publish({}, "3")
    world.make_project()
    world.publish({SKILL + "gone.md": None, SKILL + "plain.md": "plain2\n", SKILL + "both.md": "both2\n",
                   SKILL + "added.md": "added\n"}, "4")
    write(world.project, {SKILL + "SKILL.md": "mine\n", SKILL + "gone.md": "mine\n", SKILL + "both.md": None,
                          SKILL + "added.md": "my name\n", SKILL + "my_own.md": "my own\n", ".gitignore": ".agents/\n"})
    changed = [SKILL + name for name in ("SKILL.md", "added.md", "both.md", "gone.md")]
    said = world.ok("check")
    assert section(said, "你改過的 vcstage skill") == changed
    assert "要問學生" not in said and "要合併" not in said
    world.ok("start")
    said = world.ok("finish")
    assert section(said, "你改過的 vcstage skill") == changed
    assert section(said, "換成新版") == [SKILL + "plain.md"]
    for name, text in {"SKILL.md": "skill1\n", "plain.md": "plain2\n", "both.md": "both2\n", "added.md": "added\n",
                       "my_own.md": "my own\n"}.items():
        assert world.text(SKILL + name) == text
    assert not (world.project / SKILL / "gone.md").exists()
    assert world.show(SKILL + "added.md", "HEAD~1") == "my name\n"   # the old text stays, also when .gitignore names it


def test_a_folder_in_the_place_of_a_skill_file_stops(world):
    write(world.project, {SKILL + "SKILL.md": None})
    write(world.project, {SKILL + "SKILL.md/x.txt": "x\n"})
    for command in ("check", "start"):
        assert SKILL + "SKILL.md" in world.stops(command, "移到別的名字")


# --- the check that the app opens
def test_when_the_app_does_not_open_all_files_of_the_update_go_back(world):
    write(world.project, {"shell/b.py": "mine\n", "stage/index.html": "my page\n"})
    before = world.files()
    world.app_fails()
    world.ok("start")
    write(world.project, {"stage/later.html": "later\n"})
    done = world.run("finish")
    said = done.stderr.decode("utf-8")
    assert done.returncode == 1
    assert "退回" in said and "請" in said and "ImportError: 壞了" in said
    assert world.files() == {**before, "stage/later.html": b"later\n"}
    assert not (world.project / "shell/新的").exists()
    assert len(world.log()) == 2
    assert git(world.project, "status", "--porcelain", "-z") == "?? stage/later.html\0"
    (world.place / "fresh" / "problem.txt").unlink()
    world.ok("start")
    world.ok("finish")


def test_the_app_opens_in_a_copy_without_env(world):
    """The app changes the database and agents.json at the start. The fake one does it too."""
    write(world.project, {".env": SECRET, "tools/.env": SECRET, "agents.json": "{}\n", ".vcstage/connection.key": "code"})
    world.ok("start")
    before = world.files()
    world.ok("finish")
    folder, tried = json.loads((world.place / "fresh" / "tried.json").read_text(encoding="utf-8"))
    assert {path: text for path, text in world.files().items() if path != VERSION} == before
    assert tried["shell/a.py"].split() == ["a2"] and tried["stage/db/app.db"].split() == ["data"]
    assert not [path for path in tried if ".env" in path or ".vcstage/" in path]
    assert not Path(folder).exists()


# --- cancel
def test_cancel_goes_back_to_the_state_before_start(world):
    write(world.project, {"shell/b.py": "mine\n"})
    before = world.files()
    world.ok("start")
    assert world.files() != before
    world.stops("start", "已經開始")
    world.stops("check", "已經開始")
    world.ok("cancel")
    assert world.files() == before
    assert git(world.project, "status", "--porcelain") == ""
    world.stops("cancel", "沒有正在做的更新")
    world.stops("finish", "還沒有開始更新")


def test_a_file_that_cannot_change_stops_the_update_and_all_files_go_back(world):
    locked = world.project / "stage/db.js"
    locked.chmod(stat.S_IREAD)
    before = world.files()
    done = world.run("start")
    assert done.returncode == 1
    assert "退回" in done.stderr.decode("utf-8")
    assert world.files() == before
    locked.chmod(stat.S_IREAD | stat.S_IWRITE)
    world.ok("start")


@pytest.mark.parametrize("command, event, path", [
    ("start", "open", "學生 專案/shell/a.py"), ("start", "open", "學生 專案/shell/新的/檔案.py"),
    ("start", "os.remove", "學生 專案/shell/gone/old.py"), ("finish", "open", "學生 專案/" + VERSION)])
def test_cancel_works_after_the_program_stopped_halfway(world, command, event, path):
    before = world.files()
    if command == "finish":
        world.ok("start")
    world.goes_off_at(event, path)
    assert world.run(command).returncode == 9
    world.is_on_again()
    for again in ("check", "start", "finish"):
        world.stops(again, "停在一半")
    world.ok("cancel")
    assert world.files() == before
    assert git(world.project, "status", "--porcelain") == ""
    world.ok("start")
    world.ok("finish")


def test_the_program_stopped_directly_after_the_update_commit(world):
    world.ok("start")
    world.goes_off_at("os.remove", "/.git/")
    assert world.run("finish").returncode == 9
    world.is_on_again()
    assert "更新已經完成" in world.ok("finish")
    assert "已經是最新版" in world.ok("check")
    assert len(world.log()) == 2


# --- which version the project has
def test_a_deleted_version_file_comes_from_the_git_history(world):
    world.make_project()   # from publication 2
    world.publish({"shell/b.py": "b3\n"}, "3")
    write(world.project, {VERSION: None})
    world.commit()
    said = world.ok("check")
    assert "現在的版本：2027-01-02（2222222）" in said
    assert section(said, "換成新版") == ["shell/b.py"]


def test_the_version_file_of_the_project_comes_before_its_history(world):
    world.make_project()
    world.publish({"shell/b.py": "b3\n"}, "3")
    world.publish({"shell/b.py": "b4\n"}, "4")
    write(world.project, {VERSION: json.dumps({"date": "2027-01-03", "commit": "3" * 40})})
    assert "現在的版本：2027-01-03（3333333）" in world.ok("check")


def test_a_version_that_the_template_does_not_have_stops(world):
    write(world.project, {VERSION: json.dumps({"date": "2027-01-09", "commit": "9" * 40})})
    for command in ("check", "start"):
        assert "9999999" in world.stops(command, "請找老師")


@pytest.mark.parametrize("content", ["", "{", "[]", '{"date": "2027-01-02"}', '{"date": "2027-01-02", "commit": 2}'])
def test_a_broken_version_file_without_a_history_stops(world, content):
    write(world.project, {VERSION: content})
    world.stops("start", "請找老師")


# --- .env
def test_env_never_gets_into_a_commit(world):
    """Also without .gitignore, in a folder, and when it is already staged."""
    write(world.project, {".gitignore": "# empty\n", ".env": SECRET, "tools/.env": SECRET, "tools/.ENV.local": SECRET,
                          ".vcstage/connection.key": "code\n", ".venv/a.py": "x\n", "tools/new.py": "x\n"})
    git(world.project, "add", "-f", ".env")
    said = world.ok("start")
    assert section(said.replace("、", "\n  ").replace("：", "\n  "), "這些沒有放進") == [
        ".env", "tools/.ENV.local", "tools/.env"]
    said += world.ok("finish")
    assert "secret" not in said
    for at in ("HEAD", "HEAD~1"):
        assert "tools/new.py" in world.committed(at)
        assert not [path for path in world.committed(at) if path.lower().startswith((".env", "tools/.env", ".v"))]
    assert world.text(".env") == world.text("tools/.env") == SECRET
    assert git(world.project, "ls-files", ".env") == ""


COPIES_OF_ENV = [".env - Copy", ".env - 複製", ".env_old", ".env-backup", ".env copy", ".envrc", "tools/.ENV2",
                 ".env - Copy.example", ".env.example - Copy"]


def test_copies_of_env_never_get_into_a_commit_or_into_the_copy(world):
    """The student can put the secrets into a copy of the example too. A folder is one line."""
    write(world.project, {path: SECRET for path in COPIES_OF_ENV})
    write(world.project, {".env-old/a.txt": SECRET, ".env-old/b/c.txt": SECRET})
    said = world.ok("start")
    left_out = next(line for line in said.splitlines() if line.startswith("這些沒有放進")).split("：")[1].split("、")
    assert sorted(left_out) == sorted([*COPIES_OF_ENV, ".env-old/"])
    world.ok("finish")
    assert not [path for path in world.committed() if ".env" in path.lower()]
    tried = json.loads((world.place / "fresh" / "tried.json").read_text(encoding="utf-8"))[1]
    assert not [path for path in tried if ".env" in path.lower()]


@pytest.mark.parametrize("path", [".env", "tools/.env", ".env.local", ".env - Copy", ".env-old/a.txt"])
def test_env_that_git_already_records_stops(world, path):
    write(world.project, {path: SECRET})
    git(world.project, "add", "-f", path)
    git(world.project, "commit", "--quiet", "-m", "student")
    write(world.project, {path: SECRET + "more\n"})
    for command in ("check", "start"):
        said = world.stops(command, "git rm --cached")
        assert path.replace("a.txt", "") in said and "secret" not in said
    git(world.project, "rm", "--quiet", "--cached", path)
    world.ok("start")
    assert path not in world.committed()
    assert world.text(path) == SECRET + "more\n"


def test_env_example_is_a_normal_file(world):
    examples = [".env.example", ".env.local.example", "tools/.env.sample", ".envrc.template", ".env__my_own-1.example"]
    write(world.project, {path: "MITAC_EMAIL=\n" for path in examples})
    assert "沒有放進" not in world.ok("start")
    assert set(examples) <= set(world.committed())


def test_a_long_name_that_starts_with_env_takes_no_long_time(world):
    write(world.project, {".env" + "_" * 60 + "!": SECRET})   # world.run() has a time limit
    assert "沒有放進" in world.ok("start")


# --- .gitignore
EXPOSED = ".gitignore 換過以後，git 不再擋住這些檔案"
GKEY = ["gkey.json（這一行：gkey.json）"]


@pytest.mark.parametrize("student, answer", [("", None), ("mine/\n", "new"), ("mine/\n", "combined"), ("mine/\n", "mine")])
def test_an_update_names_the_files_that_gitignore_does_not_keep_out_any_more(world, student, answer):
    """The new version has no line for gkey.json. The next commit of the student would take the file."""
    rules = FIRST[".gitignore"]
    world.publish({".gitignore": rules + "gkey.json\n"}, "3")
    world.make_project()
    world.publish({".gitignore": rules + "new.txt\n"}, "4")
    write(world.project, {".gitignore": rules + "gkey.json\n" + student, "gkey.json": SECRET})
    assert section(world.ok("check"), EXPOSED) == ([] if answer else GKEY)
    assert section(world.ok("start"), EXPOSED) == ([] if answer else GKEY)
    if answer == "combined":
        write(world.project, {".gitignore": rules + "new.txt\n" + student})
    expected = [] if answer == "mine" else GKEY
    if answer:
        assert section(world.ok("choose", answer, ".gitignore"), EXPOSED) == expected
    assert section(world.ok("finish"), EXPOSED) == expected
    assert "gkey.json" not in world.committed() and "gkey.json" not in world.committed("HEAD~1")


# --- what stops an update before a file changes
def test_an_open_app_stops_each_command(world):
    write(world.project, {".vcstage/tools.lock": ""})
    with take_lock(world.project / ".vcstage/tools.lock"):
        for command in ("check", "start", "finish", "cancel"):
            world.stops(command, "還開著")
    world.ok("start")


def test_a_project_without_its_own_git_stops(world):
    remove_tree(world.project / ".git")
    world.stops("start", "沒有自己的 git")
    git(world.place, "init", "--quiet")   # a repo around the project is not the repo of the project
    world.stops("start", "沒有自己的 git")
    assert not (world.project / ".git").exists()


def test_a_broken_git_folder_is_not_a_project_without_git(world):
    (world.project / ".git" / "HEAD").unlink()
    done = world.run("start")
    said = done.stderr.decode("utf-8")
    assert done.returncode == 1 and "沒有自己的 git" not in said and "not a git repository" in said


def test_a_computer_without_git_stops(world):
    world.stops("start", "找不到 git", env={name: value for name, value in os.environ.items() if name.upper() != "PATH"}
                | {"PATH": str(world.place)})


def test_a_merge_that_is_not_complete_stops(world):
    git(world.project, "switch", "--quiet", "-c", "other")
    write(world.project, {"stage/index.html": "other\n"})
    world.commit()
    git(world.project, "switch", "--quiet", "main")
    write(world.project, {"stage/index.html": "main\n"})
    world.commit()
    assert subprocess.run(["git", "merge", "other"], cwd=world.project, capture_output=True).returncode
    world.stops("start", "做到一半")
    write(world.project, {"stage/index.html": "both\n"})
    git(world.project, "add", "-A")   # no conflict any more, but the merge is not complete
    world.stops("start", "做到一半")


def test_a_project_that_is_not_on_a_branch_stops(world):
    git(world.project, "switch", "--quiet", "--detach")
    world.stops("start", "分支")


@pytest.mark.parametrize("command", ["finish", "cancel"])
def test_another_branch_after_start_stops(world, command):
    world.ok("start")
    git(world.project, "switch", "--quiet", "-c", "other")
    world.stops(command, "分支")
    git(world.project, "switch", "--quiet", "main")
    world.ok(command)


def test_git_without_a_name_stops(world):
    git(world.place, "config", "--file", "gitconfig", "--remove-section", "user")
    for command in ("check", "start"):
        world.stops(command, "user.name")


def test_a_template_that_nobody_can_reach_stops(world):
    """The clone is there, but the program cannot ask if it is the newest one."""
    world.template.rename(world.place / "moved")
    for command in ("check", "start"):
        world.stops(command, "確認網路")


def test_an_old_or_incomplete_clone_stops(world):
    write(world.template, {"shell/b.py": "b3\n"})
    git(world.template, "commit", "--quiet", "-a", "-m", "newer")
    world.stops("start", "不是最新的")
    remove_tree(world.clone)
    git(world.place, "clone", "--quiet", "--depth", "1", world.template.as_uri(), str(world.clone))
    world.stops("start", "不完整")


def test_the_wrong_folder_stops(world):
    world.stops("start", "找不到資料夾", project=world.place / "nothing")
    world.stops("start", "不是 VCStage 專案", project=world.place / "fresh")
    world.stops("start", "暫存資料夾", project=world.clone)


# --- git of the student
def test_hooks_and_signatures_of_the_student_do_not_run(world):
    hook = world.project / ".git/hooks/pre-commit"
    hook.parent.mkdir(exist_ok=True)
    for name in ("pre-commit", "commit-msg", "post-commit"):
        hook.with_name(name).write_text("#!/bin/sh\ntouch ran\nexit 1\n", newline="\n")
        hook.with_name(name).chmod(0o755)
    for name, value in (("commit.gpgSign", "true"), ("gpg.program", "no-such-program")):
        git(world.project, "config", name, value)
    write(world.project, {"stage/index.html": "mine\n"})
    world.ok("start")
    world.ok("finish")
    assert len(world.log()) == 3
    assert not (world.project / "ran").exists()


def test_another_git_repo_in_the_project_stays_out_and_is_named(world):
    write(world.project, {"stage/other/a.txt": "x\n"})
    git(world.project / "stage/other", "init", "--quiet")
    said = world.ok("start")
    assert "stage/other/" in said
    assert not [path for path in world.committed() if path.startswith("stage/other")]


def test_nothing_is_pushed(world):
    remote = world.place / "github.git"
    git(world.place, "init", "--quiet", "--bare", str(remote))
    git(world.project, "remote", "add", "origin", str(remote))
    git(world.project, "push", "--quiet", "-u", "origin", "main")
    before = git(remote, "rev-parse", "main")
    assert "檔案.py" in world.ok("start")
    world.ok("finish")
    assert git(remote, "rev-parse", "main") == before


def test_a_project_without_shell_can_run_the_program(world):
    remove_tree(world.project / "shell")
    said = world.ok("start")
    assert "shell/a.py（你刪掉了，但是新版改過）" in section(said, "要問學生")
    world.ok("choose", "new", "shell/a.py")
    world.ok("finish")
    assert world.text("shell/a.py") == "a2\n"


def test_an_update_never_touches_the_skills_of_the_peas_agents(world):
    """They are files of the student (docs/adr/0019), and the commit before the update has them."""
    skills = {".peas/skills/check-order/SKILL.md": "---\ndescription: 檢查訂單時用\n---\n1. 讀價錢\n",
              ".peas/skills/check-order/prices.md": "餅乾 30 元\r\n", ".peas/skills/壞掉的/note.txt": "x\n"}
    write(world.project, skills)
    for command in ("check", "start", "finish"):
        assert ".peas" not in world.ok(command)
    assert world.text("shell/a.py") == "a2\n"
    assert {path: world.files()[path].decode("utf-8") for path in skills} == skills
    assert set(skills) <= set(world.committed("HEAD~1")) & set(world.committed())
    assert git(world.project, "status", "--porcelain", "-z") == ""


def test_an_update_never_touches_the_reference_files_of_the_peas_agents(world):
    write_docs(world.project)
    for command in ("check", "start", "finish"):
        assert ".peas" not in world.ok(command)
    assert world.text("shell/a.py") == "a2\n"
    assert docs_stayed(world)
    assert git(world.project, "status", "--porcelain", "-z") == ""
