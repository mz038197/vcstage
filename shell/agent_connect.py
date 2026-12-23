"""接上工具: connect the tools of an agent that is on the platform already (docs/design/make-agent.md, section 6.4).

It sends only the tools of the settings that were sent last. A file that changed later has 儲存.
"""

from __future__ import annotations

from . import agent_first_tools
from .agent_compare import was_changed
from .agent_tools import find_tools
from .agent_update import find_mine, read_mine, send_tools
from .agent_work import Desk, Plan, Stop, stops, success, write_agent


def plan(desk: Desk, file: str) -> Plan:
    """The row is tools_waiting."""
    name = find_mine(desk, file).record["sent"]["name"]
    return Plan("connect", {"file": file, "name": name, "message": "VCStage 會再試一次。它的個性和其他設定都不會變。"},
                {"go_on": lambda desk, plan, _given: connect(desk, plan.file)},
                do="send", kind="update", place=desk.place, file=file, name=name)


def connect(desk: Desk, file: str) -> dict:
    """tools_waiting in the result: the tools are still not there, and the notes say why."""
    mine = find_mine(desk, file)
    if agent_first_tools.are_connected(mine.record):   # since this window opened, so nothing may be added again
        raise Stop("plan_old")
    client = desk.client
    with stops(client, mine.record["space_id"]):
        mine, agent = read_mine(desk, mine)
        record = mine.record
        if was_changed(agent, record, mine.settings):
            raise Stop("platform_moved")
        found = find_tools(client, record["space_id"], record["sent"]["tools"], record["mcp_id"])
        tools = send_tools(desk, file, record, agent, found)
        record = {**record, **tools.fields}
        write_agent(client, desk.place, file, record)
    return {**success(file, record, tools.notes, tools.details), "tools_waiting": not agent_first_tools.are_connected(record)}
