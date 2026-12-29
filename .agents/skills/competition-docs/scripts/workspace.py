"""「比賽文件」資料夾的格式：讀檔、解析、確認紀錄。兩個比賽共用。

格式的說明在 references/folder-format.md。
"""

import hashlib
import json
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from markup import strip_bold

FOLDER_NAME = "比賽文件"
PICTURES = "圖片"
OUTPUT = "產生的檔案"
CONFIRMATIONS = "確認紀錄.json"
GENERATED = "產生紀錄.json"

# 兩個比賽共用的檔案和它的範本。Coding Agent 寫內容，小程式只在缺少時建立。
ASSETS = Path(__file__).resolve().parents[1] / "assets"
SHARED_FILES = {"進度.md": "progress.md", "共用答案.md": "shared-answers.md"}

GITIGNORE_COMMENT = "# 這些檔案有學校和人的名字，不要放進 git"
GITIGNORE_RULES = ["名字檔*", "*.[pP][pP][tT][xX]"]


class Stop(Exception):
    """不能繼續執行。訊息直接給學生看。"""


class Unreadable(Exception):
    """一個文字檔讀不出內容。"""

    def __init__(self, what: str, fix: str) -> None:
        super().__init__(what)
        self.what = what
        self.fix = fix

    def at(self, where: str) -> "Problem":
        return Problem(where, self.what, self.fix)


@dataclass(frozen=True)
class Problem:
    """一項沒通過的檢查：在哪裡、怎麼了、要改什麼。"""

    where: str
    what: str
    fix: str

    def __str__(self) -> str:
        return f"[{self.where}] {self.what}\n   要改：{self.fix}"


@dataclass
class Section:
    """「## 標題」下面的欄位。"""

    fields: dict[str, str] = field(default_factory=dict)


def read_text(path: Path) -> str:
    """讀 UTF-8 文字檔，並拿掉 <!-- 說明 -->。檔案有問題時丟出 Unreadable。"""
    try:
        text = path.read_text("utf-8-sig")
    except FileNotFoundError:
        raise Unreadable(
            "找不到這個檔案",
            "再執行一次 init，它會補回缺少的檔案，不會改掉你寫的內容。",
        ) from None
    except UnicodeDecodeError:
        raise Unreadable(
            "這個檔案不是 UTF-8 編碼", "用編輯器另存新檔，編碼選 UTF-8。"
        ) from None
    text = re.sub(r"<!--.*?-->", "", text, flags=re.DOTALL)
    if "<!--" in text:
        raise Unreadable(
            "說明文字「<!--」後面少了「-->」",
            "在說明文字的最後補上「-->」，或把說明文字刪掉。",
        )
    return "\n".join(line.rstrip() for line in text.splitlines()).strip()


def parse_fields(
    text: str,
    where: str,
    allowed: dict[str, tuple[str, ...]],
    quote: Callable[[str], str],
) -> tuple[dict[str, Section], list[Problem]]:
    """解析「欄位：內容」。allowed 是每個「## 標題」可以有的欄位，沒有標題的用 ""。

    問題裡引用學生的文字時都經過 quote，才不會印出名字檔的名字。
    """
    sections: dict[str, Section] = {}
    problems: list[Problem] = []
    current: str | None = ""
    titles = _title_list([title for title in allowed if title])
    for line in text.splitlines():
        original = line
        line = strip_bold(line.strip())
        if not line or re.match(r"#(?!#)", line):
            continue
        if line.startswith("##"):
            title = re.sub(r"\s", "", line.lstrip("#"))
            current = title
            if title not in allowed:
                current = None  # 跳過整段，只說一次
                fix = f"標題只能用{titles}。" if titles else "刪掉這一段。"
                problems.append(Problem(where, f"不認得標題「{quote(title)}」", fix))
            elif title in sections:
                problems.append(
                    Problem(where, f"標題「{title}」出現兩次", "只留下一段。")
                )
            else:
                sections[title] = Section()
            continue
        if current is None:
            continue
        names = allowed.get(current, ())
        match = re.match(r"(?:[-*]\s+)?\s*([^：:]+?)\s*[：:]\s*(.*?)\s*$", line)
        place = f"{current}：" if current else ""
        if not match or match[1] not in names or "**" in line or "***" in original:
            options = "、".join(f"「{name}：」" for name in names)
            fix = (
                f"一行寫一個欄位，欄位只能是{options}。"
                if options
                else f"把這一行放到標題下面。標題可以用{titles}。"
            )
            problems.append(
                Problem(where, f"{place}看不懂這一行「{quote(line)}」", fix)
            )
            continue
        fields = sections.setdefault(current, Section()).fields
        name = match[1]
        if name in fields:
            problems.append(
                Problem(where, f"{place}欄位「{name}」出現兩次", "只留下一行。")
            )
            continue
        fields[name] = match[2]
    return sections, problems


def _title_list(titles: list[str]) -> str:
    """「## 部分1」到「## 部分6」這種只有號碼不同的標題合在一起說。"""
    groups: dict[str, list[str]] = {}
    for title in titles:
        groups.setdefault(re.sub(r"\d+$", "", title), []).append(title)
    return "、".join(
        f"「## {group[0]}」" + (f"到「## {group[-1]}」" if len(group) > 2 else "")
        if len(group) != 2
        else f"「## {group[0]}」、「## {group[1]}」"
        for group in groups.values()
    )


class Workspace:
    """學生專案裡的「比賽文件」資料夾。"""

    def __init__(self, project: Path) -> None:
        self.root = project / FOLDER_NAME

    def require(self, competition: str) -> None:
        if not (self.root / competition).is_dir():
            raise Stop(
                f"在現在的資料夾裡找不到「{FOLDER_NAME}/{competition}」。\n"
                f"請先到專案的資料夾，再執行 init {competition}。"
            )

    def create(
        self, competition: str, templates: dict[str, str], has_outputs: bool = True
    ) -> list[str]:
        """建立資料夾，只寫還沒有的檔案。回傳新建立的檔案。

        templates 是這個比賽的檔案，檔名從「比賽文件」開始算。
        has_outputs 是 False 時，這個比賽沒有「產生的檔案」資料夾。
        """
        shared = {
            name: (ASSETS / asset).read_text("utf-8")
            for name, asset in SHARED_FILES.items()
        }
        if self.root.exists() and not self.root.is_dir():
            raise Stop(f"已經有一個檔案叫「{FOLDER_NAME}」。請先把它改名，再執行一次。")
        folders = [self.root / PICTURES]
        if has_outputs:
            folders.append(self.root / competition / OUTPUT)
        for folder in folders:
            folder.mkdir(parents=True, exist_ok=True)
        self._protect_names()
        created = []
        for name, content in (shared | templates).items():
            path = self.root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            if not path.exists():
                path.write_text(content, "utf-8")
                created.append(name)
        return created

    def _protect_names(self) -> None:
        path = self.root / ".gitignore"
        # 用位元組讀和接在後面，學生原本的內容不管什麼編碼都不會變。
        old = path.read_bytes() if path.exists() else b""
        lines = {line.strip() for line in old.splitlines()}
        missing = [rule for rule in GITIGNORE_RULES if rule.encode() not in lines]
        if missing:
            start = "\n" if old and not old.endswith(b"\n") else ""
            text = start + "\n".join([GITIGNORE_COMMENT, *missing]) + "\n"
            with path.open("ab") as file:
                file.write(text.encode())

    # 確認紀錄：學生確認過的內容留下指紋，內容改了就不算確認過。

    def _confirmations(self) -> dict[str, dict[str, str]]:
        path = self.root / CONFIRMATIONS
        if not path.exists():
            return {}
        try:
            records = json.loads(path.read_text("utf-8"))
            if all(isinstance(r["指紋"], str) for r in records.values()):
                return records
        except (ValueError, AttributeError, KeyError, TypeError, RecursionError):
            pass
        raise Stop(
            f"「{FOLDER_NAME}/{CONFIRMATIONS}」壞掉了，這個檔只能由小程式寫。\n"
            "請刪掉它，再請學生重新確認每一段文字和每張圖片。"
        )

    def is_confirmed(self, key: str, content: bytes) -> bool | None:
        """True 是確認過，False 是確認後又改過，None 是沒有確認過。"""
        record = self._confirmations().get(key)
        return None if record is None else record["指紋"] == fingerprint(content)

    def confirm(self, contents: dict[str, bytes]) -> None:
        records = self._confirmations()
        now = datetime.now().astimezone().isoformat(timespec="seconds")
        for key, content in contents.items():
            records[key] = {"指紋": fingerprint(content), "確認時間": now}
        _write_json(self.root / CONFIRMATIONS, records)

    def write_outputs(
        self, competition: str, files: dict[str, bytes], old_checklist: Path
    ) -> list[Path]:
        """刪掉上一次產生的檔案和清單，再寫入新的，學生才不會交錯。

        只刪紀錄裡有的檔案，學生自己放的檔案不會動。名稱一樣時，什麼都不改就停下來。
        """
        folder = self.root / competition / OUTPUT
        folder.mkdir(exist_ok=True)
        record = self.root / GENERATED
        try:
            generated = dict(json.loads(record.read_text("utf-8")))
            names = generated.get(competition, [])
            old = {name for name in names if Path(name).name == name}
        except (OSError, ValueError, TypeError, RecursionError):
            generated, old = {}, set()
        # Windows 不分大小寫，所以比對時也不分。
        ours = {name.casefold() for name in old}
        wanted = {name.casefold() for name in files}
        taken = sorted(
            path.name
            for path in folder.iterdir()
            if path.name.casefold() in wanted - ours
        )
        if taken:
            raise Stop(
                f"「{FOLDER_NAME}/{competition}/{OUTPUT}」裡有不是小程式這次記錄的檔案，"
                f"名稱和要產生的檔案一樣：{'、'.join(taken)}。\n"
                "沒有改任何檔案。請學生先把它改名或移到別的資料夾，再執行一次。"
            )
        # 中途停下來時，不留下和檔案不合的舊清單。
        old_checklist.unlink(missing_ok=True)
        # 先記錄新舊兩邊的檔名。中途停下來時，下一次還是刪得到舊的檔案。
        _write_json(record, generated | {competition: sorted(old | set(files))})
        # 先刪再寫：Windows 不分大小寫，只改大小寫的競賽編號會是同一個檔案。
        for name in old - set(files):
            (folder / name).unlink(missing_ok=True)
        for name, content in files.items():
            (folder / name).write_bytes(content)
        _write_json(record, generated | {competition: sorted(files)})
        return [folder / name for name in files]


def _write_json(path: Path, content: object) -> None:
    temporary = path.with_suffix(".tmp")
    temporary.write_text(
        json.dumps(content, ensure_ascii=False, indent=2) + "\n", "utf-8"
    )
    temporary.replace(path)


def fingerprint(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def confirmation_problem(
    workspace: Workspace, competition: str, name: str, file: str, text: str
) -> list[Problem]:
    """學生確認過這個檔案的內容了嗎？name 是 --confirm 用的名稱。"""
    confirmed = workspace.is_confirmed(f"{competition}/{file}", text.encode())
    if confirmed:
        return []
    what = "學生還沒確認" if confirmed is None else "確認以後又改過"
    fix = f"請學生看過，同意後執行 check {competition} --confirm {name}。"
    return [Problem(file, what, fix)]
