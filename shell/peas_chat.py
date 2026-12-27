"""The chat with a PEAS agent (docs/adr/0014): chat_source.ChatSource for the agent 來源 PEAS.

Each Agent 設定 of the project is an agent here, and the name of its file says which one: Ids are ("peas", "<file>").
The choice of the 聊天對象 is in .vcstage/peas-chat.json, so the one of Agent Builder (.vcstage/chat.json) stays.
The client keeps the Sessions and gives the replies.
"""

from __future__ import annotations

import threading
from pathlib import Path
from typing import Protocol

from . import agent_files, router_link
from .chat_partner import GONE, OK
from .chat_source import ApiError, ChatClient, Ids, no_agent

PLACE = "peas"   # the first one of the Ids: there is no Space
CLOSED = "這個版本的 VCStage 還不能用 PEAS。請在「連線設定」第 1 步選 Agent Builder。"
LOCK = threading.Lock()   # the first decision must not write over a choice of the student


class PeasClient(ChatClient, Protocol):
    def delete_chats(self, place, file) -> None:
        """刪除 of the agent: all its Sessions. It raises a MitacError or an OSError when it cannot, and then all are there."""


def chat_path(root: Path) -> Path:
    return root / ".vcstage" / "peas-chat.json"


class PeasChat:
    IMAGES_REFUSED = "agent 沒有回答。這個模型可能看不懂圖片。請換一個模型，或問老師。"
    KEEPS_REFUSED = False   # a message that failed is not in the chat file

    def __init__(self, root: Path, client: PeasClient | None, practice: dict | None = None,
                 closed: str = CLOSED, needs_link: bool = False):
        """client: None when PEAS cannot run here, and closed says why. practice: {file, name}, the agent of a project that
        has none, or None. needs_link: the agents need the key of 連結 (router_link.py)."""
        self._root, self._client, self._practice, self._closed = root, client, practice, closed
        self._needs_link = needs_link

    # --- the agents

    def agents(self) -> list[dict]:
        """{name, agent_id, app_id, why}. app_id: the file. why: why nobody can chat with it, or None."""
        found = [{"name": one.settings.name if one.settings else one.file, "agent_id": None, "app_id": one.file,
                  "why": one.problem and f"{one.file}.md：{one.problem}"}
                 for one in agent_files.read_all(self._root).values()]
        if not found and self._practice:
            return [{"name": self._practice["name"], "agent_id": None, "app_id": self._practice["file"], "why": None}]
        return found

    def partner(self, agents: list[dict]) -> dict | None:
        """The 聊天對象: one of the agents with its state, or None when the project has none.
        Nobody chose yet: the first one that works, and it stays, also when the project gets others."""
        with LOCK:
            chosen = agent_files.read_json(chat_path(self._root), chat_is_good)
            if chosen and not self._is_practice(agents):
                now = next((one for one in agents if one["app_id"] == chosen["file"]), None)
                return {**now, "state": OK} if now else {
                    "name": chosen["name"], "agent_id": None, "app_id": chosen["file"], "why": None, "state": GONE}
            first = next((one for one in agents if not one["why"]), agents[0] if agents else None)
            if first and not first["why"]:
                try:
                    self._write(first)
                except OSError:
                    pass   # the chat works. The next call decides again
            return first and {**first, "state": OK}

    def choose(self, file: int | str | None, name: str | None) -> dict:
        """The student chose this agent for the chat."""
        chosen = next((one for one in self.agents() if one["app_id"] == file), None)
        if chosen is None:
            raise ApiError(404, "這個專案沒有這個 agent 了。請再選一次。", "no_such_agent")
        if chosen["why"]:
            raise ApiError(409, f"「{chosen['name']}」現在不能聊天。{chosen['why']}", "not_prepared")
        try:
            with LOCK:
                self._write(chosen)
        except OSError as e:
            raise ApiError(500, f"寫不了 .vcstage/peas-chat.json（{e.strerror}）。請關掉正在使用它的程式，再試一次。", "not_written")
        return {**chosen, "state": OK}

    def _is_practice(self, agents: list[dict]) -> bool:
        return bool(self._practice) and [one["app_id"] for one in agents] == [self._practice["file"]]

    def _write(self, chosen: dict) -> None:
        if not self._is_practice([chosen]):   # it goes away when the project gets an agent
            agent_files.write_json(chat_path(self._root), {"file": chosen["app_id"], "name": chosen["name"]})

    # --- chat_source.ChatSource

    def client(self) -> PeasClient:
        if self._client is None:
            raise ApiError(400, self._closed, "source_closed")
        return self._client

    def ids(self) -> Ids:
        self.client()
        partner = self.partner(self.agents())
        if partner is None:
            raise no_agent()
        if partner["state"] == GONE:
            raise self._gone(400, partner["name"])
        if partner["why"]:
            raise ApiError(400, f"「{partner['name']}」現在不能聊天。{partner['why']}")
        return PLACE, partner["app_id"]

    def status(self) -> dict:
        """The fields of Agent Builder are empty: PEAS has no login and no Space.
        link: ok | none | expired, as the file of the key says, or None when no key is necessary."""
        empty = {"logged_in": False, "base_url": "", "email": "", "space_id": "", "app_id": "", "agent": "",
                 "partner": None, "no_agent": False, "list_error": None,
                 "link": router_link.linked_key(self._root).state if self._needs_link else None}
        if self._client is None:
            return {**empty, "list_error": self._closed}
        partner = self.partner(self.agents())
        if partner is None:
            return {**empty, "no_agent": True}
        works = partner["state"] == OK and not partner["why"]
        return {**empty, "agent": partner["name"], "partner": partner["state"], "app_id": partner["app_id"] if works else ""}

    def connection(self) -> str:
        """The program of PEAS does not start for this question, and no model works."""
        status = self.status()
        if status["app_id"]:
            link = router_link.check(self._root) if self._needs_link else router_link.OK
            return {router_link.OK: "ok", router_link.UNKNOWN: "unknown"}.get(link, "unlinked")
        return "no_agent" if status["no_agent"] else "app_missing" if status["partner"] == GONE else "setup"

    def people(self) -> dict:
        agents = self.agents()
        return {"partner": self.partner(agents), "agents": agents}

    def problem(self, status: int, details: dict | None = None) -> ApiError:
        partner = self.partner(self.agents())
        return self._gone(status, partner["name"], details) if partner else no_agent()

    def login_ended(self) -> None:
        """The login of Agent Builder is not a part of PEAS, so it stays."""

    @staticmethod
    def _gone(status: int, name: str, details: dict | None = None) -> ApiError:
        return ApiError(status, f"「{name}」不在了。請換一個人聊，或打開「連線設定」。", "partner_gone", details)


def chat_is_good(data: dict) -> bool:
    return isinstance(data.get("file"), str) and isinstance(data.get("name"), str)
