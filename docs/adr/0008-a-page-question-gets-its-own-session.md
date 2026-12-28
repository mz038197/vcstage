# A 網頁提問 goes through VCStage, in a Session of its own

Status: accepted on 2026-12-20 (VC-368). ADR 0007 (VC-370) says who can use this entry. ADR 0010 (proposed) amends the agent 名單, the 預設 agent and the text when an agent does not work. ADR 0014 amends it for PEAS: there a 網頁提問 has no Session on the platform, and a new image that `generate_image` of vans-mcp makes for an agent does not reload the stage. ADR 0022 adds the 圖片 of a 網頁提問, and keeps the Session for a later cleanup when VCStage cannot read its events or cannot delete a 圖片 in it. The details are in `docs/design/page-question.md`.

The student's page must be able to ask a Remote Agent. So the page calls `agent.ask("question", { agent: "name" })` in `stage/agent.js`, and the shell sends the question to Agent Builder with the login that it already holds in memory. The page never gets the password or the token.

## The decision

- **Each 網頁提問 gets a new Session, and VCStage deletes it after the answer.** The agent remembers nothing from the last question, and the chat on the right keeps its own Session. The Session id starts with `page-`. The 對話清單 leaves out these ids, because the chat opens the newest Session and could open one of them by accident. After a login, VCStage also deletes old `page-` Sessions that a crash left behind.
- **One 網頁提問 at a time.** A second one gets an error at once. There is no queue and no automatic retry, because a retry can repeat the work of a tool. The chat on the right does not count.
- **Three minutes at most.** After that, or when the page goes away, VCStage closes the connection and deletes the Session. The error says that the agent may have done part of the work.
- **The agent 名單 is `agents.json` in the project folder, in git.** It holds the Space, the 預設 agent, and the name, the purpose and the App of each agent. It says which agent a name means. The files of the pages say which agents are in use (ADR 0010). The 預設 agent gets a 網頁提問 with no name. It is also the first 聊天對象 when the student has not chosen one yet. There can be none. A name is stable and the App behind it can change, so another student can put their own App behind 「海盜店長」 and the page code stays the same. VCStage writes the file. The Coding Agent only reads it, and it asks VCStage to make or update an agent with a command (ADR 0010). The list can be empty.
- **VCStage never uses another agent in silence.** A name that is not in the list, an App that the account cannot use, and a broken `agents.json` all give an error. A broken file does not bring back the App in `.env`. The page gets one short text. The text has no name of another agent, because the stage belongs to the student. When the page wrote no name, the text has no name at all. A good answer still carries the name of the agent that answered. The right side of VCStage shows what is wrong and the next step (ADR 0010). Only for a broken `agents.json` does the page also get the text to open the 連線設定.
- **Only requests from the computer that runs VCStage can ask,** with the shared check of ADR 0007. Other people see the page, and a click that asks the agent gives them one clear sentence.
- **If VCStage finds a stage change while a 網頁提問 runs, the reload waits until the 網頁提問 ends.** Then the page gets a short time to save the answer before the stage reloads. This short time also follows when a running 網頁提問 ends with an error, at the time limit or because the page goes away.

## Considered options

- **The page calls Agent Builder itself.** Rejected: the token would be in the page.
- **The page uses the Session of the chat.** Rejected: the page and the student would write in one conversation.
- **A queue, or several questions at the same time.** Rejected: one click too many would keep the platform busy for a whole class. The cost is that a page asks two agents one after the other.
- **End the reply when the agent uses a tool.** Rejected: the platform has no field that turns tools off for one run (Ch.14), and we do not know if VCStage sees the call before the tool runs.
- **`agents.json` in `stage/`.** Rejected: VCStage serves `stage/` as web pages, and a change of this file would reload the stage.
- **The list in `.env`.** Rejected: agents must not read `.env`, and it is not in git.

## Consequences

- `ReplyStream.close()` must also end a call that has no answer yet. The platform sends its header only with the first piece of the reply (Ch.14), and an agent can think for a long time before that.
- VCStage does not decide if a tool may run. VansPod asks the student by its own rules, and Auto Approval changes them (VansPod ADR 0014).
- Text from other people in a question can influence the agent. The skill has rules that make this less likely, but nothing stops it fully.
- We did not test how the platform handles two runs of one account, or a whole class at the same time. The live test list is in the design document.
