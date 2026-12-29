# The agents of a project: made here or connected, and the pages say which ones are in use

Status: proposed (VC-369). The details are in `docs/design/make-agent.md`. It amends ADR 0008 and ADR 0009. ADR 0013 (proposed) amends the list of the agents, the tools, the model, and which agents VCStage may change. ADR 0014 amends it for PEAS: what a save and a delete do, and which agents can work. VC-776 changes which agents the student can delete. ADR 0024 (proposed) lets an agent make agents, and delete the ones that an agent made. ADR 0025 (proposed) lets a page take the name of an agent from a list, so the page does not always write it.

A student says to the Coding Agent: "Make me a pirate shopkeeper that also writes down snack orders." Before this decision, the student had to make that agent on the Agent Builder web page. Then the student had to tick it in a list. With this decision the agent is a file in the project, and VCStage makes the agent and its App on the platform from that file. An agent that already exists in the Space can be connected. There is no list to tick.

Vans decided these points on 2026-12-21 (VC-369):

- The Coding Agent can make an agent directly. The student can also press a button.
- The text that describes one agent is called Agent 設定. The screen on the right had this name before, and is now called 連線設定.
- A new agent gets only 我的工具. The student can turn on the other tools.
- When the platform and the project differ, VCStage stops and the student chooses.
- VCStage can delete an agent on the platform. The Coding Agent can ask for it, and the student has a button. In both cases a window opens, and only the student can confirm. (ADR 0024 makes an exception: an agent can delete an agent that an agent made. Then VansPod asks, but not during its automatic permission, and no window of VCStage opens.)
- Students of one group are in one Space, and they can update the agents of each other.
- The part Agent 設定 lists all agents of the Space: first the ones that this project uses, with their pages, then the others, which are closed most of the time. An agent is in use when a page is connected to it. (ADR 0013 changes this to one list.)
- The student makes an agent with a button. Or the Coding Agent makes one, or connects one of the Space, when a page needs it.
- The stage and the area above it show nothing about agents. That space belongs to the student.
- The chat on the right shows who the student talks to, and the student can change it. Each agent has its own chats. This does not change the agents of the pages. The Coding Agent always writes the name of the agent in a page. (ADR 0025 changes this for a name that comes from the agent 清單.)
- VCStage takes care of the App, and the student does not see this word. When an agent has no App, VCStage asks the student before it makes one.
- 儲存 updates the agent on the platform at once.
- The student can change and delete only the agents that this project made. All others can only be used here. (ADR 0013 changes this for the tools and the provider. On 2026-12-29 Vans changed it for the delete, VC-776: the student can also delete an agent from somewhere else, when the account can read and delete it and the checks under Delete pass.)
- When two agents have the same name, VCStage shows who made them or their numbers. After a new name, it says how many pages must change, and the Coding Agent helps.
- Before a delete, VCStage says that other projects can use the agent too, and that it cannot see them.
- 我的工具 belong to the project. When another project uses the same agent, the agent can chat but does not have these tools there, and the screen says so.

All other points below are proposals.

## The decision

### The files

- **An agent is "made here" when the project has its 建立記錄.** When the project has none for the current Space, the copy in `.vcstage/made-agents.json` on this computer counts. All other agents are only connected: they have a name in the 名單 and nothing else.
- **One Agent 設定 is one text file, `agents/<file name>.md`, in git.** The first lines hold the name, the purpose and the tools. The text below them is the personality, as the agent gets it. A broken file stops only its own agent.
- **VCStage keeps a 建立記錄 next to it, `agents/<file name>.record.json`, in git.** It holds the ids of the Space, the agent and the App, the name on the platform, and what VCStage sent last. It holds no account and no address of the platform.
- **The agent 名單 says which agent a name means.** VCStage writes an agent into `agents.json` when it makes or connects it. The list can be empty. It also keeps the older names of an agent, so a page with an old name still works until somebody changes the page. When another agent wants that old name and a page still writes it, the student decides.

### Which page uses which agent

- **The files of the pages decide this, and VCStage stores no copy.** It reads the `agent.ask` calls in `stage/` again after each change, and it does not run them. So a deleted or renamed page is right at once.
- **The files and the 名單 answer two questions, so neither overwrites the other.** The files say who is in use. The 名單 says who a name is. A name in a page that is not in the 名單 gets its own line with a next step.
- **When VCStage cannot read a name, for example because the page builds it, it says so.** It never removes or deletes something because it found no page.
- **An agent that was made here but has no page yet stays in the upper list,** below the others. When it has a problem, it goes to the top. (ADR 0013 replaces this order.)
- **A page with no name still asks the 預設 agent of the 名單.** So old pages keep working. When VCStage writes the first 名單 together with an agent, this agent becomes the 預設 agent. When the student chose a Space before that, the 名單 is empty and has no 預設 agent. After the delete of the 預設 agent, and after 重新建立名單, there is also none. In these cases the student chooses one.

### The chat on the right

- **The chat has its own choice, in `.vcstage/chat.json`, not in git.** It counts only for the same account and the same Space. The student cannot change it during a reply, as with the Sessions today.
- **VCStage does not change the 聊天對象 by itself.** When the agent is gone, the chat says so and the student chooses. There is one exception: after 重新建立 or 建立新的, the chat goes on with the new agent. The student made it in the place of the old one. This happens only when the old one was the 聊天對象.
- **The connection state, the test in step 4 and 測試連線 use the 聊天對象,** because this is the agent that the student sees.

### An agent from somewhere else

- **To connect an agent that has an App changes only `agents.json`.** In an old project, VCStage then also empties the Space and the App in `.env`. The Coding Agent finds it with `list` and connects it with `use`. It asks the student in its own chat before that. VCStage opens a window only when the student must choose: the agent has no App, the name is taken, no Space is chosen, or the old agent of an older project is gone.
- **One App for one agent.** VCStage looks for an App of the agent before it asks the student to make one. So the members of a group and other projects share it. VCStage writes the number into `agents.json`. When only the chat uses the agent, VCStage writes it into `.vcstage/chat.json`. A project that only connected the agent never deletes this App later. There is one exception: when two members make one at the same moment, VCStage deletes the App that it made in this step. It does so only when another App has the agent, and its own App never got the agent or has no Session.

### Which agent on the platform VCStage may change

- **VCStage finds an agent by the id in the 建立記錄, never by its name.** Before each change it also compares the name on the platform. The name has the file name and 8 random characters, for example `pirate_shop_k3f9a2c7`. So an id that belongs to another agent, for example on another platform, does not match. The Chinese name is in the description.
- **There is one exception, for a creation that stopped in the middle.** VCStage writes the random name to `.vcstage/` before it asks the platform. If no answer came, it looks for exactly this name, from the same account, with exactly the content that it sent.
- **VCStage changes only an agent with a 建立記錄.** When the project has none for the current Space, the copy in `.vcstage/made-agents.json` counts. The platform does not say who made an agent. So for all others VCStage has no button and no command that changes the agent. (ADR 0013 makes an exception for the tools and the provider. The student changes them in the window of the agent. VC-776 makes one for the delete.)
- **VCStage deletes an App, or gives a free App to an agent, only when the name proves that VCStage made the App.** The number is not enough, because an App of another person or another platform can have the same number. The 建立記錄 keeps the name of the App that VCStage made. When the student moves the agent into another App, the chat uses that App, and VCStage does not delete it. There are two exceptions. After a delete that failed, VCStage puts the agent back into the App that it had. For half-done 建立, 準備好 or 修好它, the number in `.vcstage/made-agents.json` is enough, because the platform gave this number when VCStage made the App. 刪除 always checks the name.
- **When this account changes an agent for the first time from this project folder, and did not make it there, the student chooses: 和組員用同一個 or 建立自己的.** To use the agent or to chat with it needs no choice. Before that choice, VCStage does not update or delete the agent. (With ADR 0013, a change of the tools or the provider in the window of the agent needs no choice. 接上工具 still needs it.) The choice stays in `.vcstage/`, with the account and the path of the folder. So a copied project and another account ask again. For a delete, the choice is only to continue or to stop. When the project uses another Space than the 建立記錄, VCStage makes a new agent and does not ask. If this project folder already made or shared one in that Space, VCStage uses that one again. This works with one Space for a class, for a group or for each student.
- **An update changes only what the Agent 設定 holds.** That is the description, the personality and the tools that VCStage added. (With ADR 0013, an update changes the tools only to connect the first tools, when that is not done yet.) The model and all other settings and tools of the student stay.

### Edit and save

- **儲存 writes the file first, and then updates the platform.** So the text of the student is safe when the platform does not answer. The line of the agent then says that the update is not done, with 再試一次. (With ADR 0013, the window of the agent says this, and the line shows only the light.)
- **The form does not overwrite the work of the Coding Agent.** When the file changed after the student opened the form, VCStage saves nothing and shows both versions. The text of the student stays.
- **The button shows a preview when the student did not just write the content,** for example after the Coding Agent changed the file. It also shows one before VCStage makes the agent in another Space.

### Who can start it, and who decides

- **VCStage does the work, because only its memory has the login.** The Coding Agent runs `uv run --no-sync python -m shell.agent send pirate_shop`. The command asks the running VCStage.
- **One more port, always on `127.0.0.1`, has two kinds of entries.** The 確認視窗 and the form are pages of this port, in a frame over VCStage. An entry that can change something needs the `Origin` of this page, as in ADR 0009. The command entries need the code from `.vcstage/agent.key`, and refuse each request with an `Origin`, as in ADR 0006. So a page on the stage can use neither. It can make the window open, but it cannot answer it.
- **A 網頁提問 can only make a hint appear, and only on the right.** When a 網頁提問 names an agent that does not work, the page gets one short text. The right side shows the reason and the next step. Another computer gets the text of ADR 0007 and no hint. VCStage makes nothing by itself, and it does not ask the question again.
- **The command makes and updates, but it never chooses for the student.** When there is something to choose, or the tools change to 「vans-mcp 全部」, it does not send that change and VCStage opens the 確認視窗. (With ADR 0013, the point about 「vans-mcp 全部」 is only for the first tools.) `delete` always only opens it.
- **VCStage compares three versions before it sends:** the file, what it sent last, and the platform now. If somebody changed the platform, the student sees both sides and chooses 用專案的, 用平台的 or 取消. (With ADR 0013, other tools on the platform do not count as a difference.)

### The model

- **A new agent has no model of its own. It uses the default model of the Space when it runs.** So when the teacher changes the default, all these agents change with it. An update never sends a model, so it does not change a model that the student chose on the platform, or in the window of the agent (ADR 0013). There is one fallback: when the platform refuses the agent that VCStage makes now, VCStage writes the default model of the Space into it and tries one more time.
- **VCStage makes no agent when the Space has no default model, or when it cannot find that out.** Without this check, VCStage could leave an agent on the platform that cannot chat. An update stops only when the agent has no model and the Space has no default.

### The tools

- **A new agent gets only `list_my_tools` and `use_my_tool`.** This is 我的工具, the default. VCStage adds them last, and only when this account can see them in the tool list. Without them the agent can still chat, and VCStage says what is missing. If the agent does not work after that, VCStage puts the old tools back. The student can change the line 工具 to `vans-mcp 全部`. (With ADR 0013, this line counts only for the first tools. After that, the student ticks the tools in the window of the agent.)
- **VCStage does not turn on the confirmation of the platform for these tools.** A 網頁提問 cannot answer such a confirmation (`docs/design/page-question.md`, section 7). VansPod has its own question for tools that run on the computer, with its own rules (VansPod ADR 0013, 0014 and 0016).

### When the platform does something else

- **VCStage reads the agent again after each change and compares.** When the platform kept something else, VCStage says what is different.
- **An error of the platform is visible.** The student sees one plain sentence and the next step, and can open the status code, the text of the platform and the step. VCStage first removes tokens, passwords, keys and email addresses. VCStage does not send these details to a page. But the stage and VCStage have one origin (ADR 0009). So the code of a page on this computer can read them from `GET /api/project-agents`.

### Delete

- **The student can also delete an agent that this project did not make (VC-776).** The window of the agent has the button when VCStage could read the agent. When the agent has another name than before, the student must first say that it is the same one. After a delete that stopped in the middle, the window has 繼續刪除, and 接回去 while the agent still exists. The student confirms one time and types no name. The window says that this project did not make the agent, and that others can use it. VCStage finds the agent by its number. After the press, it compares the name on the platform with the name in the window. It does not ask 和組員用同一個. The Coding Agent has no command for this.
- **The platform decides if the account may delete the agent.** VCStage does not know it before. When the platform refuses, VCStage says so in plain words, with the next step. If VCStage took the agent out of its App before that, it tries to put the agent back. If it cannot, it says that instead, and the student chooses 繼續刪除 or 接回去.
- **VCStage stops when it is not sure.** It stops when the App has another agent, when another App or agent uses this agent, or when it cannot find that out.
- **VCStage deletes the App only when it is certain that it made the App.** If not, the App stays with its chats, and VCStage tells the student that the 聊天項目 stays in Agent Builder. The same rule applies to an App that an interrupted 修好它 made.
- **The order is: take the agent out of the App, delete the agent, delete the App.** The platform refuses to delete an agent that an App still uses (Ch.12). If the agent cannot be deleted, VCStage puts it back into the App. After a break, VCStage continues from where it stopped.
- **The App of an agent from somewhere else stays.** No 建立記錄 says that VCStage made it. There is one exception: the App of an interrupted 準備好 of this project.
- **The Agent 設定 stays.** So the student can make the agent again. The old chats may not come back. (With ADR 0024, it moves to `.vcstage/previous-agents/` when an agent deletes the agent.)

## Considered options

- **Keep the ticks, next to the list of the pages.** Rejected: Vans decided on 2026-12-21 that there are no ticks. Two lists would also not agree with each other.
- **Write the used agents into `agents.json` after each scan.** Rejected: the file would change in git after each change of a page, and a scan error could take an agent away.
- **Find the agents of a page while the page asks.** Rejected: VCStage would know an agent only after a click.
- **The chat uses the 預設 agent of `agents.json`.** Rejected: then another chat partner would change the pages that write no name, and it would be in git for the whole group.
- **Change the pages by itself after a new name.** Rejected: a page can use the same word as normal text. The student sees which pages change, and the Coding Agent does it.
- **Copy an agent from somewhere else into the project.** Not chosen: the text can belong to another person, and the student can ask for a new agent.
- **A form in the right column.** Rejected for the reason in ADR 0009: the stage and the shell have one origin.
- **Make an App for each project.** Rejected: the Space would fill with Apps for the same agent.
- **The Coding Agent writes the file and only the student sends it.** Rejected: Vans decided on 2026-12-21 that the Coding Agent can also do it.
- **All agents in one JSON file, or the personality in `agents.json`.** Rejected: a long personality is one line in JSON, and one wrong comma stops every agent.
- **Find the agent by its name on the platform.** Rejected: another person can have an agent with the same name. VCStage must not change it.
- **A mark of the account in git, so that only its owner can update an agent.** Rejected: members of one group can update the agents of each other. A mark can also show who made the agent.
- **No question for a copied project.** Rejected: everybody who gets an example project would update the same agent. A question at each send was rejected too: students would stop reading it.
- **The command signs in by itself.** Rejected: the password would be in a file or in the command.
- **A stdio tool in `.mcp.json` for the Coding Agent.** Not chosen: the command works in every Coding Agent that can run a command, as `db` does (ADR 0004).
- **The buttons that change the platform on the web port 8790.** Rejected for the reason in ADR 0009: the stage and the shell have one origin.
- **The entries on the port of the 我的工具 page.** Rejected: that page changes no agent on the platform and has no code. Two small ports are easier to check than one with three sets of rules.
- **The name of the file and the platform name are the same.** Rejected: an agent name can exist only one time in a Space (Ch.12), so two groups in one Space could not both make `pirate_shop`.
- **Overwrite the platform, because the project is in git.** Rejected: the student loses work that is only on the platform. Vans decided on 2026-12-21 that VCStage stops.
- **Write the default model of the Space into each new agent.** Rejected: when the teacher changes the default, each old agent keeps the old model. When the teacher removes the provider of that model, those agents stop (Ch.13). We used this way on 2026-12-21, and it worked. The platform document allows an agent without a model (Ch.12), but we have not tried it. So this option is the fallback.
- **Give all tools of vans-mcp to each new agent.** Rejected: Vans decided on 2026-12-21 that a new agent gets only 我的工具. VansPod does not ask before a calendar, mail or Discord tool, because these tools do not run on the computer.
- **Merge the two sides.** Rejected: a merged personality can say two opposite things, and the student did not read it.
- **Take the agent only out of the agent 名單, and never delete.** Rejected: Vans decided on 2026-12-21 that delete is part of this feature.

- **Type the name before the delete of an agent from somewhere else.** Rejected: Vans decided on 2026-12-29 that one confirmation is enough.

## Consequences

- A student can delete the agent of the teacher or of another group in the same Space, when the platform gives the account the right and the checks of VCStage pass. VCStage cannot bring it back. Vans knows this (VC-776).
- The teacher must add a provider to each new Space and choose its default model. Before that, nobody can make an agent there from a project.
- VCStage opens four ports: the stage, the tool port, the 我的工具 page and this one. Only the stage follows `--host`.
- VCStage reads the agents and the Apps of the Space when the student opens the 連線設定 or the menu 和誰聊. The command `list` also reads both. The command `status` reads the Apps and only the agents of this project. There is no update in the background.
- An account that cannot list the agents sees only the ones that can chat already.
- An older VCStage cannot read a 名單 that is empty or has no 預設 agent. The members of a group must update together.
- The student commits `agents/` and `agents.json` together. When two members of a group make the same agent before a pull, git shows a conflict in the 建立記錄. VCStage then sends and deletes nothing for this agent until somebody repairs the file.
- 建立自己的 changes the 建立記錄 in git. After the commit, the other members of the group use the new agent too.
- The chats of an agent belong to its App. A new App starts without old chats. VCStage keeps no copy (ADR 0002).
- An agent that VCStage makes does not get the vcstage skill, because the platform documents show no API for it. It can chat and use 我的工具. With `vans-mcp 全部` it can also change project files, but it does not know the rules of the skill.

What VCStage cannot do:

- **It cannot fully stop other programs on the same computer.** The rules of VCStage stop web pages and mistakes.
- **It cannot decide for the student.** The 確認視窗 shows the name of the agent and what will change. The student must read it first, and then press a button.
- **It cannot tell who runs the command.** Each agent that can run a command on this computer can run it.
- **It cannot lock an agent on the platform.** VCStage reads the platform again directly before each change. Two changes at the same moment can still overwrite each other.
- **It cannot control changes on the platform web page.** A person with the rights there can change or delete the agent. VCStage finds this only when it looks.
- **It cannot find each page that uses an agent.** A page can build the name while it runs. VCStage then says that it cannot tell. It sees only the pages of this project.
- **It cannot know that a member of the group chats with an agent now.** A delete stops only when this computer uses the agent.

On 2026-12-21 we made an agent and an App through the API of platform 1.5.3, put the agent into the App, asked it a question, updated its personality and deleted both. All of it worked. We wrote the default model of the Space into the agent, and the update did not change it. We did not try an agent without a model, and we did not try to add an MCP 工具. The account of the test saw all agents of its Space. We did not try to make an App for the agent of another person. These points are not confirmed on the real platform. Vans tries the finished feature there. The design document lists each point (section 13), and VCStage uses a way that is safe with both results.
