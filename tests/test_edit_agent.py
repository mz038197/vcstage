"""修改 and 儲存 (docs/design/make-agent.md, sections 6.3, 6.6 and 7.6), through the port of the window and the list."""

import json

import pytest
from window_project import FIELDS, folder, platform, project, row  # noqa: F401 (fixtures)

from shell import agent_files, agent_list, agent_tools, agent_update, project_agents, server

NEW = {"purpose": "推薦今天的點心", "personality": "你是一位海盜。\n客人問點心時，推薦一樣。"}
SAVED = "已經存進專案，但是還沒更新到 Agent Builder："
AGAIN = [{"text": "再試一次", "do": "send"}, {"text": "修改", "do": "edit"}, {"text": "刪除", "do": "delete"}]


class Made:
    """One agent that this project made, and the student who changes it."""

    def __init__(self, project, platform):
        self.project, self.platform = project, platform
        made = project.make()
        assert made["ok"], made
        self.file, self.number = made["file"], made["agent_id"]
        self.path = agent_files.settings_path(project.root, self.file)
        platform.sent.clear()

    @property
    def agent(self):
        return self.platform.agents[self.number]

    @property
    def record(self):
        return agent_files.read_record(self.project.root, self.file)

    def plan(self):
        return self.project.plan("edit", self.file)

    def save(self, plan=None, **changes):
        plan = plan or self.plan()
        return self.project.answer(plan, "save", fields={**FIELDS, **changes})

    def again(self):
        return self.project.answer(self.project.plan("send", self.file), "go_on")

    def puts(self):
        assert all(method == "PUT" and path.endswith(f"/agents/{self.number}") for method, path, _ in self.platform.sent)
        return [body for _, _, body in self.platform.sent]

    def text(self):
        return agent_files.read_one(self.path).settings

    def write(self, **changes):
        """The Coding Agent changes the file."""
        self.path.write_text(agent_files.as_text(agent_files.Settings(**{**FIELDS, **changes})), encoding="utf-8")

    def nothing_changed(self, action):
        before = self.project.files(), json.dumps(self.platform.agents)
        result = action()
        assert (self.project.files(), json.dumps(self.platform.agents)) == before
        assert self.platform.sent == []
        return result

    def is_saved_but_not_updated(self, result, code):
        """The table of section 7.6: the file is new, the 建立記錄 is old, and the row has 再試一次."""
        assert (result["ok"], result["code"], result["saved"], result["retry"]) == (False, code, True, True)
        assert self.text().purpose == NEW["purpose"]
        assert self.record["sent"]["purpose"] == FIELDS["purpose"]
        shown = row(check=False)
        assert (shown["state"], shown["buttons"]) == ("half_updated", AGAIN)
        assert shown["text"] == "已經存進專案，還沒更新到 Agent Builder。"
        return True

    def is_updated(self, result):
        assert result["ok"], result
        assert self.agent["description"] == f"海盜店長：{NEW['purpose']}"
        assert self.record["sent"]["purpose"] == NEW["purpose"] == self.text().purpose
        assert self.record["platform"] == {key: self.agent[key] for key in ("description", "instruction")}
        [entry] = self.project.names()["agents"]
        assert (entry["purpose"], entry["agent_id"]) == (NEW["purpose"], self.number)
        shown = row(check=True)
        assert (shown["state"], shown["purpose"]) == ("tools_waiting", NEW["purpose"])   # the Space has no vans-mcp
        assert agent_files.all_work(server.this_place()) == []
        return True


@pytest.fixture
def made(project, platform):
    return Made(project, platform)


# --- the window


def test_the_window_shows_the_file_and_changes_nothing(made):
    plan = made.nothing_changed(made.plan)
    assert (plan["ok"], plan["window"], plan["name"], plan["fields"], plan["unsent"]) == (
        True, "edit", "海盜店長", {key: FIELDS[key] for key in ("name", "purpose", "personality")}, False)


def test_a_file_with_changes_that_are_not_sent_can_be_saved_at_once(made):
    made.write(**NEW)
    plan = made.plan()
    assert (plan["unsent"], plan["fields"]["purpose"]) == (True, NEW["purpose"])
    assert made.is_updated(made.save(plan, **NEW))


@pytest.mark.parametrize("key, value, says", [
    ("name", " ", "還沒有寫名字。"), ("purpose", "點" * 201, "用途最多 200 個字，現在有 201 個字。"),
    ("personality", "叫我 {name}", "第 1 行的 {name} 會讓 agent 不能回答。請拿掉大括號。")])
def test_a_wrong_field_has_its_text_and_changes_nothing(made, key, value, says):
    plan = made.plan()
    result = made.nothing_changed(lambda: made.save(plan, **{key: value}))
    assert (result["code"], result["fields"]) == ("fields_wrong", {key: says}) and "saved" not in result


def test_without_a_login_it_does_not_open(made, monkeypatch):
    monkeypatch.setattr(server.STATE, "client", None)
    assert made.nothing_changed(made.plan)["code"] == "not_logged_in"


def test_a_space_without_a_model_stops_before_the_student_types(made, platform):
    platform.space["default_llm_model_name"] = None
    stopped = made.nothing_changed(made.plan)
    assert (stopped["code"], stopped["no_model"]) == (
        "no_model", {"space": "Space（2）", "unchanged": True, "button": "修改"})
    made.agent.update(provider_id=9, model_name="mine")   # the agent has its own
    assert made.plan()["ok"]


def test_a_space_that_loses_its_model_says_what_to_do_later(made, platform):
    plan = made.plan()
    platform.space["default_llm_model_name"] = None
    result = made.save(plan, **NEW)
    assert made.is_saved_but_not_updated(result, "no_model")
    assert result["no_model"] == {"space": "Space（2）", "unchanged": False, "button": "再試一次"}


@pytest.mark.parametrize("waiting, button", [(False, "看差別並更新"), (True, "接上工具")])
def test_an_update_without_a_model_leaves_the_file_as_it_is(made, platform, waiting, button):
    path = agent_files.record_path(made.project.root, made.file)
    path.write_text(json.dumps({**made.record, "tools_waiting": waiting}), encoding="utf-8")
    made.write(**NEW)
    assert row(check=False)["buttons"][0]["text"] == button
    plan = made.project.plan("send", made.file)
    platform.space["default_llm_model_name"] = None
    result = made.nothing_changed(lambda: made.project.answer(plan, "send"))
    assert (result["code"], result["retry"], result["kind"]) == ("no_model", True, "update")
    assert result["no_model"] == {"space": "Space（2）", "unchanged": True, "button": button}


# --- 儲存


def test_save_writes_the_file_and_updates_the_platform(made):
    old = made.path.read_bytes()
    result = made.save(**NEW)
    assert made.is_updated(result) and result["notes"] == [agent_tools.NO_VANS_MCP]
    assert made.puts() == [{"description": f"海盜店長：{NEW['purpose']}", "instruction": NEW["personality"]}]
    assert (made.project.root / ".vcstage" / "previous-agents" / made.path.name).read_bytes() == old


@pytest.mark.parametrize("key, sent", [
    ("purpose", {"description": f"海盜店長：{NEW['purpose']}"}), ("personality", {"instruction": NEW["personality"]})])
def test_only_the_changed_field_is_sent_and_the_rest_of_the_agent_stays(made, key, sent):
    more = {"provider_id": 9, "model_name": "mine", "tools": {"mcps": [{"mcp_id": 4}]}, "temperature": 0.3}
    made.agent.update(more)
    before = dict(made.agent)
    assert made.save(**{key: NEW[key]})["ok"]
    assert made.puts() == [sent]
    assert made.agent == {**before, **sent}


def test_unknown_fields_of_the_record_stay(made):
    path = agent_files.record_path(made.project.root, made.file)
    record = made.record
    path.write_text(json.dumps({**record, "later": 1, "sent": {**record["sent"], "later": 2}}), encoding="utf-8")
    assert made.is_updated(made.save(**NEW))
    assert (made.record["later"], made.record["sent"]["later"]) == (1, 2)


def test_save_with_nothing_new_sends_nothing(made):
    text = made.path.read_bytes()
    assert made.save()["ok"]
    assert (made.puts(), made.path.read_bytes()) == ([], text)


def test_the_student_sees_which_field_the_platform_changed_and_it_is_not_sent_again(made, platform):
    platform.store = lambda item: {**item, "instruction": item["instruction"][:5]} if "instruction" in item else item
    assert made.save(**NEW)["notes"] == ["平台存的和你寫的不完全一樣：個性。", agent_tools.NO_VANS_MCP]
    platform.sent.clear()
    assert made.save(**{**NEW, "purpose": "別的"})["ok"]
    assert made.puts() == [{"description": "海盜店長：別的"}]


# --- the table of section 7.6: which step did not work


def test_no_answer_from_the_platform_before_the_change(made, platform):
    plan = made.plan()
    platform.failures["GET", f"/agents/{made.number}"] = (500, {"detail": "down"})
    result = made.save(plan, **NEW)
    assert made.is_saved_but_not_updated(result, "platform_error")
    assert result["message"] == SAVED + "平台出錯了（500）。請等一下再按一次。"
    assert result["details"]["platform_says"] == "down" and made.puts() == []
    platform.failures.clear()
    assert made.is_updated(made.again())


@pytest.mark.parametrize("known", [False, True], ids=["the platform says it", "VCStage knows it already"])
def test_a_login_that_ended_while_the_student_typed(made, platform, monkeypatch, known):
    plan, client = made.plan(), server.STATE.client
    if known:
        server.STATE.client = None
    else:
        platform.failures["GET", f"/agents/{made.number}"] = (401, {})
    result = made.save(plan, **NEW)
    assert result["message"] == SAVED + "登入過期了，請再登入。" and server.STATE.client is None
    assert made.is_saved_but_not_updated(result, "login_ended")
    platform.failures.clear()
    server.STATE.client = client
    assert made.is_updated(made.again())


@pytest.mark.parametrize("function", ["replace", "put_work"])
def test_a_file_that_cannot_be_written(made, monkeypatch, function):
    def refuse(*_args):
        raise PermissionError(13, "in use", f"{made.file}.md.tmp")
    plan = made.plan()
    with monkeypatch.context() as patch:
        patch.setattr(agent_files, function, refuse)
        result = made.nothing_changed(lambda: made.save(plan, **NEW))
    assert (result["code"], result["retry"], "saved" in result) == ("not_written", True, False)
    assert row(check=False)["state"] == "tools_waiting"
    assert made.is_updated(made.save(plan, **NEW))   # the same window, with the same words


@pytest.mark.parametrize("status, code, says", [
    (422, "refused", "平台不接受這份內容：too long。"), (403, "no_right", "你的帳號現在不能建立或更新 agent，請告訴老師。"),
    (500, "platform_error", "平台出錯了（500）。請等一下再按一次。")])
def test_the_platform_does_not_take_the_update(made, platform, status, code, says):
    platform.failures["PUT", f"/agents/{made.number}"] = (status, {"detail": "too long"})
    result = made.save(**NEW)
    assert made.is_saved_but_not_updated(result, code)
    assert (result["message"], result["details"]["step"]) == (SAVED + says, "更新 agent")
    assert says in row(check=False)["notes"] and SAVED + says not in row(check=False)["notes"]
    platform.failures.clear()
    assert made.is_updated(made.again())


def test_the_records_that_cannot_be_written_are_written_at_the_next_press(made, monkeypatch):
    def refuse(*_args):
        raise PermissionError(13, "in use", "agents.json.tmp")
    with monkeypatch.context() as patch:
        patch.setattr(agent_list, "write", refuse)
        result = made.save(**NEW)
    assert (result["code"], result["message"], result["saved"]) == (
        "not_written", "寫不了 agents.json。請關掉正在使用它的程式，再按一次。", True)
    assert made.text().purpose == NEW["purpose"] and row(check=False)["state"] == "half_updated"
    made.platform.sent.clear()
    assert made.is_updated(made.again()) and made.puts() == []


# --- the answer of the PUT


def test_a_put_that_worked_with_no_answer_counts(made, platform):
    platform.lose_answer = ("PUT", f"/agents/{made.number}")
    assert made.is_updated(made.save(**NEW))
    assert len(made.puts()) == 1


def test_a_put_that_did_not_arrive_can_be_sent_again(made, platform):
    platform.lose_request = ("PUT", f"/agents/{made.number}")
    result = made.save(**NEW)
    assert made.is_saved_but_not_updated(result, "not_sure") and result["details"]["status"] is None
    assert len(made.puts()) == 1
    platform.lose_request = None
    assert made.is_updated(made.again())


def test_a_put_that_nobody_can_read_back_only_writes_the_records_at_the_next_press(made, platform):
    def refuse(method, path, body):
        if method == "PUT":
            platform.failures["GET", f"/agents/{made.number}"] = (500, {})
    platform.refuse = refuse
    assert made.is_saved_but_not_updated(made.save(**NEW), "not_sure")
    platform.failures.clear()
    platform.sent.clear()
    plan = made.project.plan("send", made.file)
    assert (plan["window"], plan["kind"], plan["name"]) == ("continue", "update", "海盜店長")
    assert made.is_updated(made.again()) and made.puts() == []


def test_content_that_the_platform_did_not_store_is_no_success(made, platform):
    platform.store = lambda item: {}
    assert made.is_saved_but_not_updated(made.save(**NEW), "not_applied")
    platform.store = lambda item: item
    assert made.is_updated(made.again())


def test_a_half_updated_agent_can_be_changed_again(made, platform):
    platform.failures["PUT", f"/agents/{made.number}"] = (500, {})
    made.save(**{**NEW, "purpose": "第一次"})
    platform.failures.clear()
    plan = made.plan()
    assert (plan["unsent"], plan["fields"]["purpose"]) == (True, "第一次")
    assert made.is_updated(made.save(plan, **NEW))


# --- who can change it


def test_an_agent_without_a_record_is_not_ours(made, platform):
    platform.agents[88] = {"id": 88, "name": "quiz_teacher", "type": "llm"}
    platform.apps[81]["parent_agent_id"] = 88
    entry = {"name": "出題老師", "purpose": "", "app_id": 81, "app_name": "quiz_teacher"}
    agents = made.project.names()
    (made.project.root / "agents.json").write_text(
        json.dumps({**agents, "agents": [*agents["agents"], entry]}), encoding="utf-8")
    assert row("出題老師")["buttons"] == []
    result = made.nothing_changed(lambda: made.project.plan("edit"))   # its row has no file
    assert (result["code"], "別的地方做的" in result["message"]) == ("not_yours", True)

    agent_files.record_path(made.project.root, made.file).unlink()
    (made.project.root / ".vcstage" / "made-agents.json").unlink()
    assert made.nothing_changed(made.plan)["code"] == "not_yours"
    assert made.nothing_changed(lambda: made.project.plan("edit", "nobody"))["code"] == "no_such_file"


def test_a_record_that_goes_away_while_the_window_is_open(made):
    plan = made.plan()
    agent_files.record_path(made.project.root, made.file).unlink()
    (made.project.root / ".vcstage" / "made-agents.json").unlink()
    assert made.nothing_changed(lambda: made.save(plan, **NEW))["code"] == "not_yours"


def test_an_agent_that_is_half_made_is_not_changed(project, platform):
    platform.failures["POST", "/apps"] = (500, {})
    file = project.make()["file"]
    platform.sent.clear()
    assert project.plan("edit", file)["code"] == "not_yours" and platform.sent == []


@pytest.mark.parametrize("text, code", [("---\n名字：海盜店長\n", "file_broken"), (None, "no_such_file")])
def test_a_file_that_nobody_can_use(made, text, code):
    made.path.unlink() if text is None else made.path.write_text(text, encoding="utf-8")
    assert made.nothing_changed(made.plan)["code"] == code


def test_a_broken_record_stops_it(made):
    agent_files.record_path(made.project.root, made.file).write_text("{", encoding="utf-8")
    assert made.nothing_changed(made.plan)["code"] == "record_broken"


# --- another window comes first (test_shared_agent.py)


OTHER_WINDOWS = {
    "another agent": (lambda made: made.agent.update(name="somebody_else"), "other_agent", "again"),
    "gone": (lambda made: made.platform.agents.clear(), "gone", "again"),
    "another computer": (lambda made: (made.project.root / ".vcstage" / "made-agents.json").unlink(),
                         "first_change", "shared"),
}


@pytest.mark.parametrize("change, code, window", OTHER_WINDOWS.values(), ids=OTHER_WINDOWS.keys())
def test_another_window_comes_first(made, change, code, window):
    plan = made.plan()
    change(made)
    assert made.nothing_changed(made.plan)["window"] == window
    result = made.nothing_changed(lambda: made.save(plan, **NEW))
    assert (result["code"], result["plan"]["window"], "saved" in result) == (code, window, False)
    assert result["message"].endswith("什麼都沒有改。")


def test_the_same_change_on_both_sides_needs_no_question(made):
    plan = made.plan()
    made.write(**NEW)
    made.agent.update(description=f"海盜店長：{NEW['purpose']}", instruction=NEW["personality"])
    assert made.is_updated(made.save(plan, **NEW)) and made.puts() == []


def test_again_does_not_send_a_file_or_a_platform_that_changed_later(made, platform):
    platform.failures["PUT", f"/agents/{made.number}"] = (500, {})
    made.save(**NEW)
    platform.failures.clear()
    platform.sent.clear()
    plan = made.project.plan("send", made.file)
    made.agent["instruction"] = "組員改的"
    assert made.nothing_changed(lambda: made.project.answer(plan, "go_on"))["code"] == "platform_moved"
    made.agent["instruction"] = FIELDS["personality"]
    made.write(personality="新的")
    assert row(check=False)["state"] != "half_updated"
    assert made.nothing_changed(lambda: made.project.answer(plan, "go_on"))["code"] == "file_changed"


# --- the plan and the choice


def test_an_old_or_unknown_plan_changes_nothing(made, monkeypatch):
    now = [0.0]
    monkeypatch.setattr(server.STATE.agents, "_clock", lambda: now[0])
    plan = made.plan()
    now[0] = project_agents.PLAN_SECONDS + 1.0
    assert made.nothing_changed(lambda: made.save(plan, **NEW))["code"] == "plan_old"
    assert made.nothing_changed(lambda: made.save({**plan, "plan_id": "x"}, **NEW))["code"] == "plan_old"
    assert made.is_updated(made.save(**NEW))


def test_the_plan_of_another_account_is_old(made, monkeypatch):
    plan = made.plan()
    monkeypatch.setattr(server.STATE.client, "email", "other@example.com")
    assert made.nothing_changed(lambda: made.save(plan, **NEW))["code"] == "plan_old"


def test_a_plan_has_only_its_own_choices(made):
    plan = made.plan()
    for choice in ("make", "go_on", "delete", ""):
        result = made.nothing_changed(lambda: made.project.answer(plan, choice, fields=FIELDS))
        assert result["code"] == "wrong_choice"


def test_an_agent_that_the_account_cannot_read_has_no_button_that_changes_it(made, platform):
    platform.failures["GET", f"/agents/{made.number}"] = (403, {})
    assert row(check=True)["buttons"] == [] and row(check=True)["can_chat"]


@pytest.mark.parametrize("now, same", [
    ({"description": "海盜店長：舊", "instruction": "你好\r\n"}, True), ({"description": "海盜店長：新", "instruction": "你好"}, True),
    ({"description": "海盜店長：別的", "instruction": "你好"}, False)])
def test_the_platform_did_not_change_when_it_has_the_old_or_the_new_text(now, same):
    record = {"platform": {"description": "海盜店長：舊", "instruction": "你好"}, "platform_name": "pirate_k3f9a2c7",
              "sent": {"name": "海盜店長"}}
    settings = agent_files.Settings("海盜店長", "新", "你好")
    assert agent_update.was_changed(now, record, settings) is not same


def test_a_record_that_is_of_another_agent_now_changes_nothing(made, platform):
    plan, other = made.plan(), made.number + 50
    platform.agents[other] = {**made.agent, "id": other}
    path = agent_files.record_path(made.project.root, made.file)
    path.write_text(json.dumps({**made.record, "agent_id": other}), encoding="utf-8")
    agent_files.put_made(server.this_place(), made.file, made.record)
    assert made.nothing_changed(lambda: made.save(plan, **NEW))["code"] == "plan_old"
