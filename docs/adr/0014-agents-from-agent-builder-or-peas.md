# The agents of a project come from Agent Builder or from PEAS

Status: accepted (VC-553). For PEAS, it amends ADR 0002, ADR 0005, ADR 0006, ADR 0008, ADR 0010, ADR 0012 and ADR 0013. It also amends the model rule of ADR 0012 for both sources. Vans agreed to the main decisions on 2026-12-25 (comments 11350, 11354 and 11360 on VC-553). ADR 0015 adds 即時字幕. It uses the 課堂金鑰 and the model as this ADR says for 朗讀, 語音輸入 and 決策, but only with an OpenAI model. ADR 0019 adds the Skills: each PEAS agent can use the Skills in `.peas/skills/`, with a `read_file` that also works without 讀寫檔案 and for a 網頁提問, but then reads only that folder. ADR 0020 adds the 參考資料: each PEAS agent can search the files in `.peas/docs/`, also without 讀寫檔案 and for a 網頁提問. ADR 0021 adds the 圖片 that the student sends in the chat, and ADR 0022 adds them to a 網頁提問.

Today all agents of VCStage run on Agent Builder. That needs a login and, for some students, a VPN. Vans wants a second source, `peas-agent-core`, and wants to choose for each situation. With this decision a project has one agent 來源: Agent Builder or PEAS. A PEAS agent runs on the student's computer and uses a model through the router. The student sees the same screens.

With Agent Builder as the source, this ADR changes only two things for the student: the choice of the source, and the model of 朗讀, 語音輸入 and 決策 when the teacher chose 學生自選. 即時字幕 came later, with ADR 0015.

## The decision

### The source

- **One project has one source, and Agent Builder is the default.** The student chooses it in step 1 of the 連線設定. The screen calls the second one PEAS. The choice is in git, so the members of a group use the same one.
- **A change of the source deletes nothing.** The agents and the chats of the other source stay, and they come back after a change back. The chats do not move between the sources.
- **Each Agent 設定 works with both sources.** The name stays the same, so the pages do not change. An agent works with PEAS only when the project has a usable Agent 設定 of its own or with its name. Before the change to PEAS, VCStage lists the agents that do not work there, with the pages that use them. A page can also write another name of an agent that works. When Agent Builder finds that name and PEAS does not, VCStage lists the name with those pages. Then the student confirms.
- **With PEAS, VCStage hides what only Agent Builder has:** the login, the Space, the agents of other members, the tools of the platform such as RAG, the providers, and agents that consist of other agents. It shows no button for these parts.
- **There is no 送出 with PEAS.** A saved Agent 設定 counts from the next message.
- **A delete with PEAS removes the Agent 設定 and the chats on this computer, after one confirmation.** This differs from ADR 0010, where the Agent 設定 stays. When the agent is also on Agent Builder, VCStage deletes nothing and asks the student to change back to Agent Builder first.

### Where it runs

- **PEAS runs in a Python environment and a process of its own.** `peas-agent-core` needs Python 3.12 or newer, and VCStage also allows 3.10. Its MCP client needs `mcp` below version 2, and VCStage uses `mcp` 2.3.0. We tried two environments on 2026-12-25: the client reached the tool port and called a tool (comment 11352 on VC-553).
- **VCStage installs PEAS in each project folder, on each computer, when the student chooses it there for the first time.** A student who gets a project with the source PEAS from git installs it with 安裝 PEAS in step 1. After an update of VCStage with another list of packages, the student installs it again. An installation needs a network, and it never starts without a click of the student. A project that uses only Agent Builder never gets these packages.
- **Only this computer can use a PEAS agent,** as in ADR 0007.

### The chats

- **The chats of PEAS are in `.vcstage/`, not in git.** This changes ADR 0002 for PEAS only: there is no platform that could keep them. They hold private text of the student.
- **An agent remembers nothing from another chat.** The long-term memory of `peas-agent-core` and its work in the background are off. VCStage keeps no chat of a 網頁提問.
- **In a very long chat, a summary takes the place of the oldest part for the model.** The student still sees the messages that the summary replaces. A message whose reply failed or was stopped can be missing when the student opens the Session again. The summary needs at least one more call of the model.
- **Only one VCStage at a time writes a chat.** While a reply runs, another VCStage that has the same project folder open refuses a message to that chat, and it refuses to delete the chat or its agent.
- **停止 ends the call of the model.** This differs from ADR 0005, where VCStage closes the connection and refuses the 我的工具 calls that wait, and the platform may finish the reply. A tool that already runs finishes.

### The classroom key

- **The student links vans-mcp with the invite code.** With PEAS, vans-mcp is in step 3 of the 連線設定, under MCP 工具. It has the same buttons as the tools there today: 連結 and 撤銷. 連結 opens the page of the router in the browser. The router sends a code to a loopback address, and VCStage exchanges it at the router for the 課堂金鑰, with PKCE. VCStage registers as a program on the student's computer (router ADR 0106). A student who is already signed in to the router, and has a seat in a class session that runs now, can confirm without the invite code. No page of VCStage has a field for the key, and no page shows it.
- **The model of a PEAS agent and vans-mcp use only the linked key.** They never use the key in `.env`. Without a linked key that works, a PEAS agent cannot answer, and VCStage sends the student to step 3.
- **The key in `.env` is only for 朗讀, 語音輸入, 即時字幕, 即時通話, 即時口譯 and 決策,** as in ADR 0012, ADR 0015, ADR 0016 and ADR 0018. With PEAS, these six use the linked key first, and the key in `.env` when no linked key works. With Agent Builder, they use only the key in `.env`.
- **VCStage keeps the linked key in `.vcstage/`, not in git.** It works at most until the class session ends. Then the student links again.
- **撤銷 deletes the linked key on this computer.** The OAuth endpoints of the router cannot revoke a 課堂金鑰, so 撤銷 does not stop the key itself. It works at most until the class session ends.
- **The return address is on the port of the 確認視窗, not on the stage.** The stage can be open to the network with `--host`. The guard of the 確認視窗 refuses a request from another site on each path except `/`, so the return address needs an exception of its own. VCStage accepts only a return that belongs to a 連結 that the student just started. When another VCStage has the same project folder open, the 確認視窗 does not start. Then VCStage tells the student to use 連結 in the other one.
- **The student links Google and Discord separately,** because vans-mcp keeps these accounts.

### The model

- **The student chooses the model on the same screen as today.** The list comes from the router and follows the class session: only 自動 when the teacher chose 自動, or the open models when the teacher chose 學生自選. VCStage does not always send `vcr-auto`, because the router refuses it for 學生自選.
- **When the student chose no model, the agent uses 自動, or the first open model when there is no 自動.** When the chosen model is not open in this class session, VCStage does not use another one. It asks the student to choose. When the router lists no model, or refuses 自動 because no model is open, the agent cannot answer, and VCStage tells the student to ask the teacher.
- **With 學生自選, 朗讀, 語音輸入, 即時字幕, 即時通話, 即時口譯 and 決策 use an open model of their own list, with both sources.** This changes the rule of ADR 0012 that the model is always `vcr-auto`. 語音輸入 and 決策 use the first one. 即時字幕, 即時通話 and 即時口譯 each use the first OpenAI model of their own list (ADR 0015, ADR 0016 and ADR 0018). 朗讀 uses the Google model of ADR 0012, and it does not work when that model is not in the list.
- **The money comes from the router of the teacher.** So only a message of the student, a 網頁提問 or another action of the user starts a call. One reply has at most 10 rounds of tools. Then the agent says that it stopped. In the chat, the student can ask it to go on. After a 網頁提問, nobody can. The number is an estimate.

### The tools

- **The window of an agent has three groups of tools:**

| Group | Tools | New agent |
|---|---|---|
| 我的工具 | one switch for all of them | on |
| 這台電腦 | read and write files, run commands | off |
| vans-mcp | each tool that VCStage knows, one by one | off |

- **A tool that is on runs without a question.** VCStage shows no 允許 or 拒絕. For PEAS, this takes away the question that VansPod asks before it runs a 我的工具, except during Auto Approval (ADR 0006). Vans decided this on 2026-12-25.
- **The student sees a warning when they tick a tool of 這台電腦,** and also for mail, Discord, the calendar and Google Tasks. The warning for commands says that a command can delete files outside the project and read `.env`, and that the student takes this risk.
- **On each computer, an agent can use 這台電腦 only after the student agreed to its warning there.** The student agrees one time for each agent. After that, the tools run without a question. The agreement is also only for this place of the project folder: after a move or in a copy, VCStage asks again. It is not in git. The ticks come with git, and the Coding Agent is technically able to change them. Without this rule, an agent could run commands for a student who never saw the warning.
- **The file tools work only in the project folder, and they refuse a file with secrets,** such as `.env`. The list of these files follows the Secret File of VansPod. The file tools also refuse all of `.vcstage/`, because the linked key and the chats are there. This limit does not apply to commands.
- **A command has a time limit.** When it passes, VCStage ends the command and the programs that it started, and the agent goes on.
- **A 網頁提問 can never use 這台電腦.** Its text can come from other people. It can use 我的工具 and the ticked tools of vans-mcp.
- **我的工具 goes through the tool port of VCStage (ADR 0006), with `list_my_tools` and `use_my_tool`.** VCStage gives the address and the code directly to PEAS. They are in no additional file. VansPod takes no part. The 授權 step does not show this connection. VCStage explains it only when it does not work.
- **VCStage leaves out the file, command and 我的工具 tools of vans-mcp,** because the first two groups have them. A new tool of vans-mcp appears only after an update of VCStage.
- **An image that the agent makes with `generate_image` of vans-mcp goes into `stage/images/`,** so a page can show it. Such a new image does not reload the stage.
- **The ticks and the model are in git, next to the Agent 設定.** This differs from ADR 0013, where the platform holds them. Here there is no platform. So the Coding Agent is technically able to change these files. The vcstage skill tells it not to: only the student changes the ticks and the model, in the window of the agent, because the warnings show only there. There is one exception: when the file is broken or has a merge conflict, the Coding Agent asks the student which choices to keep. Then it repairs only the broken part and turns on no additional tool.

## Considered options

- **Each agent has its own source.** Rejected: the login, the key and the tools would need two sets of screens at the same time.
- **Files and commands through vans-mcp and VansPod.** Rejected by Vans: the student would have to open VansPod.
- **A question before each tool, with 「先都允許」.** Rejected by Vans on 2026-12-25: tools must simply work. The cost is that a mistake of the agent has an effect at once.
- **A field for the 課堂金鑰.** Rejected by Vans: the invite code is enough.
- **The key in `.env` also for the PEAS agent and vans-mcp.** Rejected by Vans on 2026-12-25: MCP always goes through the 授權. So there is one way, and one place to repair it.
- **Always `vcr-auto`.** Rejected: the router refuses it when the teacher chose 學生自選.
- **PEAS in the process of VCStage.** Not possible with the package versions of 2026-12-25.

## Consequences

- After the class session, the 課堂金鑰 stops, and so do the PEAS agents. The student cannot use them at home.
- On another computer, the old chats are missing. On a school computer that resets itself, they are gone after the reset.
- A command can read `.env` and the linked key, and it can change each file that the student can change. The limits of the file tools do not stop this.
- Text from a web page, a file or a chat message can make the agent use a ticked tool. Nobody confirms it first.
- When the prompt log of the class session is on, the teacher can read the chats. `peas-agent-core` uses the Responses API by default, and for this API the router does not store the results of tools in a normal call now. But the call that makes the summary of a long chat contains them, and an answer of the agent can repeat them. The screen says that the teacher can possibly read the chats and the contents of files. `SETUP.md` also names the results of commands.
- Classmates who see the stage through `--host` can also see `stage/images/`.
- The router page says that VCStage registered itself and that its name is not checked. Only a change of the router could remove this note. Vans decided not to change it now.
- On 2026-12-25 we registered at the live router and reached its page for the invite code. The router's own tests of the steps after that passed with a fake student (comment 11358 on VC-553). Later on that day, a hands-on test used the live router with a user who was already signed in there. That user linked without the invite code. The choice of PEAS, a new agent, 連結, one reply and 撤銷 all worked (comment 11433 on VC-553). That test did not try the step where a student types the invite code.
