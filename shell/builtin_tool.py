"""What a 內建工具 (shell/builtin_tools/) needs, next to what each 我的工具 can use.

A tool runs in a new process, and that one has no login. So it asks the VCStage that runs, through the same entry as the
commands of the Coding Agent (agent_command.Commands). This file must not import server.py: that reads .env.
"""

from __future__ import annotations

from . import Refused, agent

ANSWER_SECONDS = 36   # before the end of the tool (my_tools.BUILTIN_SECONDS), so that the agent gets NO_ANSWER
NO_ANSWER = "VCStage 沒有回答，所以不知道有沒有做完。先用 list_my_tools 看現在有哪些 agent，再決定要不要再做一次。"
NOT_REACHED = "連不到 VCStage，所以沒有執行。請使用者關掉 VCStage，再執行一次 uv run app。"


def ask_vcstage(command: str, **given) -> str:
    """The text for the agent. Refused: VCStage did not do it, or not all of it."""
    answer = agent.ask(agent.ROOT, command, given, ANSWER_SECONDS)
    if answer["ok"] is True:
        return answer["message"]
    code = answer.get("code")
    raise Refused({"no_answer": NO_ANSWER, "not_open": NOT_REACHED, "not_reached": NOT_REACHED}.get(code, answer["message"]), code or "refused")
