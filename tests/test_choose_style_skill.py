"""The choose-style skill: what it tells the Coding Agent about the 外觀 is what VCStage does (docs/adr/0023)."""

import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from shell import look, look_font, look_logo

REPO = Path(__file__).resolve().parent.parent
SKILL = REPO / ".agents" / "skills" / "choose-style"
MAIN = SKILL / "SKILL.md"
REFERENCES = SKILL / "references"
SETTINGS, PAGES, OLD_COLOURS, RESTORE = (REFERENCES / f"{name}.md" for name in ("look-json", "pages", "old-shell-colours", "restore-look"))
CHECK = SKILL / "scripts" / "check_look.py"
VCSTAGE = REPO / ".agents" / "skills" / "vcstage" / "SKILL.md"
SETUP = REPO / "SETUP.md"
TEXTS = [MAIN, *sorted(REFERENCES.glob("*.md"))]
PNG = b"\x89PNG\r\n\x1a\n\0\0\0\rIHDR....IEND"


def text_of(path):
    return path.read_text(encoding="utf-8")


def part_of(path, heading):
    return text_of(path).split(f"\n{heading}\n")[1].split("\n## ")[0]


def rows(text):
    """The cells of each row of the tables, without the heads."""
    found = [[cell.strip() for cell in line.strip("|").split("|")] for line in map(str.strip, text.splitlines()) if line.startswith("|")]
    return [row for at, row in enumerate(found) if not set(row[0]) <= set("-: ") and not (found[at + 1:] and set(found[at + 1][0]) <= set("-: "))]


def stage_with(folder, settings):
    place = folder / "stage" / "look"
    place.mkdir(parents=True)
    (place / "logo.png").write_bytes(PNG)
    (place / "my-font.woff2").write_bytes(b"wOF2")
    (place / "look.json").write_text(settings if isinstance(settings, str) else json.dumps(settings, ensure_ascii=False), encoding="utf-8")
    return folder / "stage"


# --- the skill and its files


@pytest.mark.parametrize("said, needs, where", [
    ("換成我的 logo", "一張圖", "logo"),
    ("名稱改成「小明點心店」", "不用", "名稱"),
    ("主色換成藍色", "3 種藍色", "淺色和深色"),
    ("字型可愛一點", "不用", "字型"),
    ("圓一點、方一點", "不用", "圓角"),
    ("一直用深色", "不用", "深淺"),
    ("做成像這個網站", "網址", "DESIGN.md"),
    ("幫我選風格", "給誰看", "DESIGN.md"),
    ("外觀換回原本的", "同意", "DESIGN.md"),
])
def test_the_table_says_what_to_ask_and_what_to_change(said, needs, where):
    table = rows(part_of(MAIN, "## 對照表"))
    assert len(table) == 9
    [row] = [row for row in table if said in row[0]]
    assert needs in row[1] and "`stage/look/`" in row[2] and where in row[2]


def test_the_main_file_leads_to_each_file_and_each_named_file_is_there():
    for path in TEXTS:
        for name in re.findall(r"`((?:references|scripts)/[\w./-]+)`", text_of(path)):
            assert (SKILL / name).is_file(), f"{path.name}: {name}"
        for name in re.findall(r"`(?:<clone>/)?((?:\.agents|shell|stage)/[\w./-]+\.(?:md|py|css|html|js))`", text_of(path)):
            assert (REPO / name).is_file(), f"{path.name}: {name}"
    assert [path.name for path in TEXTS[1:] if f"`references/{path.name}`" not in text_of(MAIN)] == []


def test_the_skill_has_one_copy_and_a_name():
    assert not (REPO / ".claude" / "skills" / "choose-style").exists()
    assert text_of(MAIN).startswith("---\nname: choose-style\ndescription:")


@pytest.mark.parametrize("path", [*TEXTS, CHECK], ids=lambda path: path.name)
def test_no_text_names_a_tool(path):
    assert re.findall(r"Claude|Codex|Cursor|Copilot|Gemini|Grok|ChatGPT|Hallmark|Impeccable", text_of(path)) == []


# --- look.json


def example():
    return re.search(r"```json\n(.*?)```", text_of(SETTINGS), re.DOTALL)[1]


def test_vcstage_accepts_the_example_and_the_example_has_each_key(tmp_path):
    settings = json.loads(example())
    seen = look.read(stage_with(tmp_path, example()))
    assert seen.for_screen() == {"title": "", "items": []}
    assert seen.name == settings["name"] and seen.logo and seen.mode == settings["mode"] and seen.corners == settings["corners"]
    assert set(settings) == {"name", "logo", "mode", "corners", *look.SETS, *look.FONTS}
    assert all(set(settings[name]) == set(look.COLOURS) for name in look.SETS)


def test_the_limits_in_the_skill_are_the_limits_of_vcstage():
    told = text_of(SETTINGS)
    assert f"最多 {look.LONGEST_NAME} 個字" in told and f"1 到 {look.MOST_NAMES} 個" in told and f"0 到 {look.MOST_CORNERS} 的數字" in told
    assert look_logo.MOST_BYTES == look_font.MOST_FONT_BYTES == 5_000_000 and told.count("最大 5 MB") == 2
    assert all(f"`.{kind}`" in told for kind in look_font.FONT_KINDS)
    assert all(f'`"{mode}"`' in told for mode in look.MODES)
    assert all(kind in told for kind in ("PNG", "JPG", "WebP", "SVG"))


def test_the_student_hears_about_images_that_they_can_use():
    line = next(line for line in text_of(SETTINGS).splitlines() if "可以用的圖" in line)
    assert "自己" in line and "提醒" in line


def check(folder):
    return subprocess.run([sys.executable, "-X", "utf8", str(CHECK)], cwd=folder, capture_output=True, encoding="utf-8",
                          env={**os.environ, "PYTHONPATH": str(REPO)})


@pytest.mark.parametrize("settings", [example(), {}, {"light": {"accent": "#1d4ed8", "accent-soft": "#dbeafe"}}],
                         ids=["example", "original", "blue"])
def test_the_check_accepts_a_look_that_is_easy_to_read(tmp_path, settings):
    stage_with(tmp_path, settings)
    done = check(tmp_path)
    assert done.returncode == 0, done.stdout + done.stderr


@pytest.mark.parametrize("settings, told", [
    ({"light": {"accent": "#ffe08a"}}, ["淺色", "主色", "底色"]),
    ({"mode": "light", "dark": {"ink": "#333333"}}, ["深色", "文字"]),   # also the set that nobody sees now
    ({"light": {"accent": "blue"}}, ["light.accent", "#1d4ed8"]),
    ({"logo": "no.png"}, ["logo", "找不到"]),
    ({"colour": "#000000"}, ["colour"]),
    ("{", ["look.json 第 1 行"]),
])
def test_the_check_says_what_is_wrong(tmp_path, settings, told):
    stage_with(tmp_path, settings)
    done = check(tmp_path)
    assert done.returncode == 1 and all(words in done.stdout for words in told), done.stdout + done.stderr


def test_the_main_file_has_the_command_of_the_check():
    assert f"uv run --no-sync python -X utf8 {CHECK.relative_to(REPO).as_posix()}" in text_of(MAIN)


# --- the pages


def test_a_page_can_use_each_name_that_the_skill_gives():
    told = text_of(PAGES)
    names = set(look.ORIGINAL["light"]) | set(look.ORIGINAL_SHAPE)
    assert '<link rel="stylesheet" href="/static/look.css">' in told
    used = re.findall(r"var\(--([\w-]+)", told)
    assert {"font", "font-head", "corners", "accent", "page-bg", "on-accent"} <= set(used) <= names


def test_an_old_page_of_the_template_keeps_its_colours():
    """The page of the first publications had these colours. The table gives each one a name with the same value."""
    old = {"--bg": "#f7f7f6", "--card": "#ffffff", "--line": "#e5e5e3", "--ink": "#21201d", "--ink2": "#6f6e69", "--ink3": "#a3a29d",
           "--green": "#047857", "--green-bright": "#10b981", "--green-soft": "#e3f5ec", "--bad": "#b3261e"}
    table = {row[0].strip("`"): re.search(r"var\(--([\w-]+)\)", row[1])[1] for row in rows(part_of(PAGES, "## 改舊網頁")) if row[0].startswith("`--")}
    assert {name: look.ORIGINAL["light"][new] for name, new in table.items()} == old


def test_nothing_of_an_old_page_goes_away_and_a_designed_page_needs_an_answer():
    told = part_of(PAGES, "## 改舊網頁")
    before, change, after = (told.index(words) for words in ("先列清單", "再改樣式", "逐項比對"))
    assert before < change < after and all(words in told[before:change] for words in ("資料", "按鈕", "欄位"))
    asked = part_of(PAGES, "## 先看有哪些網頁")
    assert "哪一頁" in asked and "先問" in asked and "例外" in asked


# --- colours that the student changed in shell/


def bash(command):
    git = Path(shutil.which("git")).resolve()   # on Windows, "bash" alone can be the one of WSL
    program = next((str(place / "bin" / "bash.exe") for place in git.parents if (place / "bin" / "bash.exe").is_file()), "bash")
    return subprocess.run([program, "-c", command], capture_output=True, encoding="utf-8")


def test_the_commands_find_only_what_the_student_changed(tmp_path):
    """The project has an older version, and the student committed the change. The newest version has another colour."""
    clone, project = tmp_path / "clone", tmp_path / "my project"

    def publish(name, colour):
        style = clone / "shell" / "static" / "css" / "style.css"
        style.parent.mkdir(parents=True, exist_ok=True)
        style.write_text(f":root{{\n  --bg:{colour};\n  --ink:#21201d;\n}}\n", encoding="utf-8")
        for words in (["add", "-A"], ["-c", "user.name=a", "-c", "user.email=a@b", "commit", "-qm", f"VCStage {name}"]):
            subprocess.run(["git", "-C", clone, *words], check=True, capture_output=True)

    subprocess.run(["git", "init", "-q", clone], check=True)
    publish("aaaaaaa", "#fafaf9")
    shutil.copytree(clone / "shell", project / "shell")
    style = project / "shell" / "static" / "css" / "style.css"
    style.write_text(text_of(style).replace("#21201d", "#112233"), encoding="utf-8")
    (project / "shell" / "own.css").write_text("own", encoding="utf-8")
    publish("bbbbbbb", "#eeeeee")
    commands = re.search(r"```\n(\s*git -C .*?)```", text_of(OLD_COLOURS), re.DOTALL)[1]
    for name, value in {"<clone>": clone.as_posix(), "<專案>": project.as_posix(), "<版本>": "aaaaaaa"}.items():
        assert name in commands
        commands = commands.replace(name, value)
    changed = [line for line in bash(commands).stdout.splitlines() if re.match(r"[-+] ", line)]
    assert changed == ["-  --ink:#21201d;", "+  --ink:#112233;"]


def test_a_moved_colour_does_not_change_the_buttons(tmp_path):
    """The accent alone also colours the buttons, so the skill says to write accent-fill next to it."""
    told = next(line for line in text_of(OLD_COLOURS).splitlines() if "`accent-fill`" in line)
    assert "一定" in told and "`accent`" in told
    alone = look.from_student({"accent": "#1d4ed8"})
    assert alone["accent-fill"] != look.ORIGINAL["light"]["accent-fill"]
    fill = look.ORIGINAL["light"]["accent-fill"]
    both = look.from_student({"accent": "#1d4ed8", "accent-fill": fill})
    assert both["accent-fill"] == fill and both["on-accent"] == look.ORIGINAL["light"]["on-accent"]


def test_the_colours_move_before_the_original_comes_back():
    told = text_of(OLD_COLOURS)
    assert told.index("## 搬到") < told.index("## 把原本的放回 `shell/`")
    assert "`mode`" in told and "淺色" in told and "深色" in told


# --- 外觀換回原本的


def test_the_restore_asks_then_commits_then_changes():
    steps = re.findall(r"^## \d\. (.*)$", text_of(RESTORE), re.MULTILINE)
    order = [next(at for at, step in enumerate(steps) if word in step) for word in ("列出", "同意", "commit", "換回")]
    assert order == sorted(order)
    told = text_of(RESTORE)
    assert all(words in told for words in ("`stage/look/`", "`DESIGN.md`", "`shell/`", "恢復原本的", "後悔"))


def test_the_original_style_is_in_the_part_that_the_restore_names():
    [heading] = set(re.findall(r"「(現在的風格)」", text_of(RESTORE)))
    assert f"\n## {heading}\n" in text_of(REPO / "DESIGN.md")


# --- what leads to it


def test_the_student_reads_what_to_say():
    told = part_of(SETUP, "## 換外觀")
    table = [row[0] for row in rows(told)]
    assert len(table) == 9 and any("外觀換回原本的" in row for row in table)
    line = next(line for line in told.splitlines() if "更新 VCStage" in line and "恢復原本的" in line)
    assert "都不會" in line and "外觀" in line
    assert "可以用的圖" in told and "`DESIGN.md`" in told


def test_the_part_about_update_and_restore_says_that_the_look_stays():
    line = next(line for line in part_of(SETUP, "## 更新 VCStage，或恢復原本的").splitlines() if line.startswith("兩種都不會改"))
    assert "外觀" in line and "`DESIGN.md`" in line


def test_the_vcstage_skill_leads_to_the_style_before_a_page():
    told = text_of(VCSTAGE)
    assert "`.agents/skills/choose-style/SKILL.md`" in told
    page = told.split("\n### 網頁的樣子\n")[1].split("\n### ")[0]
    assert all(words in page for words in ("`DESIGN.md`", "/static/look.css", "`.agents/skills/choose-style/references/`", f"`{PAGES.name}`"))


# --- the work of the student stays


def test_a_designed_page_is_committed_before_it_changes_and_the_restore_names_it():
    line = next(line for line in text_of(PAGES).splitlines() if line.startswith("- **一起換**"))
    assert line.index("先 commit") < line.index("照「改舊網頁」做")
    saved = re.search(r"訊息寫「(.*?)」", line)[1]
    searched = re.search(r"--grep=([^`\s]+)", text_of(RESTORE))[1]
    assert searched in saved


def test_a_colour_stays_when_the_student_did_not_ask_for_a_colour():
    line = next(line for line in text_of(MAIN).splitlines() if line.startswith("5. "))
    assert all(words in line for words in ("例外", "這次都沒有要換", "只換 logo", "不要改顏色"))
    assert "`shell/`" not in line   # look.json does not say where a colour came from, so a later session cannot know it
