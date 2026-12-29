"""shell/peas/program.py: what it gives to peas-agent-core, and what it makes of the end of an answer (docs/adr/0014).
VCStage starts the real file, through its HTTP entries. Small modules take the place of the packages (peas_stubs/run_program.py)."""

import json
import subprocess
import sys
from pathlib import Path

import pytest
from fake_router import KEY, router  # noqa: F401 (a fixture)
from fake_router_oauth import LINKED_KEY
from fake_vans_mcp import PNG, FakeVansMcp
from peas_project import peas  # noqa: F401 (a fixture)
from test_agent_source import CAPTAIN, words
from test_chat_images import image
from test_peas_my_tools import SNACK

from shell import peas_client, peas_tools, server


@pytest.fixture
def program(peas, tmp_path, monkeypatch):  # noqa: F811
    monkeypatch.setattr(peas_client, "PROGRAM", Path(__file__).resolve().parent / "peas_stubs" / "run_program.py")
    monkeypatch.setenv("PEAS_AGENT_PROJECT_ROOT", str(tmp_path / "another project"))
    monkeypatch.setenv("OPENAI_API_KEY", KEY)
    return peas


def test_the_agent_gets_all_from_vcstage(program, router):
    assert program.say("你好") == [{"activity": "thinking"}, {"delta": "答案"}, {"done": True}]
    [made] = program._notes("made.jsonl")
    assert made["project_root"] == str(program.root)   # without it, peas-agent-core asks the environment
    assert made["config"]["llm"] == {"api_key": LINKED_KEY, "base_url": router.url, "model": "vcr-auto"}
    assert CAPTAIN.personality in made["host_context"]
    assert made["long_term_memory"] is False and made["config"]["dream"] == {"enabled": False}
    assert (made["builtin_tools"], made["max_tool_rounds"]) == ([], 10)
    vcstage = program.root / ".vcstage"
    assert vcstage in Path(made["session_file"]).parents and KEY not in str(made)


@pytest.mark.parametrize("wrong", [{}, {"file_limit": None}, {"file_limit": "none"}])
def test_a_start_that_does_not_say_the_file_limit_makes_no_agent(program, wrong):
    """It must not mean that there is no limit, so the program ends."""
    start = {"kind": "start", "id": "1", "chat_file": None, "workspace": str(program.root), "project": str(program.root),
             "instructions": "x", "message": "你好", "max_tool_rounds": 1, "model": {"url": program.router.url, "name": "x", "key": "x"},
             "mcp_servers": {}, "builtin_tools": ["read_file"], "images": [], "max_images": 1}

    def says(start):
        """The kinds of the messages of the program. Its stdin stays open until its last word: the end of stdin ends it too."""
        with subprocess.Popen([sys.executable, str(peas_client.PROGRAM)], stdin=subprocess.PIPE, stdout=subprocess.PIPE) as running:
            running.stdin.write(json.dumps(start).encode() + b"\n")
            running.stdin.flush()
            kinds = []
            for line in running.stdout:
                kinds.append(json.loads(line)["kind"])
                if kinds[-1] in ("end", "error"):
                    break
        return kinds
    assert says({**start, "file_limit": "only_skills"})[-1] == "end" and len(program._notes("made.jsonl")) == 1
    assert not {"text", "end"} & set(says({**start, **wrong}))
    assert len(program._notes("made.jsonl")) == 1


def test_the_agent_keeps_no_file_of_the_test_in_step_4(program):
    program.say("你好", test=True)
    program.say("你好")
    test, chat = program._notes("made.jsonl")
    assert (test["session_file"], test["save_session"], test["long_term_memory"]) == (None, False, False)
    assert chat["session_file"] and chat["save_session"] is True


def test_the_agent_gets_the_images_and_how_many_of_the_chat_count(program):
    program.say("看", images=[image(), image()])
    program.say("你好")
    first, second = program._notes("images.jsonl")
    assert len(first) == 2 and all(path.startswith(".vcstage/") for path in first) and second == []
    assert [made["max_images"] for made in program._notes("made.jsonl")] == [10, 10]


def test_a_stop_gets_to_the_agent(program):
    talk = program.begins("stop")
    program.got_made()
    talk.stop()
    talk.end()
    assert program.say("你好")[-1] == {"done": True}   # it waits until the stopped one ended
    assert program.history("stop") == [("user", "stop"), ("user", "你好"), ("agent", "答案")]


def test_an_answer_after_the_tenth_round_is_complete(program):
    """After round 10 the model may answer one more time. Only when it asks for a tool again, the agent stopped too early."""
    assert words(program.say("10")) == "答案"
    assert words(program.say("11")).startswith("答案\n\n（我已經用了 10 輪工具")


@pytest.mark.parametrize("message, said, kind", [
    ("401", "第 3 步", "auth"), ("code", "告訴老師", "agent"), ("connect", "連不到 router", "network"),
    ("cut", "連不到 router", "network"), ("wait", "等太久", "agent"), ("read", "等太久", "agent"), ("budget", "太長", "agent"),
    ("other", "沒有回答完", "agent"), ("file", "不會記得", "agent"),
])
def test_each_error_of_the_packages_gets_its_text(program, message, said, kind):
    error = program.error(message)
    assert said in error["error"] and error["code"] == kind
    assert "nobody may see" not in str(error)


def test_the_agent_gets_the_mcp_servers_and_says_which_one_is_missing(program, monkeypatch):
    class Port:
        number, code = 5, "a-code-of-a-test"
    monkeypatch.setattr(server.STATE, "tool_port", Port)
    (program.root / "tools").mkdir()
    (program.root / "tools" / "order_snack.py").write_text(SNACK, encoding="utf-8")
    program.put("mcp_failed.json", '{"my-tools": "連不上（ConnectError）"}')
    events = program.say("1")
    [made] = program._notes("made.jsonl")
    given = made["mcp_servers"]["my-tools"]
    assert given["url"] == "http://127.0.0.1:5/mcp" and given["headers"]["X-VCStage-Code"] == Port.code
    assert given["tools"] == ["list_my_tools", "use_my_tool"]
    assert "連不上（ConnectError）" in events[0]["notice"] and words(events) == "答案"
    assert {"activity": "tool", "tool": "use_my_tool", "text": "正在使用：登記點心"} in events


def test_the_answers_of_vans_mcp_go_through_vcstage(program, monkeypatch):
    vans = FakeVansMcp()
    monkeypatch.setattr(peas_tools, "VANS_MCP_URL", vans.url)
    ticks = ["generate_image", "calendar_list_events", "web_fetch"]
    (program.root / "agents" / "captain.peas.json").write_text(f'{{"vans_mcp": {json.dumps(ticks)}}}', encoding="utf-8")
    try:
        program.put("answer.txt", vans.image())
        gone, *events = program.say("generate_image")
        [image] = (program.root / "stage" / "images").iterdir()
        assert "「web_fetch」" in gone["notice"]   # the server does not have it
        assert f"stage/images/{image.name}" in words(events) and image.read_bytes() == PNG
        url = f"{vans.origin}/connect/google/start?state=a"
        program.put("answer.txt", vans.refusal("not_connected", "Open connect_url", connect_url=url))
        assert url in [one.get("link") for one in program.say("calendar_list_events")]
        assert program._notes("used.jsonl") == [{"prompt": "鯨魚"}, {"prompt": "鯨魚", "save_to_device": True}]   # only generate_image loses it
    finally:
        vans.close()
    given = program._notes("made.jsonl")[-1]["mcp_servers"]["vans-mcp"]
    assert given == {"url": vans.url, "headers": {"Authorization": f"Bearer {LINKED_KEY}"},
                     "tools": ["web_fetch", "generate_image", "calendar_list_events"]}
