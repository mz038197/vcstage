"""The files of the agents that this project made (docs/design/make-agent.md, section 2).

    agents/<file>.md              Agent 設定: the text that describes one agent
    agents/<file>.record.json     建立記錄: which agent on the platform it is, and what was sent last
    .vcstage/made-agents.json     what this computer sent, and the work that is half done. Not in git
    .vcstage/chat.json            the 聊天對象. Not in git

This module reads, checks and writes them. It knows nothing about HTTP and never asks the platform.
<file> is the name of the .md file without its ending. Read a file again for each use: git or the Coding Agent
can change it while VCStage runs. The files in agents/ never hold an Email, a password or the address of the platform.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import secrets
import string
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from . import agent_first_tools
from .agent_list import replace_file, with_file

MY_TOOLS, ALL_TOOLS = "我的工具", "vans-mcp 全部"   # the two values of 工具
FIELD_NAMES = {"name": "名字", "purpose": "用途", "tools": "工具", "personality": "個性"}
LIMITS = {"name": 30, "purpose": 200, "personality": 20000}
RESERVED = {"user", "con", "prn", "aux", "nul", *(f"{port}{n}" for port in ("com", "lpt") for n in range(1, 10))}
# The platform takes {name} in the personality for a variable. When it finds none, the agent cannot answer (Ch.14).
VARIABLE = re.compile(r"\{\s*((?:app:|user:|temp:)?[A-Za-z_][A-Za-z0-9_]*\??)\s*\}")
CONTROL = re.compile(r"[\x00-\x1f\x7f-\x9f\u2028\u2029]")
CONFLICT = ("<<<<<<< ", ">>>>>>> ")
LOCK = threading.Lock()   # one change of a file at a time


# --- Agent 設定


@dataclass(frozen=True)
class Settings:
    """What one Agent 設定 says."""
    name: str
    purpose: str
    personality: str
    tools: str = MY_TOOLS


@dataclass(frozen=True)
class AgentFile:
    """One agents/<file>.md. It has settings, or the problem that says why VCStage cannot use it."""
    file: str
    settings: Settings | None
    problem: str | None
    version: str | None   # changes with each change of the file; None when nobody can read it


class BadFile(Exception):
    """This Agent 設定 cannot be used. The text is the Chinese reason."""


class FileChanged(Exception):
    """The Agent 設定 is not the one that the student saw any more."""


def read_all(root: Path) -> dict[str, AgentFile]:
    """Each Agent 設定 of the project, sorted by file. A broken one stops only itself."""
    found = {path.stem: read_one(path) for path in md_files(root)}
    names: dict[str, list[str]] = {}
    for file in found.values():
        if file.settings:
            names.setdefault(file.settings.name, []).append(file.file)
    for files in names.values():
        for file in files if len(files) > 1 else []:
            other = next(name for name in files if name != file)
            found[file] = AgentFile(file, None, f"名字和 {other}.md 一樣。請改其中一個。", found[file].version)
    return found


def md_files(root: Path) -> list[Path]:
    try:
        paths = list((root / "agents").iterdir())
    except (FileNotFoundError, NotADirectoryError):
        return []
    return sorted(path for path in paths
                  if path.suffix.lower() == ".md" and path.stem.lower() != "readme" and path.is_file())


def read_one(path: Path) -> AgentFile:
    version = None
    try:
        problem = file_name_problem(path.stem)
        if problem:
            raise BadFile(problem)
        data = with_file(path.read_bytes)
        version = version_of(data)
        return AgentFile(path.stem, parse(data.decode("utf-8-sig")), None, version)
    except OSError as error:
        problem = f"讀不到檔案（{error.strerror}）。"
    except UnicodeDecodeError:
        problem = "檔案不是 UTF-8 文字。"
    except BadFile as error:
        problem = str(error)
    return AgentFile(path.stem, None, problem, version)


def problem_of_name(root: Path, name: str) -> str | None:
    """Why the Agent 設定 with this name cannot be used, or None. A broken file can still say its name."""
    for path in md_files(root):
        try:
            text = with_file(path.read_bytes).decode("utf-8-sig", errors="replace")
        except OSError:
            continue
        line = re.search(r"^[ \t]*名字[ \t]*[：:](.*)$", text, re.MULTILINE)
        if line and line[1].strip() == name:
            problem = read_all(root)[path.stem].problem
            if problem:
                return f"{path.name}：{problem}"
    return None


def version_of(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def file_name_problem(file: str) -> str | None:
    if not re.fullmatch(r"[a-z][a-z0-9_]{0,39}", file):
        return "檔名只能用小寫英文字母、數字和底線，第一個要是字母，最多 40 個字。"
    return "這個檔名不能用，請換一個。" if file in RESERVED else None


def parse(text: str) -> Settings:
    """The settings in the text of a file. BadFile says the line and the reason."""
    lines = text.replace("\r\n", "\n").split("\n")
    for number, line in enumerate(lines, start=1):
        if line.startswith(CONFLICT):
            raise BadFile(f"第 {number} 行有 git 合併衝突的記號。")
    if lines[0].rstrip() != "---":
        raise BadFile("第 1 行要是 ---。")
    end = next((number for number, line in enumerate(lines[1:], start=1) if line.rstrip() == "---"), None)
    if end is None:
        raise BadFile("找不到第二個 ---。欄位寫完以後，要有一行 ---。")
    keys = {FIELD_NAMES[key]: key for key in ("name", "purpose", "tools")}
    values, places = {}, {"personality": end + 1}   # places: the line number of each field
    for number, line in enumerate(lines[1:end], start=2):
        if not line.strip():
            continue
        title, colon, value = (part.strip(" \t") for part in re.split("([：:])", line, maxsplit=1)) \
            if re.search("[：:]", line) else (line, "", "")
        if not colon:
            raise BadFile(f"第 {number} 行要寫成「名字：內容」。")
        if title not in keys:
            raise BadFile(f"第 {number} 行的「{title}」不能用。只能寫名字、用途和工具。")
        if keys[title] in values:
            raise BadFile(f"第 {number} 行的「{title}」重複了。")
        values[keys[title]], places[keys[title]] = value, number
    settings = Settings(values.get("name", ""), values.get("purpose", ""), "\n".join(lines[end + 1:]),
                        values.get("tools") or MY_TOOLS)
    for problem in problems(settings, places).values():
        raise BadFile(problem)
    return clean(settings)


def clean(settings: Settings) -> Settings:
    """The settings as they are in a file: no spaces around a field, no empty lines around the personality."""
    lines = settings.personality.replace("\r\n", "\n").split("\n")
    while lines and not lines[-1].strip():
        lines.pop()
    start = next((number for number, line in enumerate(lines) if line.strip()), 0)
    return Settings(settings.name.strip(), settings.purpose.strip(), "\n".join(lines[start:]), settings.tools.strip())


def problems(settings: Settings, places: dict[str, int] | None = None) -> dict[str, str]:
    """What is wrong with each field: {"name": "還沒有寫名字。"}. The keys are the fields of Settings.

    places has the line of each field in the file. A form has none: there a line number counts from the first line
    of the personality."""
    places, found, cleaned = places or {}, {}, clean(settings)

    def at(key: str) -> str:
        return f"第 {places[key]} 行的" if key in places else ""

    for key in ("name", "purpose"):
        if CONTROL.search(getattr(cleaned, key)):
            found[key] = f"{at(key)}{FIELD_NAMES[key]}有不能用的字元。"
    if cleaned.tools not in (MY_TOOLS, ALL_TOOLS):
        found["tools"] = f"{at('tools')}工具只能寫「{MY_TOOLS}」或「{ALL_TOOLS}」。"
    for key, limit in LIMITS.items():
        size = len(getattr(cleaned, key))
        if not size:
            found[key] = f"還沒有寫{FIELD_NAMES[key]}。"
        elif size > limit:
            found[key] = f"{FIELD_NAMES[key]}最多 {limit} 個字，現在有 {size} 個字。"
    variable = VARIABLE.search(settings.personality)
    if variable and "personality" not in found:
        number = places.get("personality", 0) + settings.personality.count("\n", 0, variable.start()) + 1
        found["personality"] = f"第 {number} 行的 {{{variable[1]}}} 會讓 agent 不能回答。請拿掉大括號。"
    return found


def name_problem(name: str) -> str | None:
    """What is wrong with the name of an agent, or None."""
    return problems(Settings(name, "-", "-")).get("name")


def as_text(settings: Settings) -> str:
    """The whole file. ValueError when the settings have a problem: then a file could not hold them."""
    wrong = problems(settings)
    if wrong:
        raise ValueError(" ".join(wrong.values()))
    good = clean(settings)
    return f"---\n名字：{good.name}\n用途：{good.purpose}\n工具：{good.tools}\n---\n{good.personality}\n"


def settings_path(root: Path, file: str) -> Path:
    return root / "agents" / f"{file}.md"


def create(root: Path, settings: Settings) -> str:
    """Write a new Agent 設定 and give its file name. The name is random: two members of a group can both make one."""
    data = as_text(settings).encode("utf-8")
    (root / "agents").mkdir(parents=True, exist_ok=True)
    while True:
        file = "agent_" + "".join(secrets.choice(string.ascii_lowercase + string.digits) for _ in range(4))
        if record_path(root, file).exists():   # the .md of an agent on the platform is gone: not its name
            continue
        try:
            with settings_path(root, file).open("xb") as new:   # x: never write over another one
                new.write(data)
            return file
        except FileExistsError:
            pass


def replaced(old: bytes, settings: Settings) -> bytes:
    """The whole new file in the place of old. The BOM and the kind of newline stay."""
    text = as_text(settings)
    if b"\r\n" in old:
        text = text.replace("\n", "\r\n")
    return text.encode("utf-8-sig" if old.startswith(b"\xef\xbb\xbf") else "utf-8")


def version_after(root: Path, file: str, settings: Settings) -> str:
    """The version that the file gets from replace()."""
    return version_of(replaced(bytes_or_none(settings_path(root, file)) or b"", settings))


def bytes_or_none(path: Path) -> bytes | None:
    try:
        return with_file(path.read_bytes)
    except FileNotFoundError:
        return None


def replace(root: Path, file: str, settings: Settings, seen: str | None) -> None:
    """Write the whole Agent 設定 again. seen: the version that the student saw, or None when the
    student knows that the file is gone. FileChanged when it is another one.

    The old file stays in .vcstage/previous-agents/, only the last one."""
    write_over(root, file, seen, lambda old: replaced(old or b"", settings))


def change_tools(root: Path, file: str, tools: str, seen: str) -> None:
    """The same as replace(), but only the line of 工具 changes."""
    write_over(root, file, seen, lambda old: with_tools_line(old, tools))


def with_tools_line(old: bytes, tools: str) -> bytes:
    """A good file with this value of 工具. Without that line, it goes under 用途."""
    lines = old.decode("utf-8").split("\n")   # the BOM and each \r stay
    end = next(number for number, line in enumerate(lines[1:], start=1) if line.rstrip() == "---")
    places = {re.split("[：:]", line)[0].strip(" \t"): number for number, line in enumerate(lines[:end]) if number}
    number, purpose = places.get(FIELD_NAMES["tools"]), places[FIELD_NAMES["purpose"]]
    new = f"{FIELD_NAMES['tools']}：{tools}" + ("\r" if lines[purpose].endswith("\r") else "")
    if number is None:
        lines.insert(purpose + 1, new)
    else:
        lines[number] = new
    return "\n".join(lines).encode("utf-8")


def write_over(root: Path, file: str, seen: str | None, change: Callable[[bytes | None], bytes]) -> None:
    path = settings_path(root, file)
    with LOCK:
        old = bytes_or_none(path)
        if (None if old is None else version_of(old)) != seen:
            raise FileChanged(file)
        new = change(old)
        if old is not None:
            replace_file(root / ".vcstage" / "previous-agents" / path.name, old)
        replace_file(path, new)


def put_away(root: Path, file: str) -> None:
    """Move the Agent 設定 to .vcstage/previous-agents/, as <file>-deleted.md. It never writes over another file: the name is not one
    of write_over(), and an older one with this name stays. Without the Agent 設定 there is nothing to do."""
    folder, number = root / ".vcstage" / "previous-agents", 1
    folder.mkdir(parents=True, exist_ok=True)
    with LOCK:
        while (kept := folder / f"{file}-deleted{'' if number == 1 else f'-{number}'}.md").exists():
            number += 1
        try:
            with_file(lambda: settings_path(root, file).rename(kept))
        except FileNotFoundError:
            pass


# --- 建立記錄


RECORD_VERSION = 1
NUMBER, NUMBER_OR_NONE, TEXT, YES_NO, TEXTS = "number", "number or null", "text", "true or false", "texts"
RECORD_FIELDS = {
    "version": NUMBER, "space_id": NUMBER, "agent_id": NUMBER, "platform_name": TEXT, "app_id": NUMBER,
    "sent": {"name": TEXT, "purpose": TEXT, "tools": TEXT, "personality": TEXT},
    "platform": {"description": TEXT, "instruction": TEXT},
    "mcp_id": NUMBER_OR_NONE, "tool_names": TEXTS, "made_mcp_entry": YES_NO, "tools_waiting": YES_NO,
}
# first_tools: agent_first_tools.py. made_by_agent: an agent made this one (own_agents.py)
RECORD_OPTIONAL = {"app_name": TEXT, "first_tools": TEXT, "made_by_agent": YES_NO}


class BrokenRecord(Exception):
    """This 建立記錄 cannot be used. The text is the whole Chinese message for the student."""


def record_path(root: Path, file: str) -> Path:
    return root / "agents" / f"{file}.record.json"


def read_record(root: Path, file: str) -> dict | None:
    """The 建立記錄 of agents/<file>.md, or None when the project has none."""
    try:
        text = with_file(record_path(root, file).read_bytes).decode("utf-8-sig")
    except FileNotFoundError:
        return None
    except OSError as error:
        raise broken_record(file, f"讀不到檔案（{error.strerror}）")
    except UnicodeDecodeError:
        raise broken_record(file, "檔案不是 UTF-8 文字")
    for number, line in enumerate(text.split("\n"), start=1):
        if line.startswith(CONFLICT):
            raise broken_record(file, f"第 {number} 行有 git 合併衝突的記號")
    try:
        record = json.loads(text)
    except json.JSONDecodeError as error:
        raise broken_record(file, f"第 {error.lineno} 行的 JSON 寫錯了")
    except (ValueError, RecursionError):
        raise broken_record(file, "JSON 寫錯了")
    check_record(file, record)
    return record


def read_records(root: Path) -> dict[str, dict | BrokenRecord]:
    """Each 建立記錄 of the project, sorted by file. A broken one gives its BrokenRecord."""
    found: dict[str, dict | BrokenRecord] = {}
    for path in sorted((root / "agents").glob("*.record.json")):
        file = path.name.removesuffix(".record.json")
        try:
            record = read_record(root, file)
        except BrokenRecord as error:
            found[file] = error
        else:
            if record is not None:
                found[file] = record
    return found


def write_record(root: Path, file: str, record: dict) -> None:
    """Write the 建立記錄. The fields that VCStage does not know stay. A broken one raises BrokenRecord and stays."""
    record = {"version": RECORD_VERSION, **record}
    check_record(file, record)
    with LOCK:
        old = read_record(root, file) or {}
        new = {**record, **unknown(old, {**RECORD_FIELDS, **RECORD_OPTIONAL})}
        for part in ("sent", "platform"):
            new[part] = {**record[part], **unknown(old.get(part, {}), RECORD_FIELDS[part])}
        write_json(record_path(root, file), new)


def delete_record(root: Path, file: str) -> None:
    with LOCK:
        with_file(lambda: record_path(root, file).unlink(missing_ok=True))


def unknown(old: dict, known: dict) -> dict:
    return {key: value for key, value in old.items() if key not in known}


def check_record(file: str, record) -> None:
    if not isinstance(record, dict):
        raise broken_record(file, "最外層要是 { }")
    version = record.get("version")
    if fits(version, NUMBER) and version > RECORD_VERSION:
        raise BrokenRecord(f"建立記錄（{file}.record.json）是新版的 VCStage 寫的。請先更新 VCStage。")
    problem = record_problem(record, RECORD_FIELDS)
    if not problem:
        problem = next((f"{key} 的內容不對" for key, kind in RECORD_OPTIONAL.items()
                        if key in record and not fits(record[key], kind)), None)
    if problem:
        raise broken_record(file, problem)


def record_problem(part: dict, fields: dict, before: str = "") -> str | None:
    for key, kind in fields.items():
        if key not in part:
            return f"少了 {before}{key}"
        if isinstance(kind, dict) and isinstance(part[key], dict):
            problem = record_problem(part[key], kind, f"{key}.")
            if problem:
                return problem
        elif isinstance(kind, dict) or not fits(part[key], kind):
            return f"{before}{key} 的內容不對"
    return None


def fits(value, kind: str) -> bool:
    if kind == TEXTS:
        return isinstance(value, list) and all(isinstance(item, str) for item in value)
    if kind in (TEXT, YES_NO):
        return isinstance(value, str if kind == TEXT else bool)
    if value is None:
        return kind == NUMBER_OR_NONE
    return isinstance(value, int) and not isinstance(value, bool)   # in Python, true is also an int


def broken_record(file: str, reason: str) -> BrokenRecord:
    return BrokenRecord(f"建立記錄（{file}.record.json）壞了：{reason}。"
                        "請 Coding Agent 選其中一個版本，整份保留，不要兩份混在一起。")


def same_text(one: str, other: str) -> bool:
    """Are the two texts the same? The platform can change the newlines and the spaces around a text."""
    return one.replace("\r\n", "\n").strip() == other.replace("\r\n", "\n").strip()


def made_here(root: Path, agents: dict) -> dict[str, dict]:
    """The agents of a loaded agent 名單 that this project made: {file: the entry of the 名單} (section 2.5).

    A broken 建立記錄 has no numbers to compare. It counts for the agent with the name in the Agent 設定."""
    found, settings = {}, read_all(root)
    for file, record in read_records(root).items():
        good = isinstance(record, dict)
        names = {record["sent"]["name"]} if good else set()
        if file in settings and settings[file].settings:
            names.add(settings[file].settings.name)

        def is_it(entry: dict) -> bool:
            if good and entry.get("agent_id") is not None:
                return (agents["space_id"], entry["agent_id"]) == (record["space_id"], record["agent_id"])
            if good and entry["app_id"] is not None:
                return (agents["space_id"], entry["app_id"]) == (record["space_id"], record["app_id"])
            return entry["name"] in names

        entry = next((entry for entry in agents["agents"] if is_it(entry)), None)
        if entry is not None:
            found[file] = entry
    return found


def list_entry(record: dict) -> dict:
    """The agent of a 建立記錄 as an entry of the agent 名單."""
    return {"name": record["sent"]["name"], "purpose": record["sent"]["purpose"], "app_id": record["app_id"],
            "app_name": record.get("app_name", record["platform_name"]), "agent_id": record["agent_id"],
            "agent_name": record["platform_name"]}


# --- .vcstage/made-agents.json


@dataclass(frozen=True)
class Place:
    """Which platform, account and project folder. Another account and a copied project have made nothing."""
    base_url: str
    account: str   # the Email of the login
    root: Path

    def __post_init__(self):
        object.__setattr__(self, "base_url", self.base_url.rstrip("/"))

    def fields(self) -> dict:
        return {"base_url": self.base_url, "account": self.account, "folder": os.path.abspath(self.root)}

    def has(self, item: dict) -> bool:
        return self.has_login(item) and isinstance(item.get("folder"), str) \
            and os.path.normcase(item["folder"]) == os.path.normcase(os.path.abspath(self.root))

    def has_login(self, item: dict) -> bool:
        return item.get("base_url") == self.base_url and isinstance(item.get("account"), str) \
            and item["account"].lower() == self.account.lower()


def find_made(place: Place, space_id: int, file: str) -> dict | None:
    """What this computer, folder and account sent for agents/<file>.md in this Space, with a copy of its record."""
    return next((item for item in read_made(place.root)["agents"]
                 if place.has(item) and (item.get("space_id"), item.get("file")) == (space_id, file)), None)


def record_to_use(place: Place, agents: dict | None, file: str, record):
    """The 建立記錄 of the project. When it has none for this Space, the copy of this computer counts (section 2.6).

    git can put back an older one, from before the first tools were connected. That end stays: else 接上工具 could
    bring back a tool that the student took away."""
    if agents and (record is None or isinstance(record, dict) and record["space_id"] != agents["space_id"]):
        copy = (find_made(place, agents["space_id"], file) or {}).get("record")
        try:
            check_record(file, copy)
            return copy
        except BrokenRecord:   # no copy, or a broken one
            pass
    if isinstance(record, dict) and not agent_first_tools.are_connected(record):
        copy = copy_of(place, file, record)
        if copy and agent_first_tools.are_connected(copy):
            return {**record, **{key: copy[key] for key in agent_first_tools.FIELDS if key in copy}}
    return record


def copy_of(place: Place, file: str, record: dict) -> dict | None:
    """The 建立記錄 that this computer wrote last for the same agent as record. The one in the project can be older,
    when git put it back (section 2.6)."""
    copy = (find_made(place, record["space_id"], file) or {}).get("record")
    try:
        check_record(file, copy)
    except BrokenRecord:   # no copy, or a broken one
        return None
    return copy if copy["agent_id"] == record["agent_id"] else None


def put_made(place: Place, file: str, record: dict) -> None:
    """Remember that this place sent this agent. It takes the place of an older one in the same Space."""
    new = {**place.fields(), "space_id": record["space_id"], "agent_id": record["agent_id"], "file": file,
           "record": record}
    put(place, "agents", new, ("space_id", "file"))


def end_first_tools(place: Place, space_id: int, agent_id: int) -> None:
    """The student saved the tools of this agent in its window, so 接上工具 is over. Without a 建立記錄 it does nothing."""
    def is_it(record) -> bool:
        return isinstance(record, dict) and (record.get("space_id"), record.get("agent_id")) == (space_id, agent_id)

    files = set()
    for file, record in read_records(place.root).items():
        if is_it(record):
            write_record(place.root, file, agent_first_tools.ended(record))
            files.add(file)
    for item in read_made(place.root)["agents"]:
        if place.has(item) and is_it(item.get("record")) and isinstance(item.get("file"), str):
            put_made(place, item["file"], agent_first_tools.ended(item["record"]))
            files.add(item["file"])
    for file in files:   # a half-done 接上工具. An update of the file has a file_version, and stays
        work = find_work(place, file, space_id)
        if work and work.get("kind") == "update" and "file_version" not in work:
            remove_work(place, file, space_id)


def forget_made(place: Place, space_id: int, file: str) -> None:
    """This place has nothing to do with the agent of agents/<file>.md in this Space any more."""
    def change(data: dict) -> None:
        data["agents"] = [item for item in data["agents"] if not (
            place.has(item) and (item.get("space_id"), item.get("file")) == (space_id, file))]
    change_made(place.root, change)


def all_work(place: Place) -> list[dict]:
    """The work of this place that is half done. kind: make | update | prepare | delete."""
    return [item for item in read_made(place.root)["work"] if place.has(item)]


def find_work(place: Place, file: str, space_id: int | None = None) -> dict | None:
    """The half-done work for agents/<file>.md in this Space, or None. Without a Space: in any one.
    The work of another Space waits there. Nobody uses it, and nobody takes it out (section 6.2)."""
    return next((item for item in all_work(place) if is_work(item, file, space_id)), None)


def is_work(item: dict, file: str, space_id: int | None) -> bool:
    return item.get("file") == file and space_id in (None, item.get("space_id"))


def is_saved_version(work: dict | None, version: str | None) -> bool:
    """Is this work the half-done update of the file of now? Not when somebody changed the file later."""
    return bool(work) and work.get("kind") == "update" and version is not None and work.get("file_version") == version


def put_work(place: Place, work: dict) -> None:
    """Remember half-done work before the next step. It takes the place of the older work for the same file
    and Space. A prepare, and a delete of an agent from somewhere else, have no file: there the agent on the platform counts."""
    put(place, "work", {**work, **place.fields()}, ("space_id", "file") if "file" in work else NUMBER_KEYS)


def remove_work(place: Place, file: str, space_id: int | None = None) -> None:
    def change(data: dict) -> None:
        data["work"] = [item for item in data["work"] if not (place.has(item) and is_work(item, file, space_id))]
    change_made(place.root, change)


NUMBER_KEYS = ("kind", "space_id", "agent_id")


def is_by_number(item: dict, kind: str, space_id: int, agent_id: int) -> bool:
    return "file" not in item and tuple(item.get(key) for key in NUMBER_KEYS) == (kind, space_id, agent_id)


def find_prepare(place: Place, space_id: int, agent_id: int) -> dict | None:
    """The half-done 準備好 of an agent that was made somewhere else, or None (section 11.6)."""
    return find_by_number(place, "prepare", space_id, agent_id)


def find_by_number(place: Place, kind: str, space_id: int, agent_id: int) -> dict | None:
    return next((item for item in all_work(place) if is_by_number(item, kind, space_id, agent_id)), None)


def remove_prepare(place: Place, space_id: int, agent_id: int) -> None:
    remove_by_number(place, "prepare", space_id, agent_id)


def remove_by_number(place: Place, kind: str, space_id: int, agent_id: int) -> None:
    def change(data: dict) -> None:
        data["work"] = [item for item in data["work"] if not (place.has(item) and is_by_number(item, kind, space_id, agent_id))]
    change_made(place.root, change)


def put(place: Place, part: str, new: dict, keys: tuple[str, ...]) -> None:
    def change(data: dict) -> None:
        items = data[part]
        for number, item in enumerate(items):
            if place.has(item) and all(item.get(key) == new[key] for key in keys):
                items[number] = {**item, **new}
                return
        items.append(new)
    change_made(place.root, change)


def made_path(root: Path) -> Path:
    return root / ".vcstage" / "made-agents.json"


def read_made(root: Path) -> dict:
    """made-agents.json. A missing or broken one is empty. OSError when nobody can read it now: that is not empty,
    because then VCStage would forget half-done work and make a second agent."""
    return read_json(made_path(root), made_is_good) or {"agents": [], "work": []}


def made_is_good(data: dict) -> bool:
    return all(isinstance(data.get(part), list) and all(isinstance(item, dict) for item in data[part])
               for part in ("agents", "work"))


def change_made(root: Path, change: Callable[[dict], None]) -> None:
    """Read, change and write made-agents.json, one change at a time. A broken one stays as a .bak file."""
    path = made_path(root)
    with LOCK:
        data = read_made(root)
        if path.exists() and read_json(path, made_is_good) is None:
            replace_file(path.with_name(path.name + ".bak"), with_file(path.read_bytes))
        change(data)
        write_json(path, data)


# --- .vcstage/chat.json


def chat_path(root: Path) -> Path:
    return root / ".vcstage" / "chat.json"


def read_chat(place: Place, space_id: int) -> dict | None:
    """The agent that this account chose for the chat in this Space: agent_id (or None), app_id and name."""
    try:
        chat = read_json(chat_path(place.root), chat_is_good)
    except OSError:
        return None
    return chat if chat and place.has_login(chat) and chat.get("space_id") == space_id else None


def chat_is_good(data: dict) -> bool:
    return fits(data.get("agent_id"), NUMBER_OR_NONE) and fits(data.get("app_id"), NUMBER) \
        and fits(data.get("name"), TEXT)


def write_chat(place: Place, space_id: int, agent_id: int | None, app_id: int, name: str,
               from_space: bool = False) -> None:
    """from_space: the agent is not one of this project. The file has the field only then."""
    path = chat_path(place.root)
    with LOCK:
        old = read_json(path, lambda _data: True) or {}
        old.pop("from_space", None)
        write_json(path, {**old, **({"from_space": True} if from_space else {}), "base_url": place.base_url, "account": place.account, "space_id": space_id,
                          "agent_id": agent_id, "app_id": app_id, "name": name})


# --- JSON


def read_json(path: Path, is_good: Callable[[dict], bool]) -> dict | None:
    """The object in the file, or None when the file is missing or broken."""
    try:
        data = json.loads(with_file(path.read_bytes).decode("utf-8-sig"))
    except (FileNotFoundError, ValueError, RecursionError):   # bad JSON and bad UTF-8 are both a ValueError
        return None
    return data if isinstance(data, dict) and is_good(data) else None


def write_json(path: Path, data: dict) -> None:
    replace_file(path, (json.dumps(data, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))
