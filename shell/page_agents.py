"""Which page of stage/ asks which Remote Agent (docs/design/make-agent.md, sections 10.1 and 10.3).

It reads the .html, .js and .mjs files and finds each agent.ask( in them. It never runs the program of a page, and
it writes nothing. The answer can miss a page, so it is only to show and to remind: nobody may delete because of it.
This module knows nothing about HTTP, the platform or agents.json.
"""

from __future__ import annotations

import json
import os
import posixpath
import re
import threading
from dataclasses import dataclass, field
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote

from .agent_list import with_file

LARGEST = 1024 * 1024   # bytes: VCStage does not read a larger file
OWN_FILES = ("agent.js", "ai.js", "db.js")   # of the template, and stage/db/
PROGRAMS = (".js", ".mjs")
UNCLEAR = object()   # an agent.ask whose agent the file does not say
EXAMPLE = "海盜店長"


@dataclass(frozen=True)
class Page:
    """One .html file. title: from pages.json, or else the file name."""
    file: str
    title: str


@dataclass(frozen=True)
class UnclearPage:
    page: Page
    files: tuple[str, ...]     # where the agent.ask is that does not say its agent
    strings: frozenset[str]    # the texts in the program of the page: one of them can be the name
    uses_list: bool = False    # it calls agent.list, so the name can come from there and a variable is right


@dataclass(frozen=True)
class Found:
    """What the last scan found. The pages are in the order of the menu, and then of their file names."""
    names: dict[str, tuple[Page, ...]] = field(default_factory=dict)     # the name in the program: the pages
    unnamed: tuple[Page, ...] = ()       # they ask the default of the 名單
    unclear: tuple[UnclearPage, ...] = ()
    unloaded: dict[str, tuple[str, ...]] = field(default_factory=dict)   # the name: the .js files that no page loads
    unreadable: tuple[str, ...] = ()     # too large, or nobody can read it

    def maybe(self, name: str) -> tuple[Page, ...]:
        """The pages that do not say their agent, but have a text that is exactly this name."""
        sure = self.names.get(name, ())
        return tuple(one.page for one in self.unclear if name in one.strings and one.page not in sure)


def to_change(found: Found, names: list[str] | tuple[str, ...], new: str) -> dict | None:
    """The pages that still write one of these other names of the agent new, or None.

    {"text": for the row, "pages", "say": what the student gives to the Coding Agent}. pages: only the sure ones."""
    written = [name for name in names if name in found.names or name in found.unloaded or found.maybe(name)]
    if not written:
        return None
    pages = list(dict.fromkeys(page for name in written for page in found.names.get(name, ())))
    maybe = [page for page in dict.fromkeys(page for name in written for page in found.maybe(name)) if page not in pages]
    scripts = list(dict.fromkeys(file for name in written for file in found.unloaded.get(name, ())))
    old = "、".join(f"「{name}」" for name in written)
    who = f"有 {len(pages)} 頁" if pages else f"可能有 {len(maybe)} 頁" if maybe else f"{'、'.join(scripts)} "
    files = "、".join([*(page.file for page in [*pages, *maybe]), *scripts])
    return {"text": f"{who}寫的是另一個名字{old}", "pages": pages,
            "say": f"請把網頁裡的 agent 名字{old}改成「{new}」。要改的有：{files}。改完再找一次，看還有沒有舊名字。"}


@dataclass
class Source:
    """What one file says."""
    asks: list = field(default_factory=list)   # of each agent.ask: a name, None (no name), or UNCLEAR
    loads: list[str] = field(default_factory=list)   # the addresses in <script src> and import
    strings: set[str] = field(default_factory=set)
    uses_list: bool = False   # it calls agent.list


class PageAgents:
    """It remembers what each file says, and reads a file again only when its change time or its size is new."""

    def __init__(self):
        self._lock = threading.Lock()
        self._known: dict[str, tuple[tuple, Source | None]] = {}   # None: too large
        self._last: tuple[Path, dict, Found] | None = None

    def scan(self, stage: Path, files: dict[str, tuple]) -> Found:
        """files: the path of each file in stage/ with (its change time, its size), as the stage watcher has them."""
        with self._lock:
            if self._last and self._last[:2] == (stage, files):
                return self._last[2]
            known, unreadable, again = {}, [], False
            for path, stamp in files.items():
                name = Path(path).relative_to(stage).as_posix()
                if not name.lower().endswith((".html", *PROGRAMS)) or name in OWN_FILES or name.startswith("db/"):
                    continue
                before = self._known.get(path)
                if before and before[0] == stamp:
                    source = before[1]
                else:
                    try:
                        source = None if stamp[1] > LARGEST else read_source(Path(path), name)
                    except FileNotFoundError:   # deleted a moment ago
                        again = True
                        continue
                    except OSError:   # another program can have it: try again at the next scan
                        unreadable.append(name)
                        known[path] = (None, None)
                        again = True
                        continue
                    except Exception:   # a file that the reader does not understand must not stop the others
                        source = None
                known[path] = (stamp, source)
                if source is None:
                    unreadable.append(name)
            self._known = known
            sources = {Path(path).relative_to(stage).as_posix(): source or Source() for path, (_, source) in known.items()}
            found = put_together(sources, read_titles(stage), unreadable)
            self._last = None if again else (stage, dict(files), found)
            return found


def read_titles(stage: Path) -> dict[str, str]:
    """The title of each file in pages.json, in the order of the menu. A broken pages.json has no titles."""
    try:
        items = json.loads(with_file((stage / "pages.json").read_bytes).decode("utf-8-sig"))
    except (OSError, ValueError, RecursionError):
        return {}
    titles = {}
    for item in items if isinstance(items, list) else []:
        if isinstance(item, dict) and isinstance(item.get("file"), str) and isinstance(item.get("title"), str):
            titles.setdefault(item["file"], clean_text(item["title"]).strip())
    return titles


def put_together(sources: dict[str, Source], titles: dict[str, str], unreadable: list[str]) -> Found:
    menu = {file: number for number, file in enumerate(titles)}
    pages = sorted((name for name in sources if name.lower().endswith(".html")),
                   key=lambda name: (menu.get(name, len(menu)), name))
    same_file = {os.path.normcase(name): name for name in sources}   # Windows: Shop.js is shop.js
    names, unnamed, unclear, loaded = {}, [], [], set()
    for name in pages:
        page = Page(name, titles.get(name) or name)
        parts = with_loaded(name, sources, same_file)
        loaded.update(parts)
        asks = [(part, ask) for part in parts for ask in sources[part].asks]
        for ask in dict.fromkeys(ask for _, ask in asks if isinstance(ask, str)):
            names.setdefault(ask, []).append(page)
        if any(ask is None for _, ask in asks):
            unnamed.append(page)
        where = tuple(dict.fromkeys(part for part, ask in asks if ask is UNCLEAR))
        if where:
            unclear.append(UnclearPage(page, where, frozenset().union(*(sources[part].strings for part in parts)),
                                       any(sources[part].uses_list for part in parts)))
    alone = {}
    for name in sorted(sources):
        if name.lower().endswith(PROGRAMS) and name not in loaded:
            for ask in dict.fromkeys(ask for ask in sources[name].asks if isinstance(ask, str)):
                alone.setdefault(ask, []).append(name)
    return Found({ask: tuple(found) for ask, found in names.items()}, tuple(unnamed), tuple(unclear),
                 {ask: tuple(found) for ask, found in alone.items()}, tuple(sorted(unreadable)))


def with_loaded(page: str, sources: dict[str, Source], same_file: dict[str, str]) -> list[str]:
    """The page and each file that it loads, also through other files."""
    parts = [page]
    for part in parts:   # it grows
        for address in sources[part].loads:
            name = same_file.get(os.path.normcase(stage_file(part, address) or ""))
            if name and name not in parts and name.lower().endswith(PROGRAMS):
                parts.append(name)
    return parts


def stage_file(from_file: str, address: str) -> str | None:
    """The file in stage/ that this address names in from_file, or None: it is somewhere else."""
    address = re.split(r"[?#]", address.strip().replace("\\", "/"))[0]
    if not address or address.startswith("//") or re.match(r"[A-Za-z][\w+.-]*:", address):
        return None
    path = posixpath.normpath(posixpath.join("/stage", posixpath.dirname(from_file), unquote(address)))
    return path.removeprefix("/stage/") if path.startswith("/stage/") else None


# --- one file


def read_source(path: Path, name: str) -> Source:
    text = with_file(path.read_bytes).decode("utf-8-sig", errors="replace")
    source = Source()
    if name.lower().endswith(".html"):
        page = PageReader()
        try:
            page.feed(text)
            page.close()
        except Exception:   # very broken HTML: what came before it still counts
            pass
        source.loads += page.loads
        for program in page.programs:
            read_program(program, source)
    else:
        read_program(text, source)
    return source


class PageReader(HTMLParser):
    """The programs of a page: its <script> elements and its attributes such as onclick."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.programs: list[str] = []
        self.loads: list[str] = []
        self._script: list[str] | None = None   # the pieces of the open <script> with a program inside

    def handle_starttag(self, tag, attrs):
        self.programs += [value for name, value in attrs if name.startswith("on") and value]
        if tag != "script":
            return
        values = dict(attrs)
        kind = (values.get("type") or "").split(";")[0].strip().lower()
        if kind not in ("", "module") and not kind.endswith(("javascript", "ecmascript")):
            return   # data, such as application/json
        if "src" in values:   # the browser does not run the text inside then
            self.loads.append(values["src"] or "")
        else:
            self._script = []

    def handle_data(self, data):
        if self._script is not None:
            self._script.append(data)

    def handle_endtag(self, tag):
        if tag == "script" and self._script is not None:
            self.programs.append("".join(self._script))
            self._script = None


# --- one program. A small reader: it knows comments, texts and regular expressions, and nothing about the rest.

TOKEN = re.compile(r"""
    (?P<skip>\s+|//[^\n\r]*|/\*.*?(?:\*/|\Z)|<!--[^\n\r]*)
  | (?P<text>"(?:[^"\\\n]|\\.)*"|'(?:[^'\\\n]|\\.)*')
  | (?P<name>[\w$]+)
  | (?P<mark>\?\.|\.\.\.|.)
""", re.X | re.S)
REGEX = re.compile(r"/(?:[^/\\\[\n]|\\.|\[(?:[^\]\\\n]|\\.)*\])+/\w*")
TEMPLATE_PART = re.compile(r"(?:[^`\\$]|\\.|\$(?!\{))*", re.S)
ESCAPE = re.compile(r"\\(u\{[0-9a-fA-F]{1,6}\}|u[0-9a-fA-F]{4}|x[0-9a-fA-F]{2}|\r\n|.)", re.S)
ESCAPED = {"n": "\n", "t": "\t", "r": "\r", "b": "\b", "f": "\f", "v": "\v", "0": "\0", "\n": "", "\r\n": "", "\r": ""}
BEFORE_REGEX = {"return", "typeof", "case", "in", "of", "delete", "void", "throw", "new", "else", "do", "await", "yield"}
NAME, TEXT, MARK = "name", "text", "mark"   # a token is (kind, value). The value of a TEXT is None with a ${ } in it


def read_program(text: str, source: Source) -> None:
    for tokens in Tokens(text).lists:
        source.strings.update(value for kind, value in tokens if kind == TEXT and value and len(value) <= 100)
        source.loads += imports(tokens)
        source.asks += asks(tokens)
        source.uses_list |= any(token == (NAME, "agent") and after_method(tokens, at + 1, "list") is not None
                                for at, token in enumerate(tokens))


class Tokens:
    """The tokens of a program. The code inside each ${ } of a template has a list of its own."""

    def __init__(self, text: str):
        self.text, self.at, self.lists = text, 0, []
        while self.at < len(text):
            self.read()

    def read(self) -> None:
        """Read up to the } that closes this ${ }, or up to the end."""
        tokens, depth = [], 0
        self.lists.append(tokens)
        while self.at < len(self.text):
            if self.text[self.at] == "`":
                tokens.append((TEXT, self.template()))
                continue
            found = TOKEN.match(self.text, self.at)
            if found[0] == "/" and starts_regex(tokens):
                found = REGEX.match(self.text, self.at) or found
            self.at = found.end()
            kind, value = found.lastgroup, found[0]
            if kind == "skip":
                continue
            if value in ("{", "}"):
                depth += 1 if value == "{" else -1
                if depth < 0:
                    return
            tokens.append((TEXT, unescape(value[1:-1])) if kind == TEXT else (kind or "regex", value))

    def template(self) -> str | None:
        self.at += 1
        parts, whole = [], True
        while self.at < len(self.text):
            part = TEMPLATE_PART.match(self.text, self.at)
            parts.append(part[0])
            self.at = part.end() + 1   # after ` or $
            if self.text[part.end():part.end() + 1] != "$":
                break
            self.at += 1
            whole = False
            self.read()
        return unescape("".join(parts).replace("\r\n", "\n")) if whole else None


def starts_regex(tokens: list[tuple]) -> bool:
    """Can a / after these tokens start a regular expression? After a value it divides."""
    if not tokens:
        return True
    kind, value = tokens[-1]
    return value in BEFORE_REGEX if kind == NAME else kind == MARK and value not in (")", "]", "}")


def unescape(text: str) -> str:
    def one(found):
        code = found[1]
        if code[0] in "ux" and len(code) > 1:
            number = int(code[1:].strip("{}"), 16)
            return chr(number) if number <= 0x10FFFF else ""
        return ESCAPED.get(code, code)
    return clean_text(ESCAPE.sub(one, text))


def clean_text(text: str) -> str:
    """Join the two halves of an emoji. A half alone is not a character, and no answer can hold it."""
    return text.encode("utf-16", "surrogatepass").decode("utf-16", "replace")


def imports(tokens: list[tuple]) -> list[str]:
    """import "./a.js", import x from "./a.js", import("./a.js") and export ... from "./a.js". Not a package name."""
    found = []
    for at, (kind, value) in enumerate(tokens):
        before = tokens[at - 1] if at else None
        if kind == TEXT and value and value.startswith(("./", "../", "/")) and (
                before in ((NAME, "import"), (NAME, "from"))
                or at > 1 and before == (MARK, "(") and tokens[at - 2] == (NAME, "import")):
            found.append(value)
    return found


def asks(tokens: list[tuple]) -> list:
    """Of each agent.ask in the tokens: the name of the agent, None (no name), or UNCLEAR."""
    found, following = [], set(zip(tokens, tokens[1:]))
    has_own = any((before, (NAME, "agent")) in following for before in ((NAME, "const"), (NAME, "let"), (NAME, "var"))) \
        or ((NAME, "agent"), (MARK, "=")) in following   # a variable of the page with the same name
    for at, token in enumerate(tokens):
        if token != (NAME, "agent"):
            continue
        after = after_method(tokens, at + 1, "ask")
        if after is None:
            if not has_own and gives_agent_away(tokens, at):
                found.append(UNCLEAR)
            continue
        if tokens[after:after + 1] == [(MARK, "?.")]:
            after += 1
        found.append(asked(split(tokens, after)) if tokens[after:after + 1] == [(MARK, "(")] else UNCLEAR)
    return found


def after_method(tokens: list[tuple], at: int, method: str) -> int | None:
    """The place after .ask or ["ask"], or None when something else follows. method: ask or list."""
    if tokens[at:at + 1] in ([(MARK, ".")], [(MARK, "?.")]):
        if tokens[at + 1:at + 2] == [(NAME, method)]:
            return at + 2
        at += 1
    return at + 3 if tokens[at:at + 3] == [(MARK, "["), (TEXT, method), (MARK, "]")] else None


def gives_agent_away(tokens: list[tuple], at: int) -> bool:
    """const { ask } = agent; or const helper = agent;"""
    if at < 2 or tokens[at - 1] != (MARK, "=") or tokens[at + 1:at + 2] and tokens[at + 1][0] == MARK \
            and tokens[at + 1][1] not in (";", ",", "}"):
        return False
    start = next((place for place in range(at - 2, max(at - 40, -1), -1)
                  if tokens[place] in ((NAME, "const"), (NAME, "let"), (NAME, "var"), (MARK, ";"))), None)
    if start is None or tokens[start][0] != NAME:
        return False
    return tokens[at - 2][0] == NAME or (NAME, "ask") in tokens[start:at]


def split(tokens: list[tuple], at: int) -> tuple[list[list[tuple]], int] | None:
    """The parts between the bracket at this place and its end, split at each comma, and the place after the end.
    None: the end is missing."""
    parts, depth = [[]], 0
    for place in range(at, len(tokens)):
        token = tokens[place]
        if token[0] == MARK and token[1] in ("(", "[", "{"):
            depth += 1
            if depth == 1:
                continue
        elif token[0] == MARK and token[1] in (")", "]", "}"):
            depth -= 1
            if depth == 0:
                return (parts if parts[-1] else parts[:-1]), place + 1   # a comma at the end adds nothing
        if token == (MARK, ",") and depth == 1:
            parts.append([])
        else:
            parts[-1].append(token)
    return None


def asked(call: tuple[list[list[tuple]], int] | None):
    arguments = call[0] if call else []
    if call is None or any(part[:1] == [(MARK, "...")] for part in arguments[:2]):
        return UNCLEAR
    if len(arguments) < 2 or arguments[1] == [(NAME, "undefined")]:
        return None
    options = arguments[1]
    fields = split(options, 0) if options[:1] == [(MARK, "{")] else None
    if fields is None or fields[1] < len(options):
        return UNCLEAR   # a variable, or more than { } alone
    name = None
    for part in fields[0]:   # as in JavaScript, the last one counts
        if part[1:2] == [(MARK, ":")] and part[0][0] in (NAME, TEXT):
            if part[0][1] == "agent":
                name = written_name(part[2:])
        elif part[:1] in ([(MARK, "...")], [(MARK, "[")]) or (NAME, "agent") in part[:2]:
            name = UNCLEAR
    return name


def written_name(value: list[tuple]):
    if value in ([(NAME, "undefined")], [(NAME, "null")]):   # agent.js sends no name then
        return None
    if len(value) == 1 and value[0][0] == TEXT and value[0][1]:
        return value[0][1].strip() or UNCLEAR
    return UNCLEAR
