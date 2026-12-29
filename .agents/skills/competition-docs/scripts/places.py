"""海報畫面的格子：重點在哪幾格，和給學生看的格子圖。"""

import re
import unicodedata
from pathlib import Path
from typing import NamedTuple

import pictures
from PIL import Image, ImageDraw, ImageFont

COLUMNS = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
ROWS = 16
CELL = r"([A-Z])([0-9]{1,2})"
PLACE = re.compile(rf"{CELL}(?:[到至~〜–—-]{CELL})?")
# 以前的寫法。只用來說明要怎麼改。
OLD_PLACES = ("左上", "上", "右上", "左", "中", "右", "左下", "下", "右下")

# 格子圖的大小，單位是像素。
SMALLEST_CELL = 48
LONGEST_SIDE = 4000
EDGE = 56
FRAME = (208, 32, 32)


class Place(NamedTuple):
    """重點的長方形，用格線的號碼，從 0 開始。"""

    left: int
    top: int
    right: int
    bottom: int

    def __str__(self) -> str:
        first = f"{COLUMNS[self.left]}{self.top + 1}"
        last = f"{COLUMNS[self.right - 1]}{self.bottom}"
        return first if first == last else f"{first} 到 {last}"

    def overlaps(self, other: "Place") -> bool:
        """相鄰的兩個不算疊在一起。"""
        return (
            self.left < other.right
            and other.left < self.right
            and self.top < other.bottom
            and other.top < self.bottom
        )

    def touching_sides(self, other: "Place") -> list[str]:
        """和 other 相鄰的那一邊，用 CSS 的名稱。"""
        sides = []
        if self.top < other.bottom and other.top < self.bottom:
            sides += ["left"] * (self.left == other.right)
            sides += ["right"] * (self.right == other.left)
        if self.left < other.right and other.left < self.right:
            sides += ["top"] * (self.top == other.bottom)
            sides += ["bottom"] * (self.bottom == other.top)
        return sides


def parse(text: str) -> Place | None:
    """「C5 到 H8」或「C5」。不是格子，或超出範圍時是 None。"""
    text = re.sub(r"\s", "", unicodedata.normalize("NFKC", text)).upper()
    if not (match := PLACE.fullmatch(text)):
        return None
    first, last = match.groups()[:2], match.groups()[2:]
    if last[0] is None:
        last = first
    columns = sorted(COLUMNS.index(column) for column, _ in (first, last))
    rows = sorted(int(row) for _, row in (first, last))
    if rows[0] < 1 or rows[1] > ROWS:
        return None
    return Place(columns[0], rows[0] - 1, columns[1] + 1, rows[1])


def draw_grid(source: Path, marks: list[Place]) -> Image.Image:
    """圖片加上格子，標籤在圖的外面。marks 是現在的位置，畫成紅框。"""
    image = pictures.open_flat(source)
    # 小的圖放大，格子和字才看得清楚。很細長的圖不照比例，格子才不會太窄。
    narrowest, lowest = SMALLEST_CELL * len(COLUMNS), SMALLEST_CELL * ROWS
    scale = max(1, narrowest / image.width, lowest / image.height)
    scale = min(scale, LONGEST_SIDE / max(image.size))
    width = max(narrowest, round(image.width * scale))
    height = max(lowest, round(image.height * scale))
    image = image.resize((width, height), Image.Resampling.LANCZOS)
    xs = [round(width * index / len(COLUMNS)) for index in range(len(COLUMNS) + 1)]
    ys = [round(height * index / ROWS) for index in range(ROWS + 1)]

    # 白線中間有一條藍線，深色和淺色的圖都看得到。
    lines = Image.new("RGBA", image.size)
    draw = ImageDraw.Draw(lines)
    for color, thickness in (((255, 255, 255, 170), 5), ((20, 60, 170, 220), 1)):
        for x in xs[1:-1]:
            draw.line((x, 0, x, height), color, thickness)
        for y in ys[1:-1]:
            draw.line((0, y, width, y), color, thickness)
    image.paste(lines, mask=lines.getchannel("A"))

    page = Image.new("RGB", (width + 2 * EDGE, height + 2 * EDGE), "white")
    page.paste(image, (EDGE, EDGE))
    draw = ImageDraw.Draw(page)
    draw.rectangle((EDGE - 1, EDGE - 1, EDGE + width, EDGE + height), None, "black")
    font = ImageFont.load_default(32)
    for index, column in enumerate(COLUMNS):
        x = EDGE + (xs[index] + xs[index + 1]) / 2
        for y in (EDGE / 2, height + EDGE * 1.5):
            draw.text((x, y), column, "black", font, anchor="mm")
    for index in range(ROWS):
        y = EDGE + (ys[index] + ys[index + 1]) / 2
        for x in (EDGE / 2, width + EDGE * 1.5):
            draw.text((x, y), str(index + 1), "black", font, anchor="mm")
    for mark in marks:
        corners = (xs[mark.left], ys[mark.top], xs[mark.right], ys[mark.bottom])
        draw.rectangle([EDGE + corner for corner in corners], None, FRAME, 7)
    return page
