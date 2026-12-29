"""最後的清單：還缺什麼、作品接下來要做什麼、之後的日期。"""

import re
from dataclasses import dataclass, field
from datetime import datetime

import markup
from names import Names
from workspace import Problem, Unreadable, Workspace, read_text
from yuxiu_entry import (
    NAME,
    PLANNED_TITLE,
    STATUS_FILE,
    THEME_FITS,
    THEME_MAY_NOT_FIT,
    THEME_TITLE,
    Entry,
)

FILE = "最後的清單.md"
DATES = [
    "2026-12-31 23:59：育秀盃初賽截止。截止前可以重新上傳。",
    "2027-02-16 23:59：育秀盃複賽截止，要交 1 分鐘內的作品影片。",
    "2027 年 4 月：育秀盃決賽，要現場操作成品。",
]


@dataclass
class Status:
    """「作品狀況.md」的內容。reminders 只提醒，不會讓檔案變成草稿。"""

    planned: list[str] | None = None  # None 是還沒寫
    reminders: list[Problem] = field(default_factory=list)


def load_status(workspace: Workspace, entry: Entry, names: Names) -> Status:
    status = Status(reminders=list(entry.reminders))

    def remind(what: str, fix: str) -> None:
        status.reminders.append(Problem(STATUS_FILE, what, fix))

    try:
        text = read_text(workspace.root / NAME / STATUS_FILE)
    except Unreadable as error:
        remind(error.what, error.fix)
        return status
    sections: dict[str, list[str]] = {THEME_TITLE: [], PLANNED_TITLE: []}
    title = ""
    # 「# 作品狀況」是整個檔案的標題，不用解析。
    text = re.sub(r"^#(?!#).*$", "", text, flags=re.MULTILINE)
    for block in markup.parse(text):
        content = markup.strip_bold(block.text).strip()
        if block.kind == "heading":
            title = content
            if title not in sections:
                remind(
                    f"不認得標題「{names.quote(title)}」",
                    f"標題只能用「## {THEME_TITLE}」和「## {PLANNED_TITLE}」。",
                )
        elif title in sections:
            sections[title] += content.splitlines()

    theme = "".join(sections[THEME_TITLE]).rstrip("。")
    choices = f"在「## {THEME_TITLE}」下面寫「{THEME_FITS}」或「{THEME_MAY_NOT_FIT}」。"
    if theme == THEME_MAY_NOT_FIT:
        remind(
            "主題可能不符",
            "育秀盃的題目是解決校園裡「教、學、管」的問題。可以調整方向，不改也能交件。",
        )
    elif not theme:
        remind("還沒寫主題合不合", choices)
    elif theme != THEME_FITS:
        remind(f"主題不能是「{names.quote(theme)}」", choices)

    planned = sections[PLANNED_TITLE]
    if planned:
        nothing = ("無", "沒有")
        status.planned = [
            names.quote(item) for item in planned if item.rstrip("。") not in nothing
        ]
    how = f"在「## {PLANNED_TITLE}」下面一行寫一個還沒做好的功能。都做好了就寫「無」。"
    if not planned:
        remind("還沒寫預計的功能", how)
    elif not status.planned and "預計" in entry.texts.get("功能介紹", ""):
        remind("這裡沒有預計的功能，但是「功能介紹」寫了「預計」", how)
    return status


def render(
    competition: str,
    problems: list[Problem],
    reminders: list[Problem],
    steps: list[str],
    dates: list[str],
    before_handing_in: str,
) -> str:
    """最後的清單。steps 是作品接下來要做的事，before_handing_in 是通過以後的提醒。"""
    now = datetime.now().astimezone().strftime("%Y-%m-%d %H:%M")
    state = (
        "草稿，還不能交件。改完下面的問題，再執行一次 make。"
        if problems
        else f"檢查全部通過。{before_handing_in}"
    )
    lines = [
        f"# {competition}最後的清單",
        "",
        f"狀態：{state}",
        "",
        f"小程式在 {now} 產生這張清單。每次執行 make 都會重寫。",
        "",
        "## 還缺什麼",
        "",
        *(numbered(problems) or ["沒有缺少的項目。"]),
    ]
    if reminders:
        lines += ["", "提醒（不影響交件）：", "", *numbered(reminders)]
    lines += ["", "## 作品接下來要做什麼", ""]
    lines += [f"- {step}" for step in steps] or ["目前沒有要做的項目。"]
    lines += ["", "## 之後的日期", "", *(f"- {date}" for date in dates)]
    return "\n".join(lines) + "\n"


def numbered(problems: list[Problem]) -> list[str]:
    return [f"{number}. {problem}" for number, problem in enumerate(problems, 1)]


def print_problems(problems: list[Problem]) -> None:
    print("\n".join(numbered(problems)))


def next_steps(entry: Entry, status: Status) -> list[str]:
    steps = [f"做好預計的功能：{item}" for item in status.planned or []]
    if status.planned is None:
        steps.append(f"在「{STATUS_FILE}」寫下還沒做好的功能")
    if mocks := [title for title, picture in entry.pictures.items() if picture.is_mock]:
        steps.append(f"把示意圖換成真的截圖：{'、'.join(mocks)}")
    if any("尚未測試" in text for text in entry.texts.values()):
        steps.append("找人試用作品，把真的結果寫進文件")
    return steps
