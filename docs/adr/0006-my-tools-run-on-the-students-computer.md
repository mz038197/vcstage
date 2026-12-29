# 我的工具: one Python function in one file, run by VCStage on the student's computer

Status: accepted on 2026-12-20. Vans agreed to the design in a comment on VC-333. Amends ADR 0004: the Remote Agent now has a second way to the database. VansPod ADR 0019 and vans-mcp-server ADR 0007 record the other two parts of the path. ADR 0014 amends it: a PEAS agent uses the tool port without VansPod and without a question. ADR 0016 adds another user: the AI of a 即時通話, only for the tools that the page names. ADR 0024 (proposed) adds two tools of VCStage itself, the 內建工具. It changes the folder, the time limit and the empty list for them.

Students want an agent that does real work in their own project, but it is hard for them to host an MCP server or an API. So VCStage holds the student's tools and runs them. The Coding Agent writes a tool, the student can read it as one Python function, and the Remote Agent uses it:

Agent Builder → vans-mcp-server → VansPod → VCStage → `tools/order_snack.py`

## The decision

### The tool files

- **`tools/` at the top level, one tool in one file.** The tool is the function with the same name as the file. A file that starts with `_` holds shared code and is not a tool. (The 內建工具 of ADR 0024 have the same form, in `shell/builtin_tools/`.)
- **English names in the code, a Chinese name in `@tool`.** Vans chose this on 2026-12-20. The example and the Coding Agent write a tool like this, in `tools/order_snack.py`:

  ```python
  from shell import db, tool


  @tool("登記點心")
  def order_snack(name: str, snack: str) -> str:
      """幫一位同學登記一份點心。

      name: 名字
      snack: 點心
      """
      db.run("INSERT INTO orders (name, snack) VALUES (?, ?)", [name, snack])
      return f"已登記：{name}，{snack}"
  ```

- **The file name is English, the same as the function name.** Then one name finds both the file and the function, and two tools cannot have the same name.
- **`@tool` gives only the Chinese name.** It comes from `shell`, next to `db`, so one import line is enough. It does not change the function. The list reads text only, so `@tool` takes exactly one text in quotes. A variable, an f-string or an `@tool` with no text makes the tool 不能用, with the line number. A function with no `@tool` is still a tool, and its English name takes the place of the Chinese name.
- **The docstring holds the Chinese text.** The first part is the purpose. A line `name: 名字` is the Chinese label of the value `name`. A value with no such line shows its English name.
- **The template has one example tool, `add_note` (新增筆記).** It adds a row to the `notes` table, which the template already has and the first stage page already shows. 登記點心 needs a table that other projects do not need, so it is only in the test project.
- **A tool reads and writes data with `db.run(sql, [values])` from `shell/db.py`.** So the rules of ADR 0004 also apply to it, and the stage updates by itself. A tool has no full path of this computer in it, so it can move to a website later. A tool of the first version needs no new packages. VCStage itself adds `mcp` for the tool port and the stdio command.

### The two shared tools

- **VCStage offers only `list_my_tools` and `use_my_tool`.** `use_my_tool` takes `tool_name` and `values`. The student's tools are data in these two calls, so these two need no different tool list for each student. The agent can also get each tool directly from vans-mcp-server, with `my_` before the name, for example `my_order_snack` (vans-mcp-server ADR 0007). VCStage still gets `use_my_tool` with `order_snack`.
- **`list_my_tools`** gives the English name, the Chinese name, the purpose and the values of each tool. Each value has its English name, its Chinese label, its type and if it is required. An empty list says how to ask the Coding Agent for a first tool. (With ADR 0024, the list is never empty for an agent that comes through VansPod.)
- **`use_my_tool` finds a tool only by its function name, and never guesses.** With another name, also the Chinese name in `@tool`, it runs nothing and answers with the English and Chinese names of the tools that exist. So two tools with the same Chinese name both work. The texts for the student show both names, for example 登記點心（order_snack）.
- **VCStage checks the values before it runs the tool.** The types are text, integer, decimal and yes/no. A parameter with no type is text. A parameter with no default is required. A missing or blank required value gives "缺少：名字（name）。請問使用者，不要自己填". An unknown value name is refused.
- **Each answer says if it worked.** It is an object with `ok`. When `ok` is false, it also has `error` and a Chinese `message`. This is the same for `list_my_tools`, `use_my_tool` and `/check`.
- **VansPod can ask for this check first.** The tool port also has the entry `/check`. It is not an MCP tool, so agents do not see it. It has the same protection as the two tools. It gets the tool name and the values and runs nothing. It answers with the error, or with the Chinese names that VansPod shows to the student. So only VCStage reads the tool files, and the student gets no question for a call that cannot run.
- **The agent 動態 gets the Chinese name from VCStage itself.** We expect `order_snack` in the event of the platform, as the `tool_name` of `use_my_tool`. The platform documents do not show this, so we must see a real event first. VCStage runs in the same project, so it looks up the Chinese name in `tools/` and shows 正在使用：登記點心. For a tool that the agent gets directly, we expect `my_order_snack` as the name in the event, so VCStage must remove `my_` first. With no match it shows the English name. This is work for part 2. (For a 內建工具, it shows 正在建立 agent or 正在刪除 agent.)

### How a tool runs

- **The list reads the text of each file and does not run it.** A file with an error is in the list as 不能用, with its file name, line and reason in Chinese. The other tools still work.
- **Each use starts a new process and ends after 30 seconds at most.** (A 內建工具 ends after 38 seconds at most, ADR 0024.) An endless loop or a crash cannot stop the stage or the chat. A changed tool works at the next use, with no restart. After a time-out, the answer says that the tool may have done half of its work.
- **If the tool part cannot start, VCStage still starts.** The terminal shows the reason.

### Who can connect

- **A separate port for tools, always on `127.0.0.1`.** `--host 0.0.0.0` opens the stage to the network, but not this port. The computer picks a new port number at each start.
- **停止 also ends the calls that wait for the student (VC-410).** The platform has no way to cancel a call (ADR 0005), so VansPod kept its question open, and the tool ran after 允許. VCStage now refuses such a call:
  - The events of the reply on the right show which calls have no result yet. When the student clicks 停止, VCStage marks the waiting calls with the same tool and the same values. When the event has no `args`, each value counts as the same. When it does not give the `tool_name` of `use_my_tool`, each tool counts as the same. VCStage refuses to run them with the error `stopped`.
  - Each good answer of `/check` has a new `call_id`. VansPod sends it back with `use_my_tool`, in `_meta` as `vcstage/call_id`. So the same call that the agent sends again after 停止 is a new call, and it normally runs. The exceptions are below. A `call_id` runs one time. VCStage refuses an unknown one with the error `expired`, for example after a new start.
  - While the student decides, VansPod asks `/stopped` with the `call_id`. The answer has `stopped`, true or false. It is also true for an unknown `call_id`, because VCStage does not run that call. The entry has the same protection as `/check`.
  - The platform gives VansPod no id of the call. So when two waiting calls have the same tool and the same values, VCStage cannot tell which one is stopped, and it refuses both. When a stopped call did not reach `/check` yet, VCStage refuses the next one that looks the same, one time, for at most 5 minutes. A waiting call that looks the same can hide this, because it can be from another chat. So VCStage also refuses one more such call that comes in the first 5 seconds after the event of the stopped call. If the stopped call comes later than that, VCStage cannot see that it is stopped. Then VansPod asks the student again, but not during Auto Approval.
  - A VansPod that sends no `call_id` still works. Then each stopped call that waited makes VCStage refuse one call that looks the same. The 5-second rule above also applies. The calls after that run. When the student denied the stopped call, this can refuse one new call.
  - 停止 does not end a tool that already runs. The tool finishes, and its data stays.
  - The stdio command and a 試用 do not change, because they are not part of the reply.
- **A connection note in the project folder.** VCStage writes the port and a random code to `.vcstage/connection.key`, as JSON: `{"port": 51234, "code": "..."}`. VansPod reads it from its Project Folder, so the agent of one project cannot use the tools of another project. Each start makes a new code. A request with no code or a wrong code is refused.
- **The code stays secret.** It goes in the HTTP header `X-VCStage-Code`, never in a URL. A wrong code gets HTTP 401. It is in no log, no error text and no answer to an agent. The name ends with `.key`, so the Secret File rule of VansPod already covers it. `.vcstage/` is not in git.
- **Other websites cannot call the tools.** The port refuses each request that has an `Origin` header, and each `Host` that is not `127.0.0.1` or `localhost`.
- **The same folder opened twice.** The first VCStage holds a file lock and gives the tools. The second one has no tool port and leaves the note alone. Its terminal says that the first one gives the tools. It does not take over later. The system frees the lock when the first one ends, also after a crash.
- **A Coding Agent that reads `.mcp.json` uses a stdio command.** The project has a `.mcp.json` with `uv run --no-sync python -m shell.my_tools_stdio`. It uses the same code for the two shared tools, but it needs no port, no code and no running VCStage. This is the pattern of ADR 0004: one module, two doors. Such a Coding Agent can ask the student before it uses this server. Each Coding Agent can do this in a different way. How often it asks is not checked yet. The command works only after its packages are installed. The first `uv run app` does this, also in an older project that gets this feature.

## Considered options

- **Chinese names for the function and its parameters,** such as `def 登記點心(名字: str, 點心: str)`. Python accepts them, and one name would be the same everywhere. Rejected: Vans chose English on 2026-12-20.
- **A Chinese file name, or a Chinese name in `use_my_tool`.** Rejected: the Chinese name is free text and can repeat. The English name cannot.
- **The Chinese labels in `@tool` or in the type of each parameter.** Rejected: more Python for the student to read. The docstring already explains the tool.
- **The address of the student's computer in Agent Builder, or a tunnel.** Rejected: the cloud cannot reach `localhost`, and a leaked public address lets other people use the tools (VansPod ADR 0013).
- **Each student sees their own tools in the platform's list.** Rejected on 2026-12-20: the platform documents do not say when it reads the list again, or for which student. On 2026-12-21, Vans agreed to it in vans-mcp-server ADR 0007, only for the accounts in a setting that is empty by default.
- **Tools in `stage/tools/`.** Rejected: VCStage serves all of `stage/` as web pages, so other people could read the code with `--host`. Each change would also reload the stage.
- **All tools in one `tools.py`.** Rejected: one typing error would stop every tool.
- **Tools on the web port 8790.** Rejected: VansPod could reach the wrong project, and `--host` would open the tools too.
- **Run the tool inside the VCStage process.** Rejected: Python has no safe way to stop an endless loop in a thread. We measured on one Windows 11 computer on 2026-12-20, and did not keep the script. Such a loop made other work take almost twice as long (413 ms and 769 ms). A new process cost 0.13 to 0.32 seconds.
- **A stdio command that reads the note and passes the call on.** Rejected: one more part that handles the code, and it needs a running VCStage.

## Consequences

- **This does not bring back the wrapped tools that ADR 0004 rejected.** Those tools, such as `db_add`, only wrapped SQL, and the agents already write SQL well. 我的工具 belong to the student: the student chooses the job, and reads the function to learn Python.
- **A tool can do all that the student can do on this computer.** It is Python, so it can delete files and use the network. The protection is the question before each use, which Vans chose on 2026-12-20 (VansPod ADR 0019). During Auto Approval, VansPod does not ask. A Coding Agent that reads `.mcp.json` does not go through VansPod, so there its own permission question applies. Each Coding Agent can ask in a different way.
- **VCStage cannot stop a tool that opens `.env`.** VCStage loads `.env` into its own environment, so it must remove those values before it starts the tool process. But the tool can still open the file. The vcstage skill and `tools/README.md` say that a tool must not read `.env`. That is a rule, not a lock.
- **VCStage cannot reliably stop a call that the agent makes after 停止.** It refuses such a call only when it looks the same as a stopped call, as described above. VCStage closed the connection to the platform, so it does not see that this call belongs to the stopped reply. It looks the same as a call from another chat of the student. VansPod still asks the student, but not during Auto Approval.
- **Other programs on the computer can read the note and connect.** They can already change the project files, so this adds no new risk.
- **A `bash` command such as `cat .vcstage/*` can show the code to the agent.** VansPod does not recognise it (VansPod ADR 0014). The harm is small: only this computer can reach the port, and the next start makes a new code.
- **The program cannot see a value that the agent made up.** If the agent asks for a missing name must be tested with the real agent.
- **`uv run --no-sync db` stays.** Use a tool for a job that the project does often, and `db` for other questions.
- **The stdio command is not a project script.** The first version of `.mcp.json` started the script `my-tools.exe`. Windows locks an open `.exe`, as ADR 0004 describes for `app.exe`. So a `uv run app` that had to install the project again failed (os error 32). `python -m` needs no such file, and the project has no `my-tools` script now. On 2026-12-20 we tried the new command in copies of the template, on one Windows 11 computer with uv 0.12.13. A small test program held the command open. `uv run app` started after each of three changes in `pyproject.toml`: a new project version, a new package (`pillow`), and an older `pydantic`. The open command still answered. One Coding Agent that reads `.mcp.json` gave the same result for the first two changes. We did not try other Coding Agents.
- **The vcstage skill knows 我的工具 since version 1.3.0.** It names `list_my_tools` and `use_my_tool` for the Remote Agent, and it allows `db.run` in a tool next to `uv run --no-sync db`. Since version 1.6.0, it also says that the agent can get each tool directly. Upload it to the platform only after the two tools are deployed there.
- **The detailed rules for how to write a tool are in the vcstage skill, in `references/write-tool.md`.** Until VC-446, they were in `tools/README.md`, which is now only for the student. `SKILL.md` points to `references/write-tool.md`, and the description of the MCP server of VCStage points to `SKILL.md`. They do not repeat the details.
