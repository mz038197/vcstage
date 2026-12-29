from shell import tool
from shell.builtin_tool import ask_vcstage


@tool("刪除 agent")
def delete_agent(agent_id: int) -> str:
    """刪除一個由 agent 建立的 agent。刪掉就救不回來。照情境自己判斷什麼時候用。

    agent_id: 編號
    """
    return ask_vcstage("delete_agent", agent_id=agent_id)
