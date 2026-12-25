"""The model of a PEAS agent (docs/adr/0014).

The router says which models this class session has: only AUTO, or the open models in the order of the teacher. VCStage asks
it for each message, so a change of the teacher counts at once. The student chooses in the window of the agent, and the
choice is in peas_choices.py. AUTO is never a choice in the file: it means that the student leaves it to the teacher.
"""

from __future__ import annotations

from contextlib import suppress
from pathlib import Path
from typing import Callable

from . import ai, peas_choices, router_link
from .agent_work import Stop
from .ai import AiError
from .mitac import AuthError, MitacError, NetworkError
from .peas_choices import BadChoices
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
STAYS = "你之前選的模型沒有改變。"
OTHER = "現在讀不到可以用哪些模型。請過一下再試，還是不行就問老師。"


def for_message(root: Path, file: str, key: str, send=ai.send) -> tuple[str, bool]:
    """The model for the next message of this agent, and if the student chose it. A MitacError says why there is none.
    key: the linked one. send: ai.send, or the one of an ai.RouterCall."""
    try:
        chosen = choice(root, file)
    except BadChoices as bad:
        raise MitacError(str(bad)) from None
    names = open_now(root, key, send)
    if not names:
        raise MitacError(NO_MODEL)
    if chosen and chosen not in names:   # never another one without a word
        raise MitacError(NOT_OPEN)
    return chosen or (AUTO if AUTO in names else names[0]), chosen is not None


def choice(root: Path, file: str) -> str | None:
    """The model that the student chose, or None. Raises BadChoices when nobody can read it."""
    name = peas_choices.read(root, file).get("model")
    if name is not None and (not isinstance(name, str) or not name):
        raise BadChoices(file, "的 model 不是模型的名字")
    return None if name == AUTO else name


def for_window(root: Path, file: str, open_models_now: Callable[[], list[str]]) -> dict:
    """{chosen, open, note} for the window of the agent. open: [{id, name}], what the student can choose. The id of 自動 is
    None, as in the file. chosen can be a model that is not in open. note: why the student cannot choose, or None."""
    try:
        chosen = choice(root, file)
    except BadChoices as bad:
        return {"chosen": None, "open": [], "note": str(bad)}
    try:
        names = open_models_now()
    except MitacError as error:
        return {"chosen": chosen, "open": [], "note": f"{error}{STAYS if chosen else ''}"}
    return {"chosen": chosen, "open": with_names(names), "note": None if names else NO_MODEL}


def with_names(ids: list[str]) -> list[dict]:
    """The student sees a model without its provider, as on the page of the router: "openai@gpt-5" is "gpt-5"."""
    names = ["自動" if id == AUTO else id.partition("@")[2] or id for id in ids]
    return [{"id": None if id == AUTO else id, "name": f"{name}（{names[:n].count(name) + 1}）" if names.count(name) > 1 else name}
            for n, (id, name) in enumerate(zip(ids, names))]


def check(given, seen: dict) -> str | None:
    """The new choice. given: {"id"} from the window. seen: what for_window() gave it."""
    if not isinstance(given, dict) or given.keys() != {"id"} or all(one["id"] != given["id"] for one in seen["open"]):
        raise Stop("wrong_choice")
    return given["id"]


def open_with_link(root: Path) -> list[str]:
    """open_now() with the linked key."""
    linked = router_link.linked_key(root)
    if linked.key is None:
        raise AuthError(linked.problem)
    return open_now(root, linked.key)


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
