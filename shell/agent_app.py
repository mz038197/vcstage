"""Which App an agent of this project has now (docs/design/make-agent.md, sections 6.3 and 11.6).

A member of the group can have repaired the agent already, so look at all Apps of the agent before a new one is made.
An App that has another agent never changes. The student can also move the agent into an App of their own. The chat uses
it then, but app_name in the 建立記錄 stays the name of the App that VCStage made: agent_delete.py deletes only that one.
"""

from __future__ import annotations

from . import agent_ready, space_agents
from .agent_steps import is_prepared_for, made_names
from .agent_work import Desk, Stop
from .chat_partner import same_agent
from .mitac import MitacError, NotFoundError
from .platform_errors import MAKE_APP

OLD_CHATS = "以前的對話看不到了。"
STILL_BROKEN = "它現在還不能聊天。請在清單按它的名字，再按「修好它」。"


def entry_of(desk: Desk, record: dict) -> dict | None:
    """The agent of the 建立記錄 in the 名單."""
    return next((entry for entry in (desk.agents() or {"agents": []})["agents"] if same_agent(record, entry)), None)


def known_apps(desk: Desk, record: dict) -> list[int]:
    """The Apps that the project knows for this agent. The one of the 名單 comes first: the chat uses it."""
    entry = entry_of(desk, record) or {}
    return list(dict.fromkeys(number for number in (entry.get("app_id"), record["app_id"]) if number is not None))


def find(desk: Desk, record: dict) -> tuple[dict | None, bool]:
    """The App that the agent can use, and if the agent has it already. False: it is an App that VCStage made, with no
    agent. (None, False): only a new App can help. A MitacError goes out."""
    client, space, agent_id = desk.client, record["space_id"], record["agent_id"]
    known, free = known_apps(desk, record), None
    for number in known:
        try:
            app = client.get_app(space, number, MAKE_APP)
        except NotFoundError:
            continue
        parent = app.get("parent_agent_id")
        if parent == agent_id:
            return app, True
        if parent is None and app["name"] in made_names(record):   # the number alone can be of a stranger
            free = free or app
    other = space_agents.app_of(client, space, agent_id, set(known))
    return (other, True) if other else (free, False)


def moved(record: dict, app: dict) -> dict:
    """The 建立記錄 with this App. app_name changes only when VCStage made it."""
    if app["name"] not in made_names(record) and not is_prepared_for(record, app):
        return {**record, "app_id": app["id"]}
    rest = {key: value for key, value in record.items() if key != "app_name"}
    return {**rest, "app_id": app["id"], **({"app_name": app["name"]} if app["name"] != record["platform_name"] else {})}


def with_app(desk: Desk, record: dict) -> tuple[dict, list[str], str | None]:
    """After an update: the 建立記錄 with the App that works, what the student must know, and the name of the App for the
    名單 (None: as before). It never makes an App, because the student must agree to that. A problem here does not stop
    the update: the list shows it."""
    before = known_apps(desk, record)[0]
    try:
        app, has_agent = find(desk, record)
        if app and not has_agent:
            agent_ready.attach(desk, record, app)
    except (MitacError, Stop):
        return record, [], None
    if app is None:
        return record, [STILL_BROKEN], None
    return moved(record, app), [] if app["id"] == before else [f"它修好了，可以聊天。{OLD_CHATS}"], app["name"]
