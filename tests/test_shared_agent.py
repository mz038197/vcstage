"""The first change of an agent that somebody else made, 重新建立, 修好它 and 接上 (docs/design/make-agent.md, sections
2.6, 3.1, 6.3, 7.3, 7.5 and 7.7), through the port of the window and the list."""

import json

import pytest
from clients import this_computer
from test_agent_versions import MEMBER, MadeWithTools
from test_edit_agent import NEW
from window_project import FIELDS, folder, listed, platform, project, row  # noqa: F401 (fixtures)

from shell import agent_files, project_agents, server

NAME, ALL = "海盜店長", "vans-mcp 全部"
POSTS = [("POST", "/agents"), ("POST", "/apps"), ("POST", "/attach_agent")]


class Shared(MadeWithTools):
    """One agent of this project. forget(): another computer made it."""

    def __init__(self, project, platform):  # noqa: F811
        super().__init__(project, platform)
        self.app = self.record["app_id"]

    def forget(self):
        (self.project.root / ".vcstage" / "made-agents.json").unlink()

    def send(self):
        return self.project.plan("send", self.file)

    def press(self, plan, choice, **given):
        return self.project.answer(plan, choice, **given)

    def shows(self, plan, window):
        assert (plan["ok"], plan.get("window")) == (True, window), plan
        return True

    def buttons(self, check=True):
        return [button["text"] for button in row(check=check)["buttons"]]

    def apps_of(self, number):
        return [app["id"] for app in self.platform.apps.values() if app.get("parent_agent_id") == number]

    def is_new(self, result, app=None):
        """There is exactly one new agent, and the project uses it. app: the old App that it got, or None for a new one."""
        assert result["ok"], result
        number = result["agent_id"]
        assert [other for other in self.platform.agents if other > self.number and other != self.app] == [number]
        assert self.apps_of(number) == [result["app_id"]]
        assert (result["app_id"] == app) if app else (result["app_id"] not in (self.app, 81))
        assert len(self.platform.apps) <= 3   # the App 81 of the platform, the old one and one new one
        assert (self.record["agent_id"], self.record["app_id"]) == (number, result["app_id"])
        [entry] = self.project.names()["agents"]
        assert (entry["name"], entry["agent_id"], entry["app_id"]) == (NAME, number, result["app_id"])
        assert self.project.names()["default"] == NAME
        assert agent_files.all_work(server.this_place()) == []
        assert (row()["state"], row()["can_chat"]) == ("latest", True)
        assert self.shows(self.plan(), "edit")   # this computer remembers it
        return True


@pytest.fixture
def made(project, platform):  # noqa: F811
    platform.mcp_servers = [{"id": 3, "mcp_name": "vans-mcp", "url": "https://mcp.vanscoding.com/mcp"}]
    platform.mcp_tools = {3: ["list_my_tools", "use_my_tool", "calendar"]}
    platform.connected_mcps = {3}
    return Shared(project, platform)


@pytest.fixture
def shared(made):
    made.forget()
    return made


def old_agent(made):
    return json.dumps([made.platform.agents[made.number], made.platform.apps[made.app]])


# --- the first change


CHANGES = {
    "修改": (lambda made: None, "edit"),
    "看差別並更新": (lambda made: made.write(**NEW), "send"),
    "看差別": (lambda made: made.agent.update(instruction=MEMBER), "send"),
    "接上工具": (lambda made: tools_wait(made), "send"),
    "修好它": (lambda made: made.platform.apps.pop(made.app), "send"),
}


def tools_wait(made):
    record = {**made.record, "tools_waiting": True, "mcp_id": None, "tool_names": [], "made_mcp_entry": False,
              "first_tools": "waiting"}
    agent_files.write_record(made.project.root, made.file, record)
    made.agent["tools"] = {}


@pytest.mark.parametrize("button, change, do", [(button, *rest) for button, rest in CHANGES.items()], ids=CHANGES.keys())
def test_each_change_asks_first_and_changes_nothing(shared, button, change, do):
    change(shared)
    if button == "修好它":
        shared.platform.failures["sessions"] = (404, {})
    assert button in shared.buttons()
    plan = shared.nothing_changed(lambda: shared.project.plan(do, shared.file))
    assert shared.shows(plan, "shared") and plan["name"] == NAME
    for choice in ("save", "send", "use_project", "go_on", "repair"):
        assert shared.nothing_changed(lambda: shared.press(plan, choice))["code"] == "wrong_choice"

    result = shared.press(plan, "share")
    assert (result["ok"], result["shared"], result["name"], result["app_id"]) == (True, True, NAME, shared.app)
    assert shared.platform.sent == []
    assert shared.project.plan(do, shared.file)["window"] == {
        "修改": "edit", "看差別並更新": "review", "看差別": "different", "接上工具": "connect", "修好它": "repair"}[button]


def test_the_chat_and_a_page_do_not_ask(shared):
    assert row()["can_chat"] and row()["state"] == "latest"
    assert server.agent_for_question(server.read_agents(), NAME)[2] == shared.app
    assert this_computer().post("/api/chat/partner", json={"app_id": shared.app}).status_code == 200


def test_the_same_agent_is_updated_after_the_choice_and_nobody_asks_again(shared):
    files = shared.project.files()
    shared.press(shared.plan(), "share")
    assert {path for path, data in shared.project.files().items() if files.get(path) != data} == {".vcstage/made-agents.json"}
    assert shared.is_updated(shared.save(**NEW)) and len(shared.platform.agents) == 1
    assert shared.shows(shared.plan(), "edit")


def test_another_account_and_a_copied_folder_ask_again(shared, monkeypatch):
    shared.press(shared.plan(), "share")
    monkeypatch.setattr(server.STATE.client, "email", "other@example.com")
    assert shared.shows(shared.plan(), "shared")
    monkeypatch.setattr(server.STATE.client, "email", "student@example.com")
    path = shared.project.root / ".vcstage" / "made-agents.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    data["agents"][0]["folder"] += "-copy"
    path.write_text(json.dumps(data), encoding="utf-8")
    assert shared.shows(shared.plan(), "shared")


def test_a_record_of_another_agent_asks_again_and_the_work_of_before_is_gone(made):
    made.platform.failures["PUT", f"/agents/{made.number}"] = (500, {})
    made.save(**NEW)
    made.platform.failures.clear()
    other = {**made.agent, "id": 300, "name": "pirate_aaaa1111"}
    made.platform.agents[300], made.platform.apps[301] = other, {"id": 301, "name": "x", "parent_agent_id": 300}
    record = {**made.record, "agent_id": 300, "app_id": 301, "platform_name": other["name"]}
    agent_files.write_record(made.project.root, made.file, record)
    names = made.project.names()
    names["agents"][0].update(agent_id=300, app_id=301)
    (made.project.root / "agents.json").write_text(json.dumps(names), encoding="utf-8")
    plan = made.plan()
    assert made.shows(plan, "shared")
    assert made.press(plan, "share")["agent_id"] == 300
    assert agent_files.all_work(server.this_place()) == [] and made.shows(made.send(), "review")


def test_an_agent_of_ones_own_takes_the_place_of_the_old_one(shared):
    before, text = old_agent(shared), shared.path.read_bytes()
    plan = shared.plan()
    result = shared.press(plan, "own")
    assert result["kind"] == "make" and shared.is_new(result)
    assert old_agent(shared) == before and shared.path.read_bytes() == text
    assert not any(method == "PUT" and path.endswith(f"/{shared.number}") for method, path, _ in shared.platform.sent)
    shared.platform.sent.clear()
    assert shared.nothing_changed(lambda: shared.press(plan, "own"))["code"] == "plan_old"   # a second press
    assert shared.nothing_changed(lambda: shared.press(plan, "share"))["code"] == "plan_old"


def test_an_agent_of_ones_own_has_the_content_of_the_file(shared):
    shared.write(**NEW)
    result = shared.press(shared.send(), "own")
    assert result["ok"] and shared.platform.agents[result["agent_id"]]["instruction"] == NEW["personality"]
    assert shared.agent["instruction"] == FIELDS["personality"] and shared.is_new(result)


def test_all_tools_without_an_answer_make_nothing(shared):
    shared.write(tools=ALL)
    shared.platform.failures["GET", "/tools"] = (500, {})
    plan = shared.send()
    result = shared.nothing_changed(lambda: shared.press(plan, "own"))
    assert result["code"] == "tools_unreachable" and "saved" not in result


def test_the_window_does_not_stay_when_the_agent_goes_away(shared):
    plan = shared.plan()
    shared.platform.agents.clear()
    result = shared.nothing_changed(lambda: shared.press(plan, "share"))
    assert (result["code"], result["plan"]["window"]) == ("gone", "again")


# --- 重新建立 and 建立新的


def take_away(made, app="gone"):
    """The agent is gone. app: what happened to its App."""
    del made.platform.agents[made.number]
    if app == "gone":
        del made.platform.apps[made.app]
        made.platform.failures["sessions"] = (404, {})
    elif app == "free":
        del made.platform.apps[made.app]["parent_agent_id"]
    else:
        made.platform.apps[made.app]["parent_agent_id"] = 88


@pytest.mark.parametrize("app", ["gone", "free", "of another agent"])
@pytest.mark.parametrize("known", [True, False])
def test_a_gone_agent_is_made_again(made, app, known):
    """Without the choice of section 7.3, because there is nothing to share."""
    if not known:
        made.forget()
    take_away(made, app)
    old_app = json.dumps(made.platform.apps.get(made.app))
    assert (row()["state"], made.buttons(), row()["can_chat"]) == ("gone", ["重新建立", "刪除"], False)
    plan = made.nothing_changed(made.send)
    assert made.shows(plan, "again") and (plan["name"], plan["other"]) == (NAME, False)
    result = made.press(plan, "again")
    made.platform.failures.clear()
    assert made.is_new(result, app=made.app if app == "free" else None)
    if app == "of another agent":
        assert json.dumps(made.platform.apps[made.app]) == old_app
    made.platform.sent.clear()
    assert made.nothing_changed(lambda: made.press(plan, "again"))["code"] == "plan_old"


def partner():
    return this_computer().get("/api/chat/partner").json()["partner"]


@pytest.mark.parametrize("app", ["gone", "free"])
@pytest.mark.parametrize("stops", [False, True])
def test_the_chat_follows_the_agent_that_is_made_again(made, app, stops):
    this_computer().post("/api/chat/partner", json={"app_id": made.app})
    take_away(made, app)
    if stops:
        made.platform.failures[POSTS[2]] = (500, {})
    result = made.press(made.send(), "again")
    if stops:
        assert not result["ok"] and partner()["agent_id"] == made.number
        made.platform.failures.clear()
        result = made.project.resume(made.file)
    assert result["ok"], result
    assert partner() == {"name": NAME, "agent_id": result["agent_id"], "app_id": result["app_id"], "state": "ok"}


def test_the_chat_stays_with_another_agent_when_one_is_made_again(made):
    made.platform.agents[88] = {"id": 88, "name": "quiz", "type": "llm", "description": ""}
    made.platform.apps[1088] = {"id": 1088, "name": "quiz", "parent_agent_id": 88}
    this_computer().post("/api/chat/partner", json={"in_space": True, "agent_id": 88})
    take_away(made)
    assert made.press(made.send(), "again")["ok"]
    assert (partner()["agent_id"], partner()["state"]) == (88, "ok")


def test_the_chat_stays_with_the_shared_agent_after_an_own_one(shared):
    this_computer().post("/api/chat/partner", json={"app_id": shared.app})
    result = shared.press(shared.plan(), "own")
    assert (partner()["agent_id"], partner()["app_id"], partner()["state"]) == (shared.number, shared.app, "replaced")
    assert partner()["new"]["app_id"] == result["app_id"]


def test_another_agent_with_the_number_stays_as_it_is(made):
    made.agent.update(name="somebody_else")
    before = old_agent(made)
    assert (row()["state"], made.buttons()) == ("other_agent", ["建立新的"])
    plan = made.nothing_changed(made.send)
    assert made.shows(plan, "again") and plan["other"]
    assert made.is_new(made.press(plan, "again")) and old_agent(made) == before


@pytest.mark.parametrize("code", ["gone", "other_agent"])
def test_an_app_with_the_same_number_and_another_name_is_not_used(made, code):
    """Another platform or somebody else can have this number."""
    if code == "gone":
        take_away(made, "free")
    else:
        made.agent.update(name="somebody_else")
        del made.platform.apps[made.app]["parent_agent_id"]
    made.platform.apps[made.app]["name"] = "app_of_a_stranger"
    before = json.dumps(made.platform.apps[made.app])
    plan = made.send()
    assert plan["other"] is (code == "other_agent")
    assert made.is_new(made.press(plan, "again")) and json.dumps(made.platform.apps[made.app]) == before


def test_an_agent_that_is_back_is_not_made_again(made):
    agent = made.agent
    take_away(made, "of another agent")
    plan = made.send()
    made.platform.agents[made.number], made.platform.apps[made.app]["parent_agent_id"] = agent, made.number
    assert made.nothing_changed(lambda: made.press(plan, "again"))["code"] == "plan_old"
    assert made.shows(made.send(), "equal")


def test_the_words_of_the_student_go_into_the_new_agent(made):
    plan = made.plan()
    take_away(made)
    result = made.nothing_changed(lambda: made.save(plan, **NEW))
    assert (result["code"], result["plan"]["window"]) == ("gone", "again") and "saved" not in result
    result = made.press(result["plan"], "again", fields={**FIELDS, **NEW})
    assert result["ok"] and made.text().personality == NEW["personality"]
    assert made.platform.agents[result["agent_id"]]["instruction"] == NEW["personality"]


def test_again_after_a_half_done_update_does_not_keep_the_old_work(made):
    made.platform.failures["PUT", f"/agents/{made.number}"] = (500, {})
    made.save(**NEW)
    made.platform.failures.clear()
    old = made.send()
    take_away(made, "of another agent")
    result = made.press(old, "go_on")
    assert (result["code"], result["plan"]["window"]) == ("gone", "again")
    assert made.is_new(made.press(result["plan"], "again"))


def test_a_copy_without_a_record_in_the_project_is_forgotten(made):
    """A member deleted the agent, and git took the 建立記錄 and the entry away."""
    agent_files.record_path(made.project.root, made.file).unlink()
    (made.project.root / "agents.json").write_text('{"space_id": 2, "default": "", "agents": []}', encoding="utf-8")
    assert row()["state"] == "not_listed"   # the agent is still there
    take_away(made)
    assert (row()["state"], made.buttons(), row()["can_chat"]) == ("not_sent", ["看內容並建立"], False)
    plan = made.nothing_changed(made.send)
    assert (plan["window"], plan["kind"], plan["before"]) == ("review", "make", None)
    result = made.press(plan, "send")
    assert result["ok"] and len(made.platform.agents) == 1 and made.record["agent_id"] == result["agent_id"]


# --- 建立自己的 and 重新建立 after an interruption


def again_or_own(made, choice):
    if choice == "own":
        made.forget()
        return made.press(made.plan(), "own")
    take_away(made, "free" if choice == "again with the old App" else "of another agent")
    return made.press(made.send(), "again")


CHOICES = ["own", "again", "again with the old App"]
BREAKS = [(call, how) for call in POSTS for how in ("lose_answer", "lose_request", "500")]


@pytest.mark.parametrize("choice", CHOICES)
@pytest.mark.parametrize("call, how", BREAKS, ids=[f"{call[1]} {how}" for call, how in BREAKS])
def test_an_interruption_makes_one_agent_and_one_app(made, monkeypatch, choice, call, how):
    monkeypatch.setattr(server.STATE.agents, "_sleep", lambda _seconds: None)
    if how == "500":
        made.platform.failures[call] = (500, {})
    else:
        setattr(made.platform, how, call)
    old = made.record
    result = again_or_own(made, choice)
    if not result["ok"]:
        assert (result["saved"], result["file"]) == (True, made.file)
        assert made.record == old   # the project uses the old one until the new one is ready
        assert (row(check=False)["state"], made.buttons(check=False)) == ("half", ["繼續"])
        made.platform.failures.clear()
        made.platform.lose_answer = made.platform.lose_request = None
        result = made.project.resume(made.file)
    made.platform.lose_answer = None
    assert made.is_new(result, app=made.app if choice == "again with the old App" else None)


@pytest.mark.parametrize("part", ["write_record", "put_made"])
def test_a_file_that_cannot_be_written_is_written_later(shared, monkeypatch, part):
    plan = shared.plan()

    def refuse(*_args):
        raise PermissionError(13, "in use", "x.json.tmp")
    with monkeypatch.context() as patch:
        patch.setattr(agent_files, part, refuse)
        result = shared.press(plan, "own")
    assert (result["code"], result["saved"]) == ("not_written", True)
    assert shared.is_new(shared.project.resume(shared.file))


def test_an_old_app_that_another_agent_gets_in_the_middle_is_left_alone(made):
    made.platform.failures[POSTS[2]] = (500, {})
    again_or_own(made, "again with the old App")
    made.platform.failures.clear()
    made.platform.apps[made.app]["parent_agent_id"] = 88
    assert made.is_new(made.project.resume(made.file))
    assert made.platform.apps[made.app]["parent_agent_id"] == 88


def test_another_name_during_a_half_done_work_is_the_name_of_the_new_agent(shared):
    shared.platform.lose_request = POSTS[0]
    shared.platform.failures[POSTS[0]] = (500, {})
    shared.press(shared.plan(), "own")
    shared.platform.failures.clear()
    shared.platform.lose_request = None
    work = agent_files.find_work(server.this_place(), shared.file)
    agent_files.put_work(server.this_place(), {**work, "agent_asked": False})
    shared.write(name="海盜船長")
    result = shared.project.resume(shared.file)
    [entry] = shared.project.names()["agents"]
    assert (entry["agent_id"], entry["name"], entry["other_names"]) == (result["agent_id"], "海盜船長", [NAME])
    assert shared.project.names()["default"] == "海盜船長"


# --- 修好它


def break_app(made, how="gone"):
    if how == "gone":
        made.platform.apps.pop(made.app)
        made.platform.failures["sessions"] = (404, {})
    elif how == "free":
        del made.platform.apps[made.app]["parent_agent_id"]
    else:
        made.platform.apps[made.app]["parent_agent_id"] = 88


def is_repaired(made, result, app):
    made.platform.failures.clear()
    assert result["ok"], result
    assert (result["agent_id"], result["app_id"], made.record["app_id"]) == (made.number, app, app)
    assert made.apps_of(made.number) == [app] and list(made.platform.agents) == [made.number]
    [entry] = made.project.names()["agents"]
    assert (entry["agent_id"], entry["app_id"], entry["app_name"]) == (made.number, app, made.platform.apps[app]["name"])
    assert agent_files.all_work(server.this_place()) == []
    assert not any(method == "PUT" for method, _, _ in made.platform.sent)   # the agent did not change
    assert (row()["state"], row()["can_chat"]) == ("latest", True)
    return True


@pytest.mark.parametrize("how", ["gone", "of another agent"])
def test_a_new_app_only_after_the_student_agrees(made, how):
    break_app(made, how)
    old_app = json.dumps(made.platform.apps.get(made.app))
    assert (row()["state"], made.buttons(), row()["can_chat"]) == ("app_gone", ["修好它", "刪除"], False)
    plan = made.nothing_changed(made.send)
    assert made.shows(plan, "repair") and plan["app_name"].startswith(made.record["platform_name"]) and not plan["again"]
    result = made.press(plan, "repair")
    assert is_repaired(made, result, max(made.platform.apps)) and "以前的對話看不到了。" in result["notes"]
    assert made.platform.apps[result["app_id"]]["name"] == plan["app_name"] == made.record["app_name"]
    assert json.dumps(made.platform.apps.get(made.app)) == old_app


def test_the_app_of_a_member_is_used(made):
    break_app(made)
    made.platform.apps[200] = {"id": 200, "name": "of_a_member", "parent_agent_id": made.number}
    plan = made.nothing_changed(made.send)
    assert made.shows(plan, "repair") and (plan["app_name"], plan["again"]) == (None, False)
    assert is_repaired(made, made.press(plan, "repair"), 200) and made.platform.sent == []


def test_a_member_who_is_faster_than_the_press(made):
    break_app(made)
    plan = made.send()
    made.platform.apps[200] = {"id": 200, "name": "of_a_member", "parent_agent_id": made.number}
    assert is_repaired(made, made.press(plan, "repair"), 200) and made.platform.sent == []


def test_an_app_without_an_agent_gets_it_back(made):
    break_app(made, "free")
    plan = made.nothing_changed(made.send)
    assert (plan["window"], plan["app_name"], plan["again"]) == ("repair", None, True)
    result = made.press(plan, "repair")
    assert is_repaired(made, result, made.app) and result["notes"] == []


def test_a_free_app_with_another_name_does_not_get_the_agent(made):
    break_app(made, "free")
    made.platform.apps[made.app]["name"] = "app_of_a_stranger"
    plan = made.nothing_changed(made.send)
    assert (plan["window"], plan["again"]) == ("repair", False) and plan["app_name"]
    assert is_repaired(made, made.press(plan, "repair"), max(made.platform.apps))
    assert "parent_agent_id" not in made.platform.apps[made.app]


def test_the_app_of_an_interrupted_repair_that_got_another_agent_is_left_alone(made):
    break_app(made)
    made.platform.failures["POST", "/attach_agent"] = (500, {})
    assert not made.press(made.send(), "repair")["ok"]
    made.platform.failures.pop(("POST", "/attach_agent"))
    [first] = [number for number in made.platform.apps if number != 81]
    made.platform.apps[first]["parent_agent_id"] = 88
    before = json.dumps(made.platform.apps[first])
    result = made.press(made.send(), "repair")
    assert json.dumps(made.platform.apps[first]) == before
    assert is_repaired(made, result, max(made.platform.apps)) and result["app_id"] != first


def test_an_app_that_goes_away_before_the_press_needs_a_new_answer(made):
    break_app(made, "free")
    plan = made.send()
    break_app(made)
    assert made.nothing_changed(lambda: made.press(plan, "repair"))["code"] == "plan_old"


@pytest.mark.parametrize("call", POSTS[1:], ids=["/apps", "/attach_agent"])
@pytest.mark.parametrize("how", ["lose_answer", "lose_request", "500"])
def test_an_interrupted_repair_makes_one_app(made, monkeypatch, call, how):
    monkeypatch.setattr(server.STATE.agents, "_sleep", lambda _seconds: None)
    break_app(made)
    plan = made.send()
    if how == "500":
        made.platform.failures[call] = (500, {})
    else:
        setattr(made.platform, how, call)
    result = made.press(plan, "repair")
    made.platform.failures.pop(call, None)
    made.platform.lose_answer = made.platform.lose_request = None
    if not result["ok"]:
        again = made.send()
        assert again["app_name"] == plan["app_name"]
        result = made.press(again, "repair")
    assert is_repaired(made, result, max(made.platform.apps)) and len(made.platform.apps) == 2


def test_a_half_done_update_stays_after_the_repair(made):
    made.platform.failures["PUT", f"/agents/{made.number}"] = (500, {})
    made.save(**NEW)
    made.platform.failures.clear()
    break_app(made)
    assert made.press(made.send(), "repair")["ok"]
    made.platform.failures.clear()
    assert row()["state"] == "half_updated" and made.is_updated(made.again())


def test_a_repair_after_git_put_back_an_old_record_keeps_what_was_sent(made):
    old = agent_files.record_path(made.project.root, made.file).read_bytes()
    made.save(**NEW)
    agent_files.record_path(made.project.root, made.file).write_bytes(old)
    break_app(made)
    assert made.press(made.send(), "repair")["ok"] and made.record["sent"]["personality"] == NEW["personality"]


# --- the App during an update (section 6.3)


@pytest.mark.parametrize("how", ["free", "of a member", "gone", "of another agent"])
def test_an_update_uses_an_app_that_is_there_and_makes_none(made, how):
    plan = made.plan()
    break_app(made, "gone" if how == "of a member" else how)
    if how == "of a member":
        made.platform.apps[200] = {"id": 200, "name": "of_a_member", "parent_agent_id": made.number}
    result = made.save(plan, **NEW)
    assert result["ok"] and made.agent["instruction"] == NEW["personality"]
    assert ("POST", "/apps") not in [(method, path[-5:]) for method, path, _ in made.platform.sent]
    made.platform.failures.clear()
    notes = " ".join(result["notes"])
    if how in ("free", "of a member"):
        assert made.record["app_id"] == (made.app if how == "free" else 200)
        assert row()["state"] == "latest" and ("以前的對話看不到了" in notes) is (how == "of a member")
    else:
        assert "修好它" in notes and made.record["app_id"] == made.app


# --- 接上


def not_listed(made):
    (made.project.root / "agents.json").write_text('{"space_id": 2, "default": "", "agents": []}', encoding="utf-8")


@pytest.mark.parametrize("known", [True, False])
def test_an_agent_that_is_not_in_the_list_is_put_there(made, known):
    if not known:   # it does not change the agent, so nobody chooses first
        made.forget()
    not_listed(made)
    assert (row()["state"], made.buttons()) == ("not_listed", ["接上", "刪除"])
    plan = made.nothing_changed(made.send)
    assert made.shows(plan, "join")
    files = made.project.files()
    assert made.press(plan, "join")["ok"] and made.platform.sent == []
    assert {path for path, data in made.project.files().items() if files.get(path) != data} == {"agents.json"}
    [entry] = made.project.names()["agents"]
    assert (entry["name"], entry["agent_id"], entry["app_id"]) == (NAME, made.number, made.app)
    assert made.shows(made.plan(), "edit" if known else "shared")


def test_a_taken_name_is_put_into_the_list_only_after_a_question(made):
    (made.project.root / "agents.json").write_text(json.dumps({"space_id": 2, "default": "", "agents": [
        {"name": NAME, "purpose": "", "app_id": 81, "app_name": "quiz_teacher", "agent_id": 88, "agent_name": "x"}]}),
        encoding="utf-8")
    asked = made.nothing_changed(lambda: made.press(made.send(), "join"))
    assert (asked["code"], "編號 88" in asked["plan"]["text"]) == ("name_used", True)
    assert made.press(asked["plan"], "yes")["ok"]
    [entry] = made.project.names()["agents"]
    assert (entry["name"], entry["agent_id"], entry["app_id"]) == (NAME, made.number, made.app)


# --- nothing to press


@pytest.mark.parametrize("state, code, text", [
    ("file_gone", "no_such_file", "檔案被刪掉或改名了。請 Coding Agent 找回來。"),
    ("record_broken", "record_broken", "請 Coding Agent 選其中一個版本，整份保留，不要兩份混在一起。")])
def test_a_missing_file_and_a_broken_record_cannot_be_sent(made, state, code, text):
    if state == "file_gone":
        made.path.unlink()
    else:
        agent_files.record_path(made.project.root, made.file).write_text("{", encoding="utf-8")
    buttons = ["刪除"] if state == "file_gone" else []
    assert (row()["state"], made.buttons(), row()["can_chat"]) == (state, buttons, True) and text in row()["text"]
    for do in ("send", "edit"):
        assert made.nothing_changed(lambda: made.project.plan(do, made.file))["code"] == code


def test_a_window_that_is_open_too_long_changes_nothing(shared, monkeypatch):
    now = [0.0]
    monkeypatch.setattr(server.STATE.agents, "_clock", lambda: now[0])
    plan = shared.plan()
    now[0] = project_agents.PLAN_SECONDS + 1.0
    assert shared.nothing_changed(lambda: shared.press(plan, "own"))["code"] == "plan_old"
