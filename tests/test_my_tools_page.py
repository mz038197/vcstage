"""The 我的工具 page: its own port, who can use it, and the list with the programs (docs/adr/0009)."""

import re
import socket
import sys

import pytest
import requests
from clients import another_computer, is_closed, this_computer
from fastapi.testclient import TestClient

from shell import local_port, my_tools_page, server

STAGE_PORT = 8790
ORDER_SNACK = '''\
from shell import tool


@tool("登記點心")
def order_snack(name: str, count: int = 1) -> str:
    """幫一位同學登記點心。

    name: 名字
    count: 幾份
    """
    return f"已登記：{name}"
'''


@pytest.fixture
def root(tmp_path):
    """A temporary project with one tool."""
    (tmp_path / "tools").mkdir()
    (tmp_path / "tools" / "order_snack.py").write_bytes(ORDER_SNACK.encode())
    return tmp_path


@pytest.fixture
def page(root):
    port = my_tools_page.start(root, STAGE_PORT)
    yield port
    port.stop()


def tools(page) -> list[dict]:
    """The list, as the page itself asks for it."""
    response = requests.get(page.url + "api/tools", headers={"Sec-Fetch-Site": "same-origin"}, timeout=10)
    assert response.status_code == 200, response.text
    assert response.json()["ok"] is True
    return response.json()["tools"]


# --- the list
def test_the_list_has_what_the_agent_sees_and_the_whole_program(page):
    [tool] = tools(page)
    del tool["places"]   # tests/test_my_tools_places.py
    del tool["version"]   # tests/test_my_tools_save.py
    del tool["no_restore"]   # tests/test_my_tools_restore.py
    assert tool == {
        "tool_name": "order_snack",
        "title": "登記點心",
        "purpose": "幫一位同學登記點心。",
        "values": [{"name": "name", "label": "名字", "type": "text", "required": True, "default": None},
                   {"name": "count", "label": "幾份", "type": "integer", "required": False, "default": "1"}],
        "usable": True,
        "file": "tools/order_snack.py",
        "text": ORDER_SNACK,
    }


def test_a_broken_tool_has_its_program_with_the_line_and_the_reason(root, page):
    text = "def broken():\n    return (1\n"
    (root / "tools" / "broken.py").write_bytes(text.encode())
    broken, good = tools(page)
    assert (broken["usable"], broken["file"], broken["line"]) == (False, "tools/broken.py", 2)
    assert "括號" in broken["reason"]
    assert broken["text"] == text
    assert good["usable"] is True


def test_a_file_that_is_not_utf_8_has_only_the_reason(root, page):
    (root / "tools" / "order_snack.py").write_bytes(ORDER_SNACK.encode("big5"))
    [tool] = tools(page)
    assert (tool["usable"], tool["text"]) == (False, None)
    assert "UTF-8" in tool["reason"]


def test_a_project_with_no_tools_has_an_empty_list(root, page):
    (root / "tools" / "order_snack.py").unlink()
    assert tools(page) == []


def test_the_next_list_has_a_change_of_the_file(root, page):
    tools(page)
    (root / "tools" / "order_snack.py").write_bytes(ORDER_SNACK.replace("登記點心", "訂點心").encode())
    [tool] = tools(page)
    assert tool["title"] == "訂點心"
    assert '@tool("訂點心")' in tool["text"]


# --- the outside of the page
def test_the_outside_has_no_program_and_only_vcstage_can_show_it(page):
    response = requests.get(page.url, timeout=10)
    assert response.status_code == 200
    assert "order_snack" not in response.text and "登記點心" not in response.text
    policy = [rule.strip() for rule in response.headers["Content-Security-Policy"].split(";")]
    assert "frame-ancestors http://127.0.0.1:8790 http://localhost:8790" in policy
    assert "script-src 'self'" in policy


def test_the_frame_in_vcstage_can_open_the_outside_but_not_the_list(page):
    from_the_frame = {"Sec-Fetch-Site": "same-site", "Referer": "http://127.0.0.1:8790/"}
    assert requests.get(page.url, headers=from_the_frame, timeout=10).status_code == 200
    assert requests.get(page.url + "api/tools", headers=from_the_frame, timeout=10).status_code == 403


def test_the_outside_checks_the_host(page):
    assert requests.get(page.url, headers={"Host": f"localhost:{page.number}"}, timeout=10).status_code == 200
    assert requests.get(page.url, headers={"Host": "stage.example.com"}, timeout=10).status_code == 403


def test_the_page_can_get_each_file_that_the_outside_names(page):
    names = re.findall(r'(?:src|href)="/([^"]+)"', requests.get(page.url, timeout=10).text)
    assert any(name.endswith(".js") for name in names) and any(name.endswith(".css") for name in names)
    for name in names:
        assert requests.get(page.url + name, timeout=10).status_code == 200, name


# --- the rules for the other entries: each one refuses a request, and accepts a similar one
PAGE = "http://127.0.0.1:50123"   # the address of the page in these tests
STAGE = "http://127.0.0.1:8790"


@pytest.fixture
def ask(root):
    """ask(method, path, ...) gives the HTTP status. The page has one more entry, POST /api/new, with no own check."""
    app = my_tools_page.make_app(root)
    ask_page = lambda method="GET", path="/api/tools", host="127.0.0.1:50123", source="127.0.0.1", **headers: (
        TestClient(my_tools_page.Guard(app, STAGE_PORT), base_url=PAGE, client=(source, 50000)).request(
            method, path, headers={"host": host} | {name.replace("_", "-"): value for name, value in headers.items()}
        ).status_code)
    ask_page.runs = []

    @app.post("/api/new")
    def new_entry():
        ask_page.runs.append("run")

    return ask_page


def test_the_source_address_is_this_computer(ask):
    assert ask(source="127.0.0.1") == 200
    assert ask(source="::1") == 200
    assert ask(source="192.168.1.35") == 403


def test_the_host_names_this_computer(ask):
    assert ask(host="localhost:50123") == 200
    assert ask(host="192.168.1.20:50123") == 403
    assert ask(host="stage.example.com") == 403


def test_an_origin_is_the_address_of_the_page_itself(ask):
    assert ask(origin=PAGE) == 200
    assert ask(origin=STAGE) == 403
    assert ask(origin="http://localhost:50123") == 403
    assert ask(origin="null") == 403


def test_sec_fetch_site_is_the_same_origin_or_none(ask):
    assert ask(sec_fetch_site="same-origin") == 200
    assert ask(sec_fetch_site="none") == 200
    assert ask(sec_fetch_site="same-site") == 403
    assert ask(sec_fetch_site="cross-site") == 403


def test_a_forwarded_request_is_refused(ask):
    assert ask(x_requested_with="VCStage") == 200
    assert ask(forwarded="for=127.0.0.1") == 403
    assert ask(x_forwarded_for="127.0.0.1") == 403


def test_a_new_entry_that_changes_something_needs_the_origin_of_the_page(ask):
    assert ask("POST", "/api/new", origin=PAGE) == 200
    assert ask.runs == ["run"]
    assert ask("POST", "/api/new") == 403
    assert ask("POST", "/api/new", origin=STAGE) == 403
    assert ask("POST", "/api/new", origin="https://example.com") == 403
    assert ask.runs == ["run"]


def test_the_other_rules_also_hold_for_a_request_with_the_origin_of_the_page(ask):
    assert ask("POST", "/api/new", origin=PAGE, source="192.168.1.35") == 403
    assert ask("POST", "/api/new", origin=PAGE, sec_fetch_site="same-site") == 403
    assert ask("POST", "/", origin=STAGE) == 403
    assert ask.runs == []


def test_a_refusal_has_the_form_of_the_tool_answers(page):
    response = requests.post(page.url + "api/tools", headers={"Origin": STAGE}, timeout=10)
    assert response.status_code == 403
    answer = response.json()
    assert (answer["ok"], answer["error"]) == (False, "forbidden")
    assert "我的工具" in answer["message"] and "登記點心" not in response.text


# --- uv run app
@pytest.fixture
def run_app(root, monkeypatch):
    """Run `uv run app` for the project. while_open runs at the point where the stage is open."""
    def run(while_open, *args):
        opened = []

        def stage(_app, **options):
            opened.append(options["host"])
            while_open()

        monkeypatch.setattr(server.uvicorn, "run", stage)
        monkeypatch.setattr(sys, "argv", ["app", "--no-browser", *args])
        server.main()
        assert len(opened) == 1   # the stage opened
        return opened[0]

    monkeypatch.setattr(server, "ROOT", root)
    monkeypatch.setattr(server.STATE, "tools_page", None)
    monkeypatch.setattr(server, "AGENTS_FILE", root / "agents.json")   # the window locks its folder
    monkeypatch.setattr(server, "ENV_FILE", root / ".env")   # the app adds a line to it
    monkeypatch.setattr(server.STATE, "agent_window", None)
    monkeypatch.setattr(server.STATE, "agent_window_problem", "")
    return run


def page_address() -> dict:
    """What the left menu asks VCStage."""
    response = this_computer().get("/api/my-tools/page")
    assert response.status_code == 200
    return response.json()


def test_the_app_opens_the_page_and_closes_it_at_the_end(run_app):
    seen = []

    def while_open():
        seen.append(server.STATE.tools_page)
        assert requests.get(page_address()["url"] + "api/tools", timeout=10).json()["tools"][0]["title"] == "登記點心"
        assert not is_closed(seen[0])

    run_app(while_open)
    assert is_closed(seen[0])


def test_only_the_vcstage_on_the_real_port_can_show_the_page(run_app):
    def while_open():
        policy = requests.get(page_address()["url"], timeout=10).headers["Content-Security-Policy"]
        assert "frame-ancestors http://127.0.0.1:8800 http://localhost:8800" in policy

    run_app(while_open, "--port", "8800")


def test_the_page_stays_on_127_0_0_1_when_the_stage_is_open_to_the_network(run_app):
    def while_open():
        number = int(page_address()["url"].rstrip("/").rpartition(":")[2])
        socket.create_connection(("127.0.0.1", number), timeout=5).close()
        with pytest.raises(OSError):   # a port on 0.0.0.0 also answers on this address
            socket.create_connection(("127.0.0.2", number), timeout=5).close()

    assert run_app(while_open, "--host", "0.0.0.0") == "0.0.0.0"


def test_the_page_opens_when_the_tool_port_cannot_start(run_app, root, capsys):
    (root / ".vcstage").write_text("a file in the place of the folder", encoding="utf-8")
    run_app(lambda: requests.get(page_address()["url"] + "api/tools", timeout=10).raise_for_status())
    assert "「我的工具」沒有啟動" in capsys.readouterr().out


def test_the_page_opens_when_the_mcp_package_is_missing(run_app, monkeypatch):
    monkeypatch.setitem(sys.modules, "mcp.server", None)
    for name in ("tool_port", "my_tools_mcp"):
        monkeypatch.delitem(sys.modules, f"shell.{name}", raising=False)
        monkeypatch.delattr(f"shell.{name}", raising=False)
    run_app(lambda: requests.get(page_address()["url"] + "api/tools", timeout=10).raise_for_status())


def test_the_stage_opens_and_the_menu_gets_the_reason_when_the_page_cannot_start(run_app, monkeypatch, capsys):
    def no_port(*_args, **_options):
        raise OSError("沒有可以用的連接埠")

    def while_open():
        answer = page_address()
        assert (answer["ok"], answer["error"]) == (False, "not_started")
        assert "沒有可以用的連接埠" in answer["message"]
        assert this_computer().get("/api/status").status_code == 200
        assert this_computer().get("/stage/index.html").status_code == 200

    monkeypatch.setattr(local_port.socket, "create_server", no_port)
    run_app(while_open)
    assert "「我的工具」的畫面沒有啟動" in capsys.readouterr().out


def test_another_computer_does_not_get_the_address(run_app):
    def while_open():
        response = another_computer().get("/api/my-tools/page")
        assert response.status_code == 403
        assert page_address()["url"] not in response.text

    run_app(while_open, "--host", "0.0.0.0")
