# An agent makes and deletes agents, with two tools that VCStage brings

Status: proposed (VC-775). It amends ADR 0006: where the tools are, how long a tool can run, and what the list says. It amends ADR 0010: who can start a make and a delete, who confirms, and what happens to the Agent 設定. The details are in `docs/design/make-agent.md`, section 9.4.

A student says in the chat: "Japan has defeated France, and France surrenders." The agent that manages the world decides that France is gone, and deletes the agent 「法國」. The student did not ask for a delete. This is the first step to a game in which agents come and go.

Vans agreed to these points on 2026-12-29 (VC-775):

- An agent has two tools, 建立 agent and 刪除 agent. It decides from the situation when to use them. The chat on the right and the pages of the student can both lead to this.
- There is no switch. Each Remote Agent with 我的工具 sees the two tools.
- VansPod asks as it does for the tools of the student: 允許一次 or the automatic permission. VansPod does not change.
- The two tools are in `shell/builtin_tools/`. They have the same form as the tools in `tools/`, and the same code reads them.
- An agent can delete only the agents of this project that an agent made. These agents can delete each other, and they can make agents too.
- The whole project has at most 20 agents that an agent made. (What VCStage can count is below.)
- A new agent has only 我的工具. The agent that makes it cannot choose tools.
- The list shows 由 agent 建立.
- The Agent 設定 of an agent that an agent deleted moves to another folder, and replaces no older file. A delete by the student works as before.
- An agent that answers now cannot be deleted. (VCStage knows only the answers that go through itself.)
- VCStage does not find out which agent uses the tool.

All other points below are proposals.

## The decision

### The tools

- **A 內建工具 is a file like a 我的工具, in `shell/builtin_tools/`.** `list_my_tools`, `/check` and `use_my_tool` treat both kinds in the same way. So VansPod and vans-mcp-server need no change, and an agent that has 我的工具 needs no new tick.
- **A tool of the student with the same name counts.** Then the agents do not get the 內建工具 with this name.
- **Only an agent that comes through VansPod gets them.** A PEAS agent, a Coding Agent with the stdio command and the AI of a 即時通話 do not. The 我的工具 page does not show them.
- **The tool asks the VCStage that runs.** A tool runs in a new process, which has no login. So it uses the entry and the code of the commands of the Coding Agent. `shell/agent.py` does not have these two commands.
- **The list of the agents of the current Space that an agent made is in the answer of `list_my_tools`,** after the purpose of 刪除 agent. It has only names and numbers. It leaves out the half-made ones. It also leaves out the ones that this computer, account or project folder did not make, until the student chooses 和組員用同一個. The checks can still refuse to delete one of the list, for example one that answers now. The delete needs the number, because two agents of one Space can have the same name.

### The rules are in the program

- **VCStage checks the rules directly before the work, while no other work runs.** The rules are the limit, the 建立記錄 that says 由 agent 建立, and the other checks of ADR 0010. The limit counts the agents of the current Space that this computer knows, also the half-made ones. So two members of a group can have more than 20 together. After they merge their work in git, all of them stay, and no agent can make a new one until there are fewer than 20.
- **One work runs at a time.** The next one waits at most 20 seconds. After that, it says that it did nothing, and it does not start later. VansPod waits 40 seconds for the run, after the student agreed. So a 內建工具 ends after 38 seconds at most.
- **When the student must choose something, VCStage does nothing and tells the agent the reason.** An example is the first delete of an agent that another computer made. There are two exceptions. When only an agent outside this project has the name, in the same Space, VCStage makes one more and does not ask. When a delete stopped in the middle, 刪除 agent continues it. But when only the last files are left, the student must press 繼續刪除.
- **The same call again does not do the work again.** An agent that lost the connection does not know the result. When the files of the project have a finished agent of the current Space with this name that an agent made, VCStage says that it is there already. It does not ask the platform. When an agent deleted this number since VCStage opened, VCStage says that it is deleted already.
- **The 建立記錄 says that an agent made it, but not which one.** So the other members of a group see it too, after a `git pull`.

### Delete

- **The Agent 設定 moves to `.vcstage/previous-agents/`, with `-deleted` in the name.** This feature makes and deletes many agents. In `agents/`, each deleted one would stay in the list as 還沒送出, and its name would stay taken. When the delete stops in the middle, 繼續刪除 also moves it.
- **When the student deletes an agent, the Agent 設定 stays in `agents/`,** as in ADR 0010, also when an agent made it. When the delete of the student stops in the middle and an agent finishes it, the Agent 設定 moves.

## Considered options

- **A switch for each agent, and VansPod does not ask.** Rejected by Vans on 2026-12-29: no more switches in the 連線設定. VansPod would also have to change.
- **Find out which agent asks, so that each one deletes only its own agents.** Not chosen: a call through VansPod does not say which agent made it. VCStage would have to compare the call with the events of each open reply, and refuse the call when two look the same.
- **The agent writes its request in its reply, and VCStage reads it.** Rejected: Vans wants a real tool that the agent decides to use.
- **New tools in vans-mcp-server.** Not chosen: more repos must change, and each agent needs more ticks.
- **Copy the two tools into `tools/` of each project.** Not chosen: `tools/` belongs to the student, and 更新 VCStage would have to change files there.

## Consequences

- **Text that other people wrote can lead an agent to make or delete agents.** A 網頁提問 can hold such text. VansPod asks before each use, but not during the automatic permission. The limit and the rule about 由 agent 建立 keep the harm small: no agent of the student or of the teacher can go this way.
- Each Remote Agent that reaches the 我的工具 of this project can ask to delete each agent that an agent made, also one that another agent made.
- VCStage cannot bring a deleted agent back. Its Agent 設定 is only on this computer, because `.vcstage/` is not in git. Git has it only when somebody committed it before.
- When another agent wants a second agent with the same name, it gets the answer that the agent is there already. VCStage cannot see the difference from the same call again.
- After a new start, VCStage does not know which agents were deleted. The same delete again then says that no agent made this number.
- An agent through VansPod never gets an empty list now. So it does not see the text that says how to ask the Coding Agent for a first tool.
- A model decides when to use the tools, so it can be wrong. On 2026-12-29 we tested this on the real platform, in the Space 「Vans測試」. The tools only wrote down the call. All 10 sentences that needed a tool led to the right one, and 10 others led to none. In 3 of the 20, the agent also used another tool without need. The test used the default model, and each sentence one time. The tools had other names than now, and 刪除 agent took a name and not a number. On 2026-12-30 we tested the real tools through VansPod, in the same Space. We sent each sentence one time:
  - In the chat, one agent made 20 agents after three messages, in about 2 minutes. The tool refused number 21.
  - 「日本」, which an agent made, deleted 「德國」, which an agent made too. We also asked 「日本」 to delete the test agent that we made in 連線設定. First 「日本」 did not use the tool. We said that it was a test, and then it used the tool. The tool refused.
  - In the chat, the 用途 of the agent was 「國家滅亡時刪除它」. After 「日本打敗了法國，法國投降了。」, it did not delete 「法國」. After 「日本併吞了法國全境，法國滅亡了。」, it deleted 「法國」.
  - From a page, we asked another agent. Its 個性 said 「國家被打敗並投降，就算滅亡，讓它消失。」. After 「日本打敗了法國，法國投降」, it deleted 「法國」. The 用途 was also different, so we do not know if the 個性, the 用途 or the page made the difference.
  - From the page, this agent made two agents and deleted both. Each of the four sentences led to one make or one delete. No sentence asked for it in words. Each answer took 17 to 26 seconds, and none reached the time limit.
  - One message asked for the delete of 18 agents. The agent deleted 13. The other 5 calls got `busy` after the wait of 20 seconds. The agent named these 5, and it deleted them after a second message.
  - We did not test a second try after a lost connection, or the delete of an agent that answers now, on the real platform. Automated tests cover the same call again after a finished make or delete, and the delete of an agent that answers now. No test breaks the connection.
