"""The 外觀 of the student (docs/adr/0023): it reads stage/look/look.json, checks it, and makes the stylesheet from it.

The file, with each key that this version knows. Each key can be left out:

    {
      "mode": "auto",
      "light": {"bg": "#f3e8d6", "panel": "#fdf7ea", "line": "#e0cfb2", "line2": "#c9b18b",
                "ink": "#43301f", "ink2": "#765c43", "ink3": "#8b7154",
                "accent": "#a1462a", "accent-soft": "#f0d9bd", "accent-fill": "#a1462a"},
      "dark": {"accent": "#e0906f"}
    }

- mode: "auto" (as the computer, also without the key), "light" (always) or "dark" (always).
- light, dark: the colours of each, as #rrggbb. COLOURS below says what each one is. One that is left out keeps the original
  colour. Without accent-fill, the buttons get the accent.
- A wrong value: VCStage uses all the original colours, because half of a 外觀 can be hard to read. The screen says what is wrong.
- A key that VCStage does not know: the rest of the file counts, and the screen names the key. A newer VCStage can know more keys.
- The text on a filled button and the colours with a meaning (lights, errors, warnings) have no key.

Each port gives the stylesheet at /static/look.css (LookStatic), also without settings, so a page can always use
var(--bg) and the other names. Only checked values get into it, never a text of the file.
To add a kind of setting: read it in read(), keep it in Look, and write it in stylesheet().
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

import anyio.to_thread
from fastapi.staticfiles import StaticFiles
from starlette.responses import Response

FILE = "look/look.json"   # in stage/
SHOWN = "stage/" + FILE
MOST_BYTES = 100_000
MODES = ("auto", "light", "dark")
SETS = {"light": "淺色", "dark": "深色"}
COLOURS = {
    "bg": "底色", "panel": "卡片的底色", "line": "淡的線", "line2": "深一點的線",
    "ink": "文字", "ink2": "次要的文字", "ink3": "最淡的文字",
    "accent": "主色", "accent-soft": "主色的淡色", "accent-fill": "按鈕和我的訊息的底色",
}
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


@dataclass
class Look:
    mode: str = "auto"
    colours: dict[str, dict[str, str]] = field(default_factory=lambda: {name: {} for name in SETS})   # only what the student set
    wrong: list[str] = field(default_factory=list)     # why the original colours are on the screen
    unknown: list[str] = field(default_factory=list)   # keys that did nothing

    def for_screen(self) -> dict:
        """title is "" when there is nothing to say."""
        title = ""
        if self.wrong:
            title = f"外觀的設定（{SHOWN}）有地方不對，所以現在用原本的顏色。請把這段文字告訴 Coding Agent："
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
    if look.mode != "auto":   # no question about the computer: each colour is of this one set
        every = {**ORIGINAL[look.mode], **from_student(look.colours[look.mode])}
        return rule(":root:root", every, f"color-scheme:{look.mode};")
    parts = [rule(":where(:root)", ORIGINAL["light"]), in_media("dark", rule(":where(:root)", ORIGINAL["dark"]))]
    for name, colours in look.colours.items():
        if colours:
            parts.append(in_media(name, rule(":root:root", from_student(colours))))
    return "".join(parts)


def rule(selector: str, values: dict[str, str], first: str = "") -> str:
    return f"{selector}{{{first}{''.join(f'--{name}:{value};' for name, value in values.items())}}}\n"


def in_media(name: str, text: str) -> str:
    return f"@media (prefers-color-scheme:{name}){{{text}}}\n"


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
    """The files of shell/static, and look.css, which is not a file. stage: the folder of now, or None for the original colours.
    look.css is in /static, so each port gives it with the rules that style.css has there."""

    def __init__(self, stage: Callable[[], Path] | None, **more):
        super().__init__(**more)
        self._stage = stage

    async def get_response(self, path, scope):
        if path != "look.css" or scope["method"] not in ("GET", "HEAD"):
            return await super().get_response(path, scope)
        look = await anyio.to_thread.run_sync(read, self._stage()) if self._stage else Look()
        return Response(stylesheet(look), media_type="text/css", headers={"Cache-Control": "no-store"})
