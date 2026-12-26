"""The packages of PEAS (docs/adr/0014): VCStage installs them when the student chooses PEAS for the first time.
Only the HTTP entries of VCStage are used. fake_uv.py takes the place of uv, so no test needs a network."""

import json
import os
import re
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path

import pytest
from clients import another_computer, this_computer
from test_agent_list import PIRATE, a_list, project  # noqa: F401  (project is a fixture)
from test_agent_source import Classroom, real  # noqa: F401  (real is a fixture)

from shell import peas_install, server

REPO = Path(__file__).resolve().parent.parent
OFFLINE = """error: Request failed after 3 retries in 13.0s
  Caused by: Failed to fetch: `https://pypi.org/simple/jinja2/`
  Caused by: error sending request for url (https://pypi.org/simple/jinja2/)
  Caused by: client error (Connect)"""   # the words of uv 0.12.13 without a network


class Computer(Classroom):
    """A project in a folder with Chinese letters and a space, and the stand-in for uv."""

    def __init__(self, root, control):
        super().__init__(root)
        self.control = control
        self.place = root / ".vcstage" / "peas"

    def install(self):
        return self.status()["source"]["install"]

    def finish(self):
        """Wait until the installation ends."""
        end = time.monotonic() + 60
        while (now := self.install())["state"] == "running":
            assert time.monotonic() < end, now
            time.sleep(0.05)
        return now

    def wait_for(self, words):
        end = time.monotonic() + 60
        while words not in (self.install()["text"] or ""):
            assert time.monotonic() < end, self.install()
            time.sleep(0.05)

    def hold(self):
        (self.control / "wait").touch()

    def go_on(self):
        (self.control / "wait").unlink()

    def calls(self):
        """The words of each call of uv."""
        path = self.control / "calls.jsonl"
        return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()] if path.exists() else []

    def environments(self):
        return sorted(path.name for path in self.place.glob("env-*"))


@pytest.fixture
def computer(real, project, tmp_path, monkeypatch):  # noqa: F811
    root, control = tmp_path / "我的 專案", tmp_path / "uv"
    project.write(a_list(PIRATE))
    root.mkdir()
    control.mkdir()
    (control / "peas_agent.py").write_text("", encoding="utf-8")
    monkeypatch.setattr(server, "AGENTS_FILE", Path(shutil.copy(server.AGENTS_FILE, root)))
    monkeypatch.setattr(server, "PEAS_CLOSED", None)
    monkeypatch.setattr(server.STATE, "peas_packages", peas_install.PeasInstall())
    monkeypatch.setattr(peas_install, "UV", [sys.executable, str(REPO / "tests" / "fake_uv.py"), str(control)])
    monkeypatch.setattr(peas_install, "WAIT_SECONDS", 0.05)
    found = Computer(root, control)
    yield found
    (control / "wait").unlink(missing_ok=True)   # let a thread that waits end
    found.finish()


@pytest.fixture
def packages(tmp_path, monkeypatch):
    """A list that a test can change, as an update of VCStage does."""
    copy = Path(shutil.copy(peas_install.PACKAGES, tmp_path / "packages.txt"))
    monkeypatch.setattr(peas_install, "PACKAGES", copy)
    return copy


# --- the first choice


def test_the_first_choice_installs_and_only_then_changes_the_source(computer):
    computer.hold()
    assert computer.choose("peas").json() == {"ok": True, "installing": True}
    computer.wait_for("openai")
    text = computer.install()["text"]
    assert "下載" in text and "lxml" not in text   # lxml is complete
    assert computer.source() == "agent_builder" and not computer.file.exists()
    assert computer.say("你好")[-1] == {"done": True}   # the chat goes on
    computer.go_on()
    assert computer.finish() == {"state": "ready", "text": None}
    assert computer.source() == "peas"


def test_the_environment_is_apart_from_the_one_of_vcstage(computer):
    computer.choose("peas")
    computer.finish()
    program, why = peas_install.python(computer.root)
    assert why is None and computer.place in program.parents
    where = "import sys, peas_agent; print(sys.prefix)"
    prefix = subprocess.run([program, "-I", "-X", "utf8", "-c", where], capture_output=True, encoding="utf-8", check=True).stdout
    assert Path(prefix.strip()) != Path(sys.prefix) and computer.place in Path(prefix.strip()).parents
    assert ".vcstage/" in (REPO / ".gitignore").read_text(encoding="utf-8").splitlines()   # not in git
    [_venv, install] = computer.calls()
    assert install[install.index("--python") + 1] == str(program)


def test_uv_gets_only_the_list_of_vcstage_and_a_python_that_it_can_download(computer, monkeypatch):
    monkeypatch.setenv("UV_PYTHON_DOWNLOADS", "never")
    computer.choose("peas")
    computer.finish()
    [venv, install] = computer.calls()
    assert venv[venv.index("--python") + 1] == "3.12" and "--no-config" in venv
    assert {"--no-deps", "--no-config"} <= set(install)
    assert install[install.index("-r") + 1] == str(peas_install.PACKAGES)


def test_a_second_choice_installs_nothing(computer):
    computer.choose("peas")
    computer.finish()
    before = len(computer.calls())
    computer.choose("agent_builder")
    assert computer.choose("peas").json() == {"ok": True, "installing": False}
    assert computer.source() == "peas" and len(computer.calls()) == before


def test_only_agent_builder_installs_nothing(computer):
    assert computer.install()["state"] == "needed"
    computer.choose("agent_builder")
    assert computer.say("你好")[-1] == {"done": True}
    assert computer.calls() == [] and not computer.place.exists()


# --- when it does not work


@pytest.mark.parametrize("said, words", [
    (OFFLINE, "網路"), ("error: No space left on device (os error 112)", "空間"), ("error: something else", "install.log")])
def test_a_failed_installation_says_why_and_the_student_can_try_again(computer, said, words):
    (computer.control / "broken").write_text(said, encoding="utf-8")
    computer.choose("peas")
    now = computer.finish()
    assert now["state"] == "failed" and words in now["text"] and "再試一次" in now["text"]
    assert computer.source() == "agent_builder" and not computer.file.exists() and computer.environments() == []
    (computer.control / "broken").unlink()
    assert computer.choose("peas").json()["installing"]
    assert computer.finish()["state"] == "ready" and computer.source() == "peas"


def test_packages_that_do_not_start_do_not_count(computer):
    (computer.control / "peas_agent.py").write_text("raise ImportError('broken')", encoding="utf-8")
    computer.choose("peas")
    assert computer.finish()["state"] == "failed"
    assert computer.source() == "agent_builder" and peas_install.python(computer.root)[0] is None


def test_a_computer_without_uv_says_so(computer, monkeypatch):
    monkeypatch.setattr(peas_install, "UV", None)
    monkeypatch.delenv("UV", raising=False)
    monkeypatch.setenv("PATH", "")
    computer.choose("peas")
    now = computer.finish()
    assert now["state"] == "failed" and "找不到 uv" in now["text"] and computer.source() == "agent_builder"


OTHER_VCSTAGE = """
import os, sys, time
from pathlib import Path
from shell import peas_install
peas_install.UV = sys.argv[2:]
peas_install.PeasInstall().start(Path(sys.argv[1]), lambda: None)
print(os.getpid(), flush=True)
time.sleep(60)
"""


def test_a_vcstage_that_closes_in_the_middle(computer):
    computer.hold()
    other = subprocess.Popen([sys.executable, "-c", OTHER_VCSTAGE, str(computer.root), *peas_install.UV], cwd=REPO,
                             stdout=subprocess.PIPE)
    try:
        pid = int(other.stdout.readline())   # on Windows, other is only the launcher of the .venv
        end = time.monotonic() + 60
        while len(computer.calls()) < 2 and time.monotonic() < end:
            time.sleep(0.05)
        assert computer.install() == {"state": "running", "text": peas_install.ELSEWHERE}
        refused = computer.choose("peas")
        assert refused.status_code == 409 and "另一個 VCStage" in refused.json()["error"]
        os.kill(pid, signal.SIGTERM if os.name == "nt" else signal.SIGKILL)   # when the launcher ends, the lock is free
        other.wait(10)
    finally:
        other.kill()
        other.wait()
        other.stdout.close()
    now = computer.install()
    assert now["state"] == "failed" and "一半" in now["text"] and computer.source() == "agent_builder"
    computer.go_on()
    assert computer.choose("peas").json()["installing"]
    assert computer.finish()["state"] == "ready" and computer.source() == "peas"


def test_the_installation_works_when_mcp_cannot_load(tmp_path):
    """The packages of VCStage can be broken. Then the stage and step 1 still open, and step 1 looks at the lock."""
    (tmp_path / ".vcstage" / "peas").mkdir(parents=True)
    (tmp_path / ".vcstage" / "peas" / "started").touch()
    code = ("import sys; from pathlib import Path; sys.modules['mcp'] = None; from shell import peas_install; "
            "print(peas_install.PeasInstall().for_screen(Path(sys.argv[1]))['state'])")
    ran = subprocess.run([sys.executable, "-c", code, str(tmp_path)], cwd=REPO, capture_output=True, text=True, timeout=60)
    assert ran.stdout.strip() == "failed", ran.stderr[-500:]


# --- a project that has the choice already


def test_a_peas_project_from_git_asks_for_the_installation(computer):
    computer.file.write_text('{"source": "peas"}', encoding="utf-8")
    status = computer.status()
    assert status["source"]["install"]["state"] == "needed" and "安裝" in status["list_error"]
    [event] = computer.say("你好")
    assert "安裝" in event["error"]
    assert computer.calls() == []   # only after the student asks for it
    assert computer.choose("peas").json()["installing"]
    assert computer.finish()["state"] == "ready" and computer.source() == "peas"
    assert computer.status()["list_error"] is None


def test_the_student_can_go_back_to_agent_builder_during_the_installation(computer):
    computer.file.write_text('{"source": "peas"}', encoding="utf-8")
    computer.hold()
    computer.choose("peas")
    computer.wait_for("openai")
    assert computer.choose("agent_builder").status_code == 200
    computer.go_on()
    assert computer.finish()["state"] == "ready"
    assert computer.source() == "agent_builder"


def test_an_update_of_the_list_installs_one_more_time(computer, packages):
    computer.choose("peas")
    computer.finish()
    first = computer.environments()
    packages.write_bytes(packages.read_bytes().replace(b"\r\n", b"\n").replace(b"\n", b"\r\n"))
    assert computer.install()["state"] == "ready"   # git can change only the line ends
    packages.write_text("peas-agent-core==9\n", encoding="utf-8")
    assert computer.install()["state"] == "needed" and "更新" in computer.status()["list_error"]
    computer.choose("peas")
    assert computer.finish()["state"] == "ready"
    second = computer.environments()
    assert len(second) == 1 and second != first   # the old one is gone


def test_a_computer_that_lost_its_python_installs_again(computer):
    computer.choose("peas")
    computer.finish()
    [name] = computer.environments()
    config = computer.place / name / "pyvenv.cfg"
    config.write_text(re.sub(r"(?m)^home = .*$", lambda _: f"home = {computer.root / 'gone'}", config.read_text(encoding="utf-8")),
                      encoding="utf-8")
    assert computer.install()["state"] == "needed"
    computer.choose("peas")
    assert computer.finish()["state"] == "ready"


# --- who, and when


def test_the_change_waits_for_a_reply_that_runs(computer, monkeypatch):
    computer.hold()
    computer.choose("peas")
    computer.wait_for("openai")
    with monkeypatch.context() as during:
        during.setattr(server.STATE, "messages", 1)
        computer.go_on()
        computer.wait_for("回答完")
        assert computer.source() == "agent_builder"
    assert computer.finish()["state"] == "ready" and computer.source() == "peas"


def test_another_computer_cannot_start_the_installation(computer):
    assert another_computer().post("/api/agent-source", json={"source": "peas"}).status_code == 403
    assert computer.calls() == [] and computer.install()["state"] == "needed"


def test_a_closed_peas_and_the_mock_mode_install_nothing(computer, monkeypatch):
    with monkeypatch.context() as closed:
        closed.setattr(server, "PEAS_CLOSED", "還不能用。")
        assert computer.choose("peas").status_code == 409 and computer.install() is None
    with monkeypatch.context() as practice:
        practice.setattr(server, "MOCK", True)
        assert computer.choose("peas").json() == {"ok": True, "installing": False}
        assert computer.source() == "peas" and computer.install() is None
    assert computer.calls() == [] and not computer.place.exists()


# --- the list itself


def test_each_package_in_the_list_is_fixed():
    lines = [line for line in peas_install.PACKAGES.read_text(encoding="utf-8").splitlines() if line and line[0] not in " #"]
    commits = [line for line in lines if " @ " in line]
    assert [line.split(" @ ")[0] for line in commits] == list(peas_install.OURS)
    for line in commits:
        assert re.fullmatch(r"\S+ @ https://github\.com/mz038197/\S+/archive/[0-9a-f]{40}\.zip", line), line
    for line in set(lines) - set(commits):
        assert re.match(r"[\w.-]+==[\w.]+ ", line), line
