"""一段文字的規則：有沒有內容、字數、語言、記號和名字。"""

import re
import unicodedata
from dataclasses import dataclass

import markup
from names import Names
from workspace import Problem

NONE = ("無", "沒有")
# 整段只有這些字時，是暫時的文字，不是內容。「尚未成功隊」不算。
PLACEHOLDER = re.compile(
    r"(還沒|還未|尚未|未)(有|取名|命名|決定|確定|想好|想到|填寫?|寫好?)?"
    r"|未定|暫定|待(定|補|填|寫|決定|確認|確定|命名|取名|補充)"
    r"|不知道|不確定|無|沒有|暫無|tbd|tba|todo|n/?a|none|untitled",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class TextRule:
    """一段文字的規則。"""

    label: str
    minimum: int = 0
    maximum: int = 0
    unit: str = "字"
    one_line: bool = False
    english: bool = False
    # 可以只寫「無」或「沒有」。
    may_be_none: bool = False
    # 海報算佔的寬度，不是算字。見 width()。
    by_width: bool = False
    # 中文的欄位也可以只有英文，例如「AI」和工具的名稱。
    may_be_english: bool = False
    # 很短的回答，「沒有」和「不確定」也是內容，例如判斷的兩條路。
    is_answer: bool = False

    @property
    def limits(self) -> str:
        if self.minimum <= 1:
            return f"最多 {self.maximum} {self.unit}"
        return f"要 {self.minimum}～{self.maximum} {self.unit}"


def bare(text: str) -> str:
    """拿掉前後的標點、記號和空白。只有標點時是空的。"""
    return re.sub(r"^[\W_]+|[\W_]+$", "", unicodedata.normalize("NFKC", text))


def is_placeholder(text: str) -> bool:
    """「還沒取名」或「???」這種暫時的文字。"""
    core = bare(text)
    return not core or PLACEHOLDER.fullmatch(core) is not None


def width(text: str) -> float:
    """佔幾個中文字的寬度。中文和中文標點是 1，英文字母、數字和空格是半個。"""
    return sum(
        1 if unicodedata.east_asian_width(char) in "WFA" else 0.5 for char in text
    )


def _measure(rule: TextRule, text: str) -> float:
    if not rule.by_width:
        return markup.count_words(text)
    return len(text) if rule.english else width(text)


def name_problems(names: Names, where: str, text: str, part: str = "") -> list[Problem]:
    """文字裡有沒有名字檔的名字。沒有 part 時，說是第幾段，空一行算下一段。"""
    found = names.find(text)
    if part:
        places = [part] if found else []
    else:
        starts = [m.start() for m in re.finditer(r"\S(?:.|\n(?!\n))*", text)]
        numbers = [sum(first <= start for first in starts) for start, _ in found]
        places = [f"第 {number} 段" for number in dict.fromkeys(numbers)]
    return [
        Problem(
            where,
            f"{place}有名字檔裡的名字",
            "學生自己改這一段，換成不寫名字的說法，例如「我們學校」。"
            "如果是一般的詞剛好包含名字，也換一個說法。",
        )
        for place in places
    ]


def rule_problems(
    rule: TextRule, where: str, text: str, part: str = ""
) -> list[Problem]:
    """一段文字的規則。一個檔案有好幾段時，part 說明是哪一段。"""
    if not text:
        return [
            Problem(where, f"{part}還沒有內容", f"寫好「{rule.label}」，再請學生確認。")
        ]
    allowed = rule.is_answer or (rule.may_be_none and bare(text) in NONE)
    if is_placeholder(text) and not allowed:
        return [
            Problem(
                where,
                f"{part or '這'}是暫時的文字「{text}」",
                f"寫好「{rule.label}」，再請學生確認。還沒決定就留空白。",
            )
        ]
    problems = [
        Problem(
            where,
            f"{part}不能用{mark}",
            "拿掉記號，只留下文字。"
            if rule.one_line
            else "改成一般的段落、「### 小標題」、清單或「**粗體**」。",
        )
        for mark in markup.unsupported(text)
    ]
    if rule.one_line:
        blocks = markup.parse(text)
        if len(text.splitlines()) > 1 or blocks[0].kind != "paragraph" or "**" in text:
            problems.append(
                Problem(
                    where,
                    f"{rule.label}只能寫一行，也不能加編號或記號",
                    "只留下一行文字。",
                )
            )
    count = _measure(rule, text)
    chinese = markup.count_chinese(text)
    if rule.english and chinese:
        problems.append(Problem(where, f"{part}英文裡有中文", "把中文的部分翻成英文。"))
    # 中文的段落裡可以有工具的英文名稱，但是中文至少要有一半。只有一行的不算比例。
    mostly_english = not rule.one_line and chinese * 2 < count
    needs_chinese = not rule.english and not rule.may_be_english
    if needs_chinese and (not chinese or (rule.maximum and mostly_english)):
        problems.append(
            Problem(
                where, f"{part}這一段要用中文寫", "把英文的部分改成中文，再請學生確認。"
            )
        )
    if rule.maximum and not rule.minimum <= count <= rule.maximum:
        change = (
            f"再加 {rule.minimum - count:g} {rule.unit}以上"
            if count < rule.minimum
            else f"刪掉 {count - rule.maximum:g} {rule.unit}以上"
        )
        if rule.by_width:
            change += (
                "（空格也算）"
                if rule.english
                else "（標點也算 1 個字，英文字母、數字和空格算半個字）"
            )
        problems.append(
            Problem(
                where,
                f"{part}現在 {count:g} {rule.unit}，{rule.limits}",
                f"{change}，再請學生確認。",
            )
        )
    return problems
