"""The fonts and the round corners of the 外觀 (docs/adr/0023), in stage/look/look.json next to the colours.

As in test_look_colours.py, the tests read what the browser gets, and on_screen() finds the values as the browser does.
"""

import os
import re
import subprocess

import pytest
import requests
from clients import another_computer, this_computer
from test_look_colours import (LOOK, REPO, look_css, on_screen, ports, problem, rules, save, shell_css,   # noqa: F401 (fixtures)
                               stage, style_of)

EXAMPLES = ("index.html", "agent-example.html")


def sheets() -> dict:
    """The CSS of VCStage and of the two example pages."""
    found = {path.name: path.read_text(encoding="utf-8") for path in (REPO / "shell" / "static").rglob("*.css")}
    return found | {name: style_of((REPO / "stage" / name).read_text(encoding="utf-8")) for name in EXAMPLES}


def corners(css, factor):
    """{selector: the corners in px}, the way the browser counts them."""
    def px(value):
        part = re.fullmatch(r"calc\((\d+)px \* var\(--corners\)\)", value)
        return f"{int(part[1]) * factor:g}px" if part else value
    return {selector: " ".join(px(value) for value in re.findall(r"calc\(.*?\)\)|\S+", values["border-radius"]))
            for _, selector, values in rules(css) if "border-radius" in values}


# --- round corners

# What was on the screen before the 外觀 had round corners
CORNERS_BEFORE = {
    "style.css": {".card": "8px", ".save": "7px", "nav a": "6px", ".view iframe": "10px", ".choose": "12px", "code": "4px",
                  ".source:first-of-type": "8px 8px 0 0", ".source:last-of-type": "0 0 8px 8px", ".whomenu .more": "0 0 7px 7px",
                  ".bubble": "14px 14px 3px 14px", ".agents .who": "3px", ".caret": "1px"},
    "window.css": {".win": "12px", ".choice": "10px", ".side": "8px"},
    "tools.css": {".pick-tool": "8px", ".mark": "5px", "dl>div": "6px"},
    "edit.css": {".editor": "8px", ".edit-bar .say": "7px"},
    "index.html": {".panel": "16px", ".step": "12px", ".step b": "7px", "form button": "10px", "code": "5px"},
    "agent-example.html": {".panel": "16px", "#ask": "10px", ".amount button": "10px"},
}
ROUND = {
    "style.css": {".mockbadge": "99px", ".card h2 .num": "99px", ".light": "99px", ".light i": "99px",
                  ".light:is(.good,.red)::before": "99px", ".dot": "99px", ".authbadge": "99px",
                  "#conn-chip": "99px", ".thumb button": "50%", "#dock-reopen": "999px"},
    "index.html": {".tag": "99px", ".tag::before": "50%", ".check": "50%"},
    "agent-example.html": {".tag": "99px", ".tag::before": "50%"},
}


def test_without_settings_each_corner_is_the_one_of_before(stage):
    assert on_screen("light", shell_css())["corners"] == on_screen("light", look_css())["corners"] == "1"
    for name, css in sheets().items():
        assert corners(css, 1).items() >= CORNERS_BEFORE.get(name, {}).items(), name


def test_each_corner_follows_the_one_number_and_circles_and_pills_stay():
    for name, css in sheets().items():
        square, very_round = corners(css, 0), corners(css, 2)
        kept = {selector: value for selector, value in square.items() if not re.fullmatch(r"0(px)?( 0(px)?)*", value)}
        assert kept == ROUND.get(name, {}), name
        assert very_round.items() >= kept.items()
    assert corners(shell_css(), 2)[".bubble"] == "28px 28px 6px 28px"
    assert corners(shell_css(), 2)[".source:last-of-type"] == "0 0 16px 16px"


@pytest.mark.parametrize("given, factor", [(0, "0"), (1, "1"), (2, "2"), (1.3, "1.3"), (0.5, "0.5"), (0.00001, "0"), (2.0, "2")])
@pytest.mark.parametrize("mode", ["auto", "dark"])
def test_the_number_of_the_student_is_on_each_page(save, mode, given, factor):
    save({"mode": mode, "corners": given})
    assert on_screen("light", look_css(), shell_css())["corners"] == factor
    assert problem() == {"title": "", "items": []}


@pytest.mark.parametrize("value", [-0.1, 2.1, True, False, None, "1", "1);}body{display:none", [1], {}, float("nan"), float("inf"), 10 ** 400])
def test_a_wrong_number_gives_the_whole_original_look(stage, save, value):
    original = look_css()
    save({"mode": "dark", "corners": value, "light": {"bg": "#123456"}})
    assert look_css() == original
    said = problem()
    assert "stage/look/look.json" in said["title"] and "圓角" in said["title"] and "Coding Agent" in said["title"]
    item, = said["items"]
    assert item.startswith("圓角（corners）是 ") and "0 到 2" in item


def test_corners_that_a_student_changed_in_style_css_stay_without_a_setting(save):
    old = shell_css().replace("--corners:1;", "--corners:0;")
    save({"light": {"accent": "#1d4ed8"}})
    assert on_screen("light", old, look_css())["corners"] == "0"


# --- fonts

# What the pages had before the 外觀 had fonts. It also ends each list of the student
DEFAULT = "-apple-system,BlinkMacSystemFont,'Segoe UI','Microsoft JhengHei',sans-serif"
WORDMARK = "'Segoe UI',-apple-system,BlinkMacSystemFont,Roboto,sans-serif"


def values(name, *css) -> dict:
    return next(values for _, selector, values in rules("".join(css)) if selector == name)


def names(css) -> dict:
    """The names on :root as they are written: on_screen() makes them small."""
    found = {}
    for wanted in (":where(:root)", ":root", ":root:root"):
        for media, selector, more in rules(css):
            if selector == wanted and not media:
                found |= more
    return found


def test_without_settings_each_font_is_the_one_of_before(stage):
    css = look_css()
    assert "@font-face" not in css
    seen = names(shell_css() + css)
    assert (seen["--font"], seen["--font-head"], seen["--wordmark"]) == (DEFAULT, "initial", WORDMARK)
    assert (names(css)["--font"], names(css)["--font-head"]) == (DEFAULT, "initial")   # a page has only look.css
    every = sheets()
    assert values("body", every["style.css"])["font"] == "14px/1.55 var(--font)"
    for page in EXAMPLES:
        assert values("body", every[page])["font"] == "15px/1.6 var(--font)"
    # "initial" is as no value, so a heading takes the font of the text around it, as before
    for name in ("style.css", *EXAMPLES):
        assert values(":where(h1,h2,h3)", every[name]) == {"font-family": "var(--font-head,inherit)"}
    # a button without a font of its own has the one of the browser. A rule with var() would take that away
    for css in (css, *every.values()):
        assert not [selector for _, selector, more in rules(css) if re.search(r"\b(button|input|select|textarea)\b", selector)
                    and "var(--font" in more.get("font", "") + more.get("font-family", "")]


def test_the_body_font_and_the_heading_font_of_the_student(save):
    save({"font": ["Segoe UI", "標楷體"], "font-head": ["DFKai-SB"]})
    css = look_css()
    seen = names(shell_css() + css)
    assert seen["--font"] == f"'Segoe UI','標楷體',{DEFAULT}"
    assert seen["--font-head"] == f"'DFKai-SB',{DEFAULT}"
    assert seen["--wordmark"] == WORDMARK   # the VCStage logo keeps its font (docs/adr/0001)
    # the browser gives a button its own font, so it needs a rule: weak, so font:inherit and a rule of the student win
    assert values(":where(button,input,select,textarea)", css) == {"font-family": "var(--font)"}
    assert problem() == {"title": "", "items": []}


def test_the_name_of_the_student_in_the_menu_has_the_heading_font():
    assert values("#own-brand", shell_css())["font-family"] == "var(--font-head,inherit)"


def test_a_wrong_font_or_corner_leaves_the_name(save):
    save({"name": "小明點心店", "font": ["serif"], "corners": 3})
    assert this_computer().get("/static/look-name.json").json()["name"] == "小明點心店"
    assert "名稱" not in problem()["title"] and len(problem()["items"]) == 2


def test_only_one_of_the_two_fonts(save):
    save({"font": ["Georgia"]})
    seen = names(shell_css() + look_css())
    assert (seen["--font"], seen["--font-head"], seen["--wordmark"]) == (f"'Georgia',{DEFAULT}", "initial", WORDMARK)
    save({"mode": "dark", "font-head": ["Georgia"]})
    css = look_css()
    seen = names(shell_css() + css)
    assert (seen["--font"], seen["--font-head"], seen["--wordmark"]) == (DEFAULT, f"'Georgia',{DEFAULT}", WORDMARK)
    assert "button" not in css


def test_the_fonts_of_code_do_not_change(save):
    before = {name: [(selector, more.get("font", more.get("font-family"))) for _, selector, more in rules(css)
                     if "mono" in more.get("font", "") + more.get("font-family", "")] for name, css in sheets().items()}
    assert before == {
        "style.css": [("code", "var(--mono)")], "window.css": [], "connection.css": [],
        "edit.css": [(".editor", "12.5px/1.65 var(--mono)")],
        "tools.css": [(".file", "var(--mono)"), (".program", "12.5px/1.65 var(--mono)")],
        "index.html": [("code", "ui-monospace,Consolas,monospace")], "agent-example.html": [("code", "ui-monospace,Consolas,monospace")]}
    save({"font": ["標楷體"], "font-head": ["標楷體"]})
    assert "mono" not in look_css()
    assert names(shell_css() + look_css())["--mono"] == "ui-monospace,'SF Mono',Menlo,Consolas,monospace"


def test_a_font_that_a_student_changed_in_style_css_stays_without_a_setting(save):
    old = shell_css().replace("--font:-apple-system,", "--font:Georgia,").replace("--wordmark:", "--wordmark:Georgia,")
    save({"mode": "light", "corners": 0})
    seen = names(old + look_css())
    assert seen["--font"].startswith("Georgia,") and seen["--wordmark"].startswith("Georgia,")


@pytest.mark.parametrize("name", ["標楷體", "Noto Sans TC", "DFKai-SB", "M PLUS 1p", "jf-openhuninn-2.0", "源ノ角ゴシック", "A_b+"])
def test_the_name_of_a_font_on_the_computer(save, name):
    save({"font": [name]})
    assert names(look_css())["--font"] == f"'{name}',{DEFAULT}"
    assert problem()["items"] == []


@pytest.mark.parametrize("value", ["a'b", 'a"b', "a;b", "a}b", "a{b", "a\\b", "a\nb", "a/*b", "a(b)", "a,b", "<b>", " a", "a ", "a\u3000b", "", "-a",
                                   "x" * 200, "var(--ink)", "@import", "\u0000", 3, None, ["Georgia"], "serif", "Sans-Serif", "system-ui"])
@pytest.mark.parametrize("key, item", [("font", "內文字型（font）"), ("font-head", "標題字型（font-head）")])
def test_a_wrong_name_gives_the_whole_original_look_and_brings_no_css(stage, save, value, key, item):
    original = look_css()
    save({"mode": "dark", key: ["Georgia", value]})
    assert look_css() == original
    said, = problem()["items"]
    assert said.startswith(item)
    assert "字型" in problem()["title"]


@pytest.mark.parametrize("value", ["Georgia", [], {}, None, 1, ["Georgia"] * 9])
def test_a_font_that_is_not_a_short_list(stage, save, value):
    original = look_css()
    save({"font": value})
    assert look_css() == original
    said, = problem()["items"]
    assert said.startswith("內文字型（font）") and '["標楷體"]' in said


# --- a font file in the project

WOFF2, WOFF, TTF, OTF = b"wOF2" + b"2" * 60, b"wOFF" + b"1" * 60, b"\x00\x01\x00\x00" + b"t" * 60, b"OTTO" + b"o" * 60


def font_urls(css) -> list:
    """The addresses that the browser asks for. They are next to look.css."""
    return ["/static/" + url for url in re.findall(r"url\(([^)]*)\)", css)]


@pytest.mark.parametrize("name, content, kind", [
    ("my-font.woff2", WOFF2, "font/woff2"), ("My Font.WOFF", WOFF, "font/woff"), ("我的字型.ttf", TTF, "font/ttf"), ("a.otf", OTF, "font/otf"),
    ("OpenSans-VariableFont_wdth,wght.ttf", TTF, "font/ttf"), ("Inter[opsz,wght].ttf", TTF, "font/ttf"), ("my font (1).woff2", WOFF2, "font/woff2")])
def test_each_port_gives_the_font_file_that_the_file_names(stage, save, ports, name, content, kind):
    save({"font": [name, "標楷體"]})
    (stage / "look" / name).write_bytes(content)
    css = look_css()
    assert problem() == {"title": "", "items": []}
    face = values("font-face", css.replace("@font-face", "font-face"))
    assert names(css)["--font"] == f"{face['font-family']},'標楷體',{DEFAULT}"
    url, = font_urls(css)
    assert name not in css
    answers = [this_computer().get(url)]
    for port in ports:
        answers.append(requests.get(port.url[:-1] + url, headers={"Sec-Fetch-Site": "same-origin"}, timeout=10))
        policy = answers[-1].headers["content-security-policy"]
        assert "font-src 'self';" in policy and "default-src 'none'" in policy
        assert requests.get(port.url[:-1] + url, headers={"Sec-Fetch-Site": "same-site"}, timeout=10).status_code == 403
        assert requests.get(port.url[:-1] + LOOK, headers={"Sec-Fetch-Site": "same-origin"}, timeout=10).text == css
    for answer in answers:
        assert (answer.status_code, answer.content) == (200, content)
        assert (answer.headers["content-type"], answer.headers["cache-control"]) == (kind, "no-store")
    assert another_computer().get(url).content == content   # as each file of the stage


def test_a_file_for_the_text_and_one_for_the_headings(stage, save):
    save({"font": ["a.woff2"], "font-head": ["b.ttf", "a.woff2"]})
    (stage / "look" / "a.woff2").write_bytes(WOFF2)
    (stage / "look" / "b.ttf").write_bytes(TTF)
    css = look_css()
    first, second = font_urls(css)
    assert [this_computer().get(url).content for url in (first, second)] == [WOFF2, TTF]
    text, head = (names(css)[key].split(",") for key in ("--font", "--font-head"))
    assert (head[1], len({text[0], head[0]})) == (text[0], 2)


def test_a_new_content_has_a_new_address_so_the_browser_reads_it(stage, save):
    save({"font": ["a.woff2"]})
    (stage / "look" / "a.woff2").write_bytes(WOFF2)
    before = look_css()
    (stage / "look" / "a.woff2").write_bytes(WOFF2 + b"more")
    assert font_urls(look_css()) != font_urls(before)


def test_only_a_font_of_the_look_has_an_address(stage, save):
    save({"font": ["a.woff2"]})
    for name in ("a.woff2", "b.woff2"):
        (stage / "look" / name).write_bytes(WOFF2)
    url = font_urls(look_css())[0].split("?")[0]
    assert this_computer().get(url).status_code == 200
    for other in (url.replace("1", "2"), url.replace("1", "0"), url.replace(".woff2", ".ttf"), "/static/b.woff2", "/static/look.json"):
        assert this_computer().get(other).status_code == 404
    save({"font": ["a.woff2"], "corners": 9})   # the original look has no font file
    assert this_computer().get(url).status_code == 404


@pytest.mark.parametrize("name", [
    "https://example.com/a.woff2", "//example.com/a.woff2", "http://example.com/font", "../a.woff2", "..\\a.woff2", "sub/a.woff2", "/a.woff2",
    "C:\\a.woff2", "C:a.woff2", "a.woff2:b", "..woff2", ".woff2", "%2e%2e%2fa.woff2", "a.ttc", "a.eot", "a'.woff2", "x" * 200 + ".woff2"])
def test_a_font_file_has_only_a_name(stage, save, name):
    original = look_css()
    for place in (stage, stage / "look", stage / "look" / "sub"):
        place.mkdir(exist_ok=True)
        (place / "a.woff2").write_bytes(WOFF2)
    save({"font": [name]})
    assert look_css() == original
    said, = problem()["items"]
    assert said.startswith("內文字型（font）") and "stage/look/" in said and "網址" in said and "檔名只能有" in said


@pytest.mark.parametrize("content, word", [(None, "沒有"), (b"", "不是字型檔"), (b"<html>not found</html>", "不是字型檔"), (WOFF, "不是字型檔"),
                                           (WOFF2 + b"2" * 5_000_000, "太大"), ("a folder", "沒有")])
def test_a_font_file_that_nobody_can_use(stage, save, content, word):
    original = look_css()
    save({"mode": "dark", "font-head": ["a.woff2"]})
    place = stage / "look" / "a.woff2"
    if content == "a folder":
        place.mkdir()
    elif content is not None:
        place.write_bytes(content)
    assert look_css() == original
    said, = problem()["items"]
    assert said.startswith("標題字型（font-head）") and '"a.woff2"' in said and word in said


def link(place, target, folder=False):
    """A link that needs no rights on Windows for a folder. For a file it can need them."""
    if folder and os.name == "nt":
        subprocess.run(["cmd", "/c", "mklink", "/J", str(place), str(target)], check=True, capture_output=True)
    else:
        place.symlink_to(target, target_is_directory=folder)


def test_a_link_out_of_the_folder_gives_nothing(stage, save, tmp_path):
    """Windows: a junction for the folder look, because a link to a file can need more rights there."""
    original = look_css()
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "a.woff2").write_bytes(WOFF2)
    (outside / "look.json").write_text('{"font": ["a.woff2"]}', encoding="utf-8")
    if os.name == "nt":
        link(stage / "look", outside, folder=True)
    else:
        save({"font": ["a.woff2"]})
        link(stage / "look" / "a.woff2", outside / "a.woff2")
    assert look_css() == original
    said, = problem()["items"]
    assert "stage/look/" in said and "連到" in said
    assert this_computer().get("/static/look-font-1.woff2").status_code == 404
