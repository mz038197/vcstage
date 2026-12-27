"""加檔案, 換掉 and 刪除 of the 參考資料 in the window of a PEAS agent (docs/adr/0020). Only the port of the window calls this
(agent_window.py). Each change counts at once: 儲存 does not know it.

A new file is checked before it goes into the folder, so an old one with the same name stays when nobody can use the new one.
"""

from __future__ import annotations

import os
import re
import secrets
import threading
from contextlib import suppress
from pathlib import Path

from . import peas_docs, peas_docs_window
from .agent_list import with_file
from .agent_work import Stop
from .peas import peas_files
from .peas_tools import name_for_window

NOT_IN_A_NAME = re.compile(r'[<>:"/\\|?*\x00-\x1f\x7f]')
# Windows cannot open them, whatever comes after the point. A group with other computers must not get such a file from git
OF_WINDOWS = re.compile(r"(con|prn|aux|nul|conin\$|conout\$|(com|lpt)[0-9¹²³])\s*(\..*)?", re.IGNORECASE)
LONGEST_NAME = 200   # bytes

BAD_NAME = "這個檔案名字不能用。請換一個名字再加。"
LONG_NAME = "這個檔案名字太長。請改短一點再加。"
FULL = f"已經有 {peas_docs.MOST_FILES} 份，請先刪掉一份"
FOLDER = "已經有同名的資料夾"

_one_change = threading.Lock()


def add(root: Path, name: str, content: bytes, replace: bool) -> dict:
    """replace: the student agreed that the file with this name goes away. Without it, such a file is the code same_name."""
    try:
        _check_name(name)
        _check_folder(root)
        with _one_change:
            old = _with_this_name(root, name, replace)
            try:
                _check_room(root, old)
                peas_docs.check(root, name, content)
            except peas_docs.Unusable as unusable:
                stays = "舊的還在。" if old else ""
                raise Stop("not_usable", f"「{name}」不能用：{unusable}。{stays}") from None
            old = _with_this_name(root, name, replace)   # the check can take a minute
            _write(root, old or name, content)
    except Stop as stop:
        return _refused(root, stop)
    return {"ok": True, "message": f"{'換掉了' if old else '加好了'}「{name_for_window(old or name)}」。", "docs": peas_docs_window.shown(root)}


def delete(root: Path, name: str) -> dict:
    """name: as the window shows it. Only a file of the list has one, so no path gets to another file."""
    try:
        _check_folder(root)
        with _one_change:
            real = next((one for one in peas_docs.names(root) if name_for_window(one) == name), None)
            if real is None:
                raise Stop("gone", f"「{name}」已經不在了。")
            try:
                with_file(root.joinpath(*peas_docs.PLACE, real).unlink)
            except FileNotFoundError:
                raise Stop("gone", f"「{name}」已經不在了。") from None
            except OSError as error:
                raise _busy(name, error, "刪不掉") from None
    except Stop as stop:
        return _refused(root, stop)
    return {"ok": True, "message": f"刪掉了「{name}」。", "docs": peas_docs_window.shown(root)}


def _refused(root: Path, stop: Stop) -> dict:
    return {**stop.result(None), "docs": peas_docs_window.shown(root)}


def _busy(name: str, error: OSError, what: str) -> Stop:
    if isinstance(error, PermissionError):
        return Stop("in_use", f"{what}「{name}」。可能有別的程式正在用它，請關掉那個程式，再試一次。")
    return Stop("not_written", f"{what}「{name}」：{error.strerror or '這台電腦不能寫這個檔案'}。")


def _check_name(name: str) -> None:
    try:
        size = len(name.encode())
    except UnicodeEncodeError:   # half a letter
        raise Stop("bad_name", BAD_NAME) from None
    if size > LONGEST_NAME:
        raise Stop("bad_name", LONG_NAME)
    if not name or NOT_IN_A_NAME.search(name) or name[0] == "." or name[-1] in ". " or OF_WINDOWS.fullmatch(name):
        raise Stop("bad_name", BAD_NAME)


def _check_folder(root: Path) -> None:
    """The folder can be a link. Then a change here would be a change of files that are not in the project."""
    place = "/".join(peas_docs.PLACE)
    try:
        if not peas_files.leads_out(str(root), place, peas_docs.PLACE):
            return
    except (OSError, ValueError, RuntimeError):
        pass
    raise Stop("link_out", f"{place}/ 連到專案外面，所以不能在這裡加或刪除。")


def _with_this_name(root: Path, name: str, replace: bool) -> str | None:
    """The file that is there with this name, or None. Windows does not count the letter case, and the agent does not count
    different forms of the same character."""
    folder = root.joinpath(*peas_docs.PLACE)
    if (folder / name).is_dir():
        raise Stop("not_usable", f"「{name}」不能用：{FOLDER}。")
    there = peas_docs.names(root)
    old = name if name in there else next((one for one in there if _is_same(folder, one, name)), None)
    if old is not None and not replace:
        raise Stop("same_name", f"已經有「{name_for_window(old)}」。要換掉嗎？")
    return old


def _is_same(folder: Path, one: str, name: str) -> bool:
    if peas_docs.same_characters(one) == peas_docs.same_characters(name):
        return True
    if one.casefold() != name.casefold():
        return False
    try:
        return os.path.samefile(folder / one, folder / name)
    except OSError:   # this computer counts the letter case, and there is no file with this name
        return False


def _check_room(root: Path, old: str | None) -> None:
    if sum(doc.name != old for doc in peas_docs.read(root).usable) >= peas_docs.MOST_FILES:
        raise peas_docs.Unusable(FULL)


def _write(root: Path, name: str, content: bytes) -> None:
    """The file is complete or not there: it comes from .vcstage/, which is not in git."""
    folder, part = root.joinpath(*peas_docs.PLACE), root / ".vcstage" / f"new-{secrets.token_hex(8)}.tmp"
    try:
        folder.mkdir(parents=True, exist_ok=True)
        part.parent.mkdir(exist_ok=True)
        part.write_bytes(content)
        with_file(lambda: os.replace(part, folder / name))
    except OSError as error:
        raise _busy(name, error, "放不進") from None
    finally:
        with suppress(OSError):
            part.unlink(missing_ok=True)
