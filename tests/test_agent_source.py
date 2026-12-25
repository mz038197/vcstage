"""The agent 來源 of a project: Agent Builder or PEAS (docs/adr/0014). Only the HTTP entries of VCStage are used, and the
files that go into git. The chat outside the 模擬模式 is in test_peas_chat.py."""

import json

import pytest
from clients import another_computer, this_computer
from test_agent_list import PIRATE, TEACHER, a_list, project  # noqa: F401  (project is a fixture)

from shell import agent_files, mock, server

CAPTAIN = agent_files.Settings("船長", "開船", "你是一位船長。")
COOK = agent_files.Settings("廚師", "做菜", "你是一位廚師。")


class Classroom:
    """A project in 模擬模式. The student is logged in to the fake Agent Builder."""

    def __init__(self, root):
        self.root, self.file = root, root / "agent-source.json"

    def choose(self, source):
        """The student read the question about the agents that stay (test_peas_agents.py)."""
        return this_computer().post("/api/agent-source", json={"source": source, "confirmed": True})

    def status(self):
        return this_computer().get("/api/status").json()

    def source(self):
        return self.status()["source"]["id"]

    def people(self):
        return this_computer().get("/api/chat/partner").json()

    def talk_to(self, name):
        agent = next(one for one in self.people()["agents"] if one["name"] == name)
        return this_computer().post("/api/chat/partner", json={"app_id": agent["app_id"], "name": name})

    def say(self, text, **more):
        body = this_computer().post("/api/chat", json={"message": text, **more}).text
        return [json.loads(line[len("data: "):]) for line in body.splitlines() if line.startswith("data: ")]

    def sessions(self):
        return [one["name"] for one in this_computer().get("/api/sessions").json()["sessions"]]

    def write_agent(self, file, settings):
        agent_files.settings_path(self.root, file).parent.mkdir(exist_ok=True)
        agent_files.settings_path(self.root, file).write_text(agent_files.as_text(settings), encoding="utf-8")


@pytest.fixture
def real(project, monkeypatch):  # noqa: F811
    """The same project, not in 模擬模式."""
    monkeypatch.setattr(server.STATE, "peas", None)
    return Classroom(project.agents.parent)


@pytest.fixture
def classroom(real, project, monkeypatch):  # noqa: F811
    monkeypatch.setattr(server, "MOCK", True)
    monkeypatch.setattr(mock, "STEP_SECONDS", 0)
    monkeypatch.setattr(mock, "add_note", lambda text: None)
    client = mock.MockClient("http://mock.local", mock.MockAgents())
    client.login("student@example.com", "x")
    monkeypatch.setattr(server.STATE, "client", client)
    project.write(a_list({**PIRATE, "app_id": 11}, {**TEACHER, "app_id": 21}))   # Apps of the fake platform
    return real


def words(events):
    return "".join(event.get("delta", "") for event in events)


# --- the choice


def test_a_project_without_a_choice_uses_agent_builder(classroom):
    status = classroom.status()
    assert (status["source"]["id"], status["source"]["problem"]) == ("agent_builder", None)
    assert {"login", "space", "agent_list", "tool_links"} <= set(status["source"]["features"])
    assert (status["logged_in"], status["agent"], status["app_id"]) == (True, "海盜店長", "11")
    assert not classroom.file.exists()


def test_the_choice_is_in_a_file_for_git_and_the_agent_list_stays(classroom):
    before = server.AGENTS_FILE.read_bytes()
    assert classroom.choose("peas").status_code == 200
    assert json.loads(classroom.file.read_text(encoding="utf-8")) == {"source": "peas"}
    assert classroom.source() == "peas"
    assert classroom.choose("agent_builder").status_code == 200
    assert classroom.source() == "agent_builder"
    assert server.AGENTS_FILE.read_bytes() == before


def test_a_choice_from_git_counts_at_once_and_each_tab_hears_it(classroom):
    before = server.check_project_files()
    classroom.file.write_text('{"source": "peas"}', encoding="utf-8")
    assert classroom.source() == "peas"
    assert server.check_project_files() > before


@pytest.mark.parametrize("text", ["{", "[]", '{"source": "x"}', '<<<<<<< HEAD\n{"source": "peas"}\n', '{"source": ["peas"]}'])
def test_a_broken_file_says_so_and_the_student_can_choose_again(classroom, text):
    classroom.file.write_text(text, encoding="utf-8")
    source = classroom.status()["source"]
    assert source["id"] == "agent_builder" and "agent-source.json" in source["problem"]
    assert classroom.choose("peas").status_code == 200
    assert (classroom.source(), classroom.status()["source"]["problem"]) == ("peas", None)


def test_an_unknown_source_changes_nothing(classroom):
    answer = classroom.choose("other")
    assert (answer.status_code, answer.json()["code"]) == (409, "no_such_source")
    assert not classroom.file.exists()


# --- PEAS in 模擬模式


def test_peas_shows_nothing_of_agent_builder(classroom):
    classroom.write_agent("captain", CAPTAIN)
    classroom.choose("peas")
    status = classroom.status()
    assert not {"login", "space", "tool_links"} & set(status["source"]["features"])
    assert (status["logged_in"], status["email"], status["base_url"], status["space_id"]) == (False, "", "", "")
    listed = this_computer().get("/api/project-agents").json()
    assert [row["name"] for row in listed["agents"]] == ["船長"]   # none of agents.json
    assert (listed["request"], listed["needed"]) == (None, None)


def test_the_student_chats_with_a_peas_agent_and_sees_its_tool(classroom, monkeypatch):
    monkeypatch.setattr(server.STATE, "client", None)   # no login
    classroom.write_agent("captain", CAPTAIN)
    classroom.choose("peas")
    assert (classroom.status()["agent"], classroom.status()["app_id"]) == ("船長", "captain")
    assert this_computer().get("/api/connection").json() == {"state": "ok"}
    events = classroom.say("你好", app_id="captain")
    assert {"activity": "tool", "tool": "list_my_tools", "text": "正在看我的工具"} in events
    assert "船長" in words(events) and events[-1] == {"done": True}
    assert classroom.sessions() == ["你好"]


def test_a_project_with_no_agent_has_one_to_try(classroom):
    classroom.choose("peas")
    [one] = classroom.people()["agents"]
    assert one["name"] in words(classroom.say("你好"))
    classroom.write_agent("captain", CAPTAIN)   # its own agent takes over
    assert [agent["name"] for agent in classroom.people()["agents"]] == ["船長"]
    assert "船長" in words(classroom.say("你好"))


def test_the_connection_test_of_step_4_leaves_no_session(classroom):
    classroom.write_agent("captain", CAPTAIN)
    classroom.choose("peas")
    assert "船長" in words(classroom.say("你好", test=True))
    assert classroom.sessions() == []


def test_each_peas_agent_has_its_own_chats(classroom):
    classroom.write_agent("captain", CAPTAIN)
    classroom.write_agent("cook", COOK)
    classroom.choose("peas")
    classroom.say("開船")
    assert classroom.talk_to("廚師").json()["partner"]["name"] == "廚師"
    assert classroom.sessions() == []
    assert "廚師" in words(classroom.say("做菜"))
    classroom.talk_to("船長")
    assert classroom.sessions() == ["開船"]


def test_a_message_for_the_agent_of_an_old_screen_is_refused(classroom):
    classroom.write_agent("captain", CAPTAIN)
    classroom.choose("peas")
    assert classroom.say("你好", app_id=11)[-1]["code"] == "partner_changed"
    assert classroom.say("你好", app_id="captain")[-1] == {"done": True}


def test_a_new_agent_does_not_take_over_the_chat(classroom):
    classroom.write_agent("captain", CAPTAIN)
    classroom.choose("peas")
    classroom.say("你好")
    classroom.write_agent("agent_first", COOK)
    assert classroom.people()["partner"]["name"] == "船長"


def test_an_agent_that_is_gone_or_broken_is_not_replaced_in_silence(classroom):
    classroom.write_agent("captain", CAPTAIN)
    classroom.write_agent("cook", COOK)
    classroom.choose("peas")
    classroom.talk_to("廚師")
    path = agent_files.settings_path(classroom.root, "cook")
    path.write_text("---\n名字：廚師\n", encoding="utf-8")
    [event] = classroom.say("你好")
    assert "cook.md" in event["error"] and event["code"] == "config"
    assert next(one for one in classroom.people()["agents"] if one["app_id"] == "cook")["why"]
    assert this_computer().post("/api/chat/partner", json={"app_id": "cook"}).status_code == 409
    path.unlink()
    assert classroom.status()["partner"] == "gone"
    [event] = classroom.say("你好")
    assert "廚師" in event["error"] and event["code"] == "partner_gone"
    assert this_computer().post("/api/chat/partner", json={"app_id": "cook"}).status_code == 404
    assert classroom.talk_to("船長").status_code == 200
    assert classroom.say("你好")[-1] == {"done": True}


def test_an_old_session_opens_and_goes_away(classroom):
    classroom.choose("peas")
    classroom.say("第一句")
    this_computer().post("/api/session/new")
    classroom.say("第二句")
    ids = {one["name"]: one["id"] for one in this_computer().get("/api/sessions").json()["sessions"]}
    messages = this_computer().post("/api/session/open", json={"session_id": ids["第一句"]}).json()["messages"]
    assert messages[0] == {"role": "user", "text": "第一句"} and messages[1]["role"] == "agent"
    this_computer().post("/api/session/delete", json={"session_id": ids["第一句"]})
    assert classroom.sessions() == ["第二句"]


# --- there and back


def test_after_a_change_back_the_agents_the_partner_and_the_chats_are_there(classroom):
    classroom.write_agent("captain", CAPTAIN)
    classroom.write_agent("cook", COOK)
    classroom.talk_to("出題老師")
    classroom.say("平台的對話")
    before = classroom.people()
    classroom.choose("peas")
    assert classroom.sessions() == []
    classroom.talk_to("廚師")
    classroom.say("這裡的對話")

    classroom.choose("agent_builder")
    assert classroom.status()["logged_in"] and classroom.status()["agent"] == "出題老師"
    assert classroom.sessions() == ["平台的對話"]
    assert classroom.people() == before
    classroom.choose("peas")
    assert classroom.people()["partner"]["name"] == "廚師"
    assert classroom.sessions() == ["這裡的對話"]


@pytest.mark.parametrize("busy", [("reply", ("r1", object())), ("messages", 1)], ids=["a reply", "a new message"])
def test_nobody_changes_the_source_during_a_reply(classroom, monkeypatch, busy):
    with monkeypatch.context() as during:
        during.setattr(server.STATE, *busy)
        answer = classroom.choose("peas")
        assert (answer.status_code, answer.json()["code"]) == (409, "chat_running")
        assert classroom.source() == "agent_builder"
    assert classroom.choose("peas").status_code == 200


def test_nobody_changes_the_source_during_a_question_of_a_page_or_a_test(classroom):
    with server.ANSWERING.hold(2, 11):
        assert classroom.choose("peas").json()["code"] == "chat_running"
    assert classroom.choose("peas").status_code == 200


def test_a_page_does_not_ask_the_other_source_in_silence(classroom):
    ask = {"question": "推薦", "agent": "海盜店長"}
    classroom.choose("peas")
    answer = this_computer().post("/api/agent/ask", json=ask)
    assert (answer.status_code, answer.json()["code"]) == (404, "agent_not_found")   # it has no Agent 設定 here
    classroom.choose("agent_builder")
    assert this_computer().post("/api/agent/ask", json=ask).status_code == 200


# --- who, and where


def test_only_this_computer_changes_the_source_and_chats(classroom):
    refused = another_computer().post("/api/agent-source", json={"source": "peas"})
    assert (refused.status_code, refused.json()["code"]) == (403, "not_this_computer")
    assert classroom.source() == "agent_builder"
    assert classroom.choose("peas").status_code == 200
    for path, body in (("/api/chat", {"message": "你好"}), ("/api/agent-source", {"source": "agent_builder"})):
        assert another_computer().post(path, json=body).status_code == 403
    assert another_computer().get("/api/status").status_code == 403
    assert classroom.source() == "peas" and classroom.say("你好")[-1] == {"done": True}


def test_a_closed_source_cannot_be_chosen(real, monkeypatch):
    monkeypatch.setattr(server, "PEAS_CLOSED", "這個版本還不能用 PEAS。")
    answer = real.choose("peas")
    assert (answer.status_code, answer.json()["code"]) == (409, "source_closed")
    assert not real.file.exists()
    source = real.status()["source"]
    assert answer.json()["error"] == source["closed"]["peas"] and "agent_builder" not in source["closed"]


def test_a_peas_project_from_git_can_go_back_to_agent_builder(real):
    real.file.write_text('{"source": "peas"}', encoding="utf-8")
    status = real.status()
    assert (status["source"]["id"], status["app_id"]) == ("peas", "") and status["list_error"]
    assert this_computer().get("/api/connection").json() == {"state": "setup"}
    [event] = real.say("你好")
    assert event["error"] == status["list_error"] and server.STATE.client.calls == []
    assert real.choose("agent_builder").status_code == 200
    assert real.say("你好")[-1] == {"done": True}


def test_the_mock_mode_keeps_the_choice_out_of_the_project(tmp_path):
    (tmp_path / "agent-source.json").write_text('{"source": "peas"}', encoding="utf-8")
    copy = mock.copy_agents(tmp_path)
    assert (copy / "agent-source.json").read_bytes() == (tmp_path / "agent-source.json").read_bytes()
