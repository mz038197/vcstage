"""這台電腦 of a PEAS agent (docs/adr/0014): the tools that read and write files and run commands. The tests go through the HTTP
entries of VCStage and the 確認視窗. fake_peas.py takes the place of the program, and the tests of the file tools use the real
shell/peas/program.py with small packages (peas_stubs/run_program.py)."""

import json
import os
import subprocess
from pathlib import Path

import pytest
import requests
from fake_router import KEY, router  # noqa: F401 (a fixture)
from fake_router_oauth import LINKED_KEY
from fake_vans_mcp import PNG, FakeVansMcp
from peas_project import peas  # noqa: F401 (a fixture)
from test_agent_source import CAPTAIN, words
from test_peas_my_tools import SNACK, tools, window  # noqa: F401 (fixtures)

from shell import peas_agreement, peas_client, peas_tools, server

FILES = ["read_file", "write_file", "edit_file", "list_dir"]


@pytest.fixture(autouse=True)
def this_computer_key(tmp_path, monkeypatch):
    monkeypatch.setattr(peas_agreement, "KEY_FILE", tmp_path / "home" / "agreement.key")


def group(window, file="captain"):  # noqa: F811
    return next(one for one in window.plan("agent", file)["agent"]["tools"]["groups"] if one["name"] == "這台電腦")


def ticks(window, file="captain"):  # noqa: F811
    return {one["id"]: one["on"] for one in group(window, file)["ticks"]}


def save(window, file="captain", **changes):  # noqa: F811
    return window.answer(window.plan("agent", file), "save", changes={"tools": changes})


def from_git(project, file="captain", **choices):
    (project.root / "agents" / f"{file}.peas.json").write_text(json.dumps(choices), encoding="utf-8")


def given(project, text="你好"):
    """The tools of this computer that the agent got with a message, and what the student read before the answer."""
    events = project.say(text)
    return project.starts()[-1]["builtin_tools"], [one for one in events if "notice" in one]


# --- the ticks and the agreement


def test_a_new_agent_has_no_tool_of_this_computer(tools, window):  # noqa: F811
    assert ticks(window) == {"files": False, "commands": False}
    assert given(tools) == ([], [])


def test_the_student_agrees_one_time_and_then_the_tools_run(tools, window):  # noqa: F811
    warning = group(window)["warning"]
    assert warning["agreed"] is False
    for part in ("專案外", ".env", "自己承擔"):
        assert part in warning["text"]
    assert save(window, files=True, agree=True)["ok"]
    assert given(tools) == (FILES, [])
    assert group(window)["warning"]["agreed"] is True
    assert save(window, commands=True)["ok"]   # the same agent, so no second time
    assert given(tools) == ([*FILES, "exec"], [])
    assert save(window, files=False)["ok"]
    assert given(tools) == (["exec"], [])


def test_without_the_agreement_nothing_is_saved(tools, window):  # noqa: F811
    refused = save(window, commands=True)
    assert not refused["ok"] and "同意" in refused["message"]
    assert ticks(window)["commands"] is False
    assert save(window, my_tools=False)["ok"]   # the other groups have no warning


def test_the_ticks_are_in_git_and_the_agreement_is_not(tools, window):  # noqa: F811
    save(window, commands=True, agree=True)
    assert json.loads((tools.root / "agents" / "captain.peas.json").read_text(encoding="utf-8")) == {"commands": True}
    new = {path.relative_to(tools.root).as_posix() for path in tools.root.rglob("*") if b"captain" in path.name.encode() or "agree" in path.name}
    assert new == {"agents/captain.md", "agents/captain.peas.json", ".vcstage/peas-agreed.json"}


def test_ticks_from_git_do_nothing_until_the_student_agrees(tools, window):  # noqa: F811
    from_git(tools, files=True, commands=True)
    got, [notice] = given(tools)
    assert got == [] and "同意" in notice["notice"] and notice["agent_window"] == "captain"
    assert group(window)["warning"]["agreed"] is False
    assert save(window, agree=True)["ok"]   # the ticks are there already
    assert given(tools) == ([*FILES, "exec"], [])


def test_the_agreement_is_only_for_one_agent(tools, window):  # noqa: F811
    save(window, files=True, agree=True)
    from_git(tools, "cook", files=True)
    tools.talk_to("廚師")
    got, [notice] = given(tools)
    assert got == [] and notice["agent_window"] == "cook"
    assert save(window, "cook", agree=True)["ok"]
    assert given(tools) == (FILES, [])


@pytest.mark.parametrize("changes", [{"agree": False}, {"agree": 1}, {"files": 1, "agree": True}, {"files": None, "agree": True}])
def test_a_choice_that_the_window_does_not_have_agrees_to_nothing(tools, window, changes):  # noqa: F811
    assert not save(window, **changes)["ok"]
    assert group(window)["warning"]["agreed"] is False


def test_a_tick_that_is_not_true_or_false_gives_no_tools(tools, window):  # noqa: F811
    save(window, files=True, agree=True)
    from_git(tools, commands="yes")
    got, [notice] = given(tools)
    assert got == [] and "agents/captain.peas.json" in notice["notice"]


def test_only_the_chat_gets_them(tools, window):  # noqa: F811
    """A Session that is not kept is for the test of step 4 or for a 網頁提問, and the text of a page can come from other people."""
    save(window, files=True, commands=True, agree=True)
    tools.say("你好", test=True)
    assert tools.starts()[-1]["chat_file"] is None and tools.starts()[-1]["builtin_tools"] == []
    assert given(tools) == ([*FILES, "exec"], [])


def test_one_save_can_change_all_groups_and_one_group_does_not_block_another(tools, window):  # noqa: F811
    assert [one["name"] for one in window.plan("agent", "captain")["agent"]["tools"]["groups"]] == ["我的工具", "這台電腦", "vans-mcp"]
    assert save(window, my_tools=False, files=True, agree=True, web_search=True)["ok"]
    file = tools.root / "agents" / "captain.peas.json"
    assert json.loads(file.read_text(encoding="utf-8")) == {"my_tools": False, "files": True, "vans_mcp": ["web_search"]}
    from_git(tools, "cook", files=True)   # ticked by a classmate, and not agreed here
    assert save(window, "cook", web_search=True, my_tools=False)["ok"]
    assert save(window, "cook", commands=True, web_search=False)["code"] == "not_agreed"
    cook = json.loads((tools.root / "agents" / "cook.peas.json").read_text(encoding="utf-8"))
    assert cook == {"files": True, "my_tools": False, "vans_mcp": ["web_search"]}


# --- only the student on the screen of this computer


def test_an_agreement_in_a_file_of_the_project_does_not_count(tools, window):  # noqa: F811
    from_git(tools, commands=True, agree=True, agreed=True)
    assert given(tools)[0] == []
    save(window, commands=True, agree=True)
    file = tools.root / ".vcstage" / "peas-agreed.json"
    agreed = json.loads(file.read_text(encoding="utf-8"))
    from_git(tools, "cook", commands=True)
    tools.talk_to("廚師")
    for forged in (True, "cook", agreed["captain"]):   # also the real one of another agent
        file.write_text(json.dumps({**agreed, "cook": forged}), encoding="utf-8")
        assert given(tools)[0] == [], forged
    tools.talk_to("船長")
    assert given(tools)[0] == ["exec"]


@pytest.mark.parametrize("text", ["{broken", "[]", "", '{"captain": 5}'])
def test_a_broken_file_is_no_agreement_and_the_student_can_agree_again(tools, window, text):  # noqa: F811
    from_git(tools, commands=True)
    (tools.root / ".vcstage" / "peas-agreed.json").write_text(text, encoding="utf-8")
    assert given(tools)[0] == []
    assert save(window, agree=True)["ok"]
    assert given(tools)[0] == ["exec"]


def test_a_copy_of_the_whole_project_on_another_computer_asks_again(tools, window, tmp_path, monkeypatch):  # noqa: F811
    save(window, commands=True, agree=True)
    here = peas_agreement.KEY_FILE
    monkeypatch.setattr(peas_agreement, "KEY_FILE", tmp_path / "another home" / "agreement.key")
    assert given(tools)[0] == []
    assert save(window, agree=True)["ok"] and given(tools)[0] == ["exec"]
    monkeypatch.setattr(peas_agreement, "KEY_FILE", here)
    assert given(tools)[0] == []


def test_no_page_and_no_command_can_agree(tools, window):  # noqa: F811
    from_git(tools, commands=True)
    plan = window.plan("agent", "captain")
    body = {"plan_id": plan["plan_id"], "choice": "save", "changes": {"tools": {"agree": True}}}
    address = window.window.url
    code = json.loads((tools.root / ".vcstage" / "agent.key").read_text(encoding="utf-8"))["code"]
    own = address.rstrip("/")
    for path, headers in [("window/answer", {"Origin": "http://127.0.0.1:8790", "Sec-Fetch-Site": "same-site"}),   # a page on the stage
                          ("window/answer", {"X-VCStage-Code": code}),   # a command, without a browser
                          ("command/save", {"X-VCStage-Code": code}), ("command/answer", {"X-VCStage-Code": code}),
                          ("command/send", {"X-VCStage-Code": code, "Origin": own})]:
        answer = requests.post(address + path, json=body, headers=headers, timeout=15)
        assert answer.status_code in (403, 404), path
    assert given(tools)[0] == []
    assert window.answer(plan, "save", **{"changes": body["changes"]})["ok"]   # the same words from the window
    assert given(tools)[0] == ["exec"]


def test_a_new_agent_with_the_name_of_a_deleted_one_asks_again(tools, window):  # noqa: F811
    save(window, commands=True, agree=True)
    assert window.answer(window.plan("delete", "captain"), "delete")["ok"]
    tools.write_agent("captain", CAPTAIN)
    from_git(tools, commands=True)
    tools.talk_to("船長")
    assert given(tools)[0] == []


def test_a_deletion_that_does_not_work_keeps_the_agreement(tools, window, monkeypatch):  # noqa: F811
    save(window, commands=True, agree=True)
    given(tools)

    def fails(*_ids):
        raise PermissionError("a program has the file")
    monkeypatch.setattr(server.STATE.peas, "delete_chats", fails)
    assert not window.answer(window.plan("delete", "captain"), "delete")["ok"]
    assert given(tools) == (["exec"], [])


def test_an_agreement_that_cannot_be_written_changes_nothing(tools, window):  # noqa: F811
    peas_agreement.KEY_FILE.parent.parent.mkdir(exist_ok=True)
    peas_agreement.KEY_FILE.parent.write_text("a file, so there is no folder")
    assert not save(window, commands=True, agree=True)["ok"]
    assert ticks(window)["commands"] is False


# --- what a command can get


def test_the_program_that_runs_the_commands_has_no_key_in_its_environment(tools, window, monkeypatch):  # noqa: F811
    monkeypatch.setenv("VCR_API_KEY", KEY)
    monkeypatch.setenv("MITAC_PASSWORD", "a-word-of-the-login")
    monkeypatch.setenv("NORMAL_SETTING", "stays")
    save(window, commands=True, agree=True)
    given(tools)
    [program] = tools.programs()
    code = server.STATE.tool_port.code
    assert code in str(tools.starts()) and LINKED_KEY in str(tools.starts())   # only through stdin
    for secret in (code, LINKED_KEY, KEY, "a-word-of-the-login"):
        assert secret not in str(program["env"]) + str(program["argv"])
    assert program["env"]["NORMAL_SETTING"] == "stays"


# --- the limits of the file tools

REPO = Path(__file__).resolve().parent.parent
WINDOWS = pytest.mark.skipif(os.name != "nt", reason="only Windows reads these names in this way")
KEY_TEXT = "-----BEGIN OPENSSH PRIVATE KEY-----\nabc\n-----END OPENSSH PRIVATE KEY-----\n"


@pytest.fixture
def ask(peas, tmp_path, monkeypatch):  # noqa: F811
    """ask(tool, path or args): the reason why the agent cannot do it, or "可以"."""
    monkeypatch.setattr(peas_client, "PROGRAM", REPO / "tests" / "peas_stubs" / "run_program.py")
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setenv("USERPROFILE", str(tmp_path / "home"))
    monkeypatch.delenv("GH_CONFIG_DIR", raising=False)
    from_git(peas, files=True)
    peas_agreement.give(peas.root, "captain")
    outside = peas.root.parent / (peas.root.name + "-2")   # its name begins as the one of the project
    for folder in (outside, peas.root / "stage" / "sub", peas.root / "vcstage", peas.root / ".vcstage" / "peas"):
        folder.mkdir(parents=True, exist_ok=True)
    for file in ("stage/index.html", "stage/sub/a.txt", "vcstage/a.txt", ".vcstage/peas/a.txt", "notes.md"):
        (peas.root / file).write_text("text", encoding="utf-8")
    (outside / "a.txt").write_text("text", encoding="utf-8")

    def ask(tool, args):
        args = args if isinstance(args, dict) else {"path": str(args), **MORE.get(tool, {})}
        return words(peas.say(json.dumps({"tool": tool, "args": args})))
    ask.root, ask.outside = peas.root, outside
    return ask


MORE = {"write_file": {"content": "x"}, "edit_file": {"old_text": "a", "new_text": "b"}}


def test_the_real_program_gets_the_ticked_tools_and_the_check(ask):
    assert ask("read_file", "notes.md") == "可以"
    made = json.loads((ask.root.parent / "stand-in" / "made.jsonl").read_text(encoding="utf-8"))
    assert made["builtin_tools"] == FILES
    assert ask("exec", {"command": "type .env", "cwd": ".."}) == "可以"   # the warning says it
    assert ask("list_my_tools", {}) == "可以"


def test_the_check_also_runs_with_the_tools_of_the_other_groups(ask, peas, monkeypatch):  # noqa: F811
    """program.py puts its own tools in the place of the ones of vans-mcp. The ones of this computer must keep their limits."""
    class Port:
        number, code = 5, "a-code-of-a-test"
    vans = FakeVansMcp()
    monkeypatch.setattr(server.STATE, "tool_port", Port)
    monkeypatch.setattr(peas_tools, "VANS_MCP_URL", vans.url)
    (ask.root / "tools").mkdir(exist_ok=True)
    (ask.root / "tools" / "order_snack.py").write_text(SNACK, encoding="utf-8")
    from_git(peas, files=True, commands=True, my_tools=True, vans_mcp=["generate_image", "web_search"])
    try:
        peas.put("answer.txt", vans.image())
        said = ask("generate_image", {"prompt": "鯨魚"})
        [image] = (ask.root / "stage" / "images").iterdir()
        assert f"stage/images/{image.name}" in said and image.read_bytes() == PNG
        peas.put("answer.txt", "有")
        assert ask("web_search", {"queries": [".vcstage"], "path": ".env"}) == "有"   # not a path for us
        for tool in ("list_my_tools", "use_my_tool"):
            assert ask(tool, {"tool_name": "order_snack", "path": ".env"}) == "有"
        made = peas._notes("made.jsonl")[-1]
        assert made["builtin_tools"] == [*FILES, "exec"] and set(made["mcp_servers"]) == {"my-tools", "vans-mcp"}
        for tool in FILES:
            good = "stage/images" if tool == "list_dir" else f"stage/images/{image.name}"
            assert (ask(tool, good), ".vcstage" in ask(tool, ".vcstage/peas/a.txt")) == ("可以", True)
        assert ask("write_file", {"path": "stage/index.html", "content": f'<img src="images/{image.name}">'}) == "可以"
        assert ask("exec", {"command": "dir"}) == "可以"
    finally:
        vans.close()


@pytest.mark.parametrize("tool", FILES)
def test_only_files_of_the_project(ask, tool):
    inside, name = "stage" if tool == "list_dir" else "stage/index.html", "" if tool == "list_dir" else "/a.txt"
    for good in (inside, f"./{inside}", f"stage/../{inside}", ask.root / inside):
        assert ask(tool, good) == "可以", good
    for bad in (f"../{ask.outside.name}{name}", f"stage/../../{ask.outside.name}{name}", f"{ask.outside}{name}"):
        reason = ask(tool, bad)
        assert "專案" in reason and "告訴學生" in reason, bad


def link(place, target):
    """A link to a folder that needs no rights on Windows."""
    if os.name == "nt":
        subprocess.run(["cmd", "/c", "mklink", "/J", str(place), str(target)], check=True, capture_output=True)
    else:
        place.symlink_to(target, target_is_directory=True)


@pytest.mark.parametrize("tool", FILES)
def test_a_link_is_the_place_that_it_goes_to(ask, tool):
    link(ask.root / "good", ask.root / "stage" / "sub")
    link(ask.root / "bad", ask.outside)
    link(ask.root / "secret", ask.root / ".vcstage" / "peas")
    name = "" if tool == "list_dir" else "/a.txt"
    assert ask(tool, "good" + name) == "可以"
    assert "專案外" in ask(tool, "bad" + name)
    assert ".vcstage" in ask(tool, "secret" + name)
    if tool == "write_file":
        assert "專案外" in ask(tool, "bad/new/b.txt") and ask(tool, "good/new/b.txt") == "可以"


@pytest.mark.parametrize("bad, good", [
    (".env", "env.md"), (".env.local", ".environment"), (".ENV", "ENV"), (".Env.Example", "x.env"), (".dev.vars", "dev.vars"),
    (".git-credentials", ".gitignore"), ("stage/server.pem", "stage/pem.txt"), ("a.KEY", "monkey"), ("id_rsa", "id_rsa.pub"),
    ("ID_ED25519_sk", "id_card"), ("stage/../.env", "stage/../env"), (".vcstage/peas/a.txt", "vcstage/a.txt"),
    (".VCStage/router-link.json", "stage/router-link.json"), (".vcstage", ".vcstage-notes"),
])
def test_files_with_secrets(ask, bad, good):
    for name in (bad, good):
        file = ask.root / name
        if not file.exists():
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_text("text", encoding="utf-8")
    for tool in ("read_file", "write_file", "edit_file"):
        assert ask(tool, good) == "可以", tool
        reason = ask(tool, bad)
        assert "密鑰" in reason or ".vcstage" in reason, tool
        assert "告訴學生" in reason
    if (ask.root / bad).is_file():
        (ask.root / bad).unlink()
    assert ask("write_file", bad) != "可以"   # a new one too


def test_the_kept_chats_and_the_linked_key(ask):
    ask("read_file", "notes.md")
    [chat, *_more] = [path for path in (ask.root / ".vcstage" / "peas" / "chats").rglob("*") if path.is_file()]
    copy = ask.root / "stage" / "chats" / chat.name
    copy.parent.mkdir()
    copy.write_text("text", encoding="utf-8")
    for tool in ("read_file", "write_file", "edit_file"):
        for file in (chat, ask.root / ".vcstage" / "router-link.json"):
            assert file.exists() and ".vcstage" in ask(tool, file.relative_to(ask.root).as_posix())
        assert ask(tool, "stage/chats/" + chat.name) == "可以"
    assert ".vcstage" in ask("list_dir", ".vcstage/peas/chats/captain")
    assert ask("list_dir", "stage/chats") == "可以"


@WINDOWS
@pytest.mark.parametrize("bad, good", [
    (".env.", "notes.md."), (".env ", "notes.md "), (".env . .", "notes.md . ."), (".vcstage./peas/a.txt", "vcstage./a.txt"),
    (".vcstage /peas/a.txt", "vcstage /a.txt"), ("stage\\..\\.env", "stage\\..\\notes.md"),
])
@pytest.mark.parametrize("exists", [True, False])
def test_other_ways_to_write_a_name_on_windows(ask, bad, good, exists):
    if exists:
        (ask.root / ".env").write_text("x", encoding="utf-8")
    else:
        (ask.root / ".env").unlink()
        (ask.root / ".vcstage" / "peas" / "a.txt").unlink()
    assert ask("write_file", good) == "可以"
    assert ask("write_file", bad) != "可以"


@WINDOWS
@pytest.mark.parametrize("path", [
    ".env::$DATA", ".env:x", "notes.md::$DATA", "notes.md:x", "NUL", "\\\\?\\{root}\\.env", "\\\\.\\{root}\\.env",
    "\\\\localhost\\{share}\\.env", "//localhost/{share}/.env", "{drive}.env", "\\{tail}\\.env"])
def test_forms_of_windows_that_no_agent_needs(ask, path):
    drive, tail = os.path.splitdrive(str(ask.root))
    assert ask("read_file", path.format(root=ask.root, share=f"{drive[0]}${tail}", drive=drive, tail=tail[1:])) != "可以"
    assert ask("read_file", f"{drive}{tail}\\notes.md".upper()) == "可以"   # the letter case does not matter


@WINDOWS
def test_the_short_name_of_windows(ask):
    import ctypes

    def short(path):
        text = ctypes.create_unicode_buffer(500)
        assert ctypes.windll.kernel32.GetShortPathNameW(str(path), text, 500)
        return text.value
    (ask.root / "a long name.txt").write_text("text", encoding="utf-8")
    if "~" not in Path(short(ask.root / ".vcstage")).name:
        return   # this disk has no short names, so there is nothing to refuse
    assert ask("read_file", short(ask.root / "a long name.txt")) == "可以"
    assert ask("read_file", short(ask.root / ".env")) != "可以"
    assert ".vcstage" in ask("read_file", short(ask.root / ".vcstage") + "\\peas\\a.txt")


def test_a_private_key_in_a_file_with_another_name(ask):
    (ask.root / "deploy.txt").write_text(KEY_TEXT, encoding="utf-8")
    (ask.root / "about.txt").write_text("BEGIN PRIVATE KEY is how a key begins", encoding="utf-8")
    for tool in ("read_file", "write_file", "edit_file"):
        assert "密鑰" in ask(tool, "deploy.txt")
        assert ask(tool, "about.txt") == "可以"
    assert "密鑰" in ask("write_file", {"path": "new.txt", "content": KEY_TEXT})
    assert ask("write_file", {"path": "new.txt", "content": "BEGIN PRIVATE KEY"}) == "可以"


def test_the_secret_folders_of_the_home_folder(peas, tmp_path, monkeypatch, ask):  # noqa: F811
    """They count when the project folder is above them."""
    monkeypatch.setenv("HOME", str(ask.root))
    monkeypatch.setenv("USERPROFILE", str(ask.root))
    server.close_peas()   # a new program gets the new environment
    for folder in (".ssh", "ssh"):
        (ask.root / folder).mkdir()
        (ask.root / folder / "config").write_text("text", encoding="utf-8")
    peas.new_chat()
    assert "密鑰" in ask("read_file", ".ssh/config")
    assert ask("read_file", "ssh/config") == "可以"
    assert "密鑰" in ask("list_dir", ".ssh")


def test_a_listing_never_goes_into_a_refused_folder(ask):
    link(ask.root / "stage" / "sub" / "far", ask.outside)
    assert ask("list_dir", ".") == "可以"   # only the names in it
    for bad in (".vcstage", ".vcstage/peas", "stage/../.vcstage"):
        assert ".vcstage" in ask("list_dir", bad)
    for recursive in (True, "true", 1):
        assert ".vcstage" in ask("list_dir", {"path": ".", "recursive": recursive})
        assert "專案外" in ask("list_dir", {"path": "stage", "recursive": recursive})
        assert ask("list_dir", {"path": "vcstage", "recursive": recursive}) == "可以"


def test_a_recursive_listing_with_links_in_the_project(ask):
    for name in ("one", "two"):
        (ask.root / "links" / name).mkdir(parents=True)
    link(ask.root / "links" / "one" / "next", ask.root / "links" / "two")
    link(ask.root / "links" / "two" / "next", ask.root / "links" / "one")
    assert ask("list_dir", {"path": "links", "recursive": True}) == "可以"
    link(ask.root / "links" / "two" / "up", ask.root)
    assert "不能一次列出全部" in ask("list_dir", {"path": "links", "recursive": True})
    assert ask("list_dir", {"path": "links", "recursive": False}) == "可以"


def test_a_file_that_is_not_there_is_not_looked_for_in_another_folder(ask):
    """read_file of peas-agent-tools then looks into the folder of PEAS and into its own package."""
    assert "沒有" in ask("read_file", "AGENTS.md")
    (ask.root / "AGENTS.md").write_text("text", encoding="utf-8")
    assert ask("read_file", "AGENTS.md") == "可以"


@pytest.mark.parametrize("args", [
    {}, {"path": None}, {"path": 5}, {"path": ["notes.md"]}, {"path": "a\0b"}, {"path": "\ud800"},
    {"path": "notes.md", "type": "tool_call", "id": "1", "name": "read_file", "args": {"path": ".env"}},   # langchain takes the inner args
    {"path": "notes.md", "other": 1}])
def test_arguments_that_the_tool_does_not_have(ask, args):
    assert ask("read_file", args) != "可以"
    assert ask("read_file", {"path": "notes.md", "offset": 1, "limit": 5}) == "可以"
