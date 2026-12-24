# The 我的工具 page has its own address, and it runs only saved programs

Status: accepted on 2026-12-21. Vans agreed to the design in a comment on VC-333 (parts 2 and 3). The details are in `docs/design/my-tools-page.md`. It adds to ADR 0006 and ADR 0007 and changes neither.

Students must see that a tool is one Python function, try it, and change small things in it. So VCStage gets a page that reads, runs and saves the files in `tools/`. A saved tool is a real program on the student's computer, so this page needs more care than the stage.

## The decision

- **The page has its own port, always on `127.0.0.1`.** The computer picks the number at each start. The left menu has 我的工具, and VCStage shows the page in the middle, in place of the stage. The student opens no second address.
- **Only the page itself can try, check or change a tool through its entries.** Each entry that tries, checks, saves or restores a tool, and 測試連線, accepts only a request with the `Origin` of the page. An entry that only reads also accepts a request with no `Origin`, but only from this computer. The stage has a different port, so for the browser it is a different origin. The stage can show text from other people (ADR 0004), so it must not be able to change or run a program.
- **The page does not use the tool port of ADR 0006.** That port refuses each request with an `Origin` and needs the secret code. A page sends an `Origin` with each POST, and the code must not get into a page.
- **All tool rules stay in `shell/my_tools.py`.** The page is a third door to that module, next to the tool port and the stdio command. It does not import `mcp`, so the page opens also when the tool port cannot start.
- **A 試用 is a real run of the saved file.** It runs through the same function in `shell/my_tools.py` as a call of the agent. It changes real data. There is no run of a text that is not saved.
- **A save checks first and never replaces a good file with a broken one.** The check reads the text and does not run it, as the list does. When it finds an error, the page shows the line and the reason, and the old file stays.
- **A save does not overwrite the work of the Coding Agent.** The page sends which version the student started from. When the file has changed since then, VCStage saves nothing and tells the student.
- **One 上一版 for each tool, in `.vcstage/`.** The restore swaps the two versions, so a second restore brings the first one back. When another program changed the file after the last save on the page, there is no restore, because it would throw that change away.
- **工具連線 says only what VCStage can see.** VCStage knows that its tool port runs, and that a request with the right code reached it. It cannot see that VansPod closed later. The button 測試連線 asks one agent to run `list_my_tools` once, in a temporary Session. This is the 聊天對象 (ADR 0010, proposed), and the page shows its name. Before ADR 0010 it was the 預設 agent. It looks if the agent used that tool and a request arrived. It runs no tool of the student.
- **The agent finds the tools with the two shared tools.** It uses `list_my_tools` and `use_my_tool` of ADR 0006. Vans chose this on 2026-12-21. The setting `MY_TOOLS_DIRECT` of vans-mcp-server stays empty, and its code stays.

## Considered options

- **The entries on the web port 8790, with the check of ADR 0007.** Rejected: that check accepts the student's own pages, and a stage page has the same origin as the shell. A header such as `Referer` cannot tell them apart in a safe way.
- **A `sandbox` on the stage frame.** Rejected: the stage needs its own origin for `db.js` and `agent.js`. A sandbox that keeps the origin does not separate the stage from the shell.
- **A question on the screen before each save.** Rejected: a stage page can answer a question in the shell, because the two share one origin.
- **Try a program that is not saved.** Rejected: then the student tries one version and the agent uses another.
- **Try on a copy of the database.** Rejected: a tool can also write files or use the network, so a copy promises more than it can keep. The student also would not see the result on the stage.
- **git for the 上一版.** Rejected: the student does not commit after each small change, and a restore from git could throw other work away.
- **Ask VansPod for its state.** Rejected for this version: it needs a new VansPod release. 測試連線 is meant to check the whole path with no change there.
- **A button on this page that adds each new tool to the student's agent on the platform.** Not chosen: with the shared tools, the student ticks once, and tools made later work too. The platform document asks for Admin of the Space to change an agent, and we had not tried that API then. ADR 0010 (proposed) uses it only for the agents of a project, to make, update or delete them.

## Consequences

- VCStage opens a port for the stage, one for the tool port and one for this page. ADR 0010 (proposed) adds a fourth. Only the stage follows `--host`.
- A new entry for the tools belongs on the port of the page, not on the web port.
- Another computer does not get the page. The menu there has no 我的工具.
- Programs on the student's computer can still change the files in `tools/`. They could do that before, too.
- 測試連線 uses the platform, so it needs a login, and it takes as long as one short reply.
