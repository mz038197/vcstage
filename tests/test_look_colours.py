"""The colours of the 外觀 (docs/adr/0023): one file, stage/look/look.json, for VCStage, 我的工具, the 確認視窗 and the stage.

The tests open VCStage with a temporary project and read what the browser gets. on_screen() then does what the browser does
with the stylesheets, for a computer that is set to light or to dark.
"""

import json
import re
import subprocess
from pathlib import Path

import pytest
import requests
from clients import another_computer, this_computer

from shell import agent_window, my_tools_page, server

REPO = Path(__file__).resolve().parent.parent
LOOK = "/static/look.css"
LIGHT = {"bg": "#f3e8d6", "panel": "#fdf7ea", "line": "#e0cfb2", "line2": "#c9b18b", "ink": "#43301f", "ink2": "#765c43",
         "ink3": "#8b7154", "accent": "#a1462a", "accent-soft": "#f0d9bd", "accent-fill": "#a1462a"}
DARK = {"bg": "#0c1220", "panel": "#141c2e", "line": "#25314a", "line2": "#3a4a69", "ink": "#e6edf8", "ink2": "#9fb0cb",
        "ink3": "#7f91ae", "accent": "#5cc8ff", "accent-soft": "#12344c", "accent-fill": "#5cc8ff"}
# The colours that the two example pages had of their own before the 外觀
PAGE_BEFORE = {
    "light": {"page-bg": "#f7f7f6", "page-panel": "#ffffff", "page-line": "#e5e5e3", "ink": "#21201d", "page-ink2": "#6f6e69",
              "page-ink3": "#a3a29d", "accent": "#047857", "page-mark": "#10b981", "accent-soft": "#e3f5ec", "page-bad": "#b3261e",
              "accent-fill": "#047857", "accent-fill-hover": "#065f46", "on-accent": "#ffffff", "page-on-mark": "#ffffff"},
    "dark": {"page-bg": "#1a1a1d", "page-panel": "#232327", "page-line": "#333338", "ink": "#ececea", "page-ink2": "#a1a1a8",
             "page-ink3": "#66666e", "accent": "#34d399", "page-mark": "#10b981", "accent-soft": "#0f2a22", "page-bad": "#f08b82",
             "accent-fill": "#047857", "accent-fill-hover": "#065f46", "on-accent": "#ffffff", "page-on-mark": "#ffffff"}}
# What has a meaning, so no 外觀 changes it
MEANING = {
    "light": {"good": "#1f7a4d", "good-soft": "#e8f4ee", "bad": "#c0392b", "bad-soft": "#faeceb", "warn": "#b0870f",
              "warn-soft": "#fbf3dc", "bad-fill": "#c0392b", "light-gray": "#8d8c87", "light-good": "#12935c", "light-lit": "#0fa06a",
              "light-red": "#d2402f"},
    "dark": {"good": "#4cc38a", "good-soft": "#12291d", "bad": "#e5655a", "bad-soft": "#331714", "warn": "#e0b84a",
             "warn-soft": "#2c2412", "bad-fill": "#b3372c", "light-gray": "#76757e", "light-good": "#3fcf90", "light-lit": "#4fdc9f",
             "light-red": "#ee6a5e"}}


@pytest.fixture
def stage(tmp_path, monkeypatch):
    """The stage of a temporary project, with no 外觀."""
    folder = tmp_path / "stage"
    folder.mkdir()
    monkeypatch.setattr(server, "STAGE", folder)
    monkeypatch.setattr(server, "AGENTS_FILE", tmp_path / "agents.json")
    return folder


@pytest.fixture
def save(stage):
    """save(settings): the Coding Agent writes the file of the 外觀. bytes go in as they are."""
    def write(settings):
        (stage / "look").mkdir(exist_ok=True)
        content = settings if isinstance(settings, bytes) else json.dumps(settings, ensure_ascii=False).encode()
        (stage / "look" / "look.json").write_bytes(content)
    return write


def look_css() -> str:
    response = this_computer().get(LOOK)
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/css")
    return response.text


def shell_css() -> str:
    return this_computer().get("/static/css/style.css").text


def problem() -> dict:
    return this_computer().get("/api/look").json()


def rules(css):
    """(media or "", selector, {name: value}) of each rule, in order."""
    css = re.sub(r"/\*.*?\*/", "", css, flags=re.DOTALL)
    assert css.count("{") == css.count("}")
    for media, inside, selector, body in re.findall(r"@media\s*([^{]+)\{((?:[^{}]*\{[^{}]*\})*)\s*\}|([^{}@]+)\{([^{}]*)\}", css):
        for one, text in re.findall(r"([^{}]+)\{([^{}]*)\}", inside) if media else [(selector, body)]:
            pairs = (part.split(":", 1) for part in text.split(";") if ":" in part)
            yield media.strip(), one.strip(), {name.strip(): value.strip() for name, value in pairs}


STRENGTH = {":where(:root)": 0, ":root": 1, ":root:root": 2}


def on_screen(computer, *sheets):
    """The values of the page for a computer that is set to "light" or "dark", as the browser finds them."""
    found = {}
    for media, selector, values in (rule for css in sheets for rule in rules(css)):
        if selector in STRENGTH and media in ("", f"(prefers-color-scheme:{computer})"):
            for name, value in values.items():
                if STRENGTH[selector] >= found.get(name, (0, ""))[0]:
                    found[name] = STRENGTH[selector], value
    return {name.removeprefix("--"): full(value) for name, (_, value) in found.items()}


def full(value):
    """#fff and #FFFFFF are the same colour."""
    short = re.fullmatch(r"#([0-9a-fA-F])([0-9a-fA-F])([0-9a-fA-F])", value)
    return ("#" + "".join(2 * digit for digit in short.groups()) if short else value).lower()


def contrast(one, other):
    """The WCAG 2 formula."""
    def light(colour):
        parts = [int(colour[at:at + 2], 16) / 255 for at in (1, 3, 5)]
        red, green, blue = (part / 12.92 if part <= 0.04045 else ((part + 0.055) / 1.055) ** 2.4 for part in parts)
        return 0.2126 * red + 0.7152 * green + 0.0722 * blue
    low, high = sorted((light(one), light(other)))
    return (high + 0.05) / (low + 0.05)


# --- no settings: as before


@pytest.mark.parametrize("computer", ["light", "dark"])
def test_without_settings_each_colour_is_the_one_of_before(stage, computer):
    alone, both = on_screen(computer, shell_css()), on_screen(computer, shell_css(), look_css())
    assert {name: both[name] for name in alone} == alone
    assert both.items() >= {**PAGE_BEFORE[computer], **MEANING[computer]}.items()
    # a page has only look.css, so it holds each colour of VCStage too
    page = on_screen(computer, look_css())
    assert {name: page[name] for name in alone if alone[name].startswith("#") and name != "brand-green"} == {
        name: value for name, value in alone.items() if value.startswith("#") and name != "brand-green"}
    assert "color-scheme" not in both
    assert problem() == {"title": "", "items": []}


def test_a_colour_that_a_student_changed_in_style_css_stays_without_settings(stage):
    old = shell_css().replace("--accent:#047857", "--accent:#123456")
    assert on_screen("light", old, look_css())["accent"] == "#123456"


# --- the colours of the student


def test_light_and_dark_each_have_their_own_colours(save):
    save({"mode": "auto", "light": LIGHT, "dark": DARK})
    for computer, chosen in (("light", LIGHT), ("dark", DARK)):
        seen = on_screen(computer, shell_css(), look_css())
        assert seen.items() >= {**chosen, **MEANING[computer]}.items()
        for name in ("bg", "panel", "line", "ink2", "ink3"):   # the example pages
            assert seen["page-" + name] == chosen[name]
        assert (seen["page-scrollbar"], seen["page-mark"]) == (chosen["line2"], chosen["accent-fill"])
        assert "color-scheme" not in seen
    assert problem() == {"title": "", "items": []}


@pytest.mark.parametrize("mode, chosen", [("light", LIGHT), ("dark", DARK)])
@pytest.mark.parametrize("computer", ["light", "dark"])
def test_always_light_or_always_dark_wins_over_the_computer(save, computer, mode, chosen):
    save({"mode": mode, "light": LIGHT, "dark": DARK})
    page_with_its_own = ":root{color-scheme:light dark;--bg:#ffffff}"
    seen = on_screen(computer, shell_css(), look_css(), page_with_its_own)
    assert seen.items() >= {**chosen, **MEANING[mode], "page-bad": PAGE_BEFORE[mode]["page-bad"], "color-scheme": mode}.items()


@pytest.mark.parametrize("mode", ["light", "dark"])
def test_always_light_or_dark_works_with_the_original_colours(save, mode):
    before = {computer: on_screen(computer, shell_css()) for computer in ("light", "dark")}
    save({"mode": mode})
    for computer in ("light", "dark"):
        seen = on_screen(computer, shell_css(), look_css())
        assert seen.items() >= {**before[mode], **PAGE_BEFORE[mode], "color-scheme": mode}.items()


def test_a_colour_that_is_left_out_stays_and_the_buttons_follow_the_main_colour(save):
    save({"light": {"accent": "#1D4ED8"}})
    light, dark = (on_screen(computer, shell_css(), look_css()) for computer in ("light", "dark"))
    assert (light["accent"], light["accent-fill"], light["bg"], light["page-bg"]) == ("#1d4ed8", "#1d4ed8", "#fafaf9", "#f7f7f6")
    assert (dark["accent"], dark["accent-fill"]) == ("#34d399", "#047857")


def test_no_part_of_vcstage_asks_the_computer_for_light_or_dark_outside_the_names():
    """An always dark 外觀 cannot change such a rule."""
    for path in (REPO / "shell" / "static").rglob("*.css"):
        for media, selector, _ in rules(path.read_text(encoding="utf-8")):
            assert "color-scheme" not in media or (path.name, selector) == ("style.css", ":root"), (path, selector)


# --- text on a button and in my message


def test_the_text_on_each_fill_is_easy_to_read(save):
    steps = (0, 51, 102, 153, 204, 255)
    fills = [f"#{level:02x}{level:02x}{level:02x}" for level in range(256)]
    fills += [f"#{red:02x}{green:02x}{blue:02x}" for red in steps for green in steps for blue in steps]
    for light, dark in zip(fills, reversed(fills)):
        save({"light": {"accent-fill": light}, "dark": {"accent-fill": dark}})
        css = look_css()
        for computer, fill in (("light", light), ("dark", dark)):
            seen = on_screen(computer, css)
            assert seen["accent-fill"] == fill
            for under in ("accent-fill", "accent-fill-hover"):
                assert contrast(seen["on-accent"], seen[under]) >= 4.5, (fill, under)
            assert contrast(seen["page-on-mark"], seen["page-mark"]) >= 4.5, fill


@pytest.mark.parametrize("fill, text", [("#fff3b0", "#000000"), ("#1d4ed8", "#ffffff")])
def test_a_light_yellow_button_gets_dark_text_and_a_blue_one_white(save, fill, text):
    save({"light": {"accent": fill}})
    assert on_screen("light", look_css())["on-accent"] == text


def style_of(page):
    return page.split("<style>")[1].split("</style>")[0]


def test_each_text_on_the_fill_has_the_chosen_colour(stage):
    stage_pages = [style_of((REPO / "stage" / name).read_text(encoding="utf-8")) for name in ("index.html", "agent-example.html")]
    sheets = [path.read_text(encoding="utf-8") for path in (REPO / "shell" / "static").rglob("*.css")] + stage_pages
    filled = [(selector, values) for css in sheets for _, selector, values in rules(css) if values.get("background") == "var(--accent-fill)"]
    assert {selector for selector, _ in filled} >= {".save", ".authgo", ".bubble", ".composer button", "#dock-reopen", "form button", "#ask"}
    for selector, values in filled:
        assert values["color"] == "var(--on-accent)", selector
    stop, = [values for _, selector, values in rules(shell_css()) if selector == ".composer button.stop"]
    assert stop["color"] == "#fff"   # its grey does not change


# --- a file that VCStage cannot use


WRONG = {
    "bad JSON": (b'{\n  "mode": "dark",\n  "light": {"bg" "#ffffff"}\n}', "第 3 行"),
    "an empty file": (b"", "第 1 行"),
    "not UTF-8": ('{"mode": "深色"}'.encode("big5"), "UTF-8"),
    "UTF-16": ('{"mode": "dark"}'.encode("utf-16"), "UTF-8"),
    "a list": ([1], "最外層"),
    "too deep": (b"[" * 90_000, "寫法不對"),
    "a very long number": (b'{"mode": ' + b"9" * 9_000 + b"}", "寫法不對"),
    "too large": (b" " * 200_000 + b"{}", "太大"),
    "a wrong mode": ({"mode": "night", "dark": DARK}, "深淺（mode）"),
    "a mode of another type": ({"mode": ["dark"]}, "深淺（mode）"),
    "half of an emoji": (b'{"mode": "\\ud83d"}', "深淺（mode）"),
    "a set of another type": ({"light": "#ffffff"}, "淺色（light）"),
    "no value": ({"dark": None}, "深色（dark）"),
    "a colour name": ({"mode": "dark", "light": {**LIGHT, "accent": "blue"}}, "淺色的主色（light.accent）"),
    "a colour of another type": ({"dark": {**DARK, "bg": 123456}}, "深色的底色（dark.bg）"),
}


@pytest.mark.parametrize("settings, item", WRONG.values(), ids=WRONG)
def test_a_broken_file_gives_the_original_colours_and_says_which_item(stage, save, settings, item):
    original = look_css()
    save(settings)
    assert look_css() == original
    assert this_computer().get("/").status_code == 200
    said = problem()
    assert "stage/look/look.json" in said["title"] and "原本的顏色" in said["title"] and "Coding Agent" in said["title"]
    assert len(said["items"]) == 1 and item in said["items"][0]


def test_two_wrong_items_are_both_on_the_screen(save):
    save({"mode": 1, "light": {"ink": "#12"}})
    assert [any(word in item for item in problem()["items"]) for word in ("（mode）", "（light.ink）")] == [True, True]


def test_a_folder_in_place_of_the_file(stage):
    original = look_css()
    (stage / "look" / "look.json").mkdir(parents=True)
    assert look_css() == original
    assert "資料夾" in problem()["items"][0]


def test_a_file_that_nobody_can_read(save, monkeypatch):
    original = this_computer().get(LOOK).text
    save({"mode": "dark"})
    real = Path.open

    def locked(path, *given, **more):
        if path.name == "look.json":
            raise PermissionError(13, "in use")
        return real(path, *given, **more)
    monkeypatch.setattr(Path, "open", locked)
    assert look_css() == original
    assert "讀不到" in problem()["items"][0]


def test_a_file_with_a_bom_works(save):
    save(b"\xef\xbb\xbf" + json.dumps({"mode": "dark"}).encode())
    assert on_screen("light", look_css())["color-scheme"] == "dark"
    assert problem() == {"title": "", "items": []}


def test_a_key_that_vcstage_does_not_know_does_not_stop_the_others(save):
    """A newer VCStage can know more keys. The colours with a meaning have none."""
    save({"mode": "light", "shadow": "deep", "light": {"accent": "#1d4ed8", "bad": "#00ff00", "on-accent": "#ff0000"}})
    seen = on_screen("light", shell_css(), look_css())
    assert (seen["accent"], seen["bad"], seen["on-accent"]) == ("#1d4ed8", "#c0392b", "#ffffff")
    said = problem()
    assert "不認識" in said["title"] and "原本的顏色" not in said["title"]
    assert [word for word in ('"shadow"', '"light.bad"', '"light.on-accent"') if any(word in item for item in said["items"])] == [
        '"shadow"', '"light.bad"', '"light.on-accent"']


@pytest.mark.parametrize("value", ["#ffffff;}body{display:none", "#ffffff\n", "url(//example.com/x)", "var(--ink)", "#fffffg", "#１２３４５６",
                                   "red", " #ffffff", "#ffffff/**/"])
def test_a_value_cannot_bring_other_css(stage, save, value):
    original = look_css()
    save({"light": {"accent": value}})
    assert look_css() == original
    save({"mode": value})
    assert look_css() == original
    save({"light": {"accent": "#1d4ed8"}})
    clean = look_css()
    save({"light": {"accent": "#1d4ed8", value: "#ffffff"}, value: {"bg": "#ffffff"}})
    assert look_css() == clean


# --- the three ports


def no_work():
    return agent_window.AgentWork(*(4 * [lambda *_given, **_more: {}]))


@pytest.fixture
def ports(stage):
    """我的工具 and the 確認視窗 of the same project."""
    opened = [my_tools_page.start(stage.parent, 8790)]
    try:
        opened.append(agent_window.start(stage.parent, 8790, no_work()))
        yield opened
    finally:
        for port in opened:
            port.stop()


def test_each_port_gives_the_same_stylesheet_and_never_an_old_one(save, ports):
    for settings in ({"mode": "dark", "dark": DARK}, {"mode": "dark", "dark": {**DARK, "bg": "#000001"}}, {"mode": "?"}):
        save(settings)
        css = look_css()
        assert this_computer().get(LOOK).headers["cache-control"] == "no-store"
        for port in ports:
            answer = requests.get(port.url[:-1] + LOOK, headers={"Sec-Fetch-Site": "same-origin"}, timeout=10)
            assert (answer.status_code, answer.text, answer.headers["cache-control"]) == (200, css, "no-store")
            assert answer.headers["content-type"].startswith("text/css")
            assert "style-src 'self'" in answer.headers["content-security-policy"]


def test_the_ports_refuse_the_stylesheet_to_another_site_as_before(ports):
    for port in ports:
        for path in (LOOK, "/static/css/style.css"):
            assert requests.get(port.url[:-1] + path, headers={"Sec-Fetch-Site": "same-site"}, timeout=10).status_code == 403
            assert requests.get(port.url[:-1] + path, headers={"Origin": "http://127.0.0.1:8790"}, timeout=10).status_code == 403
            assert requests.post(port.url[:-1] + path, timeout=10).status_code == 403


def test_each_page_of_vcstage_loads_the_look_after_its_own_colours(stage, ports):
    for page in (this_computer().get("/").text, *(requests.get(port.url, timeout=10).text for port in ports)):
        sheets = re.findall(r'<link rel="stylesheet" href="([^"]+)"', page)
        assert sheets.index("/static/css/style.css") < sheets.index(LOOK)


def test_a_classmate_gets_the_colours_and_not_the_message(save):
    save({"mode": "dark"})
    assert another_computer().get(LOOK).text == look_css()
    assert another_computer().get("/api/look").status_code == 403


# --- the pages on the stage


@pytest.mark.parametrize("name, parts", [
    ("index.html", ['id="add"', 'id="text"', '<button type="submit">新增</button>', 'id="notes"', 'id="count"', 'id="error"',
                    'check.className = "check"', 'del.className = "del"', "time.textContent = shortTime(note.created_at)"]),
    ("agent-example.html", ['id="snacks"', 'id="total"', 'id="ask">請店長推薦</button>', 'id="error"', 'id="answer"',
                            'name: "司康", price: 45', 'name: "檸檬塔", price: 60', 'name: "可可餅乾", price: 30',
                            "少一個`", "多一個`"])])
def test_an_example_page_reads_the_look_and_keeps_its_data_and_buttons(stage, name, parts):
    page = (REPO / "stage" / name).read_text(encoding="utf-8")
    assert f'<link rel="stylesheet" href="{LOOK}">' in page
    for part in parts:
        assert part in page
    style = style_of(page)
    assert not re.search(r"#[0-9a-fA-F]{3,8}\b(?=[;}\s])|prefers-color-scheme", style)   # no colour of its own
    assert set(re.findall(r"var\(--([\w-]+)", style)) <= set(on_screen("light", look_css()))


def test_the_scrollbars_of_an_old_page_stay_and_a_page_with_the_look_gets_its_colour():
    main = this_computer().get("/static/js/main.js").text
    added = main.split("const STAGE_SCROLLBARS = `")[1].split("`;")[0]
    found = {media: values["scrollbar-color"] for media, selector, values in rules(added) if selector == "*:hover"}
    assert found == {"": "var(--page-scrollbar,#d9d8d5) transparent",
                     "(prefers-color-scheme:dark)": "var(--page-scrollbar,#333338) transparent"}
    assert on_screen("light", added)["color-scheme"] == "light dark"   # :root, so an always dark 外觀 wins (:root:root)


# --- the message on the screen


SCREEN = """
const fs = require("fs"), vm = require("vm");
const box = { hidden: true, replaceChildren(...parts){ this.parts = parts; } };
const page = vm.createContext({
  getJSON: async () => JSON.parse(process.argv[2]),
  document: { getElementById: id => id === "look-problem" ? box : null,
              createElement: tag => ({ tag, children: [], append(child){ this.children.push(child); } }) },
});
vm.runInContext(fs.readFileSync(process.argv[1], "utf-8"), page);
page.loadLookProblem().then(() => console.log(JSON.stringify({ hidden: box.hidden, parts: box.parts })));
"""


def shown_box(answer):
    done = subprocess.run(["node", "-e", SCREEN, str(REPO / "shell" / "static" / "js" / "look.js"), json.dumps(answer)],
                          capture_output=True, encoding="utf-8", timeout=30)
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


def test_the_screen_shows_what_is_wrong_as_text(save):
    assert 'id="look-problem"' in this_computer().get("/").text and "/static/js/look.js" in this_computer().get("/").text
    save({"light": {"accent": "<b>x</b>"}})
    said = problem()
    box = shown_box({"ok": True, "status": 200, "data": said})
    assert box["hidden"] is False
    assert box["parts"][0] == said["title"]
    assert [item["textContent"] for item in box["parts"][1]["children"]] == said["items"]
    assert "<b>x</b>" in said["items"][0]


def test_the_screen_is_quiet_without_a_problem_and_on_another_computer(stage):
    assert shown_box({"ok": True, "status": 200, "data": problem()})["hidden"] is True
    assert shown_box({"ok": False, "status": 403, "data": {}})["hidden"] is True
