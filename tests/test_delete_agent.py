"""刪除, 繼續刪除 and 接回去 (docs/design/make-agent.md, section 9), through the port of the window and the list."""

import asyncio
import json
import threading

import pytest
from clients import this_computer
from test_chat_images import GOOD, MARK, user
from test_edit_agent import NEW, Made
from window_project import folder, listed, platform, project, row  # noqa: F401 (fixtures)

from shell import agent_files, page_hint, project_agents_list, server
from shell.agent_files import read_record
from shell.mock import MockClient
from shell.page_question import WaitingPage

NAME = "海盜店長"
STEPS = {"detach": ("POST", "/detach_agents"), "delete": ("DELETE", "/agents/{agent}"), "app": ("DELETE", "/apps/{app}")}


class Deleting(Made):
    """One agent of this project, and the student who deletes it."""

    def __init__(self, project, platform):  # noqa: F811
        super().__init__(project, platform)
        self.app = self.record["app_id"]
        self.path_of = {step: (method, path.format(agent=self.number, app=self.app))
                        for step, (method, path) in STEPS.items()}
        self.calls = [(method, "/api/v1/spaces/2" + path) for method, path in (
            ("POST", f"/apps/{self.app}/detach_agents"), self.path_of["delete"], self.path_of["app"])]

    def ask(self):
        return self.project.plan("delete", self.file)

    def press(self, plan=None):
        return self.project.answer(plan or self.ask(), "delete")

    def put_back(self):
        return self.project.answer(self.project.plan("send", self.file), "put_back")

    def fails(self, step, status, **body):
        self.platform.failures[self.path_of[step]] = (status, body)

    def sent(self):
        return [(method, path) for method, path, _ in self.platform.sent]

    def buttons(self, check=True):
        return [button["text"] for button in row(check=check)["buttons"]]

    def works(self):
        return agent_files.all_work(server.this_place())

    def is_whole(self):
        """Nobody deleted or detached anything."""
        return self.number in self.platform.agents and self.platform.apps[self.app]["parent_agent_id"] == self.number \
            and self.works() == []

    def is_deleted(self, result):
        assert (result["ok"], result["kind"], result["file"], result["name"]) == (True, "delete", self.file, NAME), result
        assert self.number not in self.platform.agents and self.app not in self.platform.apps
        assert 81 in self.platform.apps   # the App of somebody else
        assert self.record is None and self.works() == []
        assert agent_files.find_made(server.this_place(), 2, self.file) is None
        assert self.project.names() == {"space_id": 2, "default": "", "agents": []}
        assert self.text().name == NAME   # the Agent 設定 stays
        assert (row()["state"], self.buttons()) == ("not_sent", ["看內容並建立"])
        return True

    def is_half(self, buttons=("繼續刪除", "接回去")):
        assert (row()["state"], row(check=False)["state"]) == ("half_deleted", "half_deleted")
        assert self.buttons() == self.buttons(check=False) == list(buttons)
        assert not row(check=False)["can_chat"] and self.text().name == NAME
        return True


@pytest.fixture
def made(project, platform):  # noqa: F811
    return Deleting(project, platform)


@pytest.fixture(autouse=True)
def no_wait(monkeypatch):
    """The wait before the second look at a platform that did not answer."""
    monkeypatch.setattr("shell.agent_delete.LOOK_AGAIN_SECONDS", 0)


# --- the window and the whole way


def with_images(made):
    platform = made.platform
    platform.chats[made.app] = [{"id": "first"}, {"id": "second"}, {"id": "other", "userId": "8"}]
    for session in ("first", "second", "other"):
        platform.histories[session] = [user(MARK, GOOD), {**user({"text": '[Uploaded Artifact: "art"]'}, GOOD),
                                                         "author": "agent"}]
        platform.artifacts[session] = ["artifact_e-1_1", "art"]


def test_only_my_images_go_after_the_agent_and_before_its_app(made):
    with_images(made)
    order = []

    def observe(method, path, body):
        if method == "DELETE" and "/artifacts/" in path:
            order.append((made.number in made.platform.agents, made.app in made.platform.apps))

    made.platform.refuse = observe
    result = made.press()
    assert made.is_deleted(result) and not result["notes"]
    assert made.platform.artifacts == {"first": ["art"], "second": ["art"], "other": ["artifact_e-1_1", "art"]}
    assert order == [(False, True), (False, True)]


@pytest.mark.parametrize("failure", ["sessions", "image"])
def test_an_image_failure_warns_but_does_not_stop_the_delete(made, failure):
    with_images(made)
    error = (500, {"detail": "disk error"})
    if failure == "sessions":
        made.platform.failures["sessions"] = error
    else:
        made.platform.refuse = lambda method, path, body: error if "/first/artifacts/" in path else None
    result = made.press()
    assert made.is_deleted(result)
    assert result["notes"] == ["有些圖片可能還在 Agent Builder。如果不想留著，請告訴老師。"]
    if failure == "image":
        assert made.platform.artifacts["second"] == ["art"]


def test_an_image_left_after_rewind_goes_too(made, monkeypatch):
    with_images(made)
    made.platform.artifacts["first"].append("rewound")
    monkeypatch.setitem(server.STATE.refused_messages.left_images, (2, made.app, "first"), ["rewound"])
    assert made.is_deleted(made.press())
    assert made.platform.artifacts["first"] == ["art"]


def test_the_student_deletes_an_agent_of_this_project(made):
    assert made.buttons()[-1] == "刪除"
    plan = made.nothing_changed(made.ask)
    assert (plan["window"], plan["name"], plan["platform_name"], plan["agent_id"], plan["space"]) == \
        ("delete", NAME, made.record["platform_name"], made.number, {"id": 2, "name": "Space"})
    assert (plan["gone"], plan["goes_on"]) == (False, False)
    assert made.is_deleted(made.press(plan))
    assert made.sent() == made.calls


def test_the_agent_can_be_made_again_from_the_same_file(made):
    made.press()
    result = made.project.answer(made.project.plan("send", made.file), "send")
    assert result["ok"] and result["agent_id"] != made.number and made.project.names()["agents"][0]["name"] == NAME


def test_another_agent_does_not_change_and_does_not_become_the_default(made):
    other = made.project.make(name="出題老師")
    before = made.platform.agents[other["agent_id"]], read_record(made.project.root, other["file"])
    assert made.press()["ok"]
    names = made.project.names()
    assert (names["default"], [entry["name"] for entry in names["agents"]]) == ("", ["出題老師"])
    assert (made.platform.agents[other["agent_id"]], read_record(made.project.root, other["file"])) == before
    assert made.platform.apps[other["app_id"]]["parent_agent_id"] == other["agent_id"]


def test_the_default_stays_when_it_is_another_agent(made):
    other = made.project.make(name="出題老師")
    assert made.project.answer(made.project.plan("delete", other["file"]), "delete")["ok"]
    assert made.project.names()["default"] == NAME


def test_the_window_says_which_pages_ask_it(made, monkeypatch, tmp_path):
    stage = tmp_path / "stage"
    stage.mkdir()
    pages = {"shop": f'agent.ask("hi", {{ agent: "{NAME}" }})', "plain": 'agent.ask("hi")', "orders": 'agent.ask("hi", { agent: who })'}
    for file, program in pages.items():
        (stage / f"{file}.html").write_text(f"<script>{program}</script>", encoding="utf-8")
    (stage / "pages.json").write_text(json.dumps([{"file": f"{file}.html", "title": title} for file, title in (
        ("shop", "點心店"), ("plain", "範例"), ("orders", "訂單"))]), encoding="utf-8")
    monkeypatch.setattr(server, "STAGE", stage)
    plan = made.ask()
    assert (plan["pages"], plan["unnamed"], plan["unclear"]) == (["點心店"], 1, ["訂單"])


def test_the_window_says_when_the_chat_on_the_right_is_with_it(made):
    assert this_computer().post("/api/chat/partner", json={"app_id": made.app}).status_code == 200
    assert made.ask()["is_partner"] is True
    assert made.press()["ok"]
    assert this_computer().get("/api/chat/partner").json()["partner"]["state"] == "gone"


# --- who may be deleted


def test_an_agent_without_a_record_has_no_button_and_the_entry_refuses(made):
    number, app = made.platform._do("POST", "/api/v1/spaces/2/agents", {}, {"name": "teacher"})[1]["id"], 81
    made.platform.apps[app]["parent_agent_id"] = number
    names = made.project.names()
    names["agents"].append({"name": "老師", "purpose": "", "app_id": app, "app_name": "quiz_teacher", "agent_id": number,
                            "agent_name": "teacher"})
    (made.project.root / "agents.json").write_text(json.dumps(names), encoding="utf-8")
    (made.project.root / "agents" / "new.md").write_text("---\n名字：新的\n用途：試\n---\n你好\n", encoding="utf-8")
    assert [button["do"] for name in ("老師", "新的") for button in row(name, check=False)["buttons"]].count("delete") == 0
    for given in ({"file": None, "name": "老師", "agent_id": number}, {"file": "new"}):
        result = made.nothing_changed(lambda: made.project.ask_window("window/plan", do="delete", **given))
        assert (result["ok"], result["code"]) == (False, "not_yours")


def test_a_half_made_agent_is_not_deleted(made):
    agent_files.put_work(server.this_place(), {"kind": "make", "file": made.file, "space_id": 2, "agent_id": None,
                                               "app_id": None, "platform_name": "x", "sent": made.record["sent"]})
    assert made.nothing_changed(made.ask)["code"] == "not_yours"


@pytest.mark.parametrize("change", ["broken", "gone"])
def test_an_agent_whose_file_is_broken_or_gone_can_be_deleted(made, change):
    made.path.write_text("---\n名字", encoding="utf-8") if change == "broken" else made.path.unlink()
    assert (row()["state"], made.buttons()) == ({"broken": "broken", "gone": "file_gone"}[change], ["刪除"])
    assert made.press()["ok"]
    assert made.number not in made.platform.agents and made.record is None
    assert [one["state"] for one in listed()["agents"] if not one["in_space"]] == (["broken"] if change == "broken" else [])
    assert all(one["buttons"] == [] for one in listed()["agents"])


def test_a_broken_record_stops_it(made):
    agent_files.record_path(made.project.root, made.file).write_text("{", encoding="utf-8")
    assert made.nothing_changed(made.ask)["code"] == "record_broken" and made.buttons() == []


def test_the_first_change_of_an_agent_of_a_member_asks_before(made):
    (made.project.root / ".vcstage" / "made-agents.json").unlink()
    plan = made.nothing_changed(made.ask)
    assert (plan["window"], plan["to_delete"]) == ("shared", True)
    assert made.nothing_changed(lambda: made.project.answer(plan, "own"))["code"] == "wrong_choice"
    assert made.nothing_changed(lambda: made.project.answer(plan, "delete"))["code"] == "wrong_choice"
    result = made.project.answer(plan, "share")
    assert (result["ok"], result["shared"]) == (True, True) and made.sent() == []
    assert made.ask()["window"] == "delete" and made.is_deleted(made.press())


# --- section 9.1: each check


def another(made, **fields):
    """An agent of somebody else in the Space."""
    number = max([*made.platform.agents, *made.platform.apps]) + 1
    made.platform.agents[number] = {"id": number, "name": f"other_{number}", "description": "", **fields}
    return number


def another_app(made, **fields):
    number = max([*made.platform.agents, *made.platform.apps]) + 1
    made.platform.apps[number] = {"id": number, "name": "group_app", **fields}


def app_of(made, **fields):
    made.platform.apps[made.app].update(fields)


def fails(made, method, path, status):
    made.platform.failures[method, path] = (status, {"detail": "no"})


def lost(made, path):
    made.platform.lose_answer = ("GET", path)


def custom_parts(*numbers):
    """The sub_agent of an agent of the type custom, as the platform says it: each part has its condition (VC-666)."""
    return [{"condition": f"review == '{number}'", "sub_agent_id": number} for number in numbers]


CHECKS = {
    # 3. the number and the name
    "another agent has the number": (lambda made: made.agent.update(name="other"), "other_agent"),
    "the agent cannot be read": (lambda made: fails(made, "GET", f"/agents/{made.number}", 500), "cannot_tell"),
    "no answer for the agent": (lambda made: lost(made, f"/agents/{made.number}"), "cannot_tell"),
    "this account cannot read the agent": (lambda made: fails(made, "GET", f"/agents/{made.number}", 403), "cannot_check"),
    # 4. its App
    "the App has another agent": (lambda made: app_of(made, parent_agent_id=another(made)), "app_has_others"),
    "another agent is in the App too": (lambda made: app_of(made, agents=[made.number, {"id": another(made)}]), "app_has_others"),
    "the App does not say its agents": (lambda made: app_of(made, agents=None), "cannot_tell"),
    "the App says them in an unknown way": (lambda made: app_of(made, agents=[{"who": 5}]), "cannot_tell"),
    "the App cannot be read": (lambda made: fails(made, "GET", f"/apps/{made.app}", 503), "cannot_tell"),
    "no answer for the App": (lambda made: lost(made, f"/apps/{made.app}"), "cannot_tell"),
    # 5. other Apps
    "another App has it": (lambda made: another_app(made, parent_agent_id=made.number), "used_by_others"),
    "the Apps cannot be read": (lambda made: fails(made, "GET", "/spaces/2/apps", 500), "cannot_tell"),
    "no answer for the Apps": (lambda made: lost(made, "/spaces/2/apps"), "cannot_tell"),
    # 6. other agents
    "a sub_agent": (lambda made: another(made, sub_agent=[made.number]), "used_by_others"),
    "a sub_agent as an object": (lambda made: another(made, sub_agent=[{"agent_id": made.number}]), "used_by_others"),
    "a part of a custom agent": (
        lambda made: another(made, type="custom", sub_agent=custom_parts(another(made), made.number)), "used_by_others"),
    "a part with a number of its own": (
        lambda made: another(made, type="custom", sub_agent=[{"id": 7, "sub_agent_id": made.number}]), "used_by_others"),
    "a custom agent does not say its part": (
        lambda made: another(made, type="custom", sub_agent=custom_parts(None)), "cannot_tell"),
    "a tool of another agent": (lambda made: another(made, tools={"agents": [{"id": made.number}]}), "used_by_others"),
    "an unknown sub_agent": (lambda made: another(made, sub_agent="104"), "cannot_tell"),
    "unknown tools": (lambda made: another(made, tools=["?"]), "cannot_tell"),
    "one agent has a 403": (lambda made: fails(made, "GET", f"/agents/{another(made)}", 403), "cannot_check"),
    "one agent cannot be read": (lambda made: fails(made, "GET", f"/agents/{another(made)}", 500), "cannot_tell"),
    "too many people use the platform": (lambda made: fails(made, "GET", f"/agents/{another(made)}", 429), "cannot_tell"),
    "the agents cannot be listed": (lambda made: fails(made, "GET", "/spaces/2/agents", 403), "cannot_check"),
    "no answer for the list of agents": (lambda made: lost(made, "/spaces/2/agents"), "cannot_tell"),
    "more than 200 agents": (lambda made: [another(made) for _ in range(200)], "cannot_check"),
    "the platform did not give all agents": (lambda made: setattr(made.platform, "agents_total", 5), "cannot_check"),
    "the login ended": (lambda made: fails(made, "GET", f"/agents/{another(made)}", 401), "login_ended"),
}


@pytest.mark.parametrize("change, code", CHECKS.values(), ids=CHECKS.keys())
def test_a_check_that_fails_deletes_nothing(made, change, code):
    """The first time before the window opens, and the second time after the press."""
    plan = made.ask()
    change(made)
    login = server.STATE.client
    for action in (lambda: made.project.answer(plan, "delete"), made.ask):
        server.STATE.client = login
        result = made.nothing_changed(action)
        assert (result["ok"], result["code"]) == (False, code), result
        assert made.works() == [] and "App" not in result["message"]


def test_a_check_names_who_uses_it(made):
    another(made, sub_agent=[made.number], name="class_helper")
    assert "class_helper" in made.ask()["message"]


def test_the_title_has_the_number_when_another_agent_has_the_same_name(made):
    assert made.ask()["number"] is None
    another(made, name=NAME)
    assert made.ask()["number"] == made.number


def test_an_agent_that_starts_to_use_it_during_the_checks_stops_it(made):
    """Somebody puts another agent into the App after the first look at it."""
    plan, seen = made.ask(), []

    def later(method, path, _body):
        if path.endswith("/spaces/2/agents"):
            app_of(made, agents=[made.number, 999])
            made.platform.agents[999] = {"id": 999, "name": "late", "description": ""}
            seen.append(path)
    made.platform.refuse = later
    assert made.press(plan)["code"] == "app_has_others" and seen
    assert made.sent() == [] and made.works() == []


def test_its_own_parts_in_the_app_do_not_stop_it_and_stay(made):
    small = another(made)
    middle = another(made, sub_agent=[{"id": small}])
    made.agent["sub_agent"] = [middle]
    app_of(made, agents=[made.number, middle, small])
    assert made.press()["ok"]
    assert {small, middle} <= set(made.platform.agents) and made.number not in made.platform.agents


def test_a_custom_agent_of_others_in_the_space_does_not_stop_it(made):
    """VC-666: with one in the Space, nobody could delete any agent."""
    group = another(made, type="custom", sub_agent=custom_parts(another(made), another(made)))
    assert made.is_deleted(made.press())
    assert group in made.platform.agents


def test_at_most_8_agents_are_read_at_the_same_time(made):
    numbers = [another(made) for _ in range(30)]
    now, most, lock, wait = [0], [0], threading.Lock(), threading.Event()

    def count(_method, path, _body):
        if path.rsplit("/", 1)[1] in map(str, numbers):
            with lock:
                now[0] += 1
                most[0] = max(most[0], now[0])
            wait.wait(0.02)
            with lock:
                now[0] -= 1
    made.platform.refuse = count
    assert made.ask()["ok"] and 1 < most[0] <= 8


# --- 2. it answers now


def is_running(made, plan):
    for action in (lambda: made.project.answer(plan, "delete"), made.ask):
        result = action()
        assert (result["code"], result["message"]) == ("chat_running", "它正在回答。請等它說完，再刪除。"), result
    assert made.sent() == [] and made.is_whole()


@pytest.mark.parametrize("entry, body", [("/api/chat", {"message": "你好", "reply_id": "r1"}),
                                         ("/api/chat", {"message": "你好", "test": True}),
                                         ("/api/agent/ask", {"question": "你好"})], ids=["chat", "test", "page"])
def test_it_is_not_deleted_while_it_answers(made, entry, body):
    this_computer().post("/api/chat/partner", json={"app_id": made.app})
    plan, failed = made.ask(), []

    def try_to_delete():
        try:
            is_running(made, plan)
        except BaseException as error:
            failed.append(error)
    made.platform.on_question = try_to_delete
    answer = this_computer().post(entry, json=body)
    assert answer.status_code == 200 and made.platform.questions and not failed, failed or answer.text
    made.platform.on_question = lambda: None
    assert made.is_deleted(made.press())   # the answer ended


def test_it_is_not_deleted_during_a_connection_test(made):
    this_computer().post("/api/chat/partner", json={"app_id": made.app})
    plan, results = made.ask(), []

    async def is_there():
        return False
    made.platform.on_question = lambda: results.append(made.press(plan))
    asyncio.run(server.ask_for_connection_test("你好", WaitingPage(is_there), lambda: None, lambda _item: None))
    assert [result["code"] for result in results] == ["chat_running"] and made.sent() == [] and made.is_whole()


def test_an_answer_of_another_agent_does_not_count(made):
    with server.ANSWERING.hold(2, 81):
        assert made.is_deleted(made.press())


# --- section 9.3: what fails


@pytest.mark.parametrize("status, code", [(403, "no_right"), (401, "login_ended"), (422, "refused"), (429, "too_many")])
def test_nothing_changes_when_the_platform_refuses_the_first_step(made, status, code):
    made.fails("detach", status, detail="no")
    result = made.press()
    assert (result["ok"], result["code"]) == (False, code)
    assert made.is_whole() and made.sent() == made.calls[:1] and made.record


def test_the_first_step_without_an_answer(made):
    """It worked, and only the answer did not arrive: VCStage looks, and goes on."""
    made.platform.lose_answer = made.path_of["detach"]
    assert made.is_deleted(made.press())


def test_the_first_step_that_did_not_arrive_can_go_on(made):
    made.platform.lose_request = made.path_of["detach"]
    result = made.press()
    assert (result["code"], result["retry"]) == ("not_sure", True)
    assert made.number in made.platform.agents and made.is_half()
    made.platform.lose_request = None
    assert made.ask()["goes_on"] is True and made.is_deleted(made.press())


def test_an_agent_that_somebody_uses_goes_back_into_its_app(made):
    with_images(made)
    made.fails("delete", 409, detail="in use")
    result = made.press()
    assert (result["code"], result["retry"]) == ("used_by_others", False)
    assert result["details"]["status"] == 409 and made.is_whole()
    assert made.platform.artifacts["first"] == ["artifact_e-1_1", "art"]
    assert made.sent()[-1] == ("POST", f"/api/v1/spaces/2/apps/{made.app}/attach_agent")
    assert row()["can_chat"] and "刪除" in made.buttons()


@pytest.mark.parametrize("status, code", [(500, "platform_error"), (403, "no_right")])
def test_another_error_of_the_delete_puts_it_back(made, status, code):
    made.fails("delete", status, detail="no")
    assert made.press()["code"] == code and made.is_whole()
    made.platform.failures.clear()
    assert made.is_deleted(made.press())


def test_the_delete_did_not_arrive(made):
    made.platform.lose_request = made.path_of["delete"]
    assert made.press()["code"] == "network" and made.is_whole()


@pytest.mark.parametrize("step", ["delete", "app"])
def test_a_delete_without_an_answer(made, step):
    made.platform.lose_answer = made.path_of[step]
    result = made.press()
    if step == "app":   # the agent is deleted, so only 繼續刪除 is left
        assert not result["ok"] and made.is_half(["繼續刪除"])
        made.platform.lose_answer = None
        result = made.press()
    assert made.is_deleted(result)


def half(made):
    """The agent is out of its App, and could not go back."""
    made.fails("delete", 409)
    made.platform.failures["POST", "/attach_agent"] = (500, {"detail": "no"})
    result = made.press()
    assert (result["code"], result["message"], result["details"]["status"]) == (
        "half_deleted", "沒有刪掉，但是它現在不能聊天。請按「繼續刪除」，或按「接回去」。", 500)
    made.platform.failures.clear()
    assert made.is_half() and made.number in made.platform.agents


@pytest.mark.parametrize("silent", [False, True], ids=["empty list", "no field"])
def test_a_failed_way_back_has_both_buttons_and_the_delete_goes_on(made, silent):
    half(made)
    if silent:   # the platform leaves out the field when the App has no agent
        made.platform.apps[made.app]["agents"] = None
    plan = made.ask()
    assert (plan["window"], plan["goes_on"], plan["gone"]) == ("delete", True, False)
    assert made.is_deleted(made.press(plan))


def test_a_failed_way_back_can_be_put_back_later(made):
    half(made)
    plan = made.project.plan("send", made.file)
    assert (plan["window"], plan["name"]) == ("put_back", NAME)
    result = made.project.answer(plan, "put_back")
    assert result["ok"] and made.is_whole() and row()["can_chat"]
    assert made.record["agent_id"] == made.number and made.project.names()["default"] == NAME


def test_the_way_back_fails_again(made):
    half(made)
    made.platform.failures["POST", "/attach_agent"] = (500, {})
    assert made.put_back()["code"] == "half_deleted" and made.is_half()


def test_the_way_back_without_an_answer(made):
    half(made)
    made.platform.lose_answer = ("POST", "/attach_agent")
    assert made.put_back()["ok"] and made.is_whole()


def test_the_checks_count_again_when_the_delete_goes_on(made):
    half(made)
    plan = made.ask()
    another(made, sub_agent=[made.number])
    count = len(made.sent())
    for result in (made.press(plan), made.ask()):
        assert result["code"] == "used_by_others"
    assert len(made.sent()) == count and made.is_half()


def test_somebody_else_uses_the_app_since_then(made):
    half(made)
    app_of(made, parent_agent_id=another(made))
    result = made.put_back()
    assert result["code"] == "half_deleted" and made.is_half()
    assert made.press()["ok"]
    assert made.app in made.platform.apps and made.number not in made.platform.agents and made.record is None


def test_nobody_else_starts_a_work_with_a_half_deleted_agent(made):
    half(made)
    result = made.project.plan("edit", made.file)
    assert (result["code"], "繼續刪除" in result["message"]) == ("half_deleted", True)


def test_a_half_update_comes_back_when_the_delete_fails(made):
    made.platform.failures["PUT", f"/agents/{made.number}"] = (500, {})
    made.save(**NEW)
    assert row()["state"] == "half_updated"
    made.fails("delete", 409)
    assert made.press()["code"] == "used_by_others"
    assert row()["state"] == "half_updated" and made.works()[0]["kind"] == "update"
    made.platform.failures.clear()
    assert made.is_updated(made.again())


@pytest.mark.parametrize("status", [401, 500])
def test_a_break_after_the_agent_is_deleted(made, status):
    login = server.STATE.client
    made.fails("app", status, detail="no")
    result = made.press()
    assert (result["ok"], result["code"]) == (False, {401: "login_ended", 500: "platform_error"}[status])
    assert "已經刪掉了" in result["message"] and "繼續刪除" in result["message"]
    server.STATE.client = login
    assert made.number not in made.platform.agents and made.is_half(["繼續刪除"])
    assert made.project.plan("send", made.file)["window"] == "delete"   # nothing to put back
    made.platform.failures.clear()
    plan = made.ask()
    assert (plan["gone"], plan["goes_on"]) == (True, True) and made.is_deleted(made.press(plan))


def test_a_login_that_ends_between_the_steps(made):
    login = server.STATE.client
    made.fails("delete", 401)
    assert made.press()["code"] == "login_ended" and server.STATE.client is None
    server.STATE.client = login
    made.platform.failures.clear()
    assert made.is_half() and made.is_deleted(made.press())


FILES = {"the list": "shell.agent_list.update", "the record": "shell.agent_files.delete_record",
         "made-agents.json": "shell.agent_files.forget_made", "the work": "shell.agent_files.remove_work"}


@pytest.mark.parametrize("function", FILES.values(), ids=FILES.keys())
def test_a_file_that_nobody_can_write(made, function):
    def closed(*_args):
        raise PermissionError(13, "closed", str(made.project.root / "agents.json"))
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(function, closed)
        result = made.press()
    assert (result["code"], result["retry"]) == ("not_written", True) and "已經刪掉了" in result["message"]
    assert made.is_half(["繼續刪除"])
    assert made.is_deleted(made.press())


@pytest.mark.parametrize("stop_at", ["take_out", "delete_agent", "clean_up", "delete_app", "clean_files"])
def test_vcstage_stops_before_a_step_and_the_delete_goes_on(made, stop_at):
    """As when the computer goes off: no code of VCStage runs any more."""
    with_images(made)

    class PowerOff(BaseException):
        pass

    def off(*_args):
        raise PowerOff
    plan = made.ask()
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(f"shell.agent_delete.{stop_at}", off)
        with pytest.raises(PowerOff):
            server.STATE.agents.answer(plan["plan_id"], "delete", {})
    assert made.is_half() if stop_at in ("take_out", "delete_agent") else made.is_half(["繼續刪除"])
    assert made.is_deleted(made.press())
    assert made.platform.artifacts["first"] == ["art"]


# --- the App of the agent is not one that VCStage made: it stays, with its chats


def move(made, name="my_quiz"):
    """The student puts the agent into an App of their own, in Agent Builder."""
    del made.platform.apps[made.app]["parent_agent_id"]
    made.platform.apps[900] = {"id": 900, "name": name, "parent_agent_id": made.number}


def learn(made, how):
    """VCStage finds out which App the agent has now."""
    if how == "an update":
        result = made.save(**NEW)
    else:
        made.platform.failures["sessions"] = (404, {})
        result = made.project.answer(made.project.plan("send", made.file), "repair")
        made.platform.failures.clear()
    assert result["ok"] and made.record["app_id"] == 900 == made.project.names()["agents"][0]["app_id"]


def only_the_agent_is_gone(made, result):
    assert result["ok"], result
    assert made.number not in made.platform.agents and made.app in made.platform.apps   # nobody deletes the old one either
    assert "parent_agent_id" not in made.platform.apps[900]
    assert [path for method, path in made.sent() if method == "DELETE"] == [f"/api/v1/spaces/2/agents/{made.number}"]
    [note] = result["notes"]
    assert "聊天項目" in note and "留" in note and made.platform.apps[900]["name"] in note and "App" not in note
    assert made.record is None and made.works() == [] and made.project.names()["agents"] == []
    return True


@pytest.mark.parametrize("how", ["an update", "a repair"])
def test_an_app_that_the_student_made_stays_when_the_agent_is_deleted(made, how):
    move(made)
    learn(made, how)
    assert made.project.names()["agents"][0]["app_name"] == "my_quiz"
    assert this_computer().post("/api/chat/partner", json={"app_id": 900}).status_code == 200
    assert this_computer().get("/api/chat/partner").json()["partner"]["app_id"] == 900
    assert "配司康" in this_computer().post("/api/chat", json={"message": "你好"}).text
    made.platform.sent.clear()
    assert only_the_agent_is_gone(made, made.press())


@pytest.mark.parametrize("name", ["my_quiz", "pirate_homework", "other_k3f9_aaaa1111"])
def test_a_record_that_has_the_name_of_an_app_of_the_student_is_not_certain(made, name):
    """An older VCStage wrote the name of each App there."""
    move(made, name)
    agent_files.write_record(made.project.root, made.file, {**made.record, "app_id": 900, "app_name": name})
    assert only_the_agent_is_gone(made, made.press())


def test_an_app_of_the_student_stays_when_the_delete_goes_on(made):
    move(made)
    learn(made, "an update")
    made.platform.failures["DELETE", f"/agents/{made.number}"] = (401, {})
    login = server.STATE.client
    assert made.press()["code"] == "login_ended"
    server.STATE.client = login
    made.platform.failures.clear()
    made.platform.sent.clear()
    assert only_the_agent_is_gone(made, made.press())


def test_an_app_of_the_student_gets_the_agent_back(made):
    move(made)
    learn(made, "an update")
    made.platform.failures["DELETE", f"/agents/{made.number}"] = (500, {})
    assert not made.press()["ok"]
    assert made.platform.apps[900]["parent_agent_id"] == made.number and made.works() == []


def test_the_app_of_vcstage_is_deleted_when_the_agent_comes_back_to_it(made):
    move(made)
    learn(made, "an update")
    del made.platform.apps[900]
    made.platform.apps[made.app]["parent_agent_id"] = made.number
    assert made.save(**{**NEW, "purpose": "again"})["ok"]
    assert made.is_deleted(made.press())


# --- after an interrupted 修好它


def interrupted_repair(made, how):
    """修好它 made a new App, and then it stopped."""
    del made.platform.apps[made.app]
    made.platform.failures["sessions"] = (404, {})
    plan = made.project.plan("send", made.file)
    if how == "no answer for the App":
        made.platform.lose_answer = ("POST", "/apps")
        made.platform.refuse = lambda method, path, body: (500, {}) if method == "GET" and any(
            one[1].endswith("/apps") for one in made.platform.sent) else None
    elif how == "before the attach":
        made.platform.failures["POST", "/attach_agent"] = (500, {})
    else:
        made.platform.lose_answer = ("POST", "/attach_agent")
        made.platform.refuse = lambda method, path, body: (500, {}) if method == "GET" and any(
            one[1].endswith("/attach_agent") for one in made.platform.sent) else None
    assert not made.project.answer(plan, "repair")["ok"]
    made.platform.lose_answer, made.platform.refuse = None, lambda method, path, body: None
    made.platform.failures.clear()
    made.platform.sent.clear()
    [number] = [app for app in made.platform.apps if app != 81]
    assert [work["kind"] for work in made.works()] == ["prepare"]
    assert (made.platform.apps[number].get("parent_agent_id") is not None) is (how == "after the attach")
    return number


@pytest.mark.parametrize("how", ["no answer for the App", "before the attach", "after the attach"])
def test_the_app_of_an_interrupted_repair_goes_away_with_the_agent(made, monkeypatch, how):
    monkeypatch.setattr(server.STATE.agents, "_sleep", lambda _seconds: None)
    number = interrupted_repair(made, how)
    result = made.press()
    assert made.is_deleted(result) and number not in made.platform.apps and result["notes"] == []


@pytest.mark.parametrize("change", ["another agent", "another name"])
def test_an_app_of_an_interrupted_repair_that_is_not_certain_stays(made, change):
    number = interrupted_repair(made, "before the attach")
    made.platform.apps[number].update({"parent_agent_id": another(made)} if change == "another agent" else {"name": "mine"})
    result = made.press()
    assert result["ok"] and number in made.platform.apps and made.works() == [] and "留" in result["notes"][0]


# --- the platform does not have it any more


def test_an_agent_that_is_gone_is_only_taken_out_of_the_project(made):
    del made.platform.agents[made.number]
    app_of(made, parent_agent_id=None)
    assert (row()["state"], made.buttons()) == ("gone", ["重新建立", "刪除"])
    plan = made.nothing_changed(made.ask)
    assert (plan["window"], plan["gone"]) == ("delete", True)
    assert made.is_deleted(made.press(plan)) and made.sent() == made.calls[2:]


def test_an_app_with_another_agent_or_another_name_stays(made):
    del made.platform.agents[made.number]
    app_of(made, parent_agent_id=another(made))
    result = made.press()
    assert result["ok"] and "留著" in result["notes"][0] and made.app in made.platform.apps and made.sent() == []


def test_an_app_with_another_name_stays(made):
    del made.platform.agents[made.number]
    app_of(made, parent_agent_id=None, name="somebody_else")
    result = made.press()
    assert result["ok"] and made.app in made.platform.apps and "聊天項目「somebody_else」" in result["notes"][0]


def test_an_agent_that_goes_away_while_the_window_is_open(made):
    plan = made.ask()
    del made.platform.agents[made.number]
    result = made.nothing_changed(lambda: made.press(plan))
    assert (result["code"], result["plan"]["gone"]) == ("gone", True)
    assert made.is_deleted(made.press(result["plan"]))


def test_an_agent_that_comes_back_is_not_deleted_by_the_other_window(made):
    agent = made.platform.agents.pop(made.number)
    plan = made.ask()
    made.platform.agents[made.number] = agent
    assert made.nothing_changed(lambda: made.press(plan))["code"] == "plan_old" and made.is_whole()


def test_a_second_press_does_nothing(made):
    plan = made.ask()
    made.press(plan)
    count = len(made.sent())
    assert not made.press(plan)["ok"] and len(made.sent()) == count


def test_a_hint_of_a_page_has_no_delete_button(made):
    made.write(**NEW)
    one = project_agents_list.read_rows(server.this_place(), server.read_agents())[0]
    assert [button["do"] for button in one.shown()["buttons"]] == ["send", "edit", "delete"]
    assert [button["do"] for button in page_hint.of_row("", one, "changed")["buttons"]] == ["send"]


def test_the_whole_way_in_mock_mode(project, monkeypatch):  # noqa: F811
    client = MockClient(server.STATE.client.base)
    client.login("student@example.com", "x")
    monkeypatch.setattr(server.STATE, "client", client)
    made, other = project.make(space_id=1), project.make(space_id=1, name="出題老師")
    assert project.answer(project.plan("delete", made["file"]), "delete")["ok"]
    assert list(client.made.agents) == [other["agent_id"]] and list(client.made.apps) == [other["app_id"]]
    new = project.answer(project.plan("send", made["file"]), "send")
    assert new["ok"], new
    assert len({made["agent_id"], made["app_id"], other["agent_id"], other["app_id"], new["agent_id"]}) == 5
