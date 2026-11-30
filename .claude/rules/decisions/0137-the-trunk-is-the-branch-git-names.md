---
title: The trunk is the branch git names, asked in one place
paths: plugin/lib/claude_bestpractice/gitctx.py, plugin/lib/claude_bestpractice/gitpolicy.py, plugin/lib/claude_bestpractice/worktree.py, plugin/lib/claude_bestpractice/sessions.py
date: 2026-11-30
---

## Decision
**`gitctx.trunk` is the only answer to "which branch is the trunk"**: its `name`, its `ref` (the
remote's copy, else the local branch) and its `remote` (that copy alone). Read from git:
`refs/remotes/origin/HEAD`, then `init.defaultBranch` where it is configured, then the local
branch the checked-out one tracks, each where this clone holds it. **`main`/`master` is the last
resort**, only when git has no answer, and only the one of them held. Nothing is fetched.

**A named ref is the trunk when git resolves it to the trunk**: `origin`, `origin/HEAD`,
`heads/main` are; `alice/main`, `upstream/main`, `feat/main` are not. **`git pull` naming a
branch is a merge of it** unless that branch is the trunk on `origin` or `.`. A push writes the
trunk (0083) when it writes this branch, the main checkout is levelled (0061) only on it, and
the sweep spares it and no other name.

## Why
> в целом в плагине не должно быть костыля

Seven functions answered from four name lists and disagreed: in a `develop` repository with no
`origin/HEAD`, `trunk_ref` said none while three said `develop`, a re-adopted record got HEAD as
its baseline, and the board named no trees. `git merge alice/main` passed as the trunk because
its last word was `main`, and `git pull origin feat/x` was no merge at all.

## Rejected
- **`git remote set-head origin --auto` at session start.** A network call from a hook, which
  0061 refused for the fetch; `ls-remote` is the same call.
- **A list of names beside git's answer.** It is how the readers disagreed.
- **The last word of a ref.** That is the text, not the ref.
- **`git var GIT_DEFAULT_BRANCH`.** With nothing configured it answers git's built-in name for a
  new repository (`master`, `main` from git 3.0), a fact about the binary: it made `master` the
  trunk of a clone holding both names, the case the last resort refuses to guess.

## Cost accepted
A remote set up by a push has no `origin/HEAD` until its first fetch: until then a trunk git does
not name, and that is not the only one of `main`/`master`, is no trunk, and neither a commit on
it nor a push to it is refused as the trunk's. A merged local `master` or `develop` beside a
`main` trunk is swept. A pull request's base where git names no trunk is still `main`.
