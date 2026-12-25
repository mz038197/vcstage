"""The projects from before the Agent 設定: only .env, or only an old agents.json (docs/design/make-agent.md, section 11.1)."""

import json

import pytest
from clients import this_computer
from dotenv import dotenv_values
from test_update_vcstage import built, world, write  # noqa: F401  (built and world are fixtures)
from window_project import FIELDS, folder, listed, platform, project, row  # noqa: F401  (fixtures)

from shell import server

OLD = {"name": "quiz_teacher", "purpose": "出選擇題", "app_id": 81, "app_name": "quiz_teacher_app", "agent_id": 61,
       "agent_name": "quiz_teacher"}
LOST = (500, {"detail": "down"})


@pytest.fixture
def old(project, platform, monkeypatch):  # noqa: F811
    """Only .env has the Space and the App. The Space also has the agent 88, which nobody uses."""
    (project.root / ".env").write_text("MITAC_SPACE_ID=2\nMITAC_APP_ID=81\n", encoding="utf-8")
    monkeypatch.setenv("MITAC_SPACE_ID", "2")
    monkeypatch.setenv("MITAC_APP_ID", "81")
    monkeypatch.setattr(server, "STAGE", project.root / "stage")
    for number, app_id, name in ((61, 81, "quiz_teacher"), (88, 1088, "story_teller")):
        platform.agents[number] = {"id": number, "name": name, "type": "llm", "description": "出選擇題"}
        platform.apps[app_id] = {"id": app_id, "name": f"{name}_app", "parent_agent_id": number}
    return project


def choose_space(space_id=2, **answer):
    return this_computer().post("/api/project-agents/space", json={"space_id": space_id, **answer})


def talk(**more):
    return this_computer().post("/api/chat/partner", json={"in_space": True, "agent_id": 88, "app_id": 1088, **more})


def ask(name=None):
    return this_computer().post("/api/agent/ask", json={"question": "推薦", **({"agent": name} if name else {})})


def chat():
    return "配司康" in this_computer().post("/api/chat", json={"message": "你好"}).text


def app_of_page(name=None):
    return server.agent_for_question(server.read_agents(), name)[2]


def app_of_chat():
    return this_computer().get("/api/status").json()["app_id"]


# Each way to the first 名單: (action, its answer). without_old: the student pressed 繼續.
def make(project, **asked):  # noqa: F811
    plan = project.plan("create", **asked)
    return project.answer(plan, "make", fields=FIELDS, space_id=plan["space_id"] or 2) if plan["ok"] else plan


def connect(project, **asked):  # noqa: F811
    plan = project.plan("connect", name="說故事的人", want="choose", **asked)
    return project.answer(plan, "use", agent_id=88) if plan["ok"] else plan


WAYS = pytest.mark.parametrize("act", [make, connect, lambda _project, **more: choose_space(**more).json(),
                                       lambda _project, **more: talk(**more).json()],
                               ids=["建立", "接上", "選 Space", "和 Space 裡其他的聊"])


def test_only_env_works_as_before_and_nothing_is_written(old):
    files = old.files()
    assert chat() and ask().status_code == 200 and app_of_chat() == "81"
    assert listed(check=True)["error"] is None
    assert old.files() == files


@WAYS
def test_the_first_list_has_the_old_agent_and_it_answers_the_same_pages(old, act):
    before = app_of_page()
    assert act(old)["ok"]
    assert old.names()["agents"][0] == OLD and old.names()["default"] == "quiz_teacher"
    assert app_of_page() == before == app_of_page("quiz_teacher") == 81
    assert ask().json()["agent"] == "quiz_teacher"
    saved = dotenv_values(old.root / ".env")
    assert (saved["MITAC_SPACE_ID"], saved["MITAC_APP_ID"]) == ("", "")


def test_the_chat_stays_with_the_old_agent(old):
    chat()
    session = server.STATE.chat_session
    make(old)
    assert app_of_chat() == "81" and chat() and server.STATE.chat_session == session


def test_the_chat_with_an_agent_of_the_space_starts_at_once(old):
    assert next(one for one in listed(check=True)["agents"] if one["agent_id"] == 88)["can_chat"]
    assert talk().status_code == 200
    assert app_of_chat() == "1088" and app_of_page() == 81


@WAYS
@pytest.mark.parametrize("call", [("GET", "/spaces/2/apps"), ("GET", "/parent_agent")])
def test_no_answer_of_the_platform_changes_nothing(old, platform, act, call):  # noqa: F811
    platform.failures[call] = LOST
    files = old.files()
    result = act(old)
    # The chat asks for the agent 88 first, so there the platform itself can be the reason.
    assert result.get("code") == "old_project" or act is WAYS.args[1][3] and "error" in result
    assert old.files() == files and platform.sent == [] and app_of_page() == 81


@WAYS
@pytest.mark.parametrize("status", [403, 404])
def test_an_old_agent_that_does_not_work_any_more_is_a_question(old, platform, act, status):  # noqa: F811
    del platform.apps[81]
    platform.failures["GET", "/apps/81"] = (status, {})
    files = old.files()
    assert act(old)["code"] == "old_agent_gone"
    assert old.files() == files and platform.sent == []

    assert act(old, without_old=True)["ok"]
    assert "quiz_teacher" not in [one["name"] for one in old.names()["agents"]]
    assert server.old_project() is None


def test_the_question_has_the_text_of_the_design(old, platform):  # noqa: F811
    del platform.apps[81]
    assert old.plan("create")["message"] == "這個專案原來的 agent 不能用了。要不帶它繼續嗎？"


def test_another_space_keeps_the_name_of_the_old_agent(old):
    files = old.files()
    assert choose_space(3).json()["code"] == "agents_move"
    assert old.files() == files
    assert choose_space(3, confirmed=True).status_code == 200
    assert old.names() == {"space_id": 3, "default": "quiz_teacher", "agents": [{**OLD, "app_id": None, "agent_id": None}]}
    assert row("quiz_teacher")["state"] == "not_chosen"


def test_an_agent_that_another_project_made_has_its_chinese_name(old, platform):  # noqa: F811
    platform.agents[61].update(name="shop_k3f9a2c7", description="點心師傅：推薦點心")
    choose_space()
    [entry] = old.names()["agents"]
    assert (entry["name"], entry["purpose"], entry["agent_name"]) == ("點心師傅", "推薦點心", "shop_k3f9a2c7")
    assert old.names()["default"] == "點心師傅"


def test_a_project_with_only_a_space_can_connect_and_chat(old, monkeypatch):
    monkeypatch.setenv("MITAC_APP_ID", "")
    assert connect(old)["ok"]
    assert [one["agent_id"] for one in old.names()["agents"]] == [88]
    (old.root / "agents.json").unlink()
    monkeypatch.setenv("MITAC_SPACE_ID", "2")
    assert talk().status_code == 200 and old.names() == {"space_id": 2, "default": "", "agents": []}


# --- after 更新 VCStage: the agent 來源 is new (docs/adr/0014)


def test_an_update_leaves_the_work_of_the_student_and_chooses_no_source(world):  # noqa: F811
    mine = {"agents.json": '{"space_id": 2}\n', "agents/pirate.md": "我的 agent\n", "agents/pirate.record.json": "{}\n",
            "stage/index.html": "我的網頁\n", "stage/pages.json": "[]\n", "stage/db/app.db": "我的資料\n"}
    write(world.project, mine)
    world.publish({"shell/agent_source.py": "new\n", "shell/peas/packages.txt": "new\n"}, "3")
    world.ok("start")
    world.ok("finish")
    assert world.text("shell/agent_source.py") == "new\n"
    assert {path: world.text(path) for path in mine} == mine
    assert not [path for path in world.files() if path == "agent-source.json" or path.endswith(".peas.json")]


@pytest.mark.parametrize("has_list", [False, True], ids=["only .env", "an old agents.json"])
def test_an_old_project_stays_with_agent_builder_and_nothing_of_it_changes(old, has_list):
    write(old.root, {"stage/index.html": '<script>agent.ask("推薦")</script>\n', "stage/pages.json": "[]\n",
                     "stage/db/migrations/001_snacks.sql": "CREATE TABLE snacks (name TEXT);\n"})
    if has_list:
        write(old.root, {"agents.json": json.dumps({"space_id": 2, "default": "quiz_teacher", "agents": [
            {"name": "quiz_teacher", "purpose": "", "app_id": 81, "app_name": "quiz_teacher_app"}]})})
    sql = this_computer()
    assert sql.post("/api/db/sql", json={"sql": "INSERT INTO snacks VALUES ('司康')"}).status_code == 200
    files = old.files()

    status = this_computer().get("/api/status").json()
    assert (status["source"]["id"], status["source"]["problem"], status["logged_in"]) == ("agent_builder", None, True)
    assert chat() and ask().json()["answer"] and app_of_chat() == "81"
    assert "quiz_teacher" in [one["name"] for one in listed(check=True)["agents"]]
    assert sql.post("/api/db/sql", json={"sql": "SELECT name FROM snacks"}).json()["rows"] == [{"name": "司康"}]
    after = {path: content for path, content in old.files().items() if path != ".vcstage/chat.json"}   # who the chat is with
    assert after == files   # so no agent-source.json, and no packages of PEAS


def test_only_an_old_list_works_as_before_and_does_not_change(old, monkeypatch):
    for name in ("SPACE", "APP"):
        monkeypatch.setenv(f"MITAC_{name}_ID", "")
    text = json.dumps({"space_id": 2, "default": "出題老師", "agents": [
        {"name": "說書人", "purpose": "", "app_id": 1088, "app_name": "story_teller_app"},
        {"name": "出題老師", "purpose": "", "app_id": 81, "app_name": "quiz_teacher_app"}]}, ensure_ascii=False)
    (old.root / "agents.json").write_text(text, encoding="utf-8")
    assert app_of_chat() == "81" and chat()
    assert (ask().json()["agent"], ask("說書人").json()["agent"]) == ("出題老師", "說書人")
    listed(check=True)
    assert (old.root / "agents.json").read_text(encoding="utf-8") == text
