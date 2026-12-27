# A PEAS agent uses the Skills of the project

Status: accepted (VC-663). It amends ADR 0014. On 2026-12-27 Vans decided that the Skills of the PEAS agents are in `.peas/skills/`, and that nobody has to tick them: 「放 .peas/skills/，不用勾」 (comment 11681 on VC-663). On the same day he agreed to an earlier version of this text, in the document diff vc663-v3.diff: 「都照建議，開始做」 (comment 11684 on VC-663). That diff does not have the later corrections, and it does not have the limits for the length of a Skill.

A student wants an agent to do a job in the same way each time, for example to check an order in four steps. A Skill holds such steps. `peas-agent-core` can use Skills, but it looks for them in its workspace. VCStage keeps this workspace in the environment of PEAS, and it is not a folder for the student. To read the full text of a Skill without `always: true`, the model also needs a tool such as `read_file`. Without this decision, a new agent does not have `read_file`, because 讀寫檔案 is off.

## The decision

- **A Skill is a folder `.peas/skills/<name>/` of the project, with a `SKILL.md`.** The name of the folder is the name of the Skill. The student or the Coding Agent puts it there. It is in git.
- **Each PEAS agent of the project can use each Skill in this folder.** There is no tick. A change counts from the next message.
- **The agent first gets the name, the description and the path of each Skill without `always: true`.** It reads the full text when it needs it. The text of a Skill with `always: true` goes to the model with each message, as in `peas-agent-core`. VCStage also gives its path, so that the agent finds the other files of the Skill.
- **When the project has a Skill that works, each PEAS agent can read the files in `.peas/skills/` without 這台電腦, and no other files.** For this, it gets `read_file` with a limit. A link that leads out of `.peas/skills/` does not work, and the rules for files with secrets (ADR 0014) apply. In the chat, 讀寫檔案 gives the usual file tools of ADR 0014, after the student agreed to the warning.
- **A 網頁提問 can use the Skills in the same way.** So a character on a page can follow a Skill.
- **A Skill gives no right to run a command.** For this, the student ticks 執行指令 and agrees to its warning.
- **The window of each PEAS agent with an Agent 設定 that works shows one line with the names of the Skills.** A broken Skill is in the same line, with the reason. When there is no Skill, the line says where to put one. The line is the same for all agents, and the student changes nothing there.
- **A broken Skill does not stop the agent.** The agent does not get this Skill. A Skill is broken when the agent cannot read its `SKILL.md`, or may not read it. For example, a link leads out of `.peas/skills/`, or the file has a private key. A Skill is also broken when it has no description, or one that VCStage cannot understand. With the settings of VCStage, `peas-agent-core` refuses a message when the message and its system prompt have more than 50,000 characters, also without the summary of the older chat. So a Skill without `always: true` is also broken when its description has more than 20,000 characters. A Skill with `always: true` is broken when its text after the front matter has more than 20,000 characters. A Skill is also broken when the text that counts here has more than 40,000 characters together with the Skills that work and come before it in the order of the names. A description can have more than one line.
- **VCStage shows no warning for a Skill.** `SETUP.md` says: read a Skill of another person before you put it there.
- **VCStage publishes no Skill in `.peas/skills/`.** So 更新 VCStage and 恢復原本的 do not change this folder (ADR 0011).

## Considered options

- **Share `.agents/skills/` with the Coding Agent, with a tick for each Skill.** Rejected by Vans on 2026-12-27: an agent could still find a Skill without a tick, and that is strange. The PEAS agents would also need a tick to stay away from the Skills for software development, and the Coding Agent would get Skills such as 「扮演店長」.
- **A tick for each Skill in `.peas/skills/`.** Rejected by Vans on 2026-12-27: 「不用勾」.
- **Copy the Skills into the workspace of PEAS.** Rejected: then each Skill exists two times, and the copy can be old.
- **A message in the chat for each broken Skill.** Rejected: each agent would show it with each reply, also when nobody needs that Skill.

## Consequences

- One agent cannot have a Skill that the other PEAS agents of the project do not get. The description must say when to use it, for example 「扮演店長時」.
- A tool that installs skills can put them into another folder, such as `.agents/skills/`. Then the student asks the Coding Agent to move the Skill to `.peas/skills/`.
- The `AGENTS.md` of a new project names the vcstage skill, and `peas-agent-core` gives this file to each agent. So a PEAS agent still sees where that skill is. It can read it only with a tool that reads other files.
- A new Skill can make a Skill after it in the order of the names broken, because all Skills together have a limit.
- An agent with 讀寫檔案 or 執行指令 can also change a Skill, and then the change counts for all PEAS agents.
- A Skill can tell the agent to use a tool that is on, and nobody confirms it first (ADR 0014). A Skill that comes with git counts at once.
- Someone who uses the page can possibly get the text of a Skill out of the agent. So a Skill must not contain a password or personal data.
- The reading of a Skill uses at least one of the 10 rounds of tools. The `SKILL.md` of a Skill with `always: true` needs no round, but its other files do. Its text also makes each message of each PEAS agent longer, and the router of the teacher pays for it.
- With Agent Builder, the folder has no effect.

On 2026-12-27, a real model followed a Skill in this way and read another file of the Skill, one time in the chat and one time for a 網頁提問.
