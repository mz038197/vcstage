"""The Skills of the PEAS agents (docs/adr/0019): folders in .peas/skills/ of the project. The tests go through the HTTP entries of
VCStage. fake_peas.py takes the place of the program, and the tests of the read limit use the real shell/peas/program.py with small
packages (peas_stubs/run_program.py)."""

import json
import shutil
from pathlib import Path
from types import SimpleNamespace

import pytest
from clients import this_computer
from fake_router import router  # noqa: F401 (a fixture)
from peas_project import peas  # noqa: F401 (a fixture)
from test_agent_source import words
from test_peas_computer import link
from test_reply_stream import chat, event, platform  # noqa: F401 (platform is a fixture)

from shell import peas_agreement, peas_client, server

ORDER = "檢查訂單：先看數量，再看價錢"   # a description
STEPS = "1. 看數量。只有全文才有這一句。"


def skill(project, name="check-order", description=ORDER, text=STEPS):
    """Put a Skill into the project, as the student does it."""
    folder = project.root / ".peas" / "skills" / name
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "SKILL.md").write_text(f"---\nname: other\ndescription: {description}\n---\n{text}\n", encoding="utf-8")
    return folder


def ask_page(name="船長", question="推薦"):
    """A 網頁提問."""
    answer = this_computer().post("/api/agent/ask", json={"question": question, "agent": name})
    assert answer.status_code == 200, answer.text
    return answer.json()["answer"]


def got(project, way="chat"):
    """The start that the program gets with the next message."""
    if way == "chat":
        assert project.say("你好")[-1] == {"done": True}
    else:
        ask_page()
    return project.starts()[-1]


# --- what the agent gets


@pytest.mark.parametrize("way", ["chat", "page"])
def test_the_agent_gets_the_name_the_description_and_the_path(peas, way):  # noqa: F811
    skill(peas)
    start = got(peas, way)
    for part in ("check-order", ORDER, ".peas/skills/check-order/SKILL.md", "read_file"):
        assert part in start["instructions"]
    assert STEPS not in start["instructions"]   # it reads the full text when it needs it
    assert "你是一位船長。" in start["instructions"]
    assert start["builtin_tools"] == ["read_file"]


@pytest.mark.parametrize("way", ["chat", "page"])
def test_two_agents_get_the_same_skills(peas, way):  # noqa: F811
    skill(peas)
    skill(peas, "be-a-manager", "扮演店長時")
    about = []
    for name in ("船長", "廚師"):
        peas.talk_to(name)
        if way == "page":
            ask_page(name)
        else:
            peas.say("你好")
        start = peas.starts()[-1]
        assert f"你的名字：{name}\n" in start["instructions"] and start["builtin_tools"] == ["read_file"]
        about.append(start["instructions"].partition(f"你是一位{name}。")[2])
    assert about[0] == about[1] and "扮演店長時" in about[0] and ORDER in about[0]


def test_each_change_counts_from_the_next_message(peas):  # noqa: F811
    folder = skill(peas)
    assert ORDER in got(peas)["instructions"]
    skill(peas, description="檢查退貨")
    said = got(peas)["instructions"]
    assert "檢查退貨" in said and ORDER not in said
    skill(peas, "new-one", "新加的")
    assert "新加的" in got(peas)["instructions"]
    shutil.rmtree(folder)
    said = got(peas)["instructions"]
    assert "check-order" not in said and "新加的" in said


def test_only_a_folder_directly_in_the_folder_is_a_skill(peas):  # noqa: F811
    """Vans did not decide this rule himself (VC-663), so it can change: peas_skills._names()."""
    skill(peas)
    skill(peas, "check-order/deeper", "更裡面的")
    skill(peas, "group/deeper", "分組裡的")
    skill(peas, ".", "沒有資料夾的")
    said = got(peas)["instructions"]
    assert ORDER in said
    for other in ("更裡面的", "分組裡的", "沒有資料夾的"):
        assert other not in said


@pytest.mark.parametrize("part", [   # the table of the cases is a comment on VC-663
    pytest.param("直到拿到的比上限少，再照著做", id="less than 200 lines"),
    pytest.param("拿到的行數和上限一樣時", id="exactly 200 lines"),
    pytest.param("用 offset 從下一行接著讀", id="201 to 400 lines"),
    pytest.param("接著讀，直到", id="more than 400 lines"),
    pytest.param("沒有寫 limit 時，一次最多給 200 行", id="the agent wrote a limit"),
    pytest.param("SKILL.md 和其他檔案都一樣", id="another file of the Skill"),
    pytest.param("下面是它的全文，不用再讀 SKILL.md。", id="always: true")])
def test_the_agent_knows_how_to_read_a_long_file_to_its_end(peas, part):  # noqa: F811
    """read_file of peas-agent-tools gives 200 lines and does not say that there are more."""
    skill(peas)
    (skill(peas, "rules") / "SKILL.md").write_text("---\ndescription: 規則\nalways: true\n---\n先問好。\n", encoding="utf-8")
    assert part in got(peas)["instructions"]


def test_the_notice_of_broken_ticks_is_true_with_a_skill(peas):  # noqa: F811
    skill(peas)
    (peas.root / "agents" / "captain.peas.json").write_text('{"files": "yes"}', encoding="utf-8")
    [notice] = [one["notice"] for one in peas.say("你好") if "notice" in one]
    assert peas.starts()[-1]["builtin_tools"] == ["read_file"]
    assert "agents/captain.peas.json" in notice and "勾選的工具" in notice and "沒有工具" not in notice


# --- without a Skill that works


def nothing(_project):
    pass


def empty(project):
    (project.root / ".peas" / "skills").mkdir(parents=True)


def a_file(project):
    (project.root / ".peas").mkdir()
    (project.root / ".peas" / "skills").write_text("x", encoding="utf-8")


def no_file(project):
    (skill(project) / "SKILL.md").unlink()


def a_folder_as_file(project):
    no_file(project)
    (project.root / ".peas" / "skills" / "check-order" / "SKILL.md").mkdir()


def text(content):
    def put(project):
        (skill(project) / "SKILL.md").write_bytes(content if isinstance(content, bytes) else content.encode())
    return put


def linked_out(project):
    write(project.root, "far/SKILL.md")
    (project.root / "far" / "SKILL.md").write_text(f"---\ndescription: {ORDER}\n---\n", encoding="utf-8")
    (project.root / ".peas" / "skills").mkdir(parents=True)
    link(project.root / ".peas" / "skills" / "check-order", project.root / "far")


def the_whole_folder_linked_out(project):
    skill(project)
    (project.root / ".peas" / "skills").rename(project.root / "far")
    link(project.root / ".peas" / "skills", project.root / "far")


# The reasons are in test_peas_skill_files.py
UNUSABLE = {
    "no SKILL.md": no_file, "SKILL.md is a folder": a_folder_as_file, "empty": text(""), "no front matter": text("# 步驟"),
    "front matter without an end": text(f"---\ndescription: {ORDER}\n"), "no description": text("---\nname: x\n---\n"),
    "empty description": text("---\ndescription:\n---\n"), "of another field": text("---\nmetadata:\n  description: x\n---\n"),
    "after the front matter": text("---\nname: x\n---\ndescription: x\n"), "not UTF-8": text(b"---\ndescription: \xa7\xda\n---\n"),
    "a private key": text("---\ndescription: x\n---\n-----BEGIN PRIVATE KEY-----\n"), "a link out": linked_out,
}


@pytest.mark.parametrize("way", ["chat", "page"])
@pytest.mark.parametrize("make", [nothing, empty, a_file, the_whole_folder_linked_out, *UNUSABLE.values()],
                         ids=["nothing", "empty folder", "a file", "the whole folder is a link out", *UNUSABLE])
def test_without_a_skill_that_works_the_agent_gets_what_it_got_before(peas, make, way):  # noqa: F811
    make(peas)
    start = got(peas, way)
    assert start["instructions"] == "你的名字：船長\n你的用途：開船\n\n你是一位船長。"
    assert start["builtin_tools"] == []


@pytest.mark.parametrize("make", UNUSABLE.values(), ids=UNUSABLE)
def test_a_skill_that_does_not_work_stops_neither_the_answer_nor_the_others(peas, make):  # noqa: F811
    make(peas)
    skill(peas, "a-good-one", "好的")
    skill(peas, "z-good-one", "也是好的")
    assert peas.say("你好") == [{"delta": "你說："}, {"delta": "你好"}, {"done": True}]   # no notice
    start = peas.starts()[-1]
    assert "a-good-one：好的" in start["instructions"] and "z-good-one：也是好的" in start["instructions"]
    assert "check-order" not in start["instructions"] and start["builtin_tools"] == ["read_file"]


def test_a_file_of_windows_works(peas):  # noqa: F811
    text(b"\xef\xbb\xbf---\r\nname: x\r\ndescription: " + ORDER.encode() + b"\r\n---\r\n")(peas)
    assert f"：{ORDER}（" in got(peas)["instructions"]


# --- which limit


FILES = ["read_file", "write_file", "edit_file", "list_dir"]


@pytest.mark.parametrize("ticks, agreed, tools, limit", [
    ({}, False, ["read_file"], "only_skills"),
    ({"files": True}, False, ["read_file"], "only_skills"),
    ({"files": True, "commands": True}, False, ["read_file"], "only_skills"),
    ({"commands": True}, True, ["read_file", "exec"], "only_skills"),
    ({"files": True}, True, FILES, "project"),
    ({"files": True, "commands": True}, True, [*FILES, "exec"], "project"),
    ({"files": "yes"}, True, ["read_file"], "only_skills"),   # a broken file: nobody knows what the student chose
])
def test_the_limit_goes_away_only_with_the_tick_and_the_agreement(peas, tmp_path, monkeypatch, ticks, agreed, tools, limit):  # noqa: F811
    monkeypatch.setattr(peas_agreement, "KEY_FILE", tmp_path / "home" / "agreement.key")
    skill(peas)
    (peas.root / "agents" / "captain.peas.json").write_text(json.dumps(ticks), encoding="utf-8")
    if agreed:
        peas_agreement.give(peas.root, "captain")
    start = got(peas)
    assert (start["builtin_tools"], start["file_limit"]) == (tools, limit)
    page = got(peas, "page")
    assert (page["builtin_tools"], page["file_limit"]) == (["read_file"], "only_skills")
    peas.say("你好", test=True)   # the test of step 4
    assert (peas.starts()[-1]["builtin_tools"], peas.starts()[-1]["file_limit"]) == (["read_file"], "only_skills")
    shutil.rmtree(peas.root / ".peas")
    without = got(peas)
    assert without["builtin_tools"] == (tools if limit == "project" else [tool for tool in tools if tool != "read_file"])
    assert without["file_limit"] == limit


# --- Agent Builder


def test_an_agent_of_agent_builder_gets_nothing_of_it(platform, tmp_path, monkeypatch):  # noqa: F811
    monkeypatch.setattr(server, "ROOT", tmp_path)
    monkeypatch.setattr(server, "AGENTS_FILE", tmp_path / "agents.json")
    platform.lines = event([{"text": "好"}])
    chat("你好", reply_id="before")
    skill(SimpleNamespace(root=tmp_path))
    chat("你好", reply_id="after")
    before, after = platform.bodies[-2:]
    assert before == after and "check-order" not in str(after)


# --- the read limit, with the real program


REPO = Path(__file__).resolve().parent.parent
OTHERS = ["write_file", "edit_file", "list_dir"]
MORE = {"write_file": {"content": "x"}, "edit_file": {"old_text": "a", "new_text": "b"}}
LIMITED = "只能讀 .peas/skills/"


@pytest.fixture(params=["chat", "page"])
def ask(request, peas, tmp_path, monkeypatch):  # noqa: F811
    """ask(tool, path): the reason why the agent cannot do it, or "可以". In the chat and for a 網頁提問."""
    monkeypatch.setattr(peas_client, "PROGRAM", REPO / "tests" / "peas_stubs" / "run_program.py")
    for name in ("HOME", "USERPROFILE"):
        monkeypatch.setenv(name, str(tmp_path / "home"))
    skill(peas)

    def ask(tool, path):
        question = json.dumps({"tool": tool, "args": {"path": str(path), **MORE.get(tool, {})}})
        return words(peas.say(question)) if request.param == "chat" else ask_page(question=question)
    ask.root = peas.root
    return ask


def write(root, path):
    file = root / path
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text("text", encoding="utf-8")
    return path


def test_the_agent_reads_the_files_of_a_skill_and_no_other_ones(ask):
    outside = ask.root.parent / "outside"
    write(outside, "a.txt")
    for good in (".peas/skills/check-order/SKILL.md", write(ask.root, ".peas/skills/check-order/more/prices.md"),
                 ask.root / ".peas/skills/check-order/SKILL.md", ".peas/skills/other/../check-order/SKILL.md"):
        assert ask("read_file", good) == "可以", good
    for bad in (write(ask.root, "notes.md"), write(ask.root, ".agents/skills/vcstage/SKILL.md"), write(ask.root, ".peas/a.md"),
                write(ask.root, ".peas/skills-2/a.md"), ".peas/skills/../../notes.md", ".peas/skills/check-order/../../a.md",
                "not-there.md"):
        reason = ask("read_file", bad)
        assert LIMITED in reason and "告訴學生" in reason, bad
    for bad in ("../outside/a.txt", ".peas/skills/../../../outside/a.txt", outside / "a.txt"):
        reason = ask("read_file", bad)
        assert LIMITED in reason and "這個專案裡的檔案" not in reason, bad   # it cannot use the other files of the project
    assert "沒有" in ask("read_file", ".peas/skills/check-order/not-there.md")


def test_a_file_with_secrets_stays_closed_in_a_skill_too(ask):
    for bad in (".env", write(ask.root, ".peas/skills/check-order/.env"), write(ask.root, ".peas/skills/check-order/a.key")):
        assert "密鑰" in ask("read_file", bad), bad
    assert ask("read_file", write(ask.root, ".peas/skills/check-order/env.md")) == "可以"


def test_a_link_out_of_the_folder_does_not_work(ask):
    write(ask.root, "stage/a.txt")
    write(ask.root.parent, "outside/a.txt")
    write(ask.root, ".peas/skills/check-order/more/a.txt")
    links = ask.root / ".peas" / "skills" / "check-order"
    link(links / "project", ask.root / "stage")
    link(links / "outside", ask.root.parent / "outside")
    link(links / "inside", links / "more")
    assert LIMITED in ask("read_file", ".peas/skills/check-order/project/a.txt")
    assert LIMITED in ask("read_file", ".peas/skills/check-order/outside/a.txt")
    assert ask("read_file", ".peas/skills/check-order/inside/a.txt") == "可以"


@pytest.mark.parametrize("tool", OTHERS)
def test_the_agent_only_reads(ask, peas, tool):  # noqa: F811
    for path in (".peas/skills/check-order/SKILL.md", ".peas/skills/check-order", ".peas/skills/new.md"):
        assert LIMITED in ask(tool, path)
    assert peas._notes("made.jsonl")[-1]["builtin_tools"] == ["read_file"]


def test_an_agreed_agent_uses_the_whole_project_in_the_chat_and_not_for_a_page(ask, peas, tmp_path, monkeypatch, request):  # noqa: F811
    monkeypatch.setattr(peas_agreement, "KEY_FILE", tmp_path / "home" / "agreement.key")
    (peas.root / "agents" / "captain.peas.json").write_text('{"files": true}', encoding="utf-8")
    peas_agreement.give(peas.root, "captain")
    is_chat = "[chat]" in request.node.name
    for tool in FILES:
        path = "stage" if tool == "list_dir" else write(ask.root, "stage/a.txt")
        said = ask(tool, path)
        assert said == "可以" if is_chat else LIMITED in said, tool
    assert "密鑰" in ask("read_file", ".env")
    assert ask("read_file", ".peas/skills/check-order/SKILL.md") == "可以"
