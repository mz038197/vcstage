"""What the two 內建工具 建立 agent and 刪除 agent do in the VCStage that runs (docs/adr/0024). agent_command.py calls this.

The rules are checked inside ProjectAgents.do(), so nothing else changes an agent in the meantime. Nobody knows which agent asks.
Nothing here asks the student, so what needs a choice of the student is refused.
"""

from __future__ import annotations

import time
from typing import Callable

from . import agent_delete, agent_files, agent_make, own_agents
from .agent_files import MY_TOOLS, Place
from .agent_work import Desk, Stop, settings_from, success
from .own_agents import MOST
from .project_agents import ProjectAgents

WAIT_SECONDS, TRY_AGAIN_SECONDS = 20.0, 0.1   # for the works before this one. VansPod waits 40 seconds for all of it
BUSY = "VCStage 正在處理另一個 agent，所以這次沒有做，之後也不會自己做。請使用者等一下再說一次。"
NO_SPACE = "這個專案還沒有選 Space，所以沒有建立。請使用者打開「連線設定」，在第 2 步選一個。"
FULL = f"這個專案已經有 {MOST} 個由 agent 建立的 agent，這是上限，所以沒有建立。要先刪掉一個。"
NAME_USED = "已經有一個 agent 叫這個名字，所以沒有建立。請換一個名字。"
GO_ON = "請使用者打開「連線設定」，在第 2 步按它的名字，再照視窗裡的說明按按鈕。"
HALF = {"half", "half_deleted"}
# {(place, Space, number): the result} of each agent that an agent deleted, until VCStage closes. An agent that lost the
# connection does not know that its delete worked, and asks again.
DELETED: dict[tuple[Place, int, int], dict] = {}


def make(work: ProjectAgents, given: dict) -> dict:
    fields = {**{key: given.get(key) for key in ("name", "purpose", "personality")}, "tools": MY_TOOLS}
    places: list[Place] = []   # of the work: the login can end in the middle

    def press(desk: Desk) -> dict:
        places.append(desk.place)
        name, agents = settings_from(fields).name, desk.agents()
        if agents is None:
            raise Stop("no_space", NO_SPACE)
        rows = own_agents.read(desk.place, agents)
        there = next((row for row in rows if row.name == name), None)   # before the limit: it can be the last one of the 20
        if there and there.states & HALF:
            raise Stop("half_done", f"「{name}」只做到一半，所以沒有再建一個。{GO_ON}")
        if there:
            return {**success(there.file, there.record, []), "message": f"「{name}」已經建好了，沒有再建一個。它的編號是 {there.agent_id}。"}
        if len(rows) >= MOST:
            raise Stop("full", FULL)
        made = agent_make.make(desk, fields, by_agent=True)
        return {**made, "message": f"「{made['name']}」建立好了，編號是 {made['agent_id']}。{''.join(made['notes'])}"}
    return answer(one_after_another(lambda: work.do("create", press, "make", name=str(given.get("name") or ""))), places, "建立")


def delete(work: ProjectAgents, given: dict) -> dict:
    number = given.get("agent_id")
    places: list[Place] = []

    def press(desk: Desk) -> dict:
        places.append(desk.place)
        if type(number) is not int:
            raise Stop("refused", "要有 agent 的編號，所以沒有刪除。")
        agents = desk.agents()
        rows = own_agents.read(desk.place, agents)
        row = next((row for row in rows if row.agent_id == number), None)
        if row is None:
            before = agents and DELETED.get((desk.place, agents["space_id"], number))
            if before:
                return {**before, "message": f"「{before['name']}」（編號 {number}）已經刪掉了。"}
            raise Stop("not_by_agent", f"編號 {number} 不是這個專案裡由 agent 建立的，所以不能刪。{own_agents.names(desk.place, rows)}")
        if "half" in row.states:
            raise Stop("half_done", f"「{row.name}」只建立到一半，所以沒有刪除。{GO_ON}")
        desk.tell(file=row.file, name=row.name)
        done = agent_delete.delete_now(desk, row.file, number)
        DELETED[desk.place, done["space_id"], number] = done
        return {**done, "message": f"「{row.name}」（編號 {number}）刪掉了。{''.join(done['notes'])}"}
    return answer(one_after_another(lambda: work.do("delete", press, "delete")), places, "刪除")


def one_after_another(do: Callable[[], dict]) -> dict:
    """An agent can ask for some at the same moment. Each one waits for the works before it, but not for ever: after busy,
    the work never starts."""
    end = time.monotonic() + WAIT_SECONDS
    while (result := do())["ok"] is False and result["code"] == "busy":
        if time.monotonic() >= end:
            return {**result, "message": BUSY}
        time.sleep(TRY_AGAIN_SECONDS)
    return result


def answer(result: dict, places: list[Place], do: str) -> dict:
    """The result of the work for the tool: {ok, message}, with a code when it is not ok."""
    if result["ok"]:
        return {"ok": True, "message": result["message"]}
    code, message, file = result["code"], result["message"], result.get("file")
    if code in ("name_used", "name_taken"):
        code, message = "name_used", NAME_USED
    elif result.get("fields"):
        message = f"沒有建立。{''.join(result['fields'].values())}"
    elif file and any(is_half_done(place, file) for place in places):
        message = f"{do}只做到一半。{message}{GO_ON}"
    return {"ok": False, "code": code, "message": message}


def is_half_done(place: Place, file: str) -> bool:
    try:
        found = agent_files.find_work(place, file)
    except OSError:   # another program has the file now
        return False
    return bool(found) and found.get("kind") in ("make", "delete")
