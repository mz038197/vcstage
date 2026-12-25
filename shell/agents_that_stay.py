"""The question before the change to PEAS (docs/adr/0014): which agents of the project cannot work there, and the pages
that use them. An agent needs an Agent 設定 that VCStage can use: its own, or one with its name. A page asks by the name, and
PEAS does not know the numbers of the platform. The change deletes nothing, so the agents come back with Agent Builder.
This reads only files, and it needs no login.
"""

from __future__ import annotations

from . import agent_files, peas_agents, project_agents_list
from .agent_files import Place
from .agent_work import Stop
from .chat_partner import same_agent
from .page_agents import Found
from .project_agents_list import row_of

QUESTION = "換到 PEAS 以後，下面的 agent 不能用，因為專案裡沒有它們的 Agent 設定。換回 Agent Builder 就會恢復。"
LIST_BROKEN = "看不懂 agents.json，所以不知道哪些 agent 在 PEAS 不能用。換回 Agent Builder 時，什麼都不會少。"
OLD_AGENT = "這個專案原來的 agent"
NOT_CHOSEN = {"not_connected"}   # only a page has the name: no source has this agent


def ask_first(place: Place, agents: dict | None, found: Found, partner: dict | None, has_old_agent: bool) -> None:
    """A Stop with the agents, or nothing when each one works with PEAS. agents: the loaded 名單, or None.
    partner: the 聊天對象. It can be an agent of the Space that the project does not have.
    has_old_agent: an old project with no 名單 has the App of .env."""
    listed = that_stay(place, agents, found)
    if partner and not any(same_agent(partner, one) for one in project_rows(place, agents, found)) \
            and not works_by_name(peas_agents.read_rows(place.root), partner["name"]):
        listed.append(entry(partner["name"]))
    if agents is None and has_old_agent:
        listed.append(entry(OLD_AGENT, titles(found.unnamed)))
    if listed:
        raise Stop("agents_stay", QUESTION, more={"agents": listed})


def list_is_broken() -> Stop:
    return Stop("agents_stay", LIST_BROKEN, more={"agents": []})


def that_stay(place: Place, agents: dict | None, found: Found) -> list[dict]:
    settings, with_peas, listed = agent_files.read_all(place.root), peas_agents.read_rows(place.root), []
    for row in project_rows(place, agents, found):
        one = settings.get(row["file"]) if row["file"] is not None else None
        if one and one.settings or row["state"] in NOT_CHOSEN or one is None and works_by_name(with_peas, row["name"]):
            continue
        pages = [page for part in ("pages", "unnamed_pages", "maybe_pages") for page in row[part]]
        listed.append(entry(row["name"], list(dict.fromkeys(page["title"] for page in pages)),
                            f"{one.file}.md：{one.problem}" if one else None))
    return listed


def works_by_name(with_peas: list[project_agents_list.Row], name: str) -> bool:
    """Does a page that asks this name get an agent with PEAS? The same rule as peas_page.agent_for."""
    row = row_of(with_peas, name)
    return bool(row and row.settings)


def project_rows(place: Place, agents: dict | None, found: Found) -> list[dict]:
    return project_agents_list.from_files(place, agents, found)


def entry(name: str, pages: list[str] | None = None, why: str | None = None) -> dict:
    """why: what is wrong with its Agent 設定, or None when it has none."""
    return {"name": name, "pages": pages or [], "why": why}


def titles(pages) -> list[str]:
    return [page.title for page in pages]
