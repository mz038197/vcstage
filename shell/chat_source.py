"""What the chat on the right needs from the place where the agents run (the agent 來源).

The entries in server.py use only these methods, so the screen of the chat is the same for each source.
AgentBuilderChat in server.py is the one for Agent Builder, and PeasChat in peas_chat.py the one for PEAS.
"""

from __future__ import annotations

from typing import Protocol, Sequence

from fastapi import HTTPException

from .chat_images import Image

Ids = tuple[int | str, int | str]   # which agent: the Space and the App on Agent Builder. The screen gets the second one as app_id


class ApiError(HTTPException):
    """An error with a code for the program, and the 詳細內容 of the platform (docs/design/make-agent.md, section 8).

    The details are only for the right side. An entry that the stage can use must not raise it."""

    def __init__(self, status: int, message: str, code: str | None = None, details: dict | None = None,
                 more: dict | None = None):
        """more: other fields of the answer."""
        super().__init__(status, message)
        self.code, self.details, self.more = code, details, more


NO_AGENT = "還沒有 agent。請打開「連線設定」完成第 2 步。"


def no_agent() -> ApiError:
    return ApiError(400, NO_AGENT, "no_agent")


class ChatClient(Protocol):
    """It keeps the Sessions and gives the replies. Each call can raise a MitacError.

    list_sessions gives mitac.session_list(), session_history gives mitac.chat_history(), and run_sse gives a
    mitac.ReplyStream with the items of mitac.reply_items. The first two arguments are the Ids.
    images: the 圖片 of this message. server.py gives it only when there are some.
    refused_images.py uses more of the client of Agent Builder: rewind of run_sse, session_events and what is there for the
    images of a refused message."""

    def list_sessions(self, space_id, app_id) -> list[dict]: ...
    def session_history(self, space_id, app_id, session_id: str) -> list[dict]: ...
    def create_session(self, space_id, app_id, name: str, session_id: str | None = None) -> str: ...
    def delete_images(self, space_id, app_id, session_id: str) -> bool:
        """Before delete_session: False when a 圖片 of this Session can stay behind. It raises no MitacError."""
    def delete_session(self, space_id, app_id, session_id: str) -> None: ...
    def run_sse(self, space_id, app_id, session_id: str, text: str, after_stop: bool = False,
                images: Sequence[Image] = ()): ...


class ChatSource(Protocol):
    """Each method can raise an HTTPException. Its text is for the student.

    IMAGES_REFUSED: the text after the model refused a message with 圖片, and what the student can do here.
    KEEPS_REFUSED: a refused message stays in the Session, so the next one must take it out (refused_images.py)."""

    IMAGES_REFUSED: str
    KEEPS_REFUSED: bool

    def client(self) -> ChatClient:
        """A 401 when the student must log in first."""

    def ids(self) -> Ids:
        """The agent that the chat talks to now. Each call reads the files again."""

    def status(self) -> dict:
        """The part of /api/status about the agent of the chat, from the files only."""

    def connection(self) -> str:
        """The 連線狀態 of /api/connection. It can ask the source."""

    def people(self) -> dict:
        """/api/chat/partner: the 聊天對象, and each agent that can take its place."""

    def problem(self, status: int, details: dict | None = None) -> ApiError:
        """Why the agent of the chat does not work, after a 403 or a 404 for it."""

    def login_ended(self) -> None:
        """The source does not accept the login of its client any more (AuthError)."""
