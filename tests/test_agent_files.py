"""The files of the agents that this project made (docs/design/make-agent.md, section 2)."""

import json
import os
from pathlib import Path

import pytest

from shell import agent_files
from shell.agent_files import BrokenRecord, Place, Settings

GOOD = """---
名字：海盜店長
用途：用海盜的口氣和客人聊天，推薦點心，也會登記點心。
工具：我的工具
---
你是一位海盜，開了一間小點心店。
不知道的事，就說不知道。
"""
PIRATE = Settings("海盜店長", "用海盜的口氣和客人聊天，推薦點心，也會登記點心。",
                  "你是一位海盜，開了一間小點心店。\n不知道的事，就說不知道。")


@pytest.fixture
def root(tmp_path):
    (tmp_path / "agents").mkdir()
    return tmp_path


def put(root, text, file="pirate_shop"):
    path = root / "agents" / f"{file}.md"
    path.write_bytes(text if isinstance(text, bytes) else text.encode("utf-8"))
    return path


def read(root, file="pirate_shop"):
    return agent_files.read_all(root)[file]


# --- Agent 設定: read


def test_a_good_file_gives_its_fields(root):
    put(root, GOOD)
    found = read(root)
    assert (found.file, found.settings, found.problem) == ("pirate_shop", PIRATE, None)


@pytest.mark.parametrize("text", [
    GOOD.encode("utf-8-sig"),
    GOOD.replace("\n", "\r\n"),
    GOOD.replace("：", " : "),
    GOOD.replace("工具：我的工具\n", "\n"),
    GOOD.replace("---\n你", "---\n\n  \n你") + "\n\n",
], ids=["BOM", "CRLF", "a half-width colon", "no tools and an empty line", "empty lines around the personality"])
def test_other_ways_to_write_the_same_file(root, text):
    put(root, text)
    assert read(root).settings == PIRATE


def test_the_text_is_not_yaml_and_the_personality_can_have_a_line_of_dashes(root):
    put(root, '---\n用途：賣點心：很多種 # 不是註解\n名字："海盜"\n工具：vans-mcp 全部\n---\n第一段\n---\n名字：不是欄位\n')
    assert read(root).settings == Settings('"海盜"', "賣點心：很多種 # 不是註解", "第一段\n---\n名字：不是欄位", "vans-mcp 全部")


BROKEN = {
    "a git conflict": (GOOD.replace("用途", "<<<<<<< HEAD\n用途"), "第 3 行有 git 合併衝突的記號。"),
    "not UTF-8": (GOOD.encode("big5"), "檔案不是 UTF-8 文字。"),
    "no first line": (GOOD[4:], "第 1 行要是 ---。"),
    "an empty file": ("", "第 1 行要是 ---。"),
    "no second line of dashes": (GOOD.replace("具\n---", "具"), "找不到第二個 ---。欄位寫完以後，要有一行 ---。"),
    "no colon": (GOOD.replace("名字：", "名字 "), "第 2 行要寫成「名字：內容」。"),
    "an unknown field": (GOOD.replace("工具：", "模型："), "第 4 行的「模型」不能用。只能寫名字、用途和工具。"),
    "a field twice": (GOOD.replace("工具：", "名字："), "第 4 行的「名字」重複了。"),
    "no name": (GOOD.replace("名字：海盜店長\n", ""), "還沒有寫名字。"),
    "an empty purpose": (GOOD.replace(PIRATE.purpose, " "), "還沒有寫用途。"),
    "no personality": (GOOD.split("你是")[0] + " \n", "還沒有寫個性。"),
    "a long name": (GOOD.replace("海盜店長", "海" * 31), "名字最多 30 個字，現在有 31 個字。"),
    "a long purpose": (GOOD.replace(PIRATE.purpose, "用" * 201), "用途最多 200 個字，現在有 201 個字。"),
    "a long personality": (GOOD + "字" * 20000, "個性最多 20000 個字，現在有 20030 個字。"),
    "a control character": (GOOD.replace("海盜店長", "海盜\t店長"), "第 2 行的名字有不能用的字元。"),
    "other tools": (GOOD.replace("我的工具", "全部"), "第 4 行的工具只能寫「我的工具」或「vans-mcp 全部」。"),
    "a variable": (GOOD.replace("不知道的事", "{user_name}"), "第 7 行的 {user_name} 會讓 agent 不能回答。請拿掉大括號。"),
    "a variable with a scope": (GOOD + "\n{user:level?}", "第 9 行的 {user:level?} 會讓 agent 不能回答。請拿掉大括號。"),
}


@pytest.mark.parametrize("text, reason", BROKEN.values(), ids=BROKEN.keys())
def test_a_broken_file_says_the_line_and_the_reason_and_stops_only_itself(root, text, reason):
    put(root, text)
    put(root, GOOD.replace("海盜店長", "出題老師"), "quiz")
    assert (read(root).settings, read(root).problem) == (None, reason)
    assert read(root, "quiz").settings.name == "出題老師"


@pytest.mark.parametrize("text", [
    GOOD.replace("海盜店長", "海" * 30),
    GOOD.replace(PIRATE.purpose, "用" * 200),
    GOOD + "字" * (20000 - 30),
    GOOD + '{"點心": 3} {} {一 二} {3}',
], ids=["name", "purpose", "personality", "braces that are no variable"])
def test_a_similar_file_inside_the_limits_is_good(root, text):
    put(root, text)
    assert read(root).problem is None


def test_two_files_with_one_name_are_both_broken(root):
    put(root, GOOD)
    put(root, GOOD.replace("海盜店長", " 海盜店長 "), "pirate_2")
    assert read(root).problem == "名字和 pirate_2.md 一樣。請改其中一個。"
    assert read(root, "pirate_2").problem == "名字和 pirate_shop.md 一樣。請改其中一個。"
    put(root, GOOD.replace("海盜店長", "海盜船長"), "pirate_2")
    assert read(root).problem is None


NAME_RULE = "檔名只能用小寫英文字母、數字和底線，第一個要是字母，最多 40 個字。"


@pytest.mark.parametrize("file, reason", [
    ("Pirate", NAME_RULE), ("2_pirates", NAME_RULE), ("海盜", NAME_RULE), ("a" * 41, NAME_RULE), ("pirate-shop", NAME_RULE),
    ("user", "這個檔名不能用，請換一個。"), ("a" * 40, None), ("user_2", None)])
def test_the_name_of_the_file(root, file, reason):
    put(root, GOOD, file)
    assert read(root, file).problem == reason
    assert agent_files.file_name_problem(file) == reason


@pytest.mark.parametrize("file", ["con", "nul", "com1", "lpt9"])
def test_a_name_that_windows_reserves(file):
    assert agent_files.file_name_problem(file) == "這個檔名不能用，請換一個。"


def test_the_readme_and_the_records_are_no_agent_files_and_the_folder_can_be_missing(root, tmp_path):
    for name in ("README.md", "pirate_shop.record.json", "notes.txt"):
        (root / "agents" / name).write_text("x", encoding="utf-8")
    assert agent_files.read_all(root) == {}
    assert agent_files.read_all(tmp_path / "nothing") == {}


def test_the_example_in_the_skill_is_a_good_file(root):
    repo = Path(__file__).resolve().parent.parent
    guide = (repo / ".agents/skills/vcstage/references/make-agent.md").read_text(encoding="utf-8")
    put(root, guide.split("```markdown\n")[1].split("```")[0])
    assert read(root).problem is None
    assert "密碼" in (repo / "agents" / "README.md").read_text(encoding="utf-8")


def test_a_file_that_cannot_be_read_says_so(root, monkeypatch):
    path, read_bytes = put(root, GOOD), Path.read_bytes

    def refuse(self):
        if self == path:
            raise PermissionError(13, "Permission denied")
        return read_bytes(self)
    monkeypatch.setattr(Path, "read_bytes", refuse)
    assert read(root).problem == "讀不到檔案（Permission denied）。"


# --- Agent 設定: the check of a form, and write


def test_a_form_gets_the_reason_for_each_field():
    assert agent_files.problems(PIRATE) == {}
    assert agent_files.problems(Settings(" ", "一\n二", "好\n{name}", "全部")) == {
        "name": "還沒有寫名字。",
        "purpose": "用途有不能用的字元。",
        "tools": "工具只能寫「我的工具」或「vans-mcp 全部」。",
        "personality": "第 2 行的 {name} 會讓 agent 不能回答。請拿掉大括號。",
    }


def test_a_new_file_gets_a_free_name_and_reads_back_the_same(tmp_path):
    first = agent_files.create(tmp_path, PIRATE)
    second = agent_files.create(tmp_path, Settings(" 出題老師 ", "出題", "\n第一題\r\n第二題\n\n", "vans-mcp 全部"))
    assert first != second and first.startswith("agent_") and agent_files.file_name_problem(first) is None
    assert read(tmp_path, first).settings == PIRATE
    assert read(tmp_path, second).settings == Settings("出題老師", "出題", "第一題\n第二題", "vans-mcp 全部")
    assert (tmp_path / "agents" / f"{first}.md").read_text(encoding="utf-8") == GOOD


def test_settings_that_cannot_be_read_back_are_not_written(tmp_path):
    with pytest.raises(ValueError):
        agent_files.create(tmp_path, Settings("海盜", "", "你好"))
    assert not (tmp_path / "agents").exists()


def test_a_replaced_file_keeps_its_newlines_and_its_bom_and_the_old_one_stays_once(root):
    old = GOOD.replace("\n", "\r\n").encode("utf-8-sig")
    path = put(root, old)
    changed = Settings("海盜船長", "開船", "你好\n再見")

    agent_files.replace(root, "pirate_shop", changed, seen=read(root).version)

    assert path.read_bytes() == "---\r\n名字：海盜船長\r\n用途：開船\r\n工具：我的工具\r\n---\r\n你好\r\n再見\r\n".encode("utf-8-sig")
    assert (root / ".vcstage" / "previous-agents" / "pirate_shop.md").read_bytes() == old
    assert [file.name for file in path.parent.iterdir()] == ["pirate_shop.md"]


def test_a_file_that_changed_since_the_student_saw_it_is_not_replaced(root):
    path = put(root, GOOD)
    seen = read(root).version
    path.write_text(GOOD + "新的一行", encoding="utf-8")
    with pytest.raises(agent_files.FileChanged):
        agent_files.replace(root, "pirate_shop", PIRATE, seen=seen)
    assert path.read_text(encoding="utf-8") == GOOD + "新的一行"


# --- 建立記錄


RECORD = {
    "version": 1, "space_id": 12, "agent_id": 104, "platform_name": "pirate_shop_k3f9a2c7", "app_id": 76,
    "sent": {"name": "海盜店長", "purpose": "聊天", "tools": "我的工具", "personality": "你是一位海盜"},
    "platform": {"description": "海盜店長：聊天", "instruction": "你是一位海盜"},
    "mcp_id": 3, "tool_names": ["list_my_tools", "use_my_tool"], "made_mcp_entry": True, "tools_waiting": False,
}


def put_record(root, record, file="pirate_shop"):
    text = record if isinstance(record, str) else json.dumps(record, ensure_ascii=False)
    (root / "agents" / f"{file}.record.json").write_text(text, encoding="utf-8")


def test_a_record_reads_back_the_same(tmp_path):
    assert agent_files.read_record(tmp_path, "pirate_shop") is None
    agent_files.write_record(tmp_path, "pirate_shop", RECORD)
    assert agent_files.read_record(tmp_path, "pirate_shop") == RECORD
    no_tools = {**RECORD, "mcp_id": None, "tool_names": [], "app_name": "pirate_shop_b2"}
    agent_files.write_record(tmp_path, "pirate_shop", no_tools)
    assert agent_files.read_record(tmp_path, "pirate_shop") == no_tools


def test_a_written_record_keeps_the_fields_that_vcstage_does_not_know(root):
    put_record(root, {**RECORD, "app_name": "old", "color": "red", "sent": {**RECORD["sent"], "mood": "good"}})
    agent_files.write_record(root, "pirate_shop", {**RECORD, "app_id": 90})
    assert agent_files.read_record(root, "pirate_shop") == {
        **RECORD, "app_id": 90, "color": "red", "sent": {**RECORD["sent"], "mood": "good"}}


CHOOSE = "請 Coding Agent 選其中一個版本，整份保留，不要兩份混在一起。"
BROKEN_RECORDS = {
    "bad JSON": ("{", f"建立記錄（pirate_shop.record.json）壞了：第 1 行的 JSON 寫錯了。{CHOOSE}"),
    "a git conflict": ("{\n<<<<<<< HEAD\n", f"建立記錄（pirate_shop.record.json）壞了：第 2 行有 git 合併衝突的記號。{CHOOSE}"),
    "a missing field": ({k: v for k, v in RECORD.items() if k != "agent_id"},
                        f"建立記錄（pirate_shop.record.json）壞了：少了 agent_id。{CHOOSE}"),
    "another type": ({**RECORD, "app_id": "76"}, f"建立記錄（pirate_shop.record.json）壞了：app_id 的內容不對。{CHOOSE}"),
    "another type of a new field": ({**RECORD, "first_tools": True},
                                    f"建立記錄（pirate_shop.record.json）壞了：first_tools 的內容不對。{CHOOSE}"),
    "a part is missing": ({**RECORD, "sent": {}}, f"建立記錄（pirate_shop.record.json）壞了：少了 sent.name。{CHOOSE}"),
    "a newer version": ({"version": 2}, "建立記錄（pirate_shop.record.json）是新版的 VCStage 寫的。請先更新 VCStage。"),
}


@pytest.mark.parametrize("content, message", BROKEN_RECORDS.values(), ids=BROKEN_RECORDS.keys())
def test_a_broken_record_says_why_and_is_never_replaced(root, content, message):
    put_record(root, content)
    before = (root / "agents" / "pirate_shop.record.json").read_bytes()
    with pytest.raises(BrokenRecord) as error:
        agent_files.read_record(root, "pirate_shop")
    assert str(error.value) == message
    with pytest.raises(BrokenRecord):
        agent_files.write_record(root, "pirate_shop", RECORD)
    assert (root / "agents" / "pirate_shop.record.json").read_bytes() == before


def test_a_record_with_a_missing_field_is_not_written(tmp_path):
    with pytest.raises(BrokenRecord):
        agent_files.write_record(tmp_path, "pirate_shop", {"version": 1})
    assert agent_files.read_records(tmp_path) == {}


def test_all_records_with_a_broken_one_between_them(root):
    put_record(root, RECORD)
    put_record(root, "{", "quiz")
    found = agent_files.read_records(root)
    assert found["pirate_shop"] == RECORD and isinstance(found["quiz"], BrokenRecord)


@pytest.mark.parametrize("one, other, same", [("甲\r\n乙\n", "\n甲\n乙", True), ("甲 乙", "甲乙", False)])
def test_two_texts_are_the_same_without_newlines_and_spaces_around(one, other, same):
    assert agent_files.same_text(one, other) is same


# --- .vcstage/made-agents.json


HERE = "http://platform.test"


def test_what_this_computer_made_counts_only_for_the_same_account_folder_and_space(tmp_path):
    place = Place(HERE, "Student@example.com", tmp_path)
    agent_files.put_made(place, "pirate_shop", RECORD)

    assert agent_files.find_made(Place(HERE + "/", "student@EXAMPLE.com", tmp_path), 12, "pirate_shop")["record"] == RECORD
    for other, space_id, file in ((Place(HERE, "b@example.com", tmp_path), 12, "pirate_shop"),
                                  (Place("http://b.test", "student@example.com", tmp_path), 12, "pirate_shop"),
                                  (place, 13, "pirate_shop"), (place, 12, "quiz")):
        assert agent_files.find_made(other, space_id, file) is None


def test_a_copied_project_has_made_nothing(tmp_path):
    first, copy = tmp_path / "first", tmp_path / "copy"
    agent_files.put_made(Place(HERE, "a@example.com", first), "pirate_shop", RECORD)
    (copy / ".vcstage").mkdir(parents=True)
    (copy / ".vcstage" / "made-agents.json").write_bytes((first / ".vcstage" / "made-agents.json").read_bytes())
    assert agent_files.find_made(Place(HERE, "a@example.com", copy), 12, "pirate_shop") is None


WORK = {"kind": "make", "file": "pirate_shop", "space_id": 12, "platform_name": "pirate_shop_k3f9a2c7",
        "sent": RECORD["sent"], "mcp_id": 3, "tool_names": ["list_my_tools", "use_my_tool"],
        "agent_id": None, "app_id": None}


def test_half_done_work_is_changed_and_taken_out(tmp_path):
    place = Place(HERE, "a@example.com", tmp_path)
    assert agent_files.find_work(place, "pirate_shop") is None
    agent_files.put_work(place, WORK)
    agent_files.put_work(place, {**WORK, "file": "quiz"})
    agent_files.put_work(place, {**WORK, "agent_id": 104})

    found = agent_files.find_work(place, "pirate_shop")
    assert {**WORK, "agent_id": 104}.items() <= found.items()
    assert [work["file"] for work in agent_files.all_work(place)] == ["pirate_shop", "quiz"]
    assert agent_files.all_work(Place(HERE, "b@example.com", tmp_path)) == []

    agent_files.remove_work(place, "pirate_shop")
    assert [work["file"] for work in agent_files.all_work(place)] == ["quiz"]


def test_a_change_of_made_agents_keeps_what_vcstage_does_not_know(tmp_path):
    place = Place(HERE, "a@example.com", tmp_path)
    file = tmp_path / ".vcstage" / "made-agents.json"
    file.parent.mkdir()
    later = {"kind": "delete", "file": "quiz", "step": 2}
    file.write_text(json.dumps({"agents": [{"color": "red"}], "work": [later], "more": 1}), encoding="utf-8")
    agent_files.put_made(place, "pirate_shop", RECORD)
    saved = json.loads(file.read_text(encoding="utf-8"))
    assert (saved["agents"][0], saved["work"], saved["more"]) == ({"color": "red"}, [later], 1)
    entry = saved["agents"][1]
    assert (entry["base_url"], entry["account"], entry["folder"], entry["space_id"], entry["agent_id"], entry["file"]) == \
        (HERE, "a@example.com", os.path.abspath(tmp_path), 12, 104, "pirate_shop")


@pytest.mark.parametrize("text", ["{", "[]", '{"agents": {}, "work": []}', '{"agents": [], "work": [1]}'])
def test_a_broken_made_agents_file_is_empty_and_stays_as_bak(tmp_path, text):
    place = Place(HERE, "a@example.com", tmp_path)
    file = tmp_path / ".vcstage" / "made-agents.json"
    file.parent.mkdir()
    file.write_text(text, encoding="utf-8")
    assert agent_files.all_work(place) == [] and file.read_text(encoding="utf-8") == text
    agent_files.put_work(place, WORK)
    assert agent_files.find_work(place, "pirate_shop")
    assert (file.parent / "made-agents.json.bak").read_text(encoding="utf-8") == text


def test_a_locked_made_agents_file_is_not_the_same_as_an_empty_one(tmp_path, monkeypatch):
    """Else VCStage would forget half-done work and make a second agent."""
    place = Place(HERE, "a@example.com", tmp_path)
    agent_files.put_work(place, WORK)

    def refuse(_self):
        raise PermissionError(13, "Permission denied")
    monkeypatch.setattr(Path, "read_bytes", refuse)
    with pytest.raises(OSError):
        agent_files.find_work(place, "pirate_shop")


# --- .vcstage/chat.json


def test_the_chat_choice_counts_only_for_the_same_account_and_space(tmp_path):
    place = Place(HERE, "a@example.com", tmp_path)
    assert agent_files.read_chat(place, 12) is None
    agent_files.write_chat(place, 12, agent_id=104, app_id=76, name="海盜店長")
    file = tmp_path / ".vcstage" / "chat.json"
    assert json.loads(file.read_text(encoding="utf-8")) == {
        "base_url": HERE, "account": "a@example.com", "space_id": 12, "agent_id": 104, "app_id": 76, "name": "海盜店長"}
    assert agent_files.read_chat(place, 12)["agent_id"] == 104
    assert agent_files.read_chat(place, 13) is None
    assert agent_files.read_chat(Place(HERE, "b@example.com", tmp_path), 12) is None


@pytest.mark.parametrize("text", ["{", "[]", '{"base_url": "http://platform.test", "account": "a@example.com", "space_id": 12}'])
def test_a_broken_chat_choice_is_no_choice(tmp_path, text):
    place = Place(HERE, "a@example.com", tmp_path)
    (tmp_path / ".vcstage").mkdir()
    (tmp_path / ".vcstage" / "chat.json").write_text(text, encoding="utf-8")
    assert agent_files.read_chat(place, 12) is None


def test_a_new_chat_choice_keeps_the_other_fields(tmp_path):
    place = Place(HERE, "a@example.com", tmp_path)
    (tmp_path / ".vcstage").mkdir()
    (tmp_path / ".vcstage" / "chat.json").write_text('{"color": "red"}', encoding="utf-8")
    agent_files.write_chat(place, 12, agent_id=None, app_id=76, name="舊的")
    assert agent_files.read_chat(place, 12)["color"] == "red"


# --- which agents of the 名單 did this project make


def entry(name="海盜店長", app_id=76, **more):
    return {"name": name, "purpose": "", "app_id": app_id, "app_name": "x", **more}


@pytest.mark.parametrize("space_id, agent, made", [
    (12, entry(name="別的名字", agent_id=104, app_id=90), True),
    (12, entry(name="別的名字"), True),                    # an old list has no agent_id: the App counts
    (12, entry(agent_id=105), False),                       # the same name and App, but another agent
    (13, entry(agent_id=104), False),
    (13, entry(app_id=None), True),                         # no numbers after another Space: the name counts
    (13, entry(name="出題老師", app_id=None), False),
])
def test_an_agent_of_the_list_that_this_project_made(root, space_id, agent, made):
    put_record(root, RECORD)
    agents = {"space_id": space_id, "default": "", "agents": [agent]}
    assert agent_files.made_here(root, agents) == ({"pirate_shop": agent} if made else {})


def test_a_broken_record_still_counts_with_the_name_of_its_agent_file(root):
    put(root, GOOD)
    put_record(root, "{")
    agents = {"space_id": 12, "default": "", "agents": [entry(agent_id=104)]}
    assert list(agent_files.made_here(root, agents)) == ["pirate_shop"]
