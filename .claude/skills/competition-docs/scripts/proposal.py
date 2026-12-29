"""育秀盃企劃書的版面。所有學生的企劃書都用同一個版面。"""

import re
import shutil
import tempfile
from collections.abc import Mapping
from html import escape
from pathlib import Path

import chrome
import markup
import pictures
from palettes import DEFAULT_PALETTE, css_variables
from pypdf import PdfReader
from workspace import Stop
from yuxiu_entry import (
    DECLARATIONS,
    EMPTY,
    MAX_BYTES,
    PICTURE_FIELDS,
    WORKS,
    Entry,
    Picture,
)

ASSETS = Path(__file__).parent.parent / "assets"
EMPTY_PARAGRAPH = f'<p class="empty">{EMPTY}</p>'
# 圖片放進 PDF 前先縮小：長邊像素、JPEG 品質。檔案太大時改用下一組。
PICTURE_SIZES = [(1800, 88), (1400, 75)]


def make_pdf(entry: Entry, works: Mapping[str, Path], target: Path) -> tuple[int, bool]:
    """產生企劃書，回傳頁數和「架構圖是不是放得下」。

    works 是排好的作品圖片，和另外上傳的相同。
    """
    browser = chrome.find_chrome()
    with tempfile.TemporaryDirectory() as name:
        folder = Path(name)
        page = folder / "proposal.html"
        page.write_text(_html(entry), "utf-8")
        printed = folder / "proposal.pdf"
        for side, quality in PICTURE_SIZES:
            for title, picture in entry.pictures.items():
                _shrink(
                    works.get(title, picture.path),
                    folder / _file_name(title),
                    side,
                    quality,
                )
            printed.unlink(missing_ok=True)
            dom = chrome.print_pdf(browser, page, printed)
            if printed.stat().st_size < MAX_BYTES:
                break
        shutil.copyfile(printed, target)
    fits = re.search(r'<html[^>]*\bdata-fits="(yes|no)"', dom)
    if not fits:
        raise Stop("Chrome 沒有排好企劃書。請更新 Google Chrome，再執行一次。")
    return len(PdfReader(target).pages), fits[1] == "yes"


def _shrink(source: Path, target: Path, side: int, quality: int) -> None:
    image = pictures.open_flat(source)
    image.thumbnail((side, side))
    image.save(target, "JPEG", quality=quality)


def _file_name(title: str) -> str:
    return f"picture-{list(PICTURE_FIELDS).index(title)}.jpg"


def _html(entry: Entry) -> str:
    text = entry.texts.get

    def chapter(title: str, *parts: str) -> str:
        return f"<section><h2>{title}</h2>{''.join(parts)}</section>"

    def body(name: str) -> str:
        return markup.to_html(text(name, "")) or EMPTY_PARAGRAPH

    def value(content: str | None) -> str:
        return escape(content) if content else EMPTY

    info = entry.info
    styles, *scripts = (
        "\n".join((ASSETS / file).read_text("utf-8") for file in files)
        for files in (
            ("proposal.css", "diagram.css"),
            ("diagram.js",),
            ("proposal.js",),
        )
    )
    data = markup.script_data(entry.poster.architecture)
    declaration = "".join(
        f"<p>{'■' if info.get('舊作聲明') == choice else '□'} {sentence}</p>"
        for choice, sentence in DECLARATIONS.items()
    )
    name = text("作品名稱_中文")
    return f"""<!DOCTYPE html>
<html lang="zh-Hant">
<head>
<meta charset="utf-8">
<title>{escape(name or "作品")} 企劃書</title>
<style>:root{{{css_variables(info.get("配色", DEFAULT_PALETTE))}}}
{styles}</style>
</head>
<body>
<header>
<p class="competition">第 24 屆育秀盃創意獎｜數位應用類 高中職組</p>
<h1>初賽作品企劃書</h1>
<table>
<tr><th>參賽編號</th><td>{value(info.get("競賽編號"))}</td></tr>
<tr><th>隊伍名稱</th><td>{value(info.get("隊伍名稱"))}</td></tr>
<tr><th>作品名稱（中文）</th><td>{value(name)}</td></tr>
<tr><th>作品名稱（英文）</th><td lang="en">{value(text("作品名稱_英文"))}</td></tr>
</table>
</header>
{
        chapter(
            "作品說明介紹",
            body("作品說明_中文"),
            f'<div lang="en" class="english">{body("作品說明_英文")}</div>',
        )
    }
{chapter("作品動機", body("作品動機"))}
{chapter("執行計劃（使用 AI 工具、執行方法）", body("執行計劃"))}
{
        chapter(
            "功能介紹、系統架構、操作介面、規格說明",
            body("功能介紹"),
            _architecture(entry),
            _figures(entry.pictures, ["畫面1", "畫面2", "畫面3"], "screens"),
        )
    }
{chapter("預期結果、用途、影響、效益", body("預期結果"))}
{chapter("作品圖", _figures(entry.pictures, list(WORKS), "wide"))}
{chapter("參與其它競賽、修改舊作說明", body("其它競賽"), declaration)}
<script type="application/json" id="data">{data}</script>
<script>{scripts[0]}</script>
<script>{scripts[1]}</script>
</body>
</html>
"""


def _architecture(entry: Entry) -> str:
    """架構圖由 proposal.js 畫，資料和海報的一樣。圖說是固定的字。"""
    architecture = entry.poster.architecture
    if not architecture:
        return f'<p class="empty">系統架構圖{EMPTY}</p>'
    note = "，全部都是預計" if architecture["allPlanned"] else ""
    return (
        '<figure class="architecture"><div class="frame"><div class="drawing">'
        '<div class="diagram"></div></div></div>'
        f"<figcaption>系統架構圖（號碼是主流程的順序{note}）</figcaption></figure>"
    )


def _figures(entries: Mapping[str, Picture], titles: list[str], style: str) -> str:
    # 作品圖片裡已經有「示意圖」的標記，不用再加一次。
    figures = [
        f'<figure><div class="picture"><img src="{_file_name(title)}" alt="">'
        + (
            '<span class="mock">示意圖</span>'
            if picture.is_mock and title not in WORKS
            else ""
        )
        + f"</div><figcaption>{escape(picture.caption)}</figcaption></figure>"
        for title in titles
        if (picture := entries.get(title))
    ]
    if not figures:
        return '<p class="empty">（圖片尚未填寫或尚未確認）</p>'
    return f'<div class="figures {style}">{"".join(figures)}</div>'
