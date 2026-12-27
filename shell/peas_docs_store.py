"""The text of the PDF and Word files of the 參考資料 (docs/adr/0020). Another process reads a file (shell/peas_docs_files.py), so that a
broken or slow one does not stop VCStage. It reads the same content only one time: the answer stays in .vcstage/peas-docs/.

The name of a stored answer comes from the content of the file. So a changed file is another one, and an answer is never old.
This file must not import mcp: a message goes on when the tool port cannot start.
"""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
import tempfile
import threading
from contextlib import suppress
from pathlib import Path

from . import my_tools, process_tree
from .agent_list import with_file

SECONDS = 60   # for one file
VERSION = 1    # another one when peas_docs_files.py or pypdf gives another text for the same file. Then all files are read again

_guard = threading.Lock()
_locks: dict[Path, threading.Lock] = {}   # one for each answer: two messages at the same time read a file one time
# What counts only until a restart: the files without an answer (NoAnswer.slow), and the reasons that are not about the file
_silent: dict[Path, bool] = {}
_for_now: dict[Path, dict] = {}


class NoAnswer(Exception):
    """The process did not say anything about the file. slow: it took too long, and it is stopped now."""

    def __init__(self, slow: bool):
        super().__init__(slow)
        self.slow = slow


class Store:
    """For one look at the files of a project. reasons: the ones that stay true as long as the content is the same."""

    def __init__(self, root: Path, reasons: frozenset[str]):
        self._root, self._reasons = root, reasons
        self._folder = root / ".vcstage" / "peas-docs"
        self._used: set[str] = set()

    def read(self, kind: str, content: bytes) -> dict:
        """{"pages": [the text of each page]} or {"reason": why nobody can use the file}. Or NoAnswer."""
        path = self._folder / f"{VERSION}-{hashlib.sha256(content).hexdigest()}{kind}.json"
        self._used.add(path.name)
        with _guard:
            lock = _locks.setdefault(path, threading.Lock())
        with lock:
            answer = _for_now.get(path) or self._stored(path)
            if answer is None:
                if path in _silent:
                    raise NoAnswer(_silent[path])
                answer = self._ask(path, kind, content)
                if self._can_stay(answer):
                    self._save(path, answer)
                else:
                    _for_now[path] = answer
            return answer

    def forget_the_others(self) -> None:
        """Delete the answers that this look did not need: their files are not there any more. When another look needs one of them
        at this moment, it only reads the file again."""
        with suppress(OSError):   # there is no folder yet
            for name in os.listdir(self._folder):
                if name not in self._used:
                    with suppress(OSError):   # somebody reads it. The next look deletes it
                        os.unlink(self._folder / name)

    def _stored(self, path: Path) -> dict | None:
        try:
            answer = json.loads(with_file(path.read_bytes))
        except (OSError, ValueError, RecursionError):   # nobody read the file yet, or the answer is damaged
            return None
        return answer if self._can_stay(answer) else None

    def _can_stay(self, answer) -> bool:
        if not isinstance(answer, dict):
            return False
        pages = answer.get("pages")
        return (isinstance(pages, list) and all(isinstance(page, str) for page in pages)) or answer.get("reason") in self._reasons

    def _save(self, path: Path, answer: dict) -> None:
        """It is complete or not there, also when two VCStage write it. When it does not work, the next look reads the file again."""
        with suppress(OSError):
            self._folder.mkdir(parents=True, exist_ok=True)
            number, part = tempfile.mkstemp(".tmp", dir=self._folder)
            try:
                with open(number, "w", encoding="utf-8") as file:
                    json.dump(answer, file)
                with_file(lambda: os.replace(part, path))
            finally:
                Path(part).unlink(missing_ok=True)

    def _ask(self, path: Path, kind: str, content: bytes) -> dict:
        with tempfile.TemporaryDirectory(prefix="peas-docs-", ignore_cleanup_errors=True) as name:
            folder = Path(name)
            try:
                (folder / "file").write_bytes(content)
                process_tree.run([sys.executable, "-X", "utf8", "-m", "shell.peas_docs_files", name, kind],
                                 seconds=SECONDS, cwd=Path(__file__).resolve().parent.parent, env=my_tools.environment(self._root))
            except subprocess.TimeoutExpired:
                _silent[path] = True
                raise NoAnswer(slow=True) from None
            except OSError:   # this computer cannot start a process now. That says nothing about the file
                raise NoAnswer(slow=False) from None
            try:
                return json.loads((folder / "result.json").read_text(encoding="utf-8"))
            except (OSError, ValueError):   # it stopped in the middle
                _silent[path] = False
                raise NoAnswer(slow=False) from None
