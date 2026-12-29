"""扶輪盃海報的版面：每一段文字和圖片放在哪裡、多大。

主辦的 pptx 決定格子的位置，這裡只在格子裡排。長度的單位是公分，字的大小是 pt。
小程式不能量 PowerPoint 的字寬，所以估得寬一點，每一行的高度也固定。
"""

import math
import re
import unicodedata
from dataclasses import dataclass

import markup
from markup import Block
from picture_files import Picture
from PIL import Image, ImageOps
from rotary_entry import HIGHLIGHTS, SECTION_PICTURES, TEXTS, Entry
from workspace import Problem

CM_PER_PT = 2.54 / 72
EMPTY = "（尚未填寫或尚未確認）"
TOO_LONG = "（內容太長，放不下）"


@dataclass(frozen=True)
class Rect:
    left: float
    top: float
    width: float
    height: float

    @property
    def bottom(self) -> float:
        return self.top + self.height

    @property
    def center(self) -> tuple[float, float]:
        return self.left + self.width / 2, self.top + self.height / 2


@dataclass(frozen=True)
class Section:
    """主辦範本的一個格子：編號、整個格子、標題的文字和編號的圓圈。"""

    number: str
    box: Rect
    heading: Rect
    circle: Rect


PAGE = (59.37, 84.10)
SECTIONS = {
    "研究題目": Section(
        "1",
        Rect(1.82, 19.67, 25.11, 10.92),
        Rect(6.60, 20.50, 16.66, 3.04),
        Rect(3.10, 20.73, 2.60, 2.59),
    ),
    "研究動機與目的": Section(
        "2",
        Rect(1.82, 31.79, 25.11, 20.32),
        Rect(6.60, 32.61, 16.77, 3.04),
        Rect(3.10, 32.84, 2.60, 2.59),
    ),
    "研究架構與方法": Section(
        "3",
        Rect(28.23, 19.67, 29.70, 27.49),
        Rect(33.01, 20.50, 17.28, 3.04),
        Rect(29.51, 20.73, 2.60, 2.59),
    ),
    HIGHLIGHTS: Section(
        "4",
        Rect(1.82, 53.29, 25.10, 23.28),
        Rect(6.60, 54.12, 17.39, 3.04),
        Rect(3.10, 54.34, 2.60, 2.59),
    ),
    "研究成果展示": Section(
        "5",
        Rect(28.23, 48.24, 29.70, 28.33),
        Rect(33.01, 49.07, 16.83, 3.04),
        Rect(29.51, 49.29, 2.60, 2.59),
    ),
}
# 學生自己填的欄位，標題在這裡。小程式只用它確認版本。
STUDENT_LABELS = {
    "組別": Rect(29.47, 7.71, 5.19, 2.59),
    "學校": Rect(41.65, 7.71, 5.19, 2.59),
    "組員": Rect(29.47, 11.53, 5.19, 2.59),
}
# 標題可以差這麼多。內容離標題也是這麼遠，所以不會蓋到移動過的標題。
TOLERANCE = 0.8
SIDE_MARGIN = 1.2
BOTTOM_MARGIN = 0.9

# 字的大小：從最大試到最小。A1 海報的內文小於 24pt 就不容易讀。
TITLE_SIZES = (60, 36)
HIGHLIGHT_SIZES = (38, 24)
BODY_SIZES = (36, 24)
CAPTION_SIZE = 24
NOTICE_SIZE = 28
LINE_HEIGHT = 1.4
PARAGRAPH_GAP = 0.5  # 段落中間多空半個字
LIST_INDENT = 1.4  # 清單的文字往右幾個字
HIGHLIGHT_GAP = 2.0  # 亮點中間最多空幾公分

PICTURE_GAP = 0.8
CAPTION_GAP = 0.3
# 縮小文字以前，圖片至少要有這麼高。寬的圖片先受寬度限制時不用。
PICTURE_HEIGHTS = {"研究架構與方法": 10.0, "研究成果展示": 12.0}
# 很細長的圖片補白邊，「示意圖」才放得下。
PICTURE_RATIOS = (0.5, 4.0)


@dataclass(frozen=True)
class TextItem:
    """一個文字方塊。gap 是段落中間的公分。"""

    name: str
    rect: Rect
    blocks: list[Block]
    size: int
    gap: float
    is_bold: bool = False
    is_centered: bool = False
    is_middle: bool = False

    @property
    def line_height(self) -> float:
        """每一行的高度，pt。"""
        return self.size * LINE_HEIGHT


@dataclass(frozen=True)
class PictureItem:
    name: str
    rect: Rect
    picture: Picture


Item = TextItem | PictureItem


def _caption_name(title: str) -> str:
    return f"{title}說明"


def lay_out(entry: Entry) -> tuple[list[Item], list[Problem]]:
    """排好五個欄位，也回傳放不下的問題。"""
    items: list[Item] = []
    problems = []
    for name in TEXTS:
        found, fits = _lay_out_section(name, entry)
        items += found
        if not fits:
            shorter = "縮短文字，或少分幾段"
            problems.append(
                Problem(
                    f"文字/{name}.md",
                    "文字太長，主辦的格子放不下",
                    f"{shorter}，再請學生確認。英文單字比中文字寬，也可以換成中文。",
                )
            )
    return items, problems


def content_area(name: str) -> Rect:
    """格子裡標題下面可以用的地方。"""
    section = SECTIONS[name]
    top = section.heading.bottom + TOLERANCE
    return Rect(
        section.box.left + SIDE_MARGIN,
        top,
        section.box.width - 2 * SIDE_MARGIN,
        section.box.bottom - BOTTOM_MARGIN - top,
    )


def _lay_out_section(name: str, entry: Entry) -> tuple[list[Item], bool]:
    area = content_area(name)
    blocks = markup.parse(entry.texts.get(name, ""))
    pictures = SECTION_PICTURES.get(name, ())
    biggest, smallest = {
        "研究題目": TITLE_SIZES,
        HIGHLIGHTS: HIGHLIGHT_SIZES,
    }.get(name, BODY_SIZES)
    is_title = name == "研究題目"
    reserved = _picture_space(name, entry, area) if pictures else 0
    fits = True
    size = NOTICE_SIZE
    if blocks:
        for size in range(biggest, smallest - 1, -1):
            height = _text_height(blocks, size, area.width, is_title)
            if height + reserved <= area.height:
                break
        else:
            fits = False
            size = NOTICE_SIZE
            blocks = [Block("paragraph", TOO_LONG)]
    else:
        blocks = [Block("paragraph", EMPTY)]
    height = _text_height(blocks, size, area.width, is_title)
    gap = PARAGRAPH_GAP * size * CM_PER_PT
    if name == HIGHLIGHTS and len(blocks) > 1:
        spare = (area.height - height) / (len(blocks) - 1)
        gap = min(HIGHLIGHT_GAP, gap + spare)
    text_area = Rect(area.left, area.top, area.width, height)
    text = TextItem(
        name,
        text_area if pictures else area,
        blocks,
        size,
        gap,
        is_bold=is_title,
        is_middle=is_title,
    )
    if not pictures:
        return [text], fits
    top = area.top + height + PICTURE_GAP
    below = Rect(area.left, top, area.width, area.bottom - top)
    return [text, *_lay_out_pictures(pictures, entry, below)], fits


def _columns(titles: tuple[str, ...], area: Rect) -> list[Rect]:
    width = (area.width - PICTURE_GAP * (len(titles) - 1)) / len(titles)
    return [
        Rect(area.left + number * (width + PICTURE_GAP), area.top, width, area.height)
        for number in range(len(titles))
    ]


def _captions(titles: tuple[str, ...], entry: Entry) -> dict[str, list[Block]]:
    return {
        title: [
            Block(
                "paragraph",
                entry.pictures[title].caption
                if title in entry.pictures
                else f"{title}{EMPTY}",
            )
        ]
        for title in titles
    }


def _picture_space(name: str, entry: Entry, area: Rect) -> float:
    """圖片和說明至少要留的高度。"""
    titles = SECTION_PICTURES[name]
    tallest = max(
        [
            min(column.width / _ratio(entry.pictures[title]), PICTURE_HEIGHTS[name])
            for title, column in zip(titles, _columns(titles, area))
            if title in entry.pictures
        ],
        default=0,
    )
    return PICTURE_GAP + tallest + CAPTION_GAP + _captions_height(titles, entry, area)


def _captions_height(titles: tuple[str, ...], entry: Entry, area: Rect) -> float:
    width = _columns(titles, area)[0].width
    return max(
        _text_height(blocks, CAPTION_SIZE, width)
        for blocks in _captions(titles, entry).values()
    )


def _lay_out_pictures(titles: tuple[str, ...], entry: Entry, area: Rect) -> list[Item]:
    """圖片並排，說明在下面。圖片不裁切，矮的圖片和高的圖片對齊中間。"""
    captions_height = _captions_height(titles, entry, area)
    space = area.height - CAPTION_GAP - captions_height
    sizes = {}
    for title, column in zip(titles, _columns(titles, area)):
        if picture := entry.pictures.get(title):
            ratio = _ratio(picture)
            width = min(column.width, space * ratio)
            sizes[title] = (width, width / ratio)
    row = max((height for _, height in sizes.values()), default=0)
    top = area.top + (space - row) / 2
    items: list[Item] = []
    for title, column in zip(titles, _columns(titles, area)):
        if title in sizes:
            width, height = sizes[title]
            rect = Rect(
                column.left + (column.width - width) / 2,
                top + (row - height) / 2,
                width,
                height,
            )
            items.append(PictureItem(title, rect, entry.pictures[title]))
        rect = Rect(column.left, top + row + CAPTION_GAP, column.width, captions_height)
        blocks = _captions(titles, entry)[title]
        items.append(
            TextItem(
                _caption_name(title), rect, blocks, CAPTION_SIZE, 0, is_centered=True
            )
        )
    return items


def _ratio(picture: Picture) -> float:
    """放進海報時的寬除以高，已經算進白邊。"""
    with Image.open(picture.path) as image:
        width, height = ImageOps.exif_transpose(image).size
    low, high = PICTURE_RATIOS
    return min(max(width / height, low), high)


# 估文字的大小

# 不能放在一行開頭的標點，PowerPoint 會把前面的字一起移到下一行。
CLOSING = "，。、；：！？）」』》】〉…,.;:!?)%"
OPENING = "（「『《【〈("
TOKEN = re.compile(
    rf"[{re.escape(OPENING)}]*(?:[!-~\u00a0-\u024f]+|[^\s])[{re.escape(CLOSING)}]*|\s"
)
BOLD_FACTOR = 1.06


def _char_width(char: str) -> float:
    if unicodedata.east_asian_width(char) in "WFA":
        return 1
    if char in "mwMW@%&":
        return 0.95
    return 0.72 if char.isupper() else 0.32 if char in " .,'il" else 0.6


def _count_lines(text: str, width: float) -> int:
    """一行文字會折成幾行。width 是一行可以放幾個中文字。"""
    lines = 1
    used = 0.0
    for match in TOKEN.finditer(text):
        token = sum(_char_width(char) for char in match[0])
        if used + token <= width:
            used += token
        elif match[0].isspace():
            continue
        elif token <= width:
            lines += 1
            used = token
        else:  # 很長的英文會從中間斷開
            total = used + token
            lines += math.ceil(total / width)
            used = total % width
    return lines


def _text_height(
    blocks: list[Block], size: int, width: float, is_bold: bool = False
) -> float:
    em = size * CM_PER_PT
    lines = 0
    for block in blocks:
        room = width / em
        if block.kind in ("bullet", "number"):
            room -= LIST_INDENT
        if is_bold or block.kind == "heading" or "**" in block.text:
            room /= BOLD_FACTOR
        lines += sum(
            _count_lines(line, room)
            for line in markup.strip_bold(block.text).splitlines()
        )
    return (lines * LINE_HEIGHT + (len(blocks) - 1) * PARAGRAPH_GAP) * em
