"""做 3 種樣子給學生看，看完刪掉。在專案資料夾執行。步驟在 references/choose.md。

    start                                             建立 style-samples/。以前留下來的樣子會先刪掉
    build stage/<網頁>.html <風格檔> <風格檔> <風格檔>   用 style-samples/page.html 的內容，做出 1.html、2.html 和 3.html
    remove                                            刪掉全部的樣子

它只寫 style-samples/，而且 git 看不到這個資料夾。樣子是不會動的網頁：沒有程式，也不能送出東西，所以按了不會改到資料。
有問題時，結束代碼是 1。
"""

import argparse
import base64
import json
import mimetypes
import re
import shutil
import sys
import tempfile
from html import escape
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote, urlsplit

sys.dont_write_bytecode = True        # no new files next to this one
sys.path.insert(0, str(Path.cwd()))   # shell/ of this project

from check_look import problems_of
from shell import look

FOLDER = Path("style-samples")
CONTENT = FOLDER / "page.html"
IGNORE = FOLDER / ".gitignore"
MARK = "# VCStage 的 3 種樣子，看完就刪掉。這個資料夾不進 git\n*\n"   # * is also this file itself. It shows that we made the folder
MADE = ("page.html", "[123].html", "style-*.md")
SHELL = Path(look.__file__).parent / "static"
STAGE = Path("stage")

# No program and no form. An image can also come from another site, because a page of the student can show one
POLICY = "default-src 'none'; style-src 'unsafe-inline'; img-src data: https:; font-src data:; form-action 'none'; base-uri 'none'"
# The links are 44 high (DESIGN.md, rule 3). In a narrow window the bar also has a scrollbar, about 17 high
BAR = """
body{padding-top:64px}
nav,main,#dock{height:calc(100vh - 64px)}
#samples{position:fixed;inset:0 0 auto;height:64px;z-index:50;display:flex;align-items:center;gap:8px;padding:0 14px;overflow-x:auto;
  white-space:nowrap;background:#1f2328;color:#fff;font:14px/1.6 'Segoe UI','Microsoft JhengHei',sans-serif}
#samples a{display:inline-flex;align-items:center;justify-content:center;flex-shrink:0;min-width:44px;min-height:44px;
  color:#fff;text-decoration:none;padding:4px 14px;border:1px solid #6e7681;border-radius:99px}
#samples a[aria-current]{background:#fff;color:#1f2328;font-weight:700}
"""
# A link has no address any more. It still looks like one
LINKS = "<style>:where(a){text-decoration:underline;cursor:pointer}</style>"


class Problem(Exception):
    """A text for the Coding Agent."""


# --- the folder


def is_ours() -> bool:
    return not FOLDER.is_symlink() and IGNORE.is_file() and IGNORE.read_text(encoding="utf-8", errors="replace") == MARK


def start() -> str:
    remove()
    FOLDER.mkdir()
    IGNORE.write_text(MARK, encoding="utf-8", newline="\n")
    return f"建立好了：{FOLDER}/。把網頁的內容寫進 {CONTENT.as_posix()}，再執行 build。"


def remove() -> str:
    """Only the files with the names of MADE, and only in a folder that start() made."""
    if not FOLDER.exists() and not FOLDER.is_symlink():
        return "沒有樣子要刪。"
    if not is_ours():
        raise Problem(f"專案本來就有 {FOLDER}/，不是這個程式做的，所以沒有動它。請問學生能不能把它換一個名字。")
    for pattern in MADE:
        for path in FOLDER.glob(pattern):
            path.unlink()
    others = sorted(path.name for path in FOLDER.iterdir() if path != IGNORE)
    if others:
        raise Problem(f"樣子刪掉了。{FOLDER}/ 裡還有不是樣子的檔案，所以留著：{'、'.join(others)}。請看是誰的，再決定放到哪裡。")
    IGNORE.unlink()
    FOLDER.rmdir()
    return "樣子全部刪掉了。"


# --- a style: a file with the parts 「設定」 and 「網頁」, as references/style-*.md


def read_style(path: Path) -> tuple[str, dict, str]:
    """The name, the settings and the CSS."""
    text = path.read_text(encoding="utf-8-sig")
    name = re.match(r"# 風格：(.+)\n", text)
    settings = re.search(r"\n## 設定\n.*?```json\n(.*?)```", text, re.DOTALL)
    css = re.search(r"\n## 網頁\n.*?```css\n(/\* 風格：.*?/\* 風格結束 \*/)\n```", text, re.DOTALL)
    if not (name and settings and css):
        raise Problem("要有「# 風格：名字」、「## 設定」的 json 和「## 網頁」的 css。css 用「/* 風格：名字 */」開頭，用「/* 風格結束 */」結尾。")
    if re.search(r"@import|url\((?!\s*['\"]?data:)|<", css[1], re.IGNORECASE):
        raise Problem("css 不能從別的網站載入東西，也不能用別的檔案，所以不要寫 url(…) 和 @import。")
    try:
        return name[1].strip(), json.loads(settings[1]), css[1]
    except json.JSONDecodeError as error:
        raise Problem(f"「設定」的 json 第 {error.lineno} 行附近的寫法不對。") from None


def look_css(settings: dict) -> str:
    """What /static/look.css would be with these settings. The project does not change: they are in a copy."""
    with tempfile.TemporaryDirectory() as folder:
        stage = Path(folder)
        if (STAGE / look.FOLDER).is_dir():   # a style can name a font file there
            shutil.copytree(STAGE / look.FOLDER, stage / look.FOLDER)
        (stage / look.FOLDER).mkdir(exist_ok=True)
        (stage / look.FILE).write_text(json.dumps(settings, ensure_ascii=False), encoding="utf-8")
        if problems := problems_of(stage):
            raise Problem("\n".join(problems))
        now = look.read(stage)
        css = look.stylesheet(now)
        for number, font in enumerate(now.font_files(), 1):
            css = css.replace(f"{look.font_url(number, font)}?{font.version}", data_url(font.path.read_bytes(), f"font/{font.kind}"))
        return css


# --- the page


def data_url(content: bytes, kind: str) -> str:
    return f"data:{kind};base64,{base64.b64encode(content).decode()}"


class StillPage(HTMLParser):
    """The page of the student without its programs, addresses and frames, with the look and the style of one sample. Its images
    and CSS files are inside, because the sample is in another folder."""

    GONE = {"script", "noscript", "iframe", "object", "template"}   # with what is in them
    EMPTY = {"base", "embed"}
    ADDRESSES = {"href", "xlink:href", "action", "formaction", "srcset", "srcdoc", "ping", "http-equiv"}

    def __init__(self, page: Path, colours: str, css: str):
        super().__init__()
        self.page, self.first, self.last = page, f"<style>{colours}</style>{LINKS}", f"<style>\n{css}\n</style>"
        self.parts: list[str] = []
        self.inside: list[str] = []    # the open tags of GONE
        self.style: list[str] | None = None
        self.missing: list[str] = []

    def result(self, text: str) -> str:
        self.feed(text)
        self.close()
        if self.first or self.last:
            raise Problem("page.html 要有 <head> 和 </head>。")
        return "".join(self.parts)

    def handle_starttag(self, tag, attrs):
        if tag in self.GONE:
            self.inside.append(tag)
        if self.inside or tag in self.EMPTY:
            return
        given = {name: value or "" for name, value in attrs}
        if tag == "link":
            if "stylesheet" in given.get("rel", "").lower() and urlsplit(given.get("href", "")).path != "/static/look.css":
                if path := self.file(given.get("href", ""), self.page.parent):
                    self.parts.append(f"<style>{self.css(path.read_text(encoding='utf-8-sig'), path.parent)}</style>")
            return
        if tag == "meta" and "http-equiv" in given:
            return
        kept = {name: value for name, value in given.items() if not name.startswith("on")
                and (name not in self.ADDRESSES or value.startswith("#") and tag not in ("a", "area"))}   # #…: a part of an SVG
        if "src" in kept:
            kept["src"] = self.address(kept["src"], self.page.parent)
        if "style" in kept:
            kept["style"] = self.css(kept["style"], self.page.parent)
        self.parts.append(f"<{tag}{''.join(f' {name}={chr(34)}{escape(value)}{chr(34)}' for name, value in kept.items())}>")
        if tag == "head":
            self.parts.append(self.first)
            self.first = ""
        if tag == "style":
            self.style = []

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if tag in self.GONE or tag not in ("link", "meta", "base", "embed", "img", "input", "br", "hr", "source", "track", "col", "wbr", "area"):
            self.handle_endtag(tag)   # a part of an SVG, such as <path …/>

    def handle_endtag(self, tag):
        if self.inside:
            if tag == self.inside[-1]:
                self.inside.pop()
            return
        if tag == "style" and self.style is not None:
            self.parts.append(self.css("".join(self.style), self.page.parent))
            self.style = None
        if tag == "head":
            self.parts.append(self.last)
            self.last = ""
        self.parts.append(f"</{tag}>")

    def handle_data(self, data):
        """The parser gives the characters that a browser shows, also for &amp; and R&D. So the text is escaped again."""
        if self.style is not None:
            self.style.append(data)
        elif not self.inside:
            self.parts.append(escape(data, quote=False))

    def handle_decl(self, decl):
        if not self.inside:
            self.parts.append(f"<!{decl}>")

    def css(self, text: str, folder: Path) -> str:
        """Without the style that the page has now, and with the images inside."""
        text = re.sub(r"/\* 風格：.*?/\* 風格結束 \*/", "", text, flags=re.DOTALL)
        return re.sub(r"url\(\s*(['\"]?)([^'\")]+)\1\s*\)", lambda found: f'url("{self.address(found[2].strip(), folder)}")', text)

    def address(self, address: str, folder: Path) -> str:
        """An address on another site stays. A file of the project is inside the sample."""
        if address.startswith(("data:", "#", "//")) or urlsplit(address).scheme in ("http", "https"):
            return address
        path = self.file(address, folder)
        return data_url(path.read_bytes(), mimetypes.guess_type(path.name)[0] or "application/octet-stream") if path else ""

    def file(self, address: str, folder: Path) -> Path | None:
        """The file of an address on this page. Only what VCStage also gives to a page: stage/ and shell/static/."""
        name = unquote(urlsplit(address).path)
        for start, root in (("/stage/", STAGE), ("/static/", SHELL)):
            if name.startswith(start):
                folder, name = root, name.removeprefix(start)
        path = (folder / name).resolve()
        if path.is_file() and any(path.is_relative_to(root.resolve()) for root in (STAGE, SHELL)):
            return path
        self.missing.append(address)
        return None


# --- the whole screen


def menu(page: str) -> tuple[str, str]:
    """The pages in the menu, and 我的工具, as in static/js/main.js."""
    try:
        pages = [(one["title"], one["file"], one.get("icon")) for one in json.loads((STAGE / "pages.json").read_text(encoding="utf-8-sig"))]
    except (OSError, ValueError, LookupError, TypeError, AttributeError):   # VCStage then shows one page
        pages = [("舞台", "index.html", "home")]
    icons = dict(re.findall(r"^  (\w+): +'(<.*>)',$", (SHELL / "js" / "main.js").read_text(encoding="utf-8"), re.MULTILINE))

    def link(title, icon, on=False):
        return (f'<a class="{"on" if on else ""}"><svg class="ico" viewBox="0 0 24 24">{icons.get(icon) or icons.get("page", "")}</svg>'
                f"<span>{escape(str(title))}</span></a>")

    return "".join(link(title, icon, file == page) for title, file, icon in pages), link("我的工具", "tool")


def screen(page: str) -> tuple[str, str]:
    """The menu and the chat, from the page of VCStage, with what its programs would fill in."""
    whole = re.sub(r"<!--.*?-->", "", (SHELL / "index.html").read_text(encoding="utf-8"), flags=re.DOTALL)
    left, right = (re.search(rf"<{tag} .*?</{tag}>", whole, re.DOTALL)[0] for tag in ("nav", "aside"))
    now = look.read(STAGE)
    logo = f'<img src="{data_url(now.logo.content, now.logo.kind)}" alt="">' if now.logo else ""
    if logo or now.name:
        left = left.replace('id="wordmark"', 'id="wordmark" hidden').replace(
            '<span id="own-brand" hidden></span>', f'<span id="own-brand">{logo}{escape(now.name)}</span>')
    pages, tools = menu(page)
    left = left.replace('<div id="pages"></div>', f'<div id="pages">{pages}</div>').replace('id="tools-menu" hidden', 'id="tools-menu"')
    left = left.replace('<a href="#tools" id="tools-link"></a>', tools)
    fill = {
        '<span class="dot" id="conn-dot">': '<span class="dot ok" id="conn-dot">',
        '<span id="conn-text">': '<span id="conn-text">已連線',
        '<div class="whobar" id="whobar">': '<div class="whobar" id="whobar"><div class="line"><span class="lab">和誰聊</span>'
                                            '<button type="button" class="whobtn"><span>小幫手</span><span>▾</span></button></div>',
        'title="對話清單：選一個舊的對話，接著聊">': "><option>看樣子</option>",
        '<div class="messages" id="messages">': '<div class="messages" id="messages"><div class="bubble">這是我說的話</div>'
                                                '<div class="card"><div class="r">這是 agent 的回答。看樣子的時候，這裡不會真的回答。</div></div>',
    }
    for old, new in fill.items():
        right = right.replace(old, new)
    return left, right


def build(page: str, files: list[str]) -> str:
    path = Path(page)
    if not is_ours() or not CONTENT.is_file():
        raise Problem(f"還沒有 {CONTENT.as_posix()}。先執行 start，再把網頁的內容寫進去。")
    if not path.is_file() or not path.resolve().is_relative_to(STAGE.resolve()):
        raise Problem(f"找不到 {page}。要寫 stage/ 裡的網頁，例如 stage/index.html。")
    for old in FOLDER.glob("[123].html"):   # so nobody looks at the ones of before when this stops
        old.unlink()
    content = CONTENT.read_text(encoding="utf-8-sig")
    made, missing = [], []
    for file in files:
        try:
            name, settings, css = read_style(Path(file))
            colours = look_css(settings)
        except OSError:
            raise Problem(f"讀不到風格檔 {file}。") from None
        except Problem as why:
            raise Problem(f"{Path(file).name}：{why}") from None
        still = StillPage(path, colours, css)
        made.append((name, colours, still.result(content)))
        missing = still.missing
    if len({name for name, *_ in made}) < len(made):
        raise Problem("3 個風格檔要有不同的名字。")
    left, right = screen(path.resolve().relative_to(STAGE.resolve()).as_posix())
    shell_css = (SHELL / "css" / "style.css").read_text(encoding="utf-8")
    for number, (name, colours, inside) in enumerate(made, 1):
        links = "".join(f'<a href="{at}.html"{" aria-current=" + chr(34) + "page" + chr(34) if at == number else ""}>{at} {escape(one)}</a>'
                        for at, (one, *_) in enumerate(made, 1))
        (FOLDER / f"{number}.html").write_text(f"""<!doctype html>
<html lang="zh-Hant"><head><meta charset="utf-8"><meta http-equiv="Content-Security-Policy" content="{POLICY}">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>樣子 {number}：{escape(name)}</title>
<style>{shell_css}</style><style>{colours}</style><style>{BAR}</style></head>
<body><div id="samples">{links}<span>這是看樣子用的，按了不會改到資料。喜歡哪一種，就告訴 Coding Agent。</span></div>
{left}
<main><section class="view"><iframe sandbox="" title="舞台" srcdoc="{escape(inside)}"></iframe></section></main>
{right}
</body></html>
""", encoding="utf-8", newline="\n")
    told = [f"做好了。打開第一種，上面可以切換：\n{(FOLDER / '1.html').resolve().as_uri()}"]
    if missing:
        told.append("找不到這些檔案，樣子裡看不到它們：" + "、".join(dict.fromkeys(missing)))
    return "\n".join(told)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("start")
    commands.add_parser("remove")
    of_build = commands.add_parser("build")
    of_build.add_argument("page")
    of_build.add_argument("styles", nargs=3)
    given = parser.parse_args()
    try:
        print(start() if given.command == "start" else remove() if given.command == "remove" else build(given.page, given.styles))
    except Problem as why:
        print(why)
        sys.exit(1)
    except OSError as error:
        print(f"讀不到或寫不了 {error.filename}（{error.strerror}）。請關掉正在使用它的程式，再試一次。")
        sys.exit(1)


main()
