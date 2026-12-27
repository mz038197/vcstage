"""May VCStage delete this agent now? (docs/design/make-agent.md, section 9.1)

check() only reads. When one point does not fit, or nobody can tell, it raises a Stop, and then nothing is deleted.
An answer of the platform that VCStage does not understand counts as "nobody can tell", never as "nobody uses it".
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager

from .agent_update import Missing, read_platform
from .agent_work import Desk, Stop
from .mitac import AuthError, ForbiddenError, MitacClient, MitacError, NotFoundError
from .platform_errors import CHECK_USE
from .space_agents import AT_ONCE, names_of

MOST_AGENTS = 200   # with more agents in the Space, nobody reads each of them


class Unclear(Exception):
    """The platform did not say it in a way that VCStage understands."""


@contextmanager
def sure():
    """A problem inside means that nobody knows who uses the agent. AuthError goes out: the student must log in."""
    try:
        yield
    except AuthError:
        raise
    except ForbiddenError as error:
        raise Stop("cannot_check", details=error.details)
    except MitacError as error:
        raise Stop("cannot_tell", details=error.details)
    except Unclear:
        raise Stop("cannot_tell")


def check(desk: Desk, work: dict, goes_on: bool) -> dict | None:
    """The App of the agent, or None when it has none any more. Missing: the platform does not have the agent.

    work: what agent_delete.new_work() gives. It gets the App of an interrupted 修好它 when the agent is there. goes_on: 繼續刪除, so VCStage maybe took the agent out of the App."""
    client = desk.client
    check_not_answering(desk, work)
    with sure():
        agent = read_agent(client, work)
        use_prepared(client, work)
        app = own_app(client, work, agent, goes_on)
        check_other_apps(client, work, app)
        check_other_agents(client, work)
        app = own_app(client, work, agent, goes_on)   # the other checks can take long
    check_not_answering(desk, work)
    return app


def check_not_answering(desk: Desk, work: dict) -> None:
    if desk.is_answering(work["space_id"], set(work["known_apps"])):
        raise Stop("chat_running")


def read_agent(client: MitacClient, work: dict) -> dict:
    try:
        return read_platform(client, work, CHECK_USE)
    except Missing as stop:
        if stop.code == "other_agent":
            raise Stop("other_agent", "平台上這個編號是另一個 agent，所以沒有刪除。")
        raise


def use_prepared(client: MitacClient, work: dict) -> None:
    """An interrupted 修好它 can have put the agent into its new App. The 建立記錄 does not know that App yet."""
    prepared = work.get("prepared") or {}
    if prepared.get("app_id") in (None, work["app_id"]):
        return
    app = read_app(client, {**work, "app_id": prepared["app_id"]})
    if app and app["name"] == prepared["app_name"] and app.get("parent_agent_id") == work["agent_id"]:
        work.update(app_id=app["id"], app_name=app["name"])


def own_app(client: MitacClient, work: dict, agent: dict, goes_on: bool) -> dict | None:
    """The App from the 建立記錄. detach_agents takes out all its agents, so it must have only ours."""
    app = read_app(client, work)
    if app is None:
        return None
    parent, ours = app.get("parent_agent_id"), work["agent_id"]
    if parent is None and app["name"] != work["app_name"]:
        return None   # another App. It does not have our agent
    if parent is None and goes_on and app.get("agents") is None:
        return app    # VCStage took the agent out, and the platform does not write the empty field
    if app.get("agents") is None:
        raise Unclear
    inside = numbers(app["agents"])
    if parent not in (None, ours):
        if goes_on and ours not in inside:
            return None   # somebody else uses this App since then
        raise Stop("app_has_others")
    if inside - {ours} and inside - {ours} - parts_below(client, work["space_id"], agent):
        raise Stop("app_has_others")
    return app


def read_app(client: MitacClient, work: dict) -> dict | None:
    if work["app_id"] is None:
        return None
    try:
        app = client.get_app(work["space_id"], work["app_id"], CHECK_USE)
    except NotFoundError:
        return None
    if not isinstance(app.get("name"), str):
        raise Unclear
    return app


def parts_below(client: MitacClient, space: int, agent: dict) -> set[int]:
    """The 子代理 of the agent, and their own ones."""
    found, new = set(), numbers(agent.get("sub_agent"))
    while new:
        found |= new
        if len(found) > MOST_AGENTS:
            raise Stop("cannot_check")
        new = set().union(*(numbers(client.get_agent(space, one, CHECK_USE).get("sub_agent")) for one in new)) - found
    return found


def check_other_apps(client: MitacClient, work: dict, app: dict | None) -> None:
    ours, has_agent = work["agent_id"], bool(app) and app.get("parent_agent_id") == work["agent_id"]
    apps, more = client.list_apps_of(work["space_id"], ours)
    if more or has_agent and app["id"] not in [other["id"] for other in apps]:   # not a full answer
        raise Unclear
    users = []
    for other in apps:   # the filter does not say how the App uses the agent, so read each one
        if app and other["id"] == app["id"]:
            continue
        whole = client.get_app(work["space_id"], other["id"], CHECK_USE)
        if whole.get("parent_agent_id") == ours:
            users.append(str(whole["name"]))
        elif whole.get("agents") is None:
            raise Unclear
        elif ours in numbers(whole["agents"]):
            users.append(str(whole["name"]))
    stop_for(users)


def check_other_agents(client: MitacClient, work: dict) -> None:
    space, ours = work["space_id"], work["agent_id"]
    agents, more = client.list_all_agents(space, step=CHECK_USE)
    if more or len(agents) > MOST_AGENTS:
        raise Stop("cannot_check")
    if ours not in [agent["id"] for agent in agents]:   # then others can be missing too
        raise Unclear

    def uses_it(agent: dict) -> bool:
        whole = client.get_agent(space, agent["id"], CHECK_USE)
        tools = whole.get("tools") or {}
        if not isinstance(tools, dict):
            raise Unclear
        return ours in numbers(whole.get("sub_agent")) | numbers(tools.get("agents"))

    others = [agent for agent in agents if agent["id"] != ours]
    pool = ThreadPoolExecutor(max_workers=AT_ONCE)
    try:
        using = list(pool.map(uses_it, others))
    finally:
        pool.shutdown(cancel_futures=True)   # after the first problem the other answers do not matter
    stop_for([names_of(agent)[0] for agent, uses in zip(others, using) if uses])


def stop_for(users: list[str]) -> None:
    if users:
        raise Stop("used_by_others", f"還有別的地方在用它：{'、'.join(users)}。請先在 Agent Builder 拿掉。")


def numbers(value) -> set[int]:
    """The agents in a field of the platform: one or a list, each one a number or an object.

    space_agents.numbers_in() leaves out what it does not understand. That is not safe here, so this one is Unclear."""
    if value is None or value == {}:
        return set()
    if type(value) is int:
        return {value}
    if isinstance(value, list):
        return set().union(*map(numbers, value))
    if isinstance(value, dict):
        # an agent of the type custom has sub_agent_id. It goes first: id can be the number of the part itself
        key = next((key for key in ("sub_agent_id", "agent_id", "id", "agents") if value.get(key) is not None), None)
        if key:
            return numbers(value[key])
    raise Unclear
