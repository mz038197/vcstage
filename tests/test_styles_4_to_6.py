"""The styles 復古像素, 深色科技 and 雜誌文青 of the choose-style skill, in the format of test_styles_1_to_3.py."""

import json
import os
import re
import subprocess
import sys
from urllib.parse import unquote
from xml.etree import ElementTree

import pytest

from shell import look
from test_styles_1_to_3 import REPO, SKILL, colour, contrast, part_of, text_of

STYLES = {"復古像素": "style-pixel.md", "深色科技": "style-tech.md", "雜誌文青": "style-magazine.md"}


def style(name):
    return text_of(SKILL / "references" / STYLES[name])


@pytest.mark.parametrize("name", STYLES)
def test_the_sentence_of_the_student_leads_to_the_file_of_the_style(name):
    [row] = [line for line in part_of(text_of(SKILL / "SKILL.md"), "## 風格").splitlines() if line.startswith("|") and f"我要{name}" in line]
    assert re.findall(r"`references/(style-[\w-]+\.md)`", row) == [STYLES[name]]
    assert style(name).startswith(f"# 風格：{name}\n")
    assert f"「{name}」" in part_of(text_of(REPO / "SETUP.md"), "## 換外觀")


# --- the settings


def settings_of(name):
    return json.loads(re.search(r"```json\n(.*?)```", part_of(style(name), "## 設定"), re.DOTALL)[1])


@pytest.mark.parametrize("name", STYLES)
def test_vcstage_accepts_the_settings_and_they_are_easy_to_read_in_light_and_dark(tmp_path, name):
    folder = tmp_path / "stage" / "look"
    folder.mkdir(parents=True)
    (folder / "look.json").write_text(json.dumps(settings_of(name), ensure_ascii=False), encoding="utf-8")
    done = subprocess.run([sys.executable, "-X", "utf8", str(SKILL / "scripts" / "check_look.py")], cwd=tmp_path,
                          capture_output=True, encoding="utf-8", env={**os.environ, "PYTHONPATH": str(REPO)})
    assert done.returncode == 0, done.stdout + done.stderr
    assert not {"name", "logo"} & set(settings_of(name))   # these stay the ones of the student


# The values of the table in the spec (VC-733): the set that Vans saw, and bg, panel, ink, accent-fill, accent-soft, corners.
SEEN = {
    "復古像素": ("auto", "light", "#dfe3f5 #f8f8ff #191b46 #3a3fc4 #ffd84a", 0, ["Consolas", "Microsoft JhengHei"]),
    "深色科技": ("dark", "dark", "#0c1220 #141c2e #e6edf8 #5cc8ff #12344c", .5, []),
    "雜誌文青": ("auto", "light", "#f6f7f7 #f6f7f7 #1b2429 #27496b #e0e7ec", 0, ["Georgia", "PMingLiU"]),
}


@pytest.mark.parametrize("name", STYLES)
def test_the_settings_are_the_ones_that_vans_saw_and_the_other_set_has_each_colour_too(name):
    settings, (mode, seen, colours, corners, heading) = settings_of(name), SEEN[name]
    assert " ".join(settings[seen][key] for key in ("bg", "panel", "ink", "accent-fill", "accent-soft")) == colours
    assert (settings["mode"], settings["corners"]) == (mode, corners)
    assert [font for font in heading if font not in settings.get("font-head", [])] == []
    assert set(settings["light"]) == set(settings["dark"]) == set(look.COLOURS)


# --- the pages


def css_of(name):
    css = re.search(r"```css\n(.*?)```", part_of(style(name), "## 網頁"), re.DOTALL)[1]
    assert css.startswith(f"/* 風格：{name} */\n") and css.endswith("/* 風格結束 */\n")   # so the next style can find it
    return css


def rules(name):
    """The rules as (selector, {property: value}), also those for a wide screen only."""
    css = re.sub(r"/\*.*?\*/", "", css_of(name))
    css = re.sub(r"@media[^{]*\{((?:[^{}]*\{[^{}]*\})*)\s*\}", r"\1", css)
    found = re.findall(r"([^{}]+)\{([^{}]*)\}", css)
    return [(selector.strip(), {one.split(":", 1)[0].strip(): one.split(":", 1)[1].strip() for one in body.split(";") if one.strip()})
            for selector, body in found]


@pytest.mark.parametrize("name", STYLES)
def test_the_css_keeps_the_rules_of_design_md_and_follows_the_look(name):
    css, by_selector = css_of(name), dict(rules(name))
    assert set(re.findall(r"var\(--([\w-]+)", css)) <= set(look.ORIGINAL["light"]) | set(look.ORIGINAL_SHAPE)
    assert "prefers-color-scheme" not in css and "@import" not in css
    assert all(address.startswith("data:") for address in re.findall(r"url\([\"']?([^\"')]+)", css))   # nothing from another site
    assert set(re.findall(r"letter-spacing:([^;}]+)", css)) == {"0"}
    assert by_selector["body"]["font"] == "16px/1.6 var(--font)"
    assert float(by_selector["h1,h2,h3"]["line-height"]) >= 1.3 and "var(--font-head" in by_selector["h1,h2,h3"]["font-family"]
    assert by_selector["button"]["min-width"] == by_selector["button"]["min-height"] == "44px"
    for _selector, body in rules(name):   # nothing goes away
        assert body.get("display") != "none" and not {"visibility", "opacity", "clip-path", "text-indent"} & set(body)
    # Each font of its own has a Chinese font after it: the one of the look
    assert all("var(--font" in body["font-family"] for _selector, body in rules(name) if "font-family" in body)


@pytest.mark.parametrize("name", STYLES)
def test_the_css_needs_only_the_classes_that_the_steps_explain(name):
    told = re.findall(r"^\s*\| `([a-z]+)` \|", text_of(SKILL / "references" / "styles.md"), re.MULTILINE)
    assert {one for selector, _body in rules(name) for one in re.findall(r"\.([a-z]+)", selector)} <= set(told)


@pytest.mark.parametrize("mode", look.SETS)
@pytest.mark.parametrize("name", STYLES)
def test_the_text_on_each_card_and_button_is_easy_to_read(name, mode):
    now = look.ORIGINAL[mode] | look.from_student(settings_of(name)[mode])
    found = []
    for selector, body in rules(name):
        if "background" not in body:
            continue
        texts = [body.get("color", "var(--on-accent)" if selector == "button:hover" else "var(--ink)")]
        if "button" not in selector and "input" not in selector and "color" not in body:
            texts.append("var(--page-ink2)")
        found += [(selector, text, contrast(colour(text, now), colour(body["background"], now))) for text in texts]
    assert {"button", "button:disabled", "body"} <= {part for selector, *_ in found for part in selector.split(",")}
    assert [one for one in found if one[2] < 4.5] == []


@pytest.mark.parametrize("name", STYLES)
def test_the_file_says_the_style_in_words_without_the_values(name):
    told = part_of(style(name), "## `DESIGN.md`")
    points = re.findall(r"^- \*\*(.+?)\*\*：", told, re.MULTILINE)
    assert [point for point in points if point != "淺色和深色"] == ["感覺", "顏色", "字型", "圓角", "卡片", "按鈕", "網頁的排法"]
    assert ("淺色和深色" in points) == (settings_of(name)["mode"] != "auto")   # else DESIGN.md still says: as the computer
    assert "#" not in told


def test_the_student_can_see_these_styles_as_samples_before_the_choice(tmp_path):
    """「幫我選風格」 makes samples from the style files. It refuses CSS that it cannot put into a sample."""
    (tmp_path / "stage").mkdir()
    (tmp_path / "stage" / "index.html").write_text("<html><head></head><body><h1>菜單</h1></body></html>", encoding="utf-8")

    def samples(*words):
        return subprocess.run([sys.executable, "-X", "utf8", str(SKILL / "scripts" / "style_samples.py"), *words], cwd=tmp_path,
                              capture_output=True, encoding="utf-8", env={**os.environ, "PYTHONPATH": str(REPO)})

    assert samples("start").returncode == 0
    (tmp_path / "style-samples" / "page.html").write_bytes((tmp_path / "stage" / "index.html").read_bytes())
    done = samples("build", "stage/index.html", *(str(SKILL / "references" / file) for file in STYLES.values()))
    assert done.returncode == 0, done.stdout + done.stderr


# --- 復古像素


def test_the_title_and_the_pictures_get_pixels_and_the_title_stays_text():
    """A filter only changes how the browser draws the title. So a screen reader reads it, and no program can fail or stay behind."""
    [(selector, body)] = [(selector, body) for selector, body in rules("復古像素") if "filter" in body]
    assert selector == "h1,.pic"
    svg, name = re.fullmatch(r'url\("data:image/svg\+xml,([^#]*)#([\w-]+)"\)', body["filter"]).groups()
    [pixels] = ElementTree.fromstring(unquote(svg))
    assert pixels.tag.endswith("}filter") and pixels.get("id") == name
    assert "<script" not in style("復古像素")


# --- 深色科技


def test_design_md_does_not_keep_always_dark_after_the_next_style():
    """Only this style writes 「淺色和深色」, so the steps for each style must bring that point back."""
    assert "**淺色和深色**：" in part_of(style("深色科技"), "## `DESIGN.md`")
    steps = part_of(text_of(SKILL / "references" / "styles.md"), "## 3. 改 `DESIGN.md`")
    [original] = re.findall(r"^- \*\*淺色和深色\*\*：(.*)$", text_of(REPO / "DESIGN.md"), re.MULTILINE)
    assert "`mode`" in steps and original in steps


# --- 深色科技 and 雜誌文青: the CSS lays out the cards again


LAID_OUT = ("深色科技", "雜誌文青")


def layouts(name):
    """(selector, value) of each rule that sets how a thing of the student is laid out."""
    return [(selector, body["display"]) for selector, body in rules(name) if "display" in body]


@pytest.mark.parametrize("name", LAID_OUT)
def test_what_the_page_hides_stays_hidden(name):
    """A search, a filter or tabs hide with `hidden`, with style="display:none", or with a class of the page."""
    assert {".card", ":has(> .card)"} <= {selector.split(":not(")[0] for selector, _value in layouts(name)}
    for selector, value in layouts(name):
        assert "!important" not in value, selector    # it would win over style="display:none"
        assert re.search(r":not\([^()]*\[hidden\][^()]*\)$", selector), selector   # the last part is the thing itself
    # Without !important, these still win over a grid of the page such as `#items li{display:grid}`
    assert all("#_#_#_" in selector for selector, _value in layouts(name) if selector.startswith((".card", ":has(> .card")))


def test_the_steps_for_a_class_that_hides_do_not_stop_the_page_from_showing_it():
    """The CSS cannot know the class of a page, so the steps add it to the CSS of the style.
    With !important on the class, a script that shows a tab with style.display="block" would not work."""
    steps = part_of(text_of(SKILL / "references" / "styles.md"), "## 2. 改網頁")
    assert "!important" not in steps
    assert all(f"| `{way},[hidden]` |" in steps for way in (".hide", ".tab:not(.on)", ".tab"))
    # The steps name the two styles that need it. The others do not set display, so they show nothing that a page hides
    assert all(name in steps for name in LAID_OUT)
    assert [name for name in STYLES if layouts(name)] == list(LAID_OUT)


@pytest.mark.parametrize("name", LAID_OUT)
def test_the_first_card_that_you_can_see_is_the_first_one(name):
    """Else a filter that hides the first card leaves an empty place: no large card, or a list without its top line."""
    firsts = [selector for selector, _body in rules(name)
              if re.search(r"\.card:first-child|:nth-child\(1 of", re.sub(r":has\([^()]*\)", "", selector))]
    assert firsts
    for selector in firsts:
        assert ":nth-child(1 of .card:not(" in selector, selector
        assert all(way in selector for way in ("[hidden]", '[style*="display:none"]', '[style*="display: none"]')), selector


def left_out(selector):
    """What the last part of the selector leaves out with :not(…)."""
    return set(re.search(r":not\(([^()]*)\)$", selector)[1].split(","))


@pytest.mark.parametrize("name", LAID_OUT)
def test_a_table_keeps_its_columns(name):
    """`card` can be on the rows of a table. A row with another display than its own leaves the columns of the headings."""
    for selector, _value in layouts(name):
        if selector.startswith(".card"):
            assert {"tr", "td", "th"} <= left_out(selector), selector
        elif selector.startswith(":has(> .card"):
            assert {"table", "thead", "tbody", "tfoot", "tr"} <= left_out(selector), selector
        elif re.search(r"> \.panel:last-child:not", selector):
            assert "table" in left_out(selector), selector
    # No style has a look for one row, so the steps give the whole table one
    steps = part_of(text_of(SKILL / "references" / "styles.md"), "## 2. 改網頁")
    [card] = re.findall(r"^\s*\| `card` \|(.*)\|$", steps, re.MULTILINE)
    [panel] = re.findall(r"^\s*\| `panel` \|(.*)\|$", steps, re.MULTILINE)
    assert "`<tr>`" in card and "不加" in card and "表格" in panel


@pytest.mark.parametrize("name", STYLES)
def test_bold_text_in_a_button_looks_like_the_other_text_of_the_button(name):
    """The colour of the numbers is also the colour of the main button, so there a bold word would not be visible."""
    for selector, body in rules(name):
        for one in re.split(r",(?![^()]*\))", selector) if {"color", "font", "font-size"} & set(body) else []:
            if re.search(r"(^| )b\b", one):
                assert ":is(button,a):not(.card) b" in one, one
