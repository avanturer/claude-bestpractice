---
title: A dependency, a parked note, a database, a branch's type and a plugin's agent are read off their source
paths: plugin/lib/claude_bestpractice/manifests.py, plugin/lib/claude_bestpractice/stage.py, plugin/lib/claude_bestpractice/safetynet.py, plugin/lib/claude_bestpractice/migrate.py, plugin/lib/claude_bestpractice/worktree.py, plugin/lib/claude_bestpractice/subagents.py, plugin/bin/subagent-brief
date: 2026-11-30
---

## Decision
**A dependency is a name its manifest lists** (`manifests`): `package.json` `dependencies` and
`devDependencies` by JSON, `[project] dependencies`, `[tool.poetry.dependencies]` and Cargo's
tables by TOML (`tomllib`, below 3.11 `manifests._Toml`, held to `tomllib` by the tests), a
requirements line by PEP 508's name, `go.mod`'s `require` without `/vN`, a Gemfile's `gem`. A
signal matches an exact name or a namespace only its owner publishes into (an npm scope, a Go
module's account). The stage and the safety net read the same names. The ratchet stays (0081);
repair 0061 lets go of a marker only today's tree read as letters reaches.
**A TODO note is adopted only where a transcript of this repository records the Write that created
it** (`toolUseResult` `create`) and no commit held the path before that; the name only picks what
to look for. Any other is `registries`' to report.
**A database is a Postgres URL's value under any key**, in `.env.development.local`, `.env.local`,
`.env.development`, `.env`, the nearer first. A tree is renamed in every URL that names the shared
database, keeping its key, host, port and query. A tree the plugin made that reads another database
is said not isolated.
**A branch the plugin makes is `work/<topic>`**: its type is its commits' and its pull request's.
**`plugin:agent` is that plugin's agent**, found by the running plugin's manifest name or
`installed_plugins.json` (local, project for this tree, user); a built-in is a bare name, in one table.

## Why
> в целом в плагине не должно быть костыля

`pinstripe-css`, "not paypal-related", was revenue for good; a committed
`docs/TODO-launch-checklist.md` would have been rewritten to a pointer; `POSTGRES_URL` or
`.env.local` gave no database; "Add tests for the bug report form" was `fix/`;
`someplugin:reviewer` was the project's reviewer.

## Rejected
- **Renaming the branch when its first commit or its pull request names a type.** A pushed branch
  renamed loses its pull request, and the records that name the branch go stale.
- **Restoring notes the name rule already adopted.** Transcripts age out after thirty days, so a
  session's old note and a person's cannot be told apart; each pointer says where its text is.

## Cost accepted
A note older than its transcript is reported, never adopted. Repair 0061 lowers a stage whose real
SDK was removed if letters in today's manifests still reach it. A project whose CI wants
`<type>/` branches renames before pushing.
