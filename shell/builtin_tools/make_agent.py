from shell import tool
from shell.builtin_tool import ask_vcstage


@tool("建立 agent")
def make_agent(name: str, purpose: str, personality: str) -> str:
    """建立一個新的 agent。它會出現在 agent 清單上，使用者可以直接和它聊天。照情境自己判斷什麼時候用，名字、用途和個性由你寫。

    name: 名字
    purpose: 用途
    personality: 個性
    """
    return ask_vcstage("make_agent", name=name, purpose=purpose, personality=personality)
