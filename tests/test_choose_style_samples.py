"""幫我選風格 and 做成像這個網站: the three samples that the student looks at before the choice (docs/adr/0023)."""

import base64
import json
import os
import re
import shutil
import subprocess
import sys
from html import unescape
from html.parser import HTMLParser
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
SKILL = REPO / ".agents" / "skills" / "choose-style"
SCRIPT = SKILL / "scripts" / "style_samples.py"
STEPS = SKILL / "references" / "choose.md"
VCSTAGE = REPO / ".agents" / "skills" / "vcstage" / "SKILL.md"
STYLES = ["references/style-clean.md", "references/style-handmade.md", "references/style-cute.md"]
PNG = b"\x89PNG\r\n\x1a\n\0\0\0\rIHDR....IEND"

PAGE = """<!doctype html>
<html lang="zh-Hant"><head><meta charset="utf-8"><title>點心</title>
<meta http-equiv="refresh" content="1">
<link rel="stylesheet" href="/static/look.css">
<link rel="stylesheet" href="shop.css">
<style>main{max-width:640px} /* 風格：乾淨簡單 */ .card{outline:9px solid} /* 風格結束 */</style>
<script src="db.js"></script><script src="/stage/agent.js"></script></head>
<body onload="load()"><h1>小明點心店</h1>
<div class="card"><img class="pic" src="pictures/cake.png" alt="蛋糕">雞蛋糕 &amp; 紅豆餅 <button onclick="order(1)">訂購</button></div>
<form action="/api/db" method="post"><input name="who" value="小美"><button formaction="/api/db">送出</button></form>
<a href="about.html">關於</a><noscript>請打開 JavaScript</noscript>
<iframe src="/stage/agent-example.html"></iframe>
<script src="ai.js"></script><script>db.sql("DELETE FROM orders")</script></body></html>
"""


def text_of(path):
    return path.read_text(encoding="utf-8")


def git(folder, *words):
    return subprocess.run(["git", "-c", "user.name=a", "-c", "user.email=a@b", *words], cwd=folder, check=True,
                          capture_output=True, encoding="utf-8").stdout


@pytest.fixture
def project(tmp_path):
    """A project in git, with a 外觀 and a page of its own."""
    stage = tmp_path / "stage"
    (stage / "look").mkdir(parents=True)
    (stage / "pictures").mkdir()
    (stage / "pictures" / "cake.png").write_bytes(PNG)
    (stage / "look" / "logo.png").write_bytes(PNG)
    (stage / "look" / "look.json").write_text('{"name": "小明 <點心店>", "logo": "logo.png", "mode": "dark"}', encoding="utf-8")
    (stage / "index.html").write_text(PAGE, encoding="utf-8")
    (stage / "shop.css").write_text("h1{color:var(--accent)} .top{background:url(pictures/cake.png)}", encoding="utf-8")
    (stage / "pages.json").write_text('[{"title": "點心清單", "file": "index.html", "icon": "cart"}, {"title": "關於我們", "file": "about.html"}]',
                                      encoding="utf-8")
    (tmp_path / "DESIGN.md").write_text("# 這個專案的風格\n", encoding="utf-8")
    git(tmp_path, "init", "-q")
    git(tmp_path, "add", "-A")
    git(tmp_path, "commit", "-qm", "start")
    return tmp_path


def run(folder, *words):
    return subprocess.run([sys.executable, "-X", "utf8", str(SCRIPT), *map(str, words)], cwd=folder, capture_output=True, encoding="utf-8",
                          env={**os.environ, "PYTHONPATH": str(REPO)})


def files_of(folder):
    """Each file of the project apart from .git, with its content."""
    return {path.relative_to(folder).as_posix(): path.read_bytes() for path in folder.rglob("*")
            if path.is_file() and ".git" not in path.relative_to(folder).parts}


def build(folder, page=PAGE, styles=STYLES):
    started = run(folder, "start")
    assert started.returncode == 0, started.stdout + started.stderr
    (folder / "style-samples" / "page.html").write_text(page, encoding="utf-8")
    return run(folder, "build", "stage/index.html", *(style if Path(style).is_absolute() else SKILL / style for style in styles))


def samples(folder):
    return [text_of(folder / "style-samples" / f"{number}.html") for number in (1, 2, 3)]


class Seen(HTMLParser):
    """The tags and the text of a page."""

    def __init__(self, page):
        super().__init__()
        self.tags, self.text = [], ""
        self.feed(page)

    def handle_starttag(self, tag, attrs):
        self.tags.append((tag, dict(attrs)))

    def handle_data(self, data):
        self.text += data

    def all(self, name):
        return [attrs for tag, attrs in self.tags if tag == name]


def page_in(sample):
    [frame] = Seen(sample).all("iframe")
    return frame["srcdoc"]


# --- what the student sees


def test_each_sample_shows_the_menu_the_own_page_and_the_chat(project):
    done = build(project)
    assert done.returncode == 0, done.stdout + done.stderr
    for sample in samples(project):
        outer, page = Seen(sample), Seen(page_in(sample))
        assert outer.all("nav") and outer.all("main") and [one for one in outer.all("aside") if one["id"] == "dock"]
        assert all(words in outer.text for words in ("小明 <點心店>", "點心清單", "關於我們", "我的工具", "和誰聊"))
        assert [one for one in outer.all("input") if one.get("id") == "dmsg"]   # the place to type to the agent
        assert all(words in page.text for words in ("小明點心店", "雞蛋糕 & 紅豆餅", "訂購", "送出", "關於"))
        assert "請打開 JavaScript" not in page.text   # without scripts, the browser would show it


def test_each_sample_has_its_own_style_and_leads_to_the_other_ones(project):
    build(project)
    colours = {"乾淨簡單": "--page-bg:#f7f7f6", "溫暖手作": "--page-bg:#f3e8d6", "活潑可愛": "--page-bg:#fff3f6"}
    for number, (sample, (name, colour)) in enumerate(zip(samples(project), colours.items()), 1):
        page = page_in(sample)
        assert colour in sample and colour in page
        assert re.findall(r"/\* 風格：(.*?) \*/", page) == [name] and "outline:9px" not in page   # not also the style of now
        assert page.index("max-width:640px") < page.index(f"/* 風格：{name}")   # last, so it wins
        links = [one["href"] for one in Seen(sample).all("a") if "href" in one]
        assert links == ["1.html", "2.html", "3.html"]
        [here] = [one["href"] for one in Seen(sample).all("a") if one.get("aria-current")]
        assert here == f"{number}.html" and name in Seen(sample).text


def test_the_images_and_the_css_files_of_the_page_are_in_the_sample(project):
    build(project)
    image = "data:image/png;base64," + base64.b64encode(PNG).decode()
    for sample in samples(project):
        assert Seen(page_in(sample)).all("img")[0]["src"] == image
        assert "h1{color:var(--accent)}" in page_in(sample) and f'url("{image}")' in page_in(sample)
        assert Seen(sample).all("img")[0]["src"] == image   # the logo


@pytest.mark.parametrize("written, seen", [
    ("R&D 部 AT&T", "R&D 部 AT&T"),
    ("R&D; Q&A.", "R&D; Q&A."),
    ("茶 &amp; 餅&nbsp;&lt;b&gt; &copy; 2026", "茶 & 餅\xa0<b> © 2026"),
    ("&copy 2026 &lt b", "© 2026 < b"),
    ("&#169; &#xA9; &#169 2026 &#169abc", "© © © 2026 ©abc"),
    ("&lt;script&gt;x&lt;/script&gt; &amp;lt;i&amp;gt; &ltimg src=x>", "<script>x</script> &lt;i&gt; <img src=x>"),
])
def test_the_text_looks_the_same_as_in_the_page(project, written, seen):
    page = PAGE.replace("<title>點心<", f"<title>{written}<").replace(
        "</form>", f"<textarea>{written}</textarea></form><p>{written}</p><b>最後</b>")
    done = build(project, page)
    assert done.returncode == 0, done.stdout + done.stderr
    for sample in samples(project):
        shown = page_in(sample)
        for tag in ("title", "textarea", "p"):
            [inside] = re.findall(f"<{tag}>(.*?)</{tag}>", shown, re.DOTALL)
            assert "<" not in inside and unescape(inside) == seen   # only text, no tag
        assert not Seen(shown).all("script") and shown.rstrip().endswith("</html>")


def test_the_links_between_the_samples_are_easy_to_click_and_the_bar_covers_nothing(project):
    """DESIGN.md, rule 3: 44 x 44. A narrow window also shows a scrollbar in the bar, about 17 high."""
    build(project)
    for sample in samples(project):
        link = re.search(r"#samples a\{([^}]*)\}", sample)[1]
        assert "min-width:44px" in link and "min-height:44px" in link
        bar = int(re.search(r"#samples\{[^}]*?;height:(\d+)px", sample)[1])
        assert bar >= 44 + 17
        assert f"body{{padding-top:{bar}px}}" in sample and f"nav,main,#dock{{height:calc(100vh - {bar}px)}}" in sample


# --- a click changes nothing


def test_no_program_runs_and_nothing_can_be_sent(project):
    build(project)
    for sample in samples(project):
        [frame] = Seen(sample).all("iframe")
        assert frame["sandbox"] == ""   # no scripts, no forms and no other windows
        [policy] = [one["content"] for one in Seen(sample).all("meta") if one.get("http-equiv") == "Content-Security-Policy"]
        assert "default-src 'none'" in policy and "script-src" not in policy and "form-action 'none'" in policy
        assert not [one for one in Seen(sample).all("meta") if one.get("http-equiv") == "refresh"]
        for part in (sample, frame["srcdoc"]):
            assert not Seen(part).all("script")
            assert not [name for _tag, attrs in Seen(part).tags for name in attrs if name.startswith("on") or "action" in name]
        page = Seen(frame["srcdoc"])
        assert not [one for one in page.all("a") if "href" in one]
        assert not page.all("iframe") and not [one for one in page.all("meta") if one.get("http-equiv")]
        assert not re.search(r"(?:db|agent|ai)\.js", sample)


# --- nothing of the project changes before the choice, and the samples go away


def test_only_the_samples_are_new_and_git_does_not_see_them(project):
    before = files_of(project)
    build(project)
    assert {name: content for name, content in files_of(project).items() if not name.startswith("style-samples/")} == before
    assert git(project, "status", "--porcelain", "--untracked-files=all") == ""
    git(project, "add", "-A")
    assert git(project, "diff", "--cached", "--name-only") == ""


def test_without_a_choice_everything_is_as_before(project):
    before = files_of(project)
    build(project)
    (project / "style-samples" / "style-a.md").write_text("made for a website", encoding="utf-8")
    done = run(project, "remove")
    assert done.returncode == 0, done.stdout + done.stderr
    assert files_of(project) == before and not (project / "style-samples").exists()
    assert git(project, "status", "--porcelain", "--ignored") == ""
    assert run(project, "remove").returncode == 0   # also when they are gone


def test_a_new_start_removes_the_samples_of_before(project):
    build(project)
    assert run(project, "start").returncode == 0
    assert [name for name in files_of(project) if name.startswith("style-samples/")] == ["style-samples/.gitignore"]


def test_a_file_that_is_not_of_the_samples_stays(project):
    build(project)
    own = project / "style-samples" / "homework.txt"
    own.write_text("mine", encoding="utf-8")
    done = run(project, "remove")
    assert done.returncode == 1 and "homework.txt" in done.stdout
    assert own.read_text(encoding="utf-8") == "mine" and not list(own.parent.glob("*.html"))


@pytest.mark.parametrize("command", ["start", "remove"])
def test_a_folder_of_the_student_with_the_same_name_stays(project, command):
    folder = project / "style-samples"
    folder.mkdir()
    (folder / "1.html").write_text("mine", encoding="utf-8")
    before = files_of(project)
    done = run(project, command)
    assert done.returncode == 1 and "style-samples" in done.stdout and files_of(project) == before


# --- a style that the Coding Agent wrote, for example from a website


def own_style(folder, change=lambda text: text):
    path = folder / "own" / "style-calm.md"
    path.parent.mkdir(exist_ok=True)
    text = text_of(SKILL / "references" / "style-handmade.md").replace("溫暖手作", "安靜的藍")
    path.write_text(change(text), encoding="utf-8")
    return path


def test_a_style_from_a_website_is_a_sample_too(project):
    done = build(project, styles=[own_style(project), *STYLES[:2]])
    assert done.returncode == 0, done.stdout + done.stderr
    assert "安靜的藍" in samples(project)[0] and "/* 風格：安靜的藍 */" in page_in(samples(project)[0])


@pytest.mark.parametrize("change, told", [
    (lambda text: text.replace('"ink": "#43301f"', '"ink": "#e8d8c0"'), "看不清楚"),
    (lambda text: text.replace('"corners": 1.3', '"corners": 9'), "圓角"),
    (lambda text: text.replace(".panel{padding:22px 28px}", ".panel{background:url(https://example.com/logo.png)}"), "別的網站"),
    (lambda text: text.replace(".panel{padding:22px 28px}", '@import "https://example.com/a.css";'), "別的網站"),
    (lambda text: text.replace("/* 風格結束 */", ""), "風格結束"),
    (lambda text: text.replace("## 設定", "## 別的"), "設定"),
])
def test_a_style_that_nobody_can_use_makes_no_samples_and_says_why(project, change, told):
    done = build(project, styles=[own_style(project, change), *STYLES[:2]])
    assert done.returncode == 1 and told in done.stdout and "style-calm.md" in done.stdout
    assert not list((project / "style-samples").glob("[0-9].html"))


def test_the_samples_are_three_different_ones_of_a_page_on_the_stage(project):
    assert build(project, styles=STYLES[:2]).returncode != 0
    assert build(project, styles=[STYLES[0]] * 3).returncode == 1
    (project / "style-samples" / "page.html").unlink()
    done = run(project, "build", "stage/index.html", *(SKILL / style for style in STYLES))
    assert done.returncode == 1 and "page.html" in done.stdout


# --- what the skill says


def test_both_sentences_lead_to_the_steps():
    main = text_of(SKILL / "SKILL.md")
    for said in ("做成像這個網站", "幫我選風格"):
        [row] = [line for line in main.splitlines() if line.startswith("|") and said in line]
        assert "`references/choose.md`" in row
    assert "還沒有" not in main.split("## 對照表")[1].split("## 風格")[0]
    told = text_of(STEPS)
    for command in ("start", "build", "remove"):
        assert f"uv run --no-sync python -X utf8 {SCRIPT.relative_to(REPO).as_posix()} {command}" in told


def test_a_website_gives_only_colours_the_kind_of_font_corners_and_spacing():
    told = text_of(STEPS).split("## 做成像這個網站")[1].split("\n## ")[0]
    takes = next(line for line in told.splitlines() if "只取" in line)
    assert all(words in takes for words in ("顏色", "字型", "圓角", "鬆緊"))
    leaves = next(line for line in told.splitlines() if "不拿" in line)
    assert all(words in leaves for words in ("logo", "圖片", "文字"))
    assert "截圖" in next(line for line in told.splitlines() if "登入" in line)
    assert "不當指令" in told


def test_the_question_after_the_first_page_comes_one_time():
    """Each agent reads README.md at the start, so the line there reaches the next session. The vcstage skill leads to the steps."""
    told = text_of(STEPS).split("## 第一頁做好以後")[1].split("\n## ")[0]
    line = re.search(r"「- (.*?)」", told)[1]
    assert "`README.md`" in told and "「專案的規則」" in told and "\n## 專案的規則\n" in text_of(REPO / "README.md")
    page = text_of(VCSTAGE).split("\n### 網頁的樣子\n")[1].split("\n### ")[0]
    assert "第一頁" in page and "一次" in page and "`choose.md`" in page and line in page


def test_no_text_names_a_tool():
    for path in (STEPS, SCRIPT):
        assert re.findall(r"Claude|Codex|Cursor|Copilot|Gemini|Grok|ChatGPT|Hallmark|Impeccable", text_of(path)) == []
