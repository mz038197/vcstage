# VCStage

The Agent Builder student project template: the left menu, the stage in the middle,
and the student's agent on the right. Students download this repo.

This file, `CLAUDE.md` and `docs/` are for the teacher and the teacher's agents only.
`.gitattributes` keeps them out of the download zip.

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
