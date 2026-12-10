# VCStage

A student project template: the student builds a page on the stage, and the student's
Agent Builder agent helps by chat.

## Language

**Session**:
One conversation between the student and the student's agent. The Agent Builder platform keeps it, and the agent remembers everything said in it.
_Avoid_: 對話檔, session file, chat

**對話記錄** (chat history):
The messages of one Session as the student sees them: only the student's text and the agent's text.
_Avoid_: log, transcript, events

**agent 動態** (agent activity):
One short line that tells what the Remote Agent does now while it replies, such as 思考中 or 使用工具. It is never the agent's full thinking text, and it is not part of the 對話記錄.
_Avoid_: 思考過程, thinking, log

**停止** (stop):
The student ends a reply on the screen before the reply is done. The student's message stays in the Session, and the agent does not see the reply as an answer.
_Avoid_: 取消, cancel, 中斷

**對話清單** (Session list):
All Sessions of the student in the selected App, newest first.
_Avoid_: history list, 歷史紀錄

**授權** (authorization):
The student's consent on the platform that lets the agent use one MCP 工具 or API tool with the student's account.
_Avoid_: 連線, connection, login

**授權狀態** (authorization state):
Whether one authorization works now. One of: 正常, 未授權 (no authorization), 授權失效 (an authorization that no longer works), 工具故障 (the authorization works but the tool does not), 已授權過 (an authorization exists, but nobody could check it).
_Avoid_: 已授權 (it does not tell if the authorization works)

**連線狀態** (connection state):
Whether the student can chat with the Remote Agent now. The chip at the top of the chat shows it. One of: 已連線, 檢查連線中, 連不到 Agent Builder, agent 有問題, 無法確認 agent, 需要登入, 尚未設定, 連不到本機程式. Only 已連線 means that the platform and the chosen App answered.
_Avoid_: 授權 (that is one tool, not the platform)

**MCP 工具** (MCP tool):
One MCP server in the student's Space that the agent can use. The platform calls it "MCP Server".
_Avoid_: MCP Server

**Remote Agent**:
The agent the student builds in Agent Builder, the one in the chat on the right. It runs on the platform, and it reaches the student's computer only through the Local Tools of vans-mcp-server and VansPod.
_Avoid_: 平台 agent, App Agent, 你的 agent, AI ①

**Coding Agent**:
The AI coding tool on the student's computer, such as Claude Code, that writes the stage code for the student.
_Avoid_: AI 寫程式工具, AI ②, Remote Agent

**Migration** (資料表改動檔):
One numbered SQL file that makes one change to the tables of the database, with any rows the project needs from the start. Together, the Migrations in number order make the whole database from nothing.
_Avoid_: 修改單, 表格改動檔, schema file, seed.sql
