# Update and restore only the 範本檔案 of a student project

Status: accepted (VC-450). Vans agreed to the decisions on 2026-12-22, and added 恢復原本的 on the same day. The code is in `shell/update_vcstage/`. ADR 0023 amends it (VC-733, 2026-12-28): an update adds `DESIGN.md` to a project that has none. The code for this is not written yet.

A student makes a project from `vcstage-template` with "Use this template". Such a project has no common git history with `vcstage-template`, so a later correction does not reach it. With this decision the student says 「幫我更新 VCStage」 to the Coding Agent. The project then gets the new 範本檔案, and the work of the student stays.

Students change the project with AI, and such a change can break the program. Then the student says 「VCStage 壞了，幫我恢復原本的」, and the project gets the published 範本檔案 back.

## The decision

### Which files

- **Each file has one owner.** 更新 VCStage and 恢復原本的 change only the 範本檔案, with one exception: 更新 VCStage can add `DESIGN.md` (below):

  | 範本檔案 | Files of the student |
  |---|---|
  | The files in `shell/` that we publish | `README.md`, `AGENTS.md`, `DESIGN.md`, `.env`, `agents.json`, and files that the student added in `shell/` |
  | The skills in `.agents/skills/` that we publish, and their license file | Skills that the student added |
  | `stage/db.js`, `stage/agent.js` and `stage/ai.js` (VC-476, ADR 0012) | All other files in `stage/`, with the example pages, the database and the 外觀 in `stage/look/` |
  | `SETUP.md`, `tools/README.md`, `agents/README.md` | All other files in `tools/` and `agents/` |
  | `pyproject.toml`, `uv.lock`, `.mcp.json`, `.gitignore`, `.gitattributes`, `.env.example`, and the version file `vcstage-version.json` | Each file that this table does not name |

- **`stage/db.js`, `stage/agent.js` and `stage/ai.js` are 範本檔案, although they are in `stage/`.** They call the web addresses of `shell/`. A new `shell/` with an old `db.js` could stop the pages of the student.
- **`AGENTS.md` in the student copy belongs to the student (VC-461).** It only tells the Coding Agent to read the vcstage skill, and other skills can add their settings to it. So only a new project gets it. An update does not add it to a project that exists already.
- **`DESIGN.md` belongs to the student, but an update adds it when the project has none (VC-733, ADR 0023).** So an old project gets it too. It comes back when the student deleted it. When the project has one, or uses the name for a folder, the update does not touch it. 恢復原本的 never adds or changes it. When an update goes back, the `DESIGN.md` that it added goes away too.

### Which version

- **Each publication after the first one puts a version file into the student copy.** It holds the date and the vcstage commit. From it, the update finds the old files in the history of `vcstage-template`. After an update, it names the new VCStage 版本. It also works for a project from a ZIP file, which has no git history. Such a project first gets its own git, because the program needs it.
- **When the version file is missing or nobody can read it, the program looks for it in the git history of the project.** If the project has no version file, and its git history has no readable one, the project counts as the first publication, `ddbaa84` of 2026-12-22. That is the only publication without a version file. If the project still has a version file that nobody can read, and the git history has no readable one, the program stops, and the student asks the teacher.
- **A new version file alone is no reason to publish.** The publish workflow runs after each push to `master`. It publishes only files that passed the tests in their PR (`AGENTS.md`). When no other file of the students changed, nothing is published. An update can still change only the version file, when a publication changed only files that belong to the student, such as an example page.
- **When the version file names a version that `vcstage-template` does not have, nothing changes.** The student hears that they must ask the teacher.

### What happens to each file

- **The update compares three versions of each 範本檔案:** the old one, the one of the student and the new one. It does not compare the version file, because the program writes it at the end.
  - Only we changed it: the project gets the new file.
  - Only the student changed it: the file stays, and the student hears this at the end. When the new version has `uv.lock` and no folder of the student has its name, `uv.lock` stays only when the student changed `pyproject.toml` and we changed neither of the two files. In all other such cases the program replaces it, or uv makes it again, because nobody writes it by hand. The program does not name `uv.lock` when it stays.
  - Both changed it: the Coding Agent combines the two sides without a question, and tells the student at the end what it combined. It asks only when both changes cannot stay, for example when the student made the title blue and the new version makes it green. Then it says in plain words what each side changed, and the student chooses 用新版的 or 留著我的. The update waits for this answer.
- **The student also chooses when nobody can combine the two sides:** we delete a file that the student changed, the student deleted a file that we changed, we add a file whose name the student already uses for their own file or folder, or both changed a file that is not text. `uv.lock` is an exception when the new version has this file and no folder of the student has its name: then there is no question.
- **Python packages of the student need no question, except when two version limits of one package cannot both be true, when the program cannot tell, or when the sources differ.** Then the student chooses. The project gets the new `pyproject.toml` with the packages of the student added again, and uv makes `uv.lock` again when these packages need it. For any other change of the student in `pyproject.toml`, the rule for both sides applies.
- **The vcstage skill is the exception.** Each update to a newer version brings the new one, without a question, and the student hears it at the end if the skill was changed. If something of the student is in the way of a skill file, the update stops before it changes a file. This skill has the rules that protect the data of the student, and an old or changed copy can miss one. The old text stays in the commit before the update.

### 恢復原本的

- **It puts the published 範本檔案 back, also over the changes of the student.** This is the difference from 更新 VCStage, which keeps these changes or asks, except in the vcstage skill and `uv.lock`.
- **The files come from `vcstage-template`, not from the git history of the student.** So it also works when the student committed the broken program.
- **The project keeps its VCStage 版本.** The files come from the version that the project has, not from the newest one. So the student gets no new things in the middle of a problem. If the error is ours, the student updates after that.
- **All 範本檔案 go back together.** The student does not choose files, because it is hard to see which one is broken. The Python packages that the student added in `dependencies`, `optional-dependencies` or `dependency-groups` of `pyproject.toml` stay. If the program finds no safe way to add them again, they do not stay, and it names them. The files that the student added in `shell/` and `.agents/skills/` stay too. The student hears about the packages and the files in `shell/`. If a version limit of the student and ours cannot both be true, the package stays with our limit. If nobody can read `pyproject.toml`, the program cannot keep the packages. It lists the ones from the last readable version in the git history. If uv cannot make `uv.lock` again, 恢復原本的 continues. It keeps the `uv.lock` of the student if that file still fits. If not, the published one goes back, and the program says what to do.
- **The student agrees first.** The program lists the files that go back, and changes nothing in the project. It also names the files that only the `.gitignore` of the student kept out of git, because a later commit can take them. For a generated folder, such as `node_modules` or `venv`, it gives only the folder, the number of files and the line of `.gitignore`. An update gives the same warning. The Coding Agent says in plain words which changes of the student go away. After the student agrees, the program commits the work of the student and then replaces the files. It needs a code from the list, and it stops if one of these files changed after the list, except `uv.lock` when uv makes it again.
- **The work of the student stays:** the pages, the 外觀 in `stage/look/`, the tools, the agents, `.env` and the database. 「外觀換回原本的」 is another request (ADR 0023).
- **`README.md` can say something that is no longer true,** in the section 「和範本不一樣的地方」. The Coding Agent shows these sentences, and changes them only when the student agrees.
- **If the app still does not open, the published files stay, and are committed if they differ from the last commit.** The broken program would not help. The Coding Agent then looks for the cause in the things of the student that stayed, for example a Python package. It changes them only when the student agrees.

### Who does the work

- **A tested Python program compares, replaces and restores. The Coding Agent combines the files that both sides changed, and talks with the student.** The program itself adds the Python packages of the student to the new `pyproject.toml`. The steps for the Coding Agent are in `references/` of the vcstage skill.
- **Each update and each 恢復原本的 starts with the newest program from `vcstage-template`,** not the one in the project. So an error in an old program does not block that project forever, and a broken `shell/` does not stop 恢復原本的.
- **The app is closed during an update and during 恢復原本的.** The work of the student is committed first, if there is something to commit. The `.env` files, most files that `.gitignore` names, and other git repos in the project stay out of this commit. After an update, `uv run app` must open. If it opens, a separate commit holds the update, and nothing is pushed. The files that the student kept are not in this commit. There is one exception. When the student only added packages to `pyproject.toml`, the program can ask about a conflict of version limits or sources. If the student keeps their own, the program writes these limits and sources into the new `pyproject.toml` and commits it. If the app does not open, all files of this update go back to the state before it, also the combined ones. Before that, the program saves a copy of each combined result and each later edit in the git folder of the project, and tells the student where. It does not save `uv.lock`. The other files do not change. The program tries the app in a temporary copy of the project, with a copy of the database. So the data of the student does not change. The copy has no files whose name starts with `.env`, except examples such as `.env.example`.
- **The program needs git, uv, a network and Python 3.11 or newer.** It refuses a clone of `vcstage-template` that is not complete.

### The database

- **An update never changes the database or adds a Migration.** So a new publication must work with the old tables, the old pages and the old `agents.json` of the students. A change that cannot do this needs its own ticket.

## Considered options

- **Merge `vcstage-template` with git.** Rejected: the two histories have no common commit, so git cannot see who changed a file. A merge also touches the files of the student, and its conflicts are hard to read for a student who does not write code.
- **Compare with the first commit of the project, without a version file.** Rejected: a project from a ZIP file has no such commit, and after one update the first commit is no longer the right version.
- **Only written git steps for the Coding Agent.** Rejected: each Coding Agent could do them in a different way, and we could not test them.
- **Replace all 範本檔案 without a question.** Rejected: students can change `shell/` and `db.js` freely, and they would lose that work.
- **Give the tests to the students, so that they can see what a change broke.** Rejected: Vans chose 恢復原本的 in place of this on 2026-12-22. `tests/` stays in vcstage.
- **Restore the program from the git history of the student.** Rejected: the student may have committed the broken program, and nobody knows which commit still works.
- **Stop for each project without a version file.** Rejected: the first publication has none, so no project from it could get an update.
- **Restore the newest version.** Rejected: it changes more than the broken files, as above.
- **Leave all of `stage/` alone.** Rejected because of `db.js`, `agent.js` and `ai.js`, as above.
- **Add new Migrations of the template to the project.** Rejected: the student can have Migrations with the same numbers, and two Migrations with one number stop the database (ADR 0004).

## Consequences

- A correction in an example page or in `tools/add_note.py` does not reach a project that exists already.
- When we publish a new file that the table does not cover, somebody must decide who owns it. Without a decision it belongs to the student, and no update brings it.
- A project that did not come from `ddbaa84`, has no version file, and has no readable one in its git history, is compared with the wrong version. An update then combines or asks more than necessary, and 恢復原本的 can put back an old program.
- If a file name differs only in upper and lower case from an earlier publication, nothing is published until we change the name, because on Windows an update can delete the file.
- The version file and the history of `vcstage-template` must stay readable. If somebody rewrites that history, the update cannot find the old files.
- A combined file can have an error, and 「留著我的」 can leave an old file next to new ones. The update checks the form of a combined file, for example for conflict marks, and that the app opens. It does not check that each function works.
- The Coding Agent tells the student what is new from the differences between the two versions. We write no list of changes, so the text can miss something.
