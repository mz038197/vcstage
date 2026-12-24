"""Which Apps answer a question of this computer now: the chat on the right, a 網頁提問 or a test
(docs/design/make-agent.md, section 9.1). Nobody can delete the agent of such an App."""

from __future__ import annotations

import threading
from collections import Counter
from contextlib import contextmanager


class Answering:
    def __init__(self):
        self._lock = threading.Lock()
        self._running: Counter[tuple[int, int]] = Counter()   # (Space, App): how many questions

    def start(self, space_id: int, app_id: int) -> None:
        with self._lock:
            self._running[space_id, app_id] += 1

    def end(self, space_id: int, app_id: int) -> None:
        with self._lock:
            self._running[space_id, app_id] -= 1

    @contextmanager
    def hold(self, space_id: int, app_id: int):
        self.start(space_id, app_id)
        try:
            yield
        finally:
            self.end(space_id, app_id)

    def is_busy(self, space_id: int, app_ids: set[int]) -> bool:
        with self._lock:
            return any(self._running[space_id, app_id] > 0 for app_id in app_ids)

    def is_any(self) -> bool:
        """Does somebody answer now, in any Space?"""
        with self._lock:
            return any(count > 0 for count in self._running.values())
