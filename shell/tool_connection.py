"""工具連線: what VCStage last saw of the path from VansPod to 我的工具, and 測試連線 (docs/adr/0009).

The rules are in docs/design/my-tools-page.md, section 6. The entries are in my_tools_page.py. server.py has the
login, so it gives the function that asks the 聊天對象. With the agent 來源 PEAS, VansPod takes no part, and the page shows
only a tool port that did not start (docs/adr/0014). This file must not import mcp: the page opens also when
the tool port cannot start.
"""

from __future__ import annotations

from typing import Awaitable, Callable, Protocol

from .page_question import PageQuestionError, WaitingPage
from .peas_tools import MY_TOOLS, no_server

TEST_SECONDS = 60.0   # a test is one short reply, so it does not wait as long as a 網頁提問
LIST_TOOL = "list_my_tools"
QUESTION = f"這是連線測試。請執行一次 {LIST_TOOL} 工具，不要執行其他工具。看到清單以後，只回答「好」。"

CHECKS = [   # after the first one, which has the name of the agent
    "VansPod 有沒有打開，並允許 Agent 使用這台電腦。",
    "VansPod 選的是不是這個資料夾。",
    "VansPod 是不是 0.5.17 以上。太舊時，請先更新。",
    "「連線設定」第 3 步的 vans-mcp 是不是綠燈，連結時登入的帳號是不是和 VansPod 一樣。",
    "都對，但是還沒接通時，請問老師。",
]


class Port(Protocol):
    """The part of tool_port.ToolPort that counts here."""
    reached: bool


# (question, the page that waits, on_start, on_item): ask the 聊天對象 once. Raises PageQuestionError.
AskAgent = Callable[[str, WaitingPage, Callable[[], None], Callable[[dict], None]], Awaitable[None]]


class ToolConnection:
    """port: the running tool port, or None with the reason in problem.
    cannot_test: why the student cannot test now, or None. partner: the name of the 聊天對象, or None.
    uses_vanspod: False with the agent 來源 PEAS. The student can change it while the page is open."""

    def __init__(self, port: Port | None, problem: str, cannot_test: Callable[[], str | None], ask: AskAgent,
                 partner: Callable[[], str | None], uses_vanspod: Callable[[], bool] = lambda: True):
        self._port, self._problem, self._cannot_test, self._ask = port, problem, cannot_test, ask
        self._partner, self._uses_vanspod = partner, uses_vanspod
        self._reached_before = False   # only during a test: port.reached from before it
        self._failed = False           # the last finished test did not pass
        self._asked: str | None = None   # who got that test

    def state(self) -> dict:
        """state: off (with message) | unused (nothing to show) | waiting | connected. checks: what to look at after a failed test.
        partner: who the test asks, or None when nobody can say it."""
        uses_vanspod = self._uses_vanspod()
        if self._port is None:
            message = self._problem if uses_vanspod else no_server(MY_TOOLS, self._problem)
            return {"ok": True, "state": "off", "message": message, "checks": [], "cannot_test": message, "partner": None}
        if not uses_vanspod:
            return {"ok": True, "state": "unused", "checks": [], "cannot_test": self._cannot_test(), "partner": None}
        connected = self._port.reached or self._reached_before
        return {"ok": True, "state": "connected" if connected else "waiting",
                "checks": checks(self._asked) if self._failed and not connected else [], "cannot_test": self._cannot_test(),
                "partner": self._partner()}

    async def test(self, has_left: Callable[[], Awaitable[bool]]) -> dict:
        """測試連線. The answer is the new state(), or a problem that says nothing about the tools."""
        reason = self.state()["cannot_test"]
        if reason:
            return {"ok": False, "error": "cannot_test", "message": reason}
        started = tool_seen = False

        def start() -> None:   # not for a second test: it gets busy, and the first one goes on
            nonlocal started
            started = True
            self._reached_before, self._port.reached = self._port.reached, False

        def look(item: dict) -> None:
            nonlocal tool_seen
            tool_seen = tool_seen or item.get("tool") == LIST_TOOL

        try:
            asked = self._partner()
            await self._ask_agent(WaitingPage(has_left, TEST_SECONDS), start, look)
            self._asked = asked
            self._failed = not (tool_seen and self._port.reached)
            self._port.reached, self._reached_before = not self._failed, False
        except PageQuestionError as error:
            return {"ok": False, "error": error.code, "message": explain(error)}
        finally:
            if started:   # no result, also when the student left the page: keep what VCStage saw before the test
                self._port.reached, self._reached_before = self._port.reached or self._reached_before, False
        return self.state()

    async def _ask_agent(self, page: WaitingPage, start: Callable[[], None], look: Callable[[dict], None]) -> None:
        try:
            await self._ask(QUESTION, page, start, look)
        except PageQuestionError as error:
            if error.code != "empty_answer":   # the agent can use the tool and say nothing
                raise


def checks(name: str | None) -> list[str]:
    """What to look at after a test that did not pass. name: who got the test, or None when nobody knows a name."""
    return [f"{f'「{name}」' if name else '現在的 agent '}有沒有接「我的工具」。", *CHECKS]


def explain(error: PageQuestionError) -> str:
    """The reason for the student. The texts of a 網頁提問 speak about the stage and about work that is half done."""
    if error.code == "time_limit":
        return f"agent 超過 {TEST_SECONDS:.0f} 秒沒有回答完，所以不知道有沒有接通。請過一下再測一次。"
    if error.code == "busy":
        return "舞台的網頁正在問 agent，或另一個測試還沒做完。請等一下再測。"
    if error.code == "needs_confirmation":
        return "agent 要先得到確認才能繼續，所以測不了。請問老師。"
    if error.code in ("network", "agent_error"):
        return str(error.__cause__)
    return error.message
