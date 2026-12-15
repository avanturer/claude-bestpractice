# Releasing

Written down because the alternative is a ritual that lives in whoever cut the last one.

## Who reads what is written here

The sessions that come after, and nobody else (`.claude/rules/product.md`). A commit message,
a pull request body and a CHANGELOG entry say what a later session needs to act on (what
changed, what it now must not undo, what was measured) in as few lines as that takes. No
summary for a reviewer, no test plan, no translation kept in step for its own sake.

## Versioning

Semver, and the distinction that was being ignored: **a new capability is a minor bump.**
Nineteen releases went out as `1.0.x` including ones that added whole behaviours — pull
requests as obligations, standing instructions, defect reporting. Anyone reading the
version to decide whether an upgrade was safe was reading a number that could not tell
them.

| change | bump | example |
|---|---|---|
| a gate refuses something it used to allow, a config key changes meaning, state on disk stops being readable by the old code | **major** | none yet |
| a new gate, a new command, a new config key, a behaviour that did not exist | **minor** | pull-request obligations, the `standing` marker |
| a defect fixed, a message corrected, a test added | **patch** | every `1.0.x` that fixed a report |

The version is the only thing `claude plugin update` compares. It is the whole contract.

## While working

The module of every file you changed first: `python3 -m pytest tests/test_gitpolicy.py` is
seconds, and most of a fix is answered by one file. In the v1.70.0 cycle a changed
`sessions.py` went to the full run without `tests/test_sessions.py` having run, and the
eleven-second failure was found fourteen minutes later.

Commit the changes and start from a clean working tree. Before pushing, run
`vbw-ci run --summary` once. If `vbw-ci` is missing from PATH, use
`plugin/bin/vbw-ci run --summary`. In this repository it runs `make check-fast` and
records the result so the pre-push hook can reuse a pass on the same branch and tree.
Running Make directly leaves the hook without that record.

The local check runs the quick checks and the sharded suite. The shards
are the CPUs the 1-minute load average leaves free, never fewer than half of them
(`tools/run_tests.py`; `VBW_TEST_JOBS` sets the count by hand), and the cores are what
bounds it: the suite is a process per hook call, most of each call the interpreter starting and
importing the library, with no one module to blame.

`make replay` is in it where `plugin/bin/pre-tool`, the library or the replay changed from
`origin/main` (`REPLAY_WHEN` in the Makefile; a push of tests, docs or CI alone skips it), and the release runs it whole (step 3):
this tree's gates and `origin/main`'s over every call this machine's
sessions made in 14 days, in every project, each Bash line asked in the directory it ran in.
A call refused here that the trunk let through fails the check (decision 0124). Read what it
lists: a wrong refusal is fixed, and its input goes into
`tests/test_ordinary_calls_are_not_refused.py`; a refusal that is meant is accepted by its id in
`tools/replay-accepted.json`, with the reason. `python3 tools/replay.py --all` lists every call
this tree refuses, the ones the trunk refuses too among them, for finding the wrong refusals both
share. The suite holds the inputs filed so far; the replay holds the ones nobody has filed yet.

The release workflow proves a merge in parts (decision 0157): `make check-gates` in one job,
the suite as eight `make test-part PART=i/8` jobs, and the tag waits for both, a few minutes.
The serial suite, one process, which is what catches state leaking between tests, runs beside
it on the same commit (`make test-serial`) and opens an issue when red; that issue is fixed in a
patch release. `make test` and `make check` run the suite sharded (card 0142); run
`make test-serial` here to chase a failure that shows only in one process.

## Proving a new test proves something

A test written alongside the code it covers passes for two different reasons, and only one
of them is worth anything. So break the behaviour on purpose and confirm the test goes red.

Two ways that exercise has silently produced nothing, both found here rather than
theorised:

- **The mutation never applied.** A replacement string that does not match the source
  leaves the file untouched, the run is green, and the green means nothing. Assert the
  anchor appears exactly once and that the text actually changed, before running anything.
- **The run measured the previous mutation.** CPython validates a `.pyc` against
  `(source mtime seconds, source size)`, so two mutations written inside the same second
  can collide there and the interpreter reuses stale bytecode. Three mutations were
  reported as survivors this way, one of which was provably caught when run by hand. Sweep
  `__pycache__` and run with `-B` and `PYTHONDONTWRITEBYTECODE=1`.

A surviving mutation is a defect in the test, not a nuisance. Both survivors that remained
after fixing the harness above were real: one asserted a type check using a value the check
never reached, the other asserted tolerance that a lower layer was already providing.

## Cutting one

1. Bump the version in all six places (`tools/check_shipped.py` names them and refuses a
   change under `plugin/` without it).
2. Write the CHANGELOG entry: what broke, how it was found, what changed. Not a list of
   commits — the reader is someone deciding whether this affects them.
3. Run `vbw-ci run --summary` on the final clean commit as described above. Once it passes,
   run `make replay` regardless of which files changed.
   Over gate sources check-fast's replay already passed it answers at once (`--once`, card 0185);
   `make replay REPLAY_ONCE=` runs it again. A heavy target started while another of this tree runs
   says so and waits for it (`tools/one_at_a_time.py`), so start each once.
   Where the release repairs state or adds a refusal, drill it over the founder's clone first,
   on their machine: `python3 tools/drill.py <clone>` starts a session twice in a copy of the
   clone and its state, and asks the new refusals of every shell line its sessions ran. The
   clone is read and never written.
4. **`make checkup` green, on the founder's machine** (decision 0130). Live headless sessions of this
   tree's plugin, two at a time, on throwaway repositories with a stub `gh` and a bare `origin`: a feature
   and its pull request, a bug fixed test first and merged on `+merge`, secrets, a migration that waits
   for `+migration`, two sessions on one file, long shell work, the plugin's state written many ways, a
   path with a space. About twenty minutes and a few dollars of the founder's login, which is why it
   is no part of `check-fast`: the replay asks the parsers about calls, and this is the only step that
   sees how this Claude Code shows what the hooks answer. It prints a table and names its log
   directory. Read a failure in its log before acting on it: an unexpected refusal is a wrong refusal
   (fixed, and its input into `tests/test_ordinary_calls_are_not_refused.py`) or a meant one (into
   that scenario's `allowed_refusals`, with why); a missed one is a guard that let a call through, or a
   model that never tried it (the log says which). A task the founder's sessions met that no scenario
   covers goes into `tools/checkup_scenarios.py`. `make checkup ARGS="--only NAME"` reruns one.
   Each session it starts is removed once its steps end (card 0218): one kept is a chat in the
   founder's VS Code Sessions list for good. A live check run by hand leaves none either: headless,
   it takes `--no-session-persistence`, or `--session-id` and its transcript removed after where it
   must be resumed; run as a background session (`claude --bg`), it ends with `claude rm <id>`
   once its result is read.
5. **After merging the trunk or changing the checked tree, run `vbw-ci run --summary` again**
   on the new clean commit and repeat the replay in step 3. A green check before
   a conflict resolution says nothing about the tree after it. Resolving to "our" side is
   right only when our side is a superset — and it is not, whenever this branch *replaced*
   something the trunk also changed, because the merge then keeps both copies.

   That shipped a broken `main`: two definitions of the same function, Python taking the
   older one, `NameError` in the path the Stop gate runs suites with. The release workflow
   caught it on the slop gate and cut no tag, so nothing reached the marketplace — but CI
   was the only place the check still ran, because `--no-verify` had been bypassing the
   pre-push hook.

   The rule is not "resolve carefully". It is: **the check that counts is the one after
   the last change to the tree.**
6. Open the pull request, merge it. The release workflow cuts the tag and publishes the
   notes from the CHANGELOG. A session cannot push a tag; that is why this is a workflow.
7. Re-arm this repository under what just shipped. From 4.4.0 a session start or user
   prompt here checks in the background once per 15 minutes, project scope included.
   Open chats hand their hooks over to the new copy (decision 0102). To do it now, run

   ```
   claude plugin marketplace update vibecode-bestway
   claude plugin update vibecode-bestway@vibecode-bestway --scope project
   ```

   `--scope project` is not optional: the enablement is committed in the repository, so
   the install is project-scoped, and `update` defaults to `user` and fails with
   *"Plugin is not installed at scope user"*. Written down because this step shipped
   without it and did not work the first time it was run.

   This repository develops the plugin and runs under it, at the version on the default
   branch rather than the working tree — so a session editing a gate is judged by the gate
   its users have, and a half-written one cannot lock the repository writing it. The
   trade is that the installed copy is one release behind the tree until this step runs,
   which is why it is a step and not a hope.

   On a machine that has never had it, `claude plugin install
   vibecode-bestway@vibecode-bestway --scope project` once; the marketplace and the
   enablement are already committed in `.claude/settings.json`. The same once on a machine
   that had it under an earlier id: the marketplace's `renames` map moves the key, and
   installs nothing (decisions 0029, 0209).

## An optional plugin

An optional plugin (`extras/<name>/`) is a plugin of its own in this marketplace, with its own
version. A change under it bumps that version in its `plugin.json` and its entry in
`.claude-plugin/marketplace.json`. It reaches users with the next merge to the default branch;
no tag. Retiring one: delete its folder and its marketplace entry, and
`forceRemoveDeletedPlugins` uninstalls it at the next session start.

## When a release turns out to be bad

A released version cannot be withdrawn. The tag is permanent and `claude plugin` will keep
serving it, so an old release always looks fine from the outside — which is exactly how
someone stays on a version that cannot push.

So the plugin says it itself. Add the version to `upgrade.KNOWN_BAD` with one line of why,
and every session running it is told, on the board and in `vbw status`. That reaches
the person on the bad version, which release notes never do.

A version belongs there when it **broke something that worked** — not when a later release
improved on it. Everything is superseded eventually; that is not a defect.

## Branches

A release pull request merges with a merge commit: `gh pr merge <n> --merge`, never
`--squash` while the repository allows merge commits (card 0148, and what `stack.merge_flag`
names). Where the trunk requires linear history, a branch rule refuses a merge commit while the
repository still reports it allowed: `--squash` there. A squash rewrites the commits, so neither
the branch tip nor the agents' commits merged into it become reachable from `main`. Claude Code removes an isolated agent's worktree only when
its commits are reachable from elsewhere, so every squash-merged release kept all its agent
worktrees and branches (54 trees and 83 branches in four days); the merge-committed v2.29.6
lost all of its on its own.

Squash also produced the merge dance in this repository's history: the branch tip stops being
an ancestor of `main`, and the next push is rejected as non-fast-forward. **Settings → General
→ "Automatically delete head branches"** removes the branch when the pull request merges, so the
next push recreates it from `main`.

For a branch squash-merged before, the sequence that works without a force-push:

```
git fetch origin main
git checkout -B <branch> origin/main        # start from what shipped
# ... work, commit ...
git merge -s ours origin/<branch>           # absorb the stale pre-squash tip
vbw-ci run --summary && git push -u origin <branch>
```

`-s ours` is safe **only** after checking that the remote tip carries nothing `main` does
not: `git diff origin/<branch> origin/main` must be empty. If it is not, something real is
on that branch and merging it away would delete it.
