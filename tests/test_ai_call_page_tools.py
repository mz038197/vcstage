"""The AI of a 即時通話 uses the functions of the page itself, at the WebSocket entry of VCStage (docs/adr/0016). The test is
the page: it gets the request to run a function, and it sends the result. What stage/ai.js does is in test_ai_call_tools_of_page.py.
The router is a local fake, as in test_ai_call_my_tools.py. That file has the rules that both kinds of tools share.
"""

import json
import time

import pytest
from fake_router import router  # noqa: F401 (router is a fixture)
from test_ai_call import Caller, call  # noqa: F401 (call is a fixture)
from test_ai_call_my_tools import (  # noqa: F401 (project, slow and talk are fixtures)
    DOING, FAILED, MING, answers_with, asked, project, quiet, results, slow, talk)
from test_ai_captions import page, sound, vcstage  # noqa: F401 (page and vcstage are fixtures)
from window_project import folder  # noqa: F401 (a fixture)

from shell import ai_call_tools, server

SHOW_MENU = {"name": "show_menu", "title": "顯示菜單", "purpose": "在畫面上顯示一種點心的菜單。", "values": [
    {"name": "kind", "label": "種類", "type": "text"},
    {"name": "most", "label": "最多幾個", "type": "integer", "required": False},
    {"name": "price", "label": "價錢", "type": "decimal", "required": False},
    {"name": "hot", "label": "要熱的", "type": "yes_no", "required": False}]}
CLEAR = {"name": "clear", "purpose": "清空畫面。"}
HOT = {"kind": "熱的"}


def told(one, state, **more):
    assert one.gets() == {"type": "tool", "name": "show_menu", "title": "顯示菜單", "state": state, **more}


def asks_page(one, name="show_menu", values=HOT):
    """VCStage asks the page to run a function. It gives the id of this run."""
    request = one.gets()
    run = request.pop("id")
    assert request == {"type": "run_tool", "name": name, "values": values}
    return run


def begins(one, there, values=HOT, call_id="call_1"):
    """The AI calls show_menu, and the page gets the request."""
    answers_with(there, (call_id, "show_menu", values))
    told(one, "started")
    return asks_page(one, values=values)


def gives(one, run, **answer):
    one.send(type="tool_result", id=run, **answer)


# --- a function runs


def test_the_page_runs_its_function_and_the_ai_goes_on_with_the_result(talk):
    one, there = talk(SHOW_MENU)
    values = {"kind": "熱的", "most": 3, "price": 10.5, "hot": True}
    run = begins(one, there, values)
    assert results(there) == []
    gives(one, run, ok=True, result="有 3 種")
    told(one, "done")
    there.wait_for(lambda: asked(there))
    assert results(there) == [("call_1", "做完了。結果：有 3 種")]
    assert [event["type"] for event in there.events][1:] == ["conversation.item.create", "response.create"]


@pytest.mark.parametrize("answer", [{}, {"result": None}, {"result": ""}])
def test_without_a_result_the_ai_knows_that_it_is_done(talk, answer):
    one, there = talk(SHOW_MENU)
    gives(one, begins(one, there), ok=True, **answer)
    there.wait_for(lambda: asked(there))
    assert results(there) == [("call_1", "做完了。")]


def test_the_ai_gets_the_purpose_and_the_values_of_each_function(talk):
    _one, there = talk(SHOW_MENU, CLEAR)
    assert there.sent("session.update")[0]["session"]["tools"] == [
        {"type": "function", "name": "show_menu", "description": "顯示菜單：在畫面上顯示一種點心的菜單。", "parameters": {
            "type": "object", "properties": {"kind": {"type": "string", "description": "種類"},
                                             "most": {"type": "integer", "description": "最多幾個"},
                                             "price": {"type": "number", "description": "價錢"},
                                             "hot": {"type": "boolean", "description": "要熱的"}},
            "required": ["kind"], "additionalProperties": False}},
        {"type": "function", "name": "clear", "description": "clear：清空畫面。", "parameters": {
            "type": "object", "properties": {}, "required": [], "additionalProperties": False}}]


def test_a_value_that_is_blank_does_not_go_to_the_page(talk):
    """As for a 我的工具: the function then uses its own default."""
    one, there = talk(SHOW_MENU)
    answers_with(there, ("call_1", "show_menu", {"kind": "熱的", "most": None}))
    told(one, "started")
    asks_page(one, values=HOT)


# --- the check of the list before the call


def changed(**fields):
    return [{**SHOW_MENU, **fields}]


def value(**fields):
    return changed(values=[{"name": "kind", "type": "text", **fields}])


@pytest.mark.parametrize("mock", [False, True])
@pytest.mark.parametrize("tools, words", [
    ([{}], ["name", "英文名字"]), (changed(name=5), ["name"]), (changed(name="顯示菜單"), ["顯示菜單", "英文"]),
    (changed(name="a" * 65), ["64"]), (changed(name="show menu"), ["show menu"]),
    (changed(purpose=None), ["show_menu", "purpose", "用途"]), (changed(purpose=" "), ["purpose"]),
    (changed(purpose=5), ["purpose"]), (changed(title=5), ["title"]), (changed(title=" "), ["title"]),
    (changed(values={"kind": "text"}), ["values", "清單"]), (changed(values=["kind"]), ["values"]),
    (value(name=None), ["values", "name"]), (value(name="種類"), ["種類", "英文"]), (value(label=5), ["kind", "label"]),
    (value(type=None), ["kind", "type", "text", "integer", "decimal", "yes_no"]), (value(type="string"), ["string", "text"]),
    (value(type=["text"]), ["type"]), (value(required="no"), ["kind", "required"]),
    (changed(values=[{"name": "kind", "type": "text"}] * 2), ["重複", "kind"]),
    (changed(parameters={}), ["parameters", "values"]), (value(optional=True), ["optional", "required"]),
    (changed(title="\ud83d"), ["tools"]),
    ([SHOW_MENU, SHOW_MENU], ["重複", "show_menu"]),
    (["order_snack", {**SHOW_MENU, "name": "order_snack"}], ["重複", "order_snack", "我的工具"]),
])
def test_a_wrong_definition_gives_a_text_and_nothing_connects(router, call, project, monkeypatch, mock, tools, words):  # noqa: F811
    monkeypatch.setattr(server, "MOCK", mock)
    end = call().asks(tools=tools).gets()
    assert (end["type"], end["code"]) == ("ended", "wrong_tools")
    for word in words:
        assert word in end["message"]
    assert router.realtime.connections == [] and router.lists_asked == []


# --- calls that do not run


@pytest.mark.parametrize("values, text", [
    ({"most": 2}, "缺少：種類（kind）。請問使用者，不要自己填"),
    ({"kind": " "}, "缺少：種類（kind）。請問使用者，不要自己填"),
    ("", "缺少：種類（kind）。請問使用者，不要自己填"),
    ({"kind": "熱的", "most": "3"}, "值的型別不對：最多幾個（most）要是整數。請改成正確的型別再試。"),
    ({"kind": "熱的", "hot": 1}, "值的型別不對：要熱的（hot）要是是或否（true 或 false）。請改成正確的型別再試。"),
    ({"kind": "熱的", "size": 1}, "工具「顯示菜單（show_menu）」沒有這些值：size。"
                                "只能填：種類（kind）、最多幾個（most）、價錢（price）、要熱的（hot）。"),
])
def test_with_wrong_values_the_function_does_not_run_and_the_ai_knows_which_one_to_ask_for(talk, values, text):
    one, there = talk(SHOW_MENU)
    answers_with(there, ("call_1", "show_menu", values))
    told(one, "started")
    told(one, "failed", message=text)   # no request before it
    there.wait_for(lambda: asked(there))
    assert results(there) == [("call_1", text)]


@pytest.mark.parametrize("arguments", ["[]", '{"kind": NaN}', '{"kind": "\\ud83d"}'])
def test_values_that_cannot_be_read_do_not_go_to_the_page(talk, arguments):
    one, there = talk(SHOW_MENU)
    answers_with(there, ("call_1", "show_menu", arguments))
    told(one, "started")
    assert one.gets()["state"] == "failed"
    there.wait_for(lambda: asked(there))
    assert results(there) == [("call_1", "要填的值讀不懂，所以沒有執行。請用 JSON 物件重新填值。")]


# --- a function that does not work


def test_the_ai_gets_a_short_text_for_a_failure_and_the_page_gets_the_whole_reason(talk):
    one, there = talk(SHOW_MENU)
    gives(one, begins(one, there), ok=False, message="TypeError: 秘密的原文")
    end = one.gets()
    assert end["state"] == "failed" and "顯示菜單（show_menu）" in end["message"] and "TypeError: 秘密的原文" in end["message"]
    there.wait_for(lambda: asked(there))
    assert results(there) == [("call_1", FAILED)]
    gives(one, begins(one, there, call_id="call_2"), ok=True)   # the call goes on
    there.wait_for(lambda: asked(there) == 2)


def test_after_the_time_limit_it_is_a_failure_and_the_late_result_does_not_reach_the_ai(talk, monkeypatch):
    monkeypatch.setattr(ai_call_tools, "PAGE_SECONDS", 0.2)
    one, there = talk(SHOW_MENU)
    run = begins(one, there)
    end = one.gets()
    assert end["state"] == "failed" and "超過 0.2 秒" in end["message"]
    there.wait_for(lambda: asked(there))
    gives(one, run, ok=True, result="太晚了")
    quiet(there)
    assert results(there) == [("call_1", FAILED)]
    one.send(type="stop")
    assert one.ends()[1]["code"] == "stopped"


STILL_RUNS = "上一次同樣的內容可能還在做，所以沒有再做一次。不要再呼叫。請告訴使用者，現在還不知道有沒有做成。"


def test_after_the_time_limit_the_same_call_waits_until_the_function_ended(talk, monkeypatch):
    """The page cannot stop a function. So the same call could save an order twice."""
    monkeypatch.setattr(ai_call_tools, "PAGE_SECONDS", 0.2)
    one, there = talk(SHOW_MENU)
    first = begins(one, there)
    assert one.gets()["state"] == "failed"
    there.wait_for(lambda: asked(there))
    answers_with(there, ("call_2", "show_menu", {**HOT, "most": None}))   # the same values
    told(one, "started")
    end = one.gets()   # and no run_tool
    assert end["state"] == "failed" and "還在執行" in end["message"]
    there.wait_for(lambda: asked(there) == 2)
    assert results(there) == [("call_1", FAILED), ("call_2", STILL_RUNS)]
    begins(one, there, {"kind": "冰的"}, call_id="call_3")   # other values run
    assert one.gets()["state"] == "failed"
    gives(one, first, ok=True)   # the first one ended, so the same call can run again
    there.wait_for(lambda: asked(there) == 3)
    gives(one, begins(one, there, call_id="call_4"), ok=True)
    told(one, "done")


def test_the_page_has_30_seconds():
    assert ai_call_tools.PAGE_SECONDS == 30


# --- results that VCStage did not ask for, and wrong ones


@pytest.mark.parametrize("message", [
    {}, {"id": "other", "ok": True, "result": "假的"}, {"id": 1, "ok": True}, {"id": True}, {"id": None}, {"id": ["run_1"]}, {"id": {}}])
def test_a_result_that_nobody_asked_for_does_not_reach_the_router(talk, message):
    one, there = talk(SHOW_MENU)
    one.send(type="tool_result", **message)   # nothing runs
    run = begins(one, there)
    one.send(type="tool_result", **message)   # another one runs
    gives(one, run, ok=True, result="真的")
    told(one, "done")
    there.wait_for(lambda: asked(there))
    quiet(there)
    assert results(there) == [("call_1", "做完了。結果：真的")]


def test_a_result_that_comes_twice_reaches_the_ai_once(talk):
    one, there = talk(SHOW_MENU)
    run = begins(one, there)
    gives(one, run, ok=True, result="第一次")
    gives(one, run, ok=True, result="第二次")
    told(one, "done")
    there.wait_for(lambda: asked(there))
    second = begins(one, there, call_id="call_2")
    assert second != run
    gives(one, run, ok=True, result="第三次")   # the next run does not take it
    gives(one, second, ok=True, result="新的")
    there.wait_for(lambda: asked(there) == 2)
    assert results(there) == [("call_1", "做完了。結果：第一次"), ("call_2", "做完了。結果：新的")]


@pytest.mark.parametrize("answer", [
    {}, {"ok": "yes", "result": "x"}, {"ok": 1}, {"ok": True, "result": 5}, {"ok": True, "result": {"a": 1}},
    {"ok": False}, {"ok": False, "message": ["x"]}])
def test_a_result_with_a_wrong_form_is_a_failure_and_the_call_goes_on(talk, answer):
    one, there = talk(SHOW_MENU)
    gives(one, begins(one, there), **answer)
    end = one.gets()
    assert end["state"] == "failed" and "格式不對" in end["message"]
    there.wait_for(lambda: asked(there))
    quiet(there)
    assert results(there) == [("call_1", FAILED)]


def test_a_very_long_result_is_shorter_and_the_ai_sees_that_there_is_more(talk):
    one, there = talk(SHOW_MENU)
    gives(one, begins(one, there), ok=True, result="長" * 1_000_000)
    told(one, "done")
    there.wait_for(lambda: asked(there))
    [(_call_id, text)] = results(there)
    result = text.removeprefix("做完了。結果：")
    assert len(result) == 2000 and result.endswith("…（結果太長，後面還有，但是這裡沒有）")


def test_half_a_character_does_not_break_the_call(talk):
    """JavaScript can cut an emoji in two. UTF-8 cannot hold a half."""
    one, there = talk(SHOW_MENU)
    gives(one, begins(one, there), ok=True, result="好\ud83d")
    told(one, "done")
    there.wait_for(lambda: asked(there))
    gives(one, begins(one, there, call_id="call_2"), ok=False, message="壞\ud83d")
    assert "壞?" in one.gets()["message"]
    there.wait_for(lambda: asked(there) == 2)
    assert results(there) == [("call_1", "做完了。結果：好?"), ("call_2", FAILED)]


# --- several calls


def test_both_kinds_of_tools_run_in_order_and_the_ai_goes_on_once(talk, project):
    one, there = talk("order_snack", SHOW_MENU)
    answers_with(there, ("call_1", "show_menu", HOT), ("call_2", "order_snack", MING), ("call_3", "show_menu", {"kind": "冰的"}))
    told(one, "started")
    run = asks_page(one)
    time.sleep(0.3)
    assert project.rows() == []   # it waits for the page
    gives(one, run, ok=True, result="一")
    told(one, "done")
    assert [one.gets()["state"] for _ in range(2)] == ["started", "done"]
    assert project.rows() == [("小明", "雞蛋糕")]
    told(one, "started")
    run = asks_page(one, values={"kind": "冰的"})
    assert asked(there) == 0
    gives(one, run, ok=True, result="三")
    there.wait_for(lambda: asked(there))
    quiet(there)
    assert results(there) == [("call_1", "做完了。結果：一"), ("call_2", "做完了。結果：已登記：小明，雞蛋糕"),
                              ("call_3", "做完了。結果：三")]
    assert asked(there) == 1


def test_the_same_call_while_the_function_runs_does_not_run_again(talk):
    one, there = talk(SHOW_MENU)
    run = begins(one, there)
    answers_with(there, ("call_2", "show_menu", HOT))
    there.wait_for(lambda: asked(there))
    assert results(there) == [("call_2", DOING)]
    gives(one, run, ok=True)
    told(one, "done")   # no second request
    there.wait_for(lambda: asked(there) == 2)
    assert results(there) == [("call_2", DOING), ("call_1", "做完了。")]


def test_sound_goes_both_ways_while_a_function_runs(talk):
    one, there = talk(SHOW_MENU)
    run = begins(one, there)
    one.speaks(0.5)
    there.wait_for(lambda: len(there.sound) == len(sound(0.5)))
    there.begins_answer()
    there.speaks("item_1", sound(0.1))
    one.hears("item_1", sound(0.1))
    gives(one, run, ok=True)
    told(one, "done")


# --- the end


def test_after_the_user_hangs_up_no_function_starts(talk):
    one, there = talk(SHOW_MENU, CLEAR)
    answers_with(there, ("call_1", "show_menu", HOT), ("call_2", "clear", {}))
    told(one, "started")
    asks_page(one)
    one.send(type="stop")
    assert one.gets() == {"type": "ended", "code": "stopped", "message": "即時通話結束了。"}
    assert there.closed.wait(2)
    assert results(there) == []


def test_a_result_just_before_the_user_hangs_up_starts_no_other_tool(talk, project):
    """The two messages come together, so the next tool must not begin between them."""
    one, there = talk("order_snack", SHOW_MENU)
    answers_with(there, ("call_1", "show_menu", HOT), ("call_2", "order_snack", MING))
    told(one, "started")
    run = asks_page(one)
    with one._socket.protocol_mutex:   # both in one packet
        for message in ({"type": "tool_result", "id": run, "ok": True}, {"type": "stop"}):
            one._socket.protocol.send_text(json.dumps(message).encode())
        one._socket.socket.sendall(b"".join(one._socket.protocol.data_to_send()))
    while one.gets()["type"] != "ended":
        pass
    time.sleep(1)   # longer than 登記點心 needs
    assert project.rows() == []


@pytest.mark.parametrize("ends", [Caller.leaves, Caller.is_lost])
def test_a_page_that_goes_away_while_its_function_runs_ends_the_call(talk, call, ends):  # noqa: F811
    one, there = talk(SHOW_MENU)
    begins(one, there)
    ends(one)
    assert there.closed.wait(2)
    call().starts()   # the microphone is free


def test_the_values_and_the_results_are_not_kept(talk, project, capfd, caplog):
    caplog.set_level("DEBUG")
    before = {path for path in project.root.rglob("*") if path.is_file()}
    one, there = talk(SHOW_MENU)
    gives(one, begins(one, there, {"kind": "填的秘密"}), ok=True, result="回答的秘密")
    told(one, "done")
    gives(one, begins(one, there, {"kind": "填的秘密"}, "call_2"), ok=False, message="出錯的秘密")
    there.wait_for(lambda: asked(there) == 2)
    one.send(type="stop")
    while one.gets()["type"] != "ended":
        pass
    assert {path for path in project.root.rglob("*") if path.is_file() and "__pycache__" not in path.parts} <= before
    said = "".join([*capfd.readouterr(), *(record.getMessage() for record in caplog.records
                                           if record.name not in ("websockets.server", "websockets.client"))])
    assert "秘密" not in said
