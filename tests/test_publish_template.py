"""python -m publish.template: only the listed files go from vcstage to vcstage-template (VC-448).

The rules run on small git repos. The last tests use the real list with the last commit of this repo."""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

from publish import template

REPO = Path(__file__).resolve().parent.parent
SETUP = "# 設定\n\n## 開始\n\n三步\n\n## 給老師\n\n- 秘密\n"


def git(folder, *words):
    done = subprocess.run(["git", "-c", "core.autocrlf=false", *words], cwd=folder, capture_output=True, check=True)
    return done.stdout.decode("utf-8")


class Repos:
    """vcstage with its origin, and an empty vcstage-template."""

    def __init__(self, place):
        self.place = place
        self.source, self.origin, self.template = place / "vcstage", place / "origin.git", place / "template.git"

    def build(self):
        place = self.place
        for bare in (self.origin, self.template):
            git(place, "init", "--quiet", "--bare", "-b", "main", str(bare))
        git(place, "init", "--quiet", "-b", "master", str(self.source))
        git(self.source, "remote", "add", "origin", str(self.origin))

    def write(self, **files):
        for path, text in files.items():
            file = self.source / path
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_bytes(text.encode("utf-8"))

    def commit(self, merged=True):
        git(self.source, "add", "-A")
        git(self.source, "commit", "--quiet", "-m", "change")
        if merged:
            git(self.source, "push", "--quiet", "origin", "master")

    def publish(self, push=True):
        return template.publish(self.source, "HEAD", str(self.template), push)

    def version(self):
        return json.loads(git(self.template, "show", "main:vcstage-version.json"))

    def published(self):
        return git(self.template, "ls-tree", "-r", "--name-only", "main").split()


def commit_as_test(patch):
    for who in ("AUTHOR", "COMMITTER"):
        patch.setenv(f"GIT_{who}_NAME", "Test")
        patch.setenv(f"GIT_{who}_EMAIL", "test@example.com")


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    """The repos for all tests. Each test gets a copy, because git is slow on Windows."""
    repos = Repos(tmp_path_factory.mktemp("built"))
    with pytest.MonkeyPatch.context() as patch:
        commit_as_test(patch)
        repos.build()
        fill(repos)
    for folder in (repos.source / ".git", repos.origin, repos.template):
        shutil.rmtree(folder / "hooks")   # only examples
    return repos.place


@pytest.fixture
def repos(built, tmp_path, monkeypatch):
    commit_as_test(monkeypatch)
    monkeypatch.setattr(template, "why_it_does_not_open", lambda folder: None)
    monkeypatch.setattr(template, "today", lambda: "2026-12-22")
    shutil.copytree(built, tmp_path, dirs_exist_ok=True)
    repos = Repos(tmp_path)
    git(repos.source, "remote", "set-url", "origin", str(repos.origin))
    return repos


def fill(repos):
    repos.write(**{template.LIST: "# a comment\nSETUP.md\nshell/\n!shell/old/\n", "SETUP.md": SETUP,
                   "shell/a.py": "a\n", "shell/old/b.py": "b\n", "AGENTS.md": "teacher\n",
                   "publish/student-AGENTS.md": "這是學生的\n"})
    repos.commit()


def test_the_first_publish_gives_only_the_listed_files(repos):
    repos.write(**{"shell/not-committed.py": "x\n"})
    assert repos.publish() == ["新增  AGENTS.md", "新增  SETUP.md", "新增  shell/a.py"]
    assert repos.published() == ["AGENTS.md", "SETUP.md", "shell/a.py", "vcstage-version.json"]
    assert git(repos.template, "show", "main:SETUP.md") == "# 設定\n\n## 開始\n\n三步\n"


def test_the_student_gets_the_agents_file_for_students_and_not_ours(repos):
    repos.publish()
    assert git(repos.template, "show", "main:AGENTS.md") == "這是學生的\n"
    repos.write(**{"publish/student-AGENTS.md": "這是學生的，第二版\n"})
    repos.commit()
    assert repos.publish() == ["修改  AGENTS.md"]
    assert git(repos.template, "show", "main:AGENTS.md") == "這是學生的，第二版\n"


def test_the_next_publish_lists_new_changed_and_deleted_files(repos):
    repos.write(**{"shell/gone.py": "x\n"})
    repos.commit()
    repos.publish()
    (repos.source / "shell/gone.py").unlink()
    repos.write(**{"shell/a.py": "a2\n", "shell/new.py": "n\n", "AGENTS.md": "teacher 2\n"})
    repos.commit()
    assert repos.publish() == ["修改  shell/a.py", "刪除  shell/gone.py", "新增  shell/new.py"]
    assert repos.published() == ["AGENTS.md", "SETUP.md", "shell/a.py", "shell/new.py", "vcstage-version.json"]
    assert git(repos.template, "rev-list", "--count", "main").strip() == "2"
    assert repos.publish() == []


def test_each_publication_has_its_date_and_its_full_commit(repos, monkeypatch, capsys):
    first = git(repos.source, "rev-parse", "HEAD").strip()
    repos.publish()
    assert repos.version() == {"date": "2026-12-22", "commit": first}
    repos.write(**{"shell/a.py": "a2\n"})
    repos.commit()
    second = git(repos.source, "rev-parse", "HEAD").strip()
    monkeypatch.setattr(template, "today", lambda: "2027-01-05")
    capsys.readouterr()
    assert repos.publish() == ["修改  shell/a.py"]
    assert repos.version() == {"date": "2027-01-05", "commit": second}
    printed = capsys.readouterr().out
    assert "1 個檔案會改變" in printed
    assert f"版本檔 vcstage-version.json 會寫：2027-01-05，{second}" in printed


def test_a_new_version_file_alone_is_not_published(repos, monkeypatch, capsys):
    repos.publish()
    before = git(repos.template, "rev-parse", "main")
    repos.write(**{"AGENTS.md": "teacher 2\n"})
    repos.commit()
    monkeypatch.setattr(template, "today", lambda: "2027-01-05")
    capsys.readouterr()
    assert repos.publish() == []
    assert git(repos.template, "rev-parse", "main") == before
    printed = capsys.readouterr().out
    assert "學生那份已經一樣" in printed
    assert "vcstage-version.json" not in printed


def test_without_push_nothing_is_published(repos):
    assert repos.publish(push=False) == ["新增  AGENTS.md", "新增  SETUP.md", "新增  shell/a.py"]
    assert git(repos.template, "for-each-ref") == ""


def test_a_commit_that_is_not_merged_is_not_published(repos):
    repos.write(**{"shell/a.py": "a2\n"})
    repos.commit(merged=False)
    with pytest.raises(template.PublishError, match="還沒合併"):
        repos.publish()
    assert repos.publish(push=False)


@pytest.mark.parametrize("files, why", [
    ({template.LIST: "SETUP.md\nshell/\n!shell/renamed/\n"}, "!shell/renamed/"),
    ({"SETUP.md": "# 設定\n"}, "給老師"),
    ({"shell/a.py": "for Claude Code\n"}, "shell/a.py 寫著"),
])
def test_a_wrong_copy_is_not_published(repos, files, why):
    repos.write(**files)
    repos.commit()
    with pytest.raises(template.PublishError, match=why):
        repos.publish()
    assert git(repos.template, "for-each-ref") == ""


@pytest.mark.parametrize("line", ["AGENTS.md", "  AGENTS.md\t", "!AGENTS.md", " !AGENTS.md", "agents.md", "AGENTS.md/"])
def test_a_list_with_our_agents_file_is_not_published(repos, line):
    repos.write(**{template.LIST: f"SETUP.md\nshell/\n{line}\n"})
    repos.commit()
    with pytest.raises(template.PublishError, match=r"清單不能寫根目錄的 AGENTS\.md[\s\S]*publish/student-AGENTS\.md"):
        repos.publish()
    assert git(repos.template, "for-each-ref") == ""


def commit_agents_file(folder, text):
    """Someone puts another AGENTS.md in the student copy. None: there is no such file any more."""
    if text is None:
        (folder / "AGENTS.md").unlink()
    else:
        (folder / "AGENTS.md").write_bytes(text.encode("utf-8"))
    git(folder, "add", "-A")
    git(folder, "commit", "--quiet", "-m", "wrong")


WRONG_AGENTS = pytest.mark.parametrize("text, why", [
    ("teacher\n", "AGENTS.md 和 publish/student-AGENTS.md 不一樣"), ("這是學生的\n\n", "不一樣"), (None, "沒有 AGENTS.md")])


@WRONG_AGENTS
def test_a_copy_with_another_agents_file_is_not_published(repos, monkeypatch, text, why):
    build = template.build

    def wrong_build(source, commit, copy, date):
        changes = build(source, commit, copy, date)
        git(copy, "checkout", "--quiet", "--force", "HEAD")
        commit_agents_file(copy, text)
        return changes

    monkeypatch.setattr(template, "build", wrong_build)
    with pytest.raises(template.PublishError, match=f"沒有發布[\\s\\S]*{why}"):
        repos.publish()
    assert git(repos.template, "for-each-ref") == ""


@WRONG_AGENTS
def test_the_check_of_the_published_copy_fails_for_another_agents_file(repos, tmp_path, text, why):
    repos.publish()
    template.check_published(repos.source, "HEAD", str(repos.template))
    changed = tmp_path / "changed"
    git(tmp_path, "clone", "--quiet", str(repos.template), str(changed))
    commit_agents_file(changed, text)
    git(changed, "push", "--quiet", "origin", "main")
    with pytest.raises(template.PublishError, match=f"已經發布，但是[\\s\\S]*{why}"):
        template.check_published(repos.source, "HEAD", str(repos.template))


def test_without_the_agents_file_for_students_nothing_is_published(repos):
    git(repos.source, "rm", "--quiet", "publish/student-AGENTS.md")
    repos.commit()
    with pytest.raises(template.PublishError, match="找不到 publish/student-AGENTS.md"):
        repos.publish()
    assert git(repos.template, "for-each-ref") == ""


def test_a_name_that_only_changes_its_case_is_not_published(repos):
    """On Windows both names are one file, so an update of a project would delete it (VC-459)."""
    repos.publish()
    git(repos.source, "mv", "shell/a.py", "shell/A.py")
    repos.commit()
    with pytest.raises(template.PublishError, match=r"shell/A\.py（以前是 shell/a\.py）"):
        repos.publish()
    git(repos.source, "mv", "shell/A.py", "shell/b.py")
    repos.commit()
    assert repos.publish() == ["刪除  shell/a.py", "新增  shell/b.py"]
    git(repos.source, "mv", "shell/b.py", "shell/A.py")   # a project can still have the version with a.py
    repos.commit()
    with pytest.raises(template.PublishError, match=r"shell/A\.py（以前是 shell/a\.py）"):
        repos.publish()
    assert repos.published() == ["AGENTS.md", "SETUP.md", "shell/b.py", "vcstage-version.json"]


def test_a_copy_that_does_not_open_is_not_published(repos, monkeypatch):
    monkeypatch.setattr(template, "why_it_does_not_open", lambda folder: "打不開")
    with pytest.raises(template.PublishError, match="打不開"):
        repos.publish()
    assert git(repos.template, "for-each-ref") == ""


def test_the_published_copy_is_checked_again(repos, monkeypatch):
    opened = []
    monkeypatch.setattr(template, "why_it_does_not_open",
                        lambda folder: opened.append(folder.name) or ("打不開" if len(opened) == 2 else None))
    with pytest.raises(template.PublishError, match="已經發布，但是"):
        repos.publish()
    assert opened == ["fresh", "published"]
    monkeypatch.setattr(template, "why_it_does_not_open", lambda folder: "打不開")
    with pytest.raises(template.PublishError, match="學生現在拿到的就是這一份"):   # the check can run again
        repos.publish()


def test_the_checked_copy_can_be_saved_for_a_push_somewhere_else(repos, tmp_path):
    repos.publish()
    repos.write(**{"shell/a.py": "a2\n"})
    repos.commit()
    saved = tmp_path / "copy.bundle"
    assert template.publish(repos.source, "HEAD", str(repos.template), push=False, save=saved) == ["修改  shell/a.py"]
    assert repos.version()["commit"] != git(repos.source, "rev-parse", "HEAD").strip()   # not published
    place = tmp_path / "other"   # as the publish workflow does it: only git, and nothing from this repo
    git(tmp_path, "init", "--quiet", str(place))
    git(place, "fetch", "--quiet", str(saved), "HEAD")
    git(place, "push", "--quiet", str(repos.template), "FETCH_HEAD:refs/heads/main")
    assert git(repos.template, "show", "main:shell/a.py") == "a2\n"
    assert git(repos.template, "rev-list", "--count", "main").strip() == "2"
    template.check_published(repos.source, "HEAD", str(repos.template))


def test_nothing_is_saved_without_a_change_or_without_a_passed_check(repos, tmp_path, monkeypatch):
    saved = tmp_path / "copy.bundle"
    monkeypatch.setattr(template, "why_it_does_not_open", lambda folder: "打不開")
    with pytest.raises(template.PublishError, match="沒有發布"):
        template.publish(repos.source, "HEAD", str(repos.template), push=False, save=saved)
    assert not saved.exists()
    monkeypatch.setattr(template, "why_it_does_not_open", lambda folder: None)
    repos.publish()
    assert template.publish(repos.source, "HEAD", str(repos.template), push=False, save=saved) == []
    assert not saved.exists()


def test_a_commit_that_is_not_merged_is_not_saved(repos, tmp_path):
    repos.write(**{"shell/a.py": "a2\n"})
    repos.commit(merged=False)
    with pytest.raises(template.PublishError, match="還沒合併"):
        template.publish(repos.source, "HEAD", str(repos.template), push=False, save=tmp_path / "copy.bundle")


def test_the_check_of_the_published_copy_fails_for_another_commit_and_for_a_copy_that_does_not_open(repos, monkeypatch):
    repos.publish()
    monkeypatch.setattr(template, "why_it_does_not_open", lambda folder: "打不開")
    with pytest.raises(template.PublishError, match=r"已經發布，但是[\s\S]*打不開"):
        template.check_published(repos.source, "HEAD", str(repos.template))
    monkeypatch.setattr(template, "why_it_does_not_open", lambda folder: None)
    repos.write(**{"shell/a.py": "a2\n"})
    repos.commit()
    with pytest.raises(template.PublishError, match="不是從 vcstage"):
        template.check_published(repos.source, "HEAD", str(repos.template))


@pytest.mark.parametrize("words", [["--published"], ["--ref", "HEAD", "--push", "--published"],
                                   ["--ref", "HEAD", "--push", "--save", "copy.bundle"]])
def test_options_that_do_not_fit_together_do_nothing(monkeypatch, words):
    monkeypatch.setattr("sys.argv", ["template", *words])
    monkeypatch.setattr(template, "publish", lambda *_, **__: pytest.fail("published"))
    with pytest.raises(SystemExit) as stopped:
        template.main()
    assert stopped.value.code == 2


def test_the_printed_command_has_the_same_target(repos, capsys):
    repos.publish(push=False)
    assert f'--to "{repos.template}" --push' in capsys.readouterr().out


def test_push_needs_the_commit_of_the_list(monkeypatch):
    monkeypatch.setattr("sys.argv", ["template", "--push"])
    monkeypatch.setattr(template, "publish", lambda *_: pytest.fail("published"))
    with pytest.raises(SystemExit):
        template.main()


def test_the_section_for_the_teacher_ends_at_the_next_section():
    assert template.without_teacher_section(SETUP + "\n## 最後\n\n字\n") == "# 設定\n\n## 開始\n\n三步\n\n## 最後\n\n字\n"


def test_an_extra_file_in_the_copy_is_a_problem(repos):
    repos.write(**{"vcstage-version.json": "{}\n", "shell/vcstage-version.json": "{}\n"})
    repos.commit()
    assert template.problems_in(repos.source, ["SETUP.md", "shell/a.py", "shell/old/", template.LIST]) == [
        "SETUP.md 還有「給老師」", "publish/student-AGENTS.md 不在清單裡", "shell/vcstage-version.json 不在清單裡"]


def test_an_app_that_stops_at_once_does_not_open(tmp_path):
    assert "打不開" in template.why_it_does_not_open(tmp_path, seconds=60)


# --- the real list
def test_the_student_gets_a_project_that_opens(tmp_path, monkeypatch):
    commit_as_test(monkeypatch)
    empty = tmp_path / "template.git"
    git(tmp_path, "init", "--quiet", "--bare", str(empty))
    files = [line.split("  ")[1] for line in template.publish(REPO, "HEAD", str(empty), push=False)]
    assert {"README.md", "SETUP.md", "shell/server.py", "stage/db/app.db", "tools/add_note.py", ".mcp.json",
            ".agents/skills/vcstage/SKILL.md", ".agents/skills/setup-matt-pocock-skills/SKILL.md"} <= set(files)
    assert {path.split("/")[0] for path in files} == {
        ".agents", ".env.example", ".gitattributes", ".gitignore", ".mcp.json", "AGENTS.md", "DESIGN.md", "README.md", "SETUP.md",
        "agents", "pyproject.toml", "shell", "stage", "tools", "uv.lock"}
    assert not [path for path in files if path.split("/")[2:3] and path.split("/")[2] in (
        "migrate-to-shoehorn", "scaffold-exercises", "setup-pre-commit", "setup-ts-deep-modules")]
    ours = git(REPO, "-c", "core.quotePath=false", "ls-tree", "-r", "--name-only", "HEAD", "shell", "stage", "agents", "tools",
               ".agents/skills/vcstage").splitlines()
    assert {"shell/peas/packages.txt", "shell/peas/program.py", "shell/static/js/agent-source.js"} <= set(ours) <= set(files)
    # What the student chooses. In the template, it would choose for each new project
    assert not [path for path in files if path == "agent-source.json" or path.endswith(".peas.json")]
