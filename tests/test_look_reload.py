"""A change of the 外觀 while VCStage is open (docs/adr/0023): each window puts it on by itself, and no window loads again.

The tests open VCStage with a temporary project. look_reload_page.js runs the scripts of a window with a small browser of its own.
"""

import json
import os
import re
import subprocess
from pathlib import Path

import pytest
import requests
from clients import another_computer, this_computer

from shell import agent_window, my_tools_page, server
from shell.stage_version import StageVersion

REPO = Path(__file__).resolve().parent.parent
STATIC = REPO / "shell" / "static"
VERSION = "/static/look-version.json"
PAGE = REPO / "tests" / "look_reload_page.js"
NAMES = re.findall(r"^  async (\w+)\(\)", PAGE.read_text(encoding="utf-8").split("const tests = {")[1], re.MULTILINE)
LOGO = b'<svg xmlns="http://www.w3.org/2000/svg"><circle r="4"/></svg>'


class Clock:
    now = 1000.0

    def __call__(self):
        return self.now


@pytest.fixture(autouse=True)
def clock(monkeypatch):
    clock = Clock()
    monkeypatch.setattr(server, "STAGE_VERSION", StageVersion(clock))
    return clock


@pytest.fixture
def stage(tmp_path, monkeypatch):
    """The stage of a temporary project with one page, and no 外觀."""
    folder = tmp_path / "stage"
    folder.mkdir()
    (folder / "index.html").write_text("<p>舞台</p>", encoding="utf-8")
    monkeypatch.setattr(server, "STAGE", folder)
    monkeypatch.setattr(server, "AGENTS_FILE", tmp_path / "agents.json")
    check()
    return folder


@pytest.fixture
def save(stage):
    """save(settings, {"logo.svg": bytes}): the Coding Agent writes the 外觀. settings can also be a text that is not JSON."""
    def write(settings, files=None):
        (stage / "look").mkdir(exist_ok=True)
        for name, content in (files or {}).items():
            (stage / "look" / name).write_bytes(content)
        text = settings if isinstance(settings, str) else json.dumps(settings)
        (stage / "look" / "look.json").write_text(text, encoding="utf-8")
    return write


@pytest.fixture
def ports(stage):
    """我的工具 and the 確認視窗 of the same project."""
    opened = [my_tools_page.start(stage.parent, 8790)]
    try:
        opened.append(agent_window.start(stage.parent, 8790, agent_window.AgentWork(*(4 * [lambda *_given, **_more: {}]))))
        yield opened
    finally:
        for port in opened:
            port.stop()


def look():
    answer = this_computer().get(VERSION)
    assert (answer.status_code, answer.headers["cache-control"]) == (200, "no-store")
    return answer.json()["version"]


def check():
    return this_computer().post("/api/stage/check").json()


# --- the version of the 外觀


def test_without_a_look_there_is_no_version(stage):
    assert look() == ""
    (stage / "index.html").write_text("<p>另一頁</p>", encoding="utf-8")
    assert look() == ""


@pytest.mark.parametrize("settings", [
    {"light": {"accent": "#1d4ed8"}}, {"mode": "dark"}, {"font": ["標楷體"]}, {"corners": 2}, {"name": "小明點心店"}, {"logo": "logo.svg"}])
def test_each_kind_of_setting_gives_another_version(save, settings):
    save({}, {"logo.svg": LOGO})
    before = look()
    assert look() == before != ""
    save(settings)
    assert look() not in ("", before)


def test_a_file_that_keeps_its_name_and_its_time_gives_another_version(save, stage):
    save({"logo": "logo.svg"}, {"logo.svg": LOGO, "hero.png": b"1"})
    logo = stage / "look" / "logo.svg"
    before, time = look(), logo.stat()
    logo.write_bytes(LOGO.replace(b"4", b"5"))
    os.utime(logo, ns=(time.st_atime_ns, time.st_mtime_ns))
    after = look()
    assert after != before
    (stage / "look" / "hero.png").write_bytes(b"12")   # no setting names it, but a page can show it
    assert look() != after


def test_a_broken_file_and_its_repair_give_new_versions(save):
    save({"mode": "dark"})
    good = look()
    save("{")
    broken = look()
    assert broken not in ("", good)
    assert this_computer().get("/api/look").json()["title"]
    save({"mode": "dark"})
    assert look() != broken
    assert this_computer().get("/api/look").json() == {"title": "", "items": []}


def test_a_look_that_goes_away_has_no_version(save, stage):
    save({"mode": "dark"})
    (stage / "look" / "look.json").unlink()
    assert look() == ""


def test_each_port_and_a_classmate_get_the_same_version(save, ports):
    save({"name": "小明點心店"})
    assert another_computer().get(VERSION).json() == {"version": look()}
    for port in ports:
        answer = requests.get(port.url[:-1] + VERSION, headers={"Sec-Fetch-Site": "same-origin"}, timeout=10)
        assert (answer.json(), answer.headers["cache-control"]) == ({"version": look()}, "no-store")


# --- the version of the stage: a change of only the 外觀 does not make the stage load again


def test_a_change_of_only_the_look_gives_no_new_version_of_the_stage(save, stage):
    before = check()["version"]
    save({"mode": "dark"}, {"logo.svg": LOGO})
    assert check()["version"] == before
    (stage / "look" / "logo.svg").unlink()
    assert check()["version"] == before


def test_a_change_of_the_look_and_a_page_gives_a_new_version_of_the_stage(save, stage):
    before = check()["version"]
    save({"mode": "dark"})
    (stage / "index.html").write_text("<p>另一頁</p>", encoding="utf-8")
    assert check()["version"] == before + 1


@pytest.mark.parametrize("name", ["looks/one.css", "pages/look/one.css", "look.html"])
def test_a_file_with_a_name_like_the_look_is_a_part_of_the_stage(stage, name):
    before = check()["version"]
    (stage / name).parent.mkdir(parents=True, exist_ok=True)
    (stage / name).write_text("a", encoding="utf-8")
    assert check()["version"] == before + 1


def test_the_stage_says_when_a_page_question_holds_the_reload(stage, clock):
    assert check()["hold"] is False
    server.STAGE_VERSION.question_started()
    assert check()["hold"] is True
    server.STAGE_VERSION.answer_sent()
    clock.now += 2.9
    assert check()["hold"] is True
    clock.now += 0.1
    assert check()["hold"] is False


# --- the windows: look_reload_page.js has these tests


@pytest.mark.parametrize("name", NAMES)
def test_on_the_screen(name):
    done = subprocess.run(["node", str(PAGE), str(STATIC), name], capture_output=True, encoding="utf-8", timeout=30)
    assert done.returncode == 0, done.stderr
