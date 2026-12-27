"""The forms of a SKILL.md (docs/adr/0019): how a description can look, always: true, and why a Skill is broken.
What the agent gets goes through the HTTP entries of VCStage, as in test_peas_skills.py. The reasons come from
peas_skills.read(), the only entry of the reader. test_peas_skills_window.py tests them in the window."""

import os
import subprocess

import pytest
from fake_router import router  # noqa: F401 (a fixture)
from peas_project import peas  # noqa: F401 (a fixture)
from test_peas_computer import link
from test_peas_skills import ask, got, write  # noqa: F401 (ask is a fixture)

from shell import peas_skills

SECRET = "只有壞掉的 Skill 才有這一句"


def put(project, name, content):
    """A SKILL.md with exactly these bytes."""
    folder = project.root / ".peas" / "skills" / name
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "SKILL.md").write_bytes(content if isinstance(content, bytes) else content.encode())
    return folder


# --- the forms of a description

# name: (the front matter, the description that the agent gets)
FORMS = {
    "plain": ("description: 檢查訂單", "檢查訂單"),
    "colons": ("description: Use when: 有訂單, 例如: 三份 http://a.b/c", "Use when: 有訂單, 例如: 三份 http://a.b/c"),
    "comment": ("description: 檢查訂單 # 給自己看的", "檢查訂單"),
    "hash-in-word": ("description: 檢查C#和第#3張", "檢查C#和第#3張"),
    "goes-on": ("description: 第一行\n  第二行\n    third\n  line\nname: x", "第一行 第二行 third line"),
    "goes-on-after-blank": ("description: 第一段\n\n  第二段", "第一段\n  第二段"),
    "goes-on-comment": ("description: 第一行\n  第二行 # 給自己看的\nname: x", "第一行 第二行"),
    "next-line": ("description:\n  檢查訂單\n  再回答", "檢查訂單 再回答"),
    "next-line-comment": ("description: # 給自己看的\n  檢查訂單", "檢查訂單"),
    "next-line-after-comment": ("description:\n# 給自己看的\n  檢查訂單", "檢查訂單"),
    "next-line-quoted": ("description:\n  \"檢查訂單\"", "檢查訂單"),
    "starts-with-sign": ("description: [重要] 檢查訂單", "[重要] 檢查訂單"),
    "starts-with-stars": ("description: **重要** 檢查訂單", "**重要** 檢查訂單"),
    "not-a-block": ("description: > 10 元的訂單", "> 10 元的訂單"),
    "space-before-colon": ("description : 檢查訂單", "檢查訂單"),
    "quoted-key": ('"description": 檢查訂單', "檢查訂單"),
    "tab": ("description:\t檢查訂單\t", "檢查訂單"),
    "after-others": ("name: x\nmetadata:\n  description: 不是這個\nnote: |\n  description: 也不是\ndescription: 檢查訂單",
                     "檢查訂單"),
    "comment-line-after": ("description: 檢查訂單\n# 給自己看的\nname: x", "檢查訂單"),

    "double": ('description: "檢查: 訂單 # 1"', "檢查: 訂單 # 1"),
    "double-escapes": (r'description: "說 \"好\" \\ \u8a02\x41\U0001F600\/"', '說 "好" \\ 訂A\U0001F600/'),
    "double-new-line": (r'description: "一\n二"', "一\n  二"),
    "double-pair": (r'description: "\ud83d\ude00好"', "\U0001F600好"),
    "double-half-letter": (r'description: "\ud83d好"', "\ufffd好"),
    "double-other-escape": (r'description: "C:\課堂"', "C:\\課堂"),
    "double-lines": ('description: "第一行  \n  第二行\n\n  third \\\n  line"', "第一行 第二行\n  third line"),
    "double-comment": ('description: "檢查訂單" # 給自己看的', "檢查訂單"),
    "single": ("description: '檢查: 訂單 # 1'", "檢查: 訂單 # 1"),
    "single-escapes": (r"description: 'it''s \n'", r"it's \n"),
    "single-lines": ("description: '第一行\n  第二行'  # 給自己看的", "第一行 第二行"),

    "folded": ("description: >\n  第一行\n  第二行\nname: x", "第一行 第二行"),
    "folded-blank": ("description: >\n  第一段\n  還是\n\n  第二段\n\n\n  第三段", "第一段 還是\n  第二段\n  \n  第三段"),
    "folded-deeper": ("description: >\n  步驟\n    - 一\n    - 二\n  完", "步驟\n    - 一\n    - 二\n  完"),
    "folded-minus": ("description: >-\n  第一行\n  第二行\n\nname: x", "第一行 第二行"),
    "folded-plus": ("description: >+\n  第一行\n  第二行\n\nname: x", "第一行 第二行"),
    "literal": ("description: |\n  第一行\n  第二行", "第一行\n  第二行"),
    "literal-minus": ("description: |-\n  第一行\n  第二行", "第一行\n  第二行"),
    "literal-plus": ("description: |+\n  第一行\n  第二行\n\n", "第一行\n  第二行"),
    "literal-blank": ("description: |\n\n  第一段\n\n  第二段", "第一段\n  \n  第二段"),
    "literal-signs": ("description: |\n  a: \"b\" # c\n  ---\n  \\n", "a: \"b\" # c\n  ---\n  \\n"),
    "literal-indent": ("description: |2\n  第一行\n    第二行", "第一行\n    第二行"),
    "indent-then-minus": ("description: >2-\n  第一行\n  第二行", "第一行 第二行"),
    "minus-then-indent": ("description: |-1\n 第一行\n  第二行", "第一行\n   第二行"),
    "block-comment": ("description: > # 給自己看的\n  第一行\n  第二行\n # 也是\nname: x", "第一行 第二行"),
    "block-next-line": ("description:\n  >\n  第一行\n  第二行", "第一行 第二行"),
}


def line_of(name, description):
    return f"- {name}：{description}（.peas/skills/{name}/SKILL.md）"


@pytest.mark.parametrize("ends", ["\n", "\r\n", "\r"], ids=["LF", "CRLF", "CR"])
@pytest.mark.parametrize("start", ["", "\ufeff"], ids=["", "BOM"])
def test_the_agent_gets_the_complete_description_of_each_form(peas, start, ends):  # noqa: F811
    for name, (front, _) in FORMS.items():
        put(peas, name, f"{start}---\n{front}\n---\n全文\n".replace("\n", ends))
    said = got(peas)["instructions"] + "\n"
    wrong = [name for name, (_, description) in FORMS.items() if line_of(name, description) + "\n" not in said]
    assert not wrong, said
    assert "給自己看的" not in said and "不是這個" not in said and "全文\n" not in said


# --- always: true


@pytest.mark.parametrize("way", ["chat", "page"])
@pytest.mark.parametrize("always", ["true", "True", '"true"', "'true'", "true # 每次", "\n  true"])
def test_the_full_text_of_an_always_skill_is_in_each_message(peas, always, way):  # noqa: F811
    text = f"---\ndescription: 店裡的規則\nalways: {always}\n---\n\n# 規則\n\n---\n先問好。\n看 prices.md。\n"
    put(peas, "house-rules", text.replace("\n", "\r\n"))
    put(peas, "check-order", "---\ndescription: 檢查訂單\n---\n1. 看數量。\n")
    for _ in range(2):
        start = got(peas, way)
        said = start["instructions"]
        assert "# 規則\n\n---\n先問好。\n看 prices.md。" in said   # all of it, with its own ---
        assert "house-rules" in said and ".peas/skills/house-rules/SKILL.md" in said
        assert "always:" not in said and "description:" not in said   # not the front matter
        assert line_of("house-rules", "店裡的規則") not in said   # nothing to read first
        assert line_of("check-order", "檢查訂單") in said and "1. 看數量。" not in said
        assert start["builtin_tools"] == ["read_file"]


@pytest.mark.parametrize("always", ["false", '"false"', "", "yes", '"true'])
def test_another_value_of_always_is_not_always(peas, always):  # noqa: F811
    put(peas, "check-order", f"---\ndescription: 檢查訂單\nalways: {always}\n---\n1. 看數量。\n")
    said = got(peas)["instructions"]
    assert line_of("check-order", "檢查訂單") in said and "1. 看數量。" not in said


def test_the_agent_reads_the_other_files_of_an_always_skill(ask):
    put(ask, "check-order", "---\ndescription: 檢查訂單\nalways: true\n---\n看 prices.md。\n")
    assert ask("read_file", write(ask.root, ".peas/skills/check-order/prices.md")) == "可以"


# --- a small rule: it is only in peas_skills._skill()


@pytest.mark.parametrize("always", ["false", "true"])
def test_a_skill_with_disable_model_invocation_works_as_the_others(peas, always):  # noqa: F811
    """Vans did not decide this rule himself (VC-663), so it can change."""
    put(peas, "check-order", f"---\ndescription: 檢查訂單\ndisable-model-invocation: true\nalways: {always}\n---\n1. 看數量。\n")
    start = got(peas)
    assert ".peas/skills/check-order/SKILL.md" in start["instructions"] and start["builtin_tools"] == ["read_file"]
    assert ("1. 看數量。" in start["instructions"]) == (always == "true")
    assert peas_skills.read(peas.root).unusable == []


# --- broken Skills. Each one would be an always: true Skill, so its text would go to the agent at once


FULL = f"---\ndescription: {SECRET}\nalways: true\n---\n{SECRET}\n"
KEY = "-----BEGIN RSA PRIVATE KEY-----"


def content(text):
    return lambda project: put(project, "broken", text)


def no_file(project):
    (put(project, "broken", FULL) / "SKILL.md").rename(project.root / ".peas" / "skills" / "broken" / "README.md")


def a_folder(project):
    no_file(project)
    (project.root / ".peas" / "skills" / "broken" / "SKILL.md").mkdir()


def closed(project):
    """A file that this user cannot open."""
    file = put(project, "broken", FULL) / "SKILL.md"
    if os.name == "nt":
        subprocess.run(["icacls", str(file), "/deny", "*S-1-1-0:(RD)"], check=True, capture_output=True)
    else:
        file.chmod(0)


def link_to(target, text=FULL):
    def make(project):
        skills = project.root / ".peas" / "skills"
        skills.mkdir(parents=True, exist_ok=True)
        far = project.root / target
        far.mkdir(parents=True)
        if text:
            (far / "SKILL.md").write_text(text, encoding="utf-8")
        link(skills / "broken", far)
    return make


def link_to_nothing(project):
    link_to("far")(project)
    (project.root / "far" / "SKILL.md").unlink()
    (project.root / "far").rmdir()


NO_FILE, CANNOT_OPEN = "資料夾裡沒有 SKILL.md", "打不開 SKILL.md"
HAS_KEY, NOT_UTF8 = "SKILL.md 裡有私密金鑰，請把它拿掉", "SKILL.md 不是 UTF-8，請用 UTF-8 重新存檔"
NO_DESCRIPTION = "SKILL.md 開頭沒有說明（description）"
NOT_CLEAR = "看不懂 SKILL.md 的說明（description），請檢查引號和縮排"
LINK_OUT = "連到 .peas/skills/ 外面"

BROKEN = {
    "no file": (no_file, NO_FILE), "a folder": (a_folder, NO_FILE),
    "closed": (closed, CANNOT_OPEN),
    "private key": (content(f"{FULL}{KEY}\n"), HAS_KEY),
    "private key in the front matter": (content(f"---\nnote: {KEY}\n{FULL[4:]}"), HAS_KEY),
    "Big5": (content(FULL.encode("big5")), NOT_UTF8), "UTF-16": (content(FULL.encode("utf-16")), NOT_UTF8),
    "empty file": (content(""), NO_DESCRIPTION), "no front matter": (content(SECRET), NO_DESCRIPTION),
    "no end": (content(f"---\ndescription: {SECRET}\nalways: true\n"), NO_DESCRIPTION),
    "no description": (content(f"---\nalways: true\n---\n{SECRET}"), NO_DESCRIPTION),
    **{f"description: {form!r}": (content(f"---\ndescription:{form}\nalways: true\n---\n{SECRET}"), NO_DESCRIPTION)
       for form in ("", " ", ' ""', " ''", " ' '", " >", " |\n\n", " # x", " ~", " null", " \u3000")},
    **{f"not clear: {form!r}": (content(f"---\ndescription: {form}\nalways: true\n---\n{SECRET}"), NOT_CLEAR)
       for form in ('"一', "'一", '"一" 二', r'"\U99999999"', "一\n二", "|\n二",
                    "|\n   一\n  二", "|\n\t一", "一 # 二\n  三", "一\n# 二\n  三", ">\n  一\n# 二\n  三",
                    '"一\n二"')},
    "a link into the project": (link_to("far"), LINK_OUT), "a link out of the project": (link_to("../far"), LINK_OUT),
    "a link to .vcstage": (link_to(".vcstage/far"), LINK_OUT), "a link without a SKILL.md": (link_to("far", ""), LINK_OUT),
    "a link to nothing": (link_to_nothing, LINK_OUT),
}


@pytest.mark.parametrize("make, reason", BROKEN.values(), ids=BROKEN)
def test_a_broken_skill_has_its_reason_and_the_agent_gets_nothing_of_it(peas, make, reason):  # noqa: F811
    make(peas)
    assert [(one.name, one.reason) for one in peas_skills.read(peas.root).unusable] == [("broken", reason)]
    for way in ("chat", "page"):   # alone: as without a Skill
        start = got(peas, way)
        assert start["instructions"] == "你的名字：船長\n你的用途：開船\n\n你是一位船長。"
        assert start["builtin_tools"] == []
    put(peas, "a-good-one", "---\ndescription: 好的\n---\n")
    put(peas, "z-good-one", "---\ndescription: 規則\nalways: true\n---\n先問好。")
    assert peas.say("你好") == [{"delta": "你說："}, {"delta": "你好"}, {"done": True}]   # no notice
    for way in ("chat", "page"):
        start = got(peas, way)
        said = start["instructions"]
        assert line_of("a-good-one", "好的") in said and "先問好。" in said and start["builtin_tools"] == ["read_file"]
        assert not any(part in said for part in ("broken", SECRET, KEY, reason))


# --- too long: peas-agent-core refuses each message when its system prompt and the message have more than 50,000 characters

TOO_LONG = "每則訊息要帶的字超過 20,000 字，請改短，或拿掉 always: true"
TOO_LONG_TOGETHER = "和前面的 Skill 加起來超過 40,000 字，請改短，或拿掉 always: true"


def always(length):
    return f"---\ndescription: 規則\nalways: true\n---\n{'字' * length}\n"


def unusable(project):
    return [(one.name, one.reason) for one in peas_skills.read(project.root).unusable]


@pytest.mark.parametrize("make", [always, lambda length: f"---\ndescription: {'字' * length}\n---\n"], ids=["always", "description"])
def test_a_skill_with_too_much_text_for_each_message_is_broken(peas, make):  # noqa: F811
    put(peas, "long", make(20_000))
    assert unusable(peas) == [] and "字" * 20_000 in got(peas)["instructions"]
    put(peas, "long", make(20_001))
    assert unusable(peas) == [("long", TOO_LONG)]
    put(peas, "z-good-one", "---\ndescription: 好的\n---\n")
    said = got(peas)["instructions"]
    assert line_of("z-good-one", "好的") in said and "字字" not in said


def test_the_full_text_can_be_long_when_the_agent_reads_it_itself(peas):  # noqa: F811
    put(peas, "long", always(60_000).replace("always: true", "always: false"))
    assert unusable(peas) == []


def test_a_skill_that_is_too_much_together_with_the_ones_before_is_broken(peas):  # noqa: F811
    for name in ("a", "b"):
        put(peas, name, always(20_000 - len("規則")))
    put(peas, "c", always(5))
    put(peas, "d", "---\ndescription: 好的\n---\n")   # it still has room
    assert unusable(peas) == [("c", TOO_LONG_TOGETHER)]
    assert len(got(peas)["instructions"]) < 41_000 and line_of("d", "好的") in got(peas)["instructions"]


def test_a_link_in_the_folder_is_no_link_out(peas):  # noqa: F811
    link(peas.root / ".peas" / "skills" / "other", put(peas, "check-order", "---\ndescription: 檢查訂單\n---\n"))
    said = got(peas)["instructions"]
    assert line_of("other", "檢查訂單") in said and line_of("check-order", "檢查訂單") in said
    assert peas_skills.read(peas.root).unusable == []
