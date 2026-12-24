"""use_my_tool and /check through the tool port: the check of the values, and the run (docs/adr/0006)."""

import json
import shutil
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
import requests

from shell import db, my_tools, tool_port

REPO = Path(__file__).resolve().parent.parent
EXAMPLES = Path(__file__).resolve().parent / "my_tools_check"   # VansPod has the same files
SNACK = {"name": "小明", "snack": "雞蛋糕"}

ORDER_SNACK = '''\
from shell import db, tool


@tool("登記點心")
def order_snack(name: str, snack: str) -> str:
    """幫一位同學登記一份點心。

    name: 名字
    snack: 點心
    """
    db.run("INSERT INTO orders (name, snack) VALUES (?, ?)", [name, snack])
    return f"已登記：{name}，{snack}"
'''


class Project:
    """A copy of the template with its own database, and its open tool port."""

    def __init__(self, root: Path):
        self.root = root
        for folder in ("shell", "tools", "stage"):
            shutil.copytree(REPO / folder, root / folder,
                            ignore=shutil.ignore_patterns("__pycache__", "app.db*", "static"))
        (root / "stage" / "db" / "migrations" / "002_orders.sql").write_text(
            "CREATE TABLE orders (name TEXT, snack TEXT);", encoding="utf-8")
        self.write(order_snack=ORDER_SNACK)
        self.port = tool_port.start(root)

    def write(self, **files) -> None:
        for name, text in files.items():
            (self.root / "tools" / f"{name}.py").write_text(text, encoding="utf-8")

    def rows(self, table="orders") -> list[dict]:
        return db.run(f"SELECT * FROM {table}", stage=self.root / "stage")["rows"]

    def post(self, path, **options) -> requests.Response:
        headers = {"X-VCStage-Code": self.port.code, "Accept": "application/json, text/event-stream",
                   **options.pop("headers", {})}
        return requests.post(f"http://127.0.0.1:{self.port.number}{path}", headers=headers, timeout=40, **options)

    def check(self, tool_name, values=None) -> dict:
        return self.check_raw(json={"tool_name": tool_name, "values": values})

    def check_raw(self, **options) -> dict:
        response = self.post("/check", **options)
        assert response.status_code == 200, response.text
        return response.json()

    def call(self, name, arguments) -> dict:
        """The answer object as VansPod reads it: the JSON text of the only content item, from one POST."""
        response = self.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                                           "params": {"name": name, "arguments": arguments}})
        assert response.status_code == 200, response.text
        result = response.json()["result"]
        item, = result["content"]
        answer = json.loads(item["text"])
        assert result["structuredContent"] == answer
        return answer

    def use(self, tool_name, values=None) -> dict:
        return self.call("use_my_tool", {"tool_name": tool_name, "values": values})


@pytest.fixture
def project(tmp_path):
    project = Project(tmp_path)
    yield project
    project.port.stop()


@pytest.fixture(params=["check", "use"])
def ask(project, request):
    """The same refusal comes from /check and from use_my_tool."""
    return getattr(project, request.param)


def example(name: str) -> dict:
    return json.loads((EXAMPLES / f"{name}.json").read_text(encoding="utf-8"))


# --- the examples of VC-358
def test_check_gives_the_example_answer_for_the_example_request(project):
    answer = project.check_raw(json=example("request"))
    assert answer == {**example("passed"), "call_id": answer["call_id"]}   # a new one each time
    assert project.rows() == []   # the check runs nothing


def test_check_gives_the_example_answer_for_a_missing_value(project):
    request = example("request")
    del request["values"]["name"]
    assert project.check_raw(json=request) == example("missing-values")


# --- /check: who can ask
def test_check_has_the_protection_of_the_tool_port(project):
    request = example("request")
    assert project.post("/check", json=request, headers={"X-VCStage-Code": "wrong"}).status_code == 401
    assert project.post("/check", json=request, headers={"Origin": "https://example.com"}).status_code == 403
    assert project.post("/check", json=request, headers={"Host": "example.com"}).status_code == 403
    assert project.post("/check", json=request).status_code == 200


def test_agents_see_only_the_two_shared_tools(project):
    response = project.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}})
    assert [tool["name"] for tool in response.json()["result"]["tools"]] == ["list_my_tools", "use_my_tool"]


# --- which tool
def test_a_chinese_name_finds_no_tool_and_gives_the_names(project, ask):
    answer = ask("登記點心", SNACK)
    assert (answer["ok"], answer["error"]) == (False, "tool_not_found")
    assert answer["tools"] == [{"tool_name": "add_note", "title": "新增筆記"},
                               {"tool_name": "order_snack", "title": "登記點心"}]
    assert "登記點心（order_snack）" in answer["message"]
    assert "tool_name" not in answer
    assert project.rows() == []


@pytest.mark.parametrize("name", ["Order_Snack", "order_snack.py", "../tools/order_snack", " order_snack", "_shared"])
def test_a_name_that_is_almost_right_finds_no_tool(project, name):
    project.write(_shared="def _shared(): pass\n")
    assert project.check(name, SNACK)["error"] == "tool_not_found"


def test_with_no_tools_the_answer_says_how_to_make_the_first_one(project, ask):
    shutil.rmtree(project.root / "tools")
    answer = ask("order_snack")
    assert (answer["error"], answer["tools"]) == ("tool_not_found", [])
    assert "vcstage skill" in answer["message"]


def test_two_tools_with_one_chinese_name_both_work(project):
    project.write(a="from shell import tool\n@tool('甲')\ndef a(): return 'a'\n",
                  b="from shell import tool\n@tool('甲')\ndef b(): return 'b'\n")
    assert [(project.use(name)["title"], project.use(name)["result"]) for name in "ab"] == [("甲", "a"), ("甲", "b")]


def test_a_broken_tool_is_refused_and_the_others_work(project, ask):
    project.write(bad="def bad(a):\n    return (\n")
    answer = ask("bad")
    assert (answer["error"], answer["file"], answer["line"]) == ("tool_broken", "tools/bad.py", 2)
    assert (answer["tool_name"], answer["title"]) == ("bad", "bad")
    assert answer["reason"] in answer["message"] and "tools/bad.py" in answer["message"]
    assert ask("order_snack", SNACK)["ok"]


# --- which values
def test_a_blank_text_is_a_missing_value(project, ask):
    answer = ask("order_snack", {"name": " \n", "snack": None})
    assert answer["error"] == "missing_values"
    assert answer["message"] == "缺少：名字（name）、點心（snack）。請問使用者，不要自己填"
    assert project.rows() == []


def test_no_values_at_all_is_an_empty_object(project):
    assert project.check_raw(json={"tool_name": "order_snack"})["error"] == "missing_values"


def test_a_value_that_the_tool_does_not_have_is_refused(project, ask):
    answer = ask("order_snack", {**SNACK, "名字": "小明"})
    assert (answer["error"], answer["unknown"]) == ("unknown_values", ["名字"])
    assert project.rows() == []


TYPES = "def t(a: str = '', b: int = 0, c: float = 0, d: bool = False): return repr([a, b, c, d])\n"


@pytest.mark.parametrize("name, value, expected", [
    ("a", 3, "text"), ("a", ["x"], "text"),
    ("b", "3", "integer"), ("b", 3.5, "integer"), ("b", True, "integer"),
    ("c", "3.5", "decimal"), ("c", True, "decimal"),
    ("d", "true", "yes_no"), ("d", 1, "yes_no"),
])
def test_another_type_is_refused(project, name, value, expected):
    project.write(t=TYPES)
    answer = project.use("t", {name: value})
    assert answer["error"] == "wrong_type"
    assert answer["wrong"] == [{"name": name, "label": name, "expected": expected}]


def test_the_right_types_are_not_changed_and_an_integer_is_also_a_decimal(project):
    project.write(t=TYPES)
    assert project.use("t", {"a": "3", "b": 3, "c": 3, "d": True})["result"] == "['3', 3, 3, True]"
    assert project.use("t", {"c": 1.5})["result"] == "['', 0, 1.5, False]"


def test_check_lists_the_filled_values_in_the_order_of_the_function(project):
    project.write(t=TYPES)
    assert project.check("t", {"d": False, "b": 0, "a": " "})["values"] == [
        {"name": "b", "label": "b", "value": 0}, {"name": "d", "label": "d", "value": False}]


def test_one_error_at_a_time_in_the_order_of_the_spec(project):
    project.write(t="def t(a, b: int): pass\n", bad="def bad(a: list): pass\n")
    assert project.check("bad", {"x": 1})["error"] == "tool_broken"
    assert project.check("t", {"b": "1", "x": 1})["error"] == "missing_values"
    assert project.check("t", {"a": "1", "b": "1", "x": 1})["error"] == "unknown_values"
    assert project.check("t", {"a": "1", "b": "1"})["error"] == "wrong_type"
    assert project.check("t", {"a": "1", "b": 1})["ok"]


# --- a request that is not complete
@pytest.mark.parametrize("body", [
    b"", b"{", b"\xff\xfe{", b"[]", b"null", b"{}", b'{"tool_name": 3}', b'{"tool_name": ""}',
    b'{"tool_name": "order_snack", "values": []}', b'{"tool_name": "order_snack", "values": "x"}',
    b'{"tool_name": "order_snack", "values": {"name": NaN}}',
    b'{"tool_name": "order_snack", "values": {"name": "\\ud800"}}', b"[" * 100_000,
])
def test_check_refuses_a_body_that_is_not_a_request(project, body):
    answer = project.check_raw(data=body)
    assert (answer["ok"], answer["error"]) == (False, "invalid_request")
    assert "tool_name" in answer["message"]


@pytest.mark.parametrize("arguments", [None, {}, {"values": SNACK}, {"tool_name": None},
                                       {"tool_name": "order_snack", "values": [1]}])
def test_use_my_tool_refuses_a_call_that_is_not_complete_in_chinese(project, arguments):
    answer = project.call("use_my_tool", arguments)
    assert answer["error"] == "invalid_request"
    assert "請" in answer["message"]


# --- the run
def test_add_note_adds_a_row(project):
    assert project.use("add_note", {"text": "買牛奶"}) == {
        "ok": True, "tool_name": "add_note", "title": "新增筆記", "result": "已新增筆記：買牛奶"}
    assert project.rows("notes")[-1]["text"] == "買牛奶"


def test_a_changed_tool_works_at_the_next_use(project):
    for number in range(3):   # the same size and perhaps the same second: a cached file would give the old result
        project.write(t=f"from tools._shared import A\ndef t(): return [{number}, A]\n", _shared=f"A = {number}\n")
        assert project.use("t")["result"] == [number, number]


def test_a_tool_that_is_broken_after_the_check_does_not_run(project):
    assert project.check("order_snack", SNACK)["ok"]
    project.write(order_snack=ORDER_SNACK + "\nreturn\n")
    assert project.use("order_snack", SNACK)["error"] == "tool_broken"
    assert project.rows() == []


def test_print_and_input_do_not_touch_the_answer(project, capfd):
    project.write(t="import os\ndef t():\n    for _ in range(3000): print('好😀' * 100)\n"
                    "    os.write(1, b'raw'); os.system('echo child')\n"
                    "    try: input()\n    except EOFError: return '完成'\n")
    assert project.use("t")["result"] == "完成"
    shown = capfd.readouterr()
    assert "好" not in shown.out + shown.err and "child" not in shown.out and "raw" not in shown.out


NESTED = "x = []\nfor _ in range(400): x = [x]\n"


@pytest.mark.parametrize("text, result", [
    ("def t(): pass\n", None),
    ("def t(): return {'數量': 2, 'ok': [True, 1.5]}\n", {"數量": 2, "ok": [True, 1.5]}),
    ("from shell import db\ndef t(): return db.run('SELECT 1 AS n')\n", {"rows": [{"n": 1}]}),
    ("import datetime\ndef t(): return datetime.date(2026, 12, 20)\n", "2026-12-20"),
    ("def t(): return float('nan')\n", "nan"),
    ("def t(): return {1, }\n", "{1}"),
    ("def t(): return b'x'\n", "b'x'"),
    ("def t(): return '\\ud800好'\n", "?好"),
    ("def t(): return ['\\ud800']\n", "['\\ud800']"),
    (NESTED + "def t(): return x\n", "[" * 401 + "]" * 401),
], ids=["nothing", "an object", "rows", "a date", "nan", "a set", "bytes", "half a character", "half in a list", "deep"])
def test_a_result_that_is_not_text(project, text, result):
    project.write(t=text)
    assert project.use("t") == {"ok": True, "tool_name": "t", "title": "t", "result": result}


def test_a_long_result_is_cut_at_30000_characters(project):
    project.write(t="def t(n: int, many: bool = False): return ['好'] * n if many else '好' * n\n")
    assert project.use("t", {"n": 30_000})["result"] == "好" * 30_000
    for many in (False, True):
        result = project.use("t", {"n": 30_001, "many": many})["result"]
        assert len(result) == 30_000
        assert result.endswith("太長，後面沒有顯示）")


# --- a tool that fails
@pytest.mark.parametrize("text, line, word", [
    ("def t():\n    a = 1\n    return a / 0\n", 3, "ZeroDivisionError"),
    ("import no_such_package\ndef t(): pass\n", 1, "no_such_package"),
    ("from shell import db\ndef t():\n    db.run('SELECT * FROM no_table')\n", 3, "沒有資料表 no_table"),
    ("import sys\ndef t():\n    sys.exit()\n", 3, "sys.exit()"),
    ("\nimport os\ndef t():\n    os._exit(0)\n", 3, "突然結束"),
    ("class E(Exception):\n    def __str__(self): raise E\ndef t():\n    raise E\n", 4, "E"),
    ("def t():\n    raise ValueError('\\ud800')\n", 2, "ValueError"),
    ("def t():\n    return t()\n", 2, "RecursionError"),
], ids=["an error", "an import", "the database", "sys.exit", "os._exit", "no text", "half a character", "recursion"])
def test_a_tool_that_fails_gives_the_file_and_the_line(project, text, line, word):
    project.write(t=text)
    answer = project.use("t")
    assert (answer["ok"], answer["error"], answer["tool_name"]) == (False, "tool_failed", "t")
    assert (answer["file"], answer["line"]) == ("tools/t.py", line)
    assert word in answer["message"] and "不要自己再試" in answer["message"]
    assert project.use("order_snack", SNACK)["ok"]


def test_the_line_of_an_error_in_shared_code_is_in_the_shared_file(project):
    project.write(_shared="def half(n):\n    return 1 / n\n",
                  t="from tools._shared import half\ndef t(n: int): return half(n)\n")
    assert project.use("t", {"n": 2})["result"] == 0.5
    answer = project.use("t", {"n": 0})
    assert (answer["file"], answer["line"]) == ("tools/_shared.py", 2)


def test_a_typing_error_in_shared_code_gives_the_shared_file(project):
    project.write(_shared="A = 1\nB = (\n", t="\n\nfrom tools._shared import A\ndef t(): return A\n")
    answer = project.use("t")
    assert (answer["error"], answer["file"], answer["line"]) == ("tool_failed", "tools/_shared.py", 2)


def test_shared_code_with_a_wrong_coding_line_gives_a_line_that_exists(project):
    project.write(_shared="# -*- coding: no-such -*-\n", t="from tools import _shared\ndef t(): pass\n")
    answer = project.use("t")
    assert (answer["file"], answer["line"]) == ("tools/_shared.py", 1)


def test_the_run_reads_the_file_as_utf8_like_the_list(project):
    project.write(t="# -*- coding: cp950 -*-\ndef t(): return '雞蛋糕'\n")
    assert project.call("list_my_tools", {})["tools"][-1]["usable"]
    assert project.use("t")["result"] == "雞蛋糕"


# --- a tool that does not end
def wait_until(true, seconds=20):
    end = time.monotonic() + seconds
    while not true():
        assert time.monotonic() < end, "too late"
        time.sleep(0.05)


# t starts child, child starts grandchild and ends at once. The grandchild adds to beat.txt until it is killed or finds the file stop.
FAMILY = '''\
import subprocess, sys
BEAT = "import os, time\\nwhile not os.path.exists('stop'):\\n    open('beat.txt', 'a').write('x'); time.sleep(0.05)"
CHILD = f"import subprocess, sys; subprocess.Popen([sys.executable, '-c', {BEAT!r}])"

def t(loop: bool):
    subprocess.run([sys.executable, "-c", CHILD])
    while loop: pass
    return "done"
'''


def test_the_time_limit_is_30_seconds():
    assert my_tools.RUN_SECONDS == 30


def test_a_tool_that_does_not_end_is_stopped_with_all_its_processes(project, monkeypatch):
    monkeypatch.setattr(my_tools, "RUN_SECONDS", 4)
    project.write(t=FAMILY)
    start = time.monotonic()
    answer = project.use("t", {"loop": True})
    assert time.monotonic() - start < 10
    assert (answer["ok"], answer["error"], answer["tool_name"]) == (False, "timed_out", "t")
    assert "可能已經做了一部分" in answer["message"]
    beat = project.root / "beat.txt"
    assert beat.stat().st_size > 0   # the grandchild did run
    time.sleep(0.5)
    size = beat.stat().st_size
    time.sleep(1)
    assert beat.stat().st_size == size
    assert project.use("order_snack", SNACK)["ok"]


def test_a_tool_that_ends_gives_its_answer_while_a_program_that_it_opened_still_runs(project):
    project.write(t=FAMILY)
    try:
        assert project.use("t", {"loop": False})["result"] == "done"
        beat = project.root / "beat.txt"
        wait_until(beat.exists)
        size = beat.stat().st_size
        wait_until(lambda: beat.stat().st_size > size)
    finally:
        (project.root / "stop").touch()


def test_the_tool_port_answers_while_a_tool_runs(project, monkeypatch):
    monkeypatch.setattr(my_tools, "RUN_SECONDS", 6)
    project.write(t="def t():\n    open('started', 'w').close()\n    while True: pass\n")
    with ThreadPoolExecutor(1) as pool:
        running = pool.submit(project.use, "t")
        wait_until((project.root / "started").exists)
        assert project.call("list_my_tools", {})["ok"]
        assert project.check("order_snack", SNACK)["ok"]
        assert project.use("order_snack", SNACK)["ok"]
        assert not running.done()
        assert running.result()["error"] == "timed_out"


# --- the secrets of .env
def test_a_tool_does_not_get_the_values_of_env(project, monkeypatch):
    (project.root / ".env").write_text('MITAC_EMAIL="fake@example.com"\nmy_fake_key=fake-1\n', encoding="utf-8")
    monkeypatch.setenv("MITAC_EMAIL", "fake@example.com")
    monkeypatch.setenv("my_fake_key", "fake-1")
    monkeypatch.setenv("MITAC_SPACE_ID", "fake-space")   # VCStage read it at the start, and .env changed after that
    monkeypatch.setenv("OTHER_SETTING", "stays")
    project.write(t="import os\ndef t(): return dict(os.environ)\n")
    found = project.use("t")["result"]
    assert found["OTHER_SETTING"] == "stays"
    assert "fake" not in json.dumps({name: value for name, value in found.items() if name != "PYTEST_CURRENT_TEST"})


def test_a_tool_does_not_get_the_classroom_key_that_is_no_longer_in_env(project, monkeypatch):
    monkeypatch.setenv("VCR_API_KEY", "fake-classroom-key")   # VCStage read it at the start
    project.write(t="import os\ndef t(): return os.getenv('VCR_API_KEY')\n")
    (project.root / ".env").write_text("MITAC_EMAIL=fake@example.com\n", encoding="utf-8")
    assert project.use("t")["result"] is None
    (project.root / ".env").unlink()
    assert project.use("t")["result"] is None


def test_an_env_file_that_is_not_utf8_does_not_stop_the_tool(project, monkeypatch):
    (project.root / ".env").write_bytes("# 金鑰\nmy_fake_key=fake-1\n".encode("big5"))
    monkeypatch.setenv("my_fake_key", "fake-1")
    project.write(t="import os\ndef t(): return os.getenv('my_fake_key')\n")
    assert project.use("t")["result"] is None


def test_a_project_with_no_env_file_works(project):
    assert not (project.root / ".env").exists()
    assert project.use("order_snack", SNACK)["result"] == "已登記：小明，雞蛋糕"
    assert project.rows() == [SNACK]
