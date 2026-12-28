"""The 外觀 of the student (docs/adr/0023): it reads stage/look/look.json, checks it, and makes the stylesheet from it.

The file, with each key that this version knows. Each key can be left out:

    {
      "mode": "auto",
      "light": {"bg": "#f3e8d6", "panel": "#fdf7ea", "line": "#e0cfb2", "line2": "#c9b18b",
                "ink": "#43301f", "ink2": "#765c43", "ink3": "#8b7154",
                "accent": "#a1462a", "accent-soft": "#f0d9bd", "accent-fill": "#a1462a"},
      "dark": {"accent": "#e0906f"},
      "corners": 1.3,
      "font": ["my-font.woff2", "標楷體"],
      "font-head": ["Georgia", "標楷體"]
    }

- mode: "auto" (as the computer, also without the key), "light" (always) or "dark" (always).
- light, dark: the colours of each, as #rrggbb. COLOURS below says what each one is. One that is left out keeps the original
  colour. Without accent-fill, the buttons get the accent.
- corners: how round, a number from 0 to 2. 0 is square, 1 is the original (also without the key), 2 is very round. A page
  writes border-radius:calc(8px * var(--corners)). Circles and pills do not follow it.
- font, font-head: the font of the text and of the headings, each a list of 1 to 8. The browser takes each letter from the first
  one that has it, so a font for English comes before a Chinese one. VCStage puts its own fonts at the end, with a Chinese one.
  An item is the name of a font on the computer, or the name of a font file in stage/look/ (.woff2, .woff, .ttf or .otf, at most
  5 MB, no address and no folder). Without font-head, the headings have the font of the text. The fonts of code have no key.
- A wrong value: VCStage uses all of the original look, because half of a 外觀 can be hard to read. The screen says what is wrong.
- A key that VCStage does not know: the rest of the file counts, and the screen names the key. A newer VCStage can know more keys.
- The text on a filled button and the colours with a meaning (lights, errors, warnings) have no key.

Each port gives the stylesheet at /static/look.css (LookStatic), also without settings, so a page can always use
var(--bg) and the other names. Only checked values get into it: of the texts in the file, only the name of a font, and it can
only have letters, digits and a few signs. A font file gets a number, and LookStatic gives it at /static/look-font-1.woff2.
To add a kind of setting: read it in read(), keep it in Look, and write it in stylesheet().
"""

from __future__ import annotations

import json
import re
from contextlib import suppress
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

import anyio.to_thread
from fastapi.staticfiles import StaticFiles
from starlette.responses import Response

FOLDER = "look"   # in stage/
FILE = FOLDER + "/look.json"
SHOWN = "stage/" + FILE
MOST_BYTES = 100_000
MODES = ("auto", "light", "dark")
SETS = {"light": "淺色", "dark": "深色"}
COLOURS = {
    "bg": "底色", "panel": "卡片的底色", "line": "淡的線", "line2": "深一點的線",
    "ink": "文字", "ink2": "次要的文字", "ink3": "最淡的文字",
    "accent": "主色", "accent-soft": "主色的淡色", "accent-fill": "按鈕和我的訊息的底色",
}
MOST_CORNERS = 2
FONTS = {"font": "內文字型", "font-head": "標題字型"}
MOST_NAMES = 8
FONT_NAME = r"\w(?:[\w .+-]{0,58}[\w+])?"   # \w: also Chinese. No quote, comma, bracket or backslash, so it stays in its quotes
FILE_LIKE = r"[/\\:%]|\.(?:woff2?|[to]tf|[to]tc|eot)$"   # who writes this means a file, so the message is about files
FONT_KINDS = {"woff2": (b"wOF2",), "woff": (b"wOFF",), "ttf": (b"\x00\x01\x00\x00", b"true", b"OTTO"), "otf": (b"OTTO", b"\x00\x01\x00\x00")}
MOST_FONT_BYTES = 5_000_000
NOT_A_NAME = {"serif", "sans-serif", "monospace", "cursive", "fantasy", "system-ui", "ui-serif", "ui-sans-serif", "ui-monospace",
              "ui-rounded", "math", "emoji", "fangsong"}   # words of CSS. In quotes they do nothing
WHITE, BLACK = "#ffffff", "#000000"
READABLE = 4.5   # the contrast of WCAG 2 AA

# The colours without a 外觀. The names of VCStage itself have the same values in static/css/style.css: there they
# win, so a colour that a student changed in that file stays. page-… : the two example pages had their own values.
ORIGINAL = {
    "light": {
        "bg": "#fafaf9", "panel": "#ffffff", "line": "#e7e6e4", "line2": "#d9d8d5",
        "ink": "#21201d", "ink2": "#6f6e69", "ink3": "#a3a29d",
        "accent": "#047857", "accent-soft": "#e3f5ec", "accent-fill": "#047857", "accent-fill-hover": "#065f46", "on-accent": WHITE,
        "good": "#1f7a4d", "good-soft": "#e8f4ee", "bad": "#c0392b", "bad-soft": "#faeceb", "bad-fill": "#c0392b",
        "warn": "#b0870f", "warn-soft": "#fbf3dc",
        "light-gray": "#8d8c87", "light-good": "#12935c", "light-good-glow": "#10b981", "light-lit": "#0fa06a",
        "light-red": "#d2402f", "light-red-glow": "#ef5a48", "light-low": ".12", "light-high": ".72", "light-still": ".44",
        "page-bg": "#f7f7f6", "page-panel": "#ffffff", "page-line": "#e5e5e3", "page-ink2": "#6f6e69", "page-ink3": "#a3a29d",
        "page-mark": "#10b981", "page-on-mark": WHITE, "page-bad": "#b3261e", "page-scrollbar": "#d9d8d5",
    },
    "dark": {
        "bg": "#101012", "panel": "#18181b", "line": "#26262a", "line2": "#333338",
        "ink": "#ececea", "ink2": "#96959f", "ink3": "#5f5e66",
        "accent": "#34d399", "accent-soft": "#0f2a22", "accent-fill": "#047857", "accent-fill-hover": "#065f46", "on-accent": WHITE,
        "good": "#4cc38a", "good-soft": "#12291d", "bad": "#e5655a", "bad-soft": "#331714", "bad-fill": "#b3372c",
        "warn": "#e0b84a", "warn-soft": "#2c2412",
        "light-gray": "#76757e", "light-good": "#3fcf90", "light-good-glow": "#34d399", "light-lit": "#4fdc9f",
        "light-red": "#ee6a5e", "light-red-glow": "#f0665a", "light-low": ".1", "light-high": ".66", "light-still": ".4",
        "page-bg": "#1a1a1d", "page-panel": "#232327", "page-line": "#333338", "page-ink2": "#a1a1a8", "page-ink3": "#66666e",
        "page-mark": "#10b981", "page-on-mark": WHITE, "page-bad": "#f08b82", "page-scrollbar": "#333338",
    },
}

# What is the same in light and in dark, also a copy of static/css/style.css
DEFAULT_FONTS = "-apple-system,BlinkMacSystemFont,'Segoe UI','Microsoft JhengHei',sans-serif"
ORIGINAL_SHAPE = {"corners": "1", "font": DEFAULT_FONTS, "font-head": "initial"}   # initial: as no value, so a heading inherits


@dataclass(frozen=True)
class FontFile:
    path: Path      # without links
    kind: str       # a key of FONT_KINDS
    version: str    # another one when the content changes


@dataclass
class Look:
    mode: str = "auto"
    corners: float | None = None   # None: the student did not set it
    fonts: dict[str, list[str | FontFile]] = field(default_factory=dict)   # the same
    colours: dict[str, dict[str, str]] = field(default_factory=lambda: {name: {} for name in SETS})   # only what the student set
    wrong: list[str] = field(default_factory=list)     # why the original colours are on the screen
    unknown: list[str] = field(default_factory=list)   # keys that did nothing

    def font_files(self) -> list[FontFile]:
        """Each file one time. The first one is number 1 in the stylesheet."""
        return list(dict.fromkeys(font for fonts in self.fonts.values() for font in fonts if isinstance(font, FontFile)))

    def for_screen(self) -> dict:
        """title is "" when there is nothing to say."""
        title = ""
        if self.wrong:
            title = f"外觀的設定（{SHOWN}）有地方不對，所以現在用原本的顏色、字型和圓角。請把這段文字告訴 Coding Agent："
        elif self.unknown:
            title = f"外觀的設定（{SHOWN}）有 VCStage 不認識的項目，所以沒有用到它。請把這段文字告訴 Coding Agent："
        return {"title": title, "items": self.wrong + self.unknown}


def read(stage: Path) -> Look:
    """The 外觀 of this moment. It never raises for what is in the file."""
    look = Look()
    settings = read_file(stage / FILE, look.wrong)
    if settings is None:
        return look
    for key, value in settings.items():
        if key == "mode":
            if value in MODES:
                look.mode = value
            else:
                look.wrong.append(f"深淺（mode）是 {shown(value)}。只能寫 \"auto\"、\"light\" 或 \"dark\"。")
        elif key in SETS:
            look.colours[key] = read_colours(key, value, look)
        elif key == "corners":
            look.corners = read_corners(value, look)
        elif key in FONTS:
            look.fonts[key] = read_fonts(key, value, stage, look)
        else:
            look.unknown.append(not_known(key))
    if look.wrong:
        return Look(wrong=look.wrong, unknown=look.unknown)
    return look


def read_file(path: Path, wrong: list[str]) -> dict | None:
    """The object in the file, or None: there is no file, or wrong says why nobody can use it."""
    try:
        if path.is_dir():
            wrong.append("look.json 是一個資料夾，不是檔案。")
            return None
        with path.open("rb") as file:
            content = file.read(MOST_BYTES + 1)
    except FileNotFoundError:
        return None
    except OSError:
        wrong.append("look.json 現在讀不到。它可能被別的程式鎖住，或沒有讀取的權限。")
        return None
    if len(content) > MOST_BYTES:
        wrong.append("look.json 太大了。它只放外觀的設定。")
        return None
    try:
        settings = json.loads(content.decode("utf-8-sig"))   # some editors on Windows put a BOM at the start
    except UnicodeDecodeError:
        wrong.append("look.json 的編碼不是 UTF-8。")
    except json.JSONDecodeError as error:
        wrong.append(f"look.json 第 {error.lineno} 行附近的寫法不對。常見的原因是少了逗號、引號或括號。")
    except (ValueError, RecursionError):   # a number with thousands of digits, or thousands of brackets
        wrong.append("look.json 的寫法不對。")
    else:
        if isinstance(settings, dict):
            return settings
        wrong.append("look.json 的最外層要是 { }。")
    return None


def read_colours(name: str, given, look: Look) -> dict[str, str]:
    if not isinstance(given, dict):
        look.wrong.append(f"{SETS[name]}（{name}）要是一組顏色，寫在 {{ }} 裡。")
        return {}
    colours = {}
    for key, value in given.items():
        if key not in COLOURS:
            look.unknown.append(not_known(f"{name}.{key}"))
        elif isinstance(value, str) and re.fullmatch(r"#[0-9a-fA-F]{6}", value):
            colours[key] = value.lower()
        else:
            look.wrong.append(f"{SETS[name]}的{COLOURS[key]}（{name}.{key}）是 {shown(value)}。"
                              "顏色要寫成 # 和 6 個數字或 a 到 f 的字母，例如 \"#1d4ed8\"。")
    return colours


def read_corners(value, look: Look) -> float | None:
    if isinstance(value, (int, float)) and not isinstance(value, bool) and 0 <= value <= MOST_CORNERS:   # NaN is not
        return value
    look.wrong.append(f"圓角（corners）是 {shown(value)}。要寫 0 到 2 的數字：0 是方的，1 是原本的樣子，2 是很圓。")
    return None


def read_fonts(key: str, given, stage: Path, look: Look) -> list[str | FontFile]:
    item = f"{FONTS[key]}（{key}）"
    if not isinstance(given, list) or not 1 <= len(given) <= MOST_NAMES:
        look.wrong.append(f"{item}是 {shown(given)}。要寫成 [ ] 裡的 1 到 {MOST_NAMES} 個字型，例如 [\"標楷體\"]。")
        return []
    fonts = []
    for font in given:
        if isinstance(font, str) and font.lower() in NOT_A_NAME:
            look.wrong.append(f"{item}裡的 {shown(font)} 不是字型的名字。請拿掉它：VCStage 會自己在最後加上預設的字型。")
        elif isinstance(font, str) and re.search(FILE_LIKE, font, re.IGNORECASE):
            try:
                fonts.append(font_file(stage, font))
            except ValueError as error:
                look.wrong.append(f"{item}裡的 {shown(font)} 不能用。{error}")
        elif isinstance(font, str) and re.fullmatch(FONT_NAME, font):
            fonts.append(font)
        else:
            look.wrong.append(f"{item}裡的 {shown(font)} 不能用。字型的名字只能有文字、數字、空格和 . _ + -，最多 60 個字，"
                              "而且每個名字分開寫，例如 [\"Georgia\", \"標楷體\"]。")
    return fonts


def font_file(stage: Path, name: str) -> FontFile:
    """The font file in stage/look/. Raises ValueError with a text for the screen."""
    kind = name.rpartition(".")[2].lower()
    if kind not in FONT_KINDS or not re.fullmatch(FONT_NAME, name):
        raise ValueError(f"字型檔要放在 stage/{FOLDER}/，這裡只寫檔名，例如 \"my-font.woff2\"。"
                         "可以用 .woff2、.woff、.ttf 和 .otf，不能寫網址或別的資料夾。")
    try:
        place = stage.resolve() / FOLDER
        path = (place / name).resolve()
        if path.parent != place:   # also when stage/look itself is a link
            raise ValueError(f"它連到 stage/{FOLDER}/ 外面。請把字型檔本身放進 stage/{FOLDER}/。")
        if not path.is_file():
            raise ValueError(f"stage/{FOLDER}/ 裡沒有這個字型檔。")
        about = path.stat()
        with path.open("rb") as file:
            start = file.read(4)
    except (OSError, RuntimeError):   # RuntimeError: links in a circle, in an older Python
        raise ValueError("這個字型檔現在讀不到。它可能被別的程式鎖住，或沒有讀取的權限。") from None
    if about.st_size > MOST_FONT_BYTES:
        raise ValueError(f"這個字型檔太大了，最大是 {MOST_FONT_BYTES // 1_000_000} MB。中文字型請用電腦裡有的，只寫它的名字。")
    if start not in FONT_KINDS[kind]:
        raise ValueError(f"它的內容不是字型檔（.{kind}）。")
    return FontFile(path, kind, f"{about.st_mtime_ns:x}-{about.st_size:x}")


def not_known(key: str) -> str:
    return f"{shown(key)}：沒有這個項目，或它不能設定。"


def shown(value) -> str:
    """A value of the file for a message, in one short line."""
    if isinstance(value, (dict, list)):
        return "{ … }" if isinstance(value, dict) else "[ … ]"
    text = json.dumps(value, ensure_ascii=False).encode("utf-8", "replace").decode()   # half of an emoji has no UTF-8
    return text if len(text) <= 40 else text[:40] + "…"


# --- the stylesheet


def stylesheet(look: Look) -> str:
    """The original colours are weak (:where), so style.css wins over them. What the student set is strong (:root:root),
    so it wins over style.css and over a page."""
    shape = "".join(f"@font-face{{font-family:'look-font-{number}';src:url({font_url(number, font)}?{font.version});font-display:swap;}}\n"
                    for number, font in enumerate(look.font_files(), 1))
    shape += rule(":where(:root)", ORIGINAL_SHAPE) + rule(":root:root", shape_from_student(look))
    if "font" in look.fonts:   # The browser gives these a font of its own. Only a rule that is not there leaves it to them
        shape += ":where(button,input,select,textarea){font-family:var(--font);}\n"
    if look.mode != "auto":   # no question about the computer: each colour is of this one set
        every = {**ORIGINAL[look.mode], **from_student(look.colours[look.mode])}
        return shape + rule(":root:root", every, f"color-scheme:{look.mode};")
    parts = [shape, rule(":where(:root)", ORIGINAL["light"]), in_media("dark", rule(":where(:root)", ORIGINAL["dark"]))]
    for name, colours in look.colours.items():
        if colours:
            parts.append(in_media(name, rule(":root:root", from_student(colours))))
    return "".join(parts)


def rule(selector: str, values: dict[str, str], first: str = "") -> str:
    if not values:
        return ""
    return f"{selector}{{{first}{''.join(f'--{name}:{value};' for name, value in values.items())}}}\n"


def in_media(name: str, text: str) -> str:
    return f"@media (prefers-color-scheme:{name}){{{text}}}\n"


def font_url(number: int, font: FontFile) -> str:
    """Next to look.css. LookStatic gives it."""
    return f"look-font-{number}.{font.kind}"


def shape_from_student(look: Look) -> dict[str, str]:
    values, files = {}, look.font_files()
    if look.corners is not None:
        values["corners"] = f"{round(look.corners, 3):g}"
    for key, fonts in look.fonts.items():
        names = [f"look-font-{files.index(font) + 1}" if isinstance(font, FontFile) else font for font in fonts]
        values[key] = ",".join([*(f"'{name}'" for name in names), DEFAULT_FONTS])
    if "font-head" in values:
        values["wordmark"] = values["font-head"]
    return values


def from_student(colours: dict[str, str]) -> dict[str, str]:
    """The colours of one set, and those that VCStage makes from them."""
    values = dict(colours)
    for name in ("bg", "panel", "line", "ink2", "ink3"):
        if name in colours:
            values["page-" + name] = colours[name]
    if "line2" in colours:
        values["page-scrollbar"] = colours["line2"]
    fill = colours.get("accent-fill") or colours.get("accent")
    if fill:
        text = text_on(fill)
        values |= {"accent-fill": fill, "on-accent": text, "accent-fill-hover": away_from(text, fill),
                   "page-mark": fill, "page-on-mark": text}
    return values


def text_on(fill: str) -> str:
    """White when it is easy to read on this colour, else black. One of the two always reaches READABLE. A softer dark
    colour does not: on a middle gray, only black does."""
    return WHITE if 1.05 / (luminance(fill) + 0.05) >= READABLE else BLACK


def away_from(text: str, fill: str) -> str:
    """The fill under the mouse: a little darker under white text and a little lighter under black text."""
    end = 0 if text == WHITE else 255
    return "#" + "".join(f"{round(part + (end - part) * 0.15):02x}" for part in channels(fill))


def luminance(colour: str) -> float:
    """The relative luminance of WCAG 2."""
    red, green, blue = (part / 12.92 if part <= 0.04045 else ((part + 0.055) / 1.055) ** 2.4
                        for part in (channel / 255 for channel in channels(colour)))
    return 0.2126 * red + 0.7152 * green + 0.0722 * blue


def channels(colour: str) -> tuple[int, ...]:
    return tuple(int(colour[at:at + 2], 16) for at in (1, 3, 5))


class LookStatic(StaticFiles):
    """The files of shell/static, and two kinds that are not in it: look.css, and the font files that it names.
    stage: the folder of now, or None for the original look. They are in /static, so each port gives them with the rules that
    style.css has there. The ports of 我的工具 and the 確認視窗 have no other file of the stage."""

    def __init__(self, stage: Callable[[], Path] | None, **more):
        super().__init__(**more)
        self._stage = stage

    async def get_response(self, path, scope):
        made = await anyio.to_thread.run_sync(self._make, path) if scope["method"] in ("GET", "HEAD") else None
        if made is None:
            return await super().get_response(path, scope)
        content, kind = made
        return Response(content, media_type=kind, headers={"Cache-Control": "no-store"})

    def _make(self, path: str) -> tuple[str | bytes, str] | None:
        """(content, type), or None: it is a file of shell/static, or nothing."""
        if not path.startswith("look"):
            return None
        look = read(self._stage()) if self._stage else Look()
        if path == "look.css":
            return stylesheet(look), "text/css"
        for number, font in enumerate(look.font_files(), 1):
            if path == font_url(number, font):
                with suppress(OSError):   # it went away in this moment
                    return font.path.read_bytes(), f"font/{font.kind}"
        return None
