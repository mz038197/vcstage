"""The model of a PEAS agent (docs/adr/0014).

The router says which models this class session has: only AUTO, or the open models in the order of the teacher. VCStage asks
it for each message, so a change of the teacher counts at once. The student chooses in the window of the agent, and the
choice is in peas_choices.py. AUTO is never a choice in the file: it means that the student leaves it to the teacher.
"""

from __future__ import annotations

from contextlib import suppress
from pathlib import Path

from . import ai, peas_choices, router_link
from .agent_work import Stop
from .ai import AiError
from .mitac import AuthError, MitacError, NetworkError
from .router_models import AUTO, open_models

LIST_SECONDS = 15   # how long the list can take
NO_MODEL = "這堂課沒有開放 agent 可以用的模型。請告訴老師。"
NOT_OPEN = "你替這個 agent 選的模型，這堂課沒有開放。請打開「連線設定」，在第 2 步按這個 agent 的名字，再選一次模型。"
NO_LIST = {   # the code of an AiError: why there is no list
    "class_not_started": "課堂還沒開始，所以還不知道可以用哪些模型。請等上課後再試。",
    "too_many": "現在很多人在用，所以讀不到可以用哪些模型。請過一下再試。",
    "network": "連不到 router，所以不知道可以用哪些模型。請檢查網路，再試一次。",
    "time_limit": "等太久了，router 還沒有說可以用哪些模型。請過一下再試。",
}
OTHER = "現在讀不到可以用哪些模型。請過一下再試，還是不行就問老師。"


def for_message(root: Path, file: str, key: str, send=ai.send) -> tuple[str, bool]:
    """The model for the next message of this agent, and if the student chose it. A MitacError says why there is none.
    key: the linked one. send: ai.send, or the one of an ai.RouterCall."""
    try:
        chosen = choice(root, file)
    except Stop as stop:
        raise MitacError(str(stop)) from None
    names = open_now(root, key, send)
    if not names:
        raise MitacError(NO_MODEL)
    if chosen and chosen not in names:   # never another one without a word
        raise MitacError(NOT_OPEN)
    return chosen or (AUTO if AUTO in names else names[0]), chosen is not None


def choice(root: Path, file: str) -> str | None:
    """The model that the student chose, or None. Raises a Stop when nobody can read it."""
    name = peas_choices.read(root, file).get("model")
    if name is not None and (not isinstance(name, str) or not name):
        raise peas_choices.broken(file)
    return None if name == AUTO else name


def open_now(root: Path, key: str, send=ai.send) -> list[str]:
    """The models of this class session, in the order of the teacher. A MitacError says why nobody can read them."""
    try:
        return open_models(lambda path: send("GET", key, path, timeout=LIST_SECONDS), "/models")
    except AiError as error:
        if error.code == "key_rejected":
            raise AuthError(key_refused(root, key), 401) from None
        raise (NetworkError if error.code == "network" else MitacError)(NO_LIST.get(error.code, OTHER)) from None


def key_refused(root: Path, key: str) -> str:
    """The router answered 401 to this key. The text for the student."""
    with suppress(OSError):   # nobody can write the file: the next message finds it out again
        router_link.key_refused(root, key)
    return router_link.linked_key(root).problem or "剛剛換了課堂金鑰。請再送一次訊息。"   # None: there is a new key now
