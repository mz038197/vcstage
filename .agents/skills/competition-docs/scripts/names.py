"""名字檔：找出文字裡的名字，也讓訊息和小程式寫的檔案不印出名字。"""

import re
import unicodedata
from dataclasses import dataclass
from pathlib import Path

from workspace import Problem, Unreadable, read_text

NAMES_FILE = "名字檔.txt"
# 每一行說明都自己結束，學生才不會不小心把名字寫進說明裡。
NAMES_TEMPLATE = """\
<!-- 這個檔由學生自己寫，不進 git，Coding Agent 不讀。 -->
<!-- 寫下不能出現在育秀盃文件裡的名字：學校、系所、老師和每一位組員。 -->
<!-- 一行只寫一個名字，前面不加「老師：」。寫全名，至少 2 個字。 -->
<!-- 學校的簡稱和英文名稱、每個人的英文名字，也各寫一行。 -->
<!-- 從下一行開始寫： -->
"""
HIDDEN = "（名字）"
HIDDEN_ALL = "（名字檔有問題，先不顯示）"
MINIMUM = 2

# 比對時跳過的字：Markdown 記號、連字號、間隔號、句點、撇號和引號。
SKIPPED = set("*_~`#>\\|-‐‑‒–.'’·•‧・\"")
# 也跳過這些種類的字：重音、看不見的控制字元、空白、括號和成對的引號。
SKIPPED_KINDS = ("M", "C", "Z", "Ps", "Pe", "Pi", "Pf")
LABEL = re.compile(r"\s*(?:\d{1,3}[.)、]|[-*+•]\s)\s*")
SEPARATORS = re.compile(r"[:：、,，;；/／()（）【】「」]")
# 學生可能寫「老師：」或把「老師」單獨寫一行。這些詞不是名字，不然文件裡每個「老師」都會被找到。
LABELS = {
    *("學校", "校名", "系所", "科系", "科別", "班級", "老師", "指導老師", "指導教師"),
    *("教師", "組員", "組長", "隊員", "隊長", "成員", "作者", "學生", "姓名", "名字"),
}
CHINESE_WORDS = re.compile(r"(?<=[\u3400-\u9fff]{2})\s+(?=[\u3400-\u9fff]{2})")


@dataclass(frozen=True)
class Name:
    folded: str
    # 很短的英文名字中間有空白時不算，不然「in a」會變成「Ina」。
    tight: bool


class Names:
    """名字檔的內容。problems 是名字檔自己的問題，有問題就只能產生草稿。"""

    def __init__(self, folder: Path) -> None:
        self.problems: list[Problem] = []
        self._names: list[Name] = []
        self._readable = False
        try:
            text = read_text(folder / NAMES_FILE)
        except Unreadable as error:
            self.problems.append(error.at(NAMES_FILE))
            # 找不到檔案時沒有名字要藏；讀不出來時，不知道哪些是名字。
            self._readable = not (folder / NAMES_FILE).exists()
            return
        except OSError:
            self.problems.append(
                Problem(
                    NAMES_FILE,
                    "打不開這個檔案",
                    "先關掉正在使用它的程式，再執行一次。",
                )
            )
            return
        self._readable = True
        self._parse(text)

    def _parse(self, text: str) -> None:
        lines = [line for line in text.splitlines() if line.strip()]
        if not lines:
            self.problems.append(
                Problem(
                    NAMES_FILE,
                    "還沒有名字",
                    "學生自己打開這個檔案，在說明的下面寫學校、系所、老師和組員的名字，一行一個。",
                )
            )
        for number, line in enumerate(lines, 1):
            line = LABEL.sub("", line, count=1) if LABEL.match(line) else line
            parts = [
                part
                for piece in SEPARATORS.split(line)
                for part in CHINESE_WORDS.split(piece)
                if part.strip()
            ]
            if len(parts) > 1:
                self.problems.append(
                    Problem(
                        NAMES_FILE,
                        f"第 {number} 行不只一個名字",
                        "一行只寫一個名字，不加「老師：」這種標題，也不加括號和標點。",
                    )
                )
            parts = [part for part in parts if _fold(part)[0] not in {"", *LABELS}]
            shortest = min((len(_fold(part)[0]) for part in parts), default=0)
            if not parts:
                self.problems.append(
                    Problem(
                        NAMES_FILE,
                        f"第 {number} 行沒有名字",
                        "刪掉這一行，或寫一個名字。",
                    )
                )
            elif shortest < MINIMUM:
                self.problems.append(
                    Problem(
                        NAMES_FILE,
                        f"第 {number} 行只有 {shortest} 個字，不能檢查",
                        f"寫全名，至少 {MINIMUM} 個字，或刪掉這一行。",
                    )
                )
            for part in parts:
                folded = _fold(part)[0]
                tight = len(folded) < 4 and folded.isascii()
                self._names.append(
                    Name(folded, tight and not re.search(r"\S\s+\S", part))
                )

    def find(self, text: str) -> list[tuple[int, int]]:
        """名字在 text 裡的開始和結束位置，只有 1 個字的名字不算。"""
        return self._find(text, MINIMUM)

    def _find(self, text: str, minimum: int) -> list[tuple[int, int]]:
        folded, places = _fold(text)
        found = []
        for name in self._names:
            if len(name.folded) < minimum:
                continue
            index = folded.find(name.folded)
            while index >= 0:
                start = places[index]
                end = places[index + len(name.folded) - 1] + 1
                words = len(text[start:end].split())
                if not (
                    _is_inside_word(text, start)
                    # 「NTUs」是 NTU 加上字尾。
                    or (
                        _is_inside_word(text, end)
                        and not (text[start:end].isupper() and text[end].islower())
                    )
                    # 「S B H S」這樣每個字母都分開時，還是名字。
                    or (name.tight and words not in (1, len(name.folded)))
                ):
                    found.append((start, end))
                index = folded.find(name.folded, index + 1)
        return sorted(found)

    def mask(self, text: str) -> str:
        """把 text 裡的名字換成「（名字）」。"""
        result = ""
        position = 0
        for start, end in self._find(text, 1):
            if start >= position:
                result += text[position:start] + HIDDEN
            position = max(position, end)
        return result + text[position:]

    def quote(self, text: str) -> str:
        """訊息要引用學生的文字時用。名字檔讀不出來時，全部不顯示。"""
        return self.mask(text) if self._readable else HIDDEN_ALL


def _fold(text: str) -> tuple[str, list[int]]:
    """統一全形半形、大小寫和重音，拿掉空白和記號。也回傳每個字原本的位置。"""
    folded = []
    places = []
    for place, original in enumerate(text):
        for char in unicodedata.normalize("NFKD", original).casefold():
            if char in SKIPPED or unicodedata.category(char).startswith(SKIPPED_KINDS):
                continue
            folded.append("台" if char == "臺" else char)
            places.append(place)
    return "".join(folded), places


def _is_inside_word(text: str, place: int) -> bool:
    """place 前後的字屬於同一個英文單字或同一個數字。

    「myName」在 N 的前面、「NTUStudent」在 S 的前面，都是新的單字。
    """
    if not 0 < place < len(text):
        return False
    before, after = (unicodedata.normalize("NFKC", c) for c in text[place - 1 :][:2])
    if not (before + after).isascii():
        return False
    if before.isdigit() and after.isdigit():
        return True
    new_word = after.isupper() and (
        before.islower() or text[place + 1 : place + 2].islower()
    )
    return before.isalpha() and after.isalpha() and not new_word
