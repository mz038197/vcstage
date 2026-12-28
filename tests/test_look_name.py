"""The name and the logo of the 外觀 (docs/adr/0023): the top of the menu, the tab icon and the tab title.

The tests open VCStage with a temporary project and read what the browser gets. look_name_page.js runs the page itself.
"""

import base64
import json
import os
import re
import subprocess
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest
import requests
from clients import another_computer, this_computer

from shell import agent_window, my_tools_page, server

REPO = Path(__file__).resolve().parent.parent
STATIC = REPO / "shell" / "static"
ICON, NAME = "/static/look-icon", "/static/look-name.json"
ORIGINAL_ICON = (STATIC / "favicon.svg").read_bytes()
SVG_NAME = "{http://www.w3.org/2000/svg}"
QUIET = {"title": "", "items": []}


@pytest.fixture
def stage(tmp_path, monkeypatch):
    """The stage of a temporary project, with no 外觀."""
    folder = tmp_path / "stage"
    folder.mkdir()
    monkeypatch.setattr(server, "STAGE", folder)
    monkeypatch.setattr(server, "AGENTS_FILE", tmp_path / "agents.json")
    files = next(route.app for route in server.app.routes if route.name == "stage")   # /stage/ got its folder at the start
    monkeypatch.setattr(files, "all_directories", [folder])
    return folder


@pytest.fixture
def save(stage):
    """save(settings, {"logo.png": bytes}): the Coding Agent writes the 外觀."""
    def write(settings, files=None):
        (stage / "look").mkdir(exist_ok=True)
        (stage / "look" / "look.json").write_text(json.dumps(settings), encoding="utf-8")
        for name, content in (files or {}).items():
            (stage / "look" / name).parent.mkdir(exist_ok=True)
            (stage / "look" / name).write_bytes(content)
    return write


@pytest.fixture
def ports(stage):
    """我的工具 and the 確認視窗 of the same project."""
    opened = [my_tools_page.start(stage.parent, 8790)]
    try:
        opened.append(agent_window.start(stage.parent, 8790, agent_window.AgentWork(*(4 * [lambda *_given, **_more: {}]))))
        yield opened
    finally:
        for port in opened:
            port.stop()


def of_port(port, path):
    return requests.get(port.url[:-1] + path, headers={"Sec-Fetch-Site": "same-origin"}, timeout=10)


def names():
    return this_computer().get(NAME).json()


def icon():
    answer = this_computer().get(ICON)
    assert answer.status_code == 200
    return answer


def letter():
    """The text in the tab icon that VCStage draws."""
    assert icon().headers["content-type"].startswith("image/svg+xml")
    root = ET.fromstring(icon().content)
    assert {one.tag for one in root.iter()} == {SVG_NAME + "svg", SVG_NAME + "rect", SVG_NAME + "text"}
    return root.find(SVG_NAME + "text").text


def problem():
    return this_computer().get("/api/look").json()


def screen(answer, hash_=""):
    """What look_name_page.js sees. answer: of NAME, or None when it does not come."""
    done = subprocess.run(["node", str(REPO / "tests" / "look_name_page.js"), str(STATIC),
                           "none" if answer is None else json.dumps(answer), hash_],
                          capture_output=True, encoding="utf-8", timeout=30)
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


# --- no name and no logo: as before


@pytest.mark.parametrize("settings", [None, {}, {"mode": "dark"}, {"name": ""}, {"name": "  "}, {"logo": ""}])
def test_without_a_name_and_a_logo_all_is_as_before(save, settings):
    if settings is not None:
        save(settings)
    assert icon().content == ORIGINAL_ICON
    assert icon().headers["content-type"].startswith("image/svg+xml")
    assert problem() == QUIET
    assert screen(names()) == {"titles": ["菜單 · VCStage"], "wordmark": True, "own": False, "parts": []}


def test_the_page_opens_also_when_the_name_does_not_come():
    assert screen(None) == {"titles": ["菜單 · VCStage"], "wordmark": True, "own": False, "parts": []}


# --- a name


def test_a_name_is_at_the_top_of_the_menu_in_the_tab_and_in_the_tab_icon(save):
    save({"name": " 小明點心店 "})
    assert screen(names()) == {"titles": ["菜單 · 小明點心店"], "wordmark": False, "own": True, "parts": ["小明點心店"]}
    assert screen(names(), "#tools")["titles"] == ["我的工具 · 小明點心店"]
    assert letter() == "小"
    assert problem() == QUIET


@pytest.mark.parametrize("name, first", [
    ("bakery", "b"), ("🍮 布丁", "🍮"), ("👩🏽‍🍳 小美", "👩🏽‍🍳"), ("🇹🇼🇯🇵", "🇹🇼"), ("1️⃣ 班", "1️⃣"), ("❤️店", "❤️"),
    ("e\u0301clair", "é"), ("🏴󠁧󠁢󠁥󠁮󠁧󠁿 shop", "🏴󠁧󠁢󠁥󠁮󠁧󠁿"), ("\u200b小明", "小"), ("<b>", "<"), ("&amp;", "&"), ("\"'", '"')])
def test_the_tab_icon_has_the_whole_first_character(save, name, first):
    save({"name": name})
    assert letter() == first
    assert problem() == QUIET


def test_the_letter_has_the_colours_of_the_buttons(save):
    def colours():
        root = ET.fromstring(icon().content)
        return root.find(SVG_NAME + "rect").get("fill"), root.find(SVG_NAME + "text").get("fill")
    save({"name": "小"})
    assert colours() == ("#047857", "#ffffff")
    save({"name": "小", "light": {"accent": "#ffe08a"}, "dark": {"accent": "#111111"}})
    assert colours() == ("#ffe08a", "#000000")
    save({"name": "小", "mode": "dark", "light": {"accent": "#ffe08a"}, "dark": {"accent": "#111111"}})
    assert colours() == ("#111111", "#ffffff")


def test_special_signs_in_a_name_are_only_text(save):
    name = "<img src=x onerror=alert(1)>&lt;\"'`</title><script>"
    save({"name": name})
    assert screen(names())["parts"] == [name]
    assert screen(names())["titles"] == ["菜單 · " + name]
    assert name not in this_computer().get("/").text
    assert this_computer().get(NAME).headers["content-type"].startswith("application/json")
    save({"name": "a\n\tb"})
    assert names()["name"] == "a b"


@pytest.mark.parametrize("name", [5, None, ["小明"], "\u0000小明", "\ud83d", "小\uffff", "\u200b\u200d", "很" * 61])
def test_a_name_that_vcstage_cannot_use(save, name):
    """The colours stay: they are easy to read without the name."""
    save({"name": name, "mode": "dark"})
    assert names() == {"name": "", "logo": False}
    assert icon().content == ORIGINAL_ICON
    assert "color-scheme:dark" in this_computer().get("/static/look.css").text
    said = problem()
    assert "stage/look/look.json" in said["title"] and "Coding Agent" in said["title"] and "原本的顏色" not in said["title"]
    assert len(said["items"]) == 1 and "名稱（name）" in said["items"][0]


def test_the_name_stays_when_a_colour_is_wrong(save):
    save({"name": "小明點心店", "light": {"accent": "blue"}})
    assert names()["name"] == "小明點心店"
    assert "原本的顏色" in problem()["title"] and "名稱" not in problem()["title"]
    assert ET.fromstring(icon().content).find(SVG_NAME + "rect").get("fill") == "#047857"


def test_a_file_that_vcstage_cannot_read_takes_the_name_away_too(stage, save):
    save({"name": "小明點心店"})
    (stage / "look" / "look.json").write_text("{", encoding="utf-8")
    assert names() == {"name": "", "logo": False}
    assert "名稱" in problem()["title"]


# --- the three ports and the classmates


def test_each_page_of_vcstage_has_the_tab_icon_of_the_student(save, ports):
    pages = [this_computer().get("/").text, *(requests.get(port.url, timeout=10).text for port in ports),
             agent_window.return_page("連結好了", "可以關掉", 200).body.decode()]
    for page in pages:
        assert re.findall(r'<link rel="icon"[^>]*>', page) == [f'<link rel="icon" href="{ICON}">']
    for name in ("小明", "大華"):
        save({"name": name})
        assert icon().headers["cache-control"] == "no-store" == this_computer().get(NAME).headers["cache-control"]
        for port in ports:
            answer = of_port(port, ICON)
            assert (answer.status_code, answer.content, answer.headers["cache-control"]) == (200, icon().content, "no-store")
            assert answer.headers["content-type"] == icon().headers["content-type"]


def test_a_classmate_sees_the_name_and_the_icon_and_not_the_problem(save):
    save({"name": "小明"})
    assert another_computer().get(NAME).json() == {"name": "小明", "logo": False}
    assert another_computer().get(ICON).content == icon().content
    assert another_computer().get("/api/look").status_code == 403


def test_the_messages_of_the_program_keep_its_name(save):
    save({"name": "小明點心店"})
    save({"name": "小明點心店", "shadow": 1})
    assert "VCStage" in problem()["title"] and "小明點心店" not in problem()["title"]


# --- a logo


PNG = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAIAAAACCAIAAAD91JpzAAAAEklEQVR4nGM8EaDBwMDAxAAGAA/KAUR0s/I7AAAAAElFTkSuQmCC")
JPG = base64.b64decode(
    "/9j/4AAQSkZJRgABAQAAAQABAAD/2wBDAKBueIx4ZKCMgoy0qqC+8P//8Nzc8P////////////////////////////////////////////////"
    "//////////2wBDAaq0tPDS8P//////////////////////////////////////////////////////////////////////////////wAARCAAC"
    "AAIDASIAAhEBAxEB/8QAHwAAAQUBAQEBAQEAAAAAAAAAAAECAwQFBgcICQoL/8QAtRAAAgEDAwIEAwUFBAQAAAF9AQIDAAQRBRIhMUEGE1FhBy"
    "JxFDKBkaEII0KxwRVS0fAkM2JyggkKFhcYGRolJicoKSo0NTY3ODk6Q0RFRkdISUpTVFVWV1hZWmNkZWZnaGlqc3R1dnd4eXqDhIWGh4iJipKT"
    "lJWWl5iZmqKjpKWmp6ipqrKztLW2t7i5usLDxMXGx8jJytLT1NXW19jZ2uHi4+Tl5ufo6erx8vP09fb3+Pn6/8QAHwEAAwEBAQEBAQEBAQAAAA"
    "AAAAECAwQFBgcICQoL/8QAtREAAgECBAQDBAcFBAQAAQJ3AAECAxEEBSExBhJBUQdhcRMiMoEIFEKRobHBCSMzUvAVYnLRChYkNOEl8RcYGRom"
    "JygpKjU2Nzg5OkNERUZHSElKU1RVVldYWVpjZGVmZ2hpanN0dXZ3eHl6goOEhYaHiImKkpOUlZaXmJmaoqOkpaanqKmqsrO0tba3uLm6wsPExc"
    "bHyMnK0tPU1dbX2Nna4uPk5ebn6Onq8vP09fb3+Pn6/9oADAMBAAIRAxEAPwBKKKKks//Z")
WEBP = base64.b64decode("UklGRjAAAABXRUJQVlA4ICQAAABwAQCdASoCAAIACQCsJaACdAFAAAD+rhdcLZZk/i7sRxigAAA=")
SVG = b'<?xml version="1.0"?>\n<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 9 9"><circle cx="4" cy="4" r="4"/></svg>'
BAD_SVG = (b'<svg xmlns="http://www.w3.org/2000/svg" onload="alert(1)"><script>alert(2)</script>'
           b'<script href="/static/js/util.js"/></svg>')


@pytest.mark.parametrize("name, content, kind", [
    ("logo.png", PNG, "image/png"), ("logo.jpg", JPG, "image/jpeg"), ("logo.JPEG", JPG, "image/jpeg"),
    ("logo.webp", WEBP, "image/webp"), ("logo.svg", SVG, "image/svg+xml"), ("圖/我的 logo.svg", b"\xef\xbb\xbf" + SVG[22:], "image/svg+xml"),
    ("really-a-png.jpg", PNG, "image/png")])
def test_a_logo_is_in_the_menu_and_in_each_tab_icon(save, ports, name, content, kind):
    save({"name": "小明點心店", "logo": name}, {name: content})
    for answer in (icon(), another_computer().get(ICON), *(of_port(port, ICON) for port in ports)):
        assert (answer.status_code, answer.content, answer.headers["content-type"]) == (200, content, kind)
        assert answer.headers["x-content-type-options"] == "nosniff" and answer.headers["cache-control"] == "no-store"
    assert screen(names()) == {"titles": ["菜單 · 小明點心店"], "wordmark": False, "own": True,
                               "parts": [{"tag": "img", "src": ICON, "alt": ""}, "小明點心店"]}
    assert problem() == QUIET


def test_a_logo_without_a_name(save):
    """The tab keeps the name of the program, because there is no other one."""
    save({"logo": "logo.png"}, {"logo.png": PNG})
    assert screen(names()) == {"titles": ["菜單 · VCStage"], "wordmark": False, "own": True,
                               "parts": [{"tag": "img", "src": ICON, "alt": "VCStage"}]}


def test_no_script_of_an_svg_runs_when_somebody_opens_its_address(save, ports):
    save({"logo": "logo.svg"}, {"logo.svg": BAD_SVG, "Other.SVG": BAD_SVG})
    answers = [icon(), *(of_port(port, ICON) for port in ports),
               *(this_computer().get("/stage/look/" + name) for name in ("logo.svg", "Other.SVG"))]
    for answer in answers:
        assert answer.content == BAD_SVG
        policies = [part.strip() for part in re.split("[;,]", answer.headers["content-security-policy"])]
        assert "sandbox" in policies and "default-src 'none'" in policies
        # The policies of the port and of the image are both in force, so the strict one wins.
        assert "," in answer.headers["content-security-policy"] or not any(part.startswith("script-src") for part in policies)


def test_the_other_files_of_the_stage_have_no_new_rule(stage, save):
    save({}, {"photo.png": PNG})
    (stage / "drawing.svg").write_bytes(SVG)
    for path in ("/stage/drawing.svg", "/stage/look/photo.png"):
        assert "content-security-policy" not in this_computer().get(path).headers


# --- a logo that VCStage cannot use


WRONG = {   # the text in look.json, the files, and a word of the message
    "no file": ("logo.png", {}, "找不到"),
    "a file in no folder": ("a/b/logo.png", {}, "找不到"),
    "a folder": ("pictures", {"pictures/a.png": PNG}, "資料夾"),
    "the folder itself": (".", {}, "資料夾"),
    "a text": ("logo.png", {"logo.png": b"hello"}, "PNG、JPG、WebP 或 SVG"),
    "an empty file": ("logo.png", {"logo.png": b""}, "PNG、JPG、WebP 或 SVG"),
    "a GIF": ("logo.gif", {"logo.gif": b"GIF89a" + bytes(40)}, "PNG、JPG、WebP 或 SVG"),
    "a page": ("logo.svg", {"logo.svg": b"<html><body><svg/></body></html>"}, "PNG、JPG、WebP 或 SVG"),
    "half an SVG": ("logo.svg", {"logo.svg": SVG[:-8]}, "PNG、JPG、WebP 或 SVG"),
    "an SVG with an unknown encoding": ("logo.svg", {"logo.svg": b'<?xml version="1.0" encoding="none"?><svg/>'}, "PNG、JPG、WebP 或 SVG"),
    "half a PNG": ("logo.png", {"logo.png": PNG[:-14]}, "PNG、JPG、WebP 或 SVG"),
    "half a WebP": ("logo.webp", {"logo.webp": WEBP[:-9]}, "PNG、JPG、WebP 或 SVG"),
    "only the start of a JPG": ("logo.jpg", {"logo.jpg": JPG[:20]}, "PNG、JPG、WebP 或 SVG"),
    "too big": ("logo.png", {"logo.png": PNG + bytes(5_000_000)}, "5 MB"),
    "a number": (5, {}, "檔名"),
    "no value": (None, {}, "檔名"),
    "a sign that no file has": ("logo\u0000.png", {}, "檔名"),
    "half of an emoji": ("\ud83d.png", {}, "檔名"),
}


@pytest.mark.parametrize("logo, files, word", WRONG.values(), ids=WRONG)
def test_a_logo_that_cannot_be_opened(save, logo, files, word):
    """VCStage opens, says it, and uses the name and the colours: they are good without the logo."""
    save({"name": "小明點心店", "logo": logo, "mode": "dark"}, files)
    assert this_computer().get("/").status_code == 200
    assert names() == {"name": "小明點心店", "logo": False}
    assert letter() == "小"
    assert "color-scheme:dark" in this_computer().get("/static/look.css").text
    said = problem()
    assert "stage/look/look.json" in said["title"] and "原本的顏色" not in said["title"]
    assert len(said["items"]) == 1 and "logo" in said["items"][0] and word in said["items"][0]


def test_a_wrong_logo_without_a_name_gives_the_wordmark(save):
    save({"logo": "logo.png"})
    assert icon().content == ORIGINAL_ICON
    assert screen(names())["wordmark"] is True


def outside_paths(stage):
    return ["../secret.png", "..\\secret.png", "a/../../secret.png", str(stage / "secret.png"), (stage / "secret.png").as_posix(),
            "/secret.png", "\\secret.png", "C:secret.png", "//server/share/secret.png", "file:///secret.png", "http://example.com/a.png",
            "logo.png:secret"]


def test_a_logo_cannot_come_from_another_folder(stage, save):
    (stage / "secret.png").write_bytes(PNG)
    for path in outside_paths(stage):
        save({"logo": path}, {"logo.png": PNG, "a/logo.png": PNG})
        assert names() == {"name": "", "logo": False}, path
        assert icon().content == ORIGINAL_ICON
        assert "stage/look/" in problem()["items"][0]


def link_to_folder(link, folder):
    if os.name == "nt":   # a symbolic link needs a right that a student does not have. A junction needs none
        import _winapi
        _winapi.CreateJunction(str(folder), str(link))
    else:
        link.symlink_to(folder, target_is_directory=True)


def test_a_link_in_the_folder_cannot_lead_outside(stage, save, tmp_path):
    (tmp_path / "private").mkdir()
    (tmp_path / "private" / "photo.png").write_bytes(PNG)
    save({"logo": "album/photo.png"})
    link_to_folder(stage / "look" / "album", tmp_path / "private")
    assert (stage / "look" / "album" / "photo.png").read_bytes() == PNG
    assert icon().content == ORIGINAL_ICON
    assert "stage/look/" in problem()["items"][0]
    save({"logo": "same/logo.png"}, {"inside/logo.png": PNG})
    link_to_folder(stage / "look" / "same", stage / "look" / "inside")
    assert icon().content == PNG


def test_a_logo_that_another_program_has_locked(save, monkeypatch):
    save({"logo": "logo.png"}, {"logo.png": PNG})
    real = Path.open

    def locked(path, *given, **more):
        if path.name == "logo.png":
            raise PermissionError(13, "in use")
        return real(path, *given, **more)
    monkeypatch.setattr(Path, "open", locked)
    assert icon().content == ORIGINAL_ICON
    assert "讀不到" in problem()["items"][0]


def test_a_wrong_logo_and_a_wrong_colour_are_both_on_the_screen(save):
    save({"name": "小明", "logo": "logo.png", "light": {"accent": "blue"}})
    said = problem()
    assert "原本的顏色" in said["title"]
    assert ["light.accent" in said["items"][0], "logo" in said["items"][1]] == [True, True]
    assert names() == {"name": "小明", "logo": False}
