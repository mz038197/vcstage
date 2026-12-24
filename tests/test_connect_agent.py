"""接上 an agent of the Space, and 準備好 one that cannot chat yet (docs/design/make-agent.md, sections 3.2, 7.7 and 11.6)."""

import json
import threading

import pytest
from clients import this_computer
from window_project import folder, listed, platform, project, row  # noqa: F401  (fixtures)

from shell import agent_link, server
from shell.agent_files import Place, find_prepare
from shell.project_agents import ProjectAgents

NAME = "出題老師"


@pytest.fixture
def space(project, platform, monkeypatch):  # noqa: F811
    """A project with an empty 名單. The Space has the agents 88 and 86 that can chat, and 85 that cannot yet."""
    monkeypatch.setattr(server, "STAGE", project.root / "stage")
    platform.apps.clear()
    add(platform, 88, "quiz_teacher")
    add(platform, 86, "story_teller")
    add(platform, 85, "little_doctor", app=False)
    write_list(project)
    pages(project, NAME)
    return project


def add(platform, number, name, app=True):  # noqa: F811
    platform.agents[number] = {"id": number, "name": name, "type": "llm", "description": f"{name} 的說明"}
    if app:
        platform.apps[number + 1000] = {"id": number + 1000, "name": f"{name}_app", "parent_agent_id": number}


def entry(number=88, name=NAME, **more):
    return {"name": name, "purpose": "出選擇題", "app_id": number + 1000, "app_name": "x", "agent_id": number,
            "agent_name": {88: "quiz_teacher", 86: "story_teller", 85: "little_doctor"}.get(number, "x"), **more}


def write_list(project, *agents, default=""):  # noqa: F811
    (project.root / "agents.json").write_text(
        json.dumps({"space_id": 2, "default": default, "agents": agents}), encoding="utf-8")


def pages(project, *names):  # noqa: F811
    (project.root / "stage").mkdir(exist_ok=True)
    asks = "".join(f'agent.ask("q", {{ agent: "{name}" }});' for name in names)
    (project.root / "stage" / "quiz.html").write_text(f"<script>{asks}</script>", encoding="utf-8")


def names(project):  # noqa: F811
    return {one["name"]: one["agent_id"] for one in project.names()["agents"]}


def buttons(one):
    return [button["text"] for button in one["buttons"]]


def choose(project, number, name=NAME, **more):  # noqa: F811
    return project.answer(project.plan("connect", name=name, want="choose"), "use", agent_id=number, **more)


def ready(project, **asked):  # noqa: F811
    return project.answer(project.plan("connect", **asked), "ready")


def apps_of(platform, number):  # noqa: F811
    return [app["id"] for app in platform.apps.values() if app.get("parent_agent_id") == number]


def ask_page(name):
    """Which App a question of the page goes to."""
    return server.agent_for_question(server.read_agents(), name)[2]


# --- 從 Space 選一個 and 換一個 agent


def test_a_name_of_a_page_gets_an_agent_and_only_the_list_changes(space, platform):
    assert (row(NAME)["state"], buttons(row(NAME))) == \
        ("not_connected", ["建立 agent", "從 Space 選一個"])
    files = space.files()
    result = choose(space, 88)
    assert (result["ok"], result["name"], result["agent_id"], result["app_id"]) == (True, NAME, 88, 1088)
    assert space.names() == {"space_id": 2, "default": "", "agents": [
        {"name": NAME, "purpose": "quiz_teacher 的說明", "app_id": 1088, "app_name": "quiz_teacher_app", "agent_id": 88,
         "agent_name": "quiz_teacher"}]}
    assert {path for path, data in space.files().items() if files.get(path) != data} == {"agents.json"}
    assert platform.sent == []
    assert (row(NAME)["state"], buttons(row(NAME)), row(NAME)["can_chat"]) == ("ready", [], True)
    assert ask_page(NAME) == 1088


def test_the_choices_are_the_agents_of_the_space_and_the_ones_of_the_project(space):
    write_list(space, entry(86, "說故事的人"), entry(88))
    pages(space, NAME, "說故事的人")
    plan = space.plan("connect", name=NAME, want="choose")
    assert (plan["window"], plan["replaces"]) == ("choose", True)
    assert [(one["agent_id"], one["name"], one["can_chat"]) for one in plan["agents"]] == \
        [(85, "little_doctor", False), (86, "說故事的人", True)]   # the order of the list of step 2


def test_an_agent_of_this_project_is_a_choice_too(space):
    made = space.make()
    plan = space.plan("connect", name=NAME, want="choose")
    assert made["agent_id"] in [one["agent_id"] for one in plan["agents"]]
    choose(space, made["agent_id"])
    [one] = space.names()["agents"]
    assert (one["name"], one["other_names"], ask_page(NAME)) == ("海盜店長", [NAME], made["app_id"])


def test_another_agent_keeps_the_name_and_the_unknown_fields(space, platform):
    write_list(space, entry(77, color="red", other_names=["小考"]), entry(86, "說故事的人"), default=NAME)
    assert (row(NAME)["state"], buttons(row(NAME))) == ("gone", ["換一個 agent"])
    choose(space, 88)
    first, second = space.names()["agents"]
    assert (first["name"], first["agent_id"], first["app_id"], first["color"], first["other_names"]) == \
        (NAME, 88, 1088, "red", ["小考"])
    assert second == entry(86, "說故事的人") and space.names()["default"] == NAME
    assert platform.sent == []


def test_an_agent_that_is_in_the_list_already_gets_the_name_as_another_name(space):
    write_list(space, entry(77, other_names=["小考"]), entry(86, "說故事的人"), default=NAME)
    assert choose(space, 86)["ok"]
    [one] = space.names()["agents"]
    assert (one["name"], one["other_names"], space.names()["default"]) == ("說故事的人", [NAME, "小考"], "說故事的人")
    assert ask_page(NAME) == ask_page("小考") == ask_page("說故事的人") == 1086
    [shown] = [one for one in listed(check=True)["agents"] if not one["in_space"]]
    assert (shown["name"], [page["file"] for page in shown["pages"]]) == ("說故事的人", ["quiz.html"])


def test_an_old_entry_with_only_an_app_is_the_same_agent(space):
    old = {"name": "說故事的人", "purpose": "", "app_id": 1086, "app_name": "story_teller_app"}
    write_list(space, old)
    choose(space, 86)
    [one] = space.names()["agents"]
    assert (one["name"], one["agent_id"], one["other_names"]) == ("說故事的人", 86, [NAME])


def test_an_account_that_sees_only_the_apps_can_choose_too(space, platform):
    platform.failures = {("GET", "/spaces/2/agents"): (403, {}), ("GET", "/agents/88"): (403, {})}
    plan = space.plan("connect", name=NAME, want="choose")
    assert [one["app_id"] for one in plan["agents"]] == [1086, 1088]
    for app in platform.apps.values():
        app["description"] = "用 App 的說明"
    assert space.answer(plan, "use", app_id=1088)["ok"]
    assert (space.names()["agents"][0]["app_id"], space.names()["agents"][0]["purpose"]) == (1088, "用 App 的說明")


@pytest.mark.parametrize("prepare, asked, code", [
    (lambda space: space.make(name=NAME), {"name": NAME}, "name_taken"),
    (lambda space: None, {"name": "一" * 31}, "refused"),
    (lambda space: None, {"name": NAME, "agent_id": 9}, "no_such_agent"),
    (lambda space: None, {}, "no_such_agent"),
    (lambda space: (space.root / "agents.json").unlink(), {"name": NAME}, "no_space"),
], ids=["made here", "too long", "gone", "nothing", "no Space"])
def test_a_name_that_cannot_change_here_opens_no_window(space, platform, prepare, asked, code):
    prepare(space)
    files, sent = space.files(), list(platform.sent)
    assert space.plan("connect", **asked)["code"] == code
    assert (space.files(), platform.sent) == (files, sent)


def test_a_choice_that_is_gone_changes_nothing(space, platform):
    plan = space.plan("connect", name=NAME, want="choose")
    del platform.agents[88]
    files = space.files()
    assert space.answer(plan, "use", agent_id=88)["code"] == "no_such_agent"
    assert space.answer(plan, "use", agent_id=85)["code"] == "not_prepared"
    assert space.files() == files and platform.sent == []


def test_建立_starts_with_the_name_of_the_page_and_fills_its_place(space):
    write_list(space, {**entry(77), "app_id": None, "agent_id": None, "agent_name": ""})
    assert (row(NAME)["state"], buttons(row(NAME))) == ("not_chosen", ["從 Space 選一個", "建立 agent"])
    assert space.plan("create", name=NAME)["fields"] == {"name": NAME}
    assert space.plan("create", name="一" * 31)["fields"] == {"name": ""}
    made = space.make(name=NAME)
    assert made["ok"] and names(space) == {NAME: made["agent_id"]}


# --- the other states of a connected agent


def test_the_same_agent_with_a_new_name_on_the_platform(space, platform):
    platform.agents[88]["name"] = "quiz_master"
    write_list(space, entry(88))
    one = row(NAME)
    assert (one["state"], buttons(one)) == ("other_agent", ["是同一個", "換一個 agent"])
    assert one["text"] == "平台上這個編號叫「quiz_master」。它是同一個嗎？"
    plan = space.plan("connect", name=NAME, want="same")
    assert (plan["window"], plan["before"], plan["now"]) == ("same", "quiz_teacher", "quiz_master")
    assert space.answer(plan, "same")["ok"]
    assert space.names()["agents"] == [{**entry(88), "agent_name": "quiz_master"}]
    assert row(NAME)["state"] == "ready" and platform.sent == []
    assert space.plan("connect", name=NAME, want="same")["code"] == "already_same"


def test_an_old_list_compares_the_name_of_the_app(space):
    old = {"name": NAME, "purpose": "", "app_id": 1088, "app_name": "old_name"}
    write_list(space, old)
    assert row(NAME)["state"] == "other_agent"
    assert space.answer(space.plan("connect", name=NAME, want="same"), "same")["ok"]
    assert space.names()["agents"] == [{**old, "app_name": "quiz_teacher_app"}] and row(NAME)["state"] == "ready"


STATES = {
    "gone": (lambda platform: platform.agents.pop(88), ["換一個 agent"], "它可能被刪掉了。"),
    "no_access": (lambda platform: (platform.apps.pop(1088), platform.failures.update({"sessions": (403, {})})),
                  ["換一個 agent"], "請問組員，或換一個。"),
    "not_ready": (lambda platform: platform.apps.pop(1088), ["準備好"], "要先準備好才能聊天。"),
    "unknown": (lambda platform: platform.failures.update({("GET", "/agents/88"): (500, {})}), [], "現在連不到平台。"),
}


@pytest.mark.parametrize("state, change", STATES.items(), ids=STATES.keys())
def test_each_state_has_its_text_and_its_buttons(space, platform, state, change):
    write_list(space, entry(88))
    change[0](platform)
    one = row(NAME)
    assert (one["state"], buttons(one), one["text"], one["notes"]) == (state, change[1], change[2], [])
    assert one["can_chat"] is (state == "unknown")


# --- 準備好


def test_the_student_agrees_before_the_first_post(space, platform):
    [doctor] = [one for one in listed(check=True)["agents"] if one["agent_id"] == 85]
    assert (doctor["can_chat"], doctor["agent_state"], doctor["in_space"]) == (False, "not_ready", True)
    talk = this_computer().post("/api/chat/partner", json={"in_space": True, "agent_id": 85})
    assert (talk.status_code, talk.json()["code"]) == (409, "not_prepared")
    plan = space.plan("connect", agent_id=85)
    assert (plan["window"], plan["name"], plan["is_ready"], plan["for_chat"]) == ("ready", "little_doctor", False, True)
    assert plan["app_name"].startswith("little_doctor_") and platform.sent == []
    before = json.loads(json.dumps(platform.agents[85]))
    files = space.files()["agents.json"]
    result = space.answer(plan, "ready")
    assert [(method, path.split("/spaces/2")[1]) for method, path, _body in platform.sent] == \
        [("POST", "/apps"), ("POST", f"/apps/{result['app_id']}/attach_agent")]
    assert platform.sent[0][2] == {"name": plan["app_name"], "description": "VCStage 為 little_doctor 準備的"}
    assert platform.agents[85] == before and space.files()["agents.json"] == files
    made = listed()["window"]["made"]
    assert made == {"name": "little_doctor", "app_id": result["app_id"], "in_space": True, "agent_id": 85}
    assert this_computer().post("/api/chat/partner", json=made).json()["partner"]["app_id"] == result["app_id"]


def test_a_page_gets_the_agent_after_it_is_ready(space, platform):
    result = ready(space, name=NAME, agent_id=85)
    assert result["ok"] and names(space) == {NAME: 85} and ask_page(NAME) == result["app_id"]
    assert find_prepare(place(space), 2, 85) is None


def test_a_connected_agent_without_an_app_gets_one_and_the_old_app_of_another_agent_stays(space, platform):
    platform.apps[1088]["parent_agent_id"] = 86
    write_list(space, entry(88))
    assert row(NAME)["state"] == "not_ready"
    result = ready(space, name=NAME, want="ready")
    assert result["app_id"] not in (1086, 1088) and apps_of(platform, 88) == [result["app_id"]]
    assert platform.apps[1088]["parent_agent_id"] == 86 and agent_link.OLD_CHATS in result["notes"]
    assert (space.names()["agents"][0]["app_id"], row(NAME)["state"]) == (result["app_id"], "ready")


def test_an_app_that_is_there_is_used_and_no_new_one_is_made(space, platform):
    platform.apps[2088] = {"id": 2088, "name": "second", "parent_agent_id": 88}
    platform.apps[900] = {"id": 900, "name": "first", "parent_agent_id": 88}
    write_list(space, {**entry(88), "app_id": 5})   # the App 5 is gone
    plan = space.plan("connect", name=NAME, want="ready")
    assert plan["is_ready"] is True
    assert space.answer(plan, "ready")["app_id"] == 900   # the lowest number
    platform.apps[7] = {"id": 7, "name": "third", "parent_agent_id": 88}
    assert choose(space, 88)["app_id"] == 900   # the one of the 名單
    assert platform.sent == []


def test_when_the_app_went_away_the_student_must_agree_to_a_new_one(space, platform):
    plan = space.plan("connect", name=NAME, agent_id=88)
    platform.apps.pop(1088)
    assert space.answer(plan, "ready")["code"] == "plan_old" and platform.sent == []


def test_an_agent_that_does_not_work_gets_no_app(space, platform):
    platform.failures = {("GET", "/health"): (400, {"detail": "bad"})}
    assert ready(space, agent_id=85)["code"] == "agent_unhealthy" and platform.sent == []


@pytest.mark.parametrize("status", [400, 403, 409])
def test_a_platform_that_does_not_let_it_stops_and_names_agent_builder(space, platform, status):
    platform.failures = {("POST", "/attach_agent"): (status, {"detail": "no"})}
    result = ready(space, name=NAME, agent_id=85)
    assert (result["code"], result["details"]["platform_says"]) == ("cannot_prepare", "no")
    assert "請到 Agent Builder" in result["message"]
    assert names(space) == {} and not [call for call in platform.sent if call[0] == "PUT"]
    # the student does it on Agent Builder: the App of VCStage, that nobody used, goes away
    platform.apps[1085] = {"id": 1085, "name": "by_hand", "parent_agent_id": 85}
    platform.failures = {}
    assert ready(space, name=NAME, agent_id=85)["app_id"] == 1085
    assert [app["name"] for app in platform.apps.values() if "VCStage" in app.get("description", "")] == []


LOST = {
    "the App is not made": ("lose_request", ("POST", "/apps")), "the App is made": ("lose_answer", ("POST", "/apps")),
    "not attached": ("lose_request", ("POST", "/attach_agent")), "attached": ("lose_answer", ("POST", "/attach_agent")),
}


@pytest.mark.parametrize("which, call", LOST.values(), ids=LOST.keys())
@pytest.mark.parametrize("quick", [True, False], ids=["the platform answers later", "nobody answers"])
def test_after_an_interruption_there_is_only_one_app(space, platform, monkeypatch, which, call, quick):
    monkeypatch.setattr(server.STATE.agents, "_sleep", lambda _seconds: None)
    setattr(platform, which, call)
    if not quick:   # also the look after it fails
        platform.refuse = lambda method, path, _body: (500, {}) if platform.sent and method == "GET" else None
    first = ready(space, name=NAME, agent_id=85)
    assert quick and which == "lose_answer" or not first["ok"]
    setattr(platform, which, None)
    platform.refuse = lambda method, path, _body: None
    result = ready(space, name=NAME, agent_id=85)
    assert result["ok"], result
    assert apps_of(platform, 85) == [result["app_id"]] and len(platform.apps) == 3
    assert find_prepare(place(space), 2, 85) is None


def test_the_agent_stays_in_the_list_during_an_interruption_and_the_name_stays(space, platform):
    platform.failures = {("POST", "/attach_agent"): (500, {})}
    plan = space.plan("connect", agent_id=85)
    assert not space.answer(plan, "ready")["ok"]
    assert 85 in [one["agent_id"] for one in listed(check=True)["agents"]]
    assert space.plan("connect", agent_id=85)["app_name"] == plan["app_name"]


def place(project):  # noqa: F811
    client = server.STATE.client
    return Place(client.base, client.email, project.root)


# --- two members of a group at the same moment


def rival(platform, app_id, parent=85):  # noqa: F811
    platform.apps[app_id] = {"id": app_id, "name": f"little_doctor_{app_id}", "parent_agent_id": parent,
                             "description": "VCStage 為 little_doctor 準備的"}


def when_attached(platform, do):  # noqa: F811
    """Another member does something in the moment in which VCStage connects its new App."""
    def refuse(method, path, _body):
        if method == "POST" and path.endswith("/attach_agent"):
            platform.refuse = lambda *_: None
            do()
    platform.refuse = refuse


@pytest.mark.parametrize("app_id, stays", [(50, True), (5000, False)], ids=["the other is lower", "the other is higher"])
def test_only_the_app_with_the_lower_number_stays(space, platform, app_id, stays):
    when_attached(platform, lambda: rival(platform, app_id))
    result = ready(space, name=NAME, agent_id=85)
    deleted = [path for method, path, _body in platform.sent if method == "DELETE"]
    assert (result["app_id"] == app_id) is stays and len(deleted) == (1 if stays else 0)
    assert app_id in platform.apps and space.names()["agents"][0]["app_id"] == result["app_id"]


def test_an_app_that_somebody_talked_to_stays(space, platform):
    def do():
        rival(platform, 50)
        platform.chats[max(platform.apps)] = [{"id": "s1", "userId": "7", "sessionName": "x", "lastUpdateTime": 1}]
    when_attached(platform, do)
    assert ready(space, agent_id=85)["app_id"] == 50
    assert [method for method, _path, _body in platform.sent] == ["POST", "POST"]


def test_an_app_that_was_attached_first_is_used(space, platform):
    def refuse(method, path, _body):
        if method == "POST" and path.endswith("/apps"):
            platform.refuse = lambda *_: None
            rival(platform, 50)
    platform.refuse = refuse
    result = ready(space, agent_id=85)
    assert result["app_id"] == 50 and apps_of(platform, 85) == [50] and len(platform.apps) == 3


def test_an_app_that_cannot_go_away_is_named(space, platform):
    when_attached(platform, lambda: rival(platform, 50))
    refuse = platform.refuse
    platform.failures = {("DELETE", f"/apps/{1000 + 89}"): (403, {})}
    platform.refuse = refuse
    result = ready(space, agent_id=85)
    assert result["ok"] and "拿不掉" in result["notes"][0]


def test_two_members_at_the_same_time_end_with_one_app(space, platform, tmp_path_factory):
    roots = [tmp_path_factory.mktemp("member") for _ in range(2)]
    results, start = [], threading.Barrier(2, timeout=10)
    for root in roots:
        (root / "agents.json").write_text('{"space_id": 2, "default": "", "agents": []}', encoding="utf-8")

    def member(root):
        client = platform.client()
        client.email = f"{root.name}@example.com"
        agents = ProjectAgents(root, lambda: client, lambda: False, lambda _client: None, sleep=lambda _seconds: None)
        plan = agents.plan("connect", agent_id=85)
        start.wait()
        results.append(agents.answer(plan["plan_id"], "ready", {}))

    both_made = threading.Barrier(2, timeout=10)

    def refuse(method, path, _body):   # both Apps are there before one of them gets the agent
        if method == "POST" and path.endswith("/attach_agent"):
            both_made.wait()
    platform.refuse = refuse
    threads = [threading.Thread(target=member, args=(root,)) for root in roots]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(20)
    assert [result["ok"] for result in results] == [True, True], results
    [app_id] = apps_of(platform, 85)
    assert {result["app_id"] for result in results} == {app_id} and len(platform.apps) == 3


# --- the rules of the command use (VC-437)


def use(number, name=NAME):
    return server.STATE.agents.do("use", lambda desk: agent_link.use(desk, number, name), "connect")


def test_use_connects_an_agent_that_can_chat(space, platform):
    assert use(88)["ok"] and names(space) == {NAME: 88}
    assert use(88)["ok"] and names(space) == {NAME: 88}
    assert use(88, "小考")["ok"]
    [one] = space.names()["agents"]
    assert (one["name"], one["other_names"], platform.sent) == ("小考", [NAME], [])
    assert use(88)["ok"] and space.names()["agents"][0]["other_names"] == ["小考"]   # back to the first name


def test_use_fills_a_name_that_has_no_agent_yet(space):
    write_list(space, {**entry(77), "app_id": None})
    assert use(88)["ok"] and names(space) == {NAME: 88}


def test_use_takes_an_old_name_only_when_no_page_writes_it(space):
    write_list(space, entry(86, "說故事的人", other_names=[NAME]))
    assert use(88)["code"] == "waiting"
    pages(space, "說故事的人")
    assert use(88)["ok"] and names(space) == {"說故事的人": 86, NAME: 88}
    assert "other_names" not in space.names()["agents"][0]


def test_use_asks_the_student_when_there_is_something_to_choose(space, platform):
    result = use(85)
    assert (result["code"], result["window"]) == ("waiting", {"do": "connect", "name": NAME, "agent_id": 85})
    assert space.plan(**result["window"])["window"] == "ready"
    write_list(space, entry(86))
    result = use(88)
    assert (result["code"], result["window"]["want"]) == ("waiting", "replace")
    assert space.plan(**result["window"])["window"] == "ask"   # tests/test_agent_names.py
    assert names(space) == {NAME: 86} and platform.sent == []


def test_use_does_not_take_an_agent_or_a_name_of_this_project(space):
    made = space.make()
    assert use(made["agent_id"])["code"] == "made_here"
    assert use(88, "海盜店長")["code"] == "name_taken"
    assert use(88, "")["code"] == "refused"
    assert names(space) == {"海盜店長": made["agent_id"]}
