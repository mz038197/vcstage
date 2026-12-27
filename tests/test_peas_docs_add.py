"""加檔案, 換掉 and 刪除 of the 參考資料 (docs/adr/0020), through the port of the 確認視窗. The questions before them are in
peas_agents_page.js, and who can use the port is in test_agent_window.py."""

import socket
from urllib.parse import urlsplit

import pytest
import requests
from clients import this_computer
from fake_router import router  # noqa: F401 (a fixture)
from peas_project import peas  # noqa: F401 (a fixture)
from reference_files import docx, p, pdf
from test_mock_agents import start  # noqa: F401 (a fixture)
from test_peas_computer import link
from test_peas_docs import RULES, put, search
from test_peas_my_tools import tools, window  # noqa: F401 (fixtures)
from window_project import folder  # noqa: F401 (a fixture)

from shell import agent_files, peas_docs, server

NEW = "遲到要唱歌。"


def add(window, name="班規.txt", content=RULES, **more):  # noqa: F811
    origin = window.window.url.rstrip("/")
    answer = requests.post(origin + "/window/docs/add", params={"name": name, **more}, timeout=90,
                           data=content if isinstance(content, bytes) else content.encode(),
                           headers={"Origin": origin, "Sec-Fetch-Site": "same-origin"})
    assert answer.status_code == 200, answer.text
    return answer.json()


def delete(window, name="班規.txt"):  # noqa: F811
    return window.ask_window("window/docs/delete", name=name)


def there(project):
    """What is in the folder: the names and the contents."""
    place = project.root / ".peas" / "docs"
    return {file.name: file.read_bytes() for file in place.iterdir()} if place.exists() else {}


def nothing_half_done(project):
    return not list((project.root / ".vcstage").glob("new-*"))


def outside_vcstage(project):
    return {path for path in project.root.rglob("*") if ".vcstage" not in path.parts}


# --- 加檔案


@pytest.mark.parametrize("name, content", [("班規.txt", RULES.encode()), ("手冊.PDF", pdf("封面", "上課遲到三次")),
                                           ("社團.docx", docx(p("上課遲到三次")))], ids=["txt", "pdf", "docx"])
def test_the_next_message_can_use_a_new_file(tools, window, name, content):  # noqa: F811
    answer = add(window, name, content)
    assert (answer["ok"], answer["message"]) == (True, f"加好了「{name}」。")
    assert answer["docs"] == window.plan("agent", "cook")["agent"]["docs"] and answer["docs"]["files"] == [{"name": name, "reason": None}]
    assert there(tools) == {name: content} and nothing_half_done(tools)
    assert "上課遲到三次" in search(tools, "遲到")


@pytest.mark.parametrize("name, content, reason", [
    ("掃描.pdf", pdf("", ""), peas_docs.SCAN),
    ("分數.xlsx", b"x", peas_docs.KIND),
    ("舊的.txt", "班規".encode("big5"), peas_docs.NOT_UTF8),
    ("鑰匙.txt", b"-----BEGIN PRIVATE KEY-----", peas_docs.SECRET),
    ("空的.txt", b"", peas_docs.NO_TEXT),
    ("長.txt", b"a" * 300_001, peas_docs.TOO_LONG)], ids=["scan", "kind", "big5", "secret", "empty", "long"])
def test_a_file_that_nobody_can_use_does_not_get_into_the_folder(tools, window, name, content, reason):  # noqa: F811
    answer = add(window, name, content)
    assert (answer["ok"], answer["code"], answer["message"]) == (False, "not_usable", f"「{name}」不能用：{reason}。")
    assert there(tools) == {} and nothing_half_done(tools)


def test_a_file_can_have_the_largest_size_and_not_one_byte_more(tools, window, monkeypatch):  # noqa: F811
    monkeypatch.setattr(peas_docs, "MOST_BYTES", 1000)
    assert add(window, "剛好.txt", b"a" * 1000)["ok"]
    answer = add(window, "太大.txt", b"a" * 1001)
    assert (answer["code"], answer["message"]) == ("too_large", "「太大.txt」不能用：檔案太大，一份最多 10 MB。")
    assert list(there(tools)) == ["剛好.txt"]


def test_vcstage_stops_to_receive_a_file_that_is_too_large(tools, window, monkeypatch):  # noqa: F811
    """The answer comes although most of the file did not arrive."""
    monkeypatch.setattr(peas_docs, "MOST_BYTES", 1000)
    place = urlsplit(window.window.url)
    with socket.create_connection((place.hostname, place.port), timeout=15) as line:
        line.sendall((f"POST /window/docs/add?name=a.txt HTTP/1.1\r\nHost: {place.netloc}\r\nOrigin: http://{place.netloc}\r\n"
                      "Sec-Fetch-Site: same-origin\r\nContent-Length: 1000000000\r\n\r\n").encode() + b"a" * 1001)
        said = b""
        while b"too_large" not in said:
            piece = line.recv(4096)
            assert piece, said
            said += piece
    assert there(tools) == {}


def test_there_is_no_21st_file(tools, window):  # noqa: F811
    for number in range(20):
        put(tools, f"{number:02}.txt")
    put(tools, "壞的.txt", b"\xff")   # it does not count
    answer = add(window, "a.txt")
    assert answer["code"] == "not_usable" and "已經有 20 份，請先刪掉一份" in answer["message"]
    assert len(there(tools)) == 21
    assert add(window, "00.txt", NEW, replace="true")["ok"]   # there are still 20
    assert delete(window, "01.txt")["ok"] and add(window, "a.txt")["ok"]


BAD_NAMES = ["../a.txt", "..\\a.txt", "sub/a.txt", "C:a.txt", "C:\\a.txt", "", ".txt", ".a.txt", "con.txt", "NUL .txt", "com1.a.txt",
             "a.txt.", "a.txt ", "a?.txt", "a\n.txt"]


@pytest.mark.parametrize("name", BAD_NAMES)
def test_a_name_that_is_a_path_or_that_windows_cannot_use_is_refused(tools, window, name):  # noqa: F811
    before = outside_vcstage(tools)
    assert add(window, name)["code"] == "bad_name"
    assert outside_vcstage(tools) == before and not (tools.root.parent / "a.txt").exists()


def test_a_name_that_is_too_long_says_so(tools, window):  # noqa: F811
    answer = add(window, "字" * 66 + ".txt")
    assert (answer["code"], answer["message"]) == ("bad_name", "這個檔案名字太長。請改短一點再加。") and there(tools) == {}


@pytest.mark.parametrize("name", ["a..b.txt", "第 1 課（上）.txt", "console.txt", "com10.txt", "a" * 196 + ".txt"])
def test_a_similar_name_works(tools, window, name):  # noqa: F811
    assert add(window, name)["ok"] and list(there(tools)) == [name]


# --- a file with the same name


@pytest.mark.parametrize("old, name", [("班規.txt", "班規.txt"), ("活動中⼼.txt", "活動中心.txt")], ids=["same", "another form"])
def test_the_same_name_needs_a_yes(tools, window, old, name):  # noqa: F811
    put(tools, old)
    answer = add(window, name, NEW)
    assert (answer["code"], answer["message"]) == ("same_name", f"已經有「{old}」。要換掉嗎？")
    assert there(tools) == {old: RULES.encode()}
    answer = add(window, name, NEW, replace="true")
    assert answer["ok"] and answer["message"] == f"換掉了「{old}」。"
    assert there(tools) == {old: NEW.encode()}
    assert "唱歌" in search(tools, "遲到")


def test_the_letter_case_counts_only_where_the_computer_counts_it(tools, window):  # noqa: F811
    old = put(tools, "Rules.txt")
    if old.with_name("rules.TXT").exists():   # Windows
        assert add(window, "rules.TXT", NEW)["code"] == "same_name" and there(tools) == {"Rules.txt": RULES.encode()}
        assert add(window, "rules.TXT", NEW, replace="true")["ok"] and there(tools) == {"Rules.txt": NEW.encode()}
    else:
        assert add(window, "rules.TXT", NEW)["ok"] and len(there(tools)) == 2


def test_the_old_file_stays_when_nobody_can_use_the_new_one(tools, window):  # noqa: F811
    old = pdf("上課遲到三次")
    put(tools, "手冊.pdf", old)
    answer = add(window, "手冊.pdf", pdf(""), replace="true")
    assert answer["code"] == "not_usable" and "舊的還在" in answer["message"]
    assert there(tools) == {"手冊.pdf": old} and "上課遲到三次" in search(tools, "遲到")


def test_a_folder_with_the_same_name_stays(tools, window):  # noqa: F811
    (tools.root / ".peas" / "docs" / "班規.txt").mkdir(parents=True)
    assert "已經有同名的資料夾" in add(window, replace="true")["message"]
    assert (tools.root / ".peas" / "docs" / "班規.txt").is_dir()


# --- 刪除


def test_a_deleted_file_is_gone_for_the_next_message(tools, window):  # noqa: F811
    put(tools)
    put(tools, "社團.md", NEW)
    answer = delete(window)
    assert (answer["ok"], answer["message"]) == (True, "刪掉了「班規.txt」。")
    assert [one["name"] for one in answer["docs"]["files"]] == ["社團.md"] and list(there(tools)) == ["社團.md"]
    assert "打掃教室" not in search(tools, "遲到")


def test_a_file_that_nobody_can_use_can_be_deleted(tools, window):  # noqa: F811
    put(tools, "分數.xlsx")
    put(tools, "old\udce9.txt")   # the window shows it with a ?
    assert delete(window, "分數.xlsx")["ok"] and delete(window, "old?.txt")["ok"] and there(tools) == {}


def test_a_file_that_is_already_gone_says_so(tools, window):  # noqa: F811
    put(tools).unlink()
    answer = delete(window)
    assert (answer["code"], answer["message"], answer["docs"]["files"]) == ("gone", "「班規.txt」已經不在了。", [])


@pytest.mark.parametrize("name", ["../../agents.json", "..\\..\\agents.json", "sub", "sub/a.txt", ".hidden.txt", "", None])
def test_only_a_file_of_the_list_can_be_deleted(tools, window, name):  # noqa: F811
    put(tools, ".hidden.txt")
    (tools.root / ".peas" / "docs" / "sub").mkdir()
    (tools.root / ".peas" / "docs" / "sub" / "a.txt").write_text("a", encoding="utf-8")
    before = outside_vcstage(tools)
    assert delete(window, name)["code"] == "gone"
    assert outside_vcstage(tools) == before


# --- another program, and links


def test_a_file_that_another_program_uses_says_what_to_do(tools, window):  # noqa: F811
    """On Windows nobody can replace or delete an open file."""
    with put(tools).open("rb"):
        for answer in (add(window, content=NEW, replace="true"), delete(window)):
            assert answer["code"] == "in_use" and "請關掉那個程式，再試一次" in answer["message"]
    assert there(tools) == {"班規.txt": RULES.encode()} and nothing_half_done(tools)
    assert add(window, content=NEW, replace="true")["ok"] and delete(window)["ok"]


def test_a_folder_that_is_a_link_out_of_the_project_does_not_change(tools, window, tmp_path_factory):  # noqa: F811
    outside = tmp_path_factory.mktemp("outside")
    (outside / "班規.txt").write_text("別人的", encoding="utf-8")
    (tools.root / ".peas").mkdir(exist_ok=True)
    link(tools.root / ".peas" / "docs", outside)
    for answer in (add(window, "a.txt"), add(window, replace="true"), delete(window)):
        assert answer["code"] == "link_out"
    assert [(file.name, file.read_text(encoding="utf-8")) for file in outside.iterdir()] == [("班規.txt", "別人的")]


# --- where it is


def test_the_stage_and_agent_builder_do_not_have_it(tools, window):  # noqa: F811
    put(tools)
    for path in ("add?name=a.txt", "delete"):
        assert this_computer().post(f"/window/docs/{path}", json={"name": "班規.txt"}).status_code in (404, 405)
    agent_files.write_json(tools.root / "agent-source.json", {"source": "agent-builder"})
    assert add(window, "a.txt")["code"] == delete(window)["code"] == "other_source"
    assert there(tools) == {"班規.txt": RULES.encode()}


def test_the_mock_mode_changes_the_files_of_the_project(start):  # noqa: F811
    window = start()  # noqa: F811
    assert add(window)["code"] == "other_source"
    agent_files.write_json(server.AGENTS_FILE.parent / "agent-source.json", {"source": "peas"})
    assert add(window)["ok"] and there(window) == {"班規.txt": RULES.encode()}
    assert delete(window)["ok"] and there(window) == {}
