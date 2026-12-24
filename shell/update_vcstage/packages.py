"""The Python packages of the student in pyproject.toml and uv.lock (docs/adr/0011).

merge() gives the published pyproject.toml, with its comments, and the packages that the student added. lock() lets uv
make uv.lock again. Both know nothing about an update, so 恢復原本的 can use them too."""

from __future__ import annotations

import copy
import json
import re
import subprocess
import tempfile
import tomllib
from collections import Counter
from dataclasses import dataclass, replace
from pathlib import Path

from repo import Stop
from uv_settings import without_other_work

PYPROJECT, LOCK = "pyproject.toml", "uv.lock"
SECONDS = 300
SOURCES = ("tool", "uv", "sources")


# --- one requirement, such as pandas[excel]>=2; sys_platform == 'win32'
NEED = re.compile(r"\s*([A-Za-z0-9](?:[A-Za-z0-9._-]*[A-Za-z0-9])?)\s*(?:\[([^\]]*)\])?\s*"
                  r"(?:@\s*(\S+)|\(?([^;()@]*)\)?)\s*(?:;(.*))?", re.DOTALL)


def normal(name: str) -> str:
    """The name for a comparison (PEP 503)."""
    return re.sub(r"[-_.]+", "-", name).lower()


@dataclass(frozen=True)
class Need:
    name: str
    extras: tuple[str, ...]
    url: str | None
    limits: tuple[str, ...]
    marker: str

    def __str__(self) -> str:
        extras = f"[{','.join(self.extras)}]" if self.extras else ""
        where = f" @ {self.url}" if self.url else ",".join(self.limits)
        return f"{self.name}{extras}{where}" + (f" ; {self.marker}" if self.marker else "")

    def means(self) -> tuple:
        """Equal for two texts with the same meaning."""
        return normal(self.name), {normal(extra) for extra in self.extras}, self.url, set(self.limits), self.marker


def read_need(text: str) -> Need:
    found = NEED.fullmatch(text)
    if not found:
        raise ValueError(text)
    name, extras, url, limits, marker = found.groups()
    return Need(name, tuple(part.strip() for part in (extras or "").split(",") if part.strip()), url,
                tuple("".join(part.split()) for part in (limits or "").split(",") if part.strip()),
                " ".join((marker or "").replace('"', "'").split()))


def together(ours: Need, other: Need) -> Need:
    """One requirement with the extras and the limits of both."""
    known = {normal(extra) for extra in ours.extras}
    return replace(ours, extras=(*ours.extras, *(extra for extra in other.extras if normal(extra) not in known)),
                   limits=tuple(dict.fromkeys((*ours.limits, *other.limits))))


# --- can two version limits both be true? (PEP 440)
VERSION = re.compile(r"v?(?:(\d+)!)?(\d+(?:\.\d+)*)(?:[-_.]?(alpha|a|beta|b|preview|pre|rc|c)[-_.]?(\d*))?"
                     r"(?:[-_.]?(?:post|rev|r)[-_.]?(\d*))?(?:[-_.]?dev[-_.]?(\d*))?(\.\*)?", re.IGNORECASE)
LIMIT = re.compile(r"(~=|==|!=|<=|>=|<|>)([^=].*)")
PARTS, HUGE = 8, 10 ** 9


@dataclass(frozen=True)
class Limit:
    sign: str
    release: tuple[int, ...]
    is_prefix: bool
    version: tuple   # in the order of PEP 440

    def allows(self, version: tuple) -> bool:
        def starts_with(release: tuple[int, ...]) -> bool:
            return (version[0], version[1][:len(release)]) == (self.version[0], release)

        if self.sign == "~=":
            return version >= self.version and starts_with(self.release[:-1])
        if self.sign in ("==", "!="):
            return (starts_with(self.release) if self.is_prefix else version == self.version) == (self.sign == "==")
        if version[:2] == self.version[:2] and (self.sign == "<" and is_early(version) and not is_early(self.version)
                                                or self.sign == ">" and is_post(version) and not is_post(self.version)):
            return False   # <2 does not take 2.0rc1, and >1.0 does not take 1.0.post1
        return {"<": version < self.version, "<=": version <= self.version,
                ">": version > self.version, ">=": version >= self.version}[self.sign]

    def near(self) -> list[tuple]:
        """The version itself, one directly above and below it, and the first one after the prefix."""
        epoch, full = self.version[:2]
        found = [self.version, final(epoch, full), final(epoch, (*full[:-1], full[-1] + 1))]
        used = [number for number, part in enumerate(full) if part]
        if used:
            found.append(final(epoch, (*full[:used[-1]], full[used[-1]] - 1, *[HUGE] * (PARTS - used[-1] - 1))))
        for prefix in (self.release, self.release[:-1]):
            if prefix:
                found.append(final(epoch, padded((*prefix[:-1], prefix[-1] + 1))))
        return found


def padded(release: tuple[int, ...]) -> tuple[int, ...]:
    return (*release, *[0] * (PARTS - len(release)))


def final(epoch: int, release: tuple[int, ...]) -> tuple:
    return epoch, release, 0, 0, -1, HUGE


def is_early(version: tuple) -> bool:
    """A pre-release or a development release."""
    return version[2] < 0 or version[5] != HUGE


def is_post(version: tuple) -> bool:
    return version[4] >= 0


def read_limit(text: str) -> Limit:
    found = LIMIT.fullmatch(text)
    version = found and VERSION.fullmatch(found[2])
    if not version:
        raise ValueError(text)
    epoch, numbers, early, early_number, post, dev, is_prefix = version.groups()
    release = tuple(map(int, numbers.split(".")))
    if len(release) >= PARTS:
        raise ValueError(text)
    step = {"a": -3, "b": -2, "r": -1, "c": -1, "p": -1}[early[0].lower()] if early else \
        -4 if dev is not None and post is None else 0
    order = (int(epoch or 0), padded(release), step, int(early_number or 0),
             -1 if post is None else int(post or 0), HUGE if dev is None else int(dev or 0))
    return Limit(found[1], release, bool(is_prefix), order)


def both_possible(one: Need, other: Need) -> bool:
    """False also when nobody can say it. Then the student decides."""
    if one.url or other.url:
        return one.url == other.url
    if not one.limits or not other.limits or set(one.limits) == set(other.limits):
        return True
    try:
        limits = [read_limit(text) for text in (*one.limits, *other.limits)]
    except ValueError:
        return False
    return any(all(limit.allows(version) for limit in limits) for near in limits for version in near.near())


# --- pyproject.toml
class Pyproject:
    """The lists of packages, the sources of [tool.uv.sources], and all the rest. ValueError: nobody can read it."""

    def __init__(self, content: bytes):
        self.text = content.decode("utf-8-sig").replace("\r\n", "\n")
        self.data = tomllib.loads(self.text)
        self.rest = copy.deepcopy(self.data)
        project, tool = self.rest.get("project", {}), self.rest.get("tool", {})
        uv = tool.get("uv", {})
        lists = {("project", "dependencies"): project.pop("dependencies", None),
                 **{("project", "optional-dependencies", name): items
                    for name, items in project.pop("optional-dependencies", {}).items()},
                 **{("dependency-groups", name): items for name, items in self.rest.pop("dependency-groups", {}).items()}}
        self.sources = {normal(name): (name, value) for name, value in uv.pop("sources", {}).items()}
        for inside, name in ((tool, "uv"), (self.rest, "tool")):   # an empty table is no difference
            if inside.get(name) == {}:
                del inside[name]
        self.paths, self.lists = {}, {}
        for path, items in lists.items():
            if items is not None:
                if not isinstance(items, list):   # a text would give one package for each letter
                    raise ValueError(PYPROJECT)
                key = (*path[:-1], normal(path[-1]))
                self.paths[key], self.lists[key] = path, items
        self.needs = {key: [read_need(item) if isinstance(item, str) else item for item in items]
                      for key, items in self.lists.items()}

    def names(self, key: tuple | None = None) -> set[str]:
        """The packages of one list, or of all lists."""
        return {normal(need.name) for at, needs in self.needs.items() if key in (None, at)
                for need in needs if isinstance(need, Need)}

    def for_lock(self) -> str:
        """The parts that decide what is in uv.lock."""
        project = self.data.get("project", {})
        return json.dumps([[project.get(name) for name in ("name", "version", "requires-python", "dependencies",
                                                           "optional-dependencies", "dynamic")],
                           self.data.get("dependency-groups"), self.data.get("tool", {}).get("uv")],
                          sort_keys=True, default=str)


def read(content: bytes) -> Pyproject:
    try:
        return Pyproject(content)
    except (AttributeError, TypeError) as error:   # for example dependency-groups = "pandas"
        raise ValueError(str(error)) from error


def is_readable(content: bytes) -> bool:
    try:
        read(content)
        return True
    except ValueError:
        return False


def why_not_toml(content: bytes) -> str:
    try:
        tomllib.loads(content.decode("utf-8-sig"))
        return ""
    except ValueError as error:
        return f"不是正確的 TOML：{error}"


def needs_same_lock(one: bytes, other: bytes) -> bool:
    try:
        return read(one).for_lock() == read(other).for_lock()
    except ValueError:
        return False


@dataclass(frozen=True)
class Merge:
    published: bytes            # our pyproject.toml without a change
    result: bytes               # ... with the packages of the student. Where both cannot be true, our limits stay
    added: tuple[str, ...] = ()      # the names of all packages that the student added
    kept: tuple[str, ...] = ()       # the ones that need no question, as the student wrote them
    is_only_packages: bool = False   # the student changed nothing else
    conflict: str = ""               # the packages whose limits cannot both be true
    with_mine: bytes | None = None   # the result with the limits of the student for these packages


def merge(old: bytes, student: bytes, new: bytes, name_of_new: str = "新版") -> Merge:
    """Add the packages of the student to `new`. For 恢復原本的, `old` and `new` are the same file.
    `name_of_new`: what the student reads for `new` in a conflict."""
    try:
        before, mine, ours = read(old), read(student), read(new)
        added = [(key, need, text) for key, needs in mine.needs.items()
                 for need, text in zip(needs, mine.lists[key])
                 if isinstance(need, Need) and normal(need.name) not in before.names(key)]
        only = _is_only_packages(before, mine, {normal(need.name) for _key, need, _text in added})
    except ValueError:
        return Merge(new, new)
    names = tuple(dict.fromkeys(normal(need.name) for _key, need, _text in added))
    conflicts = {name: words for name in names if (words := _conflict(name, added, mine, ours, name_of_new))}
    try:
        result = _with_packages(ours, mine, added, conflicts, student_wins=False)
        with_mine = _with_packages(ours, mine, added, conflicts, student_wins=True) if conflicts else None
    except (ValueError, KeyError):   # no safe way to write it, so the Coding Agent combines the file
        return Merge(new, new, names)
    return Merge(new, result, names, tuple(dict.fromkeys(text for _key, need, text in added
                                                         if normal(need.name) not in conflicts)),
                 only, "；".join(conflicts.values()), with_mine)


def _is_only_packages(before: Pyproject, mine: Pyproject, added: set[str]) -> bool:
    """A removed package, another version of our package and a new comment are more than added packages."""
    def still(key: tuple) -> list:
        names = before.names(key)
        return [need.means() if isinstance(need, Need) else need for need in mine.needs.get(key, [])
                if not isinstance(need, Need) or normal(need.name) in names]

    def was(key: tuple) -> list:
        return [need.means() if isinstance(need, Need) else need for need in before.needs[key]]

    new_sources = mine.sources.keys() - before.sources.keys()
    return (before.rest == mine.rest
            and all(key in mine.needs and _same_items(was(key), still(key)) for key in before.needs)
            and all(needs and all(isinstance(need, Need) for need in needs)
                    for key, needs in mine.needs.items() if key not in before.needs)
            and all(mine.sources.get(name) == source for name, source in before.sources.items())
            and new_sources <= added - before.names()
            and not Counter(scan(mine.text).comments) - Counter(scan(before.text).comments))


def _same_items(one: list, other: list) -> bool:
    return len(one) == len(other) and all(item in other for item in one) and all(item in one for item in other)


def _conflict(name: str, added: list, mine: Pyproject, ours: Pyproject, name_of_new: str) -> str:
    """"" when both can stay. uv installs one version for all lists, so a package in another list counts too."""
    rivals = [need for needs in ours.needs.values() for need in needs
              if isinstance(need, Need) and normal(need.name) == name]
    for _key, need, _text in added:
        if normal(need.name) == name:
            for rival in rivals:
                if not both_possible(rival, need):
                    return f"套件 {name}：{name_of_new}要 {rival}，你的是 {need}"
    source, our_source = (side.sources.get(name, ("", None))[1] for side in (mine, ours))
    if rivals and source is not None and source != our_source:
        return f"套件 {name}：{name_of_new}和你的來源不同，你的是 {toml(source)}"
    return ""


def _with_packages(ours: Pyproject, mine: Pyproject, added: list, conflicts: dict[str, str], student_wins: bool) -> bytes:
    lists = {key: list(items) for key, items in ours.lists.items()}
    paths, sources = dict(ours.paths), {}
    for key, need, text in added:
        name, entry = normal(need.name), need
        rivals = [(at, number, rival) for at, needs in ours.needs.items() for number, rival in enumerate(needs)
                  if isinstance(rival, Need) and normal(rival.name) == name]
        if name in conflicts and student_wins:
            for at, number, rival in rivals:
                lists[at][number] = str(replace(rival, url=need.url, limits=need.limits))
        elif name in conflicts:
            other = next((rival for _at, _number, rival in rivals if not both_possible(rival, need)), rivals[0][2])
            entry = replace(need, url=other.url, limits=other.limits)
        paths.setdefault(key, mine.paths[key])
        items = lists.setdefault(key, [])
        same = [number for number, item in enumerate(items) if isinstance(item, str)
                and normal(read_need(item).name) == name and read_need(item).marker == need.marker]
        if same:
            now = read_need(items[same[0]])
            one = together(now, entry)
            if one.means() != now.means():
                items[same[0]] = str(one)
        else:   # also when only the marker differs: both lines are true then
            items.append(text if entry is need else str(entry))
        if name in mine.sources and (not rivals or name in conflicts and student_wins):
            sources[name] = mine.sources[name]
    result = _write(ours, paths, lists, sources)
    check = Pyproject(result)   # the text must say exactly this, or the Coding Agent gets the file
    if (check.lists, check.sources, check.rest) != (lists, {**ours.sources, **sources}, ours.rest):
        raise ValueError(PYPROJECT)
    return result


# --- write into the text of pyproject.toml, because tomllib only reads. The comments stay
TOKEN = re.compile(r'"""(?:\\.|[^\\])*?"{3,5}|\'\'\'.*?\'{3,5}|"(?:\\.|[^"\\\n])*"|\'[^\'\n]*\'|#[^\n]*|[\[\]{}=,\n]'
                   r'|[^\[\]{}=,\n#"\']+', re.DOTALL)


@dataclass
class Array:
    start: int                    # after [
    end: int                      # before ]
    items: list[tuple[int, int]]  # the strings
    last: int | None              # the end of the last item
    has_comma: bool               # after the last item


@dataclass
class Scan:
    arrays: dict[tuple, Array]
    tables: dict[tuple, int]   # where a new line at the end of a table goes
    comments: list[str]


def _path(text: str) -> tuple[str, ...]:
    """The names in a line such as [tool."uv"] or a.b = 0."""
    found, inside = [], tomllib.loads(text)
    while isinstance(inside, (dict, list)) and inside:
        if isinstance(inside, dict):
            found.append(next(iter(inside)))
            inside = inside[found[-1]]
        else:
            inside = inside[0]
    return tuple(found)


def scan(text: str) -> Scan:
    """For text that tomllib can read."""
    result = Scan({}, {(): 0}, [])
    table, path, array, depth, line = (), None, None, 0, 0
    for token in TOKEN.finditer(text):
        word, start, end = token[0], token.start(), token.end()
        if word.startswith("#"):
            result.comments.append(word.strip())
        elif path is None:   # a header, or the name before =
            if word == "\n":
                if text[line:start].lstrip().startswith("["):
                    table = _path(text[line:start])
                    result.tables[table] = end
                line = end
            elif word == "=":
                path = (*table, *_path(text[line:start] + "= 0"))
        elif word == "\n":
            if not depth:
                path, array, line = None, None, end
                result.tables[table] = end
        elif word in ("]", "}"):
            depth -= 1
            if array and depth == 0:
                array.end = start
            elif array and depth == 1:
                array.last, array.has_comma = end, False
        elif word in ("[", "{"):
            if word == "[" and not depth:
                array = result.arrays[path] = Array(end, end, [], None, False)
            depth += 1
        elif array and depth == 1:
            if word == ",":
                array.has_comma = True
            elif word.strip():
                array.last, array.has_comma = end, False
                if word[0] in "\"'":
                    array.items.append((start, end))
    return result


def toml(value: object) -> str:
    if isinstance(value, dict):
        return "{ " + ", ".join(f"{_name(name)} = {toml(inside)}" for name, inside in value.items()) + " }"
    if isinstance(value, list):
        return "[" + ", ".join(map(toml, value)) + "]"
    return json.dumps(value, ensure_ascii=False)


def _name(name: str) -> str:
    return name if re.fullmatch(r"[A-Za-z0-9_-]+", name) else toml(name)


def _write(ours: Pyproject, paths: dict, lists: dict, sources: dict) -> bytes:
    text = ours.text if ours.text.endswith("\n") else ours.text + "\n"
    found, edits, lines = scan(text), [], {}
    for key, items in lists.items():
        words = [toml(item) for item in items if isinstance(item, str)]
        if key not in ours.lists:
            lines.setdefault(paths[key][:-1], []).append(
                f"{_name(paths[key][-1])} = [\n" + "".join(f"    {word},\n" for word in words) + "]\n")
            continue
        old = [item for item in ours.lists[key] if isinstance(item, str)]
        array = found.arrays[paths[key]]
        edits += [(*array.items[number], words[number]) for number, item in enumerate(old) if toml(item) != words[number]]
        if words[len(old):]:
            edits += _more(text, array, words[len(old):])
    for name, value in sources.values():
        lines.setdefault(SOURCES, []).append(f"{_name(name)} = {toml(value)}\n")
    for table, new in lines.items():
        if table in found.tables:
            edits.append((found.tables[table],) * 2 + ("".join(new),))
        else:
            text += f"\n[{'.'.join(map(_name, table))}]\n" + "".join(new)
    for start, end, word in sorted(edits, reverse=True):
        text = text[:start] + word + text[end:]
    return text.encode("utf-8")


def _more(text: str, array: Array, words: list[str]) -> list[tuple[int, int, str]]:
    """The edits that put these items at the end of a list, in the form that the list has."""
    line = text.rfind("\n", 0, array.end) + 1
    if line > array.start and not text[line:array.end].strip():   # ] has its own line
        edits = [(line, line, "".join(f"    {word},\n" for word in words))]
        return edits if array.last is None or array.has_comma else [*edits, (array.last, array.last, ",")]
    if array.last is None:
        return [(array.start, array.start, "\n" + "".join(f"    {word},\n" for word in words))]
    return [(array.last, array.last, "".join(f", {word}" for word in words))]


def find(content: bytes, names: list[str]) -> tuple[list[str], list[str]]:
    """These packages as pyproject.toml has them now, and the names that it does not have."""
    try:
        now = read(content)
    except ValueError:
        return [], list(names)
    there = [item for key, needs in now.needs.items() for need, item in zip(needs, now.lists[key])
             if isinstance(need, Need) and normal(need.name) in names]
    return list(dict.fromkeys(there)), [name for name in names if name not in now.names()]


# --- uv.lock
def lock(project: Path, start: bytes, student: bytes | None, added: list[str]) -> None:
    """uv makes uv.lock again. `start` is ours, so our versions stay. `student` is the uv.lock of the student: the added
    packages also keep their versions when that is possible. uv changes no other file, and it does not read .env."""
    versions = _versions(student, added)
    for words in ([[word for version in versions for word in ("--upgrade-package", version)]] if versions else []) + [[]]:
        (project / LOCK).write_bytes(start)
        problem = _run_uv_lock(project, words)
        if problem is None:
            return
    raise Stop("uv 不能依照你的套件重新產生 uv.lock，所以已經全部退回，請確認網路和下面的原因，再試一次。", problem)


def _versions(content: bytes | None, names: list[str]) -> list[str]:
    try:
        packages = tomllib.loads((content or b"").decode("utf-8")).get("package", [])
        found = [(package["name"], package["version"]) for package in packages
                 if package["name"] in names and "registry" in package["source"]]
    except (ValueError, KeyError, TypeError, AttributeError):
        return []
    count = Counter(name for name, _version in found)   # two versions: one for each system
    return [f"{name}=={version}" for name, version in found if count[name] == 1]


def _run_uv_lock(project: Path, words: list[str]) -> str | None:
    """None, or why it did not work."""
    with tempfile.TemporaryFile() as output:   # not a pipe: a process that uv started can hold it after the time limit
        try:
            done = subprocess.run(["uv", "lock", "--no-progress", "--color", "never", *words], cwd=project,
                                  env=without_other_work(), stdin=subprocess.DEVNULL, stdout=output,
                                  stderr=subprocess.STDOUT, timeout=SECONDS)
        except FileNotFoundError as error:
            raise Stop("這台電腦找不到 uv，所以已經全部退回，請先安裝 uv，再試一次。") from error
        except subprocess.TimeoutExpired:
            return f"等了 {SECONDS} 秒還沒有做完。"
        output.seek(0)
        return None if done.returncode == 0 else output.read().decode("utf-8", "replace")[-2000:].strip()
