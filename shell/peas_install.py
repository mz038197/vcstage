"""The packages of PEAS (docs/adr/0014): a Python environment of its own in .vcstage/peas/, apart from the one of VCStage.

shell/peas/packages.txt is the list, and it comes with VCStage. Each version in it is fixed, and the four PEAS packages are
fixed to a commit. publish/peas_packages.py makes the list. uv installs it when the student chooses PEAS for the first time.

Each installation gets a new folder, and ready.json names the one that works. It is written last, so an installation that
stopped in the middle never counts, and an environment that PEAS still uses does not change.
"""

from __future__ import annotations

import hashlib
import os
import re
import secrets
import shutil
import subprocess
import threading
import time
from pathlib import Path
from typing import Callable

from . import agent_files, my_tools, process_tree
from .agent_work import Stop
from .update_vcstage.uv_settings import without_other_work

PACKAGES = Path(__file__).resolve().parent / "peas" / "packages.txt"
OURS = ("peas-agent-core", "peas-agent-mcp", "peas-agent-skills", "peas-agent-tools")   # uv builds only these four
PYTHON = "3.12"   # PEAS needs 3.12 or newer. uv downloads it when the computer does not have it
UV: list[str] | None = None   # None: the uv of this computer. A test puts another program here
SECONDS = 30 * 60   # for one command of uv, on a slow network
WAIT_SECONDS = 0.5   # between two looks at a reply that still runs
OTHER_SETTINGS = ("UV_PYTHON", "UV_PYTHON_DOWNLOADS", "UV_REQUIRE_HASHES")   # they would change what uv installs

NOT_INSTALLED = "這台電腦還沒有安裝 PEAS。請打開「連線設定」，在第 1 步按「安裝 PEAS」。"
OLD_PACKAGES = "VCStage 更新了 PEAS 的套件，要再安裝一次。請打開「連線設定」，在第 1 步按「安裝 PEAS」。"
STOPPED = "上次安裝到一半就關掉了，所以還沒有裝好。請再試一次。"
ELSEWHERE = "另一個 VCStage 正在安裝 PEAS。"
PROBLEMS = (   # words of uv or of the system, and what the student reads
    (r"no space left|os error 112\b|not enough space", "磁碟的空間不夠，所以沒有裝好。請先清出空間，再試一次。"),
    (r"error sending request|dns error|client error \(connect\)|tcp connect error|timed out|connection (?:reset|closed|refused)",
     "下載時網路斷了，所以沒有裝好。請確認網路，再試一次。"),
)
UNKNOWN = "安裝沒有成功。請再試一次。還是不行時，請把 .vcstage/peas/install.log 給老師看。"


# --- what is on this computer


def folder(root: Path) -> Path:
    return root / ".vcstage" / "peas"


def ready_path(root: Path) -> Path:
    return folder(root) / "ready.json"


def python(root: Path) -> tuple[Path | None, str | None]:
    """(the Python program of the environment that is ready, None), or (None, why it is not ready). It starts nothing.
    Ask before each start of PEAS: an update of VCStage can change the list."""
    ready = agent_files.read_json(ready_path(root), lambda data: isinstance(data.get("folder"), str))
    if ready is None:
        return None, NOT_INSTALLED
    environment = folder(root) / ready["folder"]
    # The folder can come from another computer, and a school computer can lose the Python that uv downloaded.
    if not _program(environment).is_file() or not _base_python_is_there(environment):
        return None, NOT_INSTALLED
    if ready.get("packages") != _packages_id():
        return None, OLD_PACKAGES
    return _program(environment), None


def _program(environment: Path) -> Path:
    return environment / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def _base_python_is_there(environment: Path) -> bool:
    try:
        lines = (environment / "pyvenv.cfg").read_text(encoding="utf-8").splitlines()
    except (OSError, ValueError):
        return False
    home = next((line.partition("=")[2].strip() for line in lines if line.partition("=")[0].strip() == "home"), "")
    return bool(home) and Path(home).is_dir()


def _packages_id() -> str:
    """It changes with the list. read_text: git can give the file other line ends on Windows."""
    return hashlib.sha256(f"{PYTHON}\n{PACKAGES.read_text(encoding='utf-8')}".encode()).hexdigest()


# --- the installation


class PeasInstall:
    """The installation that this VCStage runs, in a thread. At most one at a time, also with a second VCStage."""

    def __init__(self):
        self.wanted = False   # the student still wants PEAS when the installation ends
        self._lock = threading.Lock()
        self._step: str | None = None   # what it does now, or None when nothing runs
        self._problem: str | None = None   # why the last one did not work
        self._since = 0.0

    def start(self, root: Path, switch: Callable[[], None]) -> None:
        """switch: called when PEAS is ready. It changes the source, or raises the Stop "chat_running": then it waits."""
        self.wanted = True
        with self._lock:
            if self._step is not None:
                return
            lock = self._take_lock(root)
            self._step, self._problem, self._since = "準備 Python", None, time.monotonic()
        threading.Thread(target=self._run, args=(root, lock, switch), daemon=True).start()

    def forget(self) -> None:
        """The student chose a source that is ready: an installation that still runs does not change it."""
        self.wanted = False
        with self._lock:
            self._problem = None

    def for_screen(self, root: Path) -> dict:
        """The part "install" of /api/status. state: ready | needed | running | failed."""
        with self._lock:
            step, problem, since = self._step, self._problem, self._since
        if step is not None:
            names = _downloads(_read_log(root))
            now = f"{step}：{'、'.join(names)}" if names else step
            return {"state": "running", "text": f"正在{now}（已經 {int(time.monotonic() - since)} 秒）"}
        if problem:   # also when PEAS is ready, but the choice could not be written
            return {"state": "failed", "text": problem}
        why = python(root)[1]
        if why is None:
            return {"state": "ready", "text": None}
        if not _started_path(root).exists():
            return {"state": "needed", "text": why}
        return {"state": "running", "text": ELSEWHERE} if _is_locked(root) else {"state": "failed", "text": STOPPED}

    def _take_lock(self, root: Path):
        from .tool_port import AlreadyOpen, take_lock   # here: it needs mcp, and the stage must open without it
        try:
            folder(root).mkdir(parents=True, exist_ok=True)
            return take_lock(folder(root) / "install.lock")
        except AlreadyOpen as error:
            raise Stop("installing", f"{ELSEWHERE}請等它裝好。") from error
        except OSError as error:
            raise Stop("not_written", f"寫不了 .vcstage/peas（{error.strerror}）。請再試一次。") from error

    def _run(self, root: Path, lock, switch: Callable[[], None]) -> None:
        problem = None
        try:
            try:
                if python(root)[0] is None:   # another VCStage can be faster
                    self._install(root)
            finally:
                lock.close()
            self._switch(switch)
        except Stop as stop:
            problem = str(stop)
        except OSError as error:
            problem = f"安裝沒有成功（{error.strerror or error}）。請再試一次。"
        except Exception:   # the screen must not wait for a thread that ended
            problem = UNKNOWN
            raise
        finally:
            with self._lock:
                self._step, self._problem = None, problem

    def _switch(self, switch: Callable[[], None]) -> None:
        while True:
            try:
                return switch()
            except Stop as stop:
                if stop.code != "chat_running":
                    raise
            self._step = "等 agent 回答完，再換成 PEAS"
            time.sleep(WAIT_SECONDS)

    def _install(self, root: Path) -> None:
        packages = _packages_id()   # of the list that uv gets
        started, new = _started_path(root), folder(root) / f"env-{secrets.token_hex(3)}"
        started.touch()
        try:
            _remove_old(root, keep=())
            _log_path(root).write_bytes(b"")
            uv, settings = _uv(), ["--no-config", "--no-progress", "--color", "never"]
            self._command(root, [*uv, "venv", *settings, "--python", PYTHON, str(new)])
            self._step = "下載和安裝套件"
            self._command(root, [
                *uv, "pip", "install", *settings, "--python", str(_program(new)), "--no-deps",
                "--only-binary", ":all:", *(word for name in OURS for word in ("--no-binary", name)),
                "--build-constraints", str(PACKAGES), "-r", str(PACKAGES)])
            self._step = "檢查 PEAS"
            self._command(root, [str(_program(new)), "-I", "-c", "import peas_agent"])
            agent_files.write_json(ready_path(root), {"folder": new.name, "packages": packages})
            _remove_old(root, keep=(new.name,))
        except BaseException:
            shutil.rmtree(new, ignore_errors=True)
            raise
        finally:
            started.unlink(missing_ok=True)

    def _command(self, root: Path, command: list[str]) -> None:
        """Raises a Stop with the reason when it does not work. Its output goes to install.log."""
        settings = {name.upper() for name in my_tools.environment(root)} & {name.upper() for name in without_other_work()}
        env = {name: value for name, value in os.environ.items()
               if name.upper() in settings and name.upper() not in OTHER_SETTINGS}
        with _log_path(root).open("ab") as log:
            before = log.tell()
            try:
                code = process_tree.run(command, seconds=SECONDS, cwd=folder(root), env=env, output=log)
            except subprocess.TimeoutExpired as error:
                raise Stop("install_failed", f"等了 {SECONDS // 60} 分鐘還沒有裝好。請確認網路，再試一次。") from error
        if code:
            said = _read_log(root, before)
            raise Stop("install_failed", next((text for words, text in PROBLEMS if re.search(words, said, re.IGNORECASE)), UNKNOWN))


def _started_path(root: Path) -> Path:
    """It exists while an installation runs, so it stays when VCStage closes in the middle."""
    return folder(root) / "started"


def _log_path(root: Path) -> Path:
    return folder(root) / "install.log"


def _read_log(root: Path, start: int = 0) -> str:
    try:
        return _log_path(root).read_bytes()[start:].decode("utf-8", "replace")
    except OSError:
        return ""


def _downloads(log: str) -> list[str]:
    """The big packages that uv downloads now: it names each one at the start and at the end."""
    ended = set(re.findall(r"^\s*Downloaded (\S+)", log, re.MULTILINE))
    return [name for name in re.findall(r"^\s*Downloading (\S+)", log, re.MULTILINE) if name not in ended]


def _uv() -> list[str]:
    if UV is not None:
        return UV
    found = os.environ.get("UV") or shutil.which("uv")   # `uv run` gives its own place in UV
    if not found:
        raise Stop("no_uv", "這台電腦找不到 uv，所以沒有安裝。請先安裝 uv，再重新執行 uv run app。")
    return [found]


def _is_locked(root: Path) -> bool:
    from .tool_port import AlreadyOpen, take_lock
    try:
        take_lock(folder(root) / "install.lock").close()
    except AlreadyOpen:
        return True
    except OSError:
        pass
    return False


def _remove_old(root: Path, keep: tuple[str, ...]) -> None:
    """Remove the environments of older installations, but not the one in ready.json. The rename fails on Windows while a
    program in the folder runs. Then the folder stays until the next installation."""
    ready = agent_files.read_json(ready_path(root), lambda data: isinstance(data.get("folder"), str))
    for old in folder(root).glob("env-*"):
        if old.name in keep or (ready and old.name == ready["folder"]):
            continue
        gone = old.with_name(f"{old.name.removesuffix('-old')}-old")
        try:
            old.rename(gone)
        except OSError:
            continue
        shutil.rmtree(gone, ignore_errors=True)
