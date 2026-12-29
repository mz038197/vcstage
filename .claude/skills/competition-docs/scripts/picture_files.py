"""「圖片說明.md」的格式和「圖片」資料夾裡的檔案。兩個比賽共用。"""

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from names import Names
from PIL import Image
from workspace import FOLDER_NAME, PICTURES, Problem, Workspace, parse_fields

PICTURES_FILE = "圖片說明.md"
PICTURE_FIXES = {
    "檔案": f"把圖片放進「{FOLDER_NAME}/{PICTURES}」，再填檔名，例如：首頁.png。",
    "說明": "用一句話說明圖片裡有什麼。",
    "示意圖": "不是作品真的畫面就填「是」，真的截圖填「否」。",
}
MOCK_VALUES = ("是", "否")


@dataclass(frozen=True)
class Picture:
    path: Path
    caption: str
    is_mock: bool


def parse_pictures(
    text: str,
    places: dict[str, tuple[str, ...]],
    optional: set[str],
    names: Names,
    caption_problems: Callable[[str, str], list[Problem]],
) -> tuple[dict[str, dict[str, str]], list[Problem]]:
    """每張圖片的欄位，沒有填的可以不放的圖片不在裡面。

    places 是每張圖片要填的欄位。caption_problems 用說明的位置和文字，檢查這個比賽的規則。
    """
    sections, problems = parse_fields(text, PICTURES_FILE, places, names.quote)
    pictures = {}
    for title, required in places.items():
        fields = sections[title].fields if title in sections else {}
        if title in optional and not any(fields.values()):
            continue
        pictures[title] = fields
        problems += [
            Problem(PICTURES_FILE, f"{title}：還沒填「{name}」", PICTURE_FIXES[name])
            for name in required
            if not fields.get(name)
        ]
        mock = fields.get("示意圖", "")
        if mock and mock not in MOCK_VALUES:
            problems.append(
                Problem(
                    PICTURES_FILE,
                    f"{title}：示意圖不能是「{names.quote(mock)}」",
                    PICTURE_FIXES["示意圖"],
                )
            )
        if caption := fields.get("說明", ""):
            problems += caption_problems(f"{title}：說明", caption)
    return pictures, problems


def find_picture(
    workspace: Workspace, title: str, fields: dict[str, str], names: Names
) -> Path | Problem:
    """圖片的位置，而且確定打得開。"""
    file = fields.get("檔案", "")
    folder = (workspace.root / PICTURES).resolve()
    path = (folder / file).resolve()
    fix = PICTURE_FIXES["檔案"]
    if not file:
        what = "還沒填「檔案」"
    elif not path.is_relative_to(folder):
        what = "圖片不在規定的資料夾"
    elif not path.is_file():
        what = f"找不到圖片「{names.quote(file)}」"
    else:
        try:
            with Image.open(path) as image:
                image.load()
            return path
        except (OSError, ValueError, SyntaxError, Image.DecompressionBombError):
            what = f"打不開圖片「{names.quote(file)}」"
            fix = "換成 PNG 或 JPEG 圖片，或換一張比較小的圖片。"
    return Problem(PICTURES_FILE, f"{title}：{what}", fix)
