"""The steps on the platform that make one agent or one App, and never a second one (docs/design/make-agent.md, 6.2).

agent_make.py makes an agent and its App with them, and agent_ready.py only an App. The half-done work has the name
on the platform, so a step after an interruption first looks for what an earlier one made.
"""

from __future__ import annotations

import re
import secrets
import string
from typing import Callable

from . import agent_files
from .agent_files import Place, same_text
from .agent_work import Stop, cannot_match
from .mitac import AuthError, BadAnswerError, MitacClient, MitacError, NetworkError, NotFoundError
from .platform_errors import ATTACH, MAKE_APP

LOOK_AGAIN_SECONDS = 5.0   # after a call with no answer, the platform can need a moment to finish it
NAME_TRIES = 4             # the first name on the platform, and at most 3 other ones
NO_ANSWER = (NetworkError, BadAnswerError)   # nobody knows if the platform did it


RANDOM_END = re.compile(r"_(?=[a-z]*[0-9])[a-z0-9]{8}\Z")   # of platform_name()
NAME_FRONT = 40   # characters of the name of the agent in the name of its App


def platform_name(front: str) -> str:
    """The end always has a digit, so it never looks like a word that a person wrote."""
    while True:
        name = f"{front}_" + "".join(secrets.choice(string.ascii_lowercase + string.digits) for _ in range(8))
        if RANDOM_END.search(name):
            return name


def made_names(record: dict) -> set[str]:
    """The names of the Apps that VCStage made for the agent of a 建立記錄 or of half-done work. Another App is not
    certain, and nobody deletes it or gives it another agent. An older VCStage could write the name of an App of the
    student into app_name, so that name must also look like one of VCStage."""
    first, name = record["platform_name"], record.get("app_name") or ""
    front = RANDOM_END.sub("", first) + "_"   # the name of the file. 重新建立 can keep the App of the agent before
    return {first, name} if name.startswith(front[:NAME_FRONT]) and RANDOM_END.search(name) else {first}


def prepared_text(name: str) -> str:
    """The description of an App that VCStage made for an agent that was there already."""
    return f"VCStage 為 {name} 準備的"


def is_prepared_for(record: dict, app: dict) -> bool:
    """Did 準備好 or 修好它 make this App for the agent of the 建立記錄? Also the one of a member."""
    return app["name"].startswith(record["platform_name"][:NAME_FRONT] + "_") and bool(RANDOM_END.search(app["name"])) \
        and same_text(app.get("description") or "", prepared_text(record["platform_name"]))


def is_refusal(error: MitacError) -> bool:
    """The platform answered that it did not do it."""
    return error.status is not None and 400 <= error.status < 500


class Steps:
    """The half-done work, and the calls that change it. A MitacError or a Stop ends the work, and the work stays.

    work: app_name, app_id, agent_id and app_asked are of these steps."""

    def __init__(self, place: Place, client: MitacClient, work: dict, sleep: Callable[[float], None], description: str):
        self._place, self._client, self._work, self._sleep = place, client, work, sleep
        self._space: int = work["space_id"]
        self._description = description   # of the App

    def _new_name(self) -> str:
        """Another name on the platform, because the first one is taken."""
        return platform_name(self._work["file"])

    def _save(self, **changes) -> None:
        self._work.update(changes)
        agent_files.put_work(self._place, self._work)

    def _make_app(self) -> None:
        if self._work.get("app_id") is not None:
            try:
                self._client.get_app(self._space, self._work["app_id"], MAKE_APP)
                return
            except NotFoundError:
                self._save(app_id=None)
        if not self._work.get("app_name"):
            self._save(app_name=self._work["platform_name"])
        self._make_once("app", "app_name", lambda: self._client.create_app(
            self._space, self._work["app_name"], self._description), self._find_app)

    def _find_app(self) -> int | None:
        name = self._work["app_name"]
        found = [item for item in self._client.list_apps(self._space, name=name, step=MAKE_APP) if item["name"] == name]
        if not found:
            return None
        if len(found) == 1:
            app = self._client.get_app(self._space, found[0]["id"], MAKE_APP)
            if app.get("parent_agent_id") in (None, self._work["agent_id"]) \
                    and same_text(app.get("description") or "", self._description):
                return app["id"]
        raise cannot_match(name)

    def _make_once(self, kind: str, name_key: str, post: Callable[[], int], find: Callable[[], int | None]) -> None:
        """POST, but first look for the result of an older POST that maybe worked. So there is never a second one."""
        asked = f"{kind}_asked"
        asked_before = bool(self._work.get(asked))
        number = find() if asked_before else None
        tries = 0
        while number is None:
            tries += 1
            self._save(**{asked: True})
            try:
                number = post()
            except NO_ANSWER as error:
                number = self._look_twice(find, error)
            except MitacError as error:
                if error.status == 409:
                    try:
                        number = find()
                    except Stop:
                        if asked_before:
                            raise
                    if number is None:
                        if asked_before or tries == NAME_TRIES:   # another name could make a second one
                            raise cannot_match(self._work[name_key])
                        self._save(**{name_key: self._new_name()})
                    continue
                if is_refusal(error):   # surely not made
                    self._save(**{asked: asked_before})
                raise
        self._save(**{f"{kind}_id": number})

    def _look_twice(self, find: Callable[[], int | bool | None], error: MitacError):
        """What find() gives after a call with no answer. Stop when nobody can tell if the platform did it."""
        try:
            found = find()
            if not found:
                self._sleep(LOOK_AGAIN_SECONDS)
                found = find()
        except AuthError:
            raise
        except MitacError as second:
            raise Stop("not_sure", details=second.details)
        if not found:
            raise Stop("not_sure", details=error.details)
        return found

    def _is_attached(self) -> bool:
        parent = self._client.get_app(self._space, self._work["app_id"], ATTACH).get("parent_agent_id")
        if parent not in (None, self._work["agent_id"]):
            raise cannot_match(self._work["app_name"])
        return parent is not None
