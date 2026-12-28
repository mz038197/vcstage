"""The tool port: who can connect, the connection note, and the same folder opened twice (docs/adr/0006)."""

import json
import os
import signal
import socket
import subprocess
import sys
from pathlib import Path

import pytest
import requests
from clients import is_closed

from shell import server, tool_port

REPO = Path(__file__).resolve().parent.parent

CALL = {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "list_my_tools", "arguments": {}}}


def note(root) -> dict:
    return json.loads((root / ".vcstage" / "connection.key").read_text(encoding="utf-8"))


def post(root, *, path="/mcp", code=None, **headers):
    """A call with the port and the code of the note, as VansPod does. headers change or add a header."""
    found = note(root)
    sent = {"X-VCStage-Code": found["code"] if code is None else code,
            "Accept": "application/json, text/event-stream", **headers}
    return requests.post(f"http://127.0.0.1:{found['port']}{path}", headers=sent, json=CALL, timeout=10)


@pytest.fixture
def project(tmp_path):
    port = tool_port.start(tmp_path)
    yield tmp_path
    port.stop()


# --- who can connect
def test_a_call_with_the_port_and_the_code_of_the_note_works(project):
    response = post(project)
    assert response.status_code == 200
    assert response.json()["result"]["structuredContent"]["ok"] is True


@pytest.mark.parametrize("origin", ["https://example.com", "http://127.0.0.1:8790", "null"])
def test_a_request_with_an_origin_is_refused(project, origin):
    assert post(project, Origin=origin).status_code == 403


def test_a_request_with_a_referer_but_no_origin_is_allowed(project):
    assert post(project, Referer="https://example.com/").status_code == 200


@pytest.mark.parametrize("host", ["example.com", "127.0.0.1.example.com", "localhost.example.com:80", "192.168.0.5"])
def test_another_host_is_refused(project, host):
    assert post(project, Host=host).status_code == 403


@pytest.mark.parametrize("host", ["127.0.0.1", "localhost", "LOCALHOST:1234"])
def test_a_host_of_this_computer_is_allowed(project, host):
    assert post(project, Host=host).status_code == 200


def test_a_wrong_code_is_refused_and_not_repeated(project):
    response = post(project, code="wrong-code")
    assert response.status_code == 401
    assert note(project)["code"] not in response.text and "wrong-code" not in response.text


def test_a_request_with_no_code_is_refused(project):
    response = requests.post(f"http://127.0.0.1:{note(project)['port']}/mcp", json=CALL, timeout=10)
    assert response.status_code == 401


def test_the_code_in_the_url_is_refused(project):
    assert post(project, path=f"/mcp?code={note(project)['code']}", code="").status_code == 401


def test_the_origin_is_checked_before_the_code(project):
    assert post(project, code="wrong-code", Origin="https://example.com").status_code == 403


def test_each_path_has_the_same_protection(project):
    assert post(project, path="/other", code="wrong-code").status_code == 401
    assert post(project, path="/other").status_code == 404


# --- the connection note
def test_each_start_writes_a_new_code(tmp_path):
    codes = set()
    for _ in range(2):
        port = tool_port.start(tmp_path)
        codes.add(note(tmp_path)["code"])
        assert post(tmp_path).status_code == 200
        port.stop()
    assert len(codes) == 2


def test_git_ignores_the_note_but_not_the_tools(monkeypatch):
    monkeypatch.setattr(server, "ROOT", REPO)   # git check-ignore needs the real repo

    def ignored(path):
        return subprocess.run(["git", "check-ignore", "-q", path], cwd=server.ROOT).returncode == 0

    assert ignored(".vcstage/connection.key")
    assert not ignored("tools/add_note.py")


# --- the same folder opened twice
def test_the_second_start_gives_no_tools_and_leaves_the_note(project):
    before = note(project)
    with pytest.raises(tool_port.AlreadyOpen):
        tool_port.start(project)
    assert note(project) == before
    assert post(project).status_code == 200


def test_another_folder_gets_its_own_tool_port(project, tmp_path_factory):
    other = tmp_path_factory.mktemp("other")
    port = tool_port.start(other)
    try:
        assert post(other).status_code == 200
        assert post(project, code=note(other)["code"]).status_code == 401
    finally:
        port.stop()


def test_a_new_start_gives_the_tools_after_the_first_one_was_killed(tmp_path, monkeypatch):
    monkeypatch.setattr(server, "ROOT", REPO)   # the other process imports shell from the real repo
    first = subprocess.Popen(
        [sys.executable, "-c", "import os, sys, time; from pathlib import Path; from shell import tool_port;"
                               "port = tool_port.start(Path(sys.argv[1])); print(os.getpid(), flush=True); time.sleep(60)",
         str(tmp_path)], cwd=server.ROOT, stdout=subprocess.PIPE)
    try:
        pid = int(first.stdout.readline())   # on Windows, first is only the launcher of the .venv
        with pytest.raises(tool_port.AlreadyOpen):
            tool_port.start(tmp_path)
        os.kill(pid, signal.SIGTERM if os.name == "nt" else signal.SIGKILL)   # on Windows, SIGTERM is a hard kill
        first.wait(10)
    finally:
        first.kill()
        first.stdout.close()
    port = tool_port.start(tmp_path)
    try:
        assert post(tmp_path).status_code == 200
    finally:
        port.stop()


# --- uv run app
@pytest.fixture
def run_app(tmp_path, monkeypatch):
    """Run `uv run app` for a temporary project. while_open runs at the point where the stage is open."""
    def run(while_open, *args):
        opened = []

        def stage(_app, **options):
            opened.append(options["host"])
            while_open()

        monkeypatch.setattr(server, "ROOT", tmp_path)
        monkeypatch.setattr(server.uvicorn, "run", stage)
        monkeypatch.setattr(sys, "argv", ["app", "--no-browser", *args])
        server.main()
        assert len(opened) == 1   # the stage opened
        return opened[0]

    monkeypatch.setattr(server, "AGENTS_FILE", tmp_path / "agents.json")   # the window locks its folder
    monkeypatch.setattr(server, "ENV_FILE", tmp_path / ".env")   # the app adds a line to it
    monkeypatch.setattr(server.STATE, "agent_window", None)
    monkeypatch.setattr(server.STATE, "agent_window_problem", "")
    run.root = tmp_path
    return run


def test_the_app_opens_the_tool_port_and_closes_it_at_the_end(run_app):
    seen = []

    def while_open():
        seen.append(server.STATE.tool_port)
        post(run_app.root).raise_for_status()
        assert not is_closed(seen[0])

    run_app(while_open)
    assert is_closed(seen[0])


def test_the_tool_port_stays_on_127_0_0_1_when_the_stage_is_open_to_the_network(run_app):
    def while_open():
        number = note(run_app.root)["port"]
        socket.create_connection(("127.0.0.1", number), timeout=5).close()
        with pytest.raises(OSError):   # a port on 0.0.0.0 also answers on this address
            socket.create_connection(("127.0.0.2", number), timeout=5).close()

    assert run_app(while_open, "--host", "0.0.0.0") == "0.0.0.0"


def test_the_stage_opens_when_the_tool_port_cannot_start(run_app, capsys):
    (run_app.root / ".vcstage").write_text("a file in the place of the folder", encoding="utf-8")
    run_app(lambda: None)
    assert "「我的工具」沒有啟動" in capsys.readouterr().out


def test_the_stage_opens_when_the_mcp_package_is_missing(run_app, capsys, monkeypatch):
    monkeypatch.setitem(sys.modules, "mcp.server", None)
    for name in ("shell.tool_port", "shell.my_tools_mcp"):
        monkeypatch.delitem(sys.modules, name, raising=False)
    monkeypatch.delattr("shell.tool_port", raising=False)
    monkeypatch.delattr("shell.my_tools_mcp", raising=False)
    run_app(lambda: None)
    assert "「我的工具」沒有啟動" in capsys.readouterr().out


def test_the_second_app_says_that_the_first_one_gives_the_tools(run_app, capsys):
    port = tool_port.start(run_app.root)
    try:
        run_app(lambda: None)
        assert "先開的" in capsys.readouterr().out
        assert post(run_app.root).status_code == 200   # the end of the second app leaves the first one alone
    finally:
        port.stop()


def test_the_code_is_not_in_the_terminal_or_the_log(run_app, capfd, caplog):
    codes = []

    def while_open():
        codes.append(note(run_app.root)["code"])
        post(run_app.root)
        post(run_app.root, code=codes[0] + "x")
        post(run_app.root, Origin="https://example.com")
        post(run_app.root, path="/other")

    caplog.set_level("DEBUG")
    run_app(while_open)
    shown = capfd.readouterr()
    assert codes[0] not in shown.out + shown.err + caplog.text
    assert "工具" not in shown.out   # nothing to tell the student when all is well
