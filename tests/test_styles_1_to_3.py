"""The styles 乾淨簡單, 溫暖手作 and 活潑可愛 of the choose-style skill: what the student says leads to a file, and VCStage can use it."""

import json
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

from shell import look

REPO = Path(__file__).resolve().parent.parent
SKILL = REPO / ".agents" / "skills" / "choose-style"
STYLES = {"乾淨簡單": "style-clean.md", "溫暖手作": "style-handmade.md", "活潑可愛": "style-cute.md"}


def text_of(path):
    return path.read_text(encoding="utf-8")


def part_of(text, heading):
    return text.split(f"\n{heading}\n")[1].split("\n## ")[0]


@pytest.mark.parametrize("name", STYLES)
def test_the_sentence_of_the_student_leads_to_the_file_of_the_style(name):
    main = text_of(SKILL / "SKILL.md")
    [row] = [line for line in part_of(main, "## 風格").splitlines() if line.startswith("|") and f"我要{name}" in line]
    [file] = re.findall(r"`references/(style-[\w-]+\.md)`", row)
    assert file == STYLES[name] and text_of(SKILL / "references" / file).startswith(f"# 風格：{name}\n")
    assert "我要溫暖手作" in main.split("---")[1]   # the description, which the Coding Agent sees first
    assert name in part_of(text_of(REPO / "SETUP.md"), "## 換外觀")


# --- the settings


def settings_of(name):
    return json.loads(re.search(r"```json\n(.*?)```", part_of(style(name), "## 設定"), re.DOTALL)[1])


def style(name):
    return text_of(SKILL / "references" / STYLES[name])


@pytest.mark.parametrize("name", STYLES)
def test_vcstage_accepts_the_settings_and_they_are_easy_to_read_in_light_and_dark(tmp_path, name):
    folder = tmp_path / "stage" / "look"
    folder.mkdir(parents=True)
    (folder / "look.json").write_text(json.dumps(settings_of(name), ensure_ascii=False), encoding="utf-8")
    done = subprocess.run([sys.executable, "-X", "utf8", str(SKILL / "scripts" / "check_look.py")], cwd=tmp_path,
                          capture_output=True, encoding="utf-8", env={**os.environ, "PYTHONPATH": str(REPO)})
    assert done.returncode == 0, done.stdout + done.stderr
    seen = look.read(tmp_path / "stage")
    assert seen.for_screen()["items"] == [] and seen.mode == "auto"
    assert not {"name", "logo"} & set(settings_of(name))   # these stay the ones of the student


@pytest.mark.parametrize("name, light, corners, heading", [
    ("溫暖手作", {"bg": "#f3e8d6", "panel": "#fdf7ea", "ink": "#43301f", "accent-fill": "#a1462a", "accent-soft": "#f0d9bd"}, 1.3, "標楷體"),
    ("活潑可愛", {"bg": "#fff3f6", "panel": "#ffffff", "ink": "#4a2440", "accent-fill": "#cf2f68", "accent-soft": "#ffe08a"}, 2, "Noto Sans TC"),
])
def test_the_settings_are_the_ones_that_vans_saw_and_dark_has_each_colour_too(name, light, corners, heading):
    settings = settings_of(name)
    assert light.items() <= settings["light"].items()
    assert settings["corners"] == corners and heading in settings["font-head"]
    assert set(settings["light"]) == set(settings["dark"]) == set(look.COLOURS)


def test_the_first_style_is_the_original_look():
    assert settings_of("乾淨簡單") == {"mode": "auto", "corners": 1}
    original = part_of(text_of(REPO / "DESIGN.md"), "## 現在的風格").splitlines()
    assert all(line in original for line in part_of(style("乾淨簡單"), "## `DESIGN.md`").splitlines() if line)


# --- the pages


def css_of(name):
    css = re.search(r"```css\n(.*?)```", part_of(style(name), "## 網頁"), re.DOTALL)[1]
    assert css.startswith(f"/* 風格：{name} */\n") and css.endswith("/* 風格結束 */\n")   # so the next style can find it
    return css


def rules(name):
    """The rules as (selector, {property: value})."""
    found = re.findall(r"([^{}]+)\{([^{}]*)\}", re.sub(r"/\*.*?\*/", "", css_of(name)))
    return [(selector.strip(), {one.split(":", 1)[0].strip(): one.split(":", 1)[1].strip() for one in body.split(";") if one.strip()})
            for selector, body in found]


@pytest.mark.parametrize("name", STYLES)
def test_the_css_keeps_the_rules_of_design_md_and_follows_the_look(name):
    css = css_of(name)
    by_selector = dict(rules(name))
    names = set(look.ORIGINAL["light"]) | set(look.ORIGINAL_SHAPE)
    assert set(re.findall(r"var\(--([\w-]+)", css)) <= names
    assert "prefers-color-scheme" not in css and "url(" not in css and "@import" not in css
    assert set(re.findall(r"letter-spacing:([^;}]+)", css)) == {"0"}
    assert by_selector["body"]["font"] == "16px/1.6 var(--font)"
    assert float(by_selector["h1,h2,h3"]["line-height"]) >= 1.3 and "var(--font-head" in by_selector["h1,h2,h3"]["font-family"]
    assert by_selector["button"]["min-width"] == by_selector["button"]["min-height"] == "44px"
    assert all("display" not in body and "visibility" not in body for _selector, body in rules(name))   # nothing goes away


def colour(value, now):
    """The #rrggbb of a value in the CSS: a name, a colour or a color-mix of two."""
    if mix := re.fullmatch(r"color-mix\(in srgb,(.+?) (\d+)%,(.+)\)", value):
        one, other = (look.channels(colour(part, now)) for part in (mix[1], mix[3]))
        share = int(mix[2]) / 100
        return "#" + "".join(f"{round(a * share + b * (1 - share)):02x}" for a, b in zip(one, other))
    return now[value[6:-1]] if value.startswith("var(--") else value


def contrast(one, other):
    dark, light = sorted((look.luminance(one), look.luminance(other)))
    return (light + 0.05) / (dark + 0.05)


@pytest.mark.parametrize("mode", look.SETS)
@pytest.mark.parametrize("name", STYLES)
def test_the_text_on_each_card_and_button_is_easy_to_read(name, mode):
    now = look.ORIGINAL[mode] | look.from_student(settings_of(name).get(mode, {}))
    found, card_note = [], dict(rules(name)).get(".card .note", {}).get("color", "var(--page-ink2)")
    for selector, body in rules(name):
        if "background" not in body or "::before" in selector:   # ::before is the paper tape. No text is on it
            continue
        texts = [body.get("color", "var(--on-accent)" if selector == "button:hover" else "var(--ink)")]
        if not selector.startswith(("button", "input")):
            texts.append(card_note if selector.startswith(".card") else "var(--page-ink2)")
        found += [(selector, text, contrast(colour(text, now), colour(body["background"], now))) for text in texts]
    assert {"button", "button.soft", "button:disabled", "body", ".panel"} <= {part for selector, *_ in found for part in selector.split(",")}
    assert [one for one in found if one[2] < 4.5] == []


@pytest.mark.parametrize("name", STYLES)
def test_the_file_says_the_style_in_words_without_the_values(name):
    told = part_of(style(name), "## `DESIGN.md`")
    assert re.findall(r"^- \*\*(.+?)\*\*：", told, re.MULTILINE) == ["感覺", "顏色", "字型", "圓角", "卡片", "按鈕", "網頁的排法"]
    assert "#" not in told


def test_the_steps_keep_the_page_and_explain_each_class():
    steps = text_of(SKILL / "references" / "styles.md")
    used = {name for style_name in STYLES for name in re.findall(r"\.([a-z]+)(?=[,{: ])", css_of(style_name))}
    assert used == set(re.findall(r"^\s*\| `([a-z]+)` \|", steps, re.MULTILINE))
    assert steps.index("先列清單") < steps.index("放進 CSS") < steps.index("逐項比對")


def test_a_new_page_gets_the_style_too_and_design_md_says_the_new_name():
    pages = part_of(text_of(SKILL / "references" / "pages.md"), "## 網頁怎麼寫")
    assert "風格結束" in pages and "`references/styles.md`" in pages
    sentence = "也就是「乾淨簡單」"   # styles.md quotes it, so the Coding Agent finds it in DESIGN.md
    assert sentence in part_of(text_of(REPO / "DESIGN.md"), "## 現在的風格")
    assert sentence in part_of(text_of(SKILL / "references" / "styles.md"), "## 3. 改 `DESIGN.md`")


def test_the_restore_takes_the_decoration_of_a_style_away():
    restore = text_of(SKILL / "references" / "restore-look.md")
    assert "風格結束" in restore and "`references/style-clean.md`" in restore
