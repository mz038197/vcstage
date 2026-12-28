"""「這個網頁需要…」: the hint on the right after a 網頁提問 that no agent could answer (docs/design/make-agent.md,
sections 4.3, 7.9 and 10.4)."""

import json

import pytest
from clients import another_computer, this_computer
from window_project import folder, listed, platform, project  # noqa: F401  (fixtures)

from shell import agent_files, server
from shell.agent_files import Settings
from shell.page_hint import PageHint

NAME = "海盜店長"
SETTINGS = Settings(NAME, "推薦點心", "你是一位海盜。")
SAY_SO = f"現在問不到「{NAME}」。請看右邊的說明。"
NOT_FOUND = (404, {"detail": "secret detail of the platform", "error_type": "ResourceNotFound"})
FORBIDDEN = (403, {"detail": "secret detail of the platform"})


@pytest.fixture(autouse=True)
def place(project, monkeypatch):  # noqa: F811
    monkeypatch.setattr(server, "PAGE_HINT", PageHint())
    monkeypatch.setattr(server, "STAGE", project.root / "stage")
    server.SPACE_MEMORY.forget()
    return project


def ask(name=NAME, browser=None):
    body = {"question": "推薦一個點心", **({} if name is None else {"agent": name})}
    return (browser or this_computer()).post("/api/agent/ask", json=body)


def refused(name=NAME):
    """What the page gets: (status, code, text). It has nothing else."""
    answer = ask(name)
    assert set(answer.json()) == {"error", "code"}
    assert "App" not in answer.json()["error"] and "secret" not in answer.text
    return answer.status_code, answer.json()["code"], answer.json()["error"]


def hint(check=False):
    shown = listed(check)["needed"]
    assert shown is None or "App" not in shown["title"] + shown["text"] + str(shown["buttons"])
    return shown


def buttons(given):
    return [(one["text"], one["do"], one["file"] or one["name"], one["want"]) for one in given["buttons"]]


def write_list(project, *agents, default="", space=2):  # noqa: F811
    (project.root / "agents.json").write_text(json.dumps({"space_id": space, "default": default, "agents": agents}),
                                              encoding="utf-8")


def connected(platform, name=NAME, number=88, app=True, **more):  # noqa: F811
    """An agent of somewhere else: on the platform, and its entry in the 名單."""
    platform.agents[number] = {"id": number, "name": "pirate", "type": "llm"}
    if app:
        platform.apps[number + 1000] = {"id": number + 1000, "name": "pirate_app", "parent_agent_id": number}
    return {"name": name, "purpose": "", "app_id": number + 1000, "app_name": "pirate_app", "agent_id": number,
            "agent_name": "pirate", **more}


def settings(project, text=None, file="pirate"):  # noqa: F811
    path = project.root / "agents" / f"{file}.md"
    path.parent.mkdir(exist_ok=True)
    path.write_text(text or agent_files.as_text(SETTINGS), encoding="utf-8")


# --- each row of the second table of section 10.4


@pytest.mark.parametrize("has_list", [False, True])
def test_settings_that_nobody_made_yet(project, has_list):  # noqa: F811
    settings(project)
    if has_list:
        write_list(project)
    assert refused() == (404, "agent_not_created", SAY_SO)
    shown = hint()
    assert project.plan("send", "pirate")["window"] == "review"
    assert (shown["title"], shown["text"]) == (f"這個網頁需要「{NAME}」", "它還沒有建立。Agent 設定寫好了。")
    assert buttons(shown) == [("看內容並建立", "send", "pirate", None)]


@pytest.mark.parametrize("has_list", [False, True])
def test_settings_with_a_mistake(project, has_list):  # noqa: F811
    settings(project, f"---\n名字：{NAME}\n用途：推薦點心\n工具：全部\n---\n你是一位海盜。\n")
    if has_list:
        write_list(project)
    assert refused() == (404, "agent_not_created", SAY_SO)
    shown = hint()
    assert shown["text"].startswith("它的 Agent 設定寫錯了：pirate.md：第 4 行的工具")
    assert shown["buttons"] == []


@pytest.mark.parametrize("has_list, status, code, text", [(False, 400, "no_list", "現在問不到 agent。請看右邊的說明。"),
                                                          (True, 404, "agent_not_found", SAY_SO)])
def test_a_name_that_the_project_does_not_have(project, has_list, status, code, text):  # noqa: F811
    settings(project, agent_files.as_text(Settings("點心師傅", "推薦點心", "你會做點心")))
    if has_list:
        write_list(project)
    assert refused() == (status, code, text)
    shown = hint()
    assert shown["text"] == "專案裡還沒有它。請複製這句話，貼給 Coding Agent："
    assert shown["say"] == ("我的網頁需要一個 agent，名字叫「海盜店長」。先看 Space 裡有沒有合適的，"
                            "再問我要用現成的還是做新的。")
    assert buttons(shown) == [("複製這句話", "copy", None, None), ("自己建立", "create", NAME, None)]


@pytest.mark.parametrize("old", [True, False])
def test_an_app_without_an_agent_shows_how_to_get_help(project, platform, old):  # noqa: F811
    entry = connected(platform)
    if old:
        del entry["agent_id"], entry["agent_name"]
    write_list(project, entry)
    platform.apps[1088] = {"id": 1088, "name": "pirate_app"}
    platform.failures["create"] = NOT_FOUND
    assert refused() == (400, "agent_no_app", SAY_SO)
    assert hint()["text"] == "現在不能聊天：『海盜店長』還沒有接上 agent。請換一個 agent，或請老師檢查 Agent Builder 的設定。"
    assert hint(check=True)["buttons"][0]["text"] == ("換一個 agent" if old else "準備好")
    connected(platform)
    assert hint(check=True) is None


def test_a_connected_agent_that_is_gone(project, platform):  # noqa: F811
    write_list(project, connected(platform))
    platform.agents.clear()
    platform.apps.clear()
    platform.failures["create"] = NOT_FOUND
    assert refused() == (404, "agent_not_found", SAY_SO)
    shown = hint()
    assert shown["text"] == "平台上找不到它，可能被刪掉了。"
    assert buttons(shown) == [("換一個 agent", "connect", NAME, "choose")]
    assert shown["details"]["platform_says"] == "secret detail of the platform"   # only the right side has it


def test_an_agent_of_this_project_that_is_gone(project, platform):  # noqa: F811
    file = project.make()["file"]
    platform.agents.clear()
    platform.apps.clear()
    platform.failures["create"] = NOT_FOUND
    assert refused() == (404, "agent_not_found", SAY_SO)
    assert buttons(hint()) == [("重新建立", "send", file, None)]
    assert project.plan("send", file)["window"] == "again"


def test_a_connected_agent_that_this_account_cannot_use(project, platform):  # noqa: F811
    write_list(project, connected(platform))
    platform.apps.clear()
    platform.failures["create"] = FORBIDDEN
    assert refused() == (403, "agent_no_access", SAY_SO)
    shown = hint()
    assert shown["text"] == "你的帳號看不到它。請問組員，或換一個 agent。"
    assert buttons(shown) == [("換一個 agent", "connect", NAME, "choose")]


def test_a_space_that_this_account_cannot_use(project, platform):  # noqa: F811
    write_list(project, connected(platform))
    platform.failures.update({"create": FORBIDDEN, ("GET", "/apps"): FORBIDDEN})
    assert refused() == (403, "agent_no_access", SAY_SO)
    shown = hint()
    assert shown["text"] == "你的帳號不能用這個專案的 Space。請到「連線設定」選自己的 Space。"
    assert buttons(shown) == [("打開「連線設定」", "settings", None, None)]


def test_a_connected_agent_that_lost_its_app(project, platform):  # noqa: F811
    write_list(project, connected(platform))
    platform.apps.clear()
    platform.failures["create"] = NOT_FOUND
    assert refused() == (400, "agent_no_app", SAY_SO)
    assert buttons(hint()) == [("準備好", "connect", NAME, "ready")]


def test_an_agent_of_this_project_that_lost_its_app(project, platform):  # noqa: F811
    file = project.make()["file"]
    platform.apps.clear()
    platform.failures["create"] = NOT_FOUND
    assert refused() == (400, "agent_no_app", SAY_SO)
    assert buttons(hint()) == [("修好它", "send", file, None)]
    window = project.plan("send", file)
    assert window["window"] == "repair" and project.answer(window, "repair")["ok"]
    assert hint() is None


def test_a_name_that_has_no_agent_in_this_space(project, platform):  # noqa: F811
    write_list(project, connected(platform, app_id=None, agent_id=None))
    assert refused() == (400, "agent_no_app", SAY_SO)
    shown = hint()
    assert shown["text"] == "這個 Space 裡還沒有選它是誰。"
    assert buttons(shown) == [("從 Space 選一個", "connect", NAME, "choose"), ("建立 agent", "create", NAME, None)]


def test_an_agent_of_this_project_in_another_space(project):  # noqa: F811
    file = project.make()["file"]
    entry = {**project.names()["agents"][0], "app_id": None, "agent_id": None}
    write_list(project, entry, space=3)
    assert refused() == (400, "agent_no_app", SAY_SO)
    assert (hint()["text"], buttons(hint())) == ("它在別的 Space。", [("看內容並建立", "send", file, None)])


def test_an_agent_of_this_project_that_the_list_does_not_have(project):  # noqa: F811
    file = project.make()["file"]
    write_list(project)
    assert refused() == (404, "agent_not_found", SAY_SO)
    assert (hint()["text"], buttons(hint())) == ("平台上有它，但是網頁還找不到它。", [("接上", "send", file, None)])


def test_a_page_without_a_name_and_a_list_without_a_default(project, platform):  # noqa: F811
    write_list(project, connected(platform))
    assert refused(None) == (400, "no_name", "這個網頁沒有寫要問誰。請看右邊的說明。")
    assert (hint()["title"], buttons(hint())) == ("這個網頁沒有寫要問誰。", [("選一個", "choose", None, None)])
    assert this_computer().post("/api/project-agents/unnamed", json={"name": NAME}).status_code == 200
    assert hint() is None


def test_a_page_without_a_name_and_an_empty_list(project):  # noqa: F811
    write_list(project)
    assert refused(None)[1] == "no_name"
    button, = hint()["buttons"]
    assert (button["text"], button["do"]) == ("＋ 建立 agent", "create")
    assert button["is_last_step"] is False   # the student must also choose it for these pages
    project.make()
    assert buttons(hint()) == [("選一個", "choose", None, None)]


def test_the_example_page_in_a_new_project_shows_the_next_step(project):  # noqa: F811
    assert refused(None) == (400, "no_list", "現在問不到 agent。請看右邊的說明。")
    button, = hint()["buttons"]
    assert (button["text"], button["do"], button["is_last_step"]) == ("＋ 建立 agent", "create", True)
    project.make()
    assert hint() is None
    assert ask(None).status_code == 200


def test_the_default_agent_that_is_gone_shows_its_name(project, platform):  # noqa: F811
    write_list(project, connected(platform), connected(platform, "出題老師", 86), default=NAME)
    platform.failures["create"] = NOT_FOUND
    del platform.agents[88], platform.apps[1088]
    assert refused(None) == (404, "agent_not_found", "現在問不到 agent。請看右邊的說明。")
    assert hint()["title"] == f"這個網頁需要「{NAME}」"
    this_computer().post("/api/project-agents/unnamed", json={"name": "出題老師"})
    assert hint() is None   # these pages ask another agent now


@pytest.mark.parametrize("failure, code, text", [(NOT_FOUND, "agent_not_found", "平台上找不到現在的 agent"),
                                                 (FORBIDDEN, "agent_no_access", "你的帳號看不到現在的 agent")])
def test_an_old_project_has_no_name_to_show(project, platform, monkeypatch, failure, code, text):  # noqa: F811
    monkeypatch.setenv("MITAC_SPACE_ID", "2")
    monkeypatch.setenv("MITAC_APP_ID", "81")
    platform.failures["create"] = failure
    assert refused(None)[1:] == (code, "現在問不到 agent。請看右邊的說明。")
    assert text in hint()["text"] and buttons(hint()) == [("打開「連線設定」", "settings", None, None)]


# --- the hint goes away


def test_only_the_newest_hint_counts_and_the_student_can_close_it(project):  # noqa: F811
    write_list(project)
    ask("算命師")
    first = hint()
    ask()
    newest = hint()
    assert newest["title"] == f"這個網頁需要「{NAME}」"
    close = "/api/project-agents/needed/close"
    assert this_computer().post(close, json={"number": first["number"]}).status_code == 200
    assert hint() == newest   # an old press does not close a newer hint
    this_computer().post(close, json={"number": newest["number"]})
    assert hint() is None
    ask()
    assert hint()["title"] == newest["title"]


def test_the_hint_goes_away_when_the_agent_is_made(project):  # noqa: F811
    write_list(project)
    ask()
    assert hint()
    project.make()
    assert hint() is None
    assert ask().status_code == 200


def test_the_hint_goes_away_when_the_name_gets_another_agent(project, platform):  # noqa: F811
    write_list(project, connected(platform))
    platform.agents.clear()
    platform.apps.clear()
    platform.failures["create"] = NOT_FOUND
    ask()
    connected(platform, "", 86)
    done = project.answer(project.plan("connect", name=NAME, want="choose"), "use", agent_id=86)
    assert done["ok"] and hint() is None


def test_the_hint_goes_away_when_the_same_app_works_again(project, platform):  # noqa: F811
    write_list(project, connected(platform))
    app = platform.apps.pop(1088)
    platform.failures["create"] = NOT_FOUND
    ask()
    assert hint(check=True) and hint()["ask_platform"]
    platform.apps[1088] = app
    assert hint(check=True) is None


def test_an_answer_of_the_same_agent_takes_the_hint_away(project, platform):  # noqa: F811
    write_list(project, connected(platform), connected(platform, "出題老師", 86))
    platform.failures["create"] = NOT_FOUND   # but the platform still shows the agent
    ask()
    assert hint(check=True)["text"] == "平台上找不到它，可能被刪掉了。"
    platform.failures.clear()
    ask("出題老師")
    assert hint()
    ask()
    assert hint() is None


def test_another_login_takes_the_hint_away(project, monkeypatch):  # noqa: F811
    write_list(project)
    ask()
    client = server.STATE.client
    monkeypatch.setattr(server.STATE, "client", None)
    assert hint() is None   # nobody can use its buttons now
    monkeypatch.setattr(server, "make_client", lambda base: client)
    monkeypatch.setattr(client, "login", lambda email, password: None, raising=False)
    body = {"base_url": client.base, "email": "other@example.com", "password": "x"}
    assert this_computer().post("/api/login", json=body).status_code == 200
    assert hint() is None


# --- what a page can and cannot do


@pytest.mark.parametrize("name", ["", "  ", "店" * 31, "海盜\n店長", "海盜\x00"])
@pytest.mark.parametrize("has_list", [False, True])
def test_a_name_that_no_agent_can_have_gives_no_hint(project, name, has_list):  # noqa: F811
    if has_list:
        write_list(project)
    status, code, text = refused(name)
    assert text == "現在問不到這個 agent，因為網頁寫的名字不能用。請 Coding Agent 改網頁裡的名字。"
    assert hint() is None
    ask("店" * 30)
    assert hint()


def test_a_name_with_html_stays_text(project):  # noqa: F811
    name = "<img src=x>"
    ask(name)
    assert hint()["title"] == f"這個網頁需要「{name}」"   # page-hint.js shows it with el(), as text


def test_a_page_changes_nothing_and_vcstage_does_not_keep_the_question(project, platform):  # noqa: F811
    settings(project)
    write_list(project)
    before = project.files()
    ask()
    assert "推薦一個點心" not in json.dumps(listed(), ensure_ascii=False) + repr(vars(server.PAGE_HINT))
    assert project.files() == before
    assert platform.sent == [] and platform.questions == []


def test_a_question_without_a_login_gives_no_hint(project, monkeypatch):  # noqa: F811
    client = server.STATE.client
    monkeypatch.setattr(server.STATE, "client", None)
    assert ask().json()["code"] == "not_logged_in"
    monkeypatch.setattr(server.STATE, "client", client)
    assert hint() is None


def test_another_computer_gets_the_old_text_and_makes_no_hint(project):  # noqa: F811
    write_list(project)
    answer = ask(browser=another_computer())
    assert (answer.status_code, answer.json()["code"]) == (403, "not_this_computer")
    assert NAME not in answer.text and hint() is None
    ask()
    assert another_computer().get("/api/project-agents").status_code == 403
    assert another_computer().post("/api/project-agents/needed/close",
                                   json={"number": server.PAGE_HINT.number}).status_code == 403
    assert hint()


def test_a_new_hint_and_a_closed_one_send_agents_change(project):  # noqa: F811
    write_list(project)
    number = server.check_project_files()
    ask()
    assert server.AGENTS_VERSION == number + 1   # at once, not at the next look of the watcher
    this_computer().post("/api/project-agents/needed/close", json={"number": hint()["number"]})
    assert server.AGENTS_VERSION == number + 2


def test_a_broken_list_does_not_show_the_names_of_other_agents_to_the_page(project, platform):  # noqa: F811
    write_list(project, connected(platform, "出題老師"), connected(platform, "出題老師", 86))
    assert refused() == (400, "list_broken", "agent 名單（agents.json）壞了。請打開右邊的「連線設定」。")
    assert "出題老師" in listed()["error"]
