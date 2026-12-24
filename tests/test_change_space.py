"""選 Space and 換 Space in step 2 (docs/design/make-agent.md, sections 2.6, 3.1 and 11.2)."""

import json

import pytest
from clients import another_computer, this_computer
from window_project import FIELDS, folder, listed, platform, project, row  # noqa: F401  (fixtures)

from shell import agent_files, server

NAME = FIELDS["name"]
OTHER = {"name": "出題老師", "purpose": "出選擇題", "app_id": 81, "app_name": "quiz_teacher", "agent_id": 88,
         "agent_name": "quiz_teacher", "other_names": ["小考"], "color": "red"}
SEE_AND_MAKE = [{"text": "看內容並建立", "do": "send"}]


def choose(space_id, **answer):
    return this_computer().post("/api/project-agents/space", json={"space_id": space_id, **answer})


def move(space_id):
    answer = choose(space_id, confirmed=True)
    assert answer.status_code == 200, answer.text


def write_list(project, *agents, default="", space_id=2):  # noqa: F811
    (project.root / "agents.json").write_text(json.dumps(
        {"space_id": space_id, "default": default, "agents": agents}), encoding="utf-8")


def entry(project, name=NAME):  # noqa: F811
    return next(one for one in project.names()["agents"] if one["name"] == name)


def numbers(project, name=NAME):  # noqa: F811
    return entry(project, name)["agent_id"], entry(project, name)["app_id"]


def send(project, file):  # noqa: F811
    return project.answer(project.plan("send", file), "send")


def ask_page(name):
    return this_computer().post("/api/agent/ask", json={"question": "推薦", "agent": name})


# --- 選 Space


def test_without_agents_a_choice_is_saved_at_once(project, platform):  # noqa: F811
    assert choose(2).json() == {"ok": True}
    assert project.names() == {"space_id": 2, "default": "", "agents": []}
    assert choose(3).status_code == 200
    assert project.names()["space_id"] == 3
    assert platform.sent == []


def test_the_authorization_needs_a_space_and_no_agent(project):  # noqa: F811
    assert this_computer().get("/api/oauth_links").status_code == 400
    choose(2)
    assert this_computer().get("/api/oauth_links").status_code == 200


def test_the_same_space_again_changes_nothing(project):  # noqa: F811
    write_list(project, OTHER, default="出題老師")
    files = project.files()
    assert choose(2).status_code == 200
    assert project.files() == files


# --- 換 Space, with agents


def test_the_student_reads_first_what_will_happen(project):  # noqa: F811
    write_list(project, OTHER, default="出題老師")
    files = project.files()
    answer = choose(3)
    assert (answer.status_code, answer.json()["code"]) == (409, "agents_move")
    assert project.files() == files


def test_after_it_the_names_stay_and_the_numbers_are_gone(project, platform):  # noqa: F811
    write_list(project, OTHER, default="出題老師")
    file = project.make(space_id=None)["file"]
    agents, apps, sent = dict(platform.agents), dict(platform.apps), list(platform.sent)

    move(3)

    assert (project.names()["space_id"], project.names()["default"]) == (3, "出題老師")
    assert entry(project, "出題老師") == {**OTHER, "app_id": None, "agent_id": None}
    assert numbers(project) == (None, None) and entry(project)["purpose"] == FIELDS["purpose"]
    assert (platform.agents, platform.apps, platform.sent) == (agents, apps, sent)
    mine, connected = row(), row("出題老師")
    assert (mine["file"], mine["state"], mine["buttons"], mine["can_chat"]) == (file, "other_space", SEE_AND_MAKE, False)
    assert mine["text"] == "它在別的 Space。建立後，這個 Space 會多一個新的。"
    assert (connected["state"], [one["text"] for one in connected["buttons"]]) == \
        ("not_chosen", ["從 Space 選一個", "建立 agent"])


def test_an_agent_of_another_space_gets_its_own_one_here_and_both_stay_after_each_change(project, platform):  # noqa: F811
    first = project.make()
    before = row()["state"]
    move(3)
    window = project.plan("send", first["file"])
    assert (window["window"], window["kind"], window["fields"]["name"]) == ("review", "make", NAME)
    second = send(project, first["file"])
    assert second["ok"] and second["file"] == first["file"] and second["agent_id"] != first["agent_id"]
    assert numbers(project) == (second["agent_id"], second["app_id"])

    for space_id, made in ((2, first), (3, second), (2, first)):
        move(space_id)
        assert numbers(project) == (made["agent_id"], made["app_id"])
        record = agent_files.read_record(project.root, first["file"])
        assert (record["space_id"], record["agent_id"]) == (space_id, made["agent_id"])
        assert (row()["state"], row()["can_chat"]) == (before, True)
    assert len(platform.agents) == 2 and len(project.names()["agents"]) == 1


def test_the_way_back_works_also_without_a_new_agent_and_for_another_member(project, platform):  # noqa: F811
    made = project.make()
    (project.root / ".vcstage" / "made-agents.json").unlink()   # the project of a member, after a git pull
    move(3)
    assert row()["state"] == "other_space"
    move(2)
    assert numbers(project) == (made["agent_id"], made["app_id"])
    assert len(platform.agents) == 1


def test_a_new_name_in_another_space_keeps_the_place_of_the_agent_in_the_list(project):  # noqa: F811
    file = project.make()["file"]
    move(3)
    path = project.root / "agents" / f"{file}.md"
    path.write_text(path.read_text(encoding="utf-8").replace(NAME, "海盜船長"), encoding="utf-8")
    made = send(project, file)
    [one] = project.names()["agents"]
    assert (one["name"], one["agent_id"], one["other_names"]) == ("海盜船長", made["agent_id"], [NAME])
    assert project.names()["default"] == "海盜船長"


def test_half_done_work_waits_in_its_space(project, platform):  # noqa: F811
    platform.failures["POST", "/apps"] = (500, {})
    choose(2)
    file = project.make(space_id=None)["file"]
    platform.failures.clear()
    move(3)
    assert row()["state"] == "not_sent"
    here = send(project, file)
    assert here["ok"], here

    move(2)
    assert row()["state"] == "half"
    there = project.resume(file)
    assert there["ok"] and there["agent_id"] != here["agent_id"]
    assert len(platform.agents) == 2
    move(3)
    assert numbers(project) == (here["agent_id"], here["app_id"])


def test_a_page_that_needs_it_opens_the_same_window(project):  # noqa: F811
    file = project.make()["file"]
    move(3)
    assert ask_page(NAME).json()["code"] == "agent_no_app"
    [button] = listed()["needed"]["buttons"]
    assert (button["text"], button["do"], button["file"]) == ("看內容並建立", "send", file)
    assert project.plan("send", file)["window"] == "review"


# --- not now


def test_not_during_a_page_question_or_a_reply_of_the_chat(project, platform):  # noqa: F811
    project.make()
    files, answers = project.files(), []
    platform.on_question = lambda: answers.append(choose(3, confirmed=True))
    assert ask_page(NAME).status_code == 200
    this_computer().post("/api/chat", json={"message": "你好"})
    platform.on_question = lambda: None
    assert [(answer.status_code, answer.json()["code"]) for answer in answers] == [(409, "chat_running")] * 2
    assert answers[0].json()["error"] == "它正在回答。請等一下再換。"
    files.pop(".vcstage/chat.json", None)
    assert {name: data for name, data in project.files().items() if name != ".vcstage/chat.json"} == files
    move(3)


def test_not_during_the_work_with_an_agent(project, platform):  # noqa: F811
    choose(2)
    answers = []

    def refuse(method, path, _body):
        if (method, path.rsplit("/", 1)[1]) == ("POST", "agents"):
            answers.append(choose(3, confirmed=True).json()["code"])
    platform.refuse = refuse
    assert project.make(space_id=None)["ok"]
    assert answers == ["busy"] and project.names()["space_id"] == 2


def test_it_needs_a_login_and_this_computer(project, monkeypatch):  # noqa: F811
    for path in ("space", "rebuild"):
        assert another_computer().post(f"/api/project-agents/{path}", json={"space_id": 2}).status_code == 403
    monkeypatch.setattr(server.STATE, "client", None)
    assert choose(2).status_code == 401
    assert not (project.root / "agents.json").exists()


@pytest.mark.parametrize("method, path", [("GET", "/api/apps?space_id=2"), ("GET", "/api/agents"), ("POST", "/api/agents"),
                                          ("GET", "/api/agents/check")])
def test_the_entries_of_the_ticks_are_gone(project, method, path):  # noqa: F811
    assert this_computer().request(method, path).status_code == 404
