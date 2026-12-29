# VCStage

A student project template: the student builds a page on the stage, and the student's
agent helps by chat. The agent comes from Agent Builder or from PEAS.

## Language

**Session**:
One conversation between the student and the student's agent. The agent remembers what was said in it. The Agent Builder platform keeps the Sessions of a Remote Agent. This computer keeps the Sessions of a PEAS agent, and there a summary can take the place of the oldest part for the model. The student still sees the messages that the summary replaces. A message whose reply failed or was stopped can be missing when the student opens the Session again.
_Avoid_: 對話檔, session file, chat

**對話記錄** (chat history):
The messages of one Session as the student sees them: only the student's text with its 圖片, and the agent's text. When the student sends only 圖片, the text is 「請看這張圖片。」 from VCStage.
_Avoid_: log, transcript, events

**圖片** (image):
A picture that goes to the agent with a message in the chat on the right, or with a 網頁提問, so that the agent can see it. In the chat it belongs to the Session. With a 網頁提問, VCStage does not keep it. A picture that an agent makes is not a 圖片.
_Avoid_: 附件 (other files cannot go along), 照片 (it can also be a screenshot), 參考資料 (the PEAS agents search the text of those files)

**agent 動態** (agent activity):
One short line that tells what the Remote Agent does now while it replies, such as 思考中 or 正在使用：登記點心. It is never the agent's full thinking text, and it is not part of the 對話記錄.
_Avoid_: 思考過程, thinking, log

**停止** (stop):
The student ends a reply on the screen before the reply is done. The student's message stays in the Session, and the agent does not see the reply as an answer.
_Avoid_: 取消, cancel, 中斷

**對話清單** (Session list):
The Sessions of the student with the 聊天對象, newest first. A 網頁提問 is never in it.
_Avoid_: history list, 歷史紀錄

**授權** (authorization):
The student's consent that lets the agent use one MCP 工具 or API tool with the student's account. A Remote Agent gets it on the platform. For a PEAS agent, the student gives it for vans-mcp with 連結 in VCStage, on a page of the router that asks for the invite code of the teacher when it is necessary, and for Google and Discord separately: with a link of vans-mcp that goes to the page of Google, and on a page of vans-mcp for Discord.
_Avoid_: 連線, connection, login

**授權狀態** (authorization state):
Whether one authorization works now. The student sees a light, and its text is one of: 能用 (green: it works, or the tool needs none), 還沒連結 (gray: no authorization), 連結失效 (red: the authorization does not work), 無法使用 (red: the check failed, and nothing shows that the authorization is the cause), 無法確認 (gray: an authorization exists, but nobody could check it).
_Avoid_: 已授權 (it does not tell if the authorization works), 正常, 未授權, 授權失效, 工具故障, 已授權過 (the words before VC-498), 成功, 失敗, 已連結 (the light has no such text)

**連線狀態** (connection state):
Whether the student can chat with the Remote Agent now. The chip at the top of the chat shows it. One of: 已連線, 檢查連線中, 連不到 Agent Builder, agent 有問題, 無法確認 agent, 需要登入, 尚未設定, 還沒有 agent (there is no 聊天對象), 連不到本機程式, 不能在這台電腦聊天 (the browser did not open VCStage at the local address of its own computer). Only 已連線 means that the platform and the App of the 聊天對象 answered.
_Avoid_: 授權 (that is one tool, not the platform)

**MCP 工具** (MCP tool):
One MCP server that the agent can use. For a Remote Agent, it is in the student's Space. The platform calls it "MCP Server".
_Avoid_: MCP Server

**我的工具** (my tool):
One tool that the student owns in this project: one Python function that does one job, such as 登記點心. The Remote Agent, a PEAS agent and the Coding Agent can use it, and so can the AI of a 即時通話 when the page names the tool. It runs only on the student's computer.
_Avoid_: MCP 工具 (that is a whole MCP server on the platform), Local Tool (that is a tool of VansPod), 內建工具 (VCStage brings those), 外掛, plugin

**內建工具** (built-in tool):
A tool that VCStage itself brings for the Remote Agents. There are two: 建立 agent and 刪除 agent. Each Remote Agent that has 我的工具 gets them, and the student switches nothing on. A 我的工具 with the same English name takes the place of one. VansPod asks before they run, but not during its automatic permission, as for a 我的工具.
_Avoid_: 我的工具 (the student owns those), 系統工具, Local Tool (that is a tool of VansPod)

**試用** (try-out):
One run of a 我的工具 that the student starts on the 我的工具 page, with values that the student fills in. No agent takes part. It is a real run, so it can change the student's data.
_Avoid_: 測試, 預覽, preview, dry run

**上一版** (previous version):
The program of a 我的工具 that the last save or restore on the 我的工具 page replaced. A program that cannot be used does not become the 上一版: after a save, the older 上一版 stays. Each tool has at most one. A change by the Coding Agent makes no 上一版.
_Avoid_: 備份, backup, 歷史版本

**工具連線** (tool connection):
What VCStage last saw of the path from VansPod to the 我的工具 of this project. When this VCStage gives the tools to VansPod, it starts as 還沒接通 at each start, and a failed test sets it back. A test that gives no result does not set it back. One of: 已接通, 還沒接通, 沒有啟動 (this VCStage does not give the tools to VansPod). 已接通 tells about the last time, not about this moment.
_Avoid_: 連線狀態 (that is the chat with the Remote Agent), 授權狀態

**Remote Agent**:
An agent of the student in Agent Builder. The student makes it on the platform web page, or in a project with an Agent 設定. Another Remote Agent can also make it, with a 內建工具. One project can use several, and several projects can use the same one. It runs on the platform, and it reaches the student's computer only through the Local Tools of vans-mcp-server and VansPod.
_Avoid_: 平台 agent, App Agent, 你的 agent, AI ①

**agent 來源** (agent source):
Where the agents of one project run: Agent Builder or PEAS. A project uses one at a time, and Agent Builder is the default. The agents and the Sessions of the other one stay.
_Avoid_: 模式, 平台 (only Agent Builder is one), provider (that is a model service)

**PEAS agent**:
An agent of the project that runs on the student's computer, made from an Agent 設定. It uses a model through the router with the 課堂金鑰. When the agent 來源 is PEAS, it takes the place of the Remote Agent in the terms of this glossary, with two exceptions. The 連線狀態 can also be 還沒連結, 要重新連結 or 無法確認 router. The first 聊天對象 is the first agent that works, not the 預設 agent. The parts of a term about the platform, the App, the Space or VansPod are only for Agent Builder.
_Avoid_: 本機 agent (its model is not on the computer), Remote Agent, Coding Agent

**這台電腦** (this computer):
The tools of a PEAS agent that read and write files of the project or run commands. The student ticks them for each agent, and agrees to their warning one time for each agent on each computer. A project folder that moved needs a new agreement. A 網頁提問 cannot use them. The reading of a Skill or of the 參考資料 does not count as 這台電腦.
_Avoid_: 我的工具 (the student writes those), Local Tool (that is a tool of VansPod)

**Skill**:
A folder in `.peas/skills/` of the project with steps for one kind of job, such as the check of an order. Each PEAS agent of the project can use it, also in a 網頁提問, and the student switches nothing on. The student or the Coding Agent puts it there. It gives the agent no right to run a command. The skills in `.agents/skills/` are mainly for the Coding Agent, and a PEAS agent does not get them as Skills. The vcstage skill there also has rules for the other agents.
_Avoid_: 技能, 技能卷軸 (the word of peas-agent-skills), 我的工具 (that is a program), Agent 設定 (that says who the agent is), vcstage skill (that has the rules of VCStage for agents)

**參考資料** (reference file):
A file in `.peas/docs/` of the project that the PEAS agents search before they answer, such as the rules of a class. Each PEAS agent of the project can use it, also in a 網頁提問, and the student switches nothing on. The student or the Coding Agent puts it there. A PEAS agent only reads it with this.
_Avoid_: 資料 alone (that is mostly the rows of the database), 知識庫, RAG on the screen of the student, Skill (that has steps for one kind of job, and can have files for these steps)

**agent 名單** (agent list):
The names that the pages of this project can write, and the Remote Agent behind each name. It does not say which page uses an agent: that comes from the files of the pages. The student sees no list to tick. An agent made in the project gets its name and purpose from its Agent 設定. The list can be empty.
_Avoid_: agent 設定檔 (say Agent 設定 for the text that describes one agent), roster, App 清單, the agents in the Space (those are all agents there, also the ones that this project does not use), agent 清單 (that is what a page gets)

**agent 清單** (agents for a page):
The list that a page of the student gets from VCStage. For each agent it has the name, the purpose, and if an agent made it. It has only the agents that a page can ask, as far as the files of the project and of this computer say. So an agent that is gone only on the platform can still be in it. A page uses it when the agents come and go, or when a person chooses whom to ask. Then the files of the page do not say which agents it asks with a name from this list.
_Avoid_: agent 名單 (that belongs to the project, and a page does not read it), the list in the 連線設定 (that also has agents that no page can ask)

**連線設定** (connection settings):
The screen on the right in which the student chooses the agent 來源, logs in to Agent Builder, sees the agents, gives the 授權 and tests the 聊天對象. With PEAS there is no login. Before VC-369 its name was Agent 設定.
_Avoid_: Agent 設定 (that describes one agent), 設定畫面, 連線狀態 (that tells if the chat works now)

**Agent 設定** (agent description):
The text in the project that describes one agent: its name, its purpose, its first tools and its personality. The Coding Agent or the student writes it, or a Remote Agent that makes another agent. Both a Remote Agent and a PEAS agent can come from it. For a PEAS agent, a saved Agent 設定 counts at once, and the project holds its tools and its model. All that follows is only for a Remote Agent. The tools in it count only when VCStage makes the agent, or when it connects these first tools later. After that, the platform holds the tools. The part of the 連線設定 with this name is one list of all agents of the Space that the account can see. Things that the project needs and that are not in the Space come first. An agent that was made somewhere else has no Agent 設定 in this project. Before VC-369 this name meant the whole screen on the right, which is now 連線設定.
_Avoid_: agent 設定檔 (the old word for this text), 代理人設定, 角色卡, 連線設定 (that is the whole screen)

**送到 Agent Builder** (send):
Make the agent of an Agent 設定 on the platform, or update it there, and put it into the agent 名單. It happens when the student saves in VCStage, or when the Coding Agent asks for it. It also happens when a Remote Agent makes another agent. On the screen the buttons say 建立, 儲存 and 送出. 重新建立 and 建立新的 also do this.
_Avoid_: 發布, 上傳, 部署, 同步, deploy, sync

**送出狀態** (send state):
How an Agent 設定 compares with the agent on the platform. The three normal ones are 還沒送出, 有修改，還沒送出 (something other than VCStage changed the file) and 已經是最新. The screen writes no text for 已經是最新. The other ones say what is wrong, for example 平台上找不到.
_Avoid_: 連線狀態 (that is the chat with the Remote Agent), 授權狀態

**Agent 狀態** (agent state):
What the 連線設定 says about one agent in its list: 正常 (it can chat, and nobody must repair it), 失敗 (somebody must repair it) or 還沒好 (nothing is broken, but it cannot chat until one more step is done). The student sees it as a green, a red or a gray light. An agent that is not on the platform yet can also have one. When the platform does not answer, there is no Agent 狀態.
_Avoid_: 送出狀態 (that compares the Agent 設定 with the platform), 連線狀態, 授權狀態

**provider**:
A model service that is set up in the Space. Normally the teacher adds it. An `llm` agent uses one provider and one of its models, or the default of the Space. An agent of another type than `llm` consists of other agents and has no provider of its own. The student chooses it, but does not add or change one.
_Avoid_: 模型 (a provider can have several), 供應商, API key

**建立記錄** (creation record):
What the project remembers about one agent that it made: which agent and App on the platform, and what was sent last. VCStage changes the name, the purpose and the personality of an agent only when it has such a record. A delete of an agent of this project needs the record too. The student can also delete an agent that was made somewhere else, without a record, when the account can read and delete it and VCStage finds nothing that uses it. When it began to make an agent and could not finish, it can only finish that work first. When the project has no record for the current Space, the copy on this computer counts. An agent without this record can be used here. If its type is `llm` and VCStage understands its settings, it can also get other tools and another provider. The record does not say which person made the agent. It says if an agent made it, but not which one. A Remote Agent can delete only an agent whose record says this.
_Avoid_: agent 名單 (that is what the project can use), log, 歷史紀錄

**確認視窗** (confirmation window):
The window over VCStage in which the student sees what will change on the platform and decides. A page on the stage and the Coding Agent can make it open, but only the student can answer it.
_Avoid_: 對話框 (students know this word for the chat on the right), popup, alert. The question that VansPod shows before a tool is not a 確認視窗.

**接上** (connect):
Give a Remote Agent that was made somewhere else a name in the agent 名單, so that the pages of this project can use it. It changes nothing on the platform. The button 接上 also puts an agent that this project made back into the 名單, when it is not there.
_Avoid_: 匯入, 複製 (the project gets no copy), 連線, 打勾

**聊天對象** (chat partner):
The one Remote Agent that the chat on the right talks to now. The student can change it, and each agent has its own Sessions. It does not change which agent a page uses. It belongs to one project folder on one computer, one account and one Space. VCStage changes it by itself only when 重新建立 or 建立新的 replaces this agent: then it is the new agent.
_Avoid_: 預設 agent, 目前的 agent

**預設 agent** (default agent):
The Remote Agent that gets a 網頁提問 with no name. A new page says whom it asks, with a name in the page or from the agent 清單. So only old pages and the example page need it. There can be none. The chat on the right uses it only as its first 聊天對象, when the student has not chosen one yet. Before VC-369 the chat always used it. The student does not see this word.
_Avoid_: 主要 agent, 目前的 agent, 聊天對象

**網頁提問** (page question):
One question from the student's page to one agent, with text and possibly 圖片. The agent remembers nothing from an earlier 網頁提問, and the question is not in the 對話清單.
_Avoid_: 網頁聊天, 對話, chat

**朗讀** (speech):
A text that the page of the student says aloud, with an AI voice.
_Avoid_: 語音 (it does not tell which direction), TTS on the screen of the student, 錄音

**語音輸入** (speech transcription):
Words that the user speaks to the page of the student, and that the page gets as text.
_Avoid_: 語音 (it does not tell which direction), STT on the screen of the student, 語音對話 (nobody answers)

**即時字幕** (live captions):
Words that appear on the page of the student while a person speaks. They end when the user stops them, when a limit passes, or when the page closes or loads again. They also end after a lost connection, after the microphone is lost, or after an error that ends the connection.
_Avoid_: 語音輸入 (that gives the text once, after the recording), 逐字稿 (VCStage saves nothing), 即時口譯 (that is another language), 字幕 without 即時

**即時通話** (live call):
A spoken conversation between a person and an AI on the page of the student. The page says who the AI is and which tools it can use. No Remote Agent and no PEAS agent takes part.
_Avoid_: 語音對話 (that is the name on the router page of the teacher), 語音輸入 (nobody answers there), 網頁提問 (that asks an agent, in text), 通話 without 即時

**即時口譯** (live interpretation):
A person speaks one language to the page of the student, and the page gives the same words in one other language, as text and, if the page does not turn it off, as sound, while the person speaks. No one answers.
_Avoid_: 即時翻譯, 翻譯 (that can be a text), 即時字幕 (that is the same language), 即時通話 (there an AI answers), 口譯 without 即時

**決策** (decision):
One question about a text that the page of the student asks a model, with an answer in a fixed form: yes or no, one of several choices, or a score. No Remote Agent takes part.
_Avoid_: 網頁提問 (that asks a Remote Agent and gets free text), 判斷, 分類 (that is only one use)

**課堂金鑰** (classroom key):
The key that a student gets with the invite code of the teacher for one class session. The pages of the student use it for 朗讀, 語音輸入, 即時字幕, 即時通話, 即時口譯 and 決策. A PEAS agent uses it for its model and for vans-mcp, but only the one that VCStage got with 連結, never the one in `.env`. It stops when that class session ends, so the student gets a new one for each class session.
_Avoid_: 密碼 (that is for Agent Builder), 授權 (that is the consent, not the key), API Key without 課堂

**Coding Agent**:
The AI coding tool on the student's computer that writes the stage code for the student.
_Avoid_: AI 寫程式工具, AI ②, Remote Agent

**Migration** (資料表改動檔):
One numbered SQL file that makes one change to the tables of the database, with any rows the project needs from the start. Together, the Migrations in number order make the whole database from nothing.
_Avoid_: 修改單, 表格改動檔, schema file, seed.sql

**範本檔案** (template file):
A file of the project that the teacher keeps up to date and that 更新 VCStage and 恢復原本的 can replace. The student can change it, and it is still a 範本檔案. All other files belong to the student, also the example pages and the example tool that came with the project.
_Avoid_: 程式部分, 系統檔, 我們的檔案

**外觀** (look):
The look that the student gives one project, for VCStage and for the pages on the stage: the name, logo, colours, font, round corners, and light or dark. It is not in the 範本檔案, so a colour that the student changes there is not part of it.
_Avoid_: 主題, theme, 佈景, 風格 (that is the kind of look that the student chooses, such as 復古像素), 版面

**外觀換回原本的** (restore the original look):
Give one project the look of VCStage again, because the student wants it. The program, the content of the pages and the data stay.
_Avoid_: 恢復原本的 (that repairs the program, and the 外觀 stays), 重設, reset

**更新 VCStage** (update):
Bring the 範本檔案 of one project to the newest VCStage 版本. The files and the data of the student stay as they are. A project without a description of its style (`DESIGN.md`) gets one.
_Avoid_: 升級, 同步, sync, 重新安裝, 送到 Agent Builder (that updates an agent on the platform)

**恢復原本的** (restore the original):
Put the published 範本檔案 back into one project, because a change broke them. The changes of the student in these files go away, except added Python packages. The other files and the data of the student stay.
_Avoid_: 更新 VCStage (that does not remove the changes of the student without a question, except in the vcstage skill), 重設, reset, 重建資料庫 (that deletes the data), 外觀換回原本的 (that changes only the 外觀), 上一版 (that is one 我的工具)

**VCStage 版本** (VCStage version):
The publication that the 範本檔案 of one project come from. Two projects of the same class can have different ones.
_Avoid_: 上一版 (that is the earlier program of one 我的工具), version of the vcstage skill
