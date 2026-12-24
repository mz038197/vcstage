# A SQLite database that travels in git, changed only through Migrations

Status: accepted. ADR 0006 amends it: 我的工具 are a second way for the Remote Agent to reach the database, with two new tools in vans-mcp-server and VansPod. The SQL inside such a tool does not show in the Remote Agent Log.

VCStage has one built-in database, so that the student's stage can keep data with no setup. Students do not write code or SQL: they tell the Coding Agent or the Remote Agent what they want, and the agent writes it. So the design gives the agents one clear path and puts the hard parts in the shell, where the agents cannot change them.

## The decision

- **SQLite, no ORM.** The database is one file, `stage/db/app.db`, with Python's own `sqlite3`. The agents write plain SQL. The template has no TypeScript, no build step and no server code of the student's own, so an ORM such as Drizzle would add a Node toolchain and give nothing back.
- **`app.db` is in git.** Students expect their data to be there on every computer where they work, and they use git. So the database file goes into the repository with the code. The template ships an `app.db` with every Migration applied.
- **No WAL.** The connection uses `journal_mode = DELETE`. In WAL mode the newest writes stay in `app.db-wal`, and a commit of `app.db` alone would lose them. With `DELETE`, every finished write is in `app.db`. The cost is a short wait for readers during a write, which is too small to see with one student.
- **`foreign_keys = ON`** on every connection, with Chinese error text. It is off while Migrations run, because a table rebuild fails with it on. `PRAGMA foreign_key_check` runs after them.
- **Migrations change the tables.** A Migration (資料表改動檔) is a numbered SQL file in `stage/db/migrations/`. Rows that the project needs from the start go in a Migration too, so there is no `seed.sql`. `PRAGMA user_version` holds the number of the last Migration applied. Each time code opens `app.db`, it first applies the new Migrations, so a Migration takes effect before the next read or write. Two Migrations with the same number stop all database access with a Chinese error. A Migration that was applied is never edited: the next change is a new Migration.
- **At run time, data only.** The page and the agents can run `SELECT`, `INSERT`, `UPDATE` and `DELETE`. An authorizer refuses all other statements with the text "要改資料表，請新增 Migration". Without this rule, an agent could add a column with `ALTER TABLE` and skip the Migration. The column would then disappear on the next `--reset-db`.
- **One shell module, two doors.** The page uses `stage/db.js` (`db.sql`, `db.watch`), which calls `POST /api/db/sql`. The two agents run `uv run --no-sync db "SQL" params...`, which prints one JSON object for each row (200 rows at most) and the row count. Both doors use the same shell code, so the rules and the error text are the same. The shell sends `db-change` when `app.db` changes, also when an outside tool changes it, and does not reload the whole stage.
- **The agents run `uv run --no-sync db`.** We checked this on Windows while `uv run app` ran. A plain `uv run db` works when the environment is up to date. When uv must install the project again, for example after a `git pull` that changes `pyproject.toml`, `uv run db` fails: Windows locks `.venv\Scripts\app.exe` while the app runs (os error 32). `uv run --no-sync db` skips that step and works. So the skill and `SETUP.md` give `uv run --no-sync db`. It needs a `.venv` with the `db` script, which the first `uv run app` makes. The next `uv run app` updates the environment.
- **The Remote Agent reaches the database through VansPod's `bash`.** It runs on the platform and cannot read the binary `app.db` through `write_file` or `read_file`. VansPod already gives it `bash` in the Project Folder (VansPod ADRs 0013, 0014 and 0016). So `uv run --no-sync db` works for it with no new tool in vans-mcp-server or VansPod. Every SQL statement shows in VansPod's Remote Agent Log.
- **One skill for both agents.** A skill named `vcstage` is installed in the Remote Agent's skill folder on the platform and in the project's `.agents/skills/`. Since VC-289, its source is in this repo, not in `vanscoding-skills`. Since VC-446, the only copy in this repo is `.agents/skills/vcstage/`. Its `SKILL.md` has the rules that an agent needs each time. Its `references/` has the steps that an agent reads only when it needs them. The skill tells the agent to read `README.md` before it starts the work. The project's own description goes in `README.md`, which is now the student's page. The old README becomes `SETUP.md`. `stage/AGENT.md`, `stage/data/example.json` and the Instruction line that the student pasted into the agent are removed. A `notes` table with two rows takes the place of `example.json` on the first stage page.

## Considered options

- **JSON files in `stage/data/`.** The agent could edit them as text with no new tool. Rejected: the teacher wants a real database. `uv run --no-sync db` through `bash` removed the main reason for JSON.
- **An ORM (Drizzle, as in cohort-005-project).** Rejected for the reasons above. Two ideas from that project were kept: the database can be rebuilt from the Migrations (`uv run app --reset-db`), and a skill gives the agent the steps.
- **One `schema.sql` that rebuilds the database on each change.** Rejected: each change would delete the student's rows.
- **Keep `app.db` out of git, and export the rows to a text file** that goes into git. Rejected: more parts to fail for little gain. git can show a diff of the text file, but students do not need that.
- **Keep the database on a server.** Rejected: it needs the network, accounts and a service to run. That is not a simple built-in database.
- **Wrapped tools for the agents (`db_list`, `db_add` and so on).** Rejected: the agents write SQL well. The rules that matter are in the shell, so the wrapper adds nothing.
- **Close `/api/db/sql` when the app runs with `--host 0.0.0.0`.** Rejected: the stage would show no data to classmates. With the run-time rule, the worst case is changed rows, and git can bring them back.

## Consequences

- git cannot show what changed in `app.db`. When `app.db` has a merge conflict, the student keeps one side whole (`git checkout --ours` or `--theirs`). `.gitattributes` marks `*.db` as binary, so line-end conversion never touches it.
- An outside tool that holds an unsaved change locks the database. The page and the agents then get a Chinese error that tells the student to save or close the tool.
- An outside tool may write rows with foreign keys off. The shell cannot stop that.
- With `--host 0.0.0.0`, anyone on the same network can change the student's rows. `SETUP.md` says so.
- The Remote Agent can use the database only when VansPod runs with Local Tool Access on and the Project Folder set to the VCStage folder. Without Auto Approval, the student must approve each `uv run --no-sync db`. `SETUP.md` lists these steps.
