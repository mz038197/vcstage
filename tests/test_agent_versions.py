"""看內容, 看差別, and the choice between two versions (docs/design/make-agent.md, sections 2.3, 2.6, 7.1, 7.2 and 7.6),
through the port of the window and the list. The rules are at the end."""

import subprocess

import pytest
from test_edit_agent import NEW, Made
from window_project import FIELDS, folder, platform, project, row  # noqa: F401 (fixtures)

from shell import agent_compare, agent_files, project_agents, server

MEMBER = "你是一位很兇的海盜。"
SEE_AND_MAKE = {"text": "看內容並建立", "do": "send"}
SEE_AND_UPDATE = {"text": "看差別並更新", "do": "send"}
ALL = "vans-mcp 全部"
SHOWN = {key: text for key, text in FIELDS.items() if key != "tools"}   # the platform holds the tools (ADR 0013)
SEE = {"text": "看差別", "do": "send"}
DELETE = {"text": "刪除", "do": "delete"}


def open_row(made):
    """The button of the row. The address says only "send"."""
    return made.project.plan("send", made.file)


def press(made, plan, choice, **given):
    return made.project.answer(plan, choice, **given)


def previous(made):
    return made.project.root / ".vcstage" / "previous-agents" / made.path.name


def is_latest(_made):
    return row(check=True)["state"] == row(check=False)["state"] == "latest"


class MadeWithTools(Made):
    def is_updated(self, result):
        assert result["ok"], result
        assert self.agent["description"] == f"海盜店長：{NEW['purpose']}"
        assert self.record["sent"] == {**FIELDS, **NEW} and self.text() == agent_files.Settings(**{**FIELDS, **NEW})
        assert self.project.names()["agents"][0]["purpose"] == NEW["purpose"]
        return is_latest(self) and agent_files.all_work(server.this_place()) == []


@pytest.fixture
def made(project, platform):
    platform.mcp_servers = [{"id": 3, "mcp_name": "vans-mcp", "url": "https://mcp.vanscoding.com/mcp"}]
    platform.mcp_tools = {3: ["list_my_tools", "use_my_tool", "calendar"]}
    platform.connected_mcps = {3}
    made = MadeWithTools(project, platform)
    assert made.record["tool_names"] == ["list_my_tools", "use_my_tool"] and is_latest(made)
    return made


# --- 看內容並建立


def write_new(project, file="pirate", **changes):
    path = agent_files.settings_path(project.root, file)
    path.parent.mkdir(exist_ok=True)
    path.write_text(agent_files.as_text(agent_files.Settings(**{**FIELDS, **changes})), encoding="utf-8")
    return path


def test_an_agent_that_the_coding_agent_wrote_is_shown_and_then_made(project, platform):
    path = write_new(project)
    text = path.read_bytes()
    assert (row()["state"], row()["buttons"]) == ("not_sent", [SEE_AND_MAKE])
    files = project.files()
    plan = project.plan("send", "pirate")
    assert (plan["window"], plan["kind"], plan["fields"], plan["before"]) == ("review", "make", FIELDS, None)
    assert (plan["space_id"], plan["spaces"]) == (None, [{"id": 2, "name": "Space"}])
    assert project.files() == files and platform.sent == []   # 取消 leaves it like this

    result = project.answer(plan, "send", space_id=2)
    assert (result["ok"], result["kind"], result["file"]) == (True, "make", "pirate")
    assert platform.agents[result["agent_id"]]["description"] == "海盜店長：用海盜的口氣和客人聊天"
    assert path.read_bytes() == text and project.names()["agents"][0]["agent_id"] == result["agent_id"]


def test_a_second_agent_has_the_space_of_the_list(made):
    write_new(made.project, name="出題老師")
    plan = made.project.plan("send", "pirate")
    assert (plan["space_id"], plan["spaces"]) == (2, [])
    assert made.project.answer(plan, "send")["ok"]
    assert [agent["name"] for agent in made.project.names()["agents"]] == ["海盜店長", "出題老師"]


def test_the_space_must_be_chosen(project, platform):
    write_new(project)
    files, plan = project.files(), project.plan("send", "pirate")
    assert project.answer(plan, "send")["fields"] == {"space_id": "請選一個 Space。"}
    assert project.files() == files and platform.sent == []


def test_a_file_that_changed_after_the_student_saw_it_is_shown_again(project, platform):
    write_new(project)
    plan = project.plan("send", "pirate")
    write_new(project, personality=MEMBER)
    files = project.files()
    result = project.answer(plan, "send", space_id=2)
    assert (result["code"], result["plan"]["window"]) == ("file_changed", "review")
    assert result["plan"]["fields"]["personality"] == MEMBER
    assert project.files() == files and platform.sent == []
    assert project.answer(result["plan"], "send", space_id=2)["ok"]


def test_a_second_press_does_not_make_a_second_agent(project, platform):
    write_new(project)
    plan = project.plan("send", "pirate")
    assert project.answer(plan, "send", space_id=2)["ok"]
    assert project.answer(plan, "send", space_id=2)["code"] == "file_changed"
    assert len(platform.agents) == 1


def test_an_interrupted_make_goes_on_with_the_same_agent(project, platform):
    write_new(project)
    platform.failures["POST", "/apps"] = (500, {})
    result = project.answer(project.plan("send", "pirate"), "send", space_id=2)
    assert (result["code"], result["file"], row()["state"]) == ("platform_error", "pirate", "half")
    platform.failures.clear()
    assert project.resume("pirate")["ok"] and len(platform.agents) == 1


def test_a_name_that_another_agent_has_stops_before_the_window(made):
    write_new(made.project)
    made.path.write_text(agent_files.as_text(agent_files.Settings("別的", "x", "y")), encoding="utf-8")
    assert made.nothing_changed(lambda: made.project.plan("send", "pirate"))["code"] == "name_taken"


# --- the table of section 7.2


def test_nobody_changed_anything(made):
    plan = made.nothing_changed(lambda: open_row(made))
    assert plan["window"] == "equal"
    result = press(made, plan, "go_on")
    assert (result["ok"], result["unchanged"], made.puts()) == (True, True, [])


def test_only_the_file_changed(made):
    made.write(**NEW)
    shown = row()
    assert (shown["state"], shown["buttons"]) == ("changed", [SEE_AND_UPDATE, {"text": "修改", "do": "edit"}, DELETE])
    plan = made.nothing_changed(lambda: open_row(made))
    assert (plan["window"], plan["kind"], plan["before"], plan["fields"]) == ("review", "update", SHOWN, {**SHOWN, **NEW})
    assert made.is_updated(press(made, plan, "send"))
    assert len(made.puts()) == 1


@pytest.mark.parametrize("file", [{}, {"purpose": "檔案也改了"}], ids=["only the platform", "both"])
def test_the_platform_changed(made, file):
    made.write(**file)
    made.agent["instruction"] = MEMBER
    assert (row()["state"], row()["buttons"]) == ("platform_changed", [SEE, DELETE])
    plan = made.nothing_changed(lambda: open_row(made))
    assert (plan["window"], plan["fields"], plan["platform"]) == (
        "different", {**SHOWN, **file}, {**SHOWN, "personality": MEMBER})


def test_both_changed_to_the_same_text(made):
    made.write(**NEW)
    made.agent.update(description=f"海盜店長：{NEW['purpose']}", instruction=NEW["personality"])
    assert row()["state"] == "changed"   # only the 建立記錄 is old
    plan = made.nothing_changed(lambda: open_row(made))
    assert plan["window"] == "equal"
    assert made.is_updated(press(made, plan, "go_on")) and made.puts() == []


def test_only_newlines_and_spaces_around_the_text_are_no_difference(made):
    assert made.save(personality="第一行\n第二行")["ok"]
    made.platform.sent.clear()
    made.agent["instruction"] = "\r\n第一行\r\n第二行  \r\n"
    made.path.write_bytes(made.path.read_bytes().replace(b"\n", b"\r\n") + b"\r\n")
    assert is_latest(made)
    assert (open_row(made)["window"], made.plan()["window"]) == ("equal", "edit")


# --- 用專案的


def differ(made, **file):
    made.write(**file)
    made.agent["instruction"] = MEMBER
    return open_row(made)


def test_use_the_one_of_the_project(made):
    plan, text = differ(made), made.path.read_bytes()
    result = press(made, plan, "use_project")
    assert (result["ok"], result["used"], made.path.read_bytes()) == (True, "project", text)
    assert made.puts() == [{"instruction": FIELDS["personality"]}]
    assert made.agent["instruction"] == FIELDS["personality"] and is_latest(made)


def test_use_the_project_without_a_model_names_the_button_of_the_row(made, platform):
    plan = differ(made)
    platform.space["default_llm_model_name"] = None
    result = made.nothing_changed(lambda: press(made, plan, "use_project"))
    assert (result["code"], result["no_model"]["button"]) == ("no_model", "看差別")   # not ＋ 建立 agent


@pytest.mark.parametrize("choice", ["use_project", "use_platform"])
def test_the_platform_changed_once_more(made, choice):
    plan = differ(made)
    made.agent["instruction"] = "又改了"
    result = made.nothing_changed(lambda: press(made, plan, choice))
    assert result["code"] == "platform_moved"
    assert result["message"] == "平台上的內容剛剛改過了，所以沒有送出。請再看一次。"
    assert (result["plan"]["window"], result["plan"]["platform"]["personality"]) == ("different", "又改了")
    assert press(made, result["plan"], choice)["ok"]


@pytest.mark.parametrize("choice", ["use_project", "use_platform"])
def test_the_file_changed_once_more(made, choice):
    plan = differ(made)
    made.write(purpose="檔案又改了")
    result = made.nothing_changed(lambda: press(made, plan, choice))
    assert (result["code"], result["plan"]["fields"]["purpose"]) == ("file_changed", "檔案又改了")
    assert press(made, result["plan"], choice)["ok"]


def test_the_platform_changed_after_the_student_saw_the_new_file(made):
    made.write(**NEW)
    plan = open_row(made)
    made.agent["instruction"] = MEMBER
    result = made.nothing_changed(lambda: press(made, plan, "send"))
    assert (result["code"], result["plan"]["window"]) == ("platform_moved", "different")


def test_the_next_plan_is_still_there_after_f5(made):
    plan = differ(made)
    made.agent["instruction"] = "又改了"
    press(made, plan, "use_project")
    last = server.STATE.agents.work()["last"]
    assert press(made, last["plan"], "use_project")["ok"]


def test_an_update_that_did_not_work_can_be_done_again(made, platform):
    plan = differ(made)
    platform.lose_answer = ("PUT", f"/agents/{made.number}")
    platform.failures["PUT", f"/agents/{made.number}"] = (500, {})
    assert press(made, plan, "use_project")["code"] == "platform_error"
    platform.failures.clear()
    platform.lose_answer = None
    assert row()["state"] == "platform_changed"
    assert press(made, open_row(made), "use_project")["ok"]


# --- 用平台的


def test_use_the_one_of_the_platform(made):
    made.write(purpose="檔案也改了")
    made.agent.update(description="海盜店長：賣\n點心", instruction=MEMBER)
    old = made.path.read_bytes()
    result = press(made, open_row(made), "use_platform")
    assert (result["ok"], result["used"], made.puts()) == (True, "platform", [])
    assert made.text() == agent_files.Settings("海盜店長", "賣 點心", MEMBER)
    assert result["previous"] == f".vcstage/previous-agents/{made.file}.md" and previous(made).read_bytes() == old
    assert made.record["platform"] == {"description": "海盜店長：賣\n點心", "instruction": MEMBER}
    assert made.project.names()["agents"][0]["purpose"] == "賣 點心" and is_latest(made)


def test_a_description_with_no_name_is_the_purpose(made):
    made.agent["description"] = "組員改的用途"
    assert press(made, open_row(made), "use_platform")["ok"]
    assert (made.text().name, made.text().purpose) == ("海盜店長", "組員改的用途")
    assert is_latest(made) and open_row(made)["window"] == "equal"


def test_the_bom_and_the_newlines_of_the_file_stay(made):
    made.path.write_bytes(b"\xef\xbb\xbf" + made.path.read_bytes().replace(b"\r\n", b"\n").replace(b"\n", b"\r\n"))
    made.agent["instruction"] = "一\n二"
    assert press(made, open_row(made), "use_platform")["ok"]
    data = made.path.read_bytes()
    assert data.startswith(b"\xef\xbb\xbf") and "一\r\n二".encode() in data


@pytest.mark.parametrize("change, reason", [
    ({"instruction": "叫我 {name}"}, "{name} 會讓 agent 不能回答"), ({"instruction": ""}, "還沒有寫個性"),
    ({"description": "海盜店長："}, "還沒有寫用途"), ({"description": "海盜店長：" + "點" * 201}, "用途最多 200 個字"),
    ({"type": "loop", "instruction": MEMBER}, "另一種 agent")])
def test_a_platform_text_that_no_file_can_have(made, change, reason):
    made.agent.update(change)
    plan = open_row(made)
    result = made.nothing_changed(lambda: press(made, plan, "use_platform"))
    assert result["code"] == "platform_text_not_usable" and reason in result["message"]
    assert result["message"].startswith("平台上的內容不能放進 Agent 設定：")
    assert result["message"].endswith("。請先在平台改好，或選「用專案的」。") and "。。" not in result["message"]


def test_another_name_on_the_platform_is_a_new_name_here(made):
    made.agent["description"] = "海盜船長：用海盜的口氣和客人聊天"
    plan = open_row(made)
    assert plan["platform"]["name"] == "海盜船長"
    assert press(made, plan, "use_platform")["name"] == made.text().name == "海盜船長"
    [entry] = made.project.names()["agents"]
    assert (entry["name"], entry["other_names"], made.project.names()["default"]) == ("海盜船長", ["海盜店長"], "海盜船長")


def test_a_file_that_is_in_use(made, monkeypatch):
    plan = differ(made)

    def refuse(*_args):
        raise PermissionError(13, "in use", f"{made.file}.md.tmp")
    with monkeypatch.context() as patch:
        patch.setattr(agent_files, "replace", refuse)
        assert made.nothing_changed(lambda: press(made, plan, "use_platform"))["code"] == "not_written"
    assert press(made, plan, "use_platform")["ok"]


# --- the student chooses the first tools in the preview (sections 2.3 and 7.1)


def tools_wait(made):
    """The first tools are not connected yet, in the project and on this computer."""
    record = {**made.record, "tools_waiting": True, "mcp_id": None, "tool_names": [], "made_mcp_entry": False,
              "first_tools": "waiting"}
    agent_files.write_record(made.project.root, made.file, record)
    agent_files.put_made(server.this_place(), made.file, record)
    made.agent["tools"] = {}


def test_other_tools_change_only_their_line_of_the_file(made):
    text = "---\r\n工具 : 我的工具\r\n用途：新的\r\n\r\n名字：海盜店長\r\n---\r\n\r\n你是一位海盜。\r\n"
    made.path.write_bytes(text.encode())
    tools_wait(made)
    plan = open_row(made)
    assert press(made, plan, "send", fields={"tools": ALL})["ok"]
    assert made.path.read_bytes() == text.replace("工具 : 我的工具", f"工具：{ALL}").encode()
    assert previous(made).read_bytes() == text.encode()
    assert made.agent["tools"]["mcps"][0]["tool_filter"] == ["list_my_tools", "use_my_tool", "calendar"]
    assert is_latest(made)


def test_a_file_without_the_line_gets_it_under_the_purpose(project, platform):
    path = agent_files.settings_path(project.root, "pirate")
    path.parent.mkdir()
    path.write_bytes("\ufeff---\n用途：聊天\n名字：海盜店長\n---\n用途：是個性\n".encode())
    platform.mcp_servers = [{"id": 3, "mcp_name": "vans-mcp", "url": "https://mcp.vanscoding.com/mcp"}]
    platform.mcp_tools = {3: ["calendar"]}
    result = project.answer(project.plan("send", "pirate"), "send", space_id=2, fields={"tools": ALL})
    assert result["ok"] and platform.agents[result["agent_id"]]["tools"]["mcps"][0]["tool_filter"] == ["calendar"]
    assert path.read_bytes() == f"\ufeff---\n用途：聊天\n工具：{ALL}\n名字：海盜店長\n---\n用途：是個性\n".encode()


@pytest.mark.parametrize("tools, code", [(ALL, "need_auth"), ("別的", "fields_wrong")])
def test_tools_that_cannot_be_used_change_nothing(made, platform, tools, code):
    tools_wait(made)
    made.write(**NEW)
    plan = open_row(made)
    platform.failures["GET", "/mcp_servers/3/tools"] = (428, {})
    assert made.nothing_changed(lambda: press(made, plan, "send", fields={"tools": tools}))["code"] == code


def test_the_tools_of_a_new_file_wait_when_the_student_uses_the_platform(made):
    tools_wait(made)
    plan = differ(made, tools=ALL)
    assert press(made, plan, "use_platform")["ok"]
    assert (made.text().tools, made.record["sent"]["tools"], row()["state"]) == (ALL, FIELDS["tools"], "tools_waiting")


# --- the tools wait, and somebody changed the platform


def test_the_tools_wait_until_the_student_chose_a_version(made):
    tools_wait(made)
    assert open_row(made)["window"] == "connect"
    old = open_row(made)
    made.agent["instruction"] = MEMBER
    assert open_row(made)["window"] == "different"
    result = made.nothing_changed(lambda: press(made, old, "go_on"))
    assert (result["code"], result["plan"]["window"]) == ("platform_moved", "different")


# --- 修改, when the platform or the file changed


def test_the_window_of_the_change_shows_the_two_versions_first(made):
    made.agent["instruction"] = MEMBER
    plan = made.nothing_changed(made.plan)
    assert (plan["do"], plan["window"]) == ("edit", "different")
    assert press(made, plan, "use_platform")["ok"]
    assert (made.plan()["window"], made.plan()["fields"]["personality"]) == ("edit", MEMBER)


def test_the_platform_changed_while_the_student_typed(made):
    plan = made.plan()
    made.agent["instruction"] = MEMBER
    result = made.nothing_changed(lambda: made.save(plan, **NEW))
    assert (result["code"], result["plan"]["window"]) == ("platform_moved", "different")
    assert result["plan"]["platform"]["personality"] == MEMBER
    again = made.nothing_changed(lambda: made.save(plan, **NEW))   # 取消, and then 儲存 again
    assert again["code"] == "platform_moved"
    assert made.is_updated(made.save(again["plan"], **NEW))        # 用專案的: the typed words


def test_the_typed_words_do_not_write_over_a_third_version(made):
    plan = made.plan()
    made.agent["instruction"] = MEMBER
    plan = made.save(plan, **NEW)["plan"]
    made.agent["instruction"] = "又改了"
    result = made.nothing_changed(lambda: made.save(plan, **NEW))
    assert (result["code"], result["plan"]["platform"]["personality"]) == ("platform_moved", "又改了")
    assert press(made, result["plan"], "use_platform")["ok"] and made.text().personality == "又改了"


def both_changed(made):
    plan = made.plan()
    made.write(purpose="Coding Agent 改的")
    result = made.nothing_changed(lambda: made.save(plan, **NEW))
    assert (result["code"], result["plan"]["window"]) == ("file_changed", "typed")
    assert (result["plan"]["fields"]["purpose"], result["plan"]["unsent"]) == ("Coding Agent 改的", True)
    return plan, result["plan"]


def test_go_back_and_change_more(made):
    plan, _ = both_changed(made)
    result = made.nothing_changed(lambda: made.save(plan, **{**NEW, "purpose": "再改一次"}))
    assert result["plan"]["window"] == "typed"   # it asks again, so nothing is lost


def test_use_the_words_of_the_file(made):
    _, asked = both_changed(made)
    plan = made.nothing_changed(made.plan)
    assert plan["fields"] == asked["fields"] and plan["unsent"]
    assert made.save(plan, **plan["fields"])["ok"]
    assert (made.agent["description"], made.text().purpose) == ("海盜店長：Coding Agent 改的", "Coding Agent 改的")


def test_use_the_typed_words(made):
    _, plan = both_changed(made)
    theirs = made.path.read_bytes()
    assert made.is_updated(made.save(plan, **NEW))
    assert previous(made).read_bytes() == theirs   # nothing is mixed, and the other one stays


def test_the_file_goes_away_while_the_student_types(made):
    plan = made.plan()
    made.path.unlink()
    result = made.nothing_changed(lambda: made.save(plan, **NEW))
    assert (result["code"], result["plan"]["window"], result["plan"]["fields"]) == ("file_changed", "typed", None)
    assert made.is_updated(made.save(result["plan"], **NEW))


def test_a_file_that_changes_in_the_moment_of_the_write(made, monkeypatch):
    plan, put_work = made.plan(), agent_files.put_work

    def change_too(*args):
        monkeypatch.setattr(agent_files, "put_work", put_work)
        put_work(*args)
        made.write(purpose="Coding Agent 改的")
    monkeypatch.setattr(agent_files, "put_work", change_too)
    result = made.save(plan, **NEW)
    assert (result["code"], result["plan"]["fields"]["purpose"]) == ("file_changed", "Coding Agent 改的")
    assert made.text().purpose == "Coding Agent 改的" and made.puts() == []
    assert agent_files.all_work(server.this_place()) == []


def test_a_file_with_only_other_newlines_needs_no_question(made):
    plan = made.plan()
    made.path.write_bytes(made.path.read_bytes() + b"\n\n")
    assert made.is_updated(made.save(plan, **NEW))


# --- 再試一次


def half_updated(made):
    made.platform.failures["PUT", f"/agents/{made.number}"] = (500, {})
    made.save(**NEW)
    made.platform.failures.clear()
    made.platform.sent.clear()


def test_again_shows_the_two_versions_when_the_platform_changed(made):
    half_updated(made)
    old = open_row(made)
    assert old["window"] == "continue"
    made.agent["instruction"] = MEMBER
    assert open_row(made)["window"] == "different"
    result = made.nothing_changed(lambda: press(made, old, "go_on"))
    assert (result["code"], result["plan"]["window"]) == ("platform_moved", "different")
    assert made.is_updated(press(made, result["plan"], "use_project"))


def test_again_shows_a_file_that_changed_later(made):
    half_updated(made)
    old = open_row(made)
    made.write(**NEW, tools="我的工具")
    made.path.write_bytes(made.path.read_bytes() + b"\xe5\xb0\x8d\n")
    result = made.nothing_changed(lambda: press(made, old, "go_on"))
    assert (result["code"], result["plan"]["window"]) == ("file_changed", "review")


def test_again_still_opens_when_the_platform_does_not_answer(made):
    half_updated(made)
    made.platform.failures["GET", f"/agents/{made.number}"] = (500, {})
    assert open_row(made)["window"] == "continue"


# --- git puts back an old version (section 2.6)


def git(made, *command):
    subprocess.run(["git", "-c", "user.name=x", "-c", "user.email=x@example.com", "-c", "core.autocrlf=false",
                    *command], cwd=made.project.root, check=True, capture_output=True)


def test_the_file_and_the_record_go_back_together(made):
    git(made, "init")
    git(made, "add", "agents", "agents.json")
    git(made, "commit", "-m", "first")
    assert made.is_updated(made.save(**NEW))
    git(made, "checkout", "--", "agents")
    assert (made.text().purpose, made.record["sent"]["purpose"]) == (FIELDS["purpose"], FIELDS["purpose"])

    assert (row()["state"], row()["label"], row()["buttons"][0]) == ("changed", "有修改，還沒送出", SEE_AND_UPDATE)
    made.platform.sent.clear()
    plan = made.nothing_changed(lambda: open_row(made))
    assert (plan["window"], plan["before"]["purpose"], plan["fields"]["purpose"]) == (
        "review", NEW["purpose"], FIELDS["purpose"])
    assert made.nothing_changed(made.plan)["unsent"]
    assert press(made, plan, "send")["ok"]
    assert made.agent["description"] == f"海盜店長：{FIELDS['purpose']}" and is_latest(made)


def test_only_the_record_goes_back(made):
    old = agent_files.record_path(made.project.root, made.file).read_bytes()
    made.save(**NEW)
    agent_files.record_path(made.project.root, made.file).write_bytes(old)
    assert row(check=True)["state"] == "latest"
    assert open_row(made)["window"] == "equal"


# --- the plan


def test_a_window_that_is_open_too_long(made, monkeypatch):
    now = [0.0]
    monkeypatch.setattr(server.STATE.agents, "_clock", lambda: now[0])
    made.write(**NEW)
    plan = open_row(made)
    now[0] = project_agents.PLAN_SECONDS + 1.0
    assert made.nothing_changed(lambda: press(made, plan, "send"))["code"] == "plan_old"
    assert made.is_updated(press(made, open_row(made), "send"))


def test_a_plan_has_only_the_choices_of_its_window(made):
    made.write(**NEW)
    plan = open_row(made)
    for choice in ("use_project", "use_platform", "save", "go_on"):
        assert made.nothing_changed(lambda: press(made, plan, choice))["code"] == "wrong_choice"


# --- the rules


RECORD = {"platform_name": "pirate_k3f9a2c7", "sent": FIELDS, "platform": {"description": "x", "instruction": "y"},
          "mcp_id": 3, "tool_names": ["list_my_tools", "use_my_tool"]}
SETTINGS = agent_files.Settings(**FIELDS)


@pytest.mark.parametrize("description, platform_name, name, purpose", [
    ("海盜店長：賣點心：便宜", "other", "海盜店長", "賣點心：便宜"),       # only the first ：
    ("別的名字：賣點心", "pirate_k3f9a2c7", "別的名字", "賣點心"),
    ("別的名字：賣點心", "other", "海盜店長", "別的名字：賣點心"),          # nobody knows that it is a name
    ("字" * 31 + "：賣點心", "pirate_k3f9a2c7", "海盜店長", "字" * 31 + "：賣點心"),
    ("賣\r\n  點心", "pirate_k3f9a2c7", "海盜店長", "賣 點心")])
def test_the_name_and_the_purpose_of_a_description(description, platform_name, name, purpose):
    found = agent_compare.from_platform({"description": description, "instruction": "個性"},
                                        {**RECORD, "platform_name": platform_name}, SETTINGS)
    assert (found.name, found.purpose, found.personality) == (name, purpose, "個性")
