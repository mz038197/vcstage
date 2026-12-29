"""育秀盃要填的內容：範本、每一項的規則，以及讀進來時的檢查。"""

import re
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path

import markup
import poster_entry
from names import NAMES_FILE, NAMES_TEMPLATE, Names
from palettes import PALETTES
from picture_files import (
    MOCK_VALUES,
    PICTURES_FILE,
    Picture,
    find_picture,
    parse_pictures,
)
from poster_entry import Poster
from textrules import (
    NONE,
    TextRule,
    bare,
    is_placeholder,
    name_problems,
    rule_problems,
)
from workspace import (
    FOLDER_NAME,
    PICTURES,
    Problem,
    Unreadable,
    Workspace,
    confirmation_problem,
    parse_fields,
    read_text,
)

NAME = "育秀盃"
MAX_BYTES = 5_000_000
MAX_PAGES = 10
EMPTY = "（尚未填寫或尚未確認）"
MAX_DESCRIPTION_WORDS = 500

# 「文字」資料夾裡的每一段。
TEXTS = {
    "作品名稱_中文": TextRule("作品名稱（中文）", one_line=True),
    "作品名稱_英文": TextRule("作品名稱（英文）", one_line=True, english=True),
    "作品說明_中文": TextRule("作品說明介紹（中文）", 250, 300),
    "作品說明_英文": TextRule(
        "作品說明介紹（英文）", 120, 150, unit="個單字", english=True
    ),
    "作品動機": TextRule("作品動機", 200, 300),
    "執行計劃": TextRule("執行計劃（使用 AI 工具、執行方法）", 200, 300),
    "功能介紹": TextRule("功能介紹、系統架構、操作介面、規格說明", 400, 600),
    "預期結果": TextRule("預期結果、用途、影響、效益（含商業或服務模式）", 200, 300),
    "其它競賽": TextRule(
        "參與其它競賽、修改舊作說明（沒有就寫「無」）", may_be_none=True
    ),
}

INFO_FILE = "基本資料.md"
INFO_TEMPLATE = """\
# 育秀盃基本資料

<!--
這幾項由學生自己決定。
競賽編號：到育秀盃官網註冊後，主辦會寄到信箱。
舊作聲明：填「未使用」或「採用」。
  未使用：作品沒有使用團隊得過獎的作品。
  採用：作品採用團隊得過獎的作品，和舊作至少有 50% 不同。差異寫在「文字/其它競賽.md」。
配色：海報的顏色，填「晴空」（藍和黃）、「森林」（綠和珊瑚橘）或「暖陽」（金黃和深紫）。
-->

競賽編號：
隊伍名稱：
舊作聲明：
配色：
"""

INFO_FIXES = {
    "競賽編號": "學生到育秀盃官網註冊，再把信箱收到的編號填進來。編號只有英文字母、數字、「-」和「_」。",
    "隊伍名稱": "學生填自己的隊伍名稱。",
    "舊作聲明": "學生自己選，填「未使用」或「採用」。",
    "配色": f"學生選海報的顏色，填{'、'.join(f'「{name}」' for name in PALETTES)}其中一個。",
}
DECLARATIONS = {
    "未使用": "本專案開發之作品未使用團隊曾獲競賽獎勵之作品。",
    "採用": "本專案開發之作品採用團隊曾獲競賽獎勵之作品，至少應有 50% 差異，說明如上。",
}

# Coding Agent 寫的作品狀況。只用在最後的清單，不會讓檔案變成草稿。
STATUS_FILE = "作品狀況.md"
THEME_TITLE = "主題"
THEME_FITS = "符合"
THEME_MAY_NOT_FIT = "可能不符"
PLANNED_TITLE = "預計的功能"
STATUS_TEMPLATE = f"""\
# 作品狀況

<!-- 這個檔只用在最後的清單，不會放進文件，也不用確認。 -->

## {THEME_TITLE}
<!-- 作品和校園的「教、學、管」有沒有關係，寫「{THEME_FITS}」或「{THEME_MAY_NOT_FIT}」 -->

## {PLANNED_TITLE}
<!-- 還沒做好的功能，一行一個，用「- 」開頭。都做好了就寫「無」 -->
"""

# 每張圖片的欄位。
# 海報畫面的說明是「海報.md」的重點，所以沒有「說明」這一欄。
PICTURE_FIELDS = {
    "畫面1": ("檔案", "說明", "示意圖"),
    "畫面2": ("檔案", "說明", "示意圖"),
    "畫面3": ("檔案", "說明", "示意圖"),
    "作品圖1": ("檔案", "說明", "示意圖"),
    "作品圖2": ("檔案", "說明", "示意圖"),
    "海報畫面1": ("檔案", "示意圖"),
    "海報畫面2": ("檔案", "示意圖"),
}
# 以前學生要自己畫架構圖。現在小程式照「海報.md」畫，所以這一段不用了。
OLD_PICTURE = "架構圖"
# 要另外上傳的作品圖片，和它的檔名。
WORKS = {"作品圖1": "圖片1", "作品圖2": "圖片2"}
# 只放在海報上的兩張局部截圖。
POSTER_PICTURES = poster_entry.SCREENS
OPTIONAL_PICTURES = {"畫面2", "畫面3"}
# 學生看過圖片以後，用「看過」加標題確認，例如「看過畫面1」。
SEEN = "看過"


def templates() -> dict[str, str]:
    """init 要建立的檔案，檔名從「比賽文件」開始算。"""
    files = {
        INFO_FILE: INFO_TEMPLATE,
        PICTURES_FILE: _pictures_template(),
        poster_entry.FILE: poster_entry.template(),
        STATUS_FILE: STATUS_TEMPLATE,
    }
    for name, rule in TEXTS.items():
        limit = (
            f"，{rule.minimum}～{rule.maximum} {rule.unit}"
            if rule.maximum
            else "，只寫一行"
            if rule.one_line
            else ""
        )
        files[f"文字/{name}.md"] = f"<!-- {rule.label}{limit} -->\n"
    return {NAMES_FILE: NAMES_TEMPLATE} | {
        f"{NAME}/{file}": content for file, content in files.items()
    }


def _pictures_template() -> str:
    lines = [
        "# 育秀盃的圖片",
        "",
        "<!--",
        "先把圖片放進「比賽文件/圖片」，再把檔名寫在「檔案：」後面。",
        "示意圖：不是作品真的畫面就填「是」，真的截圖填「否」。",
        "畫面2 和畫面3 可以不填。",
        "海報畫面1 和海報畫面2：只放在海報上，用放大過的局部截圖，兩張內容不一樣。",
        "-->",
    ]
    for title, fields in PICTURE_FIELDS.items():
        lines += ["", f"## {title}", *(f"{name}：" for name in fields)]
    return "\n".join(lines) + "\n"


@dataclass
class Entry:
    """可以放進文件的內容。沒填、填錯或還沒確認的內容不在裡面，名字換成「（名字）」。"""

    info: dict[str, str] = field(default_factory=dict)
    texts: dict[str, str] = field(default_factory=dict)
    pictures: dict[str, Picture] = field(default_factory=dict)
    poster: Poster = field(default_factory=Poster)
    # 不影響交件的提醒。
    reminders: list[Problem] = field(default_factory=list)


def load(workspace: Workspace, names: Names) -> tuple[Entry, list[Problem]]:
    """讀全部的內容，並列出內容的所有問題。"""
    folder = workspace.root / NAME
    entry = Entry()
    problems = [*names.problems]
    problems += _load_info(folder, entry, names)
    problems += _load_texts(workspace, entry, names)
    problems += _load_pictures(workspace, entry, names)
    problems += _load_poster(workspace, entry, names)
    if (
        entry.info.get("舊作聲明") == "採用"
        and bare(entry.texts.get("其它競賽", "")) in NONE
    ):
        problems.append(
            Problem(
                "文字/其它競賽.md",
                "舊作聲明是「採用」，但這裡寫「無」",
                "寫出舊作的名稱、得過的獎，以及這次改了哪些地方。",
            )
        )
    return entry, problems


def _load_info(folder: Path, entry: Entry, names: Names) -> list[Problem]:
    try:
        text = read_text(folder / INFO_FILE)
    except Unreadable as error:
        return [error.at(INFO_FILE)]
    sections, problems = parse_fields(
        text, INFO_FILE, {"": tuple(INFO_FIXES)}, names.quote
    )
    fields = sections[""].fields if "" in sections else {}
    for name, fix in INFO_FIXES.items():
        value = unicodedata.normalize("NFKC", fields.get(name, ""))
        valid = {
            # 競賽編號會變成檔名，所以也擋掉「還沒拿到」這種暫時的文字。
            "競賽編號": re.fullmatch(r"(?=.*[0-9])[A-Za-z0-9_-]+", value),
            "隊伍名稱": value and not is_placeholder(value),
            "舊作聲明": value in DECLARATIONS,
            "配色": value in PALETTES,
        }[name]
        if not value:
            problems.append(Problem(INFO_FILE, f"還沒填「{name}」", fix))
        elif not valid:
            problems.append(
                Problem(INFO_FILE, f"{name}不能是「{names.quote(value)}」", fix)
            )
        elif found := name_problems(names, INFO_FILE, value, f"{name}："):
            problems += found
            # 競賽編號會變成檔名，所以有名字時不用它。
            if name == "隊伍名稱":
                entry.info[name] = names.mask(fields[name])
        else:
            entry.info[name] = fields[name] if name == "隊伍名稱" else value
    return problems


def content_problems(name: str, text: str, names: Names) -> list[Problem]:
    """一個可以確認的檔案，內容自己的規則。"""
    if name == "海報":
        return poster_entry.parse(text, names)[1]
    if name == "圖片說明":
        return _parse_pictures(text, names)[1]
    file = f"文字/{name}.md"
    return rule_problems(TEXTS[name], file, text) + name_problems(names, file, text)


def is_empty(name: str, text: str) -> bool:
    """一個可以確認的檔案，學生還沒有寫任何內容。"""
    if name in ("海報", "圖片說明"):
        # 標題和後面空白的「欄位：」是範本的，不是內容。
        text = re.sub(r"^\s*(#.*|[^：:\n]*[：:]\s*)$", "", text, flags=re.MULTILINE)
    return not text.strip()


def _load_poster(workspace: Workspace, entry: Entry, names: Names) -> list[Problem]:
    try:
        text = read_text(workspace.root / NAME / poster_entry.FILE)
    except Unreadable as error:
        return [error.at(poster_entry.FILE)]
    poster, problems = poster_entry.parse(text, names)
    if unconfirmed := confirmation_problem(
        workspace, NAME, "海報", poster_entry.FILE, text
    ):
        problems += unconfirmed
    else:
        entry.poster = poster
    return problems


def _load_texts(workspace: Workspace, entry: Entry, names: Names) -> list[Problem]:
    folder = workspace.root / NAME / "文字"
    problems = []
    contents = {}
    for name in TEXTS:
        try:
            text = read_text(folder / f"{name}.md")
        except Unreadable as error:
            problems.append(error.at(f"文字/{name}.md"))
            continue
        problems += content_problems(name, text, names)
        if not text:
            continue
        contents[name] = text
        if unconfirmed := confirmation_problem(
            workspace, NAME, name, f"文字/{name}.md", text
        ):
            problems += unconfirmed
        else:
            entry.texts[name] = names.mask(text)
    total = sum(
        markup.count_words(text)
        for name, text in contents.items()
        if name.startswith(("作品名稱", "作品說明"))
    )
    if total > MAX_DESCRIPTION_WORDS:
        problems.append(
            Problem(
                "文字",
                f"作品名稱和作品說明的中英文合計 {total}，不能超過 {MAX_DESCRIPTION_WORDS}",
                "縮短作品名稱或作品說明，再請學生確認。",
            )
        )
    return problems


# 舊的那一段，從標題到下一個標題。
OLD_SECTION = re.compile(rf"^\s*##\s*{OLD_PICTURE}\s*$(?:\n(?!\s*##).*)*", re.MULTILINE)


def _parse_pictures(
    text: str, names: Names
) -> tuple[dict[str, dict[str, str]], list[Problem]]:
    """每張圖片的欄位，沒有填的可以不放的圖片不在裡面。"""
    text = OLD_SECTION.sub("", text)

    def caption_problems(part: str, caption: str) -> list[Problem]:
        rule = TextRule(part, one_line=True)
        return rule_problems(rule, PICTURES_FILE, caption, part) + name_problems(
            names, PICTURES_FILE, caption, part
        )

    return parse_pictures(
        text, PICTURE_FIELDS, OPTIONAL_PICTURES, names, caption_problems
    )


def _load_pictures(workspace: Workspace, entry: Entry, names: Names) -> list[Problem]:
    try:
        text = read_text(workspace.root / NAME / PICTURES_FILE)
    except Unreadable as error:
        return [error.at(PICTURES_FILE)]
    parsed, problems = _parse_pictures(text, names)
    if OLD_SECTION.search(text):
        entry.reminders.append(
            Problem(
                PICTURES_FILE,
                f"「## {OLD_PICTURE}」這一段不用了",
                f"可以刪掉這一段，{OLD_PICTURE}的圖片也不用交。小程式會照「{poster_entry.FILE}」"
                "畫架構圖。刪掉以後，再請學生確認一次圖片說明。",
            )
        )
    pictures = {}
    for title, fields in parsed.items():
        found, picture = _load_picture(workspace, title, fields, names)
        problems += found
        if picture:
            pictures[title] = picture
    for titles, what in (
        (tuple(WORKS), "兩張作品圖"),
        (POSTER_PICTURES, "兩張海報畫面"),
    ):
        paths = [pictures[title].path for title in titles if title in pictures]
        if len(paths) == 2 and paths[0].read_bytes() == paths[1].read_bytes():
            problems.append(
                Problem(PICTURES_FILE, f"{what}是同一張", "選兩張不一樣的圖片。")
            )
    if unconfirmed := confirmation_problem(
        workspace, NAME, "圖片說明", PICTURES_FILE, text
    ):
        problems += unconfirmed
    else:
        entry.pictures = pictures
    return problems


def _load_picture(
    workspace: Workspace, title: str, fields: dict[str, str], names: Names
) -> tuple[list[Problem], Picture | None]:
    """圖片檔案的問題，和可以放進文件的圖片。欄位的問題在 _parse_pictures。"""
    if not fields.get("檔案"):
        return [], None
    path = find_picture(workspace, title, fields, names)
    if isinstance(path, Problem):
        return [path], None
    # 圖片換過以後，內容的指紋不同，要重新確認。
    seen = workspace.is_confirmed(_seen_key(title), path.read_bytes())
    # 第一次確認以前換過圖片時，小程式不知道，所以每一次都提醒。
    after_change = (
        "「示意圖」還對不對，再用 grid 看「海報.md」的重點"
        if title in POSTER_PICTURES
        else "「說明」和「示意圖」還對不對"
    )
    unseen = Problem(
        PICTURES_FILE,
        f"{title}：學生還沒確認看過這張圖片"
        if seen is None
        else f"{title}：確認以後又換過圖片",
        f"請學生打開「{FOLDER_NAME}/{PICTURES}」裡的這張圖片，看圖片裡有沒有學校、系所、"
        f"老師或組員的名字。換過圖片的話，也看{after_change}。都沒問題的話，"
        f"執行 check {NAME} --confirm {SEEN}{title}。",
    )
    problems = [] if seen else [unseen]
    mock = fields.get("示意圖")
    needed = PICTURE_FIELDS[title]
    if ("說明" in needed and not fields.get("說明")) or (
        "示意圖" in needed and mock not in MOCK_VALUES
    ):
        return problems, None
    # 還沒看過的圖片也放進草稿，學生才看得到版面。
    return problems, Picture(path, names.mask(fields.get("說明", "")), mock == "是")


def poster_screen(
    workspace: Workspace, title: str, names: Names
) -> tuple[Path | Problem, bool]:
    """海報畫面的圖片，還沒確認也可以。第二個值是「檔案」有沒有填。"""
    try:
        text = read_text(workspace.root / NAME / PICTURES_FILE)
    except Unreadable as error:
        return error.at(PICTURES_FILE), True
    fields = _parse_pictures(text, names)[0].get(title, {})
    return find_picture(workspace, title, fields, names), bool(fields.get("檔案"))


def _seen_key(title: str) -> str:
    return f"{NAME}/{SEEN}{title}"


def seen_picture(
    workspace: Workspace, title: str, names: Names
) -> tuple[str, bytes, str] | Problem:
    """學生看過的圖片：確認紀錄的名稱、圖片的內容和檔名。"""
    try:
        text = read_text(workspace.root / NAME / PICTURES_FILE)
    except Unreadable as error:
        return error.at(PICTURES_FILE)
    fields = _parse_pictures(text, names)[0].get(title, {})
    path = find_picture(workspace, title, fields, names)
    if isinstance(path, Problem):
        return path
    return _seen_key(title), path.read_bytes(), fields["檔案"]


def confirmable_files() -> dict[str, str]:
    """可以確認的名稱和它的檔案。"""
    return {name: f"文字/{name}.md" for name in TEXTS} | {
        "圖片說明": PICTURES_FILE,
        "海報": poster_entry.FILE,
    }
