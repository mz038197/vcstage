"""育秀盃海報的版面。所有學生的海報都用同一個版面，只換內容、圖片和配色。"""

import re
import tempfile
import unicodedata
from html import escape
from pathlib import Path

import chrome
import pictures
import places
from markup import script_data
from palettes import DEFAULT_PALETTE, css_variables
from PIL import Image
from poster_entry import NOT_TESTED
from workspace import Stop
from yuxiu_entry import EMPTY, POSTER_PICTURES, Entry

ASSETS = Path(__file__).parent.parent / "assets"
MAX_SIDE = 2400
PLANNED = '<span class="planned-tag">預計</span>'
ALL_PLANNED = '<span class="planned-tag">全部預計</span>'


def make_poster(entry: Entry) -> tuple[Image.Image, list[str]]:
    """產生海報，回傳圖片和放不下的那幾區。全部放得下時是空的。"""
    browser = chrome.find_chrome()
    with tempfile.TemporaryDirectory() as name:
        folder = Path(name)
        ratios = {}
        for title in POSTER_PICTURES:
            if picture := entry.pictures.get(title):
                image = pictures.open_flat(picture.path)
                ratios[title] = image.width / image.height
                image.thumbnail((MAX_SIDE, MAX_SIDE))
                image.save(folder / f"{_file_name(title)}")
        page = folder / "poster.html"
        page.write_text(_html(entry, ratios), "utf-8")
        shot = folder / "poster.png"
        dom = chrome.take_screenshot(browser, page, shot, pictures.A3_PORTRAIT)
        with Image.open(shot) as image:
            poster = image.convert("RGB")
    root = re.search(r"<html[^>]*>", dom)
    fits = root and re.search(r'\bdata-fits="(yes|no)"', root[0])
    if not fits:
        raise Stop("Chrome 沒有排好海報。請更新 Google Chrome，再執行一次。")
    if fits[1] == "yes":
        return poster, []
    return poster, re.search(r'\bdata-tight="([^"]*)"', root[0])[1].split()


def _file_name(title: str) -> str:
    return f"screen-{POSTER_PICTURES.index(title)}.png"


def _html(entry: Entry, ratios: dict[str, float]) -> str:
    poster = entry.poster
    variables = css_variables(entry.info.get("配色", DEFAULT_PALETTE))
    styles = "\n".join(
        (ASSETS / name).read_text("utf-8") for name in ("poster.css", "diagram.css")
    )
    data = script_data({"architecture": poster.architecture, "flow": poster.flow})

    def text(name: str) -> str:
        fields = poster.sections.get(name, {})
        return _both(fields.get("中文") or EMPTY, fields.get("英文", ""), "p")

    return f"""<!DOCTYPE html>
<html lang="zh-Hant">
<head>
<meta charset="utf-8">
<title>海報</title>
<style>:root{{{variables}}}
{styles}</style>
</head>
<body>
<main>
<header class="header" data-name="作品名稱和一句話介紹">
<div data-column><h1><span>{escape(entry.texts.get("作品名稱_中文", EMPTY))}</span></h1>
<p class="name" lang="en">{escape(entry.texts.get("作品名稱_英文", ""))}</p></div>
<div data-column>{text("一句話介紹")}</div>
</header>
<section class="why" data-name="問題和做法">
<div data-column>{_heading("遇到的問題", "The problem")}{text("問題")}</div>
<div data-column>{_heading("我們的做法", "Our solution")}{text("做法")}</div>
</section>
<section class="architecture" data-name="系統架構圖">{
        _heading("系統架構圖", "System architecture", _all_planned(poster.architecture))
    }{_diagram(poster.architecture)}</section>
<section class="flow" data-name="功能流程圖">{
        _heading("功能流程圖", "How it works", _all_planned(poster.flow))
    }{_diagram(poster.flow)}</section>
{_screens(entry, ratios)}
<footer class="footer" data-name="最下面三欄">{_technology(entry)}{_result(entry)}{
        _next_steps(entry)
    }</footer>
</main>
<script type="application/json" id="data">{data}</script>
<script>{(ASSETS / "diagram.js").read_text("utf-8")}</script>
<script>{(ASSETS / "poster.js").read_text("utf-8")}</script>
</body>
</html>
"""


def _both(chinese: str, english: str, tag: str = "span") -> str:
    return (
        f'<{tag} class="zh">{escape(chinese)}</{tag}>'
        f'<{tag} class="en" lang="en">{escape(english)}</{tag}>'
    )


def _heading(chinese: str, english: str, extra: str = "") -> str:
    return f"<h2>{_both(chinese, english)}{extra}</h2>"


def _diagram(content: dict | None) -> str:
    return '<div class="diagram"></div>' if content else f'<p class="empty">{EMPTY}</p>'


def _all_planned(content: dict | None) -> str:
    return ALL_PLANNED if content and content["allPlanned"] else ""


def _screens(entry: Entry, ratios: dict[str, float]) -> str:
    shown = [entry.pictures[t] for t in POSTER_PICTURES if t in entry.pictures]
    mocks = sum(picture.is_mock for picture in shown)
    if not mocks:
        heading = _heading("實際畫面", "Real screens")
    elif mocks < len(shown):
        heading = _heading("實際畫面和示意圖", "Real screen and mock picture")
    else:
        heading = _heading("畫面示意圖", "Mock pictures")
    screens = "".join(
        _screen(entry, title, ratios.get(title)) for title in POSTER_PICTURES
    )
    return (
        f'<section class="screens" data-name="實際畫面">{heading}'
        f'<div class="pair">{screens}</div></section>'
    )


def _screen(entry: Entry, title: str, ratio: float | None) -> str:
    picture = entry.pictures.get(title)
    if not picture or not ratio:
        return f'<div class="screen"><p class="empty">{EMPTY}</p></div>'
    marks = entry.poster.group(f"{title}重點")
    framed = {
        number: place
        for number, mark in enumerate(marks, 1)
        if (place := places.parse(mark.get("位置", "")))
    }
    frames = "".join(
        _frame(number, place, [other for other in framed.values() if other != place])
        for number, place in framed.items()
    )
    captions = "".join(
        f'<div class="mark"><span class="number">{number}</span><div>'
        f'<span class="zh"><span>{escape(mark.get("中文", ""))}</span>'
        f"{PLANNED if mark.get('預計') == '是' else ''}</span>"
        f'<span class="en" lang="en">{escape(mark.get("英文", ""))}</span></div></div>'
        for number, mark in enumerate(marks, 1)
    )
    mock = '<span class="mock">示意圖</span>' if picture.is_mock else ""
    return (
        f'<div class="screen"><div class="shot" data-ratio="{ratio:.5f}">'
        f'<img src="{_file_name(title)}" alt="">{frames}{mock}</div>'
        f'<div class="captions">{captions}</div></div>'
    )


def _frame(number: int, place: places.Place, others: list[places.Place]) -> str:
    """重點的框和號碼。號碼在圖的哪一邊由 poster.js 決定。"""
    sides = [side for other in others for side in place.touching_sides(other)]
    # 相鄰的兩個框共用一條線，才不會蓋住對方的內容。
    name = " ".join(["frame", *(f"shares-{side}" for side in sides)])
    across, down = 100 / len(places.COLUMNS), 100 / places.ROWS
    return (
        f'<div class="{name}" style="left:{place.left * across:.4f}%;'
        f"top:{place.top * down:.4f}%;"
        f"width:{(place.right - place.left) * across:.4f}%;"
        f'height:{(place.bottom - place.top) * down:.4f}%"></div>'
        f'<span class="number">{number}</span>'
    )


def _rows(rows: list[dict[str, str]], first: str, second: str) -> str:
    cells = "".join(
        f"<b>{escape(row.get(first, ''))}</b><div>{escape(row.get(second, ''))}</div>"
        for row in rows
    )
    english = ", ".join(row["英文"] for row in rows if row.get("英文"))
    if not rows:
        return f'<p class="empty">{EMPTY}</p>'
    return (
        f'<div class="rows">{cells}</div><p class="all-en" lang="en">'
        f"{escape(english[:1].upper() + english[1:])}</p>"
    )


def _technology(entry: Entry) -> str:
    rows = _rows(entry.poster.group("技術"), "用途", "工具")
    return f"<div data-column>{_heading('技術和 AI', 'Built with')}{rows}</div>"


def _next_steps(entry: Entry) -> str:
    rows = _rows(entry.poster.group("接下來"), "時間", "事")
    return f"<div data-column>{_heading('接下來', 'Next steps', PLANNED)}{rows}</div>"


def _result(entry: Entry) -> str:
    fields = entry.poster.sections.get("測試結果")
    chinese, english = (fields or {}).get("中文", ""), (fields or {}).get("英文", "")
    if not fields:
        body = f'<p class="empty">{EMPTY}</p>'
    elif fields.get("狀態") == NOT_TESTED:
        body = (
            '<p class="untested">尚未測試</p><p class="en" lang="en">Not tested yet</p>'
        )
        if chinese:
            body += (
                f'<p class="zh plan"><span>{escape(chinese)}</span></p>'
                f'<p class="en" lang="en">Planned: {escape(english)}</p>'
            )
    else:
        number, slash, total = (
            # 檢查接受全形的數字和「／」，所以這裡也要換成半形。
            unicodedata.normalize("NFKC", fields.get("數字", "")).partition("/")
        )
        score = (
            f"<strong>{escape(number)}"
            + (f"<small>/{escape(total)}</small>" if slash else "")
            + "</strong>"
            if number
            else ""
        )
        miss = fields.get("沒成功", "")
        body = (
            f'<div class="score">{score}<span class="zh">{escape(chinese)}</span></div>'
            + (f'<p class="zh">{escape(miss)}</p>' if miss else "")
            + f'<p class="en" lang="en">{escape(english)}</p>'
        )
    heading = _heading("測試結果", "User test")
    return f'<div class="result" data-column>{heading}{body}</div>'
