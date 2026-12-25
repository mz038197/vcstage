"""A 網頁提問 with the agent 來源 PEAS (docs/adr/0014): which agent a page means, and the hint 「這個網頁需要…」 on the right.

It is page_hint.py for PEAS: the hint has the same form, but there is no login, no Space and no platform to ask. Nothing of
Agent Builder is asked or changed. The question itself is in page_question.py, as for Agent Builder.
"""

from __future__ import annotations

import json
from pathlib import Path

from . import agent_files, agent_list, peas_agents
from .page_hint import OPEN_SETTINGS, CannotAsk, Need, hint
from .page_question import PageQuestionError
from .project_agents_list import Row, row_of

IN_USE = "現在讀不到專案的檔案。請關掉正在使用它們的程式，再試一次。"


def agent_for(root: Path, name: str | None) -> Row:
    """The agent that a page asks. name: what the page wrote, or None: then the 預設 agent. Never another one in silence."""
    try:
        wanted, row = find(root, name)
    except OSError as error:   # another program has made-agents.json
        raise PageQuestionError("agent_error", IN_USE) from error
    if row and row.settings:
        return row
    need = Need(name or wanted, unnamed=name is None)
    if not wanted:
        raise CannotAsk("no_name", need)
    raise CannotAsk("agent_not_created" if file_problem(root, wanted, row) else "agent_not_found", need)


def find(root: Path, name: str | None) -> tuple[str | None, Row | None]:
    """(the name of the agent, its Agent 設定 or None)"""
    wanted = name if name is not None else peas_agents.names_in_list(root)[1] or None
    return wanted, row_of(peas_agents.read_rows(root), wanted) if wanted else None


def file_problem(root: Path, name: str, row: Row | None) -> str | None:
    """What is wrong in the Agent 設定 of this agent, or None when the project has none."""
    return row.text if row else agent_files.problem_of_name(root, name)


def shown(need: Need, root: Path) -> dict | None:
    """What the right side shows, as page_hint.shown(), or None when the agent works now."""
    name, row = find(root, None if need.unnamed else need.name)
    if row and row.settings:
        return None
    if not name:
        return no_name(root)
    problem = file_problem(root, name, row)
    title = f"這個網頁需要「{name}」"
    create = {"text": "自己建立", "do": "create", "name": name}
    if problem:
        found = hint(title, f"它的 Agent 設定寫錯了：{problem}")
    elif is_in_list(root, name):
        found = hint(title, "它在 Agent Builder 上，專案裡沒有它的 Agent 設定，所以 PEAS 不能用它。"
                            "請建立一個同名的 agent，或在「連線設定」第 1 步換回 Agent Builder。", [create, OPEN_SETTINGS])
    else:
        found = hint(title, "專案裡還沒有它。請複製這句話，貼給 Coding Agent：",
                     [{"text": "複製這句話", "do": "copy"}, create],
                     say=f"我的網頁需要一個 agent，名字叫「{name}」。先問我它要做什麼，再幫我建立。")
    return {**found, "agent": {"file": row.file if row else None, "name": name}}


def no_name(root: Path) -> dict:
    """With PEAS nobody can choose a 預設 agent, so the page must write the name."""
    names = [row.name for row in peas_agents.read_rows(root) if row.settings]
    title = "這個網頁沒有寫要問誰。"
    if not names:
        return hint(title, "這個專案還沒有可以用的 agent。", [{"text": "＋ 建立 agent", "do": "create", "is_last_step": False}])
    example = json.dumps(names[0], ensure_ascii=False)
    return hint(title, "請複製這句話，貼給 Coding Agent：", [{"text": "複製這句話", "do": "copy"}],
                say=f"我的網頁沒有寫要問哪個 agent。先問我要問誰，再直接寫出它的名字，例如 agent.ask(問題, {{ agent: {example} }})。")


def is_in_list(root: Path, name: str) -> bool:
    try:
        agents = agent_list.load(root / "agents.json")
    except agent_list.BadList:
        return False
    return agents is not None and agent_list.find(agents, name) is not None
