"""The limits of the file tools of 這台電腦 (docs/adr/0014): only files of the project, no file with secrets, and nothing of
.vcstage/. Without 這台電腦, an agent only reads the files of the Skills, and all these limits count there too (docs/adr/0019).
program.py gives refusal() to peas-agent-core, which asks it before each tool. shell/peas_skills.py asks it about each SKILL.md,
and shell/peas_docs.py about each file of the 參考資料.

peas-agent-tools has no limits of its own. So this file must understand a path exactly as its paths.py does: from the project
folder, then expanduser(), then resolve(), which also follows links and the short names of Windows. Look at both files after an
update of peas-agent-tools. The list of the files with secrets is the Secret File of VansPod (src/secretFile.ts).

These limits do not apply to commands: a command can use each file that the student can use. The warning says so.
A hard link has no other place that resolve() could find, so it counts as the file with its own name.
Only the standard library is here.
"""

from __future__ import annotations

import os
import re
from pathlib import Path

# The parameters of each file tool. Another one is refused: langchain takes the arguments out of "args" when "type" is "tool_call",
# so the tool would open another path than the one that we look at here
PARAMETERS = {"read_file": {"path", "offset", "limit"}, "write_file": {"path", "content"},
              "edit_file": {"path", "old_text", "new_text", "replace_all"}, "list_dir": {"path", "recursive", "max_entries"}}
SKILLS = (".peas", "skills")   # the folder of the Skills in the project
TELL = "請把這個原因告訴學生，不要換別的方法打開它。"
SSH_KEY = re.compile(r"id_(rsa|dsa|ecdsa|ed25519)(_sk)?")
PRIVATE_KEY = re.compile(r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----")


class Refused(Exception):
    """The text is for the agent, and it tells the student."""


class NoFile(Refused):
    """There is no such file."""


class Secret(Refused):
    """It is a file with secrets."""


class PrivateKey(Secret):
    """The text of the file has a private key."""


class Outside(Refused):
    """The place is not in the project."""


class OtherWay(Refused):
    """The agent can do it in another way, and the text says how."""


def refusal(project: str, tool: str, args: dict, *, skills_only: bool) -> str | None:
    """Why the agent cannot do this, or None. A tool that is not a file tool has no limits here.
    skills_only: the agent only reads, and only the files of the Skills."""
    refused = why(project, tool, args, skills_only=skills_only)
    if refused is None:
        return None
    return str(refused) if isinstance(refused, OtherWay) else f"{refused}{TELL}"


def why(project: str, tool: str, args: dict, *, skills_only: bool) -> Refused | None:
    """As refusal(), for code that must know which kind it is."""
    if tool not in PARAMETERS:
        return None
    try:
        _check(Path(project).expanduser().resolve(), tool, args, skills_only)
    except Refused as refused:
        return refused
    except (OSError, ValueError, RuntimeError):   # a path that this computer cannot understand, or a file that nobody can read
        return Refused("這台電腦現在打不開這個路徑。")
    return None


def leads_out(project: str, path: str, folder: tuple[str, ...]) -> bool:
    """Is the place of this path not in this folder of the project, with all links followed? This opens no file."""
    root = Path(project).expanduser().resolve()
    return not (root / path).resolve().is_relative_to(root.joinpath(*folder))


def _is_in_the_skills(root: Path, target: Path) -> bool:
    return target.is_relative_to(root.joinpath(*SKILLS))


def _check(root: Path, tool: str, args: dict, skills_only: bool) -> None:
    path = args.get("path")
    if not isinstance(path, str) or not args.keys() <= PARAMETERS[tool]:
        raise Refused(f"{tool} 的參數不對。path 要是一個路徑，也不能有別的參數。")
    path.encode("utf-8")   # a ValueError for half a letter, which nobody could write into an answer
    try:
        target = _target(root, path)
    except Outside:
        if skills_only:   # its text says that the agent can use the files of the project
            raise _only_skills(path) from None
        raise
    # target has all links followed. So a link that leads out is not in the folder, and also not when the folder itself is a link
    if skills_only and (tool != "read_file" or not _is_in_the_skills(root, target)):
        raise _only_skills(path)
    if tool == "list_dir":
        if args.get("recursive", False) is not False:   # a text such as "true" counts for the tool too
            _check_all_folders(root, target)
        return
    if tool == "read_file" and not target.is_file():   # the tool would look for it in the folders of PEAS
        raise NoFile(f"專案裡沒有「{path}」這個檔案。")
    texts = [args.get("content"), args.get("new_text")]
    if target.is_file():
        texts.append(target.read_bytes().decode("latin-1"))
    if any(isinstance(text, str) and PRIVATE_KEY.search(text) for text in texts):
        raise PrivateKey(f"「{path}」的內容有私密金鑰，是放密鑰的檔案，檔案工具不能用它。")


def _target(root: Path, path: str) -> Path:
    """The file or folder that the tool uses for this path, or Refused."""
    raw = Path(path)
    full = raw if raw.is_absolute() else root / path
    if os.name == "nt":
        if full.drive.startswith("\\\\") and full.drive.lower() != root.drive.lower():   # before resolve(), which asks that computer
            raise _outside(path)
        if ":" in os.path.splitdrive(full)[1]:   # another stream of a file
            raise Refused(f"「{path}」有冒號，檔案工具不能用這種寫法。")
    full = full.expanduser()
    target = full.resolve()
    _check_place(root, target, path)
    if is_secret_name(os.path.basename(os.path.normpath(full))):   # .env can be a link to a file with another name
        raise _secret(path)
    return target


def _check_place(root: Path, target: Path, path: str) -> None:
    """target: with all links followed."""
    if not target.is_relative_to(root):
        raise _outside(path)
    parts = target.relative_to(root).parts
    if any(_clean(part) == ".vcstage" for part in parts) or _is_in(target, root, root / ".vcstage"):
        raise Refused(f"「{path}」在 .vcstage 裡。那是 VCStage 自己的資料夾，有金鑰和對話，檔案工具不能用它。")
    if (parts and is_secret_name(parts[-1])) or any(target.is_relative_to(folder) for folder in _secret_folders()):
        raise _secret(path)


def _check_all_folders(root: Path, target: Path) -> None:
    """A recursive listing also goes into links, so none of the folders in it can be a place that is refused."""
    waiting, seen = [target], set()
    while waiting:
        folder = waiting.pop()
        if folder in seen:   # two links to each other
            continue
        seen.add(folder)
        try:
            found = [Path(entry.path) for entry in os.scandir(folder) if entry.is_dir()]
        except OSError:   # the tool cannot read it either, or it is a file
            continue
        for child in found:
            real = child.resolve()
            try:
                _check_place(root, real, child.relative_to(root).as_posix())
            except Refused as refused:
                raise OtherWay(f"不能一次列出全部：{refused}請一個一個資料夾列。") from None
            if os.path.normcase(real) == os.path.normcase(child):
                waiting.append(child)
            elif root.is_relative_to(real) or target.is_relative_to(real):   # a link to a folder above it
                raise OtherWay(f"不能一次列出全部：「{child.relative_to(root).as_posix()}」是連到上層的連結。請一個一個資料夾列。")
            else:
                waiting.append(real)


def _outside(path: str) -> Outside:
    return Outside(f"「{path}」在專案外面。檔案工具只能用這個專案裡的檔案。")


def _only_skills(path: str) -> Refused:
    return Refused(f"不能用「{path}」。你現在只能讀 {'/'.join(SKILLS)}/ 裡的檔案。")


def _secret(path: str) -> Secret:
    return Secret(f"「{path}」是放密鑰的檔案，檔案工具不能用它。")


def _clean(name: str) -> str:
    """Windows does not count dots and spaces at the end of a name, and some systems do not count the letter case."""
    return name.rstrip(". ").casefold()


def is_secret_name(name: str) -> bool:
    name = _clean(name)
    return (name in (".env", ".dev.vars", ".git-credentials") or name.startswith(".env.") or name.endswith((".pem", ".key"))
            or SSH_KEY.fullmatch(name) is not None)


def _is_in(target: Path, root: Path, folder: Path) -> bool:
    """Is it this folder or in it, whatever its name is?"""
    while target != root and target != target.parent:
        try:
            if os.path.samefile(target, folder):
                return True
        except OSError:   # one of them is not there
            pass
        target = target.parent
    return False


def _secret_folders() -> list[Path]:
    """The folders of this computer with only secrets. They count when the project folder is above them."""
    home = Path.home()
    roaming = Path(os.environ.get("APPDATA") or home / "AppData" / "Roaming")
    local = Path(os.environ.get("LOCALAPPDATA") or home / "AppData" / "Local")
    folders = [home / ".ssh", roaming / "GitHub CLI", Path(os.environ.get("XDG_CONFIG_HOME") or home / ".config") / "gh",
               local / "Google" / "Chrome" / "User Data", local / "Microsoft" / "Edge" / "User Data",
               home / ".vanspod", local / "VansPod", home / ".vcstage"]   # the last one is of shell/peas_agreement.py
    if os.environ.get("GH_CONFIG_DIR"):
        folders.append(Path(os.environ["GH_CONFIG_DIR"]))
    return [folder.resolve() for folder in folders]
