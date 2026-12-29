"""The tools that the student ticks in the window of an agent (VC-507, docs/adr/0013): the groups, and the rules for the save.

One group is one MCP server of the Space. The ticks of a group are the names in the tool_filter of the agent, or None:
then the platform does not say which tools it has, and VCStage does not guess. agent_save.py sends the change.
Everything else in the tools of an agent stays as it is: the API tools, the agents in it, and each field with no known name.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor

from . import agent_files, peas_vans_mcp
from .agent_tools import VANS_MCP_HOST, host_of
from .agent_work import Desk, Stop
from .mitac import AuthError, ForbiddenError, MitacError
from .space_agents import one_line

AT_ONCE = 8
ABOUT_CHARS = 60
NEEDS_AUTH = ("CredentialRequired", "MCPAuthenticationError", "OAuthRefreshError")   # mitac.check_from_mcp_health knows the same three, but the last one is another state in step 3

# What the student reads about a group, or about all of them.
AUTHORIZE_FIRST = "請先做第 3 步授權。"
BROKEN = "無法使用。"
NO_ACCESS = "你的帳號不能用它。"
NOT_IN_SPACE = "現在看不到這個 MCP。"
NOTHING_IN_IT = "它現在沒有工具。"
NO_SERVERS = "現在讀不到這個 Space 有哪些 MCP。"
NOT_UNDERSTOOD = "VCStage 看不懂它的工具設定，所以這裡不能改。請到 Agent Builder 看。"
HALF_MADE = "它還沒有建立完，所以還不能勾工具。"

KINDS = {"api_servers": "API 工具", "agents": "裡面的 agent"}
OTHER = "其他設定"   # one that VCStage does not know: the student does not read the name of its field


# --- what the window shows


def groups(client, space: int, agent: dict) -> dict:
    """{groups, note, details}. groups: [{mcp_id, name, ticked, tools: [{name, about}], titles, note, help, authorize, careful, details}],
    or None when the student cannot tick here. authorize: the student can repair it in step 3. A server that does not answer has a note, and the other groups are complete.
    titles: {name: the Chinese name}, only for the tools of vans-mcp that VCStage knows. Their about is Chinese too. help: something is wrong,
    so the group is open."""
    ticks = ticks_of(agent)
    if ticks is None:
        return {"groups": None, "note": NOT_UNDERSTOOD, "details": None}
    servers, note, details = [], None, None
    try:
        servers = [server for server in client.list_mcp_servers(space) if type(server["id"]) is int]
    except AuthError:
        raise
    except MitacError as error:
        note, details = NO_SERVERS, error.details
    here = {server["id"] for server in servers}
    lost = [{"mcp_id": number, "name": f"MCP {number}", "ticked": names, "tools": [], "careful": False, "details": None,
             "titles": {}, "note": NOT_IN_SPACE, "help": True, "authorize": False} for number, names in ticks.items() if number not in here]
    with ThreadPoolExecutor(max_workers=AT_ONCE) as pool:
        read = list(pool.map(lambda server: group_of(client, space, server, ticks.get(server["id"], [])), servers))
    return {"groups": read + lost, "note": note, "details": details}


def group_of(client, space: int, server: dict, ticked: list[str] | None) -> dict:
    tools, note, details = [], None, None
    try:
        tools = client.read_mcp_tools(space, server["id"])
        note = None if tools else NOTHING_IN_IT
    except AuthError:
        raise
    except MitacError as error:
        if error.status == 428 or error.error_type in NEEDS_AUTH:
            note = AUTHORIZE_FIRST
        else:
            note, details = NO_ACCESS if isinstance(error, ForbiddenError) else BROKEN, error.details
    is_vans = host_of(server.get("url")) == VANS_MCP_HOST
    known = {name: peas_vans_mcp.BY_ID[name] for name in [*(tool["name"] for tool in tools), *(ticked or [])]
             if is_vans and name in peas_vans_mcp.BY_ID}
    abouts = {tool["name"]: next((line for line in tool["about"].splitlines() if line.strip()), "") for tool in tools}
    abouts |= {name: known[name].about for name in abouts if name in known}
    return {"mcp_id": server["id"], "name": server.get("mcp_name") or f"MCP {server['id']}", "ticked": ticked,
            "tools": [{"name": name, "about": one_line(about, ABOUT_CHARS)} for name, about in abouts.items()],
            "titles": {name: tool.name for name, tool in known.items()}, "note": note, "help": note not in (None, NOTHING_IN_IT),
            "authorize": note == AUTHORIZE_FIRST, "details": details, "careful": is_vans}


def ticks_of(agent: dict) -> dict[int, list[str] | None] | None:
    """{mcp_id: names, or None when the platform does not say them}. None: VCStage does not understand the tools."""
    tools = agent.get("tools") or {}
    entries = tools.get("mcps") or [] if isinstance(tools, dict) else None
    if not isinstance(entries, list) or not all(map(is_understood, entries)):
        return None
    found: dict[int, list[str] | None] = {}
    for entry in entries:
        names, before = entry.get("tool_filter"), found.get(entry["mcp_id"], [])
        # No names can mean all tools, or none.
        found[entry["mcp_id"]] = list(dict.fromkeys([*before, *names])) if names and before is not None else None
    return found


def is_understood(entry) -> bool:
    return isinstance(entry, dict) and type(entry.get("mcp_id")) is int and is_names(entry.get("tool_filter") or [])


def is_names(names) -> bool:
    return isinstance(names, list) and all(isinstance(name, str) and name for name in names)


# --- the rules for the save (agent_save.Part)


def fields(agent: dict) -> dict:
    """mcps is always there: without it a PUT could change nothing."""
    tools = agent.get("tools") or {}
    return {"tools": {**tools, "mcps": tools.get("mcps") or []}}


def change(agent: dict, given) -> dict:
    """given: {"3": the names that are ticked now}, only for the groups that the student changed.

    The other fields of an entry stay, for example its 人工確認. An entry with no names goes away: an empty
    tool_filter can mean all tools. A group that nobody knows stays as it is until the student ticks something."""
    ticks = ticks_of(agent)
    if ticks is None or not isinstance(given, dict) or not given or not all(key.isdecimal() and is_names(names) for key, names in given.items()):
        raise Stop("wrong_choice")
    tools = fields(agent)["tools"]
    entries = tools["mcps"]
    for key, names in given.items():
        number = int(key)
        if names or ticks.get(number) is not None:
            entries = with_names(entries, number, list(dict.fromkeys(names)))
    return {"tools": {**tools, "mcps": entries}}


def with_names(entries: list[dict], number: int, names: list[str]) -> list[dict]:
    """A server can have more than one entry. Each keeps its own names, and the first one gets the new names."""
    mine = [entry for entry in entries if entry["mcp_id"] == number]
    if not mine:
        return [*entries, {"mcp_id": number, "tool_filter": names}] if names else entries
    known = {name for entry in mine for name in entry.get("tool_filter") or []}
    result = []
    for entry in entries:
        if entry["mcp_id"] == number:
            kept = [name for name in entry.get("tool_filter") or [] if name in names]
            kept += [name for name in names if name not in known] if entry is mine[0] else []
            entry = {**entry, "tool_filter": kept} if kept else None
        if entry is not None:
            result.append(entry)
    return result


def same(agent: dict, other: dict) -> bool:
    """The same ticks. Other tools, for example an API tool, are not in the window, so they do not count."""
    one, two = ticks_of(agent), ticks_of(other)
    if one is None or two is None:
        return agent.get("tools") == other.get("tools")
    return {number: names and set(names) for number, names in one.items()} \
        == {number: names and set(names) for number, names in two.items()}


def with_mcp(number: int, name: str, groups: list[dict], *agents: dict) -> str:
    """The tool with its MCP when another MCP has a tool of the same name, ticked or not."""
    ticked = {mcp for agent in agents for mcp, names in (ticks_of(agent) or {}).items() if name in (names or [])}
    offered = {one["mcp_id"] for one in groups if any(tool["name"] == name for tool in one["tools"])}
    return f"{title_of(number, groups)}的 {name}" if ticked | offered > {number} else name


def in_words(number: int, name: str, groups: list[dict], *agents: dict) -> str:
    """with_mcp(), with the name that the student reads."""
    return with_mcp(number, name, groups, *agents).removesuffix(name) + tool_title(number, name, groups)


def tool_title(number: int, name: str, groups: list[dict]) -> str:
    return next((one["titles"].get(name, name) for one in groups if one["mcp_id"] == number), name)


def title_of(number: int, groups: list[dict]) -> str:
    """The name of the MCP in the window. Its number when it has none there, or when another one has the same."""
    names = [one["name"] for one in groups]
    return next((f"「{one['name']}」" for one in groups if one["mcp_id"] == number and names.count(one["name"]) == 1), f"MCP {number} ")


def lost(before: dict, wanted: dict, after: dict, groups: list[dict]) -> dict[str, str]:
    """What was there before, what must stay, and what the platform does not have any more: {its name on the platform:
    what the student reads}. A tool name that is in more than one MCP has its MCP in both. groups: of the window."""
    ticks, old, now = ticks_of(wanted) or {}, ticks_of(before) or {}, ticks_of(after)
    if now is None:
        return {} if after.get("tools") == before.get("tools") else {"tools": "工具"}
    gone = {}
    for number, names in ticks.items():
        if number not in old:
            continue
        if names is None or number in now or has_settings(wanted, number):
            if number not in now or not keeps_settings(wanted, after, number):
                gone[f"mcp_id {number}"] = f"MCP {number} 的設定"
        if names and now.get(number, []) is not None:
            tools = [name for name in names if name in (old[number] or []) and name not in now.get(number, [])]
            gone |= {with_mcp(number, name, groups, before, wanted, after): in_words(number, name, groups, before, wanted, after) for name in tools}
    here = after.get("tools") or {}
    for kind, items in fields(wanted)["tools"].items():
        if kind != "mcps" and items and not covers(items, here.get(kind)):
            gone[f"tools.{kind}"] = KINDS.get(kind, OTHER)
    return gone


def has_settings(agent: dict, number: int) -> bool:
    """Has an entry of this server more than its tools, for example 人工確認? A new tick does not bring that back."""
    return any(value for entry in fields(agent)["tools"]["mcps"] if entry["mcp_id"] == number
               for key, value in entry.items() if key not in ("mcp_id", "tool_filter"))


def keeps_settings(wanted: dict, after: dict, number: int) -> bool:
    """The fields of each entry of this server, without its names."""
    mine, there = ([{key: value for key, value in entry.items() if key != "tool_filter"}
                    for entry in fields(agent)["tools"]["mcps"] if entry["mcp_id"] == number] for agent in (wanted, after))
    return covers(mine, there)


def covers(old, new) -> bool:
    """Is all of old in new? The platform can add fields of its own. An empty value can go away."""
    if isinstance(old, dict):
        return isinstance(new, dict) and all(covers(value, new.get(key)) for key, value in old.items() if value)
    if isinstance(old, list):
        return isinstance(new, list) and all(any(covers(item, one) for one in new) for item in old)
    return old == new


def is_from(before: dict, wanted: dict, now: dict) -> bool:
    """Is all that the agent has now from before or from wanted? A tool can be missing. Else somebody else changed it."""
    there = ticks_of(now)
    if there is None:
        return now.get("tools") == before.get("tools")
    old = [ticks_of(agent) or {} for agent in (before, wanted)]
    for number, names in there.items():
        known = [ticks[number] for ticks in old if number in ticks]
        if not known or not set(names or []) <= {name for one in known for name in one or []}:
            return False
    return not adds(without_ticks(now), [without_ticks(agent) for agent in (before, wanted)])


def without_ticks(agent: dict) -> dict:
    """The rest of the tools. An API tool or an agent where none was before is something new too."""
    tools = {**dict.fromkeys(KINDS, []), **fields(agent)["tools"]}
    return {**tools, "mcps": [{key: value for key, value in entry.items() if key != "tool_filter"} for entry in tools["mcps"]]}


def adds(new, old: list) -> bool:
    """Has new a value that none of old has? A field with a new name does not count: the platform adds some of its own."""
    if new in (None, "") or new == [] or new == {}:
        return False
    if isinstance(new, dict):
        return not any(isinstance(one, dict) and all(key not in one or not adds(value, [one[key]]) for key, value in new.items()) for one in old)
    if isinstance(new, list):
        items = [item for one in old if isinstance(one, list) for item in one]
        return any(adds(item, items) for item in new)
    return new not in old


def in_window(agent: dict, groups: list[dict]) -> set[str]:
    """The names of the ticked tools, without and with their MCP: lost() has one of the two."""
    return {text for number, names in (ticks_of(agent) or {}).items() for name in names or []
            for text in (name, f"{title_of(number, groups)}的 {name}")}


def old(before: dict, now: dict, groups: list[dict]) -> list[str]:
    """The ticks of before that are not the ones of now, in words. Each MCP counts for itself."""
    ticks, there = ticks_of(before) or {}, ticks_of(now) or {}

    def only(one: dict, other: dict) -> list[str]:
        return sorted(in_words(number, name, groups, before, now) for number, names in one.items() for name in names or []
                      if name not in (other.get(number) or []) and ticks.get(number, []) is not None)   # None: see had_no_names
    gone, new = only(ticks, there), only(there, ticks)
    new += [f"{title_of(number, groups)}的工具" for number, names in there.items() if names is None and number not in ticks]
    return [*([f"有勾 {'、'.join(gone)}"] if gone else []), *([f"沒有勾 {'、'.join(new)}"] if new else [])]


def had_no_names(before: dict, now: dict, groups: list[dict]) -> list[str]:
    """The MCPs whose tools the platform did not say before, and says now. The student cannot choose that in the window."""
    there = ticks_of(now) or {}
    return [title_of(number, groups).strip() for number, names in (ticks_of(before) or {}).items() if names is None and there.get(number) is not None]


def different(wanted: dict, after: dict, groups: list[dict]) -> list[str]:
    """What the platform did not store, or did not take out."""
    ticks, now = ticks_of(wanted) or {}, ticks_of(after) or {}
    missing, extra, unclear = [], [], False
    for number in dict.fromkeys([*ticks, *now]):
        names, there = ticks.get(number, []), now.get(number, [])
        if names is None or there is None:
            unclear = unclear or names != there
            continue
        missing += [tool_title(number, name, groups) for name in names if name not in there]
        extra += [tool_title(number, name, groups) for name in there if name not in names]
    return [*([f"平台沒有存下這些工具：{'、'.join(missing)}。"] if missing else []),
            *([f"平台沒有拿掉這些工具：{'、'.join(extra)}。請到 Agent Builder 拿掉。"] if extra else []),
            *(["平台沒有寫它現在用哪些工具。請到 Agent Builder 看一下。"] if unclear else [])]


def saved(desk: Desk, space: int, number: int) -> None:
    """接上工具 is over. An agent with no 建立記錄 does not get one."""
    agent_files.end_first_tools(desk.place, space, number)
