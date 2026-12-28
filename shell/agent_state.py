"""The Agent 狀態: ok, failed or not_ready, from the detailed state of a row (project_agents_list). None: nobody knows it now.

This is the only place with these rules. The list of step 2 and the window of an agent (agent_details.py) both use it.
A state in which somebody must repair something is failed, also when the agent can still chat. A state in which only one
more step of the student is left is not_ready. An agent that can chat, and that nobody must repair, is ok.
"""

from __future__ import annotations

OK, FAILED, NOT_READY = "ok", "failed", "not_ready"
LIGHTS = {
    **dict.fromkeys(("latest", "changed", "platform_changed", "half_updated", "tools_waiting", "not_listed", "ready"), OK),
    **dict.fromkeys(("record_broken", "file_gone", "broken", "no_access", "gone", "other_agent", "app_gone", "no_parent"), FAILED),
    **dict.fromkeys(("not_sent", "other_space", "half", "half_deleted", "not_connected", "not_chosen", "not_ready"), NOT_READY),
    "unknown": None,
}


def of(state: str, answered: bool = True, healthy: bool = True) -> str | None:
    """answered: the platform answered, also about this agent. healthy: False only when the health check said no,
    or when its provider or its model is gone (agent_model.py)."""
    if not answered or LIGHTS[state] is None:
        return None
    return LIGHTS[state] if healthy else FAILED
