"""The 確認視窗: its own port, who can use it, and what it asks project_agents (docs/adr/0010).

The functions of project_agents are fakes here: they only write down what the window asked."""

import json
import re
import socket
import subprocess
import sys
import threading
from functools import partial
from pathlib import Path

import pytest
import requests
from fastapi.testclient import TestClient

from shell import agent_command, agent_window, local_port, my_tools_page, server

REPO = Path(__file__).resolve().parent.parent
STAGE_PORT = 8790
STAGE = "http://127.0.0.1:8790"
FIELDS = {"name": "海盜店長", "purpose": "和客人聊天", "personality": "你是一位海盜。", "tools": "我的工具"}
MADE = {"ok": True, "file": "agent_k3f9", "name": "海盜店長", "space_id": 12, "agent_id": 104, "app_id": 76, "notes": []}
NOTHING = {"fields": {}, "space_id": None, "agent_id": None}


class FakeAgents:
    def __init__(self):
        self.asked = []
        self.running, self.last = None, None
        self.go_on = threading.Event()   # 建立 waits for it
        self.go_on.set()
        self.started = threading.Event()

    def plan(self, do, file=None):
        self.asked.append(("plan", do, file))
        return {"ok": True, "do": do, "space_id": None, "spaces": [{"id": 12, "name": "第 3 組"}]}

    def answer(self, plan_id, choice, given):
        self.asked.append(("answer", plan_id, choice, given))
        if choice == "go_on":
            return {**MADE, "file": plan_id}
        self.running = {"do": "create", "file": None, "name": "海盜店長"}
        self.started.set()
        self.go_on.wait(10)
        self.running, self.last = None, {**MADE, "do": "create"}
        return MADE

    def models(self, provider_id):
        self.asked.append(("models", provider_id))
        return {"ok": True, "models": ["gpt"], "details": None}

    def work(self):
        return {"running": self.running, "last": self.last}


@pytest.fixture
def agents():
    fake = FakeAgents()
    yield fake
    fake.go_on.set()


def as_work(fake):
    return agent_window.AgentWork(plan=fake.plan, answer=fake.answer, work=fake.work, models=fake.models)


@pytest.fixture
def window(tmp_path, agents):
    port = agent_window.start(tmp_path, STAGE_PORT, as_work(agents))
    yield port
    port.stop()


def post(window, path, body):
    """A request as the window itself sends it."""
    return requests.post(window.url + path, json=body, timeout=15,
                         headers={"Origin": window.url.rstrip("/"), "Sec-Fetch-Site": "same-origin"})


def answer(window, **body) -> dict:
    response = post(window, "window/answer", body)
    assert response.status_code == 200, response.text
    return response.json()


# --- what the window asks
def test_the_plan_says_what_to_show(window, agents):
    plan = post(window, "window/plan", {"do": "create"}).json()
    assert plan["spaces"] == [{"id": 12, "name": "第 3 組"}]
    post(window, "window/plan", {"do": "send", "file": "agent_k3f9"})
    assert agents.asked == [("plan", "create", None), ("plan", "send", "agent_k3f9")]


def test_an_answer_has_the_plan_the_choice_and_what_the_student_gave(window, agents):
    assert answer(window, plan_id="p1", choice="make", fields=FIELDS, space_id=12) == MADE
    assert agents.asked == [("answer", "p1", "make", {"fields": FIELDS, "space_id": 12, "agent_id": None})]


def test_an_answer_with_nothing_more(window, agents):
    assert answer(window, plan_id="p1", choice="go_on")["ok"] is True
    assert agents.asked == [("answer", "p1", "go_on", NOTHING)]


@pytest.mark.parametrize("key", ["space_id", "agent_id"])
@pytest.mark.parametrize("number", ["12", True, {}])
def test_a_number_that_is_not_one_changes_nothing(window, agents, key, number):
    assert answer(window, plan_id="p1", choice="make", fields=FIELDS, **{key: number})["ok"] is False
    assert agents.asked == []


def test_what_is_not_text_arrives_as_empty_text(window, agents):
    answer(window, plan_id=7, choice=None, fields={"name": 7, "purpose": None})
    answer(window, plan_id="p1", choice="save", fields="x")
    assert agents.asked == [("answer", "", "", {**NOTHING, "fields": {"name": "", "purpose": ""}}),
                            ("answer", "p1", "save", NOTHING)]


@pytest.mark.parametrize("file", ["../agent_k3f9", "agents/agent_k3f9", "agent_k3f9.md", "", 7])
def test_a_file_that_is_not_a_name_is_not_used(window, agents, file):
    assert post(window, "window/plan", {"do": "send", "file": file}).json()["code"] == "no_such_file"
    assert agents.asked == []


def test_the_work_can_be_seen_while_it_runs_and_after(window, agents):
    def look():
        return requests.get(window.url + "window/work", headers={"Sec-Fetch-Site": "same-origin"}, timeout=10).json()

    assert look() == {"running": None, "last": None}
    agents.go_on.clear()
    student = threading.Thread(target=answer, args=(window,), kwargs={"choice": "make", "fields": FIELDS})
    student.start()
    assert agents.started.wait(10)
    assert look()["running"]["name"] == "海盜店長"
    agents.go_on.set()
    student.join(10)
    assert look() == {"running": None, "last": {**MADE, "do": "create"}}


# --- an answer that did not reach the window
def look_for(window, request) -> dict:
    return requests.get(window.url + "window/work", params={"request": request}, timeout=10,
                        headers={"Sec-Fetch-Site": "same-origin"}).json()["request"]


def test_the_window_finds_the_answer_of_its_own_request(window, agents):
    assert look_for(window, "one") is None   # it did not arrive, so the window can send it
    agents.go_on.clear()
    student = threading.Thread(target=answer, args=(window,),
                               kwargs={"choice": "make", "fields": FIELDS, "request": "one"})
    student.start()
    assert agents.started.wait(10)
    assert look_for(window, "one") == {"answer": None}   # it runs
    agents.go_on.set()
    student.join(10)
    assert look_for(window, "one") == {"answer": MADE}
    assert look_for(window, "two") is None   # the result of other work is not the answer of this request


def test_each_answer_belongs_to_its_request(window):
    answer(window, choice="make", fields=FIELDS, request="one")
    wrong = answer(window, choice="make", space_id="x", request="two")
    answer(window, plan_id="agent_other", choice="go_on", request="three")
    assert look_for(window, "one") == {"answer": MADE}
    assert look_for(window, "two") == {"answer": wrong} and wrong["ok"] is False
    assert look_for(window, "three")["answer"]["file"] == "agent_other"


def test_a_request_that_vcstage_could_not_finish_does_not_run_for_ever(window, agents, monkeypatch):
    def broken(*_):
        raise RuntimeError("a bug")
    monkeypatch.setattr(agents, "answer", broken)
    client = TestClient(agent_window.make_app(as_work(agents)), raise_server_exceptions=False)
    assert client.post("/window/answer", json={"choice": "go_on", "request": "one"}).status_code == 500
    assert client.get("/window/work", params={"request": "one"}).json()["request"] is None


# --- the outside of the window
def test_only_vcstage_can_show_the_window(window):
    response = requests.get(window.url, timeout=10)
    assert response.status_code == 200
    policy = [rule.strip() for rule in response.headers["Content-Security-Policy"].split(";")]
    assert "frame-ancestors http://127.0.0.1:8790 http://localhost:8790" in policy
    assert "script-src 'self'" in policy and "default-src 'none'" in policy


def test_the_window_has_the_same_policy_as_the_my_tools_page(window, tmp_path):
    page = my_tools_page.start(tmp_path, STAGE_PORT)
    try:
        names = ("Content-Security-Policy", "X-Content-Type-Options", "Cache-Control")
        ours, theirs = (requests.get(url, timeout=10).headers for url in (window.url, page.url))
        assert [ours[name] for name in names] == [theirs[name] for name in names]
    finally:
        page.stop()


def test_the_window_can_get_each_file_that_the_outside_names(window):
    names = re.findall(r'(?:src|href)="/([^"]+)"', requests.get(window.url, timeout=10).text)
    assert any(name.endswith(".js") for name in names) and any(name.endswith(".css") for name in names)
    for name in names:
        assert requests.get(window.url + name, timeout=10).status_code == 200, name


def test_the_window_never_makes_html_from_a_text():
    for script in (agent_window.STATIC / "agent-window").glob("*.js"):
        assert not re.search(r"\.(inner|outer)HTML|insertAdjacentHTML|document\.write", script.read_text(encoding="utf-8"))


# --- who can use it: each rule refuses a request, and accepts a similar one
WINDOW = "http://127.0.0.1:50123"   # the address of the window in these tests


CODE = "the-code-of-this-start"


class FakeCommands:
    def __init__(self):
        self.ran, self.requests = [], agent_command.WindowRequests()

    def knows(self, name):
        return name in ("status", "list", "use", "send", "delete")

    def run(self, name, given):
        self.ran.append((name, given))
        return {"ok": True}


@pytest.fixture
def commands():
    return FakeCommands()


@pytest.fixture
def ask(agents, commands, tmp_path):
    """ask(method, path, ...) gives the HTTP status."""
    app = agent_window.Guard(agent_window.make_app(as_work(agents), commands, docs_root=lambda: tmp_path), STAGE_PORT,
                             partial(agent_window.is_allowed, code=CODE), agent_window.refusal)

    def ask_window(method="GET", path="/window/work", host="127.0.0.1:50123", source="127.0.0.1", **headers):
        sent = {"host": host} | {name.replace("_", "-"): value for name, value in headers.items()}
        body = {"choice": "go_on", "do": "create", "provider_id": 5} if method == "POST" else None
        return TestClient(app, base_url=WINDOW, client=(source, 50000)).request(
            method, path, headers=sent, json=body).status_code

    return ask_window


@pytest.mark.parametrize("path", ["/", "/window/work"])
def test_the_host_is_this_computer_with_this_port(ask, path):
    assert ask(path=path, host="127.0.0.1:50123") == 200
    assert ask(path=path, host="localhost:50123") == 200
    assert ask(path=path, host="127.0.0.1:50124") == 403
    assert ask(path=path, host="localhost") == 403
    assert ask(path=path, host="stage.example.com:50123") == 403


def test_the_source_address_is_this_computer(ask):
    assert ask(source="127.0.0.1") == 200
    assert ask(source="192.168.1.35") == 403


def test_the_models_of_one_provider(window, agents):
    assert post(window, "window/models", {"provider_id": 5}).json()["models"] == ["gpt"]
    for wrong in ("5", True, None, {}):
        assert post(window, "window/models", {"provider_id": wrong}).json()["code"] == "wrong_choice"
    assert agents.asked == [("models", 5)]


@pytest.mark.parametrize("path", ["/window/plan", "/window/answer", "/window/models"])
def test_a_post_needs_the_origin_of_the_window(ask, agents, path):
    assert ask("POST", path, origin=WINDOW) == 200
    assert len(agents.asked) == 1
    for origin in (STAGE, "http://localhost:50123", "https://example.com", "null"):
        assert ask("POST", path, origin=origin) == 403
    assert ask("POST", path) == 403
    assert len(agents.asked) == 1


def test_a_code_does_not_replace_the_origin(ask, agents):
    assert ask("POST", "/window/answer", x_vcstage_code=CODE) == 403
    assert agents.asked == []
    assert ask("POST", "/window/answer", x_vcstage_code=CODE, origin=WINDOW) == 200


@pytest.mark.parametrize("path", ["/window/docs/add?name=a.txt", "/window/docs/delete"])
def test_only_the_window_on_this_computer_changes_the_reference_files(ask, tmp_path, path):
    """docs/adr/0020. The body of ask() has no name, so 刪除 finds no file here. test_peas_docs_add.py deletes one."""
    file = tmp_path / ".peas" / "docs" / "a.txt"
    send = partial(ask, "POST", path)
    for origin in (STAGE, "http://localhost:50123", "https://example.com", "null"):
        assert send(origin=origin) == 403
    assert send() == 403
    assert send(x_vcstage_code=CODE) == 403   # a command of the Coding Agent
    assert send(origin=WINDOW, source="192.168.1.35") == 403
    assert send(origin=WINDOW, host="stage.example.com:50123") == 403
    assert send(origin=WINDOW, x_forwarded_for="127.0.0.1") == 403
    assert not file.exists()
    assert send(origin=WINDOW) == 200
    assert file.exists() == ("add" in path)
    assert ask("POST", "/command/docs/add", x_vcstage_code=CODE) == 404


def test_the_frame_in_vcstage_can_open_the_outside_but_not_the_work(ask):
    assert ask(path="/", sec_fetch_site="same-site") == 200
    assert ask(sec_fetch_site="same-site") == 403
    assert ask(sec_fetch_site="same-origin") == 200


def test_a_forwarded_request_is_refused(ask):
    assert ask(x_requested_with="VCStage") == 200
    assert ask(x_forwarded_for="127.0.0.1") == 403


def test_an_entry_that_is_not_there_is_404(ask):
    assert ask("POST", "/window/other", origin=WINDOW) == 404
    assert ask("POST", "/command/other", x_vcstage_code=CODE) == 404


COMMANDS = ["/command/status", "/command/list", "/command/use", "/command/send", "/command/delete"]


@pytest.mark.parametrize("path", COMMANDS)
def test_a_command_needs_the_code_of_this_start(ask, commands, path):
    assert ask("POST", path) == 403
    for wrong in ("", "code", CODE + "x", CODE[:-1], CODE.upper()):
        assert ask("POST", path, x_vcstage_code=wrong) == 403
    assert commands.ran == []
    assert ask("POST", path, x_vcstage_code=CODE) == 200
    assert len(commands.ran) == 1


@pytest.mark.parametrize("path", COMMANDS)
def test_a_web_page_cannot_use_a_command_also_with_the_code(ask, commands, path):
    for origin in (WINDOW, STAGE, "http://localhost:50123", "https://example.com", "null", ""):
        assert ask("POST", path, x_vcstage_code=CODE, origin=origin) == 403
    assert ask("POST", path, x_vcstage_code=CODE, sec_fetch_site="cross-site") == 403
    assert commands.ran == []
    assert ask("POST", path, x_vcstage_code=CODE) == 200


def test_a_command_comes_from_this_computer_to_this_port(ask, commands):
    send = partial(ask, "POST", "/command/send", x_vcstage_code=CODE)
    assert send(host="stage.example.com:50123") == 403
    assert send(host="127.0.0.1:50124") == 403
    assert send(source="192.168.1.35") == 403
    assert send(x_forwarded_for="127.0.0.1") == 403
    assert commands.ran == []
    assert send(host="localhost:50123") == 200


def test_without_a_code_no_command_comes_in(agents, commands):
    app = agent_window.Guard(agent_window.make_app(as_work(agents), commands), STAGE_PORT, agent_window.is_allowed,
                             agent_window.refusal)
    client = TestClient(app, base_url=WINDOW, client=("127.0.0.1", 50000))
    assert client.post("/command/send", headers={"X-VCStage-Code": ""}, json={}).status_code == 403
    assert client.post("/window/plan", headers={"Origin": WINDOW}, json={"do": "create"}).status_code == 200


def test_closing_the_window_needs_its_origin_too(ask, commands):
    commands.requests.ask({"do": "delete", "file": "pirate"})
    assert ask("POST", "/window/cancel") == 403
    assert ask("POST", "/window/cancel", x_vcstage_code=CODE) == 403
    assert ask("POST", "/window/cancel", origin=WINDOW) == 200


# --- agent.key
def key_of(root):
    return json.loads((root / ".vcstage" / "agent.key").read_text(encoding="utf-8"))


def test_each_start_has_a_new_code_and_a_normal_end_deletes_the_key(tmp_path, agents, commands):
    codes = set()
    for _ in range(2):
        port = agent_window.start(tmp_path, STAGE_PORT, as_work(agents), commands)
        key = key_of(tmp_path)
        assert set(key) == {"port", "code"} and key["port"] == port.number and len(key["code"]) >= 32
        codes.add(key["code"])
        refused = requests.post(port.url + "command/status", headers={"X-VCStage-Code": "x"}, json={}, timeout=10)
        answered = requests.post(port.url + "command/status", headers={"X-VCStage-Code": key["code"]}, json={}, timeout=10)
        assert (refused.status_code, answered.status_code) == (403, 200)
        assert not any(key["code"] in part for one in (refused, answered) for part in (one.text, str(one.headers)))
        port.stop()
        assert not (tmp_path / ".vcstage" / "agent.key").exists()
    assert len(codes) == 2


def test_the_second_vcstage_does_not_change_the_key_of_the_first(window, tmp_path, agents):
    before = key_of(tmp_path)
    with pytest.raises(agent_window.AlreadyOpen):
        agent_window.start(tmp_path, STAGE_PORT, as_work(agents))
    assert key_of(tmp_path) == before


def test_a_refusal_has_the_form_of_the_other_failures(window):
    response = requests.post(window.url + "window/answer", headers={"Origin": STAGE}, json={}, timeout=10)
    assert response.status_code == 403
    assert (response.json()["ok"], response.json()["code"]) == (False, "forbidden")
    assert "建立 agent" in response.json()["message"]


# --- the port
def test_the_port_is_only_on_127_0_0_1(window):
    assert local_port.HOST == "127.0.0.1"
    socket.create_connection(("127.0.0.1", window.number), timeout=5).close()
    with pytest.raises(OSError):   # a port on 0.0.0.0 also answers on this address
        socket.create_connection(("127.0.0.2", window.number), timeout=5).close()


def test_the_second_vcstage_of_the_same_folder_has_no_window(window, tmp_path, agents):
    with pytest.raises(agent_window.AlreadyOpen, match="先開的"):
        agent_window.start(tmp_path, STAGE_PORT, as_work(agents))
    assert requests.get(window.url, timeout=10).status_code == 200


def test_another_folder_and_a_later_start_have_their_window(tmp_path, agents, window, tmp_path_factory):
    other = tmp_path_factory.mktemp("other")
    for _ in range(2):
        port = agent_window.start(other, STAGE_PORT, as_work(agents))
        assert requests.get(port.url, timeout=10).status_code == 200
        port.stop()


def test_the_window_does_not_import_mcp(monkeypatch):
    monkeypatch.setattr(server, "ROOT", REPO)   # the other process imports shell from the real repo
    code = "import sys; from shell import agent_window; sys.exit('mcp' in sys.modules)"
    assert subprocess.run([sys.executable, "-c", code], cwd=server.ROOT, timeout=60).returncode == 0
