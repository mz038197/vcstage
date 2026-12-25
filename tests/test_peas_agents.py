"""建立, 修改 and 刪除 with the agent 來源 PEAS (docs/adr/0014), and the question before the change to it. Only the HTTP
entries are used: the stage, the 確認視窗 and shell/agent.py. PEAS runs in 模擬模式."""

import json
import os
import time
from pathlib import Path

import pytest
import requests
from clients import this_computer
from test_agent_command import run, run_raw
from test_agent_list import PIRATE, TEACHER, a_list, project  # noqa: F401  (project is a fixture)
from test_agent_source import CAPTAIN, COOK, classroom, real, words  # noqa: F401  (fixtures)
from window_project import Project

from shell import agent_files, mock, peas_agents, peas_install, router_link, server
from shell.mitac import NetworkError

FIELDS = {"name": "船長", "purpose": "開船", "personality": "你是一位船長。"}
RECORD = {"space_id": 2, "agent_id": 501, "platform_name": "captain", "app_id": 502,
          "sent": {"name": "船長", "purpose": "開船", "tools": "我的工具", "personality": "你是一位船長。"},
          "platform": {"description": "", "instruction": ""}, "mcp_id": None, "tool_names": [], "made_mcp_entry": False,
          "tools_waiting": False}


class Peas(Project):
    """The classroom with PEAS and the open 確認視窗."""

    def __init__(self, classroom, window):  # noqa: F811
        super().__init__(classroom.root, window)
        self.room = classroom

    def make(self, **changes):
        return self.answer(self.plan("create"), "make", fields={**FIELDS, **changes})

    def edit(self, file, **changes):
        plan = self.plan("edit", file)
        return self.answer(plan, "save", fields={**plan["fields"], **changes})

    def delete(self, file):
        return self.answer(self.plan("delete", file), "delete")

    def listed(self):
        answer = this_computer().get("/api/project-agents")
        assert answer.status_code == 200, answer.text
        assert this_computer().get("/api/project-agents/check").json() == answer.json()   # nobody else to ask
        return answer.json()

    def rows(self):
        return {row["file"]: row for row in self.listed()["agents"]}

    def says(self, text="你好"):
        return words(self.room.say(text))

    def page(self, file, script):
        (server.STAGE / file).write_text(f"<script>{script}</script>", encoding="utf-8")

    def record(self, file, **changes):
        agent_files.write_record(self.root, file, {**RECORD, **changes})

    def saved(self):
        """All files of the student, and the chats."""
        return self.files(), self.room.sessions()


@pytest.fixture
def window(classroom, tmp_path, monkeypatch):  # noqa: F811
    for name in ("SPACE_ID", "APP_ID"):   # no old project
        monkeypatch.setenv(f"MITAC_{name}", "")
    stage = tmp_path / "stage"
    stage.mkdir(exist_ok=True)
    monkeypatch.setattr(server, "STAGE", stage)
    monkeypatch.setattr(server, "ROOT", classroom.root)
    for name in ("agents", "peas_agents", "commands", "agent_window"):
        monkeypatch.setattr(server.STATE, name, None)
    port = server.start_agent_window(8790)
    assert port, server.STATE.agent_window_problem
    yield port
    port.stop()


@pytest.fixture
def peas(classroom, window):  # noqa: F811
    server.AGENTS_FILE.unlink()   # a project that never used Agent Builder
    assert classroom.choose("peas").status_code == 200
    return Peas(classroom, window)


@pytest.fixture
def ship(peas):
    """Two agents, and a chat with each. The 聊天對象 is the captain."""
    peas.room.write_agent("captain", CAPTAIN)
    peas.room.write_agent("cook", COOK)
    peas.room.talk_to("廚師")
    peas.room.say("做菜")
    peas.room.talk_to("船長")
    peas.room.say("開船")
    return peas


# --- the list


def test_the_list_has_the_agents_with_an_agent_file_and_nothing_to_send(ship):
    server.AGENTS_FILE.write_text(json.dumps(a_list({**TEACHER, "app_id": 21}, default="出題老師")), encoding="utf-8")   # only on Agent Builder
    listed = ship.listed()
    assert [(row["name"], row["purpose"], row["agent_state"], row["can_chat"]) for row in listed["agents"]] == [
        ("船長", "開船", "ok", True), ("廚師", "做菜", "ok", True)]
    assert "送出" not in json.dumps(listed, ensure_ascii=False)
    assert "agent_list" in ship.room.status()["source"]["features"] and listed["window"]["url"]


def test_a_broken_agent_file_is_in_the_list_with_its_reason(ship):
    (ship.root / "agents" / "cook.md").write_text("---\n名字：廚師\n", encoding="utf-8")
    row = ship.rows()["cook"]
    assert (row["agent_state"], row["can_chat"]) == ("failed", False)
    assert "cook.md" in row["text"] and "cook.md" in row["to_copy"]
    agent = ship.plan("agent", "cook")["agent"]
    assert agent["next"]["text"] == row["text"] and [one["ask"]["do"] for one in agent["mine"]] == ["delete"]
    refused = ship.plan("edit", "cook")
    assert not refused["ok"] and "cook.md" in refused["message"]
    assert ship.rows()["captain"]["agent_state"] == "ok"


def test_the_window_of_an_agent_has_its_pages_and_two_buttons(ship):
    ship.page("sea.html", 'agent.ask("走", {agent: "船長"})')
    agent = ship.plan("agent", "captain")["agent"]
    assert (agent["name"], agent["purpose"], agent["agent_state"], agent["next"]) == ("船長", "開船", "ok", None)
    assert [page["file"] for page in agent["pages"]] == ["sea.html"] == [page["file"] for page in ship.rows()["captain"]["pages"]]
    assert [one["ask"] for one in agent["mine"]] == [{"do": "edit", "file": "captain"}, {"do": "delete", "file": "captain"}]
    assert agent["model"] == {"chosen": None, "open": [{"id": None, "name": "自動"}], "note": None}   # 模擬模式 asks no router


# --- 建立 and 修改


def test_a_new_agent_can_chat_at_once(peas):
    made = peas.make()
    assert made["ok"] and made["name"] == "船長"
    assert list(peas.rows()) == [made["file"]]
    assert peas.listed()["window"]["made"] == {"name": "船長", "app_id": made["file"]}   # for 和它聊
    assert "船長" in peas.says()
    assert not (peas.root / "agents.json").exists() and not agent_files.record_path(peas.root, made["file"]).exists()


def test_the_window_works_without_a_login(peas, monkeypatch):
    monkeypatch.setattr(server.STATE, "client", None)
    assert peas.edit(peas.make()["file"], purpose="掌舵")["ok"]


def test_wrong_fields_and_a_name_that_is_used_make_nothing(ship):
    before = ship.saved()
    assert set(ship.make(name="", purpose="")["fields"]) == {"name", "purpose"}
    assert ship.make(name="廚師")["code"] == "name_taken"
    assert ship.edit("captain", name="廚師")["code"] == "name_taken"
    assert ship.saved() == before
    assert ship.make(name="大副")["ok"] and ship.edit("captain", name="老船長")["ok"]


def test_the_next_message_uses_the_saved_texts(ship):
    assert ship.edit("captain", name="老船長", purpose="掌舵", personality="你很老了。")["ok"]
    said = ship.says()
    assert all(text in said for text in ("老船長", "掌舵", "你很老了。"))
    assert ship.room.sessions() == ["開船"]   # the same agent, so the same chat


def test_the_next_message_uses_what_the_coding_agent_wrote(ship):
    ship.room.write_agent("captain", agent_files.Settings("女船長", "找寶藏", "你很勇敢。"))
    said = ship.says()
    assert all(text in said for text in ("女船長", "找寶藏", "你很勇敢。"))


def test_a_save_keeps_the_first_tools_for_agent_builder(ship):
    ship.room.write_agent("captain", agent_files.Settings("船長", "開船", "你是一位船長。", agent_files.ALL_TOOLS))
    assert ship.edit("captain", purpose="掌舵")["ok"]
    assert agent_files.read_all(ship.root)["captain"].settings == agent_files.Settings(
        "船長", "掌舵", "你是一位船長。", agent_files.ALL_TOOLS)


def test_a_save_does_not_write_over_the_coding_agent(ship):
    plan = ship.plan("edit", "captain")
    ship.room.write_agent("captain", agent_files.Settings("船長", "找寶藏", "你很勇敢。"))
    before = ship.saved()
    stopped = ship.answer(plan, "save", fields={**plan["fields"], "purpose": "掌舵"})
    assert (stopped["code"], stopped["plan"]["fields"]["purpose"]) == ("file_changed", "找寶藏")
    assert ship.saved() == before
    assert ship.answer(stopped["plan"], "save", fields={**plan["fields"], "purpose": "掌舵"})["ok"]   # 用我打的
    assert "掌舵" in ship.says()


def test_a_new_name_says_which_pages_to_change(ship):
    ship.page("sea.html", 'agent.ask("走", {agent: "船長"})')
    assert ship.plan("edit", "captain")["names"] == [{"name": "船長", "pages": ["sea.html"], "maybe": []}]
    renamed = ship.edit("captain", name="老船長")
    assert "sea.html" in renamed["rename"]["say"] and "老船長" in renamed["rename"]["say"]
    assert "rename" not in ship.edit("captain", purpose="掌舵")


# --- the same agent with both sources


def on_both(ship):
    """The captain is also on Agent Builder. There it still has the name 大船長, and pages know it as 小船長 too."""
    ship.record("captain")
    entry = {"name": "大船長", "purpose": "開船", "app_id": 502, "app_name": "captain", "agent_id": 501,
             "agent_name": "captain", "other_names": ["小船長"]}
    server.AGENTS_FILE.write_text(json.dumps(a_list(entry, default="大船長")), encoding="utf-8")


def test_the_names_that_work_with_agent_builder_work_with_peas(ship):
    on_both(ship)
    for file, name in (("a.html", "船長"), ("b.html", "大船長"), ("c.html", "小船長")):
        ship.page(file, f'agent.ask("走", {{agent: "{name}"}})')
    ship.page("d.html", 'agent.ask("走")')
    row = ship.rows()["captain"]
    assert {page["file"] for page in row["pages"]} == {"a.html", "b.html", "c.html"}
    assert [page["file"] for page in row["unnamed_pages"]] == ["d.html"]   # the 預設 agent
    assert ship.rows()["cook"]["pages"] == []


def test_an_agent_made_with_peas_goes_to_agent_builder_later(ship):
    file = ship.make(name="大副")["file"]
    peas_agents.extra_path(ship.root, file).write_text('{"model": "x"}', encoding="utf-8")   # Agent Builder never reads it
    assert ship.room.choose("agent_builder").status_code == 200
    server.AGENTS_FILE.write_text(json.dumps(a_list({**PIRATE, "app_id": 11})), encoding="utf-8")
    rows = this_computer().get("/api/project-agents").json()["agents"]
    assert {row["file"]: row["state"] for row in rows if row["file"]} == dict.fromkeys(["captain", "cook", file], "not_sent")
    plan = ship.plan("send", file)
    assert plan["ok"] and plan["fields"]["name"] == "大副" and "source" not in plan


def test_a_window_from_before_the_change_does_nothing(ship):
    plan = ship.plan("edit", "captain")
    ship.room.choose("agent_builder")
    before = ship.files()
    assert ship.answer(plan, "save", fields={**plan["fields"], "purpose": "掌舵"})["code"] == "plan_old"
    assert ship.files() == before
    ship.room.choose("peas")
    assert ship.answer(plan, "save", fields={**plan["fields"], "purpose": "掌舵"})["ok"]


# --- 刪除


def test_a_delete_takes_the_agent_file_and_its_chats(ship):
    peas_agents.extra_path(ship.root, "captain").write_text("{}", encoding="utf-8")
    peas_agents.extra_path(ship.root, "cook").write_text("{}", encoding="utf-8")
    ship.page("sea.html", 'agent.ask("走", {agent: "船長"})')
    plan = ship.plan("delete", "captain")
    assert (plan["pages"], plan["is_partner"]) == (["sea.html"], True)
    assert "captain" in ship.rows()   # nothing before the student confirms
    assert ship.answer(plan, "delete")["ok"]
    assert sorted(path.name for path in (ship.root / "agents").iterdir()) == ["cook.md", "cook.peas.json"]
    assert not [path for path in ship.files() if "captain" in path]
    assert ship.room.status()["partner"] == "gone"
    ship.room.talk_to("廚師")
    assert ship.room.sessions() == ["做菜"]
    ship.room.write_agent("captain", CAPTAIN)   # a new one with the same file name
    ship.room.talk_to("船長")
    assert ship.room.sessions() == []
    ship.room.say("新的開始")
    assert ship.room.sessions() == ["新的開始"]


def test_a_broken_agent_can_be_deleted(ship):
    (ship.root / "agents" / "cook.md").write_text("壞了", encoding="utf-8")
    assert ship.delete("cook")["ok"] and list(ship.rows()) == ["captain"]


def refuses(ship, plan=None):
    """The window does not open, or its press deletes nothing. It gives the answer."""
    before = ship.saved()
    answer = ship.answer(plan, "delete") if plan else ship.plan("delete", "captain")
    assert not answer["ok"] and ship.saved() == before
    return answer


@pytest.mark.parametrize("when", ["before the window", "while the window is open"])
def test_an_agent_that_is_also_on_agent_builder_stays(ship, when):
    plan = None if when == "before the window" else ship.plan("delete", "captain")
    ship.record("captain")
    refused = refuses(ship, plan)
    assert refused["code"] == "on_agent_builder" and "換回 Agent Builder" in refused["message"]
    assert ship.delete("cook")["ok"]


def test_a_record_that_nobody_can_read_counts_as_on_agent_builder(ship):
    agent_files.record_path(ship.root, "captain").write_text("<<<<<<< HEAD\n", encoding="utf-8")
    assert refuses(ship)["code"] == "on_agent_builder"


@pytest.mark.parametrize("part", ["agents", "work"])
def test_what_this_computer_sent_counts_as_on_agent_builder(ship, part):
    """git lost the 建立記錄, or the 建立 is half done."""
    item = {"file": "captain", "folder": str(ship.root), "base_url": "http://p", "account": "a@b.c", "space_id": 2}
    data = {"agents": [], "work": []}
    agent_files.write_json(agent_files.made_path(ship.root), {**data, part: [item]})
    assert refuses(ship)["code"] == "on_agent_builder"
    agent_files.write_json(agent_files.made_path(ship.root), {**data, part: [{**item, "folder": "D:/another"}]})
    assert ship.plan("delete", "captain")["ok"]


def test_an_agent_that_answers_now_stays(ship, monkeypatch):
    plan = ship.plan("delete", "captain")
    with server.ANSWERING.hold("peas", "captain"):
        assert refuses(ship, plan)["code"] == "chat_running"
    with monkeypatch.context() as during:   # a message that did not reach its agent yet
        during.setattr(server.STATE, "messages", 1)
        assert refuses(ship, plan)["code"] == "chat_running"
    with server.ANSWERING.hold("peas", "cook"):
        assert ship.answer(plan, "delete")["ok"]


def test_a_changed_agent_shows_again_before_the_delete(ship):
    plan = ship.plan("delete", "captain")
    ship.room.write_agent("captain", agent_files.Settings("船長", "找寶藏", "你很勇敢。"))
    refused = refuses(ship, plan)
    assert refused["code"] == "file_changed"
    assert ship.answer(refused["plan"], "delete")["ok"]


@pytest.mark.parametrize("error", [OSError(13, "Permission denied"), NetworkError("沒有回答")], ids=["a file", "PEAS"])
def test_when_the_chats_cannot_go_everything_stays(ship, monkeypatch, error):
    peas_agents.extra_path(ship.root, "captain").write_text('{"model": "x"}', encoding="utf-8")
    plan = ship.plan("delete", "captain")

    def fail(*_ids):
        raise error
    with monkeypatch.context() as during:
        during.setattr(server.STATE.peas, "delete_chats", fail)
        refused = refuses(ship, plan)
    assert refused["retry"] and "對話" in refused["message"]
    assert "船長" in ship.says("還在嗎")
    assert ship.delete("captain")["ok"]


@pytest.mark.parametrize("closed", ["captain.md", "captain.peas.json"])
def test_when_a_file_cannot_go_everything_stays(ship, monkeypatch, closed):
    """Another program has the file, as an editor on Windows."""
    peas_agents.extra_path(ship.root, "captain").write_text('{"model": "x"}', encoding="utf-8")
    plan, move = ship.plan("delete", "captain"), os.replace

    def refuse(source, target):
        if str(source).endswith(os.path.join("agents", closed)) and "deleted-agents" in str(target):
            raise PermissionError(13, "Permission denied", str(source))
        move(source, target)
    with monkeypatch.context() as during:
        during.setattr(os, "replace", refuse)
        refused = refuses(ship, plan)
    assert refused["retry"] and closed in refused["message"]
    assert ship.delete("captain")["ok"]


def test_a_file_that_cannot_go_back_does_not_keep_the_others_away(ship, monkeypatch):
    peas_agents.extra_path(ship.root, "captain").write_text('{"model": "x"}', encoding="utf-8")
    plan, move = ship.plan("delete", "captain"), os.replace

    def refuse(source, target):
        if "deleted-agents" in str(source) and str(source).endswith(".peas.json"):
            raise PermissionError(13, "Permission denied", str(source))
        move(source, target)

    def fail(*_ids):
        raise NetworkError("沒有回答")
    with monkeypatch.context() as during:
        during.setattr(os, "replace", refuse)
        during.setattr(server.STATE.peas, "delete_chats", fail)
        refused = ship.answer(plan, "delete")
    assert "captain.peas.json" in refused["message"] and ".vcstage/deleted-agents/" in refused["message"]
    assert (ship.root / ".vcstage" / "deleted-agents" / "captain.peas.json").read_text(encoding="utf-8") == '{"model": "x"}'
    assert "船長" in ship.says()


def test_a_deleted_agent_does_not_come_back_from_the_project_of_the_mock_mode(tmp_path, monkeypatch):
    """模擬模式 works with a copy, and brings new files of the Coding Agent into it."""
    here = tmp_path / "project"
    (here / "agents").mkdir(parents=True)
    source = here / "agents" / "captain.md"
    source.write_text(agent_files.as_text(CAPTAIN), encoding="utf-8")
    copy = mock.copy_agents(here)
    copied = copy / "agents" / "captain.md"
    copied.unlink()
    mock.copy_new_settings(here, copy)
    assert not copied.exists()
    os.utime(source, ns=(0, source.stat().st_mtime_ns + 10**9))   # the Coding Agent wrote it again
    mock.copy_new_settings(here, copy)
    assert copied.exists()


# --- the question before the change to PEAS


def change(classroom, **more):  # noqa: F811
    return this_computer().post("/api/agent-source", json={"source": "peas", **more})


def test_the_student_reads_which_agents_stay_behind(classroom, window):  # noqa: F811
    room = Peas(classroom, window)
    classroom.write_agent("captain", CAPTAIN)
    classroom.write_agent("cook", COOK)
    (classroom.root / "agents" / "cook.md").write_text("壞了", encoding="utf-8")
    room.page("shop.html", 'agent.ask("賣", {agent: "海盜店長"})')
    room.page("sea.html", 'agent.ask("走", {agent: "船長"})')
    room.page("new.html", 'agent.ask("嗨", {agent: "還沒有的人"})')   # no source has it
    classroom.source()   # the chat keeps its first 聊天對象
    before = room.files()
    asked = change(classroom)
    assert (asked.status_code, asked.json()["code"]) == (409, "agents_stay")
    agents = {one["name"]: one for one in asked.json()["agents"]}
    assert set(agents) == {"海盜店長", "出題老師", "cook"}
    assert agents["海盜店長"]["pages"] == ["shop.html"] and "cook.md" in agents["cook"]["why"]
    assert classroom.source() == "agent_builder" and room.files() == before
    assert change(classroom, confirmed=True).status_code == 200
    assert classroom.source() == "peas"
    assert classroom.choose("agent_builder").status_code == 200   # no question on the way back


def test_there_is_no_question_when_each_agent_works_with_peas(classroom, window):  # noqa: F811
    room = Peas(classroom, window)
    classroom.write_agent("captain", CAPTAIN)
    on_both(room)
    assert change(classroom).status_code == 200


def test_an_agent_of_the_list_with_an_agent_file_of_its_name_is_not_in_the_question(classroom, window):  # noqa: F811
    """A page asks by the name, and with PEAS it gets the agent of the file. The numbers of the platform do not count there."""
    Peas(classroom, window).page("shop.html", 'agent.ask("賣", {agent: "海盜店長"})')
    classroom.write_agent("pirate", agent_files.Settings("海盜店長", "賣點心", "你是一位海盜。"))
    classroom.write_agent("teacher", agent_files.Settings("出題老師", "出題", "你是一位老師。"))
    assert change(classroom).status_code == 200


def test_an_agent_file_that_does_not_work_or_has_another_name_leaves_the_agent_in_the_question(classroom, window):  # noqa: F811
    classroom.write_agent("teacher", agent_files.Settings("出題老師二號", "出題", "你是一位老師。"))
    (classroom.root / "agents" / "pirate.md").write_text("---\n名字：海盜店長\n---\n", encoding="utf-8")   # no 用途
    names = [one["name"] for one in change(classroom).json()["agents"]]
    assert {"海盜店長", "出題老師"} <= set(names) and "出題老師二號" not in names


# One test for each row of the table of VC-553 (which agents the question names). The other rows:
# A1 test_there_is_no_question_when_each_agent_works_with_peas, A4 and A9 the two tests above,
# A12 test_the_student_reads_which_agents_stay_behind, A13 and A14 test_an_agent_of_the_space_that_the_student_talks_to_...,
# A15 test_the_agent_of_an_old_project_is_in_the_question, A16 test_a_broken_list_is_a_question_too


@pytest.fixture
def shop(classroom, window):  # noqa: F811
    """The 名單 has one agent, 大店長. Pages can know it as 小店長 too, and it is the 預設 agent."""
    entry = {**PIRATE, "name": "大店長", "app_id": 11, "other_names": ["小店長"]}
    server.AGENTS_FILE.write_text(json.dumps(a_list(entry, default="大店長")), encoding="utf-8")
    room = Peas(classroom, window)
    room.page("new.html", 'agent.ask("賣", {agent: "大店長"})')
    room.page("none.html", 'agent.ask("賣")')
    return room


def has_file(shop, name, file="shop"):
    shop.room.write_agent(file, agent_files.Settings(name, "賣點心", "你是一位店長。"))


def stays(shop):
    """{name: its pages} of the question, or {} when there is none."""
    answer = change(shop.room)
    if answer.status_code == 200:
        return {}
    assert answer.json()["code"] == "agents_stay"
    agents = answer.json()["agents"]
    assert len(agents) == len({one["name"] for one in agents})
    return {one["name"]: set(one["pages"]) for one in agents}


OLD_NAME = 'agent.ask("賣", {agent: "小店長"})'
NOT_SURE = 'const who = "小店長"; agent.ask("賣", {agent: who})'


def test_a2_a_broken_agent_file_is_there_with_its_reason_and_its_pages(shop):
    has_file(shop, "大店長")
    (shop.root / "agents" / "cook.md").write_text("---\n名字：廚師\n---\n", encoding="utf-8")   # no 用途
    shop.page("food.html", 'agent.ask("煮", {agent: "廚師"})')
    [one] = change(shop.room).json()["agents"]
    assert (one["name"], one["pages"]) == ("cook", ["food.html"]) and "cook.md" in one["why"]


def test_a3_an_agent_that_peas_does_not_have_is_there_with_all_its_pages(shop):
    shop.page("old.html", OLD_NAME)
    shop.page("maybe.html", NOT_SURE)
    assert stays(shop) == {"大店長": {"new.html", "none.html", "old.html", "maybe.html"}}


def test_a5_an_old_name_that_peas_does_not_find_is_there_with_only_its_pages(shop):
    has_file(shop, "大店長")
    shop.page("old.html", OLD_NAME)
    assert stays(shop) == {"小店長": {"old.html"}}


def test_a6_an_old_name_that_another_agent_file_has_is_not_there(shop):
    has_file(shop, "大店長")
    has_file(shop, "小店長", "small")
    shop.page("old.html", OLD_NAME)
    assert stays(shop) == {}


def test_a7_a_page_without_a_name_gets_the_default_agent_by_its_name(shop):
    has_file(shop, "大店長")
    assert stays(shop) == {}
    assert this_computer().post("/api/agent/ask", json={"question": "賣"}).json().get("agent") == "大店長"


def test_a8_a_page_that_only_has_the_old_name_as_a_text_counts_too(shop):
    has_file(shop, "大店長")
    shop.page("maybe.html", NOT_SURE)
    assert stays(shop) == {"小店長": {"maybe.html"}}


def test_a10_when_only_the_old_name_works_the_name_of_now_is_there(shop):
    has_file(shop, "小店長")
    shop.page("old.html", OLD_NAME)
    assert stays(shop) == {"大店長": {"new.html", "none.html"}}


def test_a11_another_name_of_an_agent_with_its_own_file_is_there_when_peas_does_not_find_it(shop, monkeypatch):
    """git lost the 建立記錄. This computer still knows which agent of the 名單 the file made, but PEAS reads only the project."""
    monkeypatch.setenv("MITAC_BASE_URL", "http://mock.local")
    monkeypatch.setenv("MITAC_EMAIL", "student@example.com")
    has_file(shop, "店長")
    entry = {**PIRATE, "name": "大店長", "agent_id": 501, "app_id": 502, "agent_name": "captain", "other_names": ["小店長"]}
    server.AGENTS_FILE.write_text(json.dumps(a_list(entry, default="")), encoding="utf-8")
    agent_files.put_made(server.this_place(), "shop", {**RECORD, "version": agent_files.RECORD_VERSION})
    shop.page("new.html", 'agent.ask("賣", {agent: "店長"})')
    assert stays(shop) == {}   # it has its own file, and no page uses the other names
    assert shop.room.choose("agent_builder").status_code == 200
    shop.page("old.html", OLD_NAME)
    assert stays(shop) == {"小店長": {"old.html"}}


# The next three agents are not in the 名單, so Agent Builder does not find their names either.


def not_in_the_list(shop, name="船長"):
    """agents/captain.md with this name. Its 建立記錄 still has the name 船長, and a page writes that name."""
    has_file(shop, "大店長")
    has_file(shop, name, "captain")
    shop.record("captain")
    shop.page("old.html", 'agent.ask("走", {agent: "船長"})')


def test_a17_an_old_name_that_only_the_record_has_is_not_there(shop):
    not_in_the_list(shop, "新船長")
    assert stays(shop) == {}


def test_a18_an_agent_that_has_only_a_record_is_there_without_the_pages_that_no_source_answers(shop):
    not_in_the_list(shop)
    (shop.root / "agents" / "captain.md").unlink()
    assert stays(shop) == {"船長": set()}


def test_a19_a_broken_agent_file_has_only_the_pages_with_the_name_that_it_says(shop):
    not_in_the_list(shop)
    (shop.root / "agents" / "captain.md").write_text("---\n名字：新船長\n---\n", encoding="utf-8")   # no 用途
    shop.page("new_captain.html", 'agent.ask("走", {agent: "新船長"})')
    assert stays(shop) == {"船長": {"new_captain.html"}}


def test_the_agent_of_an_old_project_is_in_the_question(classroom, window, monkeypatch):  # noqa: F811
    server.AGENTS_FILE.unlink()
    monkeypatch.setenv("MITAC_SPACE_ID", "2")
    monkeypatch.setenv("MITAC_APP_ID", "76")
    Peas(classroom, window).page("shop.html", 'agent.ask("賣")')
    [one] = change(classroom).json()["agents"]
    assert "原來的 agent" in one["name"] and one["pages"] == ["shop.html"]
    monkeypatch.setenv("MITAC_APP_ID", "")
    assert change(classroom).status_code == 200


def test_an_agent_of_the_space_that_the_student_talks_to_is_in_the_question(classroom, window, monkeypatch):  # noqa: F811
    on_both(Peas(classroom, window))
    classroom.write_agent("captain", CAPTAIN)
    monkeypatch.setenv("MITAC_BASE_URL", "http://mock.local")
    monkeypatch.setenv("MITAC_EMAIL", "student@example.com")
    agent_files.write_chat(server.this_place(), 2, 900, 901, "組員的 agent", from_space=True)
    assert [one["name"] for one in change(classroom).json()["agents"]] == ["組員的 agent"]
    classroom.write_agent("mate", agent_files.Settings("組員的 agent", "幫忙", "你是一位組員。"))
    assert change(classroom).status_code == 200   # the project has an Agent 設定 with this name


def test_a_broken_list_is_a_question_too(classroom):  # noqa: F811
    server.AGENTS_FILE.write_text("{", encoding="utf-8")
    asked = change(classroom).json()
    assert (asked["code"], asked["agents"]) == ("agents_stay", []) and "agents.json" in asked["error"]
    assert change(classroom, confirmed=True).status_code == 200


def test_the_question_comes_before_the_installation(classroom, window, monkeypatch):  # noqa: F811
    started = []
    monkeypatch.setattr(server, "MOCK", False)
    monkeypatch.setattr(server, "PEAS_CLOSED", None)
    monkeypatch.setattr(server.STATE.peas_packages, "start", lambda *_given: started.append(1))
    assert change(classroom).json()["code"] == "agents_stay" and not started
    assert change(classroom, confirmed=True).json()["installing"] and started


def test_without_the_packages_of_peas_a_delete_changes_nothing(ship, monkeypatch):
    """The project came with git, and this computer did not install PEAS yet."""
    monkeypatch.setattr(server, "MOCK", False)
    monkeypatch.setattr(server, "PEAS_CLOSED", None)
    plan, before = ship.plan("delete", "captain"), ship.files()
    refused = ship.answer(plan, "delete")
    assert refused["code"] == "source_closed" and "什麼都沒有刪" in refused["message"]
    assert ship.files() == before
    assert ship.edit("captain", purpose="掌舵")["ok"]   # only a file


# --- the Coding Agent


@pytest.fixture
def command(ship):
    run_raw(ship.root)   # the files of the command are there from now on

    def ask(*words):
        before = ship.saved()
        code, answer = run(ship.root, *words)
        assert ship.saved() == before   # no command changes something
        return code, answer
    return ask


def test_status_says_what_peas_knows(ship, command):
    ship.page("sea.html", 'agent.ask("走", {agent: "船長"})')
    code, answer = command("status")
    assert (code, answer["source"], [row["file"] for row in answer["agents"]]) == (0, "peas", ["captain", "cook"])
    assert "登入，所以只看了" not in answer["message"] and "PEAS" in answer["message"]
    code, answer = command("status", "captain")
    assert (code, answer["agents"][0]["pages"][0]["file"], answer["agents"][0]["can_chat"]) == (0, "sea.html", True)
    assert command("status", "nobody")[1]["code"] == "no_such_file"


def test_send_says_that_a_good_file_counts_already(ship, command):
    code, answer = command("send", "captain")
    assert (code, answer["result"], answer["name"]) == (0, "unchanged", "船長") and "不用送出" in answer["message"]
    (ship.root / "agents" / "cook.md").write_text("壞了", encoding="utf-8")
    code, answer = command("send", "cook")
    assert (code, answer["code"]) == (1, "file_broken") and "cook.md" in answer["message"]


def test_send_and_status_say_that_peas_is_not_installed(ship, command, monkeypatch):
    """The same reason as for a page."""
    monkeypatch.setattr(server, "MOCK", False)
    asked = this_computer().post("/api/agent/ask", json={"question": "走", "agent": "船長"}).json()
    code, answer = run(ship.root, "send", "captain")
    assert (code, answer["code"], asked["code"]) == (1, "source_closed", "source_closed")
    assert answer["message"].endswith(asked["error"])   # before it come the words of the 模擬模式, in which the port opened
    assert "安裝 PEAS" in asked["error"]
    code, answer = run(ship.root, "status")
    assert code == 0 and asked["error"] in answer["message"] and len(answer["agents"]) == 2
    code, answer = run(ship.root, "delete", "captain")   # the window opens. It says why when nothing can be deleted
    assert (code, answer["code"]) == (3, "waiting")


def test_status_says_that_the_link_is_missing(ship, command, monkeypatch):
    assert "連結" not in command("status")[1]["message"]   # 模擬模式 needs none
    monkeypatch.setattr(server, "MOCK", False)
    monkeypatch.setattr(peas_install, "python", lambda _root: (Path("python"), None))
    link = router_link.path(ship.root)
    for problem, data in ((router_link.WHY["none"], None), (router_link.WHY["expired"], {"stopped": True}),
                          (None, {"key": "a-key", "ends_at": time.time() + 60})):
        if data:
            agent_files.write_json(link, data)
        code, answer = run(ship.root, "status", "captain")
        assert code == 0 and (problem in answer["message"] if problem else "連結" not in answer["message"])
        assert run(ship.root, "send", "captain")[0] == 0   # the file is good


@pytest.mark.parametrize("words", [("list",), ("use", "88", "出題老師")])
def test_the_commands_of_the_space_say_why_they_do_not_work(command, words):  # noqa: F811
    code, answer = command(*words)
    assert (code, answer["code"]) == (1, "only_agent_builder") and "PEAS" in answer["message"]


def test_delete_only_opens_the_window(ship, command):
    code, answer = command("delete", "captain")
    assert (code, answer["code"]) == (3, "waiting")
    request = ship.listed()["request"]
    assert (request["do"], request["file"], request["state"]) == ("delete", "captain", "waiting")
    plan = ship.plan(request["do"], request["file"])
    assert ship.answer(plan, "delete", agent=request["number"])["ok"]
    ship.room.talk_to("廚師")
    assert "已經做完" in command("status")[1]["message"]


def test_delete_says_that_the_agent_is_on_agent_builder(ship, command):
    ship.record("captain")
    code, answer = command("delete", "captain")
    assert (code, answer["code"]) == (1, "on_agent_builder") and ship.listed()["request"] is None


def test_the_windows_of_agent_builder_say_that_they_are_not_for_peas(ship):
    assert ship.plan("send", "captain")["code"] == "no_send"
    for do in ("connect", "agent"):
        assert ship.plan(do, name="出題老師", agent_id=88)["code"] == "only_agent_builder"


# --- where PEAS cannot run


def test_a_closed_peas_changes_nothing(ship, monkeypatch):
    plan, before = ship.plan("delete", "captain"), ship.files()
    monkeypatch.setattr(server, "MOCK", False)
    monkeypatch.setattr(server, "PEAS_CLOSED", "這個版本還不能用 PEAS。")
    assert ship.answer(plan, "delete")["code"] == "source_closed" == ship.plan("create")["code"]

    assert ship.files() == before


def test_the_window_of_peas_still_refuses_another_web_site(ship):
    answer = requests.post(ship.window.url + "window/plan", json={"do": "delete", "file": "captain"}, timeout=15,
                           headers={"Origin": "http://evil.example"})
    assert answer.status_code == 403
