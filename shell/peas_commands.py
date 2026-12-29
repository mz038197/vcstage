"""The commands of the Coding Agent (shell/agent.py) while the agent 來源 is PEAS. agent_command.py runs them.

send has nothing to do, because a saved Agent 設定 counts at once. So it says if VCStage can use the file, or why PEAS cannot
run. status also says when the 連結 is missing.
make_agent and delete_agent (own_agents_work.py) do not work either: they are only for Agent Builder.
list and use are about the Space, so they say why they do not work. delete only opens the window, as with Agent Builder.
"""

from __future__ import annotations

from typing import Callable

from .agent_command import ROW_FIELDS, WHY, WindowRequests, about_request, checked_file, failed, must_choose, request_says
from .agent_work import Stop, no_such_file
from .peas_agents import NO_SEND, ONLY_AGENT_BUILDER, PeasAgents, shown

USE_THE_NAME = "網頁直接寫 agents/ 裡 Agent 設定的名字，就可以找到它。"


class PeasCommands:
    """closed: why no PEAS agent can answer on this computer, or None. link_problem: why the linked key does not work, or None.
    url: the address of VCStage for the student."""

    def __init__(self, agents: PeasAgents, closed: Callable[[], str | None], link_problem: Callable[[], str | None], url: str):
        self._agents, self._closed, self._link_problem, self._url = agents, closed, link_problem, url

    def commands(self, requests: WindowRequests) -> dict[str, Callable[[dict], dict]]:
        def status(given: dict) -> dict:
            return self._status(given, requests)

        def delete(given: dict) -> dict:
            return self._delete(given, requests)
        return {"status": status, "list": only_agent_builder, "use": only_agent_builder, "send": self._send, "delete": delete,
                "make_agent": no_own_agents, "delete_agent": no_own_agents}

    def _status(self, given: dict, requests: WindowRequests) -> dict:
        file = checked_file(given["file"]) if given.get("file") is not None else None
        rows = [shown(row) for row in self._agents.rows() if file in (None, row.file)]
        if file and not rows:
            raise no_such_file(file)
        last = requests.now()
        message = "".join([f"這個專案有 {len(rows)} 個 agent。" if file is None else f"這是「{rows[0]['name']}」的狀態。",
                           "agent 來源是 PEAS，不用登入，也不用送出。", self._closed() or "", self._link_problem() or "", *request_says(last)])
        return {"ok": True, "result": "status", "message": message, "source": "peas", "logged_in": None,
                "agents": [{**{key: row[key] for key in ROW_FIELDS}, "made_here": True} for row in rows],
                "other_pages": None, "details": None, "request": about_request(last)}

    def _send(self, given: dict) -> dict:
        file = checked_file(given.get("file"))
        self._check_open()
        row = next((row for row in self._agents.rows() if row.file == file), None)
        if row is None:
            raise no_such_file(file)
        if row.settings is None:
            raise Stop("file_broken", row.text)
        return {"ok": True, "result": "unchanged", "file": file, "name": row.name, "agent_id": None,
                "message": f"「{row.name}」可以用了。{NO_SEND}", "details": None}

    def _delete(self, given: dict, requests: WindowRequests) -> dict:
        window = {"do": "delete", "file": checked_file(given.get("file"))}
        requests.next_command(window)
        plan = self._agents.plan(**window)   # it says why VCStage could not delete it
        if not plan["ok"]:
            return failed(plan)
        requests.ask(window)
        return must_choose(window, WHY["delete"], self._url)

    def _check_open(self) -> None:
        why = self._closed()
        if why:
            raise Stop("source_closed", why)


def no_own_agents(_given: dict) -> dict:
    raise Stop("only_agent_builder", "agent 來源現在是 PEAS，所以不能建立或刪除 agent。使用者可以在「連線設定」把來源換成 Agent Builder。")


def only_agent_builder(_given: dict) -> dict:
    raise Stop("only_agent_builder", ONLY_AGENT_BUILDER + USE_THE_NAME)
