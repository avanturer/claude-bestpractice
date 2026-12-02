---
title: The Python floor follows python.org once no project pins below it, and the model raises it
paths: plugin/lib/claude_bestpractice/__init__.py,plugin/lib/claude_bestpractice/upgrade.py,.github/workflows/release.yml,.github/workflows/check.yml,install.sh
date: 2026-12-02
---

## Decision
**`MIN_PYTHON` is the floor, and the one number**: the release and check workflows run it on
`ubuntu-latest`, `install.sh` and the READMEs say it, and tests hold them to it. It is 3.10.
**It rises only when `ubuntu-latest` has no build of it in setup-python's versions manifest and
no project of the founder's pins it**. Fuddy's hooks run on 3.10: `mise.toml` one level above it
(`~/dev/startups`) pins 3.10 and puts `fuddy/.venv` (uv, CPython 3.10) first on PATH; its own CI
runs 3.15 plus a "Python 3.10 compat" job, and it declares `requires-python >=3.10`. Below the floor every command of `plugin/bin` says so in one
line from the package's `__init__`, before any module that needs a newer Python. Every hook lets
the call through except `worktree-create`, which exits 2 with the reason (0104): `pre-tool` is on
`onFailure: block`, so a crash on newer syntax refused every call in that project. A command of
the founder's exits 1. Nothing re-executes under another Python (card 0072).

**`SUPPORTED_FROM` is the oldest Python python.org supports**, raised at a release. Below it
SessionStart tells the session what the hooks run on and how to raise it: the project's pin
(`mise.toml`, `.python-version`, `requires-python`, the venv), a new venv, its CI matrix, its
tests. The model does that itself, so the floor can follow python.org one release after this line
has been shown.

## Why
`ubuntu-latest` became 26.04, which has no 3.9: release run 46889690092 failed on every shard and
v2.29.0 got no tag. Raising the floor to 3.11, python.org's oldest, would have turned off every
gate in fuddy, whose hooks run on 3.10.

## Rejected
- **Pinning `runs-on: ubuntu-24.04`.** It defers the same failure to that image's retirement.
- **Re-executing under the newest python3.N** (card 0072): a second Python start on every hook,
  and a new way to fail.

## Cost accepted
A project below the floor runs ungated until its Python is raised: told at every start, refused
nowhere.
