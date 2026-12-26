"""python -m shell.agent: the commands of the Coding Agent (docs/design/make-agent.md, section 5).

The tests really run the command in the project folder, against the open window and the fake platform."""

import json
import os
import shutil
import socket
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest
import requests
from clients import another_computer, this_computer
from window_project import FIELDS, folder, listed, platform, project  # noqa: F401 (fixtures)

from shell import agent, agent_command, agent_files, mock, server

REPO = Path(__file__).resolve().parent.parent
ALL = "vans-mcp 全部"
VCSTAGE = "http://127.0.0.1:8790/"
PERSONALITY = "這一段只有平台上有"


def run_raw(root, *words, **env):
    """The command as a Coding Agent runs it. The folder has only the two files that the command needs."""
    if not (root / "shell").exists():
        (root / "shell").mkdir()
        for name in ("__init__.py", "agent.py"):
            shutil.copy(REPO / "shell" / name, root / "shell" / name)
    names = {key: value for key, value in os.environ.items() if key not in ("PYTHONIOENCODING", "PYTHONUTF8")}
    return subprocess.run([sys.executable, "-m", "shell.agent", *words], cwd=root, capture_output=True, timeout=60,
                          env={**names, "PYTHONDONTWRITEBYTECODE": "1", **env})


def run(root, *words, **env):
    """(the exit code, the JSON)"""
    done = run_raw(root, *words, **env)
    assert done.stderr == b"", done.stderr.decode("utf-8", "replace")
    return done.returncode, json.loads(done.stdout.decode("utf-8"))


class Student:
    """The project with the commands, and the browser of the student."""

    def __init__(self, project, platform):
        self.project, self.platform, self.root = project, platform, project.root
        run_raw(self.root)   # the files of the command are there from now on

    def write(self, file="pirate_shop", **changes):
        path = agent_files.settings_path(self.root, file)
        path.parent.mkdir(exist_ok=True)
        path.write_text(agent_files.as_text(agent_files.Settings(**{**FIELDS, **changes})), encoding="utf-8")

    def write_page(self, file, script):
        (self.root / "stage").mkdir(exist_ok=True)
        (self.root / "stage" / file).write_text(f"<script>{script}</script>", encoding="utf-8")

    def __call__(self, *words):
        return run(self.root, *words)

    def send(self, file="pirate_shop"):
        return self("send", file)

    def made(self, file="pirate_shop", **changes):
        """An agent that the command made. platform.sent is empty after it."""
        self.write(file, **changes)
        code, answer = self.send(file)
        assert (code, answer.get("result")) == (0, "created"), answer
        self.platform.sent.clear()
        return self.platform.agents[answer["agent_id"]]

    def changes_nothing(self, *words):
        files, sent = self.project.files(), list(self.platform.sent)
        answer = self(*words)
        assert self.project.files() == files and self.platform.sent == sent
        return answer

    def waits(self, *words):
        """The command changes nothing and opens a window. It gives what the browser gets."""
        code, answer = self.changes_nothing(*words)
        assert (code, answer["ok"], answer["code"]) == (3, False, "waiting"), answer
        assert answer["url"] == VCSTAGE and VCSTAGE in answer["message"] and answer["why"]
        return self.request()

    def request(self):
        return listed()["request"]

    def open(self, request):
        """The browser opens the window that the command asked for."""
        assert request["state"] == "waiting"
        more = {key: request[key] for key in ("name", "agent_id", "want") if key in request}
        plan = self.project.plan(request["do"], request.get("file"), **more)
        assert plan["ok"], plan
        return plan

    def press(self, request, plan, choice, **given):
        return self.project.answer(plan, choice, agent=request["number"], **given)

    def cancel(self, request):
        assert self.project.ask_window("window/cancel", agent=request["number"]) == {"ok": True}

    def row(self, file="pirate_shop"):
        code, answer = self("status", file)
        assert code == 0, answer
        return answer["agents"][0]


@pytest.fixture
def student(project, platform, monkeypatch):
    monkeypatch.setattr(server, "STAGE", project.root / "stage")
    return Student(project, platform)


@pytest.fixture
def teacher(platform):
    """An agent that somebody made on Agent Builder, and that can chat."""
    platform.agents[88] = {"id": 88, "name": "quiz_teacher", "type": "llm", "description": "出選擇題",
                           "instruction": PERSONALITY, "tools": {"mcps": [{"mcp_id": 77}]}}
    platform.apps[81]["parent_agent_id"] = 88
    return platform.agents[88]


@pytest.fixture
def vans_mcp(platform):
    platform.mcp_servers = [{"id": 3, "mcp_name": "vans-mcp", "url": "https://mcp.vanscoding.com/mcp"}]
    platform.mcp_tools = {3: ["list_my_tools", "use_my_tool", "calendar"]}


# --- send


def test_send_makes_the_agent_and_updates_it(student, platform):
    student.write()
    code, answer = student.send()
    assert (code, answer["ok"], answer["result"], answer["file"], answer["name"]) == \
        (0, True, "created", "pirate_shop", "海盜店長")
    assert answer["message"].startswith("「海盜店長」建好了，網頁可以找它了。請在網頁寫明名字。")
    assert student.project.names()["agents"][0]["agent_id"] == answer["agent_id"]

    platform.sent.clear()
    student.write(personality="你是一位很兇的海盜。")
    code, answer = student.send("agents/pirate_shop.md")
    assert (code, answer["result"]) == (0, "updated") and answer["message"].startswith("「海盜店長」更新好了。")
    assert [body for _method, _path, body in platform.sent] == [{"instruction": "你是一位很兇的海盜。"}]
    assert len(platform.agents) == 1


def test_send_with_nothing_new_sends_nothing(student, platform, vans_mcp):
    made = student.made()
    assert student.send() == (0, {"ok": True, "result": "unchanged", "file": "pirate_shop", "name": "海盜店長",
                                  "agent_id": made["id"], "message": "「海盜店長」已經是最新，沒有送出東西。", "details": None})
    assert platform.sent == []


def test_an_agent_that_waits_for_its_tools_gets_the_new_text(student):
    made = student.made()
    assert student.row()["state"] == "tools_waiting"
    student.write(personality="新的")
    assert student.send()[1]["result"] == "updated" and made["instruction"] == "新的"
    code, answer = student.send()
    assert (code, answer["result"]) == (0, "unchanged") and answer["message"].startswith("「海盜店長」還沒有接上工具。")


def test_send_connects_the_tools_later(student, vans_mcp, platform):
    platform.mcp_servers, servers = [], platform.mcp_servers
    made = student.made()
    platform.mcp_servers = servers
    code, answer = student.send()
    assert (code, answer["result"]) == (0, "updated") and "use_my_tool" in json.dumps(made["tools"])


def test_an_agent_that_is_only_missing_in_the_list_is_connected(student, platform, vans_mcp):
    student.made()
    path = student.root / "agents.json"
    path.write_text(json.dumps({**student.project.names(), "default": "", "agents": []}), encoding="utf-8")
    code, answer = student.send()
    assert (code, answer["result"], answer["message"]) == (0, "connected", "「海盜店長」接上了，網頁可以找它了。")
    assert platform.sent == [] and len(student.project.names()["agents"]) == 1


def test_send_goes_on_after_an_interruption_and_then_updates(student, platform):
    student.write()
    platform.failures["POST", "/apps"] = (500, {})
    code, answer = student.send()
    assert (code, answer["ok"], answer["code"]) == (1, False, "platform_error")
    assert student.row()["state"] == "half"
    platform.failures.clear()
    student.write(personality="改過的")
    code, answer = student.send()
    assert (code, answer["result"]) == (0, "created") and "再更新一次" not in answer["message"]
    assert [one["instruction"] for one in platform.agents.values()] == ["改過的"]


def test_a_new_name_says_which_files_to_change(student):
    student.made()
    student.write_page("shop.html", 'agent.ask("q", { agent: "海盜店長" })')
    student.write(name="海盜船長")
    code, answer = student.send()
    assert (code, answer["result"], answer["name"]) == (0, "updated", "海盜船長")
    assert "shop.html" in answer["message"] and "「海盜店長」" in answer["message"]
    row = student.row()
    assert "shop.html" in row["rename"]["say"] and [page["file"] for page in row["pages"]] == ["shop.html"]


def test_an_agent_of_the_space_with_the_same_name_is_a_reminder(student, teacher):
    teacher["name"] = "海盜店長"
    student.write()
    code, answer = student.send()
    assert (code, answer["result"]) == (0, "created") and "同名" in answer["message"] and "編號 88" in answer["message"]


# --- send: what the student must choose. It changes nothing, and a window opens


def test_two_spaces_are_a_choice(student, monkeypatch):
    student.write()
    monkeypatch.setattr(server.STATE.client, "list_spaces", lambda: [{"id": 2, "name": "A"}, {"id": 3, "name": "B"}])
    request = student.waits("send", "pirate_shop")
    assert request == {"number": 1, "state": "waiting", "do": "send", "file": "pirate_shop"}
    plan = student.open(request)
    assert plan["window"] == "review" and student.press(request, plan, "send", space_id=2)["ok"]
    code, answer = student("status")
    assert (code, answer["request"]["state"], answer["request"]["message"]) == (0, "answered", "學生選好了，已經做完。")


def test_a_change_on_the_platform_is_a_choice(student):
    made = student.made()
    made["instruction"] = "組員改的"
    student.write(personality="我改的")
    assert student.open(student.waits("send", "pirate_shop"))["window"] == "different"
    assert made["instruction"] == "組員改的"


def test_the_first_change_of_an_agent_of_a_member_is_a_choice(student):
    student.made()
    agent_files.made_path(student.root).unlink()
    student.write(personality="我改的")
    assert student.open(student.waits("send", "pirate_shop"))["window"] == "shared"


@pytest.mark.parametrize("lose", [
    lambda fake, made: fake.agents.pop(made["id"]),
    lambda _fake, made: made.update(name="someone_else")], ids=["gone", "other_agent"])
def test_an_agent_that_is_not_there_is_a_choice(student, platform, lose):
    lose(platform, student.made())
    assert student.open(student.waits("send", "pirate_shop"))["window"] == "again"


def test_a_new_app_is_a_choice_and_the_old_one_is_not(student, platform):
    made = student.made()
    [app] = [app for app in platform.apps.values() if app.get("parent_agent_id") == made["id"]]
    del app["parent_agent_id"]   # the App is there, so the agent only goes back into it
    student.write(personality="新的")
    assert student.send()[0] == 0
    assert (app["parent_agent_id"], made["instruction"]) == (made["id"], "新的")
    platform.apps.pop(app["id"])
    assert student.open(student.waits("send", "pirate_shop"))["window"] == "repair"


def test_the_first_time_with_all_tools_is_a_choice(student, vans_mcp, platform):
    platform.mcp_servers, servers = [], platform.mcp_servers
    student.made()
    platform.mcp_servers = servers
    student.write(tools=ALL)
    request = student.waits("send", "pirate_shop")
    plan = student.open(request)
    assert (plan["window"], plan["fields"]["tools"]) == ("review", ALL)
    assert student.press(request, plan, "send")["ok"]
    student.write(tools=ALL, personality="新的")   # the student agreed already
    assert student.send()[1]["result"] == "updated"


@pytest.mark.parametrize("change, result", [({}, "unchanged"), ({"personality": "新的"}, "updated")])
def test_another_line_of_the_tools_after_the_first_ones_sends_no_tools(student, vans_mcp, platform, change, result):
    tools = json.dumps(student.made()["tools"])
    platform.sent.clear()
    student.write(tools=ALL, **change)
    code, answer = student.send()
    assert (code, answer["result"]) == (0, result) and "請學生在「連線設定」點這個 agent 的名字，在視窗裡勾。" in answer["message"]
    assert [body for _, _, body in platform.sent] == [{"instruction": text} for text in change.values()]
    [agent] = platform.agents.values()
    assert json.dumps(agent["tools"]) == tools


def test_a_new_agent_with_all_tools_is_a_choice(student, vans_mcp):
    student.write(tools=ALL)
    assert student.open(student.waits("send", "pirate_shop"))["window"] == "review"


def test_all_tools_in_a_half_done_work_are_a_choice_too(student, platform, vans_mcp):
    student.write()
    agent_files.put_work(server.this_place(), {   # it stopped before the platform got anything
        "kind": "make", "file": "pirate_shop", "space_id": 2, "platform_name": "pirate_shop_abcdefgh", "sent": FIELDS,
        "mcp_id": None, "tool_names": [], "agent_id": None, "app_id": None})
    assert student.row()["state"] == "half"
    student.write(tools=ALL)
    plan = student.open(student.waits("send", "pirate_shop"))
    assert plan["window"] == "continue" and "小心" in plan["message"]


def test_a_name_of_a_connected_agent_is_a_choice(student, teacher):
    student.made()
    assert student("use", "88", "出題老師")[0] == 0
    student.write("quiz", name="出題老師")
    request = student.waits("send", "quiz")
    question = student.press(request, student.open(request), "send")
    assert (question["code"], question["plan"]["window"]) == ("name_used", "ask")
    student.cancel(request)
    assert student("status")[1]["request"]["state"] == "cancelled"


def test_an_old_agent_that_is_gone_is_a_choice(student, monkeypatch):
    student.write()
    monkeypatch.setenv("MITAC_SPACE_ID", "2")
    monkeypatch.setenv("MITAC_APP_ID", "999")
    request = student.waits("send", "pirate_shop")
    assert student.project.plan("send", request["file"])["code"] == "old_agent_gone"   # the window asks the student
    assert student.project.plan("send", request["file"], without_old=True)["window"] == "review"


def test_use_before_the_student_chose_a_space_is_a_choice(student, teacher):
    assert student.waits("use", "88", "出題老師")["agent_id"] == 88


def test_an_agent_of_another_space_is_made_in_this_one(student, platform):
    made = student.made()
    path = student.root / "agents.json"
    path.write_text(json.dumps({"space_id": 3, "default": "", "agents": []}), encoding="utf-8")
    code, answer = student.send()
    assert (code, answer["result"]) == (0, "created") and answer["agent_id"] != made["id"]
    assert made["id"] in platform.agents and student.project.names()["space_id"] == 3


# --- send: errors


def test_errors_have_their_code_and_open_no_window(student, platform, monkeypatch):
    assert student.changes_nothing("send", "nobody")[1]["code"] == "no_such_file"
    student.write()
    path = agent_files.settings_path(student.root, "pirate_shop")
    path.write_text(path.read_text(encoding="utf-8").replace(FIELDS["purpose"], ""), encoding="utf-8")
    code, answer = student.changes_nothing("send", "pirate_shop")
    assert (code, answer["code"]) == (1, "file_broken") and "pirate_shop.md" in answer["message"]
    student.write()
    platform.space["default_llm_model_name"] = None
    assert student.send()[1]["code"] == "no_model"
    monkeypatch.setattr(server.STATE, "client", None)
    for words in (("send", "pirate_shop"), ("list",), ("use", "88", "出題老師"), ("delete", "pirate_shop")):
        code, answer = student.changes_nothing(*words)
        assert (code, answer["code"]) == (1, "not_logged_in"), words
    assert student.request() is None


def test_a_broken_list_stops_each_command(student):
    student.made()
    (student.root / "agents.json").write_text("{", encoding="utf-8")
    for words in (("status",), ("list",), ("use", "88", "出題老師"), ("send", "pirate_shop"), ("delete", "pirate_shop")):
        code, answer = student.changes_nothing(*words)
        assert (code, answer["code"]) == (1, "list_broken"), words


def test_the_details_have_no_secret(student, platform):
    student.write()
    platform.failures["POST", "/agents"] = (422, {"detail": [{
        "loc": ["body"], "msg": "student@example.com token=abc123456 sk-abcdefghijk password: my secret", "type": "x",
        "input": "what was sent"}]})
    done = run_raw(student.root, "send", "pirate_shop")
    text = done.stdout.decode("utf-8")
    assert done.returncode == 1 and json.loads(text)["details"]["status"] == 422
    for secret in ("student@example.com", "abc123456", "sk-abcdefghijk", "my secret", "what was sent"):
        assert secret not in text


def test_a_second_command_during_a_work_is_busy(student, platform):
    student.write()
    started, go_on, first = threading.Event(), threading.Event(), []

    def refuse(method, path, _body):
        if method == "POST" and path.endswith("/agents"):
            started.set()
            go_on.wait(30)
    platform.refuse = refuse
    thread = threading.Thread(target=lambda: first.append(student.send()))
    thread.start()
    try:
        assert started.wait(30)
        assert [student(*words)[1]["code"] for words in (("send", "pirate_shop"), ("use", "88", "x"), ("delete", "pirate_shop"))] \
            == ["busy", "busy", "busy"]
    finally:
        go_on.set()
        thread.join(30)
    assert first[0][0] == 0 and len(platform.agents) == 1


# --- use


def test_use_connects_an_agent_and_changes_only_the_list(student, platform, teacher):
    student.made()
    code, answer = student("use", "88", "出題老師")
    assert (code, answer["result"], answer["name"], answer["agent_id"], answer["file"]) == (0, "connected", "出題老師", 88, None)
    assert answer["message"] == "「出題老師」接上了，網頁可以找它了。它是別的地方做的，所以這裡不能改它的名字、用途和個性，也不能刪。要改請到 Agent Builder。"
    assert platform.sent == []
    assert [one["name"] for one in student.project.names()["agents"]] == ["海盜店長", "出題老師"]


def test_an_agent_that_cannot_chat_yet_is_a_choice(student, platform, teacher):
    student.made()
    del platform.apps[81]["parent_agent_id"]
    request = student.waits("use", "88", "出題老師")
    assert request == {"number": 1, "state": "waiting", "do": "connect", "name": "出題老師", "agent_id": 88}
    plan = student.open(request)
    assert plan["window"] == "ready" and student.press(request, plan, "ready")["ok"]
    assert student("use", "88", "出題老師")[1]["result"] == "connected"


def test_a_name_that_another_connected_agent_has_is_a_choice(student, platform, teacher):
    student.made()
    platform.agents[89] = {**teacher, "id": 89, "name": "other_teacher"}
    platform.apps[82] = {"id": 82, "name": "other_teacher", "parent_agent_id": 89}
    assert student("use", "88", "出題老師")[0] == 0
    request = student.waits("use", "89", "出題老師")
    plan = student.open(request)
    assert plan["window"] == "ask" and student.press(request, plan, "yes")["agent_id"] == 89


def test_use_of_an_agent_of_this_project_and_of_nobody(student):
    made = student.made()
    code, answer = student.changes_nothing("use", str(made["id"]), "別的名字")
    assert (code, answer["code"]) == (1, "made_here") and "agents/pirate_shop.md" in answer["message"]
    code, answer = student.changes_nothing("use", "999", "別的名字")
    assert (code, answer["code"]) == (1, "no_such_agent")
    code, answer = student.changes_nothing("use", "88", "「壞名字")
    assert code == 1


# --- delete


def test_delete_only_opens_the_window(student, platform):
    made = student.made()
    request = student.waits("delete", "pirate_shop")
    assert request == {"number": 1, "state": "waiting", "do": "delete", "file": "pirate_shop"}
    student.waits("delete", "pirate_shop")
    student.cancel(student.request())
    assert made["id"] in platform.agents and student.row()["name"] == "海盜店長"


def test_the_student_deletes_it(student, platform):
    made = student.made()
    request = student.waits("delete", "pirate_shop")
    assert student.press(request, student.open(request), "delete")["ok"]
    assert made["id"] not in platform.agents and student.row()["state"] == "not_sent"


def test_what_nobody_can_delete_opens_no_window(student, platform):
    student.write()
    assert student.changes_nothing("delete", "pirate_shop")[1]["code"] == "not_yours"
    made = student.made()
    platform.apps[90] = {"id": 90, "name": "x", "parent_agent_id": made["id"]}
    code, answer = student.changes_nothing("delete", "pirate_shop")
    assert (code, answer["code"]) == (1, "used_by_others") and student.request() is None


# --- list


def test_list_has_the_agents_without_personality_and_tools(student, teacher):
    made = student.made()
    student("use", "88", "出題老師")
    done = run_raw(student.root, "list")
    text = done.stdout.decode("utf-8")
    answer = json.loads(text)
    assert (done.returncode, answer["result"], answer["space_id"], answer["more"]) == (0, "list", 2, False)
    assert {"agent_id": 88, "name": "quiz_teacher", "platform_name": "quiz_teacher", "purpose": "出選擇題",
            "made_here": False, "used_as": "出題老師", "can_chat": True, "part_of_other": False} in answer["agents"]
    mine = next(one for one in answer["agents"] if one["agent_id"] == made["id"])
    assert (mine["name"], mine["made_here"], mine["used_as"]) == ("海盜店長", True, "海盜店長")
    assert PERSONALITY not in text and FIELDS["personality"] not in text and "mcp" not in text


def test_list_also_makes_the_list_of_the_student_new(student, platform, teacher):
    student.made()

    def names(check=""):
        answer = this_computer().get("/api/project-agents" + check).json()
        return [one["name"] for one in answer["agents"] if one["in_space"]]
    assert names("/check") == ["quiz_teacher"]
    platform.agents[89] = {**teacher, "id": 89, "name": "new_one"}
    assert "new_one" not in names("/check")   # VCStage keeps the answers for 60 seconds
    assert student("list", "quiz")[0] == 0
    assert "new_one" in names() and "new_one" in names("/check")
    platform.failures["GET", "/agents"] = (500, {})
    assert student("list")[0] == 1 and "new_one" in names()   # a failure does not take the last answer away


def test_list_finds_words_and_gives_at_most_100(student, platform, teacher):
    assert [one["agent_id"] for one in student("list", "選擇題")[1]["agents"]] == [88]   # a project with no 名單 yet
    assert student("list", "沒有這個")[1]["agents"] == []
    for number in range(200, 320):
        platform.agents[number] = {**teacher, "id": number, "name": f"agent_{number}"}
    answer = student("list")[1]
    assert (len(answer["agents"]), answer["more"]) == (100, True)


def test_list_for_an_account_that_sees_only_what_can_chat(student, platform, teacher):
    platform.apps[81]["description"] = "出選擇題"
    platform.failures["GET", "/agents"] = (403, {})
    code, answer = student("list")
    assert code == 0 and [(one["agent_id"], one["can_chat"]) for one in answer["agents"]] == [(88, True)]
    assert "只看得到可以聊天的" in answer["message"]


# --- status


def test_status_has_each_agent_and_its_pages(student, teacher):
    student.made()
    student("use", "88", "出題老師")
    student.write("new_one", name="新的")
    student.write_page("shop.html", 'agent.ask("q", { agent: "海盜店長" })')
    student.write_page("quiz.html", 'agent.ask("q", { agent: "出題老師" })')
    student.write_page("unclear.html", 'agent.ask("q", { agent: who })')
    code, answer = student("status")
    assert (code, answer["result"], answer["logged_in"], answer["request"]) == (0, "status", True, None)
    assert {row["name"]: (row["state"], row["made_here"], [page["file"] for page in row["pages"]])
            for row in answer["agents"]} == {
        "海盜店長": ("tools_waiting", True, ["shop.html"]), "出題老師": ("ready", False, ["quiz.html"]),
        "新的": ("not_sent", True, [])}
    assert [page["file"] for page in answer["other_pages"]["unclear"]["pages"]] == ["unclear.html"]
    assert [row["file"] for row in student("status", "new_one.md")[1]["agents"]] == ["new_one"]
    code, answer = student("status", "nobody")
    assert (code, answer["code"]) == (1, "no_such_file")


def test_status_asks_the_platform_and_works_without_a_login(student, platform, monkeypatch):
    platform.agents.pop(student.made()["id"])
    assert student.row()["state"] == "gone"
    monkeypatch.setattr(server.STATE, "client", None)
    code, answer = student("status")
    assert (code, answer["logged_in"], answer["agents"][0]["state"]) == (0, False, "tools_waiting")
    assert "還沒登入" in answer["message"]


def test_status_after_the_login_ended_is_from_the_files(student, platform):
    student.made()
    platform.refuse = lambda *_: (401, {})
    code, answer = student("status")
    assert (code, answer["logged_in"], len(answer["agents"])) == (0, False, 1)


# --- the request for the window


def test_the_cancel_is_in_status_until_the_next_command(student):
    student.made()
    student.cancel(student.waits("delete", "pirate_shop"))
    for _ in range(2):
        code, answer = student("status")
        assert (code, answer["request"]["state"]) == (0, "cancelled") and "學生按了取消" in answer["message"]
    assert student.send()[0] == 0
    assert student("status")[1]["request"] is None


def test_a_request_ends_after_10_minutes(student, monkeypatch):
    student.made()
    student.waits("delete", "pirate_shop")
    now, requests_ = time.monotonic(), server.STATE.commands.requests
    monkeypatch.setattr(requests_, "_clock", lambda: now + 590)
    assert student.request()["state"] == "waiting"
    monkeypatch.setattr(requests_, "_clock", lambda: now + 610)
    assert student.request()["state"] == "expired" and student("status")[1]["request"]["state"] == "expired"


def test_only_the_newest_request_counts(student):
    student.made()
    student.made("second", name="第二個")
    first = student.waits("delete", "pirate_shop")
    second = student.waits("delete", "second")
    assert (first["number"], second["number"], second["file"]) == (1, 2, "second")
    student.cancel(first)   # an old window
    assert student.request()["state"] == "waiting"


def test_a_command_for_another_agent_does_not_drop_the_request(student):
    student.made()
    student.made("second", name="第二個")
    student.waits("delete", "pirate_shop")
    assert student.send("second")[0] == 0 and student.request()["file"] == "pirate_shop"
    assert student.send("pirate_shop")[0] == 0 and student.request() is None


def test_the_browser_hears_of_a_request_and_other_computers_do_not(student):
    student.made()
    before = server.check_project_files()
    student.waits("delete", "pirate_shop")
    asked = server.check_project_files()
    student.cancel(student.request())
    assert before < asked < server.check_project_files()
    assert another_computer().get("/api/project-agents").status_code == 403


def test_a_failure_of_the_press_is_in_status(student, platform):
    student.made()
    request = student.waits("delete", "pirate_shop")
    plan = student.open(request)
    platform.failures["POST", "/detach_agents"] = (500, {})
    assert not student.press(request, plan, "delete")["ok"]
    student.cancel(request)   # 關閉 after the failure is not 取消
    answer = student("status")[1]["request"]
    assert answer["state"] == "answered" and "沒有完成" in answer["message"]


# --- the command itself


@pytest.mark.parametrize("words", [
    (), ("other",), ("send",), ("send", "a", "b"), ("use", "88"), ("use", "x", "名字"), ("use", "88", " "), ("delete",),
    ("status", "a", "b"), ("send", "--help"), ("--help",)])
def test_a_wrong_command_is_exit_code_2(tmp_path, words):
    code, answer = run(tmp_path, *words)
    assert (code, answer["ok"], answer["code"]) == (2, False, "wrong_command") and "status" in answer["message"]


def test_vcstage_is_not_open(tmp_path):
    assert run(tmp_path, "status") == (1, {"ok": False, "code": "not_open",
                                           "message": "VCStage 沒有開。請學生執行 uv run app，再登入。"})


def write_key(root, text):
    (root / ".vcstage").mkdir(exist_ok=True)
    (root / ".vcstage" / "agent.key").write_text(text, encoding="utf-8")


def test_an_old_key_whose_port_is_closed(tmp_path):
    with socket.socket() as closed:   # it has the port and does not listen, so no other test can get the port
        closed.bind(("127.0.0.1", 0))
        write_key(tmp_path, json.dumps({"port": closed.getsockname()[1], "code": "old-code"}))
        code, answer = run(tmp_path, "status")
    assert (code, answer["code"]) == (1, "not_reached") and "old-code" not in answer["message"]


@pytest.mark.parametrize("text", ["", "{", "[]", '{"port": "x", "code": "y"}'])
def test_a_key_that_cannot_be_read(tmp_path, text):
    write_key(tmp_path, text)
    assert run(tmp_path, "status")[1]["code"] == "not_open"


def test_an_old_key_whose_port_another_vcstage_has(student, tmp_path_factory):
    other = tmp_path_factory.mktemp("other")
    write_key(other, json.dumps({"port": student.project.window.number, "code": "old-code"}))
    assert run(other, "status")[1]["code"] == "not_open"


def test_the_proxy_of_the_system_is_not_used(student):
    asked = []

    class Proxy(BaseHTTPRequestHandler):
        def do_POST(self):
            asked.append(self.path)
            self.send_error(502)

        def log_message(self, *_):
            pass
    proxy = HTTPServer(("127.0.0.1", 0), Proxy)
    threading.Thread(target=proxy.serve_forever, daemon=True).start()
    try:
        url = f"http://127.0.0.1:{proxy.server_address[1]}"
        code, answer = run(student.root, "status", HTTP_PROXY=url, ALL_PROXY=url, NO_PROXY="")
        assert (code, answer["ok"], asked) == (0, True, [])
    finally:
        proxy.shutdown()
        proxy.server_close()


def test_no_answer_in_time_says_to_look_first(tmp_path, capsys):
    with socket.create_server(("127.0.0.1", 0)) as silent:
        write_key(tmp_path, json.dumps({"port": silent.getsockname()[1], "code": "x"}))
        assert agent.main(["send", "pirate_shop"], root=tmp_path, seconds=0.2) == 1
    answer = json.loads(capsys.readouterr().out)
    assert (answer["code"], answer["message"]) == ("no_answer", "還沒有結果。請先執行 status，不要馬上再送一次。")
    assert agent.ANSWER_SECONDS == 180


def test_the_code_is_in_no_answer_and_opens_no_window_entry(student):
    key = json.loads((student.root / ".vcstage" / "agent.key").read_text(encoding="utf-8"))
    student.made()
    for words in (("status",), ("list",), ("send", "pirate_shop"), ("send", "nobody"), ("delete", "pirate_shop")):
        done = run_raw(student.root, *words)
        assert key["code"].encode() not in done.stdout + done.stderr
    assert key["code"] not in json.dumps(listed())
    plan = student.open(student.request())
    refused = requests.post(student.project.window.url + "window/answer", headers={"X-VCStage-Code": key["code"]},
                            json={"plan_id": plan["plan_id"], "choice": "delete"}, timeout=10)
    assert refused.status_code == 403 and student.request()["state"] == "waiting"


def test_the_command_does_not_import_the_server():
    code = "import sys; import shell.agent; sys.exit(any(name in sys.modules for name in ('shell.server', 'dotenv', 'fastapi')))"
    assert subprocess.run([sys.executable, "-c", code], cwd=REPO, timeout=60).returncode == 0


# --- 模擬模式


def test_the_commands_in_mock_mode_say_so_and_change_no_file(folder, monkeypatch):  # noqa: F811
    monkeypatch.setattr(server, "MOCK", True)
    monkeypatch.setattr(mock, "AGENTS", mock.MockAgents())
    monkeypatch.setattr(mock, "STEP_SECONDS", 0)
    copy = mock.copy_agents(folder)
    monkeypatch.setattr(server, "AGENTS_FILE", copy / "agents.json")
    client = server.make_client("http://mock.local")
    client.login("a@example.com", "x")
    monkeypatch.setattr(client, "list_spaces", lambda: [{"id": 12, "name": "A"}])
    monkeypatch.setattr(server.STATE, "client", client)
    monkeypatch.setenv("MITAC_BASE_URL", client.base)
    monkeypatch.setenv("MITAC_EMAIL", "a@example.com")
    window = server.start_agent_window(8790)
    try:
        file = agent_files.create(folder, agent_files.Settings(**FIELDS))   # the Coding Agent writes it in the project
        code, answer = run(folder, "send", file)
        assert (code, answer.get("result")) == (0, "created"), answer
        assert answer["message"].startswith(agent_command.NOT_MADE)
        assert run(folder, "status", file)[1]["message"].startswith(agent_command.NOT_MADE)
        assert not (folder / "agents.json").exists() and not agent_files.record_path(folder, file).exists()
    finally:
        window.stop()
        shutil.rmtree(copy, ignore_errors=True)
    assert not (folder / ".vcstage" / "agent.key").exists()
