"""The agent 名單 in agents.json, and how the chat uses it before the student chooses a 聊天對象 (docs/design/page-question.md, sections 4 and 5).
The list can be empty (docs/design/make-agent.md, 2.5 and 11.1)."""

import json
import threading
import time
from pathlib import Path

import pytest
from clients import this_computer

from shell import agent_list, server
from shell.page_hint import PageHint

PIRATE = {"name": "海盜店長", "purpose": "用海盜的口氣和客人聊天", "app_id": 76, "app_name": "pirate_shop"}
TEACHER = {"name": "出題老師", "purpose": "", "app_id": 81, "app_name": "quiz_teacher"}


class FakeClient:
    """A login on the platform. It writes down each call, and each new Session gets the next number."""

    def __init__(self):
        self.base, self.token, self.calls = "http://platform.test", "secret-token", []

    def check_connection(self, space_id, app_id):
        self.calls.append(("check_connection", space_id, app_id))
        return "ok"

    def list_sessions(self, space_id, app_id):
        self.calls.append(("list_sessions", space_id, app_id))
        return []

    def session_history(self, space_id, app_id, session_id):
        self.calls.append(("session_history", space_id, app_id, session_id))
        return []

    def create_session(self, space_id, app_id, name):
        self.calls.append(("create_session", space_id, app_id))
        return f"s{sum(call[0] == 'create_session' for call in self.calls)}"

    def delete_session(self, space_id, app_id, session_id):
        self.calls.append(("delete_session", space_id, app_id, session_id))

    def list_connectable(self, space_id):
        self.calls.append(("list_connectable", space_id))
        return {"w1": [], "mcp": []}

    def run_sse(self, space_id, app_id, session_id, text, after_stop=False):
        from shell.mitac import ReplyStream, delta_item
        self.calls.append(("run_sse", space_id, app_id, session_id))
        return ReplyStream(iter([delta_item("你好")]), lambda: None)


class Project:
    """An old project: the Space and the App are in .env, and there is no agent 名單. All files are temporary."""

    def __init__(self, folder, platform):
        self.agents, self.env = folder / "agents.json", folder / ".env"
        self.platform = platform

    def write(self, value):
        text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
        self.agents.write_text(text, encoding="utf-8")

    def read(self):
        return json.loads(self.agents.read_text(encoding="utf-8"))

    def save(self, *agents, default="海盜店長", space_id=2):
        """One write of VCStage. Each work with an agent uses it."""
        return agent_list.update(self.agents, lambda old: {**(old or {}), **a_list(*agents, default=default),
                                                           "space_id": space_id})

    def chat(self, message="你好", **more):
        body = this_computer().post("/api/chat", json={"message": message, **more}).text
        return [json.loads(line[len("data: "):]) for line in body.splitlines() if line.startswith("data: ")]

    def status(self):
        return this_computer().get("/api/status").json()

    def asked(self, name):
        """The Space, the App and the Session of each call with this name."""
        return [call[1:] for call in self.platform.calls if call[0] == name]


@pytest.fixture
def project(tmp_path, monkeypatch):
    (tmp_path / ".env").write_text("MITAC_EMAIL=student@example.com\nMITAC_SPACE_ID=1\nMITAC_APP_ID=74\n",
                                   encoding="utf-8")
    monkeypatch.setattr(server, "ENV_FILE", tmp_path / ".env")
    monkeypatch.setattr(server, "ROOT", tmp_path)
    monkeypatch.setattr(server, "AGENTS_FILE", tmp_path / "agents.json")
    for name, value in (("BASE_URL", "http://platform.test"), ("EMAIL", "student@example.com"),
                        ("SPACE_ID", "1"), ("APP_ID", "74")):
        monkeypatch.setenv(f"MITAC_{name}", value)
    monkeypatch.setattr(server.STATE, "client", FakeClient())
    monkeypatch.setattr(server.STATE, "chat_session", None)
    monkeypatch.setattr(server.STATE, "chat_session_app", None)
    monkeypatch.setattr(server, "PAGE_HINT", PageHint())   # the hint of a page must not reach the next test
    return Project(tmp_path, server.STATE.client)


def a_list(*agents, default="海盜店長", **more):
    return {"space_id": 2, "default": default, "agents": list(agents), **more}


# --- write


def test_a_saved_list_has_the_format_of_the_design_in_utf8(project):
    project.save(PIRATE, TEACHER)

    assert project.read() == a_list(PIRATE, TEACHER)
    assert "海盜店長" in project.agents.read_text(encoding="utf-8")
    assert [file.name for file in project.agents.parent.iterdir() if file.name.startswith("agents")] == ["agents.json"]


def test_a_name_is_needed_and_spaces_around_it_do_not_count(project):
    with pytest.raises(agent_list.BadList, match="名字"):
        project.save({**PIRATE, "name": "  "}, default="")
    assert not project.agents.exists()

    project.save({**PIRATE, "name": " 海盜店長 "}, default="海盜店長 ")
    assert project.read() == a_list(PIRATE)


def test_two_agents_cannot_have_one_name(project):
    with pytest.raises(agent_list.BadList, match="「海盜店長」"):
        project.save(PIRATE, {**TEACHER, "name": "海盜店長 "})
    assert not project.agents.exists()


def test_a_list_can_have_no_default_and_no_agent_becomes_it_in_silence(project):
    for agents in ([TEACHER], [PIRATE, TEACHER], []):
        project.save(*agents, default="")
        assert project.read() == a_list(*agents, default="")
        assert project.status()["list_error"] is None


def test_an_empty_list_cannot_name_a_default(project):
    with pytest.raises(agent_list.BadList, match="海盜店長"):
        project.save(default="海盜店長")
    assert not project.agents.exists()


# --- use


def test_the_screen_reads_the_space_and_the_app_of_the_default_agent(project):
    project.write(a_list(PIRATE, TEACHER, default="出題老師"))
    status = project.status()
    assert (status["space_id"], status["app_id"], status["list_error"]) == ("2", "81", None)


def test_the_chat_the_test_message_and_the_connection_use_the_default_agent(project):
    project.write(a_list(PIRATE, TEACHER, default="出題老師"))

    assert project.chat() == [{"delta": "你好"}, {"done": True}]
    project.chat(test=True)
    assert this_computer().get("/api/connection").json() == {"state": "ok"}
    this_computer().get("/api/sessions")
    assert this_computer().get("/api/oauth_links").status_code == 200

    assert project.asked("run_sse") == [(2, 81, "s1"), (2, 81, "s2")]
    assert project.asked("check_connection") == project.asked("list_sessions") == [(2, 81)]
    assert project.asked("list_connectable") == [(2,)]


def test_an_old_project_with_no_list_uses_the_app_of_env(project):
    assert (project.status()["space_id"], project.status()["app_id"]) == ("1", "74")
    project.chat()
    assert project.asked("run_sse") == [(1, 74, "s1")]
    assert not project.agents.exists()


def test_a_new_project_with_no_list_and_no_app_says_what_to_do(project, monkeypatch):
    monkeypatch.setenv("MITAC_SPACE_ID", "")
    monkeypatch.setenv("MITAC_APP_ID", "")
    [answer] = project.chat()
    assert answer["code"] == "config" and "第 2 步" in answer["error"]
    assert project.platform.calls == []


def test_a_default_agent_with_no_app_cannot_chat(project):
    project.write(a_list({**PIRATE, "app_id": None}, TEACHER))
    [answer] = project.chat()
    assert answer["code"] == "config" and "「海盜店長」還不能聊天" in answer["error"]
    assert (project.status()["space_id"], project.status()["app_id"]) == ("2", "")
    assert project.status()["agent"] == "海盜店長"   # the chat says which agent has no App
    assert this_computer().get("/api/connection").json() == {"state": "setup"}
    assert project.platform.calls == []

    project.write(a_list({**PIRATE, "app_id": None}, TEACHER, default="出題老師"))
    assert project.chat()[-1] == {"done": True}


def test_another_app_of_the_chat_drops_the_open_session(project):
    project.write(a_list(PIRATE, TEACHER))
    project.chat()
    project.write(a_list({**PIRATE, "app_id": 90}, TEACHER))   # as a git pull does, with no restart
    assert project.asked("run_sse") == [(2, 76, "s1")]
    this_computer().post("/api/chat/partner", json={"app_id": 90})   # the chat never changes by itself

    assert this_computer().get("/api/sessions").json()["current"] is None
    project.chat()
    assert project.asked("run_sse") == [(2, 76, "s1"), (2, 90, "s2")]


def test_a_change_that_keeps_the_app_of_the_default_agent_keeps_the_open_session(project):
    project.write(a_list(PIRATE, TEACHER))
    project.chat()
    project.save({**PIRATE, "name": "海盜船長"}, {**TEACHER, "app_id": 90}, default="海盜船長")

    project.chat()
    assert project.asked("run_sse") == [(2, 76, "s1"), (2, 76, "s1")]


def test_a_reopened_session_is_dropped_too(project):
    project.write(a_list(PIRATE))
    this_computer().post("/api/session/open", json={"session_id": "old"})
    assert this_computer().get("/api/sessions").json()["current"] == "old"
    project.write(a_list({**PIRATE, "app_id": 90}))
    this_computer().post("/api/chat/partner", json={"app_id": 90})
    assert this_computer().get("/api/sessions").json()["current"] is None


# --- a broken list


def without(agent, field):
    return {name: value for name, value in agent.items() if name != field}


GOOD_TEXT = json.dumps(a_list(PIRATE, TEACHER), ensure_ascii=False, indent=2)
BROKEN = {
    "a comma is missing": (GOOD_TEXT.replace('"space_id": 2,', '"space_id": 2'), "第 3 行"),
    "a git conflict": (GOOD_TEXT.replace('  "default"', '<<<<<<< HEAD\n  "default"'), "第 3 行"),
    "an empty file": ("", "第 1 行"),
    "a number with too many digits": ('{"space_id": ' + "9" * 5000 + "}", "JSON"),
    "not an object": ([PIRATE], "最外層"),
    "no space_id": (without(a_list(PIRATE), "space_id"), "space_id"),
    "space_id is text": ({**a_list(PIRATE), "space_id": "2"}, "space_id"),
    "space_id is true": ({**a_list(PIRATE), "space_id": True}, "space_id"),
    "no default": (without(a_list(PIRATE), "default"), "default"),
    "no agents": (without(a_list(PIRATE), "agents"), "agents"),
    "agents is an object": ({**a_list(), "agents": {}}, "agents"),
    "an agent is text": (a_list("海盜店長"), "第 1 個"),
    "no name": (a_list(PIRATE, without(TEACHER, "name")), "第 2 個 agent 少了 name"),
    "no purpose": (a_list(without(PIRATE, "purpose")), "purpose"),
    "no app_id": (a_list(without(PIRATE, "app_id")), "app_id"),
    "no app_name": (a_list(without(PIRATE, "app_name")), "app_name"),
    "name is a number": (a_list({**PIRATE, "name": 7}), "name"),
    "app_id is text": (a_list({**PIRATE, "app_id": "76"}), "app_id"),
    "an empty name": (a_list(PIRATE, {**TEACHER, "name": " "}), "名字"),
    "the same name twice": (a_list(PIRATE, {**TEACHER, "name": " 海盜店長"}), "重複"),
    "default is not in the list": (a_list(PIRATE, default="出題老師"), "出題老師"),
    "agent_id is text": (a_list({**PIRATE, "agent_id": "104"}), "agent_id"),
    "agent_name is a number": (a_list({**PIRATE, "agent_name": 7}), "agent_name"),
    "other_names is text": (a_list({**PIRATE, "other_names": "海盜"}), "other_names"),
}


@pytest.mark.parametrize("content, reason", BROKEN.values(), ids=BROKEN.keys())
def test_a_broken_list_is_not_used_at_all(project, content, reason):
    project.write(content)

    [answer] = project.chat()
    assert answer["code"] == "config"
    assert "agent 名單（agents.json）壞了" in answer["error"] and reason in answer["error"]
    status = project.status()
    assert (status["space_id"], status["app_id"], status["list_error"]) == ("", "", answer["error"])
    assert this_computer().get("/api/connection").json() == {"state": "setup"}
    assert project.platform.calls == []   # also not the App of .env


def test_a_list_that_is_not_utf8_is_broken(project):
    project.agents.write_bytes(GOOD_TEXT.encode("big5"))
    assert "UTF-8" in project.chat()[0]["error"]


def test_a_good_list_with_a_bom_or_more_fields_is_not_broken(project):
    project.agents.write_text(GOOD_TEXT, encoding="utf-8-sig")
    assert project.status()["list_error"] is None
    project.write(a_list({**PIRATE, "color": "red"}, version=3))
    assert project.status()["list_error"] is None


def test_the_stage_and_the_login_work_with_a_broken_list(project, monkeypatch):
    project.write("{")
    monkeypatch.setattr(server, "make_client", lambda base: type("Client", (), {"login": lambda *_: "7", "token": "t"})())
    body = {"base_url": "http://platform.test", "email": "student@example.com", "password": "x"}
    assert this_computer().post("/api/login", json=body).status_code == 200
    assert project.status()["logged_in"] is True
    assert this_computer().get("/stage/index.html").status_code == 200


def test_a_save_does_not_write_over_a_broken_list(project):
    project.write("{ 壞掉的內容")
    with pytest.raises(agent_list.BadList, match="第 1 行"):
        project.save(PIRATE)
    assert project.agents.read_text(encoding="utf-8") == "{ 壞掉的內容"


# --- a list with no agent, or with no default (docs/design/make-agent.md, section 11.1)


NOBODY = pytest.mark.parametrize("agents", [[], [PIRATE, TEACHER]], ids=["an empty list", "no default"])


def test_with_no_agent_to_chat_with_everything_opens_and_says_what_to_do(project):
    project.write(a_list(default=""))

    status = project.status()
    assert (status["space_id"], status["app_id"], status["agent"]) == ("2", "", "")
    assert (status["no_agent"], status["list_error"]) == (True, None)
    assert this_computer().get("/api/connection").json() == {"state": "no_agent"}
    for answer in (project.chat()[0], project.chat(test=True)[0]):
        assert answer == {"error": "還沒有 agent。請打開「連線設定」完成第 2 步。", "code": "config"}
    listed = this_computer().get("/api/sessions")
    assert (listed.status_code, listed.json()["code"]) == (400, "no_agent")
    assert this_computer().get("/").status_code == this_computer().get("/stage/index.html").status_code == 200
    assert project.platform.calls == []   # also not the App of .env


@NOBODY
def test_the_authorization_needs_only_the_space(project, agents):
    project.write(a_list(*agents, default=""))
    assert this_computer().get("/api/oauth_links").status_code == 200
    assert project.asked("list_connectable") == [(2,)]


@NOBODY
def test_a_page_that_names_no_agent_gets_a_reason(project, agents):
    project.write(a_list(*agents, default=""))
    answer = this_computer().post("/api/agent/ask", json={"question": "推薦一個點心"})
    assert (answer.status_code, answer.json()["code"]) == (400, "no_name")
    assert project.platform.calls == []


@NOBODY
def test_the_cleanup_after_a_login_works(project, agents):
    project.write(a_list(*agents, default=""))
    assert server.apps_of_project() == [(2, agent["app_id"]) for agent in agents]


def test_a_new_project_has_no_agent_and_an_old_one_has(project, monkeypatch):
    assert project.status()["no_agent"] is False
    monkeypatch.setenv("MITAC_SPACE_ID", "")
    monkeypatch.setenv("MITAC_APP_ID", "")
    assert project.status()["no_agent"] is True
    assert this_computer().get("/api/connection").json() == {"state": "no_agent"}
    assert this_computer().get("/api/oauth_links").status_code == 400
    assert project.platform.calls == []


MADE = {"name": "點心師傅", "purpose": "推薦點心", "app_id": 90, "app_name": "snack_k3f9a2c7", "agent_id": 104,
        "agent_name": "snack_k3f9a2c7", "other_names": ["點心"]}
RECORD = {
    "version": 1, "space_id": 2, "agent_id": 104, "platform_name": "snack_k3f9a2c7", "app_id": 90,
    "sent": {"name": "點心師傅", "purpose": "推薦點心", "tools": "我的工具", "personality": "你會做點心"},
    "platform": {"description": "點心師傅：推薦點心", "instruction": "你會做點心"},
    "mcp_id": None, "tool_names": [], "made_mcp_entry": False, "tools_waiting": True,
}


# --- one change of the list by the program


def test_an_update_changes_only_its_own_entry_and_keeps_the_rest(project):
    project.write(a_list(PIRATE, version=3))
    new = agent_list.update(project.agents, lambda old: {**old, "agents": [*old["agents"], MADE]})
    assert new == project.read() == a_list(PIRATE, MADE, version=3)


def test_the_first_update_gets_no_list_and_a_wrong_one_writes_nothing(project):
    seen = []

    def change(old):
        seen.append(old)
        return {"space_id": 2, "default": "點心師傅", "agents": []}
    with pytest.raises(agent_list.BadList):
        agent_list.update(project.agents, change)
    assert seen == [None] and not project.agents.exists()


def test_updates_at_the_same_time_all_stay(project):
    project.write(a_list(default=""))

    def add(number):
        agent_list.update(project.agents, lambda old: {
            **old, "agents": [*old["agents"], {**PIRATE, "name": f"海盜 {number}"}]})
    threads = [threading.Thread(target=add, args=(number,)) for number in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert len(project.read()["agents"]) == 8


# --- a read and a save at the same time (on Windows, an open file cannot be replaced)


def test_a_read_during_a_save_sees_a_good_list_and_the_save_works(project):
    project.save(PIRATE)
    problems, stop = [], threading.Event()

    def read():
        while not stop.is_set():
            try:
                agent_list.load(project.agents)
            except agent_list.BadList as error:
                problems.append(str(error))

    readers = [threading.Thread(target=read) for _ in range(4)]
    for reader in readers:
        reader.start()
    try:
        for _ in range(60):
            project.save(PIRATE, TEACHER)
    finally:
        stop.set()
        for reader in readers:
            reader.join()
    assert problems == []


def test_a_save_waits_a_moment_for_another_program_that_reads_the_file(project):
    project.save(PIRATE)
    file = project.agents.open("rb")
    threading.Timer(0.1, file.close).start()
    project.save(TEACHER, default="出題老師")
    assert project.read()["default"] == "出題老師"


@pytest.fixture
def locked(project, monkeypatch):
    """Another program locks agents.json for the next locked.reads reads."""
    class Locked:
        reads = 0
    read_bytes = Path.read_bytes

    def read(path):
        if path == project.agents and Locked.reads > 0:
            Locked.reads -= 1
            raise PermissionError(13, "Permission denied")
        return read_bytes(path)
    monkeypatch.setattr(Path, "read_bytes", read)
    return Locked


def test_a_read_waits_a_moment_for_another_program_that_locks_the_file(project, locked):
    project.save(PIRATE)
    locked.reads = 2
    assert project.status()["list_error"] is None


def test_a_file_that_cannot_be_read_still_says_so(project, locked):
    project.save(PIRATE)
    locked.reads = 1000
    started = time.monotonic()
    assert "讀不到檔案（Permission denied）" in project.status()["list_error"]
    assert time.monotonic() - started < 1


# --- mock mode


def test_the_mock_keeps_the_sessions_of_each_app_apart_and_each_app_has_its_own_reply(monkeypatch):
    from shell import mock
    monkeypatch.setattr(mock, "STEP_SECONDS", 0)
    monkeypatch.setattr(mock, "add_note", lambda text: None)
    client = mock.MockClient("http://mock.local")
    first, second = [app["id"] for app in client.list_apps(1)]
    replies = []
    for app_id in (first, second):
        session = client.create_session(1, app_id, "對話")
        replies.append("".join(item.get("delta", "") for item in client.run_sse(1, app_id, session, "你好")))
        assert [item["id"] for item in client.list_sessions(1, app_id)] == [session]
        assert client.session_history(1, app_id, session)[-1] == {"role": "agent", "text": replies[-1]}
    assert replies[0] and replies[1] and replies[0] != replies[1]
    client.delete_session(1, first, session)   # the Session of the second App
    assert client.session_history(1, first, session) == []
    assert [item["id"] for item in client.list_sessions(1, second)] == [session]
