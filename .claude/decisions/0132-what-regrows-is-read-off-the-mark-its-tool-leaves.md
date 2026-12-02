---
title: What regrows is read off the mark its producing tool leaves, and a folder's name is data
paths: plugin/lib/claude_bestpractice/worktree.py
date: 2026-11-30
---

## Decision
**A gitignored directory goes with a tree only where the tool that made it marked it as made
again** (`worktree._made_again`): a `CACHEDIR.TAG` with the Cache Directory Tagging signature
(Cargo's `target/`, pytest, ruff, mypy, uv's venvs), a `pyvenv.cfg` at its root (PEP 405), a
`node_modules` beside the `package.json` every package manager installs it from, a
`__pycache__` of bytecode alone (PEP 3147), an `.egg-info` holding `PKG-INFO`. Anything else
keeps its tree whatever it is named: unmarked `build/`, `dist/`, `target/`, `coverage/`, logs.
This replaces the name lists of decisions 0039 and 0062; the rest of 0062 stands.

## Why
> в целом в плагине не должно быть костыля

The name list counted any folder named `target`, `build`, `dist`, `coverage`, `logs` at any
depth as cache: a tree holding only `exports/target/photo1.png` read as losing nothing and the
plugin's removal deleted it, the class of the 75 photos (0039). A name is what anybody calls
their files; the mark is the tool saying it made them. Each mark is checked against the tool
where it is installed (`tests/test_regrows_by_marker.py`).

## Rejected
- **A `.gitignore` holding `*` as a mark.** pytest, venv and coverage write one, and so does a
  founder keeping `exports/` out of git: it says "not in git", not "made again".
- **A build directory beside its manifest** (`build/` beside `build.gradle`). Where output
  goes is the build's configuration, unreadable without running the build.
- **Names beside the marks.** Two rules, and the names are the one that deleted the photo.

## Cost accepted
A finished tree holding untagged build output (Gradle's `build/`, `.next`) or logs stays, named
by the sweep with what keeps it: the pile #285 measured returns for those projects. A tool that
starts writing `CACHEDIR.TAG` is read with no change here.
