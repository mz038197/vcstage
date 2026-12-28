"""The real program of PEAS (shell/peas/program.py) with the real packages of shell/peas/packages.txt (docs/adr/0014).

All other tests put a stand-in in the place of the program or of its packages. This file shows that the stand-ins speak as the
real ones do. The tests go through the HTTP entries of VCStage. The router and vans-mcp are fake ones on a local port, and the
tool port is the real one. The packages come from the network one time for this file: it needs GitHub and PyPI, and no key.
"""

import os
import subprocess
import threading
import time
import warnings

import pytest
from clients import this_computer
from fake_router import KEY, router  # noqa: F401 (a fixture)
from fake_router_oauth import LINKED_KEY
from fake_vans_mcp import PNG, FakeVansMcp
from peas_project import NEVER, peas, stage, until  # noqa: F401 (fixtures)
from test_agent_source import Classroom, words
from test_chat_images import image
from test_peas_my_tools import SNACK

from shell import peas_agreement, peas_client, peas_install, peas_tools, server
from shell.peas_install import python as ready_python   # the fixture peas puts another one in its place

pytestmark = pytest.mark.xdist_group("the installed packages of PEAS")   # they are installed one time for this file

PROGRAM = peas_client.PROGRAM   # the real one, as above
INSTALL_SECONDS = 10 * 60   # for all the tries together: the workflow Tests gives a group 20 minutes
INSTALL_TRIES = 3   # GitHub or PyPI can fail for a moment
REST_SECONDS = 15   # before the next try
NAP = 40   # seconds that a command of the agent would take


@pytest.fixture(scope="module")
def installed(tmp_path_factory):
    """A project folder where VCStage installed PEAS: a new environment, and an empty cache, so no older download helps."""
    root = tmp_path_factory.mktemp("real") / "我的 專案"
    root.mkdir()
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("UV_CACHE_DIR", str(tmp_path_factory.mktemp("uv")))
        for name, value in {"ROOT": root, "ENV_FILE": root / ".env", "AGENTS_FILE": root / "agents.json", "MOCK": False}.items():
            patch.setattr(server, name, value)
        for name in ("client", "chat_session", "chat_session_app", "peas"):
            patch.setattr(server.STATE, name, None)
        patch.setattr(server.STATE, "peas_packages", peas_install.PeasInstall())
        student = Classroom(root)
        end = time.monotonic() + INSTALL_SECONDS
        for left in reversed(range(INSTALL_TRIES)):
            now, log = install(student, end)
            if now["state"] != "failed" or not left:
                break
            warnings.warn(f"PEAS was not installed, {left} more tries: {now['text']}\n{log}")
            time.sleep(REST_SECONDS)
        assert now == {"state": "ready", "text": None} and student.source() == "peas", log
    return root


def install(student, end):
    """One try, as a student does it: (what the screen says at its end, the log of uv)."""
    assert student.choose("peas").json() == {"ok": True, "installing": True}
    while (now := student.status()["source"]["install"])["state"] == "running":
        assert time.monotonic() < end, now
        time.sleep(0.2)
    return now, (student.root / ".vcstage" / "peas" / "install.log").read_text(encoding="utf-8", errors="replace")


@pytest.fixture
def real(peas, installed, monkeypatch):  # noqa: F811
    """The project of the other tests, with the real program."""
    monkeypatch.setattr(peas_install, "python", lambda _root: ready_python(installed))
    monkeypatch.setattr(peas_client, "PROGRAM", PROGRAM)
    return peas


@pytest.fixture
def tools(real):
    (real.root / "tools").mkdir()
    (real.root / "tools" / "order_snack.py").write_text(SNACK, encoding="utf-8")
    server.start_tool_port()
    yield real
    server.STATE.tool_port.stop()


def processes(installed):
    """The numbers of all the processes of the environment. On Windows its python.exe also starts the real Python."""
    return processes_with(ready_python(installed)[0].parent.parent.name)   # env-<x>: no other command line has it


def processes_with(word):
    command = (["powershell", "-NoProfile", "-Command",
                "Get-CimInstance Win32_Process | ForEach-Object { \"$($_.ProcessId) $($_.CommandLine)\" }"]
               if os.name == "nt" else ["ps", "-eo", "pid,args"])
    said = subprocess.run(command, capture_output=True, check=True).stdout.decode("utf-8", "replace")
    return [int(line.split()[0]) for line in said.splitlines() if word in line]


def results(body):
    """What the tools gave to the model."""
    return [one["output"] for one in body["input"] if one.get("type") == "function_call_output"]


def texts(body):
    """(role, text) of what the model got. The first one says who the agent is."""
    return [(one["role"], one["content"] if isinstance(one["content"], str) else "".join(part["text"] for part in one["content"]))
            for one in body["input"] if "role" in one]


def parts(messages):
    """(role, [each text and each image]) of what the model got."""
    return [(one["role"], [one["content"]] if isinstance(one["content"], str)
             else [part["image_url"] if part["type"] == "input_image" else part["text"] for part in one["content"]])
            for one in messages if "role" in one]


def test_an_answer_comes_in_parts_and_the_agent_remembers_it(real, router, stage):  # noqa: F811
    read = threading.Event()

    def model(_body):
        yield "開船"
        read.wait(NEVER)
        yield "了！"
    router.chat = model
    answer, events = stage.chat("出發")
    with answer:
        assert next(events) == {"delta": "開船"}   # the model did not say the rest yet
        read.set()
        assert list(events) == [{"delta": "了！"}, {"done": True}]
    [asked] = router.received
    assert (asked.path, asked.headers["authorization"]) == ("/v1/responses", f"Bearer {LINKED_KEY}")
    assert (asked.json["model"], asked.json["stream"]) == ("vcr-auto", True)
    assert "你是一位船長。" in texts(asked.json)[0][1] and "tools" not in asked.json
    assert KEY not in str(asked)

    assert words(real.say("然後呢")) == "開船了！"
    assert texts(router.received[-1].json)[1:] == [("user", "出發"), ("assistant", "開船了！"), ("user", "然後呢")]
    assert real.history("出發") == [("user", "出發"), ("agent", "開船了！"), ("user", "然後呢"), ("agent", "開船了！")]


def test_the_model_still_gets_the_image_of_an_earlier_message(real, router):  # noqa: F811
    router.chat = lambda _body: ["一隻貓"]
    picture = image()
    assert real.say("這是什麼？", images=[picture]) == [{"delta": "一隻貓"}, {"done": True}]
    assert real.say("牠是什麼顏色？") == [{"delta": "一隻貓"}, {"done": True}]
    first, second = (one.json["input"] for one in router.received)
    shown = ("user", ["這是什麼？", f"data:image/jpeg;base64,{picture['data']}"])
    assert parts(first)[1:] == [shown]   # after who the agent is
    assert parts(second)[1:] == [shown, ("assistant", ["一隻貓"]), ("user", ["牠是什麼顏色？"])]


def test_the_model_gets_the_images_of_a_page_without_a_chat_file(real, router):  # noqa: F811
    router.chat = lambda _body: ["第二張比較好"]
    pictures = [image(), image(PNG, "image/png")]
    page = this_computer().post("/api/agent/ask", json={"question": "哪張好？", "agent": "船長", "images": pictures})
    assert (page.status_code, page.json()) == (200, {"answer": "第二張比較好", "agent": "船長"})
    [asked] = router.received
    shown = [f"data:{one['mime_type']};base64,{one['data']}" for one in pictures]
    assert parts(asked.json["input"])[1:] == [("user", ["哪張好？", *shown])]
    assert real.chat_files() == []
    until(lambda: not [path for path in (real.root / ".vcstage").rglob("*") if path.suffix in (".jpg", ".png")])


def test_the_agent_uses_my_tool(tools, router):  # noqa: F811
    def model(body):
        if results(body):
            yield "登記好了"
        else:
            yield "我來登記"
            yield "use_my_tool", {"tool_name": "order_snack", "values": {"name": "布丁"}}
    router.chat = model
    events = tools.say("點心")
    assert events == [{"delta": "我來登記"}, {"activity": "tool", "tool": "use_my_tool", "text": "正在使用：登記點心"},
                      {"activity": "thinking"}, {"delta": "\n\n登記好了"}, {"done": True}]
    first, second = (one.json for one in router.received)
    assert {one["name"] for one in first["tools"]} == {"list_my_tools", "use_my_tool"}
    [result] = results(second)
    assert "登記了布丁" in result
    assert tools.history("點心") == [("user", "點心"), ("agent", "我來登記\n\n登記好了")]


def test_a_stop_closes_the_connection_of_the_model_and_the_chat_goes_on(real, router, stage):  # noqa: F811
    def model(body):
        yield "很久很久以前"
        if texts(body)[-1][1] == "說故事":
            yield None
    router.chat = model
    answer, events = stage.chat("說故事", reply_id="story")
    with answer:
        assert next(events) == {"delta": "很久很久以前"}
        assert this_computer().post("/api/chat/stop", json={"reply_id": "story"}).status_code == 200
        assert "很久" not in str(list(events))
    assert router.closed.wait(NEVER)
    assert real.say("再說一次")[-1] == {"done": True}
    [_who, first, (role, _text)] = texts(router.received[-1].json)
    assert first == ("user", "說故事") and role == "user"
    assert real.history("說故事") == [("user", "說故事"), ("user", "再說一次"), ("agent", "很久很久以前")]


def test_an_image_of_vans_mcp_goes_into_the_project(real, router, monkeypatch):  # noqa: F811
    vans = FakeVansMcp()
    monkeypatch.setattr(peas_tools, "VANS_MCP_URL", vans.url)
    (real.root / "agents" / "captain.peas.json").write_text('{"vans_mcp": ["generate_image"]}', encoding="utf-8")
    vans.answers["generate_image"] = vans.image()

    def model(body):
        yield results(body)[0] if results(body) else ("generate_image", {"prompt": "鯨魚", "save_to_device": True})
    router.chat = model
    try:
        events = real.say("畫圖")
    finally:
        vans.close()
    [image] = (real.root / "stage" / "images").iterdir()
    assert image.read_bytes() == PNG and f"stage/images/{image.name}" in words(events)
    assert vans.calls == [("generate_image", {"prompt": "鯨魚"})] and vans.keys == {f"Bearer {LINKED_KEY}"}
    assert [one["name"] for one in router.received[0].json["tools"]] == ["generate_image"]
    assert vans.origin not in results(router.received[-1].json)[0]


@pytest.mark.parametrize("way", ["chat", "page"])
def test_the_agent_reads_a_skill_and_then_answers(real, router, way):  # noqa: F811
    folder = real.root / ".peas" / "skills" / "check-order"
    folder.mkdir(parents=True)
    (folder / "SKILL.md").write_text("---\ndescription: 檢查訂單時\n---\n價錢在 prices.md。", encoding="utf-8")
    (folder / "prices.md").write_text("布丁 30 元", encoding="utf-8")
    (real.root / "notes.md").write_text("別人不能看", encoding="utf-8")
    path = ".peas/skills/check-order/"
    reads = [f"{path}SKILL.md", f"{path}prices.md", "notes.md"]

    def model(body):
        done = len(results(body))
        yield ("read_file", {"path": reads[done]}) if done < len(reads) else "布丁 30 元"
    router.chat = model
    if way == "chat":
        assert words(real.say("檢查訂單")) == "布丁 30 元"
    else:
        page = this_computer().post("/api/agent/ask", json={"question": "檢查訂單", "agent": "船長"})
        assert page.json() == {"answer": "布丁 30 元", "agent": "船長"}
    first, last = router.received[0].json, router.received[-1].json
    said = texts(first)[0][1]
    assert "檢查訂單時" in said and f"{path}SKILL.md" in said and "價錢在" not in said
    assert [one["name"] for one in first["tools"]] == ["read_file"]
    skill, prices, other = results(last)
    assert "價錢在 prices.md。" in skill and "布丁 30 元" in prices
    assert "只能讀 .peas/skills/" in other and "別人" not in other


def test_the_agent_finds_a_part_of_a_reference_file_and_then_answers(tools, router):  # noqa: F811
    folder = tools.root / ".peas" / "docs"
    folder.mkdir(parents=True)
    (folder / "班規.txt").write_text("遲到三次就要打掃教室。\n" + "這一行很長。" * 1500, encoding="utf-8")
    asks = [("search_reference_files", {"words": ["遲到"]}), ("read_reference_file", {"name": "班規.txt"})]

    def model(body):
        done = len(results(body))
        yield asks[done] if done < len(asks) else "班規.txt 說要打掃教室"
    router.chat = model
    events = tools.say("遲到會怎樣")
    assert words(events) == "班規.txt 說要打掃教室" and "notice" not in str(events)
    assert [one["text"] for one in events if one.get("activity") == "tool"] == ["正在使用：找參考資料", "正在使用：讀參考資料"]
    first, last = router.received[0].json, router.received[-1].json
    said = texts(first)[0][1]
    assert "班規.txt" in said and "打掃" not in said
    assert {one["name"] for one in first["tools"]} == {"list_my_tools", "use_my_tool", *(name for name, _args in asks)}
    found, read = results(last)
    assert "【班規.txt｜從第 1 字】\n遲到三次就要打掃教室。" in found
    assert 7800 < len(read) <= 8000 and "start=" in read[-40:]   # PEAS cuts nothing off


def test_a_page_gets_its_answer_during_a_chat(real, router, stage):  # noqa: F811
    answered = threading.Event()

    def model(body):
        if "你是一位廚師。" in texts(body)[0][1]:
            yield "吃魚"
        else:
            yield "我在"
            answered.wait(NEVER)
            yield "開船"
    router.chat = model
    answer, events = stage.chat("你好")
    with answer:
        assert next(events) == {"delta": "我在"}
        page = this_computer().post("/api/agent/ask", json={"question": "吃什麼", "agent": "廚師"})
        assert (page.status_code, page.json()) == (200, {"answer": "吃魚", "agent": "廚師"})
        answered.set()
        assert list(events) == [{"delta": "開船"}, {"done": True}]
    [_chat, question] = (texts(one.json) for one in router.received)
    assert "你好" not in str(question)
    assert real.sessions() == ["你好"] and len(real.chat_files()) == 1


def test_the_time_limit_of_a_command_stops_all_that_it_started(real, router, stage, installed, monkeypatch, tmp_path):  # noqa: F811
    """The shell only waits, or it ends at once: the program behind it holds the output, and it would hold the chat too.
    A program that a command left behind in time stays open, until VCStage closes."""
    monkeypatch.setattr(peas_agreement, "KEY_FILE", tmp_path / "home" / "agreement.key")
    (real.root / "agents" / "captain.peas.json").write_text('{"commands": true}', encoding="utf-8")
    peas_agreement.give(real.root, "captain")
    (real.root / "nap.py").write_text(f"import time\nprint('開始', flush=True)\ntime.sleep({NAP})\n", encoding="utf-8")
    (real.root / "leave.py").write_text("import subprocess, sys\nnothing = subprocess.DEVNULL\nsubprocess.Popen([sys.executable, "
                                        "'nap.py', 'nap-left'], stdout=nothing, stderr=nothing)\n", encoding="utf-8")
    python = f'"{ready_python(installed)[0]}"'
    behind = 'start "" /b {}' if os.name == "nt" else "{} &"
    commands = [{"command": "echo 1& exit 3" if os.name == "nt" else "echo 1; exit 3", "timeout": 30},
                {"command": f"{python} leave.py", "timeout": 30},
                {"command": f"{python} nap.py nap-waits && echo 2", "timeout": 2},
                {"command": behind.format(f"{python} nap.py nap-behind"), "timeout": 2}]
    times = []

    def model(body):
        times.append(time.monotonic())
        done = len(results(body))
        yield ("exec", commands[done]) if done < len(commands) else "好了"
    router.chat = model
    answer, events = stage.chat("執行")
    with answer:
        assert words(list(events)) == "好了"
    in_time, left, waits, behind_it = results(router.received[-1].json)
    assert in_time.split() == ["exit_code=3", "1"] and left.startswith("exit_code=0\n")
    for said in (waits, behind_it):
        assert said.startswith("Error: ") and "超過 2 秒" in said and "停掉" in said and said.endswith("開始")
    assert max(after - before for before, after in zip(times, times[1:])) < NAP / 2
    assert not processes_with("nap-waits") and not processes_with("nap-behind")
    assert processes_with("nap-left")
    stage.close()
    until(lambda: not processes_with("nap-left"), "a program stays")


def test_no_process_stays_when_vcstage_closes(real, router, stage, installed):  # noqa: F811
    def model(_body):
        yield "我在"
        yield None
    router.chat = model
    answer, events = stage.chat("你好")
    with answer:
        assert next(events) == {"delta": "我在"}
        assert processes(installed)
        stage.close()
        until(lambda: not processes(installed), "a program stays")
    assert router.closed.wait(NEVER)
