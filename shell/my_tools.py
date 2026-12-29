"""我的工具: the tools of the student in tools/, one Python function in one file (docs/adr/0006).

This module holds the rules, and it knows nothing about HTTP or MCP. The doors are thin adapters on it.
The list and the check read the text of each file and never run it, so a broken tool cannot stop the others.
Only use_my_tool and try_my_tool run a tool, in the same way: each time in a new process (shell/my_tool_process.py).

The 內建工具 are the same kind of files, in shell/builtin_tools/ (docs/adr/0024). Only a caller that says builtin=True gets them.
"""

from __future__ import annotations

import ast
import hashlib
import io
import json
import os
import re
import subprocess
import sys
import tempfile
import threading
from bisect import bisect_right
from contextlib import suppress
from dataclasses import dataclass, field, replace
from pathlib import Path

from dotenv import dotenv_values

from . import process_tree
from .agent_list import with_file
from .my_tool_process import clean, find_returns

ROOT = Path(__file__).resolve().parent.parent
TOOLS, BUILTIN_TOOLS = "tools", "shell/builtin_tools"   # as the student reads them in an error
BUILTIN_FOLDER = Path(__file__).resolve().parent / "builtin_tools"
RUN_SECONDS = 30
BUILTIN_SECONDS = 38   # to make an agent can take long, also in a queue. VansPod waits 40 seconds
DIRECT_PREFIX = "my_"   # of a direct tool, with MY_TOOLS_DIRECT in vans-mcp-server: my_order_snack
MAX_TEXT_CHARS = 100_000   # of a program that the student saves on the page
SAVE_LOCK = threading.Lock()   # one save at a time
NO_PREVIOUS = "還沒有可以還原的上一版。"
CHANGED_LATER = "這個檔案後來被改過。要改回去，請告訴 Coding Agent。"
TYPES = {"str": "text", "int": "integer", "float": "decimal", "bool": "yes_no"}
NO_TOOLS = ("這個專案還沒有「我的工具」。請使用者在自己的電腦上對 Coding Agent 說："
            "「用 vcstage skill 幫我做一個工具：（想讓工具做的事）」。")

# How the student sees each type in an error text
TYPE_NAMES = {"text": "文字", "integer": "整數", "decimal": "小數", "yes_no": "是或否（true 或 false）"}
INVALID_REQUEST = ("要求的格式不對。請給 tool_name（工具的英文名字，是文字）和 values（要填的值，是物件），"
                   "例如 {\"tool_name\": \"add_note\", \"values\": {\"text\": \"買牛奶\"}}。")


class Broken(Exception):
    """A tool file that cannot be used, with the line and the Chinese reason."""

    def __init__(self, line: int | None, reason: str):
        super().__init__(reason)
        self.line = line or 1   # some Python errors have no line
        self.reason = reason


class OtherName(Broken):
    """The file has no function with the name of the file."""


class FileChanged(Exception):
    """The file does not have the version that the student started from."""


class NoPrevious(Exception):
    """There is no 上一版 to restore. The text is the Chinese reason."""


@dataclass
class Value:
    """One value that the user of a tool fills in: one parameter of the function."""

    name: str
    label: str   # the Chinese label from the docstring, or the name
    type: str    # one of TYPES.values()
    default: ast.expr | None   # None when the value is required

    @property
    def required(self) -> bool:
        return self.default is None


@dataclass
class MyTool:
    """One tool file, as its text describes it."""

    path: Path
    title: str   # the Chinese name from @tool, or the tool_name
    purpose: str = ""
    values: list[Value] = field(default_factory=list)
    line: int = 1   # of the function
    broken: Broken | None = None
    text: str | None = None   # the whole file, or None when it is not readable as UTF-8
    version: str | None = None   # of the file, or None when nobody can read it, or when the text is not from the file
    function: ast.FunctionDef | None = None   # None when the tool is broken
    builtin: bool = False

    @property
    def tool_name(self) -> str:
        return self.path.stem

    @property
    def folder(self) -> str:
        return BUILTIN_TOOLS if self.builtin else TOOLS

    @property
    def file(self) -> str:
        return f"{self.folder}/{self.path.name}"

    @property
    def names(self) -> str:
        return both_names(self.title, self.tool_name)


@dataclass
class PageFunction:
    """One function of the page that the AI of a 即時通話 can use. It is no 我的工具: the page runs it (shell/ai_call_tools.py)."""

    tool_name: str
    title: str   # the Chinese name, or the tool_name
    purpose: str
    values: list[Value]

    @property
    def names(self) -> str:
        return both_names(self.title, self.tool_name)


def both_names(chinese: str, english: str) -> str:
    """登記點心（order_snack）, or only the English name when there is no Chinese one."""
    return english if chinese == english else f"{chinese}（{english}）"


def list_my_tools(root: Path = ROOT, builtin: bool = False) -> dict:
    """The answer of the shared tool list_my_tools. A 內建工具 also has "builtin": true, for own_agents.with_names()."""
    tools = [{**describe(tool), **({"builtin": True} if tool.builtin else {})} for tool in find_tools(root, builtin)]
    return {"ok": True, "tools": tools} if tools else {"ok": True, "tools": [], "message": NO_TOOLS}


def list_with_programs(root: Path = ROOT) -> dict:
    """The list for the 我的工具 page: each tool also has its file, the text and the version of it, and the places in it.
    no_restore is the reason why the student cannot restore the 上一版 now, or None. Each value also has its default as the program writes it, or None when it is required."""
    return {"ok": True, "tools": [describe_with_program(tool, root) for tool in find_tools(root)]}


def describe_with_program(tool: MyTool, root: Path) -> dict:
    return {**describe(tool), "values": describe_with_defaults(tool), "file": tool.file,
            "text": tool.text, "version": tool.version, "places": find_places(tool),
            "no_restore": why_no_restore(tool, root)}


def describe_with_defaults(tool: MyTool) -> list[dict]:
    if not tool.values:
        return []
    program = Program(tool.text)
    return [{**describe_value(value), "default": None if value.required else program.text_of(value.default)}
            for value in tool.values]


def check_my_tool(tool_name, values=None, root: Path = ROOT, builtin: bool = False) -> dict:
    """Can use_my_tool run this call? The answer of /check. It runs nothing."""
    return check(tool_name, values, root, builtin)[1]


def use_my_tool(tool_name, values=None, root: Path = ROOT, builtin: bool = False) -> dict:
    """The answer of the shared tool use_my_tool. It runs the tool only when the check passes."""
    return use(tool_name, values, root, builtin)[0]


def try_my_tool(tool_name, values=None, root: Path = ROOT) -> dict:
    """The answer of a 試用: the same run and the same answer as use_my_tool, and more for the page.

    After a good run: return_line, the line of the return that ran, or None when the function ended without one;
    and values_text and result_text, the values as Python writes them. After an error in the run: reason."""
    answer, more = use(tool_name, values, root)
    return {**answer, **more}


def use(tool_name, values, root: Path, builtin: bool = False) -> tuple[dict, dict]:
    """(the answer of use_my_tool, what only a 試用 also gets)."""
    tool, answer = check(tool_name, values, root, builtin)
    if not answer["ok"]:
        return answer, {}
    return run(tool, {value["name"]: value["value"] for value in answer["values"]}, root)


def check(tool_name, values, root: Path, builtin: bool = False) -> tuple[MyTool | None, dict]:
    """(the tool, the answer of /check). The order of the rules is a part of the interface (VC-358)."""
    if values is None:
        values = {}
    if not (isinstance(tool_name, str) and tool_name and isinstance(values, dict) and is_json([tool_name, values])):
        return None, invalid_request()
    tools = find_tools(root, builtin)
    tool = next((tool for tool in tools if tool.tool_name == tool_name), None)   # only the exact English name
    if tool is None:
        message = (f"沒有名字是 {tool_name} 的工具，所以沒有執行。tool_name 要填工具的英文名字。"
                   f"現有的工具：{'、'.join(found.names for found in tools)}。") if tools else NO_TOOLS
        return None, refuse("tool_not_found", message,
                            tools=[{"tool_name": found.tool_name, "title": found.title} for found in tools])
    if tool.broken:
        return tool, refuse("tool_broken", f"工具「{tool.names}」現在不能用。{tool.file} 第 {tool.broken.line} 行："
                                           f"{tool.broken.reason}請使用者把這段話告訴 Coding Agent，請它修好。",
                            tool, file=tool.file, line=tool.broken.line, reason=tool.broken.reason)
    return tool, check_values(tool, values)


def check_values(tool: MyTool | PageFunction, values: dict) -> dict:
    """The answer of /check for a tool that can run. A function of the page in a 即時通話 has the same rules."""
    filled = {name: value for name, value in values.items() if not is_blank(value)}
    missing = [value for value in tool.values if value.required and value.name not in filled]
    if missing:
        return refuse("missing_values", f"缺少：{join_names(missing)}。請問使用者，不要自己填", tool,
                      missing=[{"name": value.name, "label": value.label} for value in missing])
    unknown = [name for name in values if name not in {value.name for value in tool.values}]
    if unknown:
        allowed = f"只能填：{join_names(tool.values)}。" if tool.values else "這個工具不用填值。"
        return refuse("unknown_values", f"工具「{tool.names}」沒有這些值：{'、'.join(unknown)}。{allowed}",
                      tool, unknown=unknown)
    wrong = [value for value in tool.values if value.name in filled and not has_type(filled[value.name], value.type)]
    if wrong:
        expected = "、".join(f"{both_names(value.label, value.name)}要是{TYPE_NAMES[value.type]}" for value in wrong)
        return refuse("wrong_type", f"值的型別不對：{expected}。請改成正確的型別再試。", tool,
                      wrong=[{"name": value.name, "label": value.label, "expected": value.type}
                             for value in wrong])
    return {"ok": True, "tool_name": tool.tool_name, "title": tool.title,
            "values": [{"name": value.name, "label": value.label, "value": filled[value.name]}
                       for value in tool.values if value.name in filled]}


def check_text(tool_name, text, root: Path = ROOT) -> dict:
    """Can save_text save this text as the program of this tool? It runs nothing and writes nothing."""
    return read_new_text(tool_name, text, root)[1]


def read_new_text(tool_name, text, root: Path) -> tuple[MyTool | None, dict]:
    """(the tool with the new text, the answer of check_text)."""
    if not (isinstance(tool_name, str) and is_json(tool_name) and isinstance(text, str)):
        return None, refuse("invalid_request", "要求的格式不對。請重新整理網頁再試。")
    path = next((path for path in tool_files(root) if path.stem == tool_name), None)   # a name, never a path
    if path is None:
        return None, refuse("tool_not_found", f"tools/ 裡沒有名字是 {tool_name} 的工具，所以不能存檔。")
    if len(text) > MAX_TEXT_CHARS:
        return None, refuse("too_long", f"程式有 {len(text):,} 個字，最多只能有 {MAX_TEXT_CHARS:,} 個字，所以不能存檔。")
    tool = read_tool(path, text)
    if tool.broken:
        reason = tool.broken.reason
        if isinstance(tool.broken, OtherName):
            reason += "要改英文名字，請告訴 Coding Agent。"
        return None, refuse("tool_broken", f"第 {tool.broken.line} 行：{reason}", tool,
                            line=tool.broken.line, reason=reason)
    return tool, {"ok": True, "tool_name": tool.tool_name, "title": tool.title, "places": find_places(tool)}


def save_text(tool_name, text, version, root: Path = ROOT) -> dict:
    """Save this text as the program of this tool, when it is a good program and the file still has this version.

    The answer has the tool as list_with_programs gives it. After an error, the file is as before."""
    if not isinstance(version, str):
        return refuse("invalid_request", "要求的格式不對。請重新整理網頁再試。")
    new, answer = read_new_text(tool_name, text, root)
    if new is None:
        return answer
    with SAVE_LOCK:
        try:
            data = with_file(lambda: read_version(new.path, version))
            try:
                old = data.decode("utf-8")   # not utf-8-sig: the BOM must stay
            except UnicodeDecodeError:
                return refuse("not_utf8", "沒有存檔：這個檔案不是 UTF-8 編碼，不能在這裡改。請告訴 Coding Agent。", new)
            new_data = with_old_marks(text, old).encode()
            if new_data != data:
                replace_program(new.path, version, old, new_data, root)
        except FileChanged:
            return refuse("file_changed", "沒有存檔：Coding Agent 或別的程式剛剛改了這個檔案。", new)
        except PermissionError:
            return refuse("file_locked", "沒有存檔：別的程式正在使用這個檔案，或這個檔案是唯讀的。"
                                         "請關掉那個程式，再按一次「存檔」。", new)
        except OSError as error:
            return refuse("not_saved", f"沒有存檔：{error.strerror or error}。", new)
    return {"ok": True, "tool_name": new.tool_name, "title": new.title,
            "tool": describe_with_program(read_tool(new.path), root)}


def restore_previous(tool_name, version, root: Path = ROOT) -> dict:
    """還原上一版: swap the program of this tool and its 上一版, when the file still has this version.

    The answer is as the one of save_text. After an error, the file and the 上一版 are as before."""
    if not (isinstance(tool_name, str) and is_json(tool_name) and isinstance(version, str)):
        return refuse("invalid_request", "要求的格式不對。請重新整理網頁再試。")
    path = next((path for path in tool_files(root) if path.stem == tool_name), None)   # a name, never a path
    if path is None:
        return refuse("tool_not_found", f"tools/ 裡沒有名字是 {tool_name} 的工具，所以不能還原。")
    with SAVE_LOCK:
        tool = read_tool(path)
        try:
            data = with_file(path.read_bytes)
            previous = find_previous(path, version_of(data), root)
            if version_of(data) != version:   # another tab saved or restored
                return refuse("file_changed", "沒有還原：這個檔案剛剛換了程式。請先看現在的程式，再決定要不要還原。", tool)
            replace_program(path, version, data.decode("utf-8"), previous.encode(), root)
        except NoPrevious as why:
            return refuse("no_previous", str(why), tool)
        except FileChanged:
            return refuse("no_previous", CHANGED_LATER, tool)
        except PermissionError:
            return refuse("file_locked", "沒有還原：別的程式正在使用這個檔案，或這個檔案是唯讀的。"
                                         "請關掉那個程式，再按一次「還原上一版」。", tool)
        except OSError as error:
            return refuse("not_restored", f"沒有還原：{error.strerror or error}。", tool)
        restored = read_tool(path)
    return {"ok": True, "tool_name": restored.tool_name, "title": restored.title,
            "tool": describe_with_program(restored, root)}


def why_no_restore(tool: MyTool, root: Path) -> str | None:
    if tool.version is None:
        return "現在讀不到這個檔案，所以不能還原。"
    try:
        find_previous(tool.path, tool.version, root)
    except NoPrevious as why:
        return str(why)
    except OSError as error:
        return f"現在讀不到上一版：{error.strerror or error}。"
    return None


def find_previous(path: Path, version: str, root: Path) -> str:
    """The 上一版 that a restore puts in the place of the file with this version, or NoPrevious with the reason."""
    notes = read_notes(read_previous(path, root))
    if not notes:
        raise NoPrevious(NO_PREVIOUS)
    text = next((note["text"] for note in notes if note["saved_version"] == version), None)
    if text is None:
        raise NoPrevious(CHANGED_LATER)
    # A repair can save the same program again. A program that was good can be broken for a newer Python.
    if read_tool(path, text.removeprefix("\ufeff")).broken or version_of(text.encode()) == version:
        raise NoPrevious(NO_PREVIOUS)
    return text


def with_old_marks(text: str, old: str) -> str:
    """The text with the BOM and the newlines of the old one, because a text box in a browser has only LF.

    When the old text has two kinds of newlines, the same lines at the start and at the end keep theirs."""
    bom = "\ufeff" if old.startswith("\ufeff") else ""
    # [line, newline, line, newline, ..., line]
    before, after = (re.split(r"(\r\n|\r|\n)", program) for program in (old.removeprefix(bom), text))
    old_lines, old_ends, lines = before[::2], before[1::2], after[::2]
    most = max(["\n", "\r\n", "\r"], key=old_ends.count)
    ends = [most] * (len(lines) - 1)
    shared = min(len(old_ends), len(ends))
    start = 0
    while start < shared and lines[start] == old_lines[start]:
        ends[start] = old_ends[start]
        start += 1
    back = 1
    while back <= shared - start and lines[-back] == old_lines[-back]:   # each end is the one before this line
        ends[-back] = old_ends[-back]
        back += 1
    return bom + "".join(line + end for line, end in zip(lines, [*ends, ""]))


def read_version(path: Path, version: str) -> bytes:
    data = path.read_bytes()
    if version_of(data) != version:
        raise FileChanged
    return data


def replace_program(path: Path, version: str, old: str, new: bytes, root: Path) -> None:
    """Write the new program and keep the old one as the 上一版, or change nothing and raise OSError or FileChanged.

    The 上一版 is .vcstage/previous/<tool_name>.json. It has the text, with its BOM and newlines, and saved_version:
    the version of the file after this save. Another version in tools/ means that another program changed the file.
    A broken program is no 上一版: then the older one stays, if there is one.

    During the swap, the note also has the 上一版 of the program that is still in tools/, as before. So a crash at any
    moment loses neither program of a restore, and the version of the file tells which of the two is its 上一版."""
    note = note_of(path, root)
    note.parent.mkdir(parents=True, exist_ok=True)
    part = note.with_name(f"{path.name}.tmp")
    before = read_previous(path, root)
    if read_tool(path, old.removeprefix("\ufeff")).broken is None:
        previous = old
    else:
        previous = next((entry["text"] for entry in read_notes(before)), None)
    try:
        part.write_bytes(new)   # first a second file: a crash in the middle must not leave half a program
        if previous is not None:
            entry = {"text": previous, "saved_version": version_of(new)}
            now = [found for found in read_notes(before) if found["saved_version"] == version]
            write_note(note, json.dumps({**entry, "before": now[0]} if now else entry).encode())

        def replace() -> None:
            read_version(path, version)   # again at each try: the program that had the file can have changed it
            os.replace(part, path)

        try:
            with_file(replace)
        except (OSError, FileChanged):
            if previous is not None:   # this save did not happen
                note.unlink() if before is None else write_note(note, before)
            raise
        if previous is not None and now:
            with suppress(OSError):   # the program is in its place, and the note with both is also right
                write_note(note, json.dumps(entry).encode())
    finally:
        part.unlink(missing_ok=True)


def note_of(path: Path, root: Path) -> Path:
    return root / ".vcstage" / "previous" / f"{path.stem}.json"


def read_previous(path: Path, root: Path) -> bytes | None:
    """The bytes of the note with the 上一版 of this tool, or None when there is no note."""
    try:
        return with_file(note_of(path, root).read_bytes)
    except FileNotFoundError:
        return None


def read_notes(data: bytes | None) -> list[dict]:
    """Each {text, saved_version} in the note of a 上一版: one, or also the one before it after a crash in the swap.
    Empty when there is no note that somebody can read."""
    try:
        note = json.loads(data) if data else None
    except (ValueError, RecursionError):
        return []
    found = [note, note.get("before")] if isinstance(note, dict) else []
    return [{"text": entry["text"], "saved_version": entry["saved_version"]} for entry in found
            if isinstance(entry, dict) and isinstance(entry.get("text"), str)
            and isinstance(entry.get("saved_version"), str)]


def write_note(note: Path, data: bytes) -> None:
    part = note.with_name(note.name + ".tmp")
    try:
        part.write_bytes(data)
        with_file(lambda: os.replace(part, note))
    finally:
        part.unlink(missing_ok=True)


def refuse(error: str, message: str, tool: MyTool | PageFunction | None = None, **more) -> dict:
    known = {"tool_name": tool.tool_name, "title": tool.title} if tool else {}
    return {"ok": False, "error": error, "message": message, **known, **more}


def invalid_request() -> dict:
    return refuse("invalid_request", INVALID_REQUEST)


def is_json(value) -> bool:
    """False for NaN and for half a character: Python reads them, but an answer cannot repeat them."""
    try:
        json.dumps(value, ensure_ascii=False, allow_nan=False).encode()
        return True
    except (ValueError, RecursionError):
        return False


def is_blank(value) -> bool:
    return value is None or isinstance(value, str) and not value.strip()


def join_names(values: list[Value]) -> str:
    return "、".join(both_names(value.label, value.name) for value in values)


def has_type(value, expected: str) -> bool:
    """No conversion: "3" is not an integer. Only an integer is also a decimal. In Python, True is an int too."""
    if isinstance(value, bool):
        return expected == "yes_no"
    return isinstance(value, {"text": str, "integer": int, "decimal": (int, float), "yes_no": bool}[expected])


def run(tool: MyTool, values: dict, root: Path) -> tuple[dict, dict]:
    """Call the function in a new process, so a loop or a crash cannot stop VCStage. The answer is that of use()."""
    seconds = BUILTIN_SECONDS if tool.builtin else RUN_SECONDS
    with tempfile.TemporaryDirectory(prefix="my-tool-", ignore_cleanup_errors=True) as name:
        folder = Path(name)
        (folder / "request.json").write_text(json.dumps({"file": str(tool.path.resolve()), "folder": tool.folder, "values": values}),
                                             encoding="utf-8")
        try:
            # -B: no cached copy of shared code. -X utf8: a tool can print Chinese on each computer.
            code = process_tree.run([sys.executable, "-B", "-X", "utf8", "-m", "shell.my_tool_process", name],
                                    seconds=seconds, cwd=root, env=environment(root))
        except subprocess.TimeoutExpired:
            return refuse("timed_out", f"工具「{tool.names}」超過 {seconds} 秒還沒做完，所以已經停止。"
                                       "它可能已經做了一部分。不要自己再試一次，請先告訴使用者，並檢查結果。", tool), {}
        except OSError as error:
            return failed(tool, f"開不了新的程序：{error.strerror or error}")
        try:
            result = json.loads((folder / "result.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return failed(tool, f"程式突然結束，沒有回答（結束代碼 {code}）。")
    if "result" in result:
        return ({"ok": True, "tool_name": tool.tool_name, "title": tool.title, "result": result["result"]},
                {"return_line": result["return_line"], "result_text": repr(result["result"]),
                 "values_text": {name: repr(value) for name, value in values.items()}})
    if "refused" in result:
        return refuse(result["code"], result["refused"], tool), {}
    return failed(tool, result["reason"], result["file"], result["line"])


def failed(tool: MyTool, reason: str, file: str | None = None, line: int | None = None) -> tuple[dict, dict]:
    if file is None:
        file, line = tool.file, tool.line
    return refuse("tool_failed", f"工具「{tool.names}」執行時出錯。{file} 第 {line} 行：{reason}\n"
                                 "它可能已經做了一部分。不要自己再試一次，請先告訴使用者。",
                  tool, file=file, line=line), {"reason": reason}


def environment(root: Path) -> dict[str, str]:
    """The environment of this process without the settings that VCStage loads from .env, and without the 課堂金鑰."""
    file = root / ".env"
    text = file.read_text(encoding="utf-8", errors="replace") if file.is_file() else ""
    secret = {name.upper() for name in dotenv_values(stream=io.StringIO(text), interpolate=False)}
    loaded = ("MITAC_", "VCR_API_KEY")   # also when they are not in the file any more: .env can change after the load
    return {name: value for name, value in os.environ.items()
            if name.upper() not in secret and not name.upper().startswith(loaded)}


def describe(tool: MyTool) -> dict:
    found = {
        "tool_name": tool.tool_name,
        "title": tool.title,
        "purpose": tool.purpose,
        "values": [describe_value(value) for value in tool.values],
        "usable": tool.broken is None,
    }
    if tool.broken:
        found.update(file=tool.file, line=tool.broken.line, reason=tool.broken.reason)
    return found


def describe_value(value: Value) -> dict:
    return {"name": value.name, "label": value.label, "type": value.type, "required": value.required}


def find_tools(root: Path = ROOT, builtin: bool = False) -> list[MyTool]:
    """Every tool in tools/, in the order of the names, also the broken ones. A file that starts with _ is no tool.
    builtin: then the 內建工具 too, but not one whose name a tool of the student has."""
    mine = [read_tool(path) for path in tool_files(root)]
    if not builtin:
        return mine
    names = {tool.tool_name for tool in mine}
    return mine + [replace(read_tool(path), builtin=True) for path in py_files(BUILTIN_FOLDER) if path.stem not in names]


def tool_files(root: Path) -> list[Path]:
    return py_files(root / TOOLS)


def py_files(folder: Path) -> list[Path]:
    return [path for path in sorted(folder.glob("*.py")) if path.is_file() and not path.name.startswith("_")]


def activity_text(tool: str, tool_name: str | None = None, root: Path = ROOT) -> str | None:
    """The agent 動態 when the agent uses a 我的工具, or None when the tool is no 我的工具.

    tool: the name in the platform event. tool_name: the one in its args, if the event has it."""
    if tool == "list_my_tools":
        return "正在看我的工具"
    if tool == "use_my_tool":
        if not tool_name:
            return "正在使用：我的工具"   # the args can come in a later event
    elif tool.startswith(DIRECT_PREFIX):
        tool_name = tool.removeprefix(DIRECT_PREFIX)
    else:
        return None
    try:
        found = next((found for found in find_tools(root, builtin=True) if found.tool_name == tool_name), None)
    except OSError:   # nobody can read tools/: the reply must go on
        return None
    if found is None:
        return None
    return f"正在{found.title}" if found.builtin else f"正在使用：{found.title}"   # 正在建立 agent


def read_tool(path: Path, text: str | None = None) -> MyTool:
    """The tool in this file. With a text: the tool that the file would be with this text."""
    tool = MyTool(path, title=path.stem)
    try:
        if text is None:
            data = read_bytes(path)
            tool.version = version_of(data)
            text = decode(data)
        tool.text = text
        function = find_function(parse(tool.text, path.name), path.stem)
        tool.line = function.lineno
        title = find_title(function)
        tool.title = clean(title.value.strip()) if title else tool.title
        tool.purpose, labels = read_docstring(function)
        tool.values = read_values(function, labels)
        tool.function = function
    except Broken as broken:
        tool.broken = broken
    except (ValueError, RecursionError, MemoryError) as error:   # one file must not stop the list
        tool.broken = Broken(1, f"Python 讀不懂這個檔案。Python 的訊息：{error}")
    return tool


def read_bytes(path: Path) -> bytes:
    try:
        return with_file(path.read_bytes)
    except OSError as error:
        raise Broken(1, f"讀不到這個檔案：{error.strerror}") from error


def decode(data: bytes) -> str:
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError as error:
        raise Broken(data.count(b"\n", 0, error.start) + 1, "這個檔案不是 UTF-8 編碼。請用 UTF-8 重新存檔。") from error


def version_of(data: bytes) -> str:
    """The version of a file: another content is another version."""
    return hashlib.sha256(data).hexdigest()


def parse(text: str, file_name: str) -> ast.Module:
    """The syntax tree of a program. compile() also finds the errors that the tree does not show. Nothing runs."""
    try:
        tree = ast.parse(text)
        compile(tree, file_name, "exec", dont_inherit=True)
        return tree
    except SyntaxError as error:
        raise Broken(error.lineno, f"Python 語法錯誤：{in_chinese(error)}") from error


def in_chinese(error: SyntaxError) -> str:
    for pattern, text in SYNTAX_ERRORS:
        if re.search(pattern, error.msg):
            return text
    return f"這一行的寫法不對。Python 的訊息：{error.msg}"


# (pattern of the Python message, Chinese text)
SYNTAX_ERRORS = [
    (r"indent", "縮排不對。請檢查這一行前面的空格。"),
    (r"was never closed", "這一行的括號沒有關起來。"),
    (r"unmatched|does not match opening", "這一行的括號沒有成對。"),
    (r"unterminated", "這一行的引號沒有關起來。"),
    (r"expected ':'", "這一行少了冒號（:）。"),
]


def find_function(tree: ast.Module, name: str) -> ast.FunctionDef:
    if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]*", name):
        raise Broken(1, f"檔名 {name}.py 不能用。檔名要用英文，只能有英文字母、數字和底線，例如 add_note.py。")
    functions = [node for node in tree.body if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))]
    same_name = [node for node in functions if node.name == name]
    if not same_name:
        raise OtherName(functions[0].lineno if functions else 1,
                        f"找不到名字是 {name} 的函式。函式的名字要和檔名相同：def {name}(...)。")
    function = same_name[-1]   # Python also uses the last one
    if isinstance(function, ast.AsyncFunctionDef):
        raise Broken(function.lineno, "工具不能用 async def。請改成 def。")
    found = find_yield(function)
    if found:
        raise Broken(found.lineno, "工具不能用 yield，因為這樣不會執行裡面的程式。請改用 return。")
    return function


def find_yield(function: ast.FunctionDef) -> ast.expr | None:
    """The first yield that belongs to this function. The body of a function inside it has its own."""
    found, todo = [], list(function.body)
    while todo:   # no recursion: a very long sum is a very deep tree
        node = todo.pop()
        if isinstance(node, (ast.Yield, ast.YieldFrom)):
            found.append(node)
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)):
            todo += [node.args, *getattr(node, "decorator_list", []), *filter(None, [getattr(node, "returns", None)])]
        else:
            todo += ast.iter_child_nodes(node)
    return min(found, key=lambda node: (node.lineno, node.col_offset), default=None)


def find_title(function: ast.FunctionDef) -> ast.Constant | None:
    """The text in @tool("登記點心"), or None when the function has no @tool."""
    for decorator in function.decorator_list:
        called = isinstance(decorator, ast.Call)
        name = decorator.func if called else decorator
        if getattr(name, "id", getattr(name, "attr", None)) != "tool":   # tool, or shell.tool
            continue
        if called and len(decorator.args) == 1 and not decorator.keywords:
            text = decorator.args[0]
            if isinstance(text, ast.Constant) and isinstance(text.value, str) and text.value.strip():
                return text
        raise Broken(decorator.lineno, "@tool 裡只能有一段用引號包起來的文字，例如 @tool(\"登記點心\")。"
                                       "不能用變數或 f-string，也不能空白。")
    return None


def parameters(function: ast.FunctionDef) -> list[tuple[ast.arg, ast.expr | None]]:
    """Each parameter that a value can fill, with its default, or None when it has no default."""
    args = function.args
    defaults = [None] * (len(args.args) - len(args.defaults)) + args.defaults
    return list(zip(args.args + args.kwonlyargs, defaults + args.kw_defaults))


def read_values(function: ast.FunctionDef, labels: dict[str, str]) -> list[Value]:
    args = function.args
    for stars, arg in (("*", args.vararg), ("**", args.kwarg)):
        if arg:
            raise Broken(arg.lineno, f"工具不能用 {stars}{arg.arg}。請把每一個值分開寫。")
    if args.posonlyargs:
        raise Broken(args.posonlyargs[0].lineno, "工具的括號裡不能用 /。請刪掉它。")
    return [Value(arg.arg, labels.get(arg.arg, arg.arg), read_type(arg), default)
            for arg, default in parameters(function)]


def read_type(arg: ast.arg) -> str:
    if arg.annotation is None:
        return "text"
    written = ast.unparse(arg.annotation)
    if written not in TYPES:
        raise Broken(arg.lineno, f"值 {arg.arg} 的型別 {written} 不能用。"
                                 "只能用 str（文字）、int（整數）、float（小數）或 bool（是或否）。")
    return TYPES[written]


def read_docstring(function: ast.FunctionDef) -> tuple[str, dict[str, str]]:
    """(purpose, labels). A line `name: 名字` is the label of the value name. The purpose is the text before them."""
    names = {arg.arg for arg, _ in parameters(function)}
    purpose, labels = [], {}
    for line in clean(ast.get_docstring(function) or "").splitlines():
        label = match_label(line, names)
        if label:
            labels.setdefault(label[1], label[2].strip())
        elif not labels:
            purpose.append(line)
    return "\n".join(purpose).strip(), labels


def match_label(line: str, names) -> re.Match | None:
    """The match when this docstring line is `name: 名字` for one of the names: [1] is the name, [2] the label."""
    label = re.match(r"\s*(\w+)\s*[:：]\s*(\S.*)", line)
    return label if label and label[1] in names else None


def find_places(tool: MyTool) -> dict | None:
    """Where the text of the program has each thing that the agent sees, or None for a broken tool.

    A place is {line, column, end_line, end_column}: a line counts from 1, and a column counts from 0 in the
    UTF-16 units of a browser string. The end column is after the last character. Nothing runs.
    """
    if tool.function is None:
        return None
    program, function = Program(tool.text), tool.function
    name = program.name_of(function)
    title = find_title(function)
    purpose, labels = find_docstring_places(program, tool)
    return {
        "title": [program.place(title) if title else name],
        "tool_name": [name],
        "purpose": purpose,
        "values": {arg.arg: {"parameter": program.place(arg), "label": labels.get(arg.arg)}
                   for arg, _ in parameters(function)},
        "result": [program.place(node) for node in find_returns(function)],
    }


def find_docstring_places(program: Program, tool: MyTool) -> tuple[list[dict], dict[str, dict]]:
    """(one place for each line of the purpose, the place of the label line of each value).

    An escape such as \\n in the docstring can hide where a line is. Then the place is the whole docstring."""
    if ast.get_docstring(tool.function) is None:
        return [], {}
    docstring = tool.function.body[0].value
    whole = program.place(docstring)
    names = {value.name for value in tool.values}
    purpose, labels = [], {}
    for number, line in enumerate(docstring.value.split("\n")):
        label = match_label(line, names)
        if label:
            labels.setdefault(label[1], program.place_of_line(docstring, number, line) or whole)
        elif not labels and line.strip():
            purpose.append(program.place_of_line(docstring, number, line) or whole)
    return [whole] if whole in purpose else purpose, labels


class Program:
    """The text of a program. It turns a position of the syntax tree (a UTF-8 byte in a line) into a place."""

    def __init__(self, text: str):
        self._text = text
        self._starts = [0] + [end.end() for end in re.finditer(r"\r\n|\r|\n", text)]   # of the lines, as Python counts

    def place(self, node: ast.expr | ast.stmt | ast.arg) -> dict:
        return self._between(self._offset(node.lineno, node.col_offset),
                             self._offset(node.end_lineno, node.end_col_offset))

    def text_of(self, node: ast.expr) -> str:
        return self._text[self._offset(node.lineno, node.col_offset):
                          self._offset(node.end_lineno, node.end_col_offset)]

    def name_of(self, function: ast.FunctionDef) -> dict:
        after_def = self._offset(function.lineno, function.col_offset) + len("def")
        name = re.compile(r"[\s\\]*(\w+)").match(self._text, after_def)
        return self._between(name.start(1), name.end(1))

    def place_of_line(self, docstring: ast.Constant, number: int, line: str) -> dict | None:
        """The place of one line of the docstring, or None when the program does not have it there as it is."""
        start, end = (self._offset(docstring.lineno, docstring.col_offset),
                      self._offset(docstring.end_lineno, docstring.end_col_offset))
        if docstring.lineno + number > docstring.end_lineno:
            return None
        if number:
            start = self._starts[docstring.lineno + number - 1]
        else:
            start = re.compile(r"\w*(\"{3}|'{3}|[\"'])").match(self._text, start).end()   # after the quotes
        if docstring.lineno + number < docstring.end_lineno:
            end = self._starts[docstring.lineno + number]
        found = self._text.find(line.strip(), start, end)
        return None if found < 0 else self._between(found, found + len(line.strip()))

    def _offset(self, line: int, byte: int) -> int:
        start = self._starts[line - 1]
        end = self._starts[line] if line < len(self._starts) else len(self._text)
        return start + len(self._text[start:end].encode()[:byte].decode())

    def _between(self, start: int, end: int) -> dict:
        (line, column), (end_line, end_column) = self._in_browser(start), self._in_browser(end)
        return {"line": line, "column": column, "end_line": end_line, "end_column": end_column}

    def _in_browser(self, offset: int) -> tuple[int, int]:
        line = bisect_right(self._starts, offset)
        return line, len(self._text[self._starts[line - 1]:offset].encode("utf-16-le")) // 2
