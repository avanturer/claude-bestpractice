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

Then `make check-fast`, once, before the push: every cheap check (lint, docs, slop,
polyglot, knowledge, shipped) and the suite across shards. That is the local gate. About six
minutes for 3,086 tests on four cores (v2.14.0), and the cores are what bounds it: the suite
is a process per hook call, about 115 ms each (12 the interpreter, about 55 its imports
spread over 156 modules with none to single out, 15 compiling `pre-tool`, the rest the work).

`make replay` is in it where `plugin/bin/pre-tool`, the library or the replay changed from
`origin/main` (`REPLAY_WHEN` in the Makefile; a push of tests, docs or CI alone skips about six minutes), and the release runs it whole (step 3):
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
it on the same commit and opens an issue when red; that issue is fixed in a patch release.
Run `make check` here only where the workflow cannot run, or to chase a failure that shows
only in one process.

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
3. `make check-fast` green, then `make replay`: the whole replay, whatever the release changed.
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
5. **If the branch had to merge the trunk, run `make check-fast` again.** A green check before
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
7. Re-arm this repository under what just shipped. From 2.19.0 a session started here does it
   itself within six hours, project scope included, and the chats already open hand their
   hooks over to the new copy (decision 0102). By hand, to have it now:

   ```
   claude plugin marketplace update claude-bestpractice
   claude plugin update bestpractice@claude-bestpractice --scope project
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
   bestpractice@claude-bestpractice --scope project` once; the marketplace and the
   enablement are already committed in `.claude/settings.json`. The same once on a machine
   that had it as `claude-bestpractice` before 2.0.0: the marketplace's `renames` map moves
   the key, and installs nothing (decision 0029).

## A pack

A pack (`packs/<name>/`) is a plugin of its own in this marketplace, with its own version
(decision 0101). A change under it bumps that version in its `plugin.json` and its entry in
`.claude-plugin/marketplace.json`, and nothing else: `make shipped` refuses either half alone.
It reaches users with the next merge to the default branch, as the plugin does; no tag.
`curated` (`packs/curated/`) holds no skills: it depends on every pack, and is what a founder
installs.

Adding a skill to a pack:

1. A gap no first-party skill and no gate here covers. Look before writing: the founder's
   `claude-bp status` names what their sessions already load.
2. Our own: write it, with `metadata.reviewed` and, if it rests on outside facts,
   `metadata.recheck-after-days`. Copied: write its entry in `tools/vendored.json` (a
   description of 40 words at most; `guard` where a step of the upstream's is one our gates
   refuse or a project's rules forbid; `move_sections` for a SKILL.md over the 5,000-token cap;
   `patch` for a fix to its code), clone the upstream, and run `python3 tools/vendor_skill.py
   NAME --checkout <clone>`. It copies at the checkout's commit, from a licence in
   `skills.REDISTRIBUTABLE` only, with the licence text and the files the skill links outside
   its folder, and leaves images out under their captions. Read `git diff` before committing.
   Weekly, `.github/workflows/upstream.yml` runs the same command on a newer clone of each moved
   upstream (`tools/refresh_upstream.py`), bumps the packs and opens one pull request on
   `upstream-refresh`: read its diff, then merge. A copy it could not rebuild (a patch that no
   longer applies stops it) is named in the weekly issue with the command to run by hand.
3. `make skills budget manifests` green: dated, followable, every own link present, the pack
   under 600 always-on tokens and all packs under 1,200, accepted by the CLI under `--strict`.

Adding a pack: its folder and `plugin.json`, a marketplace entry, its name in `curated`'s
`dependencies`, and a bump of `curated`. The founder's next update installs it.

Retiring a skill: delete it and bump the pack; Claude Code drops it from every install on
update. A skill moved out of the plugin goes in `skills.MOVED`, so a repository that read it is
told where it went. Retiring a whole pack: delete its folder, its marketplace entry and its name
in `curated`, and bump `curated`. The marketplace's `forceRemoveDeletedPlugins` uninstalls it at
the next session start. A pack dropped from `curated` but kept in the marketplace stays installed
until the founder runs `claude plugin prune`, and `renames: {<name>: null}` removes nothing
(measured on 2.1.325), so neither is a way to retire one.

## When a release turns out to be bad

A released version cannot be withdrawn. The tag is permanent and `claude plugin` will keep
serving it, so an old release always looks fine from the outside — which is exactly how
someone stays on a version that cannot push.

So the plugin says it itself. Add the version to `upgrade.KNOWN_BAD` with one line of why,
and every session running it is told, on the board and in `claude-bp status`. That reaches
the person on the bad version, which release notes never do.

A version belongs there when it **broke something that worked** — not when a later release
improved on it. Everything is superseded eventually; that is not a defect.

## Branches

One branch, squash-merged, and that combination is what produced the merge dance in this
repository's history: squashing rewrites the commit, so the branch tip stops being an
ancestor of `main`, and the next push is rejected as non-fast-forward.

The fix is a repository setting, not a technique: **Settings → General → "Automatically
delete head branches"**. With it on, the branch disappears when the pull request merges,
the next push recreates it from `main`, and every push is a plain fast-forward.

Until then, the sequence that works without a force-push:

```
git fetch origin main
git checkout -B <branch> origin/main        # start from what shipped
# ... work, commit ...
git merge -s ours origin/<branch>           # absorb the stale pre-squash tip
git push -u origin <branch>
```

`-s ours` is safe **only** after checking that the remote tip carries nothing `main` does
not: `git diff origin/<branch> origin/main` must be empty. If it is not, something real is
on that branch and merging it away would delete it.
