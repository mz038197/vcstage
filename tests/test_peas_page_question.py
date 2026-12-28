"""A 網頁提問 to a PEAS agent (docs/adr/0008, docs/adr/0014): the page uses the same agent.ask, and VCStage asks the agent on this
computer. The tests go through the HTTP entries of VCStage and the 確認視窗. fake_peas.py takes the place of the program of PEAS."""

import http.client
import json
import os
import threading
import time
from pathlib import Path

import pytest
from clients import another_computer, this_computer
from fake_router import router  # noqa: F401 (a fixture)
from fake_router_oauth import LINKED_KEY
from fake_vans_mcp import FakeVansMcp
from peas_project import Stage, peas, stage, until  # noqa: F401 (fixtures)
from test_agent_list import project  # noqa: F401 (a fixture)
from test_agent_source import COOK, classroom, real, words  # noqa: F401 (fixtures)
from test_chat_images import JPEG, PNG, WEBP, image
from test_peas_my_tools import tools, window  # noqa: F401 (fixtures)

from shell import agent_files, page_question, peas_agreement, peas_client, peas_install, peas_tools, server
from shell.page_hint import PageHint

PART_DONE = "它可能已經做了一部分"


@pytest.fixture(autouse=True)
def place(tmp_path, monkeypatch):
    monkeypatch.setattr(server, "PAGE_HINT", PageHint())
    monkeypatch.setattr(server, "STAGE", tmp_path / "stage")
    monkeypatch.setattr(peas_agreement, "KEY_FILE", tmp_path / "home" / "agreement.key")
    (tmp_path / "stage").mkdir()


def ask(name="船長", question="推薦", browser=None, **more):
    body = {"question": question, **({} if name is None else {"agent": name}), **more}
    return (browser or this_computer()).post("/api/agent/ask", json=body)


def error(response):
    assert set(response.json()) == {"error", "code"}
    assert "登入" not in response.text and "Agent Builder" not in response.text
    return response.status_code, response.json()["code"], response.json()["error"]


def hint():
    """「這個網頁需要…」 on the right."""
    needed = this_computer().get("/api/project-agents").json()["needed"]
    assert needed is None or not any(word in str(needed) for word in ("登入", "Space", "平台"))
    return needed


def buttons(needed):
    return [(one["do"], one["name"]) for one in needed["buttons"]]


def write_list(peas, *names, default=""):  # noqa: F811
    """The agent 名單 of Agent Builder. Its agents have no Agent 設定 here."""
    agents = [{"name": name, "purpose": "x", "app_id": 70 + n, "app_name": f"app_{n}"} for n, name in enumerate(names)]
    (peas.root / "agents.json").write_text(json.dumps({"space_id": 2, "default": default, "agents": agents}), encoding="utf-8")


def is_free(peas):  # noqa: F811
    """The last question ended completely, so the next one gets its answer."""
    return ask(question="還在嗎").json().get("answer") == "你說：還在嗎"


# --- the agent with the name answers


@pytest.mark.parametrize("name", ["船長", "廚師", " 廚師 "])
def test_the_agent_with_the_name_answers(peas, name):  # noqa: F811
    response = ask(name)
    assert (response.status_code, response.json()) == (200, {"answer": "你說：推薦", "agent": name.strip()})
    [start] = peas.starts()
    assert f"你的名字：{name.strip()}\n" in start["instructions"]
    assert hint() is None


def test_a_page_without_a_name_asks_the_default_agent(peas):  # noqa: F811
    write_list(peas, "廚師", default="廚師")
    assert ask(None).json() == {"answer": "你說：推薦", "agent": "廚師"}


def test_an_empty_question_starts_nothing(peas):  # noqa: F811
    assert error(ask(question="  "))[:2] == (400, "empty_question")
    assert peas.programs() == []


def test_the_practice_mode_answers_too(classroom):  # noqa: F811
    classroom.write_agent("cook", COOK)
    classroom.choose("peas")
    assert "廚師" in ask("廚師").json()["answer"]
    assert classroom.sessions() == []


# --- it leaves nothing behind


def test_it_is_not_in_the_list_leaves_no_file_and_sees_no_other_chat(peas):  # noqa: F811
    peas.say("我的秘密")
    before = {path: path.read_bytes() for path in (peas.root / ".vcstage").rglob("*") if path.is_file()}
    peas.script(慢=[["wait", "go"], ["text", "好"]])
    answers = []
    asking = threading.Thread(target=lambda: answers.append(ask(question="慢").json()))
    asking.start()
    start = peas.got("慢")
    during = peas.sessions()
    peas.put("go")
    asking.join(30)

    assert answers == [{"answer": "好", "agent": "船長"}]
    assert start["chat_file"] is None and "我的秘密" not in str(start)
    assert during == peas.sessions() == ["我的秘密"]
    ask(question="第二個")
    assert "慢" not in str(peas.starts()[-1])
    assert {path: path.read_bytes() for path in (peas.root / ".vcstage").rglob("*") if path.is_file()} == before
    assert peas.history("我的秘密") == [("user", "我的秘密"), ("agent", "你說：我的秘密")]


# --- the 圖片


ALL = [image(), image(PNG, "image/png"), image(WEBP, "image/webp")]


def image_files(peas):  # noqa: F811
    return [path for path in peas.root.rglob("*") if path.suffix in (".jpg", ".png", ".webp")]


def test_the_agent_gets_the_images_and_then_they_are_gone(peas):  # noqa: F811
    peas.script(比較=[["wait", "go"], ["text", "第二張"]])
    answers = []
    asking = threading.Thread(target=lambda: answers.append(ask(question="比較", images=ALL).json()))
    asking.start()
    start = peas.got("比較")
    paths = [peas.root / path for path in start["images"]]
    during = [path.read_bytes() for path in paths]
    peas.put("go")
    asking.join(30)

    assert answers == [{"answer": "第二張", "agent": "船長"}]
    assert during == [JPEG, PNG, WEBP] and [path.suffix for path in paths] == [".jpg", ".png", ".webp"]
    assert start["chat_file"] is None and peas.sessions() == [] and peas.chat_files() == []
    assert all(path.startswith(".vcstage/") for path in start["images"])   # .gitignore has this folder
    until(lambda: not image_files(peas))
    ask(question="還記得嗎")
    assert peas.starts()[-1]["images"] == []


def test_only_images_ask_the_agent_to_look_at_them(peas):  # noqa: F811
    assert ask(question=" ", images=[image()]).json()["answer"] == "你說：請看這張圖片。"


@pytest.mark.parametrize("step", [["error", "failed"], ["error", "refused", 400, None], ["bug"], ["exit", 3]], ids=str)
def test_after_an_error_the_images_are_gone(peas, monkeypatch, step):  # noqa: F811
    monkeypatch.setattr(page_question, "TIME_LIMIT", 30)
    peas.script(壞=[["text", "開頭"], step])
    assert error(ask(question="壞", images=ALL))[:2] == (502, "agent_error")
    assert len(peas.starts()[0]["images"]) == 3
    until(lambda: not image_files(peas))
    assert is_free(peas)


@pytest.mark.parametrize("before", [[], [["thinking"]]], ids=["at_once", "after_a_thought"])
@pytest.mark.parametrize("status", [400, 404, 422])
def test_a_model_that_refuses_the_images_gives_a_text_for_the_student(peas, status, before):  # noqa: F811
    peas.script(看=[*before, ["error", "refused", status, None]])
    assert error(ask(question="看", images=ALL)) == (
        502, "images_refused", "agent 沒有回答。這個模型可能看不懂圖片。請換一個模型，或問老師。它可能已經做了一部分。")
    assert len(peas.starts()) == 1   # it does not ask again
    until(lambda: not image_files(peas))
    assert is_free(peas)


@pytest.mark.parametrize("status, router_code, code, text", [
    (403, "api_key_not_started", "agent_error", peas_client.CLASS_NOT_STARTED), (429, None, "agent_error", peas_client.TOO_MANY),
    (413, None, "agent_error", peas_client.TOO_LONG), (500, None, "agent_error", peas_client.MODEL_FAILED),
    (401, None, "not_linked", "")], ids=str)
def test_an_error_with_a_known_cause_keeps_its_text_with_images(peas, status, router_code, code, text):  # noqa: F811
    peas.script(看=[["error", "refused", status, router_code]])
    _, got, says = error(ask(question="看", images=ALL))
    assert got == code and says.startswith(text) and "圖片" not in says


def test_a_question_with_no_image_never_blames_the_images(peas):  # noqa: F811
    peas.script(看=[["error", "refused", 400, None]])
    _, code, text = error(ask(question="看"))
    assert code == "agent_error" and text.startswith(peas_client.MODEL_FAILED) and PART_DONE in text


@pytest.mark.parametrize("step", [["text", "我看到"], ["tool", "1", "start", "x"]], ids=["text", "tool"])
def test_after_text_or_a_tool_it_is_not_the_images(peas, step):  # noqa: F811
    peas.script(看=[step, ["error", "refused", 400, None]])
    _, code, text = error(ask(question="看", images=ALL))
    assert code == "agent_error" and "圖片" not in text and PART_DONE in text


def test_an_image_that_nobody_can_write_stops_the_question(peas, monkeypatch):  # noqa: F811
    write = Path.write_bytes

    def full(path, data):
        if path.suffix == ".png":
            raise OSError(28, "No space left on device")
        return write(path, data)
    with monkeypatch.context() as during:
        during.setattr(Path, "write_bytes", full)
        status, code, text = error(ask(images=ALL))
    assert (status, code) == (502, "agent_error") and PART_DONE not in text
    assert peas.starts() == [] and image_files(peas) == []


def test_over_the_time_limit_the_images_go_when_the_program_ended_with_them(peas, monkeypatch):  # noqa: F811
    ask()   # the program runs
    peas.script(慢=[["tool", "1", "start", "x"], ["work", "tool-done"]])
    monkeypatch.setattr(page_question, "TIME_LIMIT", 1.5)
    assert error(ask(question="慢", images=ALL))[:2] == (504, "time_limit")
    monkeypatch.setattr(page_question, "TIME_LIMIT", 60)
    assert is_free(peas)   # also after the next question
    assert len(image_files(peas)) == 3   # a tool of the first one still runs
    peas.put("tool-done")
    until(lambda: not image_files(peas))


def test_when_the_page_leaves_the_images_go(peas, stage):  # noqa: F811
    peas.script(慢=[["wait", "never"]])
    browser = http.client.HTTPConnection("127.0.0.1", stage.port, timeout=30)
    body = json.dumps({"question": "慢", "agent": "船長", "images": ALL})
    browser.request("POST", "/api/agent/ask", body, {"Content-Type": "application/json"})
    peas.got("慢")
    assert len(image_files(peas)) == 3
    browser.close()
    until(lambda: not image_files(peas))


def test_the_next_start_removes_only_the_old_images_that_a_crash_left(peas):  # noqa: F811
    """The new ones can belong to another VCStage that has the same project open."""
    peas.say("看", images=[image()])
    [in_chat] = image_files(peas)
    for question in ("一", "二"):
        ask(question=question, images=[image()])
    until(lambda: image_files(peas) == [in_chat])
    old, new = (peas.root / start["images"][0] for start in peas.starts()[1:])
    for path, minutes in ((old, 11), (new, 9), (in_chat, 11)):   # as if VCStage ended before it removed them
        path.parent.mkdir(exist_ok=True)
        path.write_bytes(JPEG)
        for one in (path, path.parent):
            os.utime(one, (time.time() - minutes * 60,) * 2)
    opened = Stage()
    try:
        until(lambda: not old.parent.exists())
    finally:
        opened.close()
    assert new.exists() and in_chat.exists()


# --- the tools


def test_it_uses_the_tools_of_the_student_and_the_ticked_ones_of_vans_mcp(tools, window, monkeypatch):  # noqa: F811
    vans = FakeVansMcp()
    try:
        monkeypatch.setattr(peas_tools, "VANS_MCP_URL", vans.url)
        vans.answers["web_search"] = "藍鯨"
        tools.script(搜尋=[["use", "vans-mcp", "web_search", {"queries": ["鯨魚"]}]],
                     點心=[["use", "my-tools", "use_my_tool", {"tool_name": "order_snack", "values": {"name": "布丁"}}]])
        assert "登記了布丁" in ask(question="點心").json()["answer"]
        assert ask(question="搜尋").json()["answer"] == "沒有 web_search"
        assert window.answer(window.plan("agent", "captain"), "save", changes={"tools": {"web_search": True}})["ok"]
        assert ask(question="搜尋").json()["answer"] == "藍鯨"
    finally:
        vans.close()


def test_it_never_gets_the_tools_of_this_computer_while_the_chat_has_them(tools, window):  # noqa: F811
    saved = window.answer(window.plan("agent", "captain"), "save", changes={"tools": {"files": True, "commands": True, "agree": True}})
    assert saved["ok"]
    tools.script(聊天=[["wait", "go"], ["text", "好"]])
    chat = tools.begins("聊天")
    in_chat = tools.got("聊天")
    assert ask(question="網頁").json()["answer"] == "你說：網頁"   # at the same time
    from_page = tools.got("網頁")
    tools.put("go")

    assert words(chat.end()) == "好"
    assert in_chat["builtin_tools"] == ["read_file", "write_file", "edit_file", "list_dir", "exec"]
    assert from_page["builtin_tools"] == []
    assert set(from_page["mcp_servers"]) == {"my-tools"}


def test_what_the_chat_shows_above_an_answer_is_not_in_the_answer_of_the_page(peas):  # noqa: F811
    peas.script(壞=[["no_server", "my-tools", "連不上"], ["thinking"], ["text", "我還在"]])
    assert ask(question="壞").json()["answer"] == "我還在"


def test_the_round_limit_does_not_ask_the_page_to_go_on(peas):  # noqa: F811
    peas.script(多=[["text", "做到一半"], ["end", "round_limit"]])
    answer = ask(question="多").json()["answer"]
    assert "做到一半" in answer and "10 輪" in answer and "繼續" not in answer
    assert "繼續" in words(peas.say("多"))   # the chat can go on


# --- one at a time, the time limit, and a page that leaves


def test_one_question_at_a_time_and_the_chat_does_not_count(peas):  # noqa: F811
    peas.script(慢=[["wait", "go"], ["text", "好"]])
    answers = []
    asking = threading.Thread(target=lambda: answers.append(ask(question="慢").json()["answer"]))
    asking.start()
    peas.got("慢")
    assert error(ask("廚師"))[:2] == (409, "busy")
    assert words(peas.say("你好")) == "你說：你好"
    refused = peas.choose("agent_builder")
    peas.put("go")
    asking.join(30)
    assert answers == ["好"]
    assert (refused.status_code, refused.json()["code"]) == (409, "chat_running")   # the source stays during a question


def test_over_the_time_limit_the_model_stops(peas, monkeypatch):  # noqa: F811
    ask()   # the program runs
    peas.script(慢=[["wait", "never"], ["text", "太晚"]])
    monkeypatch.setattr(page_question, "TIME_LIMIT", 1.5)
    assert error(ask(question="慢"))[:2] == (504, "time_limit")
    monkeypatch.setattr(page_question, "TIME_LIMIT", 60)
    assert is_free(peas)
    assert len(peas.programs()) == 1


def test_a_page_that_leaves_stops_its_question(peas, stage):  # noqa: F811
    peas.script(慢=[["wait", "never"], ["text", "太晚"]])
    browser = http.client.HTTPConnection("127.0.0.1", stage.port, timeout=30)
    browser.request("POST", "/api/agent/ask", json.dumps({"question": "慢", "agent": "船長"}), {"Content-Type": "application/json"})
    peas.got("慢")
    assert error(ask())[1] == "busy"   # the page still waits
    browser.close()
    until(lambda: is_free(peas))


# --- nobody can answer


def test_a_name_that_the_project_does_not_have(peas):  # noqa: F811
    assert error(ask("出題老師")) == (404, "agent_not_found", "現在問不到「出題老師」。請看右邊的說明。")
    needed = hint()
    assert needed["title"] == "這個網頁需要「出題老師」" and "出題老師" in needed["say"]
    assert buttons(needed) == [("copy", None), ("create", "出題老師")]
    assert peas.programs() == []

    peas.write_agent("teacher", agent_files.Settings("出題老師", "出題", "你是老師。"))
    assert hint() is None
    assert ask("出題老師").status_code == 200


def test_an_agent_that_is_only_on_agent_builder(peas):  # noqa: F811
    write_list(peas, "海盜店長")
    assert error(ask("海盜店長"))[1] == "agent_not_found"
    needed = hint()
    assert "Agent 設定" in needed["text"] and "Agent Builder" in needed["text"]
    assert buttons(needed) == [("create", "海盜店長"), ("settings", None)]


def test_an_agent_with_a_broken_file(peas):  # noqa: F811
    path = peas.root / "agents" / "cook.md"
    path.write_text("名字：廚師\n", encoding="utf-8")
    assert error(ask("廚師")) == (404, "agent_not_created", "現在問不到「廚師」。請看右邊的說明。")
    assert "cook.md" in hint()["text"]
    assert ask("船長").status_code == 200   # the others work


def test_a_page_without_a_name_and_no_default(peas):  # noqa: F811
    assert error(ask(None)) == (400, "no_name", "這個網頁沒有寫要問誰。請看右邊的說明。")
    needed = hint()
    assert buttons(needed) == [("copy", None)] and "船長" in needed["say"]
    close = this_computer().post("/api/project-agents/needed/close", json={"number": needed["number"]})
    assert close.status_code == 200 and hint() is None


def test_a_page_without_a_name_when_peas_cannot_use_the_default(peas):  # noqa: F811
    """The rows C4 and C5 of the table of VC-553."""
    write_list(peas, "海盜店長", default="海盜店長")
    assert error(ask(None))[1] == "agent_not_found"
    needed = hint()
    assert needed["title"] == "這個網頁需要「海盜店長」"
    assert buttons(needed) == [("create", "海盜店長"), ("settings", None)]

    (peas.root / "agents" / "pirate.md").write_text("名字：海盜店長\n", encoding="utf-8")
    assert error(ask(None))[1] == "agent_not_created"
    needed = hint()
    assert needed["title"] == "這個網頁需要「海盜店長」" and "pirate.md" in needed["text"] and buttons(needed) == []


def test_a_project_without_agents(peas):  # noqa: F811
    for file in ("captain", "cook"):
        (peas.root / "agents" / f"{file}.md").unlink()
    assert error(ask(None))[1] == "no_name"
    assert buttons(hint()) == [("create", None)]


@pytest.mark.parametrize("key", ["none", "expired", "refused"])
def test_without_a_key_that_works_the_page_sends_the_student_to_step_3(peas, router, key):  # noqa: F811
    if key == "none":
        (peas.root / ".vcstage" / "router-link.json").unlink()
    elif key == "expired":
        peas.link(seconds=-1)
    else:
        router.dead_keys.add(LINKED_KEY)
    status, code, text = error(ask())
    assert (status, code) == (401, "not_linked")
    assert "第 3 步" in text and "連結" in text and PART_DONE not in text
    assert peas.status()["link"] == ("none" if key == "none" else "expired")
    router.dead_keys.clear()
    peas.link()   # 連結 again
    assert ask().status_code == 200


def test_without_the_packages_the_page_says_how_to_install_them(peas, monkeypatch):  # noqa: F811
    monkeypatch.setattr(peas_install, "python", lambda _root: (None, peas_install.NOT_INSTALLED))
    assert error(ask()) == (409, "source_closed", peas_install.NOT_INSTALLED)
    assert peas.status()["list_error"] == peas_install.NOT_INSTALLED


def test_an_error_before_the_agent_began_does_not_say_that_it_did_a_part(peas):  # noqa: F811
    choice = peas.root / "agents" / "captain.peas.json"
    choice.write_text('{"model": "closed@model"}', encoding="utf-8")
    status, code, text = error(ask())
    assert (status, code) == (502, "agent_error") and "模型" in text and PART_DONE not in text
    choice.unlink()
    peas.put("load", "fail")
    assert PART_DONE not in error(ask())[2]


@pytest.mark.parametrize("steps", [[["error", "failed"]], [["exit", 3]]])
def test_an_error_of_the_agent_says_that_it_maybe_did_a_part(peas, steps):  # noqa: F811
    peas.script(壞=steps)
    status, code, text = error(ask(question="壞"))
    assert (status, code) == (502, "agent_error") and PART_DONE in text
    assert "新對話" not in text and "訊息" not in text   # a page has no chat
    assert is_free(peas)


def test_the_student_cannot_delete_an_agent_that_answers_a_page(tools, window):  # noqa: F811
    tools.script(慢=[["wait", "go"], ["text", "好"]])
    asking = threading.Thread(target=ask, kwargs={"question": "慢"})
    asking.start()
    tools.got("慢")
    refused = window.answer(window.plan("delete", "captain"), "delete")
    tools.put("go")
    asking.join(30)
    assert refused["code"] == "chat_running" and "右邊" not in refused["message"]
    assert (tools.root / "agents" / "captain.md").exists()


def test_a_classmate_on_another_computer_cannot_ask(peas):  # noqa: F811
    refused = ask(browser=another_computer())
    assert (refused.status_code, refused.json()["code"]) == (403, "not_this_computer")
    assert peas.programs() == [] and hint() is None
