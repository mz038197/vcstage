"""The AI of a 即時通話 uses the 我的工具 that the page lists (docs/adr/0016). The router is a local fake, and the tools are
real Python files in a copy of the project. VCStage runs on a real local socket, as in test_ai_call.py.
"""

import shutil
import time
from pathlib import Path

import pytest
from fake_router import router  # noqa: F401 (router is a fixture)
from test_ai_call import Caller, call  # noqa: F401 (call is a fixture)
from test_ai_captions import page, sound, vcstage  # noqa: F401 (page and vcstage are fixtures)
from test_my_tools_use import ORDER_SNACK
from window_project import folder  # noqa: F401 (a fixture)

from shell import db, my_tools, server

REPO = Path(__file__).resolve().parent.parent
MING = {"name": "小明", "snack": "雞蛋糕"}


class Project:
    def __init__(self, root):
        self.root = root

    def write(self, **files):
        for name, text in files.items():
            (self.root / "tools" / f"{name}.py").write_text(text, encoding="utf-8")

    def rows(self):
        return [(row["name"], row["snack"]) for row in db.run("SELECT * FROM orders", stage=self.root / "stage")["rows"]]


@pytest.fixture
def project(folder, monkeypatch):  # noqa: F811
    """A copy of the template with its own database and 登記點心."""
    for name in ("shell", "tools", "stage"):
        shutil.copytree(REPO / name, folder / name, ignore=shutil.ignore_patterns("__pycache__", "app.db*", "static"))
    (folder / "stage" / "db" / "migrations" / "002_orders.sql").write_text(
        "CREATE TABLE orders (name TEXT, snack TEXT);", encoding="utf-8")
    monkeypatch.setattr(server, "STAGE", folder / "stage")
    made = Project(folder)
    made.write(order_snack=ORDER_SNACK)
    return made


def answers_with(there, *calls, status="completed"):
    """One answer of the AI that only asks for tools: (call_id, name, values) for each call."""
    there.begins_answer()
    for call_id, name, values in calls:
        there.calls_tool(name, values, call_id, f"item_{call_id}")
    there.ends_answer(status)


def results(there):
    """What the AI got: (call_id, text) for each result."""
    items = [event["item"] for event in there.sent("conversation.item.create")]
    assert all(item.keys() == {"type", "call_id", "output"} and item["type"] == "function_call_output" for item in items)
    return [(item["call_id"], item["output"]) for item in items]


def asked(there):
    """How often VCStage asked the AI to go on, without the greeting."""
    return len(there.sent("response.create"))


@pytest.fixture
def talk(router, project, call):  # noqa: F811
    """Call talk(*tools) for a call without a greeting. It gives the page and the router side."""
    def start(*tools):
        one = call().starts(greeting=False, tools=list(tools))
        return one, router.realtime.connection(len(router.realtime.connections) - 1)
    return start


# --- a tool runs


def test_the_ai_uses_a_tool_of_the_student_and_goes_on_with_its_result(talk, project):
    one, there = talk("order_snack")
    answers_with(there, ("call_1", "order_snack", MING))
    there.wait_for(lambda: asked(there))
    assert project.rows() == [("小明", "雞蛋糕")]
    assert results(there) == [("call_1", "做完了。結果：已登記：小明，雞蛋糕")]
    assert [event["type"] for event in there.events][1:] == ["conversation.item.create", "response.create"]
    assert one.gets() == {"type": "tool", "name": "order_snack", "title": "登記點心", "state": "started"}
    assert one.gets() == {"type": "tool", "name": "order_snack", "title": "登記點心", "state": "done"}


def test_the_ai_gets_the_purpose_and_the_values_of_each_tool(router, talk, project):  # noqa: F811
    project.write(count='''\
def count(what: str, most: int, part: float = 0.5, all: bool = False):
    """數一數。

    what: 要數什麼
    most: 最多幾個
    all: 全部都數
    """
''', plain="def plain():\n    return 1\n")
    _one, there = talk("order_snack", "count", "plain")
    session = there.sent("session.update")[0]["session"]
    assert session["tools"] == [
        {"type": "function", "name": "order_snack", "description": "登記點心：幫一位同學登記一份點心。", "parameters": {
            "type": "object", "properties": {"name": {"type": "string", "description": "名字"},
                                             "snack": {"type": "string", "description": "點心"}},
            "required": ["name", "snack"], "additionalProperties": False}},
        {"type": "function", "name": "count", "description": "count：數一數。", "parameters": {
            "type": "object", "properties": {"what": {"type": "string", "description": "要數什麼"},
                                             "most": {"type": "integer", "description": "最多幾個"},
                                             "part": {"type": "number", "description": "part"},
                                             "all": {"type": "boolean", "description": "全部都數"}},
            "required": ["what", "most"], "additionalProperties": False}},
        {"type": "function", "name": "plain", "description": "plain", "parameters": {
            "type": "object", "properties": {}, "required": [], "additionalProperties": False}}]


def test_an_empty_list_is_a_call_without_tools(talk):
    _one, there = talk()
    assert "tools" not in there.sent("session.update")[0]["session"]


# --- the check of the list before the call


LONG = "a" * 65
RUNS = "from pathlib import Path\nPath('it_ran').touch()\n"   # when somebody runs the file and does not only read it


@pytest.mark.parametrize("mock", [False, True])
@pytest.mark.parametrize("tools, words", [
    (["no_such"], ["no_such", "登記點心（order_snack）"]),
    (["登記點心"], ["登記點心", "英文名字"]),
    ([""], ["英文名字"]),
    (["order_snack", "bad"], ["bad", "不能用", "tools/bad.py 第 1 行", "Coding Agent"]),
    (["order_snack", "add_note", "order_snack"], ["重複", "order_snack"]),
    ([LONG], [LONG, "64"]),
    (["order_snack", {"name": "show_menu"}], ["網頁的功能", "show_menu", "用途"]),   # test_ai_call_page_tools.py has more
    ([5], ["英文名字"]), ([None], ["英文名字"]), ([["order_snack"]], ["英文名字"]),
    ("order_snack", ["清單"]), ({}, ["清單"]), (0, ["清單"]),
])
def test_a_wrong_list_gives_a_text_and_nothing_connects_or_runs(router, call, project, monkeypatch, mock, tools, words):  # noqa: F811
    monkeypatch.setattr(server, "MOCK", mock)
    project.write(bad="def bad(:\n", order_snack=RUNS + ORDER_SNACK, **{LONG: f"def {LONG}():\n    pass\n"})
    end = call().asks(tools=tools).gets()
    assert (end["type"], end["code"]) == ("ended", "wrong_tools")
    for word in words:
        assert word in end["message"]
    assert router.realtime.connections == [] and router.lists_asked == []
    assert not (project.root / "it_ran").exists()


def test_the_mock_mode_works_with_tools(call, project, monkeypatch):  # noqa: F811
    monkeypatch.setattr(server, "MOCK", True)
    one = call().starts(tools=["order_snack"])
    assert one.gets()["type"] == "speaking"


# --- which calls run


def test_a_tool_that_the_page_did_not_list_does_not_run(talk, project):
    _one, there = talk("order_snack")
    answers_with(there, ("call_1", "add_note", {"text": "買牛奶"}), ("call_2", "no_such", {}))
    there.wait_for(lambda: asked(there))
    assert results(there) == [
        ("call_1", "這通電話沒有「add_note」這個工具，所以沒有執行。請不要再用這個名字。"),
        ("call_2", "這通電話沒有「no_such」這個工具，所以沒有執行。請不要再用這個名字。")]
    assert db.run("SELECT * FROM notes WHERE text = '買牛奶'", stage=project.root / "stage")["rows"] == []


def test_several_calls_run_one_by_one_and_the_ai_goes_on_once(talk, project):
    one, there = talk("order_snack")
    names = ["小明", "小華", "小美"]
    answers_with(there, *((f"call_{name}", "order_snack", {"name": name, "snack": "布丁"}) for name in names))
    there.wait_for(lambda: asked(there))
    assert project.rows() == [(name, "布丁") for name in names]
    assert [call_id for call_id, _text in results(there)] == [f"call_{name}" for name in names]
    assert [one.gets()["state"] for _ in range(6)] == ["started", "done"] * 3   # never two at the same time
    quiet(there)
    assert [event["type"] for event in there.events][1:] == ["conversation.item.create"] * 3 + ["response.create"]


def quiet(there):
    """All that VCStage had to do is done: it answers a new call, and nothing else came before it."""
    before = asked(there)
    answers_with(there, ("last", "no_such", {}))
    there.wait_for(lambda: [call_id for call_id, _text in results(there)][-1:] == ["last"] and asked(there) > before)
    assert asked(there) == before + 1
    del there.events[-2:]


def test_a_call_runs_once_also_when_its_events_come_twice(talk, project):
    _one, there = talk("order_snack")
    there.begins_answer()
    there.calls_tool("order_snack", MING)
    there.calls_tool("order_snack", MING)
    there.ends_answer()
    there.wait_for(lambda: asked(there))
    answers_with(there, ("call_1", "order_snack", MING))   # and in another answer
    quiet(there)
    assert project.rows() == [("小明", "雞蛋糕")] and len(results(there)) == 1 and asked(there) == 1


@pytest.mark.parametrize("status", ["cancelled", "incomplete", "failed"])
def test_a_call_in_an_answer_that_is_not_complete_does_not_run(talk, project, status):
    _one, there = talk("order_snack")
    answers_with(there, ("call_1", "order_snack", MING), status=status)
    quiet(there)
    assert project.rows() == [] and results(there) == []


def test_a_call_in_an_answer_that_the_user_interrupts_does_not_run(talk, project):
    one, there = talk("order_snack")
    there.begins_answer()
    there.calls_tool("order_snack", MING)   # the call is complete, but the answer is not
    there.hears_user()
    assert one.gets() == {"type": "interrupted"}
    quiet(there)
    assert project.rows() == [] and results(there) == []


def test_when_the_user_speaks_just_before_a_complete_answer_the_ai_knows_that_its_call_did_not_run(talk, project):
    """The answer was already complete at OpenAI, so OpenAI keeps the call. Without a result, the AI could say that it is done."""
    one, there = talk("order_snack")
    there.begins_answer()
    there.calls_tool("order_snack", MING)
    there.says("input_audio_buffer.speech_started", audio_start_ms=0, item_id="user_1")
    there.ends_answer("completed")
    assert one.gets() == {"type": "interrupted"}
    there.wait_for(lambda: results(there))
    assert results(there) == [("call_1", "使用者插話了，所以沒有執行。請照使用者剛才說的，決定要不要再呼叫。")]
    quiet(there)
    assert project.rows() == [] and asked(there) == 0   # OpenAI answers the user by itself
    there.begins_answer()
    there.ends_answer()
    answers_with(there, ("call_2", "order_snack", MING))   # the user still wants it
    there.wait_for(lambda: len(results(there)) == 2)
    assert project.rows() == [("小明", "雞蛋糕")]


# --- a tool that does not work


FAILED = "沒有做成。它可能已經做了一部分，不要自己再試。請告訴使用者沒有做成。"


def ends_with(one, there, tool, values):
    """One call. It gives what the AI and the page got."""
    answers_with(there, ("call_1", tool, values))
    there.wait_for(lambda: asked(there))
    assert one.gets()["state"] == "started"
    [(_call_id, text)] = results(there)
    return text, one.gets()


def test_the_ai_gets_a_short_text_for_a_failure_and_the_page_gets_the_whole_reason(talk, project):
    project.write(breaks="from shell import tool\n\n\n@tool('壞掉')\ndef breaks():\n    raise ValueError('秘密的原文')\n")
    one, there = talk("breaks", "order_snack")
    text, told = ends_with(one, there, "breaks", {})
    assert text == FAILED
    assert told.pop("message").startswith("工具「壞掉（breaks）」執行時出錯。tools/breaks.py 第 6 行：ValueError: 秘密的原文")
    assert told == {"type": "tool", "name": "breaks", "title": "壞掉", "state": "failed"}
    answers_with(there, ("call_2", "order_snack", MING))   # the call goes on
    there.wait_for(lambda: asked(there) == 2)
    assert project.rows() == [("小明", "雞蛋糕")]


def test_a_tool_that_takes_too_long_is_stopped(talk, project, monkeypatch):
    monkeypatch.setattr(my_tools, "RUN_SECONDS", 1)
    project.write(loops="def loops():\n    while True:\n        pass\n")
    text, told = ends_with(*talk("loops"), "loops", {})
    assert text == FAILED
    assert told["state"] == "failed" and "超過 1 秒" in told["message"]


def test_a_problem_of_vcstage_with_a_tool_does_not_end_the_call(talk, monkeypatch):
    def fails(*_):
        raise OSError("disk full")
    monkeypatch.setattr(my_tools, "use_my_tool", fails)
    text, told = ends_with(*talk("order_snack"), "order_snack", MING)
    assert text == FAILED and "disk full" in told["message"]


def test_a_tool_that_breaks_during_the_call_does_not_run(talk, project):
    one, there = talk("order_snack")
    project.write(order_snack="def order_snack(:\n")
    text, told = ends_with(one, there, "order_snack", MING)
    assert text == "這個工具現在不能用，所以沒有執行。請告訴使用者沒有做成。"
    assert "tools/order_snack.py 第 1 行" in told["message"]


@pytest.mark.parametrize("values, text", [
    ({"name": "小明"}, "缺少：點心（snack）。請問使用者，不要自己填"),
    ({"name": " ", "snack": None}, "缺少：名字（name）、點心（snack）。請問使用者，不要自己填"),
    ("", "缺少：名字（name）、點心（snack）。請問使用者，不要自己填"),
    ({**MING, "snack": 2}, "值的型別不對：點心（snack）要是文字。請改成正確的型別再試。"),
    ({**MING, "count": 2}, "工具「登記點心（order_snack）」沒有這些值：count。只能填：名字（name）、點心（snack）。"),
])
def test_with_wrong_values_the_ai_knows_which_one_to_ask_for(talk, project, values, text):
    got, told = ends_with(*talk("order_snack"), "order_snack", values)
    assert (got, told["state"], told["message"]) == (text, "failed", text)
    assert project.rows() == []


@pytest.mark.parametrize("arguments", ['{"name": "小', "[]", "5", "null", '{"name": NaN, "snack": "a"}', "[" * 5000])
def test_arguments_that_are_no_json_object_do_not_run(talk, project, arguments):
    text, told = ends_with(*talk("order_snack"), "order_snack", arguments)
    assert text == "要填的值讀不懂，所以沒有執行。請用 JSON 物件重新填值。"
    assert told["state"] == "failed" and told["message"]
    assert project.rows() == []


# --- the result


@pytest.mark.parametrize("returns, text", [
    ("None", "做完了。"), ("''", "做完了。"), ("0", "做完了。結果：0"),
    ("[{'點心': '布丁', 'count': 2}]", '做完了。結果：[{"點心": "布丁", "count": 2}]'),
    ("'長' * 2000", "做完了。結果：" + "長" * 2000),
])
def test_the_ai_gets_the_result(talk, project, returns, text):
    project.write(gives=f"def gives():\n    return {returns}\n")
    assert ends_with(*talk("gives"), "gives", {})[0] == text


@pytest.mark.parametrize("returns", ["'長' * 2001", "['長'] * 1000"])
def test_a_long_result_is_shorter_and_the_ai_sees_that_there_is_more(talk, project, returns):
    project.write(gives=f"def gives():\n    return {returns}\n")
    text, told = ends_with(*talk("gives"), "gives", {})
    result = text.removeprefix("做完了。結果：")
    assert len(result) == 2000 and "長" in result and result.endswith("…（結果太長，後面還有，但是這裡沒有）")
    assert told["state"] == "done"


# --- while a tool runs


@pytest.fixture
def slow(project):
    """登記點心 waits before it saves. slow.begins() waits until it runs, and slow.goes_on() lets it save."""
    project.write(order_snack=ORDER_SNACK.replace("    db.run(", '''\
    import time
    from pathlib import Path
    Path("begun").touch()
    while not Path("go_on").exists():
        time.sleep(0.01)
    db.run('''))

    def wait_until(ready):
        ends = time.monotonic() + 10
        while not ready():
            assert time.monotonic() < ends, "it did not happen"
            time.sleep(0.01)
    project.wait_until = wait_until
    project.begins = lambda: wait_until((project.root / "begun").exists)
    project.goes_on = (project.root / "go_on").touch
    yield project
    project.goes_on()


def test_sound_goes_both_ways_while_a_tool_runs(talk, slow):
    one, there = talk("order_snack")
    answers_with(there, ("call_1", "order_snack", MING))
    slow.begins()
    assert one.gets()["state"] == "started"
    one.speaks(0.5)
    there.wait_for(lambda: len(there.sound) == len(sound(0.5)))
    there.begins_answer()
    there.speaks("item_1", sound(0.1))
    one.hears("item_1", sound(0.1))
    assert slow.rows() == []
    slow.goes_on()
    assert one.gets()["state"] == "done"


@pytest.mark.parametrize("ends", [lambda one: one.send(type="stop"), Caller.leaves, Caller.is_lost])
def test_after_the_end_a_started_tool_finishes_and_the_next_one_does_not_start(router, talk, slow, call, ends):  # noqa: F811
    one, there = talk("order_snack")
    answers_with(there, ("call_1", "order_snack", MING), ("call_2", "order_snack", {"name": "小華", "snack": "布丁"}))
    slow.begins()
    ends(one)
    assert there.closed.wait(2)   # it does not wait for the tool
    other = call().starts(greeting=False)   # the microphone is free
    assert slow.rows() == []
    slow.goes_on()
    slow.wait_until(slow.rows)
    other.send(type="stop")
    other.ends()
    assert slow.rows() == [("小明", "雞蛋糕")]
    assert results(there) == []


def test_a_tool_that_ends_while_another_answer_is_open_waits_with_its_request(talk, slow):
    _one, there = talk("order_snack")
    answers_with(there, ("call_1", "order_snack", MING))
    slow.begins()
    there.hears_user("user_1")
    there.user_is_ready("user_1", None)
    there.begins_answer()   # 「好了嗎？」. This answer does not know the result
    slow.goes_on()
    there.wait_for(lambda: results(there))
    there.words("item_1", "還沒。")
    assert asked(there) == 0
    there.ends_answer()
    there.wait_for(lambda: asked(there))
    quiet(there)
    assert asked(there) == 1


def test_an_answer_that_begins_after_the_result_needs_no_other_one(talk, slow):
    one, there = talk("order_snack")
    answers_with(there, ("call_1", "order_snack", MING))
    slow.begins()
    there.hears_user("user_1")   # the user still speaks when the tool ends
    slow.goes_on()
    there.wait_for(lambda: results(there))
    there.begins_answer()   # OpenAI does this by itself when the user is ready
    there.speaks("item_1", sound(0.1))
    while one.gets() != sound(0.1):
        pass
    there.ends_answer()
    quiet(there)
    assert asked(there) == 0


def test_a_request_that_openai_refuses_comes_again_after_the_open_answer(talk, slow):
    _one, there = talk("order_snack")
    answers_with(there, ("call_1", "order_snack", MING))
    slow.begins()
    there.begins_answer(slow=True)   # VCStage does not know it yet
    slow.goes_on()
    there.wait_for(lambda: asked(there) == 1)
    there.ends_answer()
    there.wait_for(lambda: asked(there) == 2)
    quiet(there)
    assert asked(there) == 2


# --- the same call again, before the first one has its result


DOING = "同樣的內容正在做，還沒做完，所以沒有再做一次。不要再呼叫，做完以後你會收到結果。"
DONE = "做完了。結果：已登記：小明，雞蛋糕"


def test_the_same_call_while_the_tool_runs_does_not_run_again(talk, slow):
    one, there = talk("order_snack")
    answers_with(there, ("call_1", "order_snack", MING))
    slow.begins()
    there.hears_user("user_1")   # 「好了嗎？」. The tool goes on
    there.user_is_ready("user_1", None)
    answers_with(there, ("call_2", "order_snack", {"snack": "雞蛋糕", "name": "小明"}))   # another order of the names
    there.wait_for(lambda: asked(there))   # the AI can say it at once, before the tool ends
    assert results(there) == [("call_2", DOING)] and slow.rows() == []
    slow.goes_on()
    there.wait_for(lambda: asked(there) == 2)
    quiet(there)
    assert results(there) == [("call_2", DOING), ("call_1", DONE)] and slow.rows() == [("小明", "雞蛋糕")]
    states = [one.gets() for _ in range(3)]
    assert [told.get("state") for told in states if told["type"] == "tool"] == ["started", "done"]   # only one run


def test_the_same_tool_with_other_values_runs_after_the_first_one(talk, slow):
    _one, there = talk("order_snack")
    answers_with(there, ("call_1", "order_snack", MING))
    slow.begins()
    answers_with(there, ("call_2", "order_snack", MING), ("call_3", "order_snack", {**MING, "snack": "布丁"}))
    there.wait_for(lambda: results(there))
    slow.goes_on()
    there.wait_for(lambda: asked(there))
    quiet(there)
    assert slow.rows() == [("小明", "雞蛋糕"), ("小明", "布丁")] and asked(there) == 1
    assert [call_id for call_id, _text in results(there)] == ["call_2", "call_1", "call_3"]


def test_the_same_call_twice_in_one_answer_runs_once(talk, project):
    _one, there = talk("order_snack")
    answers_with(there, ("call_1", "order_snack", MING), ("call_2", "order_snack", MING))
    there.wait_for(lambda: asked(there))
    quiet(there)
    assert project.rows() == [("小明", "雞蛋糕")] and asked(there) == 1
    assert sorted(results(there)) == [("call_1", DONE), ("call_2", DOING)]


def test_the_same_call_as_one_that_waits_does_not_run_again(talk, slow):
    _one, there = talk("order_snack")
    hua = {"name": "小華", "snack": "布丁"}
    answers_with(there, ("call_1", "order_snack", MING), ("call_2", "order_snack", hua))
    slow.begins()
    answers_with(there, ("call_3", "order_snack", hua))
    there.wait_for(lambda: results(there) == [("call_3", DOING)])
    slow.goes_on()
    there.wait_for(lambda: asked(there) == 2)   # for call_3, and after the last result
    quiet(there)
    assert slow.rows() == [("小明", "雞蛋糕"), ("小華", "布丁")] and len(results(there)) == 3


def test_a_value_that_is_left_out_is_the_same_as_an_empty_one(talk, project):
    project.write(count="def count(what: str, note: str = ''):\n    return what\n")
    _one, there = talk("count")
    answers_with(there, ("call_1", "count", {"what": "a"}), ("call_2", "count", {"what": "a", "note": None}))
    there.wait_for(lambda: asked(there))
    assert sorted(results(there)) == [("call_1", "做完了。結果：a"), ("call_2", DOING)]


def test_the_same_call_after_the_first_one_ended_runs_again(talk, project):
    _one, there = talk("order_snack")
    for count in (1, 2):
        answers_with(there, (f"call_{count}", "order_snack", MING))
        there.wait_for(lambda: asked(there) == count)
    assert project.rows() == [("小明", "雞蛋糕")] * 2
    assert results(there) == [("call_1", DONE), ("call_2", DONE)]


def test_after_the_time_limit_the_tool_is_stopped_so_the_same_call_runs_again(talk, project, monkeypatch):
    monkeypatch.setattr(my_tools, "RUN_SECONDS", 3)
    project.write(slow_one="""\
def slow_one():
    import time
    from pathlib import Path
    begun = Path("begun")
    if begun.exists():
        return "第二次"
    begun.touch()
    time.sleep(5)
    Path("still_ran").touch()
""")
    _one, there = talk("slow_one")
    answers_with(there, ("call_1", "slow_one", {}))
    there.wait_for(lambda: asked(there))
    answers_with(there, ("call_2", "slow_one", {}))
    there.wait_for(lambda: asked(there) == 2)
    assert results(there) == [("call_1", FAILED), ("call_2", "做完了。結果：第二次")]
    time.sleep(3)   # longer than the first run had left
    assert not (project.root / "still_ran").exists()


# --- the data on the page, and what stays


def test_the_page_draws_the_new_data_and_does_not_load_again(talk, project):
    project.rows()   # makes app.db
    data, stage = server.check_db(), server.check_stage()
    _one, there = talk("order_snack")
    answers_with(there, ("call_1", "order_snack", MING))
    there.wait_for(lambda: asked(there))
    assert server.check_db() > data   # what the watcher of the server looks at: it sends db-change for db.watch
    assert server.check_stage() == stage


def test_the_values_and_the_results_are_not_kept(talk, project, capfd, caplog):
    caplog.set_level("DEBUG")
    project.write(says="def says(text: str):\n    print(text)\n    return '回答的秘密'\n",
                  breaks="def breaks(text: str):\n    raise ValueError(text)\n")
    before = {path for path in project.root.rglob("*") if path.is_file()}
    one, there = talk("says", "breaks")
    answers_with(there, ("call_1", "says", {"text": "填的秘密"}), ("call_2", "breaks", {"text": "填的秘密"}),
                 ("call_3", "says", '{"text": "填的秘密'))
    there.wait_for(lambda: asked(there))
    one.send(type="stop")
    while one.gets()["type"] != "ended":
        pass
    assert "回答的秘密" in results(there)[0][1]
    assert {path for path in project.root.rglob("*") if path.is_file() and "__pycache__" not in path.parts} <= before
    # websockets.server and .client have the lines of the fake router and of the page of this test
    said = "".join([*capfd.readouterr(), *(record.getMessage() for record in caplog.records
                                           if record.name not in ("websockets.server", "websockets.client"))])
    assert not any(secret in said for secret in ("填的秘密", "回答的秘密", "breaks.py"))
