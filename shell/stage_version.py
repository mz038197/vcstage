"""舞台的版本號：每次公布新的版本號，網頁就重新載入舞台。

網頁提問時先不公布，所以提問不會中斷，而且網頁有時間把回答存進 app.db
（docs/adr/0008、docs/design/page-question.md 第 6 節）。
"""

from __future__ import annotations

import threading
import time
from typing import Callable

AFTER_ANSWER = 3.0    # 秒：回答送出後，等網頁存資料
AFTER_SAVE = 1.0      # 秒：等待時，網頁每做完一次資料庫修改，就從那時起再等
LONGEST_WAIT = 15.0   # 秒：從回答送出開始算，最多等這麼久


class StageVersion:
    """版本號的每個出口都要用 published()，不然會提早載入，或漏掉一次載入。"""

    def __init__(self, clock: Callable[[], float] = time.monotonic):
        self._clock, self._lock = clock, threading.Lock()
        self._newest = self._published = 0
        self._questions = 0                 # 還沒送出回答的提問。前一個還在送出時，下一個可能已經開始
        self._wait_until = self._wait_end = 0.0   # 等到什麼時候，和最晚可以延到什麼時候

    def files_changed(self) -> None:
        with self._lock:
            self._newest += 1

    def published(self) -> int:
        with self._lock:
            if not self._holds():
                self._published = self._newest
            return self._published

    def holds(self) -> bool:
        """現在要先等，不能重新載入。換外觀時，有些網頁也要重新載入（static/js/look-live.js），所以它先問這裡。"""
        with self._lock:
            return self._holds()

    def _holds(self) -> bool:
        return bool(self._questions) or self._clock() < self._wait_until

    def page_saved(self) -> None:
        """網頁做完一次資料庫修改。只延長還沒結束的等待。"""
        with self._lock:
            now = self._clock()
            if now < self._wait_until:
                self._wait_until = min(max(self._wait_until, now + AFTER_SAVE), self._wait_end)

    def question_started(self) -> None:
        with self._lock:
            self._questions += 1

    def answer_sent(self) -> None:
        with self._lock:
            self._questions -= 1
            now = self._clock()
            self._wait_until, self._wait_end = now + AFTER_ANSWER, now + LONGEST_WAIT


class QuestionHold:
    """一個提問要求，從開始提問到回答送出。沒有 start() 的要求（例如 busy）不影響版本號。"""

    def __init__(self, stage: StageVersion):
        self._stage, self._started = stage, False

    def start(self) -> None:
        self._started = True
        self._stage.question_started()

    def answer_sent(self) -> None:
        """要求結束時一定要呼叫，失敗或網頁離開時也一樣。"""
        if self._started:
            self._stage.answer_sent()
