"""When the stage reloads around a 網頁提問: the page first gets time to save the answer
(docs/adr/0008, docs/design/page-question.md section 6).

The tests move the clock of the wait themselves, so no test waits for the 3 or the 15 seconds.
"""

import http.client
import json
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import pytest
import uvicorn
from clients import another_computer, this_computer

from shell import page_question, server
from shell.mitac import NetworkError, NotFoundError, ReplyStream
from shell.page_agents import PageAgents
from shell.stage_version import StageVersion


class FakeClient:
    """A login on the platform. Clear may_answer to hold the answer, and may_list to hold the App list."""

    def __init__(self):
        self.token, self.create_error, self.reply = "token", None, [{"delta": "配司康"}]
        self.asked, self.listing = threading.Event(), threading.Event()   # set when the call arrives
        self.may_answer, self.may_list = threading.Event(), threading.Event()
        self.may_answer.set()
        self.may_list.set()

    def create_session(self, space_id, app_id, name, session_id=None):
        if self.create_error:
            raise self.create_error
        return session_id

    def run_sse(self, space_id, app_id, session_id, text, after_stop=False):
        def items():
            self.asked.set()
            self.may_answer.wait(5)
            for item in self.reply:
                if isinstance(item, Exception):
                    raise item
                yield item
        return ReplyStream(items(), self.may_answer.set)

    def list_apps(self, space_id):
        self.listing.set()
        self.may_list.wait(5)
        return []

    def delete_session(self, space_id, app_id, session_id):
        pass


class Clock:
    now = 1000.0

    def __call__(self):
        return self.now


@pytest.fixture(autouse=True)
def clock(monkeypatch):
    clock = Clock()
    monkeypatch.setattr(server, "STAGE_VERSION", StageVersion(clock))
    return clock


@pytest.fixture(autouse=True)
def platform(tmp_path, monkeypatch):
    """A student who is logged in and chose App 74."""
    monkeypatch.setattr(server, "ENV_FILE", tmp_path / ".env")
    monkeypatch.setattr(server, "AGENTS_FILE", tmp_path / "agents.json")   # no agent 名單
    monkeypatch.setenv("MITAC_SPACE_ID", "2")
    monkeypatch.setenv("MITAC_APP_ID", "74")
    fake = FakeClient()
    monkeypatch.setattr(server.STATE, "client", fake)
    yield fake
    fake.may_answer.set()
    fake.may_list.set()


@pytest.fixture(autouse=True)
def stage(tmp_path, monkeypatch):
    """A temporary stage folder with one page and the notes Migration. app.db is ready."""
    folder = tmp_path / "stage"
    (folder / "db" / "migrations").mkdir(parents=True)
    (folder / "db" / "migrations" / "001_notes.sql").write_text(
        "CREATE TABLE notes (id INTEGER PRIMARY KEY, text TEXT NOT NULL);", encoding="utf-8")
    monkeypatch.setattr(server, "STAGE", folder)
    change_page(folder)
    save_answer()
    version()
    return folder


def change_page(stage):
    """The agent writes a page. Each text has another length, so the watcher sees it also within one clock tick."""
    page = stage / "index.html"
    page.write_text((page.read_text(encoding="utf-8") if page.exists() else "") + "<p>舞台</p>", encoding="utf-8")


def version():
    return this_computer().post("/api/stage/check").json()["version"]


def sql(text, *params):
    return this_computer().post("/api/db/sql", json={"sql": text, "params": list(params)})


def save_answer():
    assert sql("INSERT INTO notes (text) VALUES (?)", "配司康").status_code == 200


def ask(**body):
    return this_computer().post("/api/agent/ask", json={"question": "推薦一個點心", **body})


@pytest.fixture
def asking(platform):
    """Call asking() to send a question that waits for its answer. may_answer.set() lets it end."""
    with ThreadPoolExecutor(4) as pool:
        def send(**body):
            platform.asked.clear()
            platform.may_answer.clear()
            question = pool.submit(ask, **body)
            assert platform.asked.wait(5)
            return question
        yield send
        platform.may_answer.set()


# --- no question: as before


def test_without_a_question_a_change_is_published_at_once(stage):
    before = version()
    change_page(stage)
    assert version() == before + 1


# --- during the question and after the answer


def test_a_change_waits_for_the_answer_and_3_more_seconds(stage, platform, asking, clock):
    before = version()
    question = asking()
    change_page(stage)
    clock.now += 170
    assert version() == before

    platform.may_answer.set()
    assert question.result(5).json()["answer"] == "配司康"

    clock.now += 2.9
    assert version() == before
    clock.now += 0.1
    assert version() == before + 1


def test_each_save_after_the_answer_gives_one_more_second(stage, clock):
    before = version()
    ask()
    change_page(stage)
    clock.now += 2.5
    save_answer()
    clock.now += 0.9
    save_answer()   # 3.4 seconds after the answer
    clock.now += 0.9
    assert version() == before
    clock.now += 0.1
    assert version() == before + 1


def test_an_early_save_does_not_make_the_wait_shorter(stage, clock):
    before = version()
    ask()
    change_page(stage)
    save_answer()
    clock.now += 2.9
    assert version() == before
    clock.now += 0.1
    assert version() == before + 1


@pytest.mark.parametrize("statement", ["SELECT * FROM notes", "INSERT INTO nothing VALUES (1)"])
def test_only_a_finished_change_of_the_data_makes_the_wait_longer(stage, clock, statement):
    before = version()
    ask()
    change_page(stage)
    clock.now += 2.5
    sql(statement)
    clock.now += 0.5
    assert version() == before + 1


def test_a_save_after_the_wait_does_not_hold_the_reload(stage, clock):
    before = version()
    ask()
    clock.now += 3
    change_page(stage)
    save_answer()
    assert version() == before + 1


def test_a_page_that_saves_all_the_time_reloads_after_15_seconds(stage, clock):
    before = version()
    ask()
    change_page(stage)
    for _ in range(29):
        clock.now += 0.5
        save_answer()
    assert version() == before   # 14.5 seconds
    clock.now += 0.5
    assert version() == before + 1


def test_the_next_question_holds_the_change_until_its_own_wait_ends(stage, platform, asking, clock):
    before = version()
    ask()
    change_page(stage)
    clock.now += 2
    question = asking()
    clock.now += 60
    assert version() == before
    platform.may_answer.set()
    question.result(5)
    clock.now += 2.9
    assert version() == before
    clock.now += 0.1
    assert version() == before + 1


def test_a_busy_question_does_not_start_a_wait(stage, platform, asking, clock):
    before = version()
    question = asking()
    change_page(stage)
    assert ask().json()["code"] == "busy"
    clock.now += 20
    assert version() == before   # the first question still runs
    platform.may_answer.set()
    question.result(5)
    clock.now += 3
    assert version() == before + 1


def test_a_question_that_never_ran_does_not_make_the_wait_longer(stage, clock):
    before = version()
    ask()
    change_page(stage)
    clock.now += 2.9
    assert ask(question=" ").json()["code"] == "empty_question"
    assert another_computer().post("/api/agent/ask", json={"question": "推薦"}).status_code == 403
    clock.now += 0.1
    assert version() == before + 1


# --- a question with no answer: the same wait


def test_a_question_that_fails_also_waits(stage, platform, clock):
    platform.reply = [{"delta": "配"}, NetworkError("連線中斷。")]
    before = version()
    assert ask().json()["code"] == "network"
    change_page(stage)
    clock.now += 2.9
    assert version() == before
    clock.now += 0.1
    assert version() == before + 1


def test_a_question_over_the_time_limit_also_waits(stage, asking, clock, monkeypatch):
    monkeypatch.setattr(page_question, "TIME_LIMIT", 0.5)
    before = version()
    assert asking().result(5).json()["code"] == "time_limit"
    change_page(stage)
    clock.now += 2.9
    assert version() == before
    clock.now += 0.1
    assert version() == before + 1


def test_the_stage_waits_until_the_error_text_is_sent(stage, platform, clock):
    """The App is gone, so VCStage reads the App list for the hint on the right. The place 「進行中」 is free by then."""
    server.AGENTS_FILE.write_text(json.dumps({"space_id": 2, "default": "海盜店長", "agents": [
        {"name": "海盜店長", "purpose": "", "app_id": 76, "app_name": "pirate_shop"}]}), encoding="utf-8")
    platform.create_error = NotFoundError("找不到。")
    platform.may_list.clear()
    before = version()
    with ThreadPoolExecutor(1) as pool:
        question = pool.submit(ask)
        assert platform.listing.wait(5)
        change_page(stage)
        clock.now += 60
        held = version()
        platform.may_list.set()
        assert question.result(5).json()["code"] == "agent_not_found"
    assert held == before
    clock.now += 2.9
    assert version() == before
    clock.now += 0.1
    assert version() == before + 1


# --- real sockets: the event stream, and a page that leaves


@pytest.fixture
def browser():
    """Call browser(method, path, body) to send a request over a real socket. It returns the connection."""
    vcstage = uvicorn.Server(uvicorn.Config(server.app, host="127.0.0.1", port=0, lifespan="off",
                                            log_level="warning", timeout_graceful_shutdown=1))
    thread = threading.Thread(target=vcstage.run, daemon=True)
    thread.start()
    wait_for(lambda: vcstage.started)
    port = vcstage.servers[0].sockets[0].getsockname()[1]
    connections = []

    def send(method, path, body=None):
        connection = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
        connections.append(connection)
        connection.request(method, path, body and json.dumps(body), {"Content-Type": "application/json"})
        return connection

    yield send
    for connection in connections:
        connection.close()
    vcstage.should_exit = True
    thread.join(5)


def wait_for(is_true):
    deadline = time.monotonic() + 5
    while not is_true():
        assert time.monotonic() < deadline
        time.sleep(0.01)


class Events:
    """The event stream of a page. next() gives the next event and its number."""

    def __init__(self, browser):
        self._connection = browser("GET", "/api/stage/events")
        self._response = self._connection.getresponse()

    def next(self):
        while not (line := self._response.readline().decode().strip()).startswith("event: "):
            assert line or not self._response.isclosed()
        return line.removeprefix("event: "), int(self._response.readline().decode().removeprefix("data: "))


def test_the_event_stream_holds_the_change_and_then_sends_it(stage, browser, clock):
    before = version()
    events = Events(browser)
    assert events.next() == ("hello", before)
    ask()
    change_page(stage)
    version()      # the watcher sees the change
    save_answer()
    assert events.next()[0] == "db-change"   # a change event would come before it
    clock.now += 3
    assert events.next() == ("change", before + 1)


def test_a_page_that_connects_during_the_wait_still_gets_the_change(stage, browser, clock):
    before = version()
    ask()
    change_page(stage)
    version()
    events = Events(browser)
    assert events.next() == ("hello", before)
    clock.now += 3
    assert events.next() == ("change", before + 1)


def test_the_event_stream_sends_a_change_without_a_question_at_once(stage, browser):
    events = Events(browser)
    _, before = events.next()
    change_page(stage)
    version()
    assert events.next() == ("change", before + 1)


def test_a_change_of_the_data_sends_only_db_change(stage, browser):
    before = version()
    events = Events(browser)
    events.next()
    save_answer()
    assert events.next()[0] == "db-change"
    assert version() == before


# --- agents-change: the files of the agents, and which page asks which agent


@pytest.fixture
def watcher(monkeypatch):
    """The same check that VCStage makes each second. Call it after a change."""
    monkeypatch.setattr(server, "PAGE_AGENTS", PageAgents())
    server.check_project_files()
    return server.check_project_files


def test_a_change_of_the_agents_sends_only_a_number_and_no_reload(stage, browser, watcher):
    before, number = version(), watcher()
    events = Events(browser)
    events.next()
    changes = [server.AGENTS_FILE, server.AGENTS_FILE.parent / "agents" / "pirate.md",
               server.AGENTS_FILE.parent / ".vcstage" / "chat.json",
               server.AGENTS_FILE.parent / ".vcstage" / "made-agents.json"]   # a half-done work changes only this one
    for path in changes:
        path.parent.mkdir(exist_ok=True)
        path.write_text("海盜店長", encoding="utf-8")
        assert watcher() == number + 1 == watcher()   # the second check sees no change
        number += 1
        assert events.next() == ("agents-change", number)
    assert version() == before


def test_a_page_that_asks_another_agent_sends_agents_change_also_during_a_question(stage, asking, platform, browser, watcher):
    number, before = watcher(), version()
    events = Events(browser)
    events.next()
    question = asking()
    (stage / "shop.html").write_text('<script>agent.ask(q, {agent: "海盜店長"})</script>', encoding="utf-8")
    assert watcher() == number + 1
    assert events.next() == ("agents-change", number + 1)   # the reload waits for the answer
    assert version() == before
    platform.may_answer.set()
    question.result(5)


def test_a_page_that_asks_the_same_agents_sends_no_agents_change(stage, watcher):
    number = watcher()
    change_page(stage)
    assert watcher() == number


def test_vcstage_looks_for_changes_by_itself(stage, monkeypatch):
    monkeypatch.setattr(server, "POLL_SECONDS", 0.02)
    monkeypatch.setattr(server, "AGENTS_LAST", None)
    with this_computer():   # it starts the watcher
        wait_for(lambda: server.AGENTS_LAST is not None)
        time.sleep(0.1)
        number = server.AGENTS_VERSION
        server.AGENTS_FILE.write_text("{}", encoding="utf-8")
        wait_for(lambda: server.AGENTS_VERSION == number + 1)


def test_one_failed_look_does_not_end_the_watcher(stage, monkeypatch):
    monkeypatch.setattr(server, "POLL_SECONDS", 0.02)
    monkeypatch.setattr(server, "AGENTS_LAST", None)
    failed = []

    def fail_two_times():
        if len(failed) < 2:
            failed.append(1)
            raise PermissionError(13, "in use")
    with this_computer():
        wait_for(lambda: server.AGENTS_LAST is not None)
        monkeypatch.setattr(server, "copy_for_mock", fail_two_times)
        wait_for(lambda: len(failed) == 2)
        number = server.AGENTS_VERSION
        server.AGENTS_FILE.write_text("{}", encoding="utf-8")
        wait_for(lambda: server.AGENTS_VERSION == number + 1)


def test_a_page_that_leaves_also_waits(stage, platform, browser, clock):
    platform.may_answer.clear()
    before = version()
    page = browser("POST", "/api/agent/ask", {"question": "推薦一個點心"})
    assert platform.asked.wait(5)
    change_page(stage)
    clock.now += 60
    page.close()
    wait_for(lambda: server.STAGE_VERSION._questions == 0)   # nobody gets the response, so no entry shows its end
    clock.now += 2.9
    assert version() == before
    clock.now += 0.1
    assert version() == before + 1
