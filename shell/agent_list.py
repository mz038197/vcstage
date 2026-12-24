"""The agent 名單: the Remote Agents that this project can use, in agents.json (docs/adr/0008, docs/design/page-question.md).
The list can be empty, and it can have no 預設 agent: "" (docs/design/make-agent.md, section 2.5).

This module reads, checks and writes the file, and it knows nothing about HTTP or .env.
Read the file again for each use: a git pull can change it while VCStage runs.
The file is in git. It never holds an Email, a password, a token or the address of the platform.
"""

from __future__ import annotations

import copy
import itertools
import json
import os
import threading
import time
from pathlib import Path
from typing import Callable

FIELDS = ("name", "purpose", "app_id", "app_name")   # of one agent; VCStage keeps all other fields
AGENT_FIELDS = ("agent_id", "agent_name")   # the agent of the App. An old list does not have them
SAVE_LOCK = threading.Lock()   # one save at a time
FILE_LOCK = threading.Lock()   # only for the moment of one read or one replace: on Windows they refuse each other
RETRY_SECONDS = (0.02, 0.05, 0.1, 0.2)   # the waits while another program, such as git or an editor, has the file


class BadList(Exception):
    """This agent 名單 cannot be used. The text is the Chinese reason."""


class BrokenFile(BadList):
    """agents.json is there, but it cannot be used."""


def with_file(action: Callable):
    """Read or replace a file, such as agents.json. It tries again for a short time when another program has the file."""
    for seconds in (*RETRY_SECONDS, None):
        try:
            with FILE_LOCK:
                return action()
        except PermissionError:
            if seconds is None:
                raise
        time.sleep(seconds)


def replace_file(path: Path, data: bytes) -> None:
    """Write the whole file. It writes a second file first: a crash in the middle must not leave half a file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_name(path.name + ".tmp")
    try:
        part.write_bytes(data)
        with_file(lambda: os.replace(part, path))
    finally:
        part.unlink(missing_ok=True)


def load(path: Path) -> dict | None:
    """The agent 名單, or None when the project has no agents.json. The names have no spaces around them."""
    try:
        text = with_file(path.read_bytes).decode("utf-8-sig")   # some Windows editors add a BOM
    except FileNotFoundError:
        return None
    except OSError as error:
        raise BrokenFile(f"讀不到檔案（{error.strerror}）")
    except UnicodeDecodeError:
        raise BrokenFile("檔案不是 UTF-8 文字")
    for number, line in enumerate(text.split("\n"), start=1):
        if line.startswith("<<<<<<< "):
            raise BrokenFile(f"第 {number} 行有 git 合併衝突的記號")
    try:
        return check(json.loads(text))
    except json.JSONDecodeError as error:
        raise BrokenFile(f"第 {error.lineno} 行的 JSON 寫錯了")
    except (ValueError, RecursionError):   # a number or a nesting that Python does not accept
        raise BrokenFile("JSON 寫錯了")
    except BadList as error:
        raise BrokenFile(str(error))


def update(path: Path, change: Callable[[dict | None], dict]) -> dict:
    """Read, change and write the agent 名單 with no other save between. It gives the new list.

    change gets a copy of the list, or None when there is no file, and gives back the whole new list. Change only
    your own entry. BrokenFile when the file is broken, BadList when the new list is wrong: then nothing changes."""
    with SAVE_LOCK:
        old = load(path)
        new = check(change(copy.deepcopy(old)))
        if new != old:
            write(path, new)
        return new


def write(path: Path, agents: dict) -> None:
    replace_file(path, (json.dumps(agents, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))


def rebuild(path: Path, new: dict) -> Path | None:
    """重新建立名單: the new list takes the place of a broken file. The broken text stays as a .bak file, and this gives
    its path. BadList when the file works now."""
    with SAVE_LOCK:
        try:
            works, broken = load(path) is not None, False
        except BrokenFile:
            works, broken = False, True
        if works:   # for example, a git pull repaired it after the student pressed the button
            raise BadList("agents.json 現在可以用了，不用重新建立。請按「取消」，看現在的名單")
        new = check(new)
        backup = keep_broken(path) if broken else None
        try:
            write(path, new)
        except OSError:
            if backup is not None:   # the broken file is still in its place
                backup.unlink(missing_ok=True)
            raise
        return backup


def keep_broken(path: Path) -> Path:
    """Copy the broken file to the first free name: agents.json.bak, agents.json.bak.2, and so on.

    A copy, not a rename: agents.json must not be missing for a moment, because then the App in .env counts.
    """
    content = with_file(path.read_bytes)
    for number in itertools.count(1):
        backup = path.with_name(path.name + (".bak" if number == 1 else f".bak.{number}"))
        try:
            with backup.open("xb") as file:   # x: never write over an older one
                file.write(content)
            return backup
        except FileExistsError:
            pass


def with_other_names(entry: dict, names: list[str]) -> dict:
    """The entry with these other names. Without one the field is not there."""
    names = [name for name in dict.fromkeys(names) if name != entry["name"]]
    return {**{key: value for key, value in entry.items() if key != "other_names"}, **({"other_names": names} if names else {})}


def without_name(entry: dict, name: str) -> dict:
    """The entry without this other name: from now on it means another agent."""
    others = entry.get("other_names", [])
    return with_other_names(entry, [one for one in others if one != name]) if name in others else entry


def key_of(owner: dict, name: str) -> str:
    """Which agent loses this name. The student agrees to exactly this."""
    return f"{name}/{owner['name']}/{owner['app_id']}"


def default_agent(agents: dict) -> dict | None:
    """The 預設 agent of a loaded agent 名單, or None when there is none."""
    return next((agent for agent in agents["agents"] if agent["name"] == agents["default"]), None)


def find(agents: dict, name: str) -> dict | None:
    """The agent with this name in a loaded agent 名單, or None. Spaces around the name do not count.
    First the names, and then the other names of each agent (other_names)."""
    name = name.strip()
    return next((agent for agent in agents["agents"] if agent["name"] == name),
                next((agent for agent in agents["agents"] if name in agent.get("other_names", [])), None))


def check(data) -> dict:
    """The agent 名單 with no spaces around the names. BadList when one part is missing or wrong."""
    if not isinstance(data, dict):
        raise BadList("最外層要是 { }")
    if not is_number(data.get("space_id")):
        raise BadList("space_id 要是整數")
    if not isinstance(data.get("default"), str):
        raise BadList("default 要是文字")
    if not isinstance(data.get("agents"), list):
        raise BadList("agents 要是 [ ]")
    agents = [check_agent(agent, number) for number, agent in enumerate(data["agents"], start=1)]
    names = [agent["name"] for agent in agents]
    for name in names:
        if names.count(name) > 1:
            raise BadList(f"名字「{name}」重複了")
    default = data["default"].strip()
    if default and default not in names:
        raise BadList(f"沒有寫名字的網頁問的「{default}」不在名單裡")
    return {**data, "default": default, "agents": agents}


def check_agent(agent, number: int) -> dict:
    if not isinstance(agent, dict):
        raise BadList(f"第 {number} 個 agent 要是 {{ }}")
    for field in FIELDS:
        if field not in agent:
            raise BadList(f"第 {number} 個 agent 少了 {field}")
    for field in ("name", "purpose", "app_name"):
        if not isinstance(agent[field], str):
            raise BadList(f"第 {number} 個 agent 的 {field} 要是文字")
    if agent["app_id"] is not None and not is_number(agent["app_id"]):   # null: no App chosen yet
        raise BadList(f"第 {number} 個 agent 的 app_id 要是整數或 null")
    if agent.get("agent_id") is not None and not is_number(agent["agent_id"]):
        raise BadList(f"第 {number} 個 agent 的 agent_id 要是整數或 null")
    if not isinstance(agent.get("agent_name", ""), str):
        raise BadList(f"第 {number} 個 agent 的 agent_name 要是文字")
    others = agent.get("other_names", [])
    if not isinstance(others, list) or not all(isinstance(other, str) for other in others):
        raise BadList(f"第 {number} 個 agent 的 other_names 要是文字的 [ ]")
    name = agent["name"].strip()
    if not name:
        raise BadList(f"第 {number} 個 agent 沒有名字")
    return {**agent, "name": name}


def is_number(value) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)   # in Python, true is also an int
