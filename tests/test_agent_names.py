"""改名, and two agents with the same name (docs/design/make-agent.md, sections 2.5, 7.4 and 7.8), through the port of
the window, the list and the question of a page."""

import json

import pytest
from clients import this_computer
from test_connect_agent import add, entry, use, write_list
from test_edit_agent import Made
from window_project import FIELDS, folder, listed, platform, project, row  # noqa: F401 (fixtures)

from shell import agent_files, server

OLD, NEW, TEACHER = "海盜店長", "海盜船長", "出題老師"
SHOPS = {"shop.html": OLD, "menu.html": OLD, "order.html": OLD}
SAY = f"請把網頁裡的 agent 名字「{OLD}」改成「{NEW}」。要改的有：shop.html、menu.html、order.html。改完再找一次，看還有沒有舊名字。"


def pages(project, asks, titles=None):  # noqa: F811
    """asks: {file: the name in its agent.ask}. A name None writes no name, and a name with $ is in a variable."""
    stage = project.root / "stage"
    stage.mkdir(exist_ok=True)
    for path in stage.glob("*.html"):
        path.unlink()
    for file, name in asks.items():
        ask = 'agent.ask("q")' if name is None else f'const who = "{name[1:]}"; agent.ask("q", {{ agent: who }})' \
            if name.startswith("$") else f'agent.ask("q", {{ agent: "{name}" }})'
        (stage / file).write_text(f"<script>{ask}</script>", encoding="utf-8")
    titles = titles or {"shop.html": "點心店", "menu.html": "菜單", "order.html": "訂單"}
    (stage / "pages.json").write_text(json.dumps(
        [{"file": file, "title": titles.get(file, file)} for file in asks]), encoding="utf-8")


def ask_page(name):
    """A page asks a question. It gives the App of the agent that answered."""
    answer = this_computer().post("/api/agent/ask", json={"question": "q", **({"agent": name} if name else {})})
    assert answer.status_code == 200, answer.text
    agents = json.loads(server.AGENTS_FILE.read_text(encoding="utf-8"))["agents"]
    return next(one["app_id"] for one in agents if one["name"] == answer.json()["agent"])


def by_name(project):  # noqa: F811
    return {one["name"]: one for one in project.names()["agents"]}


@pytest.fixture
def made(project, platform, monkeypatch):  # noqa: F811
    """This project made 海盜店長, and three pages ask it. The Space has also 88 and 86, and 85 that cannot chat yet."""
    monkeypatch.setattr(server, "STAGE", project.root / "stage")
    monkeypatch.setattr(server.STATE, "chat_session", None)
    platform.apps.clear()
    add(platform, 88, "quiz_teacher")
    add(platform, 86, "story_teller")
    add(platform, 85, "little_doctor", app=False)
    made = Made(project, platform)
    pages(project, SHOPS)
    return made


# --- 改名


def test_after_a_new_name_the_pages_with_the_old_one_ask_the_same_agent(made):
    app = ask_page(OLD)
    result = made.save(name=NEW)
    assert result["ok"] and made.agent["description"].startswith(f"{NEW}：") and made.text().name == NEW
    assert ask_page(OLD) == ask_page(NEW) == ask_page(None) == app
    [one] = made.project.names()["agents"]
    assert (one["name"], one["other_names"], made.project.names()["default"]) == (NEW, [OLD], NEW)
    assert (one["agent_id"], made.record["sent"]["name"]) == (made.number, NEW)
    assert result["rename"] == {"text": "還有 3 頁寫著舊名字。請複製這句話，貼給 Coding Agent：", "say": SAY}


def test_the_row_of_a_connected_agent_names_the_pages_with_the_old_name(made):
    pages(made.project, {"shop.html": TEACHER})
    write_list(made.project, entry(88, "小考", other_names=[TEACHER]))
    assert ask_page(TEACHER) == ask_page("小考") == 1088
    assert row("小考", False)["rename"]["text"] == f"有 1 頁寫的是另一個名字「{TEACHER}」"


def test_the_window_knows_the_pages_of_the_old_name(made):
    pages(made.project, {**SHOPS, "quiz.html": "$別的"}, {"shop.html": "點心店"})
    plan = made.plan()
    assert plan["names"] == [{"name": OLD, "pages": ["點心店", "menu.html", "order.html"], "maybe": []}]
    assert plan["unclear"] == ["quiz.html"] and plan["number"] is None
    pages(made.project, {"quiz.html": f"${OLD}"})
    assert made.plan()["names"] == [{"name": OLD, "pages": [], "maybe": ["quiz.html"]}]


def test_the_reminder_of_the_row_goes_away_when_the_pages_have_the_new_name(made):
    assert row(OLD, check=False)["rename"] is None
    made.save(name=NEW)
    for check in (False, True):
        assert row(NEW, check)["rename"] == {"text": f"有 3 頁寫的是另一個名字「{OLD}」", "say": SAY}
        assert len(row(NEW, check)["pages"]) == 3
    pages(made.project, {**SHOPS, "shop.html": NEW, "menu.html": NEW, "order.html": f"${OLD}"})
    assert row(NEW, False)["rename"]["text"] == f"可能有 1 頁寫的是另一個名字「{OLD}」"
    pages(made.project, dict.fromkeys(SHOPS, NEW))
    assert row(NEW, False)["rename"] is None and ask_page(OLD) == ask_page(NEW)


def test_without_a_page_there_is_nothing_to_copy(made):
    pages(made.project, {})
    assert "rename" not in made.save(name=NEW) and row(NEW, False)["rename"] is None


@pytest.mark.parametrize("window, choice", [("shared", "own"), ("again", "again")])
def test_a_new_agent_in_the_same_file_can_have_a_new_name_too(made, window, choice):
    pages(made.project, SHOPS)
    if window == "shared":
        (made.project.root / ".vcstage" / "made-agents.json").unlink()   # another computer made it
    else:
        del made.platform.agents[made.number]
    made.write(name=NEW)
    plan = made.project.plan("send", made.file)
    assert plan["window"] == window
    result = made.project.answer(plan, choice)
    assert result["ok"] and result["rename"]["say"] == SAY
    [one] = made.project.names()["agents"]
    assert (one["agent_id"], one["name"], one["other_names"]) == (result["agent_id"], NEW, [OLD])
    assert ask_page(OLD) == ask_page(None) == result["app_id"]


@pytest.mark.parametrize("window, choice", [("shared", "own"), ("again", "again")])
def test_the_old_name_of_another_agent_is_asked_there_too(made, window, choice):
    write_list(made.project, *made.project.names()["agents"], entry(88, other_names=["小考"]), default=OLD)
    pages(made.project, {"shop.html": "小考"})
    if window == "shared":
        (made.project.root / ".vcstage" / "made-agents.json").unlink()
    else:
        del made.platform.agents[made.number]
    made.write(name="小考")
    made.platform.sent.clear()
    asked = made.nothing_changed(lambda: made.project.answer(made.project.plan("send", made.file), choice))
    assert asked["plan"]["title"] == "還有網頁用這個舊名字"
    done = made.project.answer(asked["plan"], "yes")
    assert done["ok"] and ask_page("小考") == done["app_id"] and "other_names" not in by_name(made.project)[TEACHER]


def test_the_first_name_comes_back(made):
    made.save(name=NEW)
    result = made.save(name=OLD)
    [one] = made.project.names()["agents"]
    assert result["ok"] and (one["name"], one["other_names"]) == (OLD, [NEW])
    assert "rename" not in result and row(OLD, False)["rename"] is None   # the pages have the right name again


def test_only_other_capitals_are_a_new_name_too(made):
    made.save(name="Pirate")
    pages(made.project, {"shop.html": "Pirate"})
    result = made.save(name="pirate")
    assert (by_name(made.project)["pirate"]["other_names"], ask_page("Pirate")) == (["Pirate", OLD], ask_page("pirate"))
    assert "「Pirate」改成「pirate」。要改的有：shop.html。" in result["rename"]["say"]


def test_a_new_name_after_a_failure_is_still_a_new_name(made, platform):  # noqa: F811
    platform.failures["PUT", f"/agents/{made.number}"] = (500, {})
    assert made.save(name=NEW)["saved"] and list(by_name(made.project)) == [OLD]
    platform.failures.clear()
    result = made.again()
    assert result["rename"]["say"] == SAY and by_name(made.project)[NEW]["other_names"] == [OLD]


def test_a_new_name_from_the_coding_agent_is_shown_and_then_sent(made, platform):  # noqa: F811
    path = agent_files.record_path(made.project.root, made.file)
    path.write_text(json.dumps({**made.record, "tools_waiting": False}), encoding="utf-8")
    made.write(name=NEW)
    plan = made.project.plan("send", made.file)
    assert (plan["window"], plan["fields"]["name"], plan["names"][0]["name"]) == ("review", NEW, OLD)
    assert len(plan["names"][0]["pages"]) == 3
    assert made.project.answer(plan, "send")["rename"]["say"] == SAY
    assert by_name(made.project)[NEW]["other_names"] == [OLD]


def test_a_new_name_keeps_the_other_entries_and_the_unknown_fields(made):
    agents = made.project.names()
    write_list(made.project, {**agents["agents"][0], "color": "red"}, entry(86, "說故事的人", other_names=["故事"]),
               default="說故事的人")
    made.save(name=NEW)
    assert by_name(made.project)[NEW]["color"] == "red" and made.project.names()["default"] == "說故事的人"
    assert made.project.names()["agents"][1] == entry(86, "說故事的人", other_names=["故事"])


def test_a_name_with_no_agent_yet_becomes_the_name(made):
    empty = {**entry(77, NEW, other_names=["船長"]), "app_id": None, "agent_id": None}
    write_list(made.project, empty, made.project.names()["agents"][0], default=NEW)
    assert made.save(name=NEW)["ok"]
    [one] = made.project.names()["agents"]
    assert (one["agent_id"], one["other_names"], made.project.names()["default"]) == (made.number, [OLD, "船長"], NEW)


@pytest.mark.parametrize("who", ["connected", "made here", "only a file"])
def test_a_name_that_another_agent_has_is_not_taken_by_a_new_name(made, platform, who):  # noqa: F811
    if who == "connected":
        write_list(made.project, *made.project.names()["agents"], entry(88, NEW), default=OLD)
    elif who == "made here":
        assert made.project.make(name=NEW)["ok"]
    else:
        (made.path.parent / "other.md").write_text(
            agent_files.as_text(agent_files.Settings(**{**FIELDS, "name": NEW})), encoding="utf-8")
    platform.sent.clear()
    plan = made.plan()
    result = made.nothing_changed(lambda: made.save(plan, name=NEW))
    assert (result["code"], result["message"]) == ("name_taken", f"這個專案已經有另一個「{NEW}」。請換一個名字。")


# --- a name that another agent has (section 7.4)


def make(project, **changes):  # noqa: F811
    return project.answer(project.plan("create"), "make", fields={**FIELDS, **changes})


def test_a_new_agent_takes_the_place_of_a_connected_one_after_the_student_agreed(made, platform):  # noqa: F811
    pages(made.project, {"shop.html": TEACHER, "menu.html": "小考", "order.html": f"${TEACHER}", "all.html": None})
    write_list(made.project, entry(88, color="red", other_names=["小考"]), *made.project.names()["agents"], default=TEACHER)
    result = made.nothing_changed(lambda: make(made.project, name=TEACHER))
    assert (result["code"], result["retry"], result["file"]) == ("name_used", False, None)
    plan = result["plan"]
    assert (plan["window"], plan["title"]) == ("ask", f"這個專案已經有「{TEACHER}」")
    assert plan["text"] == "它是編號 88。換成新的以後，這 3 頁會改問新的：點心店、菜單、all.html。" \
                           "另外有 1 頁看不出來，可能也會改問新的：訂單。原來那個還留在平台上。"
    assert plan["buttons"] == [{"text": "換成新的", "choice": "yes"}]

    result = made.project.answer(plan, "yes")
    assert (result["ok"], result["kind"], result["name"]) == (True, "make", TEACHER)
    first, _pirate = made.project.names()["agents"]
    assert (first["name"], first["agent_id"], first["color"], first["other_names"]) == \
        (TEACHER, result["agent_id"], "red", ["小考"])
    assert ask_page(TEACHER) == ask_page("小考") == ask_page(None) == result["app_id"]
    assert 88 in platform.agents and 1088 in platform.apps


def test_without_a_page_the_question_says_only_who_it_is(made):
    pages(made.project, {})
    write_list(made.project, entry(88))
    assert make(made.project, name=TEACHER)["plan"]["text"] == "它是編號 88。原來那個還留在平台上。"
    old = {"name": TEACHER, "purpose": "", "app_id": 1088, "app_name": "x"}   # an old 名單 has no agent_id
    write_list(made.project, old)
    assert make(made.project, name=TEACHER)["plan"]["text"].startswith("它是編號 88。")


def test_the_answer_is_only_for_the_agent_that_the_student_saw(made, platform):  # noqa: F811
    write_list(made.project, entry(88))
    plan = make(made.project, name=TEACHER)["plan"]
    write_list(made.project, entry(86))   # a git pull
    again = made.nothing_changed(lambda: made.project.answer(plan, "yes"))
    assert (again["code"], "編號 86" in again["plan"]["text"]) == ("name_used", True)
    assert made.project.answer(again["plan"], "yes")["ok"]


def test_after_an_interruption_the_student_is_not_asked_again(made, platform):  # noqa: F811
    write_list(made.project, entry(88))
    platform.failures["POST", "/apps"] = (500, {})
    result = made.project.answer(make(made.project, name=TEACHER)["plan"], "yes")
    assert not result["ok"] and by_name(made.project)[TEACHER]["agent_id"] == 88
    platform.failures.clear()
    done = made.project.resume(result["file"])
    assert done["ok"] and by_name(made.project)[TEACHER]["agent_id"] == done["agent_id"]


def test_a_name_that_somebody_took_during_an_interruption_asks_before_it_goes_on(made, platform):  # noqa: F811
    platform.failures["POST", "/apps"] = (500, {})
    file = make(made.project, name=TEACHER)["file"]
    platform.failures.clear()
    write_list(made.project, entry(88))
    platform.sent.clear()
    asked = made.nothing_changed(lambda: made.project.resume(file))
    assert (asked["code"], asked["file"]) == ("name_used", file)
    done = made.project.answer(asked["plan"], "yes")
    assert done["ok"] and by_name(made.project)[TEACHER]["agent_id"] == done["agent_id"]


def test_a_file_of_the_coding_agent_asks_too(made):
    write_list(made.project, entry(88))
    (made.path.parent / "quiz.md").write_text(
        agent_files.as_text(agent_files.Settings(**{**FIELDS, "name": TEACHER})), encoding="utf-8")
    plan = made.project.plan("send", "quiz")
    assert plan["window"] == "review"
    asked = made.nothing_changed(lambda: made.project.answer(plan, "send"))
    done = made.project.answer(asked["plan"], "yes")
    assert (done["ok"], done["file"]) == (True, "quiz") and ask_page(TEACHER) == done["app_id"]


def test_the_name_of_an_agent_of_this_project_stays(made):
    assert made.nothing_changed(lambda: make(made.project))["code"] == "name_taken"
    result = made.nothing_changed(lambda: made.project.answer(
        made.project.plan("create"), "use", agent_id=88, fields=FIELDS))
    assert result["code"] == "name_taken"


OLD_NAME = f"「{OLD}」是「{NEW}」的舊名字。用了以後，這 3 頁會改問新的：點心店、菜單、訂單。"


@pytest.mark.parametrize("take", ["make", "rename", "use that one", "choose", "command"])
def test_an_old_name_that_pages_write_goes_to_another_agent_only_after_the_question(made, platform, take):  # noqa: F811
    made.save(name=NEW)
    project, other = made.project, None  # noqa: F811
    if take == "rename":
        other = project.make(name="別的")
        platform.agents[other["agent_id"]]["name"] = agent_files.read_record(project.root, other["file"])["platform_name"]
        plan = project.plan("edit", other["file"])
        action = lambda: project.answer(plan, "save", fields={**FIELDS, "name": OLD})  # noqa: E731
    else:
        action = {"make": lambda: make(project), "use that one": lambda: project.answer(
                      project.plan("create"), "use", agent_id=88, fields=FIELDS),
                  "choose": lambda: project.answer(project.plan("connect", name=OLD), "use", agent_id=88),
                  "command": lambda: {"plan": project.plan(**use(88, OLD)["window"])}}[take]
    platform.sent.clear()
    plan = made.nothing_changed(action)["plan"]
    assert (plan["title"], plan["text"]) == ("還有網頁用這個舊名字", OLD_NAME)
    assert plan["buttons"] == [{"text": "改問新的", "choice": "yes"}]
    done = project.answer(plan, "yes")
    assert done["ok"], done
    assert ask_page(OLD) == done["app_id"] != ask_page(NEW)
    assert "other_names" not in by_name(project)[NEW] and by_name(project)[NEW]["agent_id"] == made.number
    assert row(NEW, False)["rename"] is None


def test_an_old_name_that_no_page_writes_is_free(made):
    made.save(name=NEW)
    pages(made.project, dict.fromkeys(SHOPS, NEW))
    done = make(made.project)
    assert done["ok"] and ask_page(OLD) == done["app_id"] and "other_names" not in by_name(made.project)[NEW]


def test_another_agent_for_a_row_needs_no_second_question(made):
    pages(made.project, {"shop.html": TEACHER})
    write_list(made.project, entry(88))
    plan = made.project.plan("connect", name=TEACHER, want="choose")   # 換一個 agent
    assert made.project.answer(plan, "use", agent_id=86)["ok"] and ask_page(TEACHER) == 1086


# --- the Space has the name already (section 7.8)


def test_the_window_knows_the_names_of_the_space(made, platform):  # noqa: F811
    platform.agents[88].update(name="pirate_shop_k3f9a2c7", description=f"{OLD}：說故事")
    platform.agents[88]["instruction"] = "x"
    others = {one["agent_id"]: one["name"] for one in made.project.plan("create")["in_space"]}
    assert set(others) == {85, 86, 88} and others[86] == "story_teller"   # not the one of this project
    assert {one["agent_id"] for one in made.plan()["in_space"]} == {85, 86, 88}


def test_two_agents_with_one_name_show_the_number(made, platform):  # noqa: F811
    assert made.plan()["number"] is None
    platform.agents[88]["name"] = OLD
    assert made.plan()["number"] == made.number
    assert [one["agent_id"] for one in made.plan()["in_space"] if one["name"] == OLD] == [88]


def test_use_that_one_connects_it_and_makes_nothing(made, platform):  # noqa: F811
    result = made.project.answer(made.project.plan("create"), "use", agent_id=88, fields={"name": "quiz_teacher"})
    assert (result["ok"], result["file"], result["name"]) == (True, None, "quiz_teacher")
    assert by_name(made.project)["quiz_teacher"]["agent_id"] == 88 and platform.sent == []


def test_use_that_one_goes_on_with_準備好_when_it_cannot_chat(made, platform):  # noqa: F811
    result = made.nothing_changed(lambda: made.project.answer(
        made.project.plan("create"), "use", agent_id=85, fields={"name": "little_doctor"}))
    assert (result["code"], result["plan"]["window"], result["plan"]["agent_id"]) == ("not_prepared", "ready", 85)
    done = made.project.answer(result["plan"], "ready")
    assert done["ok"] and ask_page("little_doctor") == done["app_id"]


def test_a_taken_name_is_asked_one_time_before_準備好(made, platform):  # noqa: F811
    write_list(made.project, entry(88))
    plan = made.project.plan("connect", name=TEACHER, agent_id=85)
    assert plan["window"] == "ask" and platform.sent == []
    result = made.project.answer(plan, "yes")
    assert result["plan"]["window"] == "ready" and platform.sent == []
    assert made.project.answer(result["plan"], "ready")["ok"] and by_name(made.project)[TEACHER]["agent_id"] == 85


def test_a_new_project_hears_it_at_the_press(project, platform):  # noqa: F811
    platform.agents[88] = {"id": 88, "name": "x", "type": "llm", "description": "x"}
    platform.agents[88]["name"] = OLD
    files = project.files()
    result = project.make()
    assert (result["code"], result["plan"]["title"], result["plan"]["text"]) == \
        ("name_used", f"這個 Space 已經有「{OLD}」", "它是編號 88。要用那一個，還是再做一個？")
    assert [one["text"] for one in result["plan"]["buttons"]] == ["用那一個", "再做一個"]
    assert project.files() == files and platform.sent == []
    done = project.answer(result["plan"], "yes")
    assert done["ok"] and done["agent_id"] != 88


def test_a_new_project_can_use_that_one_and_makes_nothing(project, platform):  # noqa: F811
    platform.agents[88] = {"id": 88, "name": OLD, "type": "llm", "description": "x"}
    platform.apps[1088] = {"id": 1088, "name": "x", "parent_agent_id": 88}
    result = project.make()
    done = project.answer(result["plan"], "use", agent_id=88, app_id=None)
    assert done["ok"] and platform.sent == []
    assert (project.names()["space_id"], [one["agent_id"] for one in project.names()["agents"]]) == (2, [88])
    assert project.names()["default"] == OLD   # as after the first 建立


def test_a_new_project_can_use_one_that_is_not_ready_yet(project, platform):  # noqa: F811
    platform.agents[88] = {"id": 88, "name": OLD, "type": "llm", "description": "x"}
    asked = project.answer(project.make()["plan"], "use", agent_id=88, app_id=None)
    assert asked["plan"]["window"] == "ready" and platform.sent == []
    assert project.answer(asked["plan"], "ready")["ok"]
    assert (project.names()["default"], [one["agent_id"] for one in project.names()["agents"]]) == (OLD, [88])


def test_a_space_that_nobody_can_read_stops_nothing(made, platform):  # noqa: F811
    platform.failures["GET", "/spaces/2/agents"] = (500, {})
    assert made.project.plan("create")["in_space"] == [] and made.plan()["ok"]
    platform.failures["GET", "/spaces/2/agents"] = (403, {})   # only the Apps
    assert {(one["agent_id"], one["app_id"]) for one in made.project.plan("create")["in_space"]} == {(88, 1088), (86, 1086)}


# --- a connected agent (the command use, VC-437)


def test_a_new_name_of_a_connected_agent_names_the_pages(made):
    pages(made.project, {"shop.html": TEACHER})
    write_list(made.project, entry(88))
    assert "「出題老師」改成「小考」。要改的有：shop.html。" in use(88, "小考")["rename"]["say"]
    shown = next(one for one in listed()["agents"] if one["name"] == "小考")
    assert shown["rename"]["text"] == "有 1 頁寫的是另一個名字「出題老師」"
