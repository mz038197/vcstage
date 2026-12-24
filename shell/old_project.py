"""An old project: the Space and the App of its agent are in .env, and it has no agent 名單 yet
(docs/design/make-agent.md, section 11.1).

Its chat and its pages work with .env alone. The first 名單 has the old agent, and it is also the default. So the pages
without a name ask the same agent as before. This module only reads the platform, and it knows nothing about .env.
"""

from __future__ import annotations

from . import space_agents
from .agent_files import LIMITS
from .mitac import ForbiddenError, NotFoundError


def empty_list(space_id: int) -> dict:
    return {"space_id": space_id, "default": "", "agents": []}


def first_list(client, space_id: int, app_id: int) -> dict | None:
    """The 名單 with the old agent, or None when this account cannot use it any more, or it is gone.

    Another MitacError goes out: then nobody knows it, and nothing may change."""
    try:
        app = next((app for app in client.list_apps(space_id) if app["id"] == app_id), None) \
            or client.get_app(space_id, app_id)   # the list is maybe not complete
    except (ForbiddenError, NotFoundError):
        return None
    try:
        agent = client.parent_agent(space_id, app_id)
    except (ForbiddenError, NotFoundError):   # the App is there, so the chat goes on as before
        agent = None
    name, purpose = space_agents.names_of(agent or app)
    name = space_agents.one_line(name, LIMITS["name"])   # a page can write it
    entry = {"name": name, "purpose": purpose, "app_id": app_id, "app_name": app["name"]}
    if agent:
        entry |= {"agent_id": agent["id"], "agent_name": agent["name"]}
    return {"space_id": space_id, "default": name, "agents": [entry]}
