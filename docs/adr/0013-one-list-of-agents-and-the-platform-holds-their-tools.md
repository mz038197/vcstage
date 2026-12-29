# One list of agents, and the platform holds their tools and their model

Status: proposed (VC-503). It amends ADR 0010. Vans agreed to the design on 2026-12-23 from a prototype. The final text is not agreed yet. ADR 0014 amends it: for PEAS, the project holds the tools and the model.

Before this decision, step 2 of the 連線設定 had two lists: 「這個專案在用」 and 「Space 裡其他的」. The first one also had agents of this project that no page used. Students did not understand the difference. An agent that was made somewhere else could only be used, so a group could not give it a tool from VCStage. Vans asked on 2026-12-23 for one list of all agents of the Space, in which each agent shows its state and can get its tools and its provider.

## The decision

### The list

- **One list shows all agents of the Space that the account can see.** A row is one line: a light, the name, the number of pages when a page uses the agent, and one button. Agents with the same name also show their number. A click on the name opens a window with the rest.
- **The light shows the Agent 狀態, and the button is the next step.** The row has no text for the state:

| Agent 狀態 | Light | Button |
|---|---|---|
| 正常 | green, does not move | 和它聊 |
| 失敗 | red, breathes: its glow slowly gets brighter and darker | 查看: the window says what is wrong and how to repair it |
| 還沒好 | gray, no glow | 查看: the window has the last step |

- **Only the red light moves in this list.** A Space can have more than ten agents, and the student must find the broken one. In step 3 (VC-498), the green light also breathes. When the computer asks for less motion, no light moves.
- **The color is not the only sign.** The tooltip and the text for a screen reader say the state. The window shows the light with the word next to it.
- **An Agent 設定 that changed and is not sent yet does not change the light.** The change alone does not stop the chat, so an agent that can chat keeps its green light. The window says that the change is not sent. The same rule applies to 平台上改過了, 上次沒有更新成功 and 還沒接上工具, and to an agent that this project made and that is on the platform but not in the agent 名單 (還沒接上). For the last one, the window says that the pages cannot find the agent yet.
- **When somebody must repair something, the light is red, also when the agent could still chat.** This applies to an Agent 設定 that is broken or gone, to a broken 建立記錄, and to a number that belongs to another agent on the platform. It also applies when an agent from somewhere else has another name on the platform than before. The student must first say if it is the same agent. A provider or a model that is gone also gives a red light, also when the health check finds no problem. When 建立 or 刪除 stopped in the middle, this has priority over a broken or missing Agent 設定. The light is then gray until the student continues it, but a bad health check still makes it red. A 更新 that stopped does not have this priority.
- **When the platform does not answer, the list shows no lights.** One sentence above the list says that VCStage cannot read the agents now. Each row then has the button 查看, and the title says only how many agents the list shows. When the platform answers, but not for one agent, only the row of that agent has no light. Its button is 查看, and the window says that VCStage cannot read it now.
- **The student can fold the list, and the browser remembers it.** The title of a folded list still says how many agents there are and, when the platform answers, how many have 失敗.
- **The place of a row does not depend on its state or on the pages.** The order is the number on the platform. There are two exceptions: the rows of the next point, and agents whose number VCStage cannot find out, which come last.
- **Something that the project needs, and that is not in the Space, comes first.** Examples are an Agent 設定 that is not sent yet, an agent that is gone, and a name in a page that nobody has. Without these rows, the student cannot find or repair them in the 連線設定.
- **The list does not check the health of the agents.** The health check of the platform needs one request for each agent. VCStage does it when the window opens, before and after a save, and before it prepares an agent for the chat. It also does it before and after it connects the first tools. For a new agent, it checks only after it connects them. Then it corrects the row. The list knows without the window that a provider is gone only for the agents of the project. For all other agents, and for a model that is gone, the window finds it.

### The window

- **The window of an agent in the Space has two columns.** The left one is about the agent: its name, its Agent 狀態, its purpose, what is wrong, and the pages that use it. For an `llm` agent, the right one has the model and the tools, and the agents in it when it has some. For another type, it names the agents in it when VCStage can find them. If not, it sends the student to Agent Builder.
- **Some windows have no right column.** This applies to something that is not in the Space, and to an agent that VCStage cannot read now. It also applies to the row of an agent that VCStage made only in part, unless this agent replaces one that is still on the platform. VCStage knows this only on the computer and with the account that started the work. An agent from somewhere else that has another name than before has no right column until the student says that it is the same one.

### Tools and provider

- **Each `llm` agent of the Space can get other tools and another provider, also when this project did not make it.** This has conditions. The account must be able to read the agent, and for another provider also the providers. When VCStage made an agent only in part, it must first finish it. VCStage knows this only on the computer and with the account that started the work. It must understand the settings that the student changes. When an agent from somewhere else has another name than before, the student must first say that it is the same one. Members of one group can change the agents of each other when the platform gives their account the right. VCStage does not warn about this. Vans decided this on 2026-12-23. VCStage also does not ask 和組員用同一個 or 建立自己的 for this change.
- **VCStage changes the name, the purpose and the personality of an agent only with a 建立記錄.** This rule of ADR 0010 stays. A delete of an agent from somewhere else needs no 建立記錄 (VC-776, ADR 0010). A delete of an agent of this project still needs it.
- **The platform holds the tools and the model. The project does not.** The line `工具` of the Agent 設定 counts only when VCStage makes the agent, or when it connects these first tools later. A later 送出 does not change the tools, and VCStage does not count other tools on the platform as a difference. When VCStage could not connect these first tools, 接上工具 stays possible until they are connected, or until the student saves other tools in the window. It also ends when the agent has vans-mcp and the platform does not say with which tools.
- **The student ticks single tools of each MCP 工具 of the Space.** VCStage does not show the API tools of the agent, and it keeps them. For vans-mcp, one small line says that its calendar, mail and Discord tools do not ask the student first.
- **Each group of tools is folded when the window opens (VC-776).** The title says how many tools are ticked, or that the platform does not say it. A group with a problem is open. To fold a group changes no tick.
- **In the window of an agent, each tool of vans-mcp has its English name (VC-776).** This is the name that vans-mcp gives. A tool that VCStage knows, and that the server lists now, also has a short Chinese text. With Agent Builder, a ticked tool that nobody can read now has 「現在讀不到」 instead. The PEAS window always shows the Chinese text. VCStage has one list of the Chinese texts for Agent Builder and PEAS. A tool that is not in this list, or that is of another MCP, has the first line of the text of the platform, up to 60 characters, if there is one. The model still gets the English texts of vans-mcp-server.
- **The student chooses a provider that the Space has, and one of its models, or the default of the Space.** The student types the name of a model only when VCStage cannot read the models. The student never types an address or a key.
- **The key of a provider stays in the back end.** The platform gives the key in the same answer as the models (API document v1.2.2, Ch.13). VCStage takes only the number, the name, the type and the models from this answer.

### Save

- **VCStage sends only what the student changed: the tools, or the provider together with the model.** All other settings stay, also the ones that VCStage does not know. When a save makes other settings disappear, VCStage puts the old settings back, and it sends these other settings too.
- **After a save with an unknown end, only the same window repairs it.** The answer of the platform can get lost, or the login can end, so that VCStage does not know the result. VCStage can also fail to put the old settings back. In each of these cases, VCStage remembers the save. The student can press 儲存 again in that window, within 10 minutes after the window read the agent. VCStage then first looks at the result. When something is missing, or the agent cannot chat any more, it puts the old settings back. The change of the student then goes away too. VCStage does not do this when the platform has tools or a model that the agent did not have before the save and that the save did not send. It cannot see a new field in the tool settings, for example the 人工確認, as the change of another person. It also cannot see it when the platform does not say any more which tools an MCP has. Each other window puts nothing back, because a member of the group can have removed it. It says which old settings are missing, when it opens or before it saves. When VCStage could not put the old settings back, and the ticks or the model are still different, the window also says what was different before. After such a failure, the window opens the agent again, so it counts as another window. It stays the same window when the login ended, or when it cannot open the agent. VCStage remembers the save only for the same account, and only the last such save of the agent. It forgets the save at the latest when it stops or when a later save works.
- **VCStage reads the agent again before it saves.** When somebody changed the ticks, the provider or the model after the window opened, it saves nothing and shows both versions. It also saves nothing the first time when it must say that old settings are missing or different, and the window did not say it yet. If the platform already has what the student wants, there is nothing to choose. If the change of the student is not possible any more, the window says so.
- **When the agent could chat before and cannot chat after the change, VCStage puts the old settings back.** When the health check gave no answer before the save, VCStage acts as if the agent could chat.
- **VCStage does not guess.** When the platform does not say which tools of an MCP 工具 the agent has, VCStage says so. It keeps that part until the student ticks something there. A tool that this account cannot read stays ticked.
- **Only the student chooses other tools or another provider, in the window.** The Coding Agent has no command for it. For the tools, its command `send` can only connect the first ones.

## Considered options

- **Keep the ticks in the Agent 設定.** Rejected: an agent from somewhere else has no Agent 設定, so there would be two rules. Two places can also disagree, and the next 送出 could bring back a tool that the student took away.
- **Only green and red.** Not chosen: an agent that is not ready yet is not broken, and red would say that it is. Vans first asked for green and red, and agreed to gray on 2026-12-23.
- **A tag with a word in each row.** Rejected: Vans wanted step 2 to look like step 3, which uses lights.
- **All green lights breathe, as in step 3.** Rejected: many lights that move hide the red one.
- **The window as one long page, or with tabs.** Not chosen: Vans chose two columns from the prototype.
- **Check the health of all agents when the list opens.** Rejected: a Space with 60 agents needs 60 more requests.
- **Let the student add a provider.** Rejected: the student would need an address, a key, or both. The teacher adds the providers.

## Consequences

- The ticks and the model are not in git. When VCStage makes the agent again, for example in another Space, it gets only the first tools of its Agent 設定 and the default model. The student must choose the rest again.
- A row can be green and change to red when the window opens.
- Red and gray rows have the same button. A student who does not see the difference between the colors needs the tooltip, the glow or the window.
- With more than 7 agents, or in a low window, the list shows only some rows at one time. A red light below them is visible only after the student scrolls. The title still counts it.
- An agent with its own model does not follow the default of the Space any more.
- An agent that is not of the type `llm` consists of other agents. It has no tools and no provider of its own. The window names the agents in it when VCStage can find them. If not, it sends the student to Agent Builder.
- VCStage sees only the pages of this project. It cannot say if another project uses the agent.

These points are not confirmed on the real platform (1.5.3):

- The account of a student can read the providers and their models.
- `PUT` with `null` for `provider_id` and `model_name` gives an agent the default of the Space again. If the platform refuses this, VCStage says so and changes nothing.
- The format of the tools, and what `PUT` does with them (`docs/design/make-agent.md`, section 13).
