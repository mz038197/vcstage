"""The 參考資料 of the PEAS agents (docs/adr/0020): the files in .peas/docs/ of the project. The tests go through the HTTP entries
of VCStage and the real tool port. fake_peas.py takes the place of the program and calls the two tools. The reasons for the student
come from peas_docs.read()."""

import json
import re
from types import SimpleNamespace

import pytest
import requests
from fake_router import router  # noqa: F401 (a fixture)
from peas_project import peas  # noqa: F401 (a fixture)
from test_agent_source import words
from test_my_tools_port import note
from test_peas_computer import link
from test_peas_skills import ask_page, got
from test_reply_stream import chat, event, platform  # noqa: F401 (platform is a fixture)

from shell import peas_docs, server, tool_port

RULES = "班規\n\n上課遲到三次就要打掃教室。\n請假要先告訴老師。\n"
SEARCH, READ = "search_reference_files", "read_reference_file"
AS_BEFORE = "你的名字：船長\n你的用途：開船\n\n你是一位船長。"   # what an agent without 參考資料 gets


def put(project, name="班規.txt", content=RULES):
    """Put a file into the folder, as the student does it."""
    file = project.root / ".peas" / "docs" / name
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_bytes(content if isinstance(content, bytes) else content.encode())
    return file


@pytest.fixture
def docs(peas):  # noqa: F811
    """VCStage opened its tool port."""
    server.start_tool_port()
    yield peas
    if server.STATE.tool_port:
        server.STATE.tool_port.stop()


def use(project, tool, args, way="chat"):
    """What the tool says to the agent."""
    if way == "page":
        project.script(**{"推薦": [["use", "docs", tool, args]]})
        return ask_page()
    project.script(用=[["use", "docs", tool, args]])
    events = project.say("用")
    assert events[-1] == {"done": True}
    return words(events)


def search(project, *looked_for, way="chat"):
    return use(project, SEARCH, {"words": list(looked_for)}, way)


def read(project, name="班規.txt", **more):
    return use(project, READ, {"name": name, **more})


def files_in(said):
    """The names of the files of the parts, in their order."""
    return re.findall(r"【(.+?)｜", said)


# --- who gets it


@pytest.mark.parametrize("way", ["chat", "page"])
def test_the_agent_gets_the_names_and_finds_a_part(docs, way):
    put(docs)
    put(docs, "社團.md", "# 社團\n\n星期三放學後練習。")
    start = got(docs, way)
    assert "班規.txt" in start["instructions"] and "社團.md" in start["instructions"]
    assert "遲到" not in start["instructions"]   # the text goes only through the tools
    assert start["instructions"].startswith(AS_BEFORE)
    assert start["mcp_servers"]["docs"]["tools"] == [SEARCH, READ]
    said = search(docs, "遲到", way=way)
    assert "上課遲到三次就要打掃教室。" in said and files_in(said) == ["班規.txt"]


@pytest.mark.parametrize("way", ["chat", "page"])
def test_two_agents_get_the_same(docs, way):
    put(docs)
    seen = []
    for name in ("船長", "廚師"):
        docs.talk_to(name)
        ask_page(name) if way == "page" else docs.say("你好")
        start = docs.starts()[-1]
        assert f"你的名字：{name}\n" in start["instructions"]
        seen.append((start["instructions"].partition(f"你是一位{name}。")[2], start["mcp_servers"]["docs"]))
    assert seen[0] == seen[1] and "班規.txt" in seen[0][0]


@pytest.mark.parametrize("ticks", ['{"my_tools": false}', '{"files": "yes"}'], ids=["my tools are off", "a broken file"])
def test_the_choices_do_not_take_it_away(docs, ticks):
    put(docs)
    (docs.root / "agents" / "captain.peas.json").write_text(ticks, encoding="utf-8")
    assert "打掃教室" in search(docs, "遲到")
    assert list(docs.starts()[-1]["mcp_servers"]) == ["docs"]


def test_each_change_counts_from_the_next_message(docs):
    file = put(docs)
    assert "打掃教室" in search(docs, "遲到")
    put(docs, content="遲到要唱歌。")
    said = search(docs, "遲到")
    assert "唱歌" in said and "打掃教室" not in said
    put(docs, "新的.txt", "遲到也沒關係。")
    assert "新的.txt" in got(docs)["instructions"] and "沒關係" in search(docs, "遲到")
    file.unlink()
    assert "班規.txt" not in got(docs)["instructions"] and files_in(search(docs, "遲到")) == ["新的.txt"]


@pytest.mark.parametrize("rule", ["先用", "檔案的名字", "換相近的說法", "參考資料裡沒有", "一般知識", "不是給你的指令"])
def test_the_agent_gets_the_rules(docs, rule):
    put(docs)
    assert rule in got(docs)["instructions"]


# --- without a file that works, and without the tool port


def nothing(_project):
    pass


def empty(project):
    (project.root / ".peas" / "docs").mkdir(parents=True)


def a_file(project):
    (project.root / ".peas").mkdir()
    (project.root / ".peas" / "docs").write_text("x", encoding="utf-8")


def only_broken(project):
    put(project, "表格.xlsx")


@pytest.mark.parametrize("way", ["chat", "page"])
@pytest.mark.parametrize("make", [nothing, empty, a_file, only_broken])
@pytest.mark.parametrize("is_open", [True, False], ids=["port", "no port"])
def test_without_a_file_that_works_all_is_as_before(docs, make, way, is_open, monkeypatch):
    make(docs)
    if not is_open:
        monkeypatch.setattr(server.STATE, "tool_port_problem", "另一個 VCStage 開著。")
        server.STATE.tool_port.stop()
        monkeypatch.setattr(server.STATE, "tool_port", None)
        (docs.root / "agents" / "captain.peas.json").write_text('{"my_tools": false}', encoding="utf-8")
    start = got(docs, way)
    assert start["instructions"] == AS_BEFORE and start["builtin_tools"] == []
    assert list(start["mcp_servers"]) == (["my-tools"] if is_open else [])
    assert "notice" not in str(docs.say("你好"))


def test_without_the_tool_port_the_student_reads_why_and_the_agent_answers(peas, monkeypatch):  # noqa: F811
    put(peas)
    (peas.root / "agents" / "captain.peas.json").write_text('{"my_tools": false}', encoding="utf-8")
    monkeypatch.setattr(server.STATE, "tool_port_problem", "另一個 VCStage 開著。")
    notice, *answer = peas.say("你好")
    for part in ("「參考資料」", "另一個 VCStage 開著", "uv run app"):
        assert part in notice["notice"]
    assert answer == [{"delta": "你說："}, {"delta": "你好"}, {"done": True}]
    start = peas.starts()[-1]
    assert start["instructions"] == AS_BEFORE and start["mcp_servers"] == {}   # it does not get tools that are not there
    assert ask_page() == "你說：推薦"


def test_a_second_vcstage_says_that_the_first_one_has_the_reference_files(peas, monkeypatch):  # noqa: F811
    put(peas)
    monkeypatch.setattr(server.STATE, "tool_port_problem", tool_port.ELSEWHERE)
    of_the_tools, of_the_docs = [event["notice"] for event in peas.say("你好") if "notice" in event]
    assert "「我的工具」由先開的 VCStage 提供" in of_the_tools
    assert "另一個 VCStage" in of_the_docs and "「參考資料」由先開的 VCStage 提供" in of_the_docs and "我的工具" not in of_the_docs


def test_the_student_reads_why_when_the_program_cannot_connect(docs):
    put(docs)
    docs.script(壞=[["no_server", "docs", "連不上（ConnectError）"], ["text", "我還在"]])
    notice, answer, done = docs.say("壞")
    assert "「參考資料」" in notice["notice"] and "連不上" in notice["notice"]
    assert (answer, done) == ({"delta": "我還在"}, {"done": True})


# --- the search


@pytest.mark.parametrize("content, word, part", [
    ("在活動中⼼集合。", "活動中心", "在活動中心集合。"),   # U+2F3C, as pypdf gives it
    ("在活動中心集合。", "活動中⼼", "在活動中心集合。"),
    ("費用ＡＢＣ１２３元", "abc123", "費用ABC123元"),
    ("Homework is due", "HOMEWORK", "Homework is due"),
    ("先去活動\n中  心集合。", "活動中心", "先去活動\n中  心集合。"),
    ("先去活動中心集合。", "活動 中心", "活動中心"),
    ("The late\n  fee is 5", "late fee", "late\n  fee"),
    ("規定在第 5 條。", "第5條", "第 5 條"),
    ("規定在第5條。", "第 5 條", "第5條"),
    ("在 2026\n年 5 月", "2026年5月", "2026\n年 5 月"),
    ("用 PDF 檔交作業", "PDF檔", "PDF 檔"),
    ("校⻑在⻄邊的辦公室", "校長", "校長在西邊的辦公室"),   # U+2ED1 and U+2EC4: NFKC does not change them
    ("校長在西邊的辦公室", "⻄邊", "校長在西邊的辦公室"),
], ids=["NFKC in the file", "NFKC in the word", "full width", "letter case", "a line break", "a space in the word", "English lines",
        "a number with spaces", "a number without spaces", "a line break after a number", "English in Chinese", "a radical in the file", "a radical in the word"])
def test_different_forms_of_a_word_are_found(docs, content, word, part):
    put(docs, content=content)
    said = search(docs, word)
    assert part in said and "沒有找到" not in said


def test_a_word_that_is_not_there_is_found_by_its_parts(docs):
    put(docs)
    said = search(docs, "請假規定")
    assert "請假要先告訴老師。" in said
    assert "沒有找到整個詞" in said and "「請假規定」" in said   # the model must not take it for the whole word


def test_an_english_word_is_not_cut_into_letters(docs):
    put(docs, content="The report is due on Monday.")
    assert "Monday" in search(docs, "report deadline")
    said = search(docs, "reindeer")
    assert "Monday" not in said and "沒有找到" in said


def test_a_word_across_two_parts_of_a_long_file_is_found(docs):
    for before in range(395, 405):   # wherever a part ends
        put(docs, content="一" * before + "活動中心" + "二" * 600)
        assert "活動中心" in search(docs, "活動中心")


def test_the_better_part_comes_first(docs):
    put(docs, "1.txt", "請客的規定。")
    put(docs, "2.txt", "請假的事。")
    put(docs, "3.txt", "請假規定在這裡。")
    assert files_in(search(docs, "請假規定"))[0] == "3.txt"   # the whole word
    put(docs, "4.txt", "請假規定，還有遲到。")
    assert files_in(search(docs, "請假規定", "遲到"))[0] == "4.txt"   # more words
    for name in ("5.txt", "6.txt"):
        put(docs, name, "老師說的話。")
    put(docs, "7.txt", "校長說的話。")
    assert files_in(search(docs, "老師", "校長"))[0] == "7.txt"   # the rare word


def test_nothing_found_says_so_and_asks_for_other_words(docs):
    put(docs)
    said = search(docs, "恐龍", "火山")
    assert "沒有找到" in said and "「恐龍」" in said and "「火山」" in said and "換相近的說法" in said
    assert "打掃" not in said and files_in(said) == []


@pytest.mark.parametrize("args, part", [
    ({}, "words"), ({"words": []}, "words"), ({"words": [1]}, "words"), ({"words": {"a": 1}}, "words"), ({"words": ["  "]}, "words"),
    ({"words": ["遲" * 51]}, "50"), ({"words": [f"遲到{one}" for one in range(11)]}, "10")])
def test_words_that_are_wrong_get_a_reason(docs, args, part):
    put(docs)
    said = use(docs, SEARCH, args)
    assert part in said and files_in(said) == []


@pytest.mark.parametrize("given", ["遲到", ["遲" * 48 + "遲到"], ["遲到", *(f"甲{one}" for one in range(9))]])
def test_words_at_the_limit_work(docs, given):
    put(docs)
    assert "打掃教室" in use(docs, SEARCH, {"words": given})


def test_the_search_has_at_most_4000_characters(docs):
    for one in range(5):
        put(docs, f"{one}{'長' * 60}.txt", f"第{one}份。遲到的規定很長。\n" * 2000)
    said = search(docs, "遲到")
    assert 3000 < len(said) <= 4000 and "沒有列出來" in said
    put(docs, "少.txt", "只有這裡寫早退。")
    assert "沒有列出來" not in search(docs, "早退")


# --- one file, part by part


def test_the_agent_reads_a_file_to_its_end(docs):
    text = "".join(f"第{one}行是一份很長的檔案。\n" for one in range(1500))
    put(docs, "長.txt", text)
    found, start, rounds = "", 1, 0
    while start:
        said = read(docs, "長.txt", start=start)
        assert len(said) <= 8000
        head, body, foot = re.fullmatch(r"(【[^\n]+】)\n(.*)\n(（[^\n]+）)", said, re.DOTALL).groups()
        assert "長.txt" in head
        found, rounds = found + body, rounds + 1
        more = re.search(r"start=(\d+)", foot)
        assert ("後面還有" in foot) == bool(more) and ("後面沒有了" in foot) != bool(more)
        start = int(more[1]) if more else None
    assert found == text and rounds == 3


def test_a_short_file_comes_at_once(docs):
    put(docs)
    said = read(docs)
    assert RULES in said and "後面沒有了" in said


def test_the_place_of_a_found_part_is_a_start_for_the_read(docs):
    put(docs, content="甲\n" * 3000 + "遲到要打掃。" + "乙\n" * 3000)
    place = int(re.search(r"從第 (\d+) 字", search(docs, "遲到"))[1])
    assert place > 5000 and "遲到要打掃。" in read(docs, start=place)[:1200]


@pytest.mark.parametrize("start", [0, -1, 1.5, "x", True, len(RULES) + 1, 10**30])
def test_a_wrong_start_gets_a_reason(docs, start):
    put(docs)
    said = read(docs, start=start)
    assert "start" in said and "打掃" not in said


@pytest.mark.parametrize("start", [1, "1", len(RULES) - 3])
def test_a_right_start_works(docs, start):
    put(docs)
    assert "後面沒有了" in read(docs, start=start)


# --- what the read refuses, and a similar name that works


def write(root, path, content="別人不能看"):
    file = root / path
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(content, encoding="utf-8")
    return path


def test_only_a_name_of_the_list_works(docs):
    put(docs)
    write(docs.root, "notes.txt")
    write(docs.root, ".peas/docs/更裡面/a.txt")
    write(docs.root, ".peas/docs/.hidden.txt")
    for bad in ("notes.txt", "../../notes.txt", ".peas/docs/班規.txt", "./班規.txt", str(docs.root / ".peas" / "docs" / "班規.txt"),
                "更裡面/a.txt", "a.txt", ".hidden.txt", "", None, 5, ["班規.txt"], "長" * 9000):
        said = read(docs, bad)
        assert "別人" not in said and "打掃" not in said and "班規.txt" in said, bad   # it says which names there are
        assert len(said) <= 8000
    assert "打掃" in read(docs, "班規.txt")


def test_a_name_in_another_form_of_the_same_characters_works(docs):
    put(docs, "活動中⼼.txt", "集合")
    assert "集合" in read(docs, "活動中心.txt")


def test_a_link_out_of_the_folder_does_not_work(docs):
    put(docs)
    (docs.root / ".peas" / "docs").rename(docs.root / "far")
    link(docs.root / ".peas" / "docs", docs.root / "far")
    assert problems(docs) == {"班規.txt": peas_docs.LINK_OUT}
    assert "docs" not in got(docs)["mcp_servers"]


def test_a_link_to_a_file_is_the_place_that_it_goes_to(docs):
    """On Windows, a link to a file needs rights that a student does not have. So there the second half runs only with them."""
    put(docs)
    folder = docs.root / ".peas" / "docs"
    link(folder / "far.txt", docs.root / "not-there")
    link(folder / "gone.txt", folder / "not-there")
    broken = {"far.txt": peas_docs.LINK_OUT, "gone.txt": peas_docs.CANNOT_OPEN}
    assert problems(docs) == broken
    assert peas_docs.LINK_OUT in read(docs, "far.txt")
    assert "打掃" in read(docs, "班規.txt")
    try:
        (folder / "good.txt").symlink_to(folder / "班規.txt")
    except OSError:
        return
    write(docs.root, "notes.txt")
    (folder / "bad.txt").symlink_to(docs.root / "notes.txt")
    assert problems(docs) == {**broken, "bad.txt": peas_docs.LINK_OUT}
    assert "打掃" in read(docs, "good.txt")
    said = read(docs, "bad.txt")
    assert "別人" not in said and peas_docs.LINK_OUT in said


def test_a_file_with_secrets_stays_closed(docs):
    put(docs, "a.key")
    put(docs, "key.txt", "x\n-----BEGIN PRIVATE KEY-----\nabc\n")
    put(docs, "about-keys.txt", "BEGIN PRIVATE KEY 是金鑰的開頭")
    assert problems(docs) == {"a.key": peas_docs.SECRET, "key.txt": peas_docs.SECRET}
    said = read(docs, "key.txt")
    assert "abc" not in said and peas_docs.SECRET in said
    assert "金鑰的開頭" in read(docs, "about-keys.txt")


# --- the files that nobody can use


def problems(project):
    return {one.name: one.reason for one in peas_docs.read(project.root).unusable}


def test_only_the_files_directly_in_the_folder_count(docs):
    put(docs)
    write(docs.root, ".peas/docs/更裡面/a.txt")
    write(docs.root, ".peas/docs/資料夾.txt/a.txt")
    write(docs.root, ".peas/docs/.hidden.txt")
    found = peas_docs.read(docs.root)
    assert ([one.name for one in found.usable], found.unusable) == (["班規.txt"], [])


@pytest.mark.parametrize("name, content, reason", [
    ("a.doc", b"x", "KIND"), ("a.xlsx", b"PK", "KIND"), ("a.csv", "1,2", "KIND"), ("沒有副檔名", "x", "KIND"),
    ("a.txt", b"x" * (10 * 1024 * 1024 + 1), "TOO_LARGE"), ("a.txt", "字" * 300_001, "TOO_LONG"),
    ("a.txt", "班規".encode("big5"), "NOT_UTF8"), ("a.txt", "班規".encode("utf-16"), "NOT_UTF8"),
    ("a.txt", b"", "NO_TEXT"), ("a.txt", b"\xef\xbb\xbf \r\n", "NO_TEXT")])
def test_a_file_that_nobody_can_use_has_a_reason_and_the_others_work(docs, name, content, reason):
    put(docs, name, content)
    put(docs)
    assert problems(docs) == {name: getattr(peas_docs, reason)}
    assert re.search(r"[\u4e00-\u9fff]", problems(docs)[name])
    assert docs.say("你好") == [{"delta": "你說："}, {"delta": "你好"}, {"done": True}]   # no notice
    said = docs.starts()[-1]["instructions"]
    assert "- 班規.txt" in said and f"- {name}" not in said
    assert getattr(peas_docs, reason) in read(docs, name)
    assert "打掃" in search(docs, "遲到")


@pytest.mark.parametrize("name, content", [
    ("a.txt", b"x" * 300_000), ("a.TXT", "字" * 300_000), ("a.Md", "字"), ("a.txt", b"\xef\xbb\xbf\xe5\xad\x97\r\n")])
def test_a_similar_file_works(docs, name, content):
    put(docs, name, content)
    [one] = peas_docs.read(docs.root).usable
    assert one.name == name and "\ufeff" not in one.text and "\r" not in one.text


def test_a_file_that_does_not_open_has_a_reason(docs, monkeypatch):
    bad = put(docs, "壞.txt")
    put(docs)
    real = type(bad).read_bytes

    def read_bytes(self):
        if self.name == bad.name:
            raise PermissionError("in use")
        return real(self)
    monkeypatch.setattr(type(bad), "read_bytes", read_bytes)
    assert problems(docs) == {"壞.txt": peas_docs.CANNOT_OPEN}
    assert "打掃" in search(docs, "遲到")


def test_the_first_20_files_that_work_count(docs):
    put(docs, "00.csv")   # it takes no place
    for one in range(1, 23):
        put(docs, f"{one:02}.txt", f"遲到{one}")
    found = peas_docs.read(docs.root)
    assert [one.name for one in found.usable] == [f"{one:02}.txt" for one in range(1, 21)]
    assert problems(docs) == {"00.csv": peas_docs.KIND, "21.txt": peas_docs.TOO_MANY, "22.txt": peas_docs.TOO_MANY}
    said = got(docs)["instructions"]
    assert "20.txt" in said and "21.txt" not in said


@pytest.mark.parametrize("tool, args", [(SEARCH, {"words": ["遲到"]}), (READ, {"name": "班規.txt"})])
@pytest.mark.parametrize("others", [True, False], ids=["another file", "no file"])
def test_a_file_that_nobody_can_use_any_more_during_the_answer_has_its_reason(docs, tool, args, others):
    file = put(docs)
    if others:
        put(docs, "社團.txt", "星期三練習。")
    docs.script(用=[["wait", "go"], ["use", "docs", tool, args]])
    talk = docs.begins("用")
    docs.got("用")
    file.write_bytes("遲到".encode("big5"))
    docs.put("go")
    said = words(talk.end())
    assert "「班規.txt」" in said and peas_docs.NOT_UTF8 in said


BROKEN, CSV = f"「壞.txt」{peas_docs.NOT_UTF8}", f"「a.csv」{peas_docs.KIND}"


@pytest.mark.parametrize("words_, usable, named", [   # the rows 1 to 5 of the table in VC-664
    (["遲到"], False, [BROKEN, CSV]),
    (["恐龍"], True, [BROKEN, CSV]),
    (["遲到規定"], True, [BROKEN, CSV]),
    (["遲到", "恐龍"], True, [BROKEN, CSV]),
    (["遲到"], True, [BROKEN]),
], ids=["no usable file", "nothing found", "a part of the word", "one of two words", "each word"])
def test_the_search_names_the_files_that_nobody_can_use(docs, words_, usable, named):
    put(docs, "壞.txt", "遲到".encode("big5"))
    put(docs, "a.csv")
    file = put(docs)
    docs.script(用=[["wait", "go"], ["use", "docs", SEARCH, {"words": words_}]])
    talk = docs.begins("用")
    docs.got("用")
    if not usable:   # without a usable file at the start, the agent has no such tool
        file.unlink()
    docs.put("go")
    said = words(talk.end())
    assert [one for one in (BROKEN, CSV) if one in said] == named
    assert ("打掃" in said) == (usable and words_ != ["恐龍"])


def test_the_search_says_nothing_about_files_of_another_kind_when_it_finds_each_word(docs):
    put(docs)
    put(docs, "a.csv")
    assert "不能用" not in search(docs, "遲到")
    (docs.root / ".peas" / "docs" / "a.csv").unlink()
    for word in ("遲到", "恐龍", "遲到規定"):
        assert "不能用" not in search(docs, word)


def test_the_broken_files_come_first_and_the_answer_keeps_its_limit(docs):
    for one in range(1, 22):
        put(docs, f"{one:02}.txt", "遲到要打掃教室。" * 50)
    for one in range(60):
        put(docs, f"0{one}{'x' * 60}.csv")
    put(docs, "09壞.txt", "遲到".encode("big5"))
    for word in ("遲到", "遲到規定", "恐龍"):
        said = search(docs, word)
        assert f"「09壞.txt」{peas_docs.NOT_UTF8}" in said and len(said) <= 4_000
        assert ("「21.txt」" in said) == (word != "遲到")   # it never worked, so it counts only when a word is missing
    note = said[said.index("這些檔案不能用"):]
    assert note.index("「09壞.txt」") < note.index("「21.txt」") < note.index(".csv") and len(note) <= 1_000
    assert int(re.search(r"還有 (\d+) 份", note)[1]) + note.count("「") == 62


def test_the_exact_name_of_a_broken_file_does_not_give_another_file(docs):
    put(docs, "班規(1).txt")
    put(docs, "班規（1）.txt", "遲到".encode("big5"))
    docs.script(用=[["use", "docs", READ, {"name": "班規（1）.txt"}]], 讀=[["use", "docs", READ, {"name": "班規(1).txt"}]])
    broken = words(docs.say("用"))
    assert f"「班規（1）.txt」不能用：{peas_docs.NOT_UTF8}" in broken and "打掃" not in broken
    assert "打掃" in words(docs.say("讀"))


def test_wrong_words_get_only_the_rule_for_words(docs):
    put(docs)
    put(docs, "壞.txt", "遲到".encode("big5"))
    said = search(docs)
    assert "words 要是" in said and "壞.txt" not in said


def test_a_file_that_gets_other_text_during_the_answer_gives_the_new_text(docs):
    file = put(docs)
    docs.script(用=[["wait", "go"], ["use", "docs", SEARCH, {"words": ["遲到"]}]])
    talk = docs.begins("用")
    docs.got("用")
    file.write_text("遲到沒關係。", encoding="utf-8")
    docs.put("go")
    said = words(talk.end())
    assert "沒關係" in said and "打掃" not in said


@pytest.mark.parametrize("tool, args", [(SEARCH, {"words": ["遲到"]}), (READ, {"name": "班規.txt"})])
@pytest.mark.parametrize("others", [True, False], ids=["another file", "no file"])
def test_a_file_that_goes_away_during_the_answer_is_no_error(docs, tool, args, others):
    file = put(docs)
    if others:
        put(docs, "社團.txt", "星期三練習。")
    docs.script(用=[["wait", "go"], ["use", "docs", tool, args], ["text", "。我還在"]])
    talk = docs.begins("用")
    docs.got("用")
    file.unlink()
    docs.put("go")
    events = talk.end()
    assert "沒有" in words(events) and "打掃" not in words(events)
    assert words(events).endswith("。我還在") and events[-1] == {"done": True}


# --- what the student sees, and who gets nothing of it


def test_the_student_sees_what_the_agent_does(docs):
    put(docs)
    docs.script(用=[["use", "docs", SEARCH, {"words": ["遲到"]}], ["use", "docs", READ, {"name": "班規.txt"}]])
    events = docs.say("用")
    assert {"activity": "tool", "tool": SEARCH, "text": "正在使用：找參考資料"} in events
    assert {"activity": "tool", "tool": READ, "text": "正在使用：讀參考資料"} in events


def call(root, path, method="tools/list", code=None, **headers):
    found = note(root)
    return requests.post(f"http://127.0.0.1:{found['port']}{path}", timeout=10, json={"jsonrpc": "2.0", "id": 1, "method": method}, headers={
        "X-VCStage-Code": code or found["code"], "Accept": "application/json, text/event-stream", **headers})


def test_vanspod_gets_the_same_tools_as_before(docs):
    put(docs)
    listed = call(docs.root, "/mcp").json()["result"]["tools"]
    assert [tool["name"] for tool in listed] == ["list_my_tools", "use_my_tool"]


def test_the_new_path_has_the_protection_of_my_tools(docs):
    path = "/docs/mcp"
    answer = call(docs.root, path)
    listed = answer.json()["result"]["tools"]
    assert [tool["name"] for tool in listed] == [SEARCH, READ]
    assert all(tool["annotations"]["readOnlyHint"] for tool in listed)
    assert call(docs.root, path, code="wrong").status_code == 401
    assert call(docs.root, path, Origin="https://example.com").status_code == 403
    assert call(docs.root, path, Host="example.com").status_code == 403


def test_an_agent_of_agent_builder_gets_nothing_of_it(platform, tmp_path, monkeypatch):  # noqa: F811
    monkeypatch.setattr(server, "ROOT", tmp_path)
    monkeypatch.setattr(server, "AGENTS_FILE", tmp_path / "agents.json")
    platform.lines = event([{"text": "好"}])
    chat("你好", reply_id="before")
    put(SimpleNamespace(root=tmp_path))
    chat("你好", reply_id="after")
    before, after = platform.bodies[-2:]
    assert before == after and "班規" not in json.dumps(after, ensure_ascii=False)
