# VCStage

The Agent Builder student project template: the left menu, the stage in the middle,
and the student's agent on the right. We develop it in this repo. Students do not use this repo:
they make their project from the public repo `vcstage-template`, with "Use this template" on GitHub.

This file, `CLAUDE.md`, `GLOSSARY.md`, `docs/`, `tests/`, `hands_on/`, `publish/` and `.github/` are for the teacher and the
teacher's agents only. Students do not get them.

Students have another `AGENTS.md` in the root of their project. Its source is `publish/student-AGENTS.md`, and the publish tool
writes it. It is a file of the student: 更新 VCStage and 恢復原本的 do not change it.

## Publish to the students

`publish/student-files.txt` lists the files that students get. A file that is not in the list stays here.
Do not change files in `vcstage-template`: the next publish writes over them.

After a merge into `master`, the publish workflow starts by itself. It publishes if the checks below pass and a file that
students get changed. So when Vans agrees to merge a PR, Vans also agrees to publish it.

1. Before the merge, try the change. Commit it, and run `uv run python -m publish.template --ref HEAD`.
   It lists the files that are new, changed or deleted, and it does not publish. Do not run the command that it prints
   at the end. It makes the copy in a temporary folder and checks it there:
   - Apart from `AGENTS.md` and the version file, the copy has only listed files. Its `AGENTS.md` is the same as
     `publish/student-AGENTS.md`.
   - `SETUP.md` has no section 「給老師」, and no file has the words "Claude Code".
   - `uv run app` opens.
2. Before the merge, update the branch to the latest `master`.
3. Wait until `Tests` passes on the PR.
4. A rebase merge of a PR with more than one commit is not published. Merge with a merge commit or a squash.
5. After the merge, `Tests` does not run again. The publish workflow starts. First, `publish/check_tested.py` asks GitHub
   about the commit. All of these must be true:
   - A PR that was merged into `master` made the commit.
   - The branch of the PR is in this repo. A fork does not count.
   - `Tests` passed on the last commit of the PR.
   - The branch had the latest `master` at the merge.
   - The merged files are the same as the files of the branch.
6. If the commit is still the newest one on `master`, the workflow then does the checks of step 1. If a file that students get
   changed, it publishes and checks the published copy.
   - If a check fails before the publication, or GitHub gives no answer, nothing is published. The tests do not run again.
     The log of the workflow gives the reason.
   - A check that fails after the publication does not take it back.
7. Look at the result of the publish workflow. If it failed, tell Vans at once which check failed.
   - If GitHub gave no answer, start the workflow again later.
   - If the commit has no `Tests` result that counts, open a new PR and do these steps again.

You can also start the publish workflow on the Actions page, on `master`. The conditions are the same.

If the publish workflow itself does not work, publish by hand:

1. Make sure that the newest commit of `master` passes the check of `publish/check_tested.py`. In Git Bash, run
   `GITHUB_REPOSITORY=mz038197/vcstage uv run python publish/check_tested.py <full commit SHA>`. It uses the sign-in of `gh`.
2. Run `uv run python -m publish.template`.
3. Show the list to Vans.
4. If step 2 printed a command at the end, run it when Vans agrees. It has `--push`, and it publishes the same commit.

The publish workflow writes to `vcstage-template` with a deploy key, which can write only to that repo.
Only Vans makes and sets this key. An agent does not make, read or set it.
The publish workflow never runs for a pull request, so a PR of another person cannot get the key. `Tests` has no key.

When you add a file or a folder that students need, add it to the list. A new file in a listed folder goes along.

更新 VCStage brings a publication into projects that exist already. It does not change their database, pages or `agents.json`,
and it adds no Migration (ADR 0011). So a new `shell/`, `stage/db.js` and `stage/agent.js` must work with the old tables,
the old pages and the old `agents.json` of the students. If a change cannot do this, stop and open a separate ticket for it.

## Test levels

The shared rules are in the section "Test levels" of the `AGENTS.md` of the Home Repo. These rules are only for this repo:

- To run one test file, use for example `uv run pytest tests/test_db.py`.
- `Tests` runs on each PR, and not on `master`. It runs the full tests in groups at the same time. Each test must run in one
  group. A new test file goes into a group automatically, and a skipped test makes the workflow fail.
- Each group runs four tests at the same time on one computer. So a test uses its own temporary folder and a free port.
  It does not use a fixed port or a file that another test uses.

## Agent skills

### Issue tracker

Issues and specs live in Jira, in the default project of your `jira init`, used through
the `jira` CLI, with the label `vcstage`. Code and pull requests stay on GitHub.
When you start or finish a ticket, move its status as in **Ticket lifecycle**.
See `docs/agents/issue-tracker.md`.

### Triage labels

Five canonical labels, each string equal to its role name. See `docs/agents/triage-labels.md`.

### Domain docs

Single-context: one root `GLOSSARY.md` and `docs/adr/`. See `docs/agents/domain.md`.

## The vcstage skill

The vcstage skill tells the Remote Agent and the Coding Agent the rules of this project.
This repo holds its source code. The skill is not in `vanscoding-skills` any more.

- The skill has one copy: `.agents/skills/vcstage/`. Do not add a copy in `.claude/skills/`.
- `SKILL.md` has only what an agent needs each time. Keep in it what the agent must not do, and what it must
  ask the user first. The other steps are in `references/`. The table in section 2 of `SKILL.md` says when
  to read each file.
- `tools/README.md` and `agents/README.md` are for the student. Put rules for the Coding Agent in the skill.
- Students get the skill in `vcstage-template`. Keep `.agents/skills/` in `publish/student-files.txt`.
- When a change in this repo changes a rule in the skill, change the skill in the same PR.
  Then increase `version` and set `updated` in the front matter of `SKILL.md`.
- The Agent Builder platform uses the skill for the Remote Agent. To update it there, package
  the whole folder `.agents/skills/vcstage/` from `origin/master`, with `references/`, and upload it again.

## The choose-style skill

The choose-style skill tells the Coding Agent how to change the 外觀 of a project (ADR 0023). We wrote it, and its source is here.

- The skill has one copy: `.agents/skills/choose-style/`. Do not add a copy in `.claude/skills/`.
- `SKILL.md` has the table of what a student can say. The table leads to the files in `references/`.
- Each style has one file, `references/style-<name>.md`, with the parts 「設定」, 「網頁」 and 「`DESIGN.md`」. `references/styles.md` says how to use it.
  When you add a style, add it to the table 「風格」 in `SKILL.md` and to the line 「風格」 in `SETUP.md`.
- When a change in `shell/look*.py` or `shell/static/js/look*.js` changes what the skill says, change the skill in the same PR.
- `SETUP.md` has the short table for students, in the section 「換外觀」. Change the two tables together.

## The competition-docs skill

The competition-docs skill tells the Coding Agent how to help a student prepare the documents of 育秀盃 and 扶輪盃. The source is `Teacher/competition-docs` in `vanscoding-skills`.

- The source is version `1.8.2`.
- Do not change the text of this skill. Keep one copy in `.agents/skills/competition-docs/` and one copy in `.claude/skills/competition-docs/`, with the same content.

## The Matt Pocock skills

Apart from `vcstage`, `choose-style` and `competition-docs`, the folders in `.agents/skills/` are skills from `mattpocock/skills` (MIT). The Coding Agent of
the student uses them to develop the stage. Students get them in `vcstage-template`,
without the four skills for JavaScript projects that `publish/student-files.txt` takes out. These are the rules:

- The source is commit `d65391149dbb5fe76478e76fa8d5122b2aa5a70e`. The license is
  `.agents/skills/LICENSE-mattpocock-skills.txt`.
- Do not change the text of these skills. Keep them only in `.agents/skills/`, not in `.claude/skills/`.
- `claude-handoff` and `git-guardrails-claude-code` are not here, because each works with only one tool.

To update these skills:

1. Read the list and the commit in `skills-lock.json` of the Home Repo. The Home Repo also has skills from
   other sources. Do not copy those.
2. Copy each folder in the list from the Home Repo's `.agents/skills/`, without the two skills above.
3. Change the commit in this section.
