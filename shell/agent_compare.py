"""Compare the three versions of an agent: the file, what was sent last, and the platform of now
(docs/design/make-agent.md, sections 2.6 and 7.2). Only rules: nothing here asks the platform or changes a file.
"""

from __future__ import annotations

import re
from dataclasses import asdict

from . import agent_first_tools
from .agent_files import CONTROL, FIELD_NAMES, LIMITS, Settings, problems, same_text

TITLES = {"description": "名字和用途", "instruction": "個性"}   # what the student calls the fields of the platform
NAME_OF_VCSTAGE = re.compile(r"[a-z][a-z0-9_]*_[a-z0-9]{8}")   # the platform name that 建立 gives


def platform_texts(settings: Settings) -> dict[str, str]:
    """What the platform gets for these settings."""
    return {"description": f"{settings.name}：{settings.purpose}", "instruction": settings.personality}


def texts_now(agent: dict) -> dict[str, str]:
    return {key: agent.get(key) or "" for key in TITLES}


def same_texts(one: dict, other: dict) -> bool:
    return all(same_text(one[key], other[key]) for key in TITLES)


def same_settings(one: dict, other: dict) -> bool:
    return all(same_text(one[key], other[key]) for key in FIELD_NAMES)


def tools_are_sent(settings: Settings, record: dict) -> bool:
    """Is there nothing to do for the line 工具? It counts only until the first tools are connected."""
    return agent_first_tools.are_connected(record) or same_text(settings.tools, record["sent"]["tools"])


def is_sent(settings: Settings, record: dict) -> bool:
    """Did VCStage send what the file says now?"""
    return tools_are_sent(settings, record) and same_settings(
        {**asdict(settings), "tools": ""}, {**record["sent"], "tools": ""})


def was_changed(agent: dict, record: dict, settings: Settings | None) -> bool:
    """Did somebody change the agent on the platform? Not when it has what VCStage read last, or what the file says.
    The platform holds the tools, so other tools there are not a change."""
    return not same_texts(texts_now(agent), record["platform"]) \
        and not (settings is not None and has_settings(agent, record, settings))


def has_settings(agent: dict, record: dict, settings: Settings) -> bool:
    """Does the platform say the same as these settings?"""
    return same_texts(texts_now(agent), platform_texts(settings)) \
        or same_settings(asdict(from_platform(agent, record, settings)), asdict(settings))


def last_sent(record: dict, copy: dict | None, agent: dict) -> dict:
    """The 建立記錄, with what this computer sent when the platform still has that.

    git can put back an older file and 建立記錄 together. Then the copy of this computer knows better (section 2.6).
    copy: agent_files.copy_of(). Only its texts count: a member can have changed the rest later."""
    if copy is None or not same_texts(texts_now(agent), copy["platform"]):
        return record
    return {**record, "sent": {**record["sent"], **copy["sent"]}, "platform": copy["platform"]}


def from_platform(agent: dict, record: dict, settings: Settings) -> Settings:
    """The Agent 設定 that the platform has now. settings: the ones of the file, for what the platform does not say.
    They can break the rules of a file: check agent_files.problems()."""
    now = texts_now(agent)
    description = " ".join(part.strip() for part in now["description"].splitlines() if part.strip())
    name, colon, purpose = (part.strip() for part in description.partition("："))
    is_name = colon and 0 < len(name) <= LIMITS["name"] and not CONTROL.search(name) and (
        name in (settings.name, record["sent"]["name"]) or NAME_OF_VCSTAGE.fullmatch(record["platform_name"]))
    if not is_name:
        name, purpose = settings.name, description
    return Settings(name, purpose, now["instruction"], settings.tools)


def not_usable_reason(agent: dict, settings: Settings) -> str | None:
    """Why the text of the platform cannot be an Agent 設定. settings: from_platform()."""
    if agent.get("type") not in (None, "llm"):
        return "它是另一種 agent"
    wrong = problems(settings)
    return " ".join(wrong.values()).rstrip("。") if wrong else None
