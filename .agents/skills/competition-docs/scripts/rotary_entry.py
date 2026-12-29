"""扶輪盃要填的內容：範本、每一項的規則，以及讀進來時的檢查。

海報本來就要填學校，所以這裡不檢查名字檔。
"""

import re
from dataclasses import dataclass, field

import markup
from names import Names
from picture_files import (
    MOCK_VALUES,
    PICTURES_FILE,
    Picture,
    find_picture,
    parse_pictures,
)
from textrules import TextRule, rule_problems
from workspace import (
    Problem,
    Unreadable,
    Workspace,
    confirmation_problem,
    read_text,
)

NAME = "扶輪盃"

HIGHLIGHTS = "研究創新亮點"
HIGHLIGHT_COUNT = 3
HIGHLIGHT_MAXIMUM = 40
# 名稱和主辦範本的標題一樣，順序是範本的編號 1 到 5。
TEXTS = {
    "研究題目": TextRule("研究題目", 1, 30, one_line=True),
    "研究動機與目的": TextRule("研究動機與目的", 120, 180),
    "研究架構與方法": TextRule("研究架構與方法", 100, 150),
    HIGHLIGHTS: TextRule(HIGHLIGHTS),
    "研究成果展示": TextRule("研究成果展示", 1, 80),
}
# 圖片放在哪一個欄位。架構圖不是作品畫面，所以沒有「示意圖」這一欄。
PICTURE_FIELDS = {
    "架構圖": ("檔案", "說明"),
    "成果圖1": ("檔案", "說明", "示意圖"),
    "成果圖2": ("檔案", "說明", "示意圖"),
}
SECTION_PICTURES = {
    "研究架構與方法": ("架構圖",),
    "研究成果展示": ("成果圖1", "成果圖2"),
}
CAPTION_MAXIMUM = 30


@dataclass
class Entry:
    """可以放進海報的內容。沒填、填錯或還沒確認的內容不在裡面。"""

    texts: dict[str, str] = field(default_factory=dict)
    pictures: dict[str, Picture] = field(default_factory=dict)


def templates() -> dict[str, str]:
    """init 要建立的檔案，檔名從「比賽文件」開始算。"""
    files = {f"{NAME}/{PICTURES_FILE}": _pictures_template()}
    for name, rule in TEXTS.items():
        if name == HIGHLIGHTS:
            limit = (
                f"{HIGHLIGHT_COUNT} 點，每點 {HIGHLIGHT_MAXIMUM} 字內。"
                "一行寫一點，前面寫「1. 」、「2. 」、「3. 」"
            )
        elif rule.one_line:
            limit = f"{rule.maximum} 字內，只寫一行"
        elif rule.minimum > 1:
            limit = f"{rule.minimum}～{rule.maximum} 字"
        else:
            limit = f"{rule.maximum} 字內"
        files[f"{NAME}/{_text_file(name)}"] = f"<!-- {name}，{limit} -->\n"
    return files


def _text_file(name: str) -> str:
    return f"文字/{name}.md"


def _pictures_template() -> str:
    lines = [
        "# 扶輪盃的圖片",
        "",
        "<!--",
        "先把圖片放進「比賽文件/圖片」，再把檔名寫在「檔案：」後面。",
        f"說明：用一句話說明圖片裡有什麼，{CAPTION_MAXIMUM} 字內。會放在圖片下面。",
        "示意圖：不是作品真的畫面就填「是」，真的截圖填「否」。",
        "-->",
    ]
    for title, fields in PICTURE_FIELDS.items():
        lines += ["", f"## {title}", *(f"{name}：" for name in fields)]
    return "\n".join(lines) + "\n"


def confirmable_files() -> dict[str, str]:
    """可以確認的名稱和它的檔案。"""
    return {name: _text_file(name) for name in TEXTS} | {"圖片說明": PICTURES_FILE}


def content_problems(name: str, text: str, names: Names) -> list[Problem]:
    """一個可以確認的檔案，內容自己的規則。"""
    if name == "圖片說明":
        return _parse_pictures(text, names)[1]
    file = _text_file(name)
    problems = rule_problems(TEXTS[name], file, text)
    if name == HIGHLIGHTS and not problems:
        return _highlight_problems(file, text)
    return problems


def is_empty(name: str, text: str) -> bool:
    """一個可以確認的檔案，學生還沒有寫任何內容。"""
    if name == "圖片說明":
        # 標題和後面空白的「欄位：」是範本的，不是內容。
        text = re.sub(r"^\s*(#.*|[^：:\n]*[：:]\s*)$", "", text, flags=re.MULTILINE)
    return not text.strip()


def _highlight_problems(file: str, text: str) -> list[Problem]:
    blocks = markup.parse(text)
    if len(blocks) != HIGHLIGHT_COUNT or any(
        block.kind not in ("bullet", "number") for block in blocks
    ):
        return [
            Problem(
                file,
                f"要剛好 {HIGHLIGHT_COUNT} 點",
                "一行寫一點，前面寫「1. 」、「2. 」、「3. 」，不加其他文字。",
            )
        ]
    problems = []
    for number, block in enumerate(blocks, 1):
        label = f"亮點{number}"
        rule = TextRule(label, 1, HIGHLIGHT_MAXIMUM, one_line=True)
        problems += rule_problems(rule, file, block.text, f"{label}：")
    return problems


def _parse_pictures(
    text: str, names: Names
) -> tuple[dict[str, dict[str, str]], list[Problem]]:
    def caption_problems(part: str, caption: str) -> list[Problem]:
        rule = TextRule(part, 1, CAPTION_MAXIMUM, one_line=True)
        return rule_problems(rule, PICTURES_FILE, caption, f"{part}：")

    return parse_pictures(text, PICTURE_FIELDS, set(), names, caption_problems)


def load(workspace: Workspace, names: Names) -> tuple[Entry, list[Problem]]:
    """讀全部的內容，並列出內容的所有問題。"""
    entry = Entry()
    problems = []
    for name, file in confirmable_files().items():
        try:
            text = read_text(workspace.root / NAME / file)
        except Unreadable as error:
            problems.append(error.at(file))
            continue
        problems += content_problems(name, text, names)
        if name == "圖片說明":
            found, pictures = _load_pictures(workspace, text, names)
            problems += found
        elif not text:
            continue
        if unconfirmed := confirmation_problem(workspace, NAME, name, file, text):
            problems += unconfirmed
        elif name == "圖片說明":
            entry.pictures = pictures
        else:
            entry.texts[name] = text
    return entry, problems


def _load_pictures(
    workspace: Workspace, text: str, names: Names
) -> tuple[list[Problem], dict[str, Picture]]:
    """圖片檔案的問題，和可以放進海報的圖片。欄位的問題在 _parse_pictures。"""
    problems = []
    pictures = {}
    for title, fields in _parse_pictures(text, names)[0].items():
        if not fields.get("檔案"):
            continue
        path = find_picture(workspace, title, fields, names)
        if isinstance(path, Problem):
            problems.append(path)
            continue
        mock = fields.get("示意圖")
        needs_mock = "示意圖" in PICTURE_FIELDS[title]
        if fields.get("說明") and (mock in MOCK_VALUES or not needs_mock):
            pictures[title] = Picture(path, fields["說明"], mock == "是")
    results = [pictures[t].path for t in ("成果圖1", "成果圖2") if t in pictures]
    if len(results) == 2 and results[0] == results[1]:
        problems.append(
            Problem(PICTURES_FILE, "兩張成果圖是同一張", "選兩張不一樣的圖片。")
        )
    return problems, pictures
