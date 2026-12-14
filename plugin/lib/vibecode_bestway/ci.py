"""Where the checks run: locally before every push, or on a hosted runner.

Local is the default, and it is a considered default rather than a cheap one.

Hosted minutes are metered, and this product's operating mode is three to eight sessions
pushing all day — the same commit volume as a small team, billed to one account. Worse,
the feedback arrives minutes after the mistake and lands in an inbox, so the loop that
catches a broken test is asynchronous to the loop that wrote it. A pre-push hook runs the
same gates, for free, in time to stop the push.

Hosted CI is still worth enabling for a repository other people pull from, because a
pre-push hook binds only the machines that installed it, and a plugin that can be skipped
by not installing it is advisory. Both can run at once; they are not alternatives.

The hook is installed by default at setup. That is deliberate: an opt-in check that
nobody opted into is the same as no check, and this whole project exists because the
things that must hold cannot be left to anyone remembering them.
"""

from __future__ import annotations

import contextlib
import os
import re
import shutil
import stat
import subprocess
from collections.abc import Callable
from pathlib import Path

from . import formerly, hostos
from .gitctx import GitContext

HOOK_NAME = "pre-push"
MARKER = "# vibecode-bestway pre-push gate"

# The hook body is written once and `ensure` then skips, so fixes reached only new
# repositories; updating the plugin must update what it installed. Stamped, not compared:
# the body embeds the detected test command, so correct hooks legitimately differ.
STAMP = "# vibecode-bestway hook version:"
BACKUP_SUFFIX = ".vibecode-bestway.bak"

# A hook we displaced is moved here and CHAINED, never merely copied aside: a backed-up
# husky or lefthook hook silently stops running.
DISPLACED_NAME = "pre-push.vibecode-bestway-original"

# What this project called itself before it was renamed. A hook carrying the old marker is
# OURS and must be recognised to be upgraded (#146).
FOUNDER_OS_MARKER = "# founder-os pre-push gate"
FOUNDER_OS_DISPLACED_NAME = "pre-push.founder-os-original"
# Every marker a hook of ours has carried: this name's, the first one's, and 3.x's.
_OUR_MARKERS = (MARKER, FOUNDER_OS_MARKER, formerly.PRE_PUSH_MARKER)

# Set by `vbw-ci off`, read by `ensure`. Its whole job is to make an opt-out stick
# across the session start that would otherwise put the hook straight back.
DECLINED_NAME = "pre-push-declined"
CI_VARIABLE = "VIBECODE_BESTWAY_CI"
# The variable a hook from before card 0166 handed its `record-green` the tree in. That verb records
# nothing now; the name stays for the tests that hold `pre-tool` refusing it in front of the verb.
RAN_ON_VARIABLE = "VIBECODE_BESTWAY_RAN_ON"
WORKFLOW = ".github/workflows/check.yml"

# The verbs the hook once called to report what it watched. A session calling one recorded an
# observation nobody made, and a recorded green let this hook skip a red check (decision 0013).
# Since card 0166 they record nothing: the hook asks `vbw-ci run --push` to run its check,
# and the process reading the exit code writes the record. `pre-tool` still refuses the plain
# spelling, naming the run that counts.
HOOK_ONLY = ("record-green", "record-run")

# How the program is spelled on a command line: bare on PATH, by path, or behind the
# interpreter the hook itself uses — `python3 …/vbw-ci record-green`, the spelling a
# session reading the hook would copy first.
_PROGRAM_NAMES = {"vbw-ci", "vbw-ci.cmd", formerly.command("vbw-ci"), formerly.command("vbw-ci.cmd")}

# For a line the tokeniser declines: the program and the first word after its flags.
_VERB_IN_TEXT = re.compile(
    rf"(?:vbw|{formerly.COMMAND})-ci(?:\.cmd)?[\"']?\s+(?:-\S*\s+)*[\"']?(?P<verb>[a-z][a-z-]*)"
)


def verbs_run(command: str) -> list[str]:
    """The `vbw-ci` verbs a shell line runs, whichever way it names the program.

    Asked of what the line RUNS, never of its text: `grep record-green` and a commit
    message about `vbw-ci off` run neither (shellcmd, #76). A line the tokeniser
    cannot read falls back to the text, which is the direction every gate here fails in.
    """
    from . import shellcmd

    if not shellcmd.commands(command):
        return [found["verb"] for found in _VERB_IN_TEXT.finditer(command or "")]
    verbs = []
    for argv in shellcmd.acting(command):
        named = [i for i, token in enumerate(argv)
                 if shellcmd.program_name(token) in _PROGRAM_NAMES]
        if named:
            rest = [token for token in argv[named[0] + 1:] if not token.startswith("-")]
            # argparse's own default, so a bare `vbw-ci` reads as the look it is.
            verbs.append(rest[0] if rest else "status")
    return verbs


def forged_refusal(verb: str, test_command: list[str]) -> str:
    """What a session is told when it calls one of the hook's own verbs."""
    import shlex

    run = shlex.join(test_command) if test_command else ""
    return (
        f"vibecode-bestway: `vbw-ci {verb}` was the pre-push hook's bookkeeping, and "
        "it records nothing now, whoever calls it: a run goes on record only from the process "
        "that ran it and read its exit code, and a green on record is what lets that hook skip "
        "the suite on the next push.\n"
        "  A run counts when this plugin watched it: `vbw-ci run` runs, now, the check "
        "`git push` runs here and records it, so the push of that commit runs it no more; the "
        "Stop gate runs the suite when this turn ends, and a push runs it in the hook. A run by "
        "hand (`make ci`, `make check` in the shell) is not on record, so the push runs it "
        "again.\n"
        + (f"  {run}\n" if run else "")
        + "  git push"
    )


# The founder's word for the one switch that lives in this clone rather than in
# `config.json`. A founder pasting this refusal back is showing it, not saying it: the line is
# quoted, in backticks, inside a sentence of ours (`config.switches_in`).
OFF_REFUSAL = (
    "vibecode-bestway: `vbw-ci off` takes out the pre-push hook, which is the gate "
    "on this session's own pushes, and a gate the gated party can switch off is a "
    "suggestion.\n"
    "  This gate is switched by the founder, not by the session it is enforcing. If they "
    "want it off, one line from them — `pre_push off` — is the whole of it, and then: "
    "vbw-ci off\n"
    "  `vbw-ci status` says what runs where, and needs nobody's word."
)

# What git exports to every hook and the hook unsets before its checks, and `run` before its
# own: each one RETARGETS git (#151).
GIT_RETARGETING = (
    "GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_OBJECT_DIRECTORY", "GIT_COMMON_DIR",
    "GIT_ALTERNATE_OBJECT_DIRECTORIES", "GIT_PREFIX", "GIT_NAMESPACE", "GIT_QUARANTINE_PATH",
    "GIT_CONFIG_COUNT", "GIT_CONFIG_GLOBAL", "GIT_CONFIG_SYSTEM",
)
_UNSET = " ".join(GIT_RETARGETING)

# The Makefile targets the push's check runs, the first one the Makefile names: `check-fast`,
# the same checks with the suite across processes, before the serial `check` (#383). The hook's
# shell and `push_check` both read them here.
PUSH_TARGETS = ("check-fast", "check")

# `make check` when the project has one, because that is the command the founder already
# maintains and the one CI runs. The doctor otherwise, which needs no project setup at
# all — a repository with no checks of its own still gets its gates proven.
HOOK_TEMPLATE = f"""#!/bin/sh
{MARKER}
{STAMP} __VERSION__
# Runs this project's own checks before anything leaves the machine. Bypass with
# --no-verify when you genuinely need to push red work; that is a deliberate act and
# leaves a record, which a silently-skipped hosted run does not.
set -e

# Git exports these to every hook, and everything the checks run inherits them — so a
# test suite that shells out to git stops talking to its own sandboxes and starts talking
# to THIS repository. Measured, not feared: one push through this hook set core.bare=true
# on the live repository, replaced user.name/user.email with a test fixture's identity,
# deleted the `origin` remote and overwrote `main` with fixture commits. 1,062 tests
# "failed" because they were all operating on the wrong repository (#151).
#
# Unset rather than overridden: the checks must resolve the repository from the working
# directory, exactly as they do when a human runs them.
# Only the ones that RETARGET git. `GIT_EXEC_PATH` is deliberately left alone: it tells
# git where its own helpers live, and clearing it breaks git rather than protecting it.
unset {_UNSET}

# The checks run in their OWN process group, so that killing this hook kills them.
# Measured rather than assumed: a SIGTERM to the hook takes the hook and `make` with it
# and leaves the suite itself running, reparented to init, because it is a GRANDCHILD and
# a signal to one process is not a signal to a tree. Two of those then held a shared test
# database until they were killed by hand, and the next push sat in that project's own
# queue waiting for them (#198).
#
# `setsid` when there is one, and plain execution when there is not: a hook that refuses
# to run the checks because a convenience is missing would be a far worse failure than the
# one this prevents. The trap forwards to the group, which is the whole point — killing
# $! alone reproduces the bug exactly.
_group=""
_reap() {{
    if [ -n "$_group" ]; then kill -TERM "-$_group" 2>/dev/null || true; fi
}}
trap '_reap; exit 143' HUP INT TERM

# Whether this plugin's copy can run here, asked before any check runs: its runner, run with
# nothing to run, holds nothing and exits 0. Never read off the check's exit status, where a red
# check would fall through to a second run. Where it can, the plugin runs the push's check, one
# heavy run on the machine at a time, and records what it watched; where its copy is gone (an
# update's cleanup) or has no interpreter, the shell's tiers below run the check and record
# nothing.
_cbp_plugin=""
if __ONE_AT_A_TIME__ >/dev/null 2>&1; then
    _cbp_plugin=1
fi

_cbp_run() {{
    if [ -z "$_cbp_setsid" ]; then
        "$@"
        return $?
    fi
    setsid "$@" &
    _group=$!
    _cbp_status=0
    wait "$_group" || _cbp_status=$?
    _group=""
    return $_cbp_status
}}

_cbp_setsid=""
if command -v setsid >/dev/null 2>&1; then
    _cbp_setsid=1
fi

# A pre-push hook that was already here runs first, with the same stdin and arguments
# git gave us, and its refusal is still a refusal. Displacing a husky or lefthook hook
# without running it would switch off a check you rely on. Never a hook of ours, though:
# chained under that name it runs itself, and a push became `sh` forking until killed.
#
# What git hands the hook on stdin, a line per ref, is read once: that hook reads it too, and so
# does the check after it. Only when git runs the hook, which it does with the remote's name and
# address, and with the shell's own `read`: run by hand, a hook waited on a terminal for input.
_cbp_refs=""
_cbp_read=""
if [ "$#" -ge 2 ] && [ ! -t 0 ]; then
    _cbp_read=1
    while IFS= read -r _cbp_line || [ -n "$_cbp_line" ]; do
        _cbp_refs="$_cbp_refs$_cbp_line
"
    done
fi
_original="$(dirname "$0")/{DISPLACED_NAME}"
if [ -x "$_original" ] && ! grep -q '{MARKER}' "$_original" 2>/dev/null; then
    if [ -z "$_cbp_read" ]; then
        "$_original" "$@" || exit $?
    else
        printf '%s' "$_cbp_refs" | "$_original" "$@" || exit $?
    fi
fi

# A push that only deletes carries no code to check: each line git hands over names a local
# object of zeros. `git push origin --delete <branch>` waited on the whole suite, and failed
# after it once that branch's tree was gone (reported on 1.73.0).
_cbp_code=""
_cbp_seen=""
while read -r _cbp_local _cbp_sha _cbp_rest; do
    [ -n "$_cbp_local" ] || continue
    _cbp_seen=1
    case "$_cbp_sha" in *[!0]*) _cbp_code=1 ;; esac
done <<_CBP_REFS_
$_cbp_refs
_CBP_REFS_
if [ -n "$_cbp_seen" ] && [ -z "$_cbp_code" ]; then
    echo "vibecode-bestway: this push only deletes; there is no code to check." >&2
    exit 0
fi

# A pushed commit that is not HEAD is not what the check below runs on: that runs on this tree.
# Pushed from a tree at another commit, a correct commit was refused over this tree's failure,
# and a green of this tree would let an unchecked one through. Such a commit goes
# only on a green of the push's check on record for its own tree, and is never checked out here.
# At HEAD means HEAD's tree, peeled: an annotated tag at HEAD, or a commit with HEAD's tree, is
# what the check below runs on. Where this plugin's copy is gone, no record can be read, and the
# check runs on this tree as it did before, saying so.
_cbp_head="$(git rev-parse --verify --quiet 'HEAD^{{tree}}' 2>/dev/null || true)"
_cbp_at_head=""
while read -r _cbp_local _cbp_sha _cbp_rest; do
    case "$_cbp_sha" in *[!0]*) ;; *) continue ;; esac
    if [ "$(git rev-parse --verify --quiet "$_cbp_sha^{{tree}}" 2>/dev/null || true)" = "$_cbp_head" ] \
        && [ -n "$_cbp_head" ]; then
        _cbp_at_head=1
        continue
    fi
    if [ -z "$_cbp_plugin" ]; then
        echo "vibecode-bestway: this plugin's copy is gone, so no green on record for $_cbp_local" >&2
        echo "can be read; the push's check runs on this tree, which is not that commit's." >&2
        _cbp_at_head=1
        continue
    fi
    if ! __GREEN_COVERS__ --commit "$_cbp_sha" --ref "$_cbp_local" >/dev/null 2>&1; then
        echo "vibecode-bestway: refusing the push of $_cbp_local ($_cbp_sha): it is not the commit" >&2
        echo "checked out here, the push's check runs on this tree, and no green run of it is on" >&2
        echo "record for that commit's tree. Check it where it is checked out: 'vbw-ci run'" >&2
        echo "in a tree at it (git checkout $_cbp_sha), or push it from a tree at it." >&2
        exit 1
    fi
done <<_CBP_REFS_
$_cbp_refs
_CBP_REFS_
if [ -n "$_cbp_seen" ] && [ -z "$_cbp_at_head" ]; then
    echo "vibecode-bestway: every commit pushed is on record green for its own tree." >&2
    exit 0
fi

# Already proven on THIS EXACT TREE by the check below, so running it again cannot change the
# answer. The stamp is the tree hash, not a timestamp: a dirty tree stamps to nothing and a
# single edit changes it, and a green of another command, a Stop's pytest, covers nothing
# here, so the only thing this can skip is work already done. Five minutes a push, for an
# answer that could not differ.
if __GREEN_COVERS__ >/dev/null 2>&1; then
    exit 0
fi

# The plugin runs the push's check and writes down what it watched, a pass stamped with the tree
# read as the check began: the process that reads the exit code is the one that records it, so no
# second process reports a result anyone could report (card 0166). In its own group, as every
# check here, so the trap's kill reaches it and it stops its check's group in turn. Not behind
# __ONE_AT_A_TIME__ again: it already waits on the machine's one heavy run, and nested, that wait
# never ends.
if [ -n "$_cbp_plugin" ]; then
    _status=0
    _cbp_run __PUSH_RUN__ || _status=$?
    exit "$_status"
fi

# The project's own fast gate where its Makefile names one, `check-fast`: the same checks with
# the suite across processes. Its serial `make check` is for the release to run once, and run
# on every push it held each one for twenty to thirty minutes (#383).
_cbp_target={PUSH_TARGETS[1]}
if [ -f Makefile ] && grep -q '^{PUSH_TARGETS[0]}:' Makefile; then
    _cbp_target={PUSH_TARGETS[0]}
fi
if [ -f Makefile ] && grep -q "^$_cbp_target:" Makefile; then
    _status=0
    _cbp_run make "$_cbp_target" || _status=$?
    exit "$_status"
fi

__TEST_COMMAND__

# Nothing was baked in above, so ask the plugin directly. This resolves only when
# vbw is on your shell PATH — install.sh arranges that, the marketplace install
# does not, which is why the tier above exists at all.
_cmd="$(vbw-ci --print-test-command 2>/dev/null || true)"
if [ -n "$_cmd" ]; then
    _status=0
    _cbp_run sh -c "$_cmd" || _status=$?
    exit "$_status"
fi

# There used to be a `vbw-doctor` tier here, and it was wrong twice over. Proving
# THIS PLUGIN's gates fire is not evidence about the code being pushed, so a push of
# healthy code was rejected whenever the doctor tripped on the environment, and ~40s of
# self-test ran in place of anything belonging to the repository. And because a
# marketplace install puts the plugin's `bin/` on PATH, the tier fired exactly for the
# people who use this — while the test asserting the honest "nothing to run" line could
# only pass for someone who does not. CI was green for that reason.
#
# In this repository it closed a loop: pre-push found `check:`, `make check` was red
# inside a session for the reason above, so vibecode-bestway refused to let
# vibecode-bestway be pushed from a Claude Code session. Reported as issue #30.

# Allowed, and the reason is a true statement rather than a swallowed failure: this
# project has no `make check` target and had no test runner to detect.
echo "vibecode-bestway: nothing to run — no 'make check' target and no test runner" >&2
echo "was detectable here. Run 'vbw-ci local' once this project has a suite." >&2
exit 0
"""

# Rendered into __TEST_COMMAND__ when a runner WAS detected. The refusal at the end is
# the point: reaching it means this project has a suite that could not be run, and
# falling through to the tiers below would let the push go out reported as checked while
# nothing checked it. A gate that cannot verify must not pretend it did.
DETECTED_TIER = """# This project's own suite, detected when the hook was installed. It is baked in
# rather than resolved at push time because git hands a hook a stripped environment
# in which vbw is usually not on PATH. Re-run `vbw-ci` if the runner changes.
_runner={runner}
# The module a Python runner is told to run, which is part of the runner: a python3 that
# cannot import pytest is a missing runner, not a red suite. It was run anyway, so a green
# stdlib-unittest project was refused on "No module named pytest", and the refusal was
# recorded as a failed run of a suite that never started.
_module={module}
_missing=""
_remedy="Fix the environment, run 'vbw-ci local' if the runner changed,"
if ! command -v "$_runner" >/dev/null 2>&1; then
    _missing="$_runner is not on PATH"
elif [ -n "$_module" ] && ! "$_runner" -c "import $_module" >/dev/null 2>&1; then
    _missing="$_runner cannot import $_module"
    _remedy="Install it ($_runner -m pip install $_module), or name the command this project runs as test_command in .claude/vibecode-bestway/config.json and run 'vbw-ci local',"
fi
if [ -z "$_missing" ]; then
    # Captured off the command, never read back after an `if`: a condition that fails
    # with no `else` leaves $? at 0, and the first version of this recorded the failure
    # and then exited 0 — a push refused for fifty releases sailed through. Recorded by
    # nothing: this tier runs only where the plugin cannot, and a run is on record only from
    # the plugin's process that watched it (card 0166).
    _status=0
    _cbp_run sh -c {quoted} || _status=$?
    exit "$_status"
fi

echo "vibecode-bestway: $_missing, so this project's suite could not run." >&2
echo "Refusing the push rather than reporting a check that never happened." >&2
echo "$_remedy or push with --no-verify." >&2
exit 1"""

NO_RUNNER_TIER = "# (no test runner was detectable in this project at install time)"


def _push_run() -> str:
    """The command the hook runs its check through: this plugin's `run` in the hook's mode, which
    runs the push's check, reads its exit code and records what it watched (card 0166).

    Absolute, because a git hook runs with a stripped environment and cannot rely on
    `vbw-ci` being on PATH, the same reason the test command is baked rather than resolved.
    The hook used to run the check itself and then call `record-green` or `record-run` to report
    it, and any process could make that call: what a caller says passed is no evidence (decision
    0013), and the reading of shell lines that kept sessions from it missed every shape it did not
    spell out.
    """
    import sys
    from shlex import quote

    program = Path(__file__).resolve().parent.parent.parent / "bin" / "vbw-ci"
    return f"{quote(sys.executable)} {quote(str(program))} run --push"


def _green_check() -> str:
    """The command that answers whether this exact tree was already proven green.

    Absolute for the same reason as `_push_run`, and its FAILURE is the safe answer: the
    hook only skips when this exits 0, so a missing interpreter, a stripped environment or
    an unreadable record all mean the suite runs.
    """
    import sys
    from shlex import quote

    checker = Path(__file__).resolve().parent.parent.parent / "bin" / "vbw-ci"
    return f"{quote(sys.executable)} {quote(str(checker))} green-covers-tree"


def _lite(ctx: GitContext) -> bool:
    """Lite runs no check before a push, as the founder's profile promises. Setup writes no hook under lite, and a clone
    that ran full keeps the one it had, so the hook's two calls into this plugin, `green-covers-tree`
    and `run --push`, answer 0 at once here: the hook file stays, and a push runs nothing."""
    from . import config

    return config.profile(ctx) == config.LITE


def green_covers(ctx: GitContext, commit: str = "", ref: str = "") -> int:
    """`vbw-ci green-covers-tree`: exit 0 only when the push's OWN check was observed green
    on EXACTLY this tree, or on `commit`'s tree when named. The hook skips on 0 and runs on
    anything else, so every uncertain answer (no record, a dirty tree, an unreadable stamp) costs
    a run rather than granting a pass. A Stop's `pytest` green of this tree let the hook skip its
    `make check`, hence its own check. Says which way it went: 0 is also what a command that did
    nothing returns.
    """
    import shlex

    from . import evidence

    if _lite(ctx):
        print("covered: this clone runs lite, which runs no check before a push")
        return 0
    check = push_check(ctx)
    spelled = shlex.join(check) or "the push's check"
    if commit:
        covered = green_covers_commit(ctx, commit, ref, check)
        print(f"covered: `{spelled}` was observed green on {commit}'s tree" if covered
              else f"not covered: no green of `{spelled}` is on record for {commit}'s tree")
    else:
        covered = evidence.green_covers_tree(ctx, command=check)
        print(f"covered: `{spelled}` was observed green on this tree" if covered
              else f"not covered: `{spelled}` must run again on this tree")
    return 0 if covered else 1


def green_covers_commit(ctx: GitContext, commit: str, ref: str, check: list[str]) -> bool:
    """Whether a green of the push's `check` is on record for `commit`'s tree, on the branch git
    pushes it from or on this tree's branch. False when the commit cannot be read."""
    from . import evidence
    from .gitctx import _run

    tree = _run(["rev-parse", "--verify", "--quiet", f"{commit}^{{tree}}"], ctx.worktree_root,
                check=False).strip()
    branches = [ref.removeprefix("refs/heads/")] if ref.startswith("refs/heads/") else []
    return any(evidence.push_check_passed_on(ctx, tree, check, branch)
               for branch in [*branches, ctx.branch])


def hook_body(ctx: GitContext | None = None) -> str:
    """The hook script, with this project's own test command baked into the middle tier.

    Baked at install time rather than resolved at push time on purpose: a git hook runs
    with a stripped environment and cannot rely on `vbw` being on PATH, and a hook
    that silently finds nothing to run is the failure this whole module exists to avoid.
    The cost is that it goes stale if the project changes runner, which `vbw-ci`
    fixes and the comment in the script says so.
    """
    from shlex import quote

    command = []
    if ctx is not None:
        from . import config

        # The command the Stop gate runs: the founder's `test_command` when they declared
        # one, detection when not. Detection alone was baked here, so the one door a founder
        # has when detection is wrong — that key, in a file no session may write — reached
        # every surface except the hook that refuses their push.
        command = config.load(ctx).test_command

    from . import __version__

    rendered = NO_RUNNER_TIER
    if command:
        joined = " ".join(quote(part) for part in command)
        rendered = DETECTED_TIER.format(
            runner=quote(command[0]),
            module=quote(_module_run(command)),
            command=joined,
            quoted=quote(joined),
        )
    body = HOOK_TEMPLATE.replace("__TEST_COMMAND__", rendered)
    body = body.replace("__PUSH_RUN__", _push_run())
    body = body.replace("__GREEN_COVERS__", _green_check())
    body = body.replace("__ONE_AT_A_TIME__", _one_at_a_time())
    return body.replace("__VERSION__", __version__)


# The verb that runs a command as the machine's one heavy run, waiting for the run before it.
ONE_AT_A_TIME = "one-at-a-time"


def _one_at_a_time() -> str:
    """The command the hook puts in front of its checks, absolute as `_push_run` is. Run with
    nothing after its `--`, it holds nothing and exits 0: the hook's probe that it can run."""
    from shlex import quote

    return " ".join(quote(part) for part in _one_at_a_time_argv())


def _one_at_a_time_argv() -> list[str]:
    """`_one_at_a_time` as an argument list, for a run this program starts itself."""
    import sys

    runner = Path(__file__).resolve().parent.parent.parent / "bin" / "vbw-ci"
    return [sys.executable, str(runner), ONE_AT_A_TIME, "--"]


def heavy_lock() -> Path:
    """The machine's one lock for heavy runs, in the user's cache: one per machine, not per
    clone, because the clones share the machine that starves."""
    cache = os.environ.get("XDG_CACHE_HOME") or str(Path.home() / ".cache")
    return Path(cache) / "vibecode-bestway" / "heavy-run.lock"


def one_at_a_time(command: list[str]) -> int:
    """Run `command` once no other heavy run holds the machine, and return its exit status.

    Waits rather than fails, saying on stderr for whom and, once it runs, how long it waited.
    The OS releases the lock when its holder exits, even after a crash. The holder is
    described beside the lock for the next run to name.
    """
    import json
    import sys
    import time

    command = command[1:] if command[:1] == ["--"] else command
    if not command:
        return 0
    lock = heavy_lock()
    lock.parent.mkdir(parents=True, exist_ok=True)
    holder = lock.with_suffix(".json")
    with contextlib.ExitStack() as stack:
        began = time.monotonic()
        try:
            options = stack.enter_context(hostos.command_lock(lock, wait=False))
        except BlockingIOError:
            print(f"vibecode-bestway: waiting for the machine's heavy run: {_holder(holder)}",
                  file=sys.stderr, flush=True)
            options = stack.enter_context(hostos.command_lock(lock, wait=True))
            print(f"vibecode-bestway: waited {time.monotonic() - began:.0f}s for it; running "
                  "now", file=sys.stderr, flush=True)
        spelled = " ".join(command)
        holder.write_text(json.dumps({"pid": os.getpid(), "where": os.getcwd(),
                                      "command": spelled, "since": time.time()}),
                          encoding="utf-8")
        started = time.monotonic()
        code = subprocess.call(command, **options)
        _timed(lock, spelled, time.monotonic() - started)
    return code if code >= 0 else 128 - code


# How long each heavy command took the last time it ran to its end, kept beside the lock: what a
# run waiting behind it is told to expect (#10 of the YooKassa audit: a push waited behind another
# repository's `make check-fast` told only how long it had run so far). Written under the lock.
_TIMES = "heavy-run-times.json"
_TIMES_KEPT = 50


def _times(lock: Path) -> dict:
    from . import store

    times = store.read_json(lock.parent / _TIMES, default={})
    return times if isinstance(times, dict) else {}


def _timed(lock: Path, command: str, seconds: float) -> None:
    """Keep how long `command` took, and the newest `_TIMES_KEPT` commands' alone."""
    import json
    import time

    from . import store

    times = _times(lock)
    times[command] = [round(seconds), time.time()]
    newest = sorted(times.items(), key=lambda item: item[1][1] if isinstance(item[1], list)
                    and len(item[1]) == 2 else 0)[-_TIMES_KEPT:]
    with contextlib.suppress(OSError):
        store.atomic_write(lock.parent / _TIMES, json.dumps(dict(newest)) + "\n")


def _expected(lock: Path, command: str, ago: int) -> str:
    """How long the run holding the machine may still take, from its last run to its end."""
    took = _times(lock).get(command)
    if not (isinstance(took, list) and took and isinstance(took[0], (int, float))):
        return "no run of it has finished here before, so how long it takes is not known"
    left = int(took[0]) - ago
    return (f"its last run took {int(took[0])}s, so about {left}s more" if left > 0 else
            f"its last run took {int(took[0])}s, and this one is past that")


def _holder(path: Path) -> str:
    """The heavy run holding the machine, as the waiting one names it."""
    import json
    import time

    try:
        held = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return "a run that did not say what it is"
    if not isinstance(held, dict):
        return "a run that did not say what it is"
    ago = int(time.time() - float(held.get("since") or time.time()))
    return (f"`{held.get('command')}` in {held.get('where')} (pid {held.get('pid')}, {ago}s so far; "
            f"{_expected(path.with_suffix('.lock'), str(held.get('command')), ago)}). One heavy run "
            "at a time on this machine, whichever repository it is in: this one runs next")


def _module_run(command: list[str]) -> str:
    """The module a Python command runs with `-m` — `pytest` in `python3 -m pytest -q` —
    or "" when it runs none."""
    python = "python" in Path(command[0]).name
    return command[2] if python and len(command) > 2 and command[1] == "-m" else ""


def push_check(ctx: GitContext) -> list[str]:
    """The check `git push` runs in this tree, as the hook picks it: the first of
    `PUSH_TARGETS` the Makefile names, else the founder's test command the hook bakes in. []
    when the hook would run nothing."""
    from . import config

    try:
        makefile = (ctx.worktree_root / "Makefile").read_text(encoding="utf-8", errors="replace")
    except OSError:
        makefile = ""
    for target in PUSH_TARGETS:
        if re.search(rf"^{re.escape(target)}:", makefile, re.M):
            return ["make", target]
    return list(config.load(ctx).test_command or [])


def run(ctx: GitContext, push: bool = False, summary: bool = False) -> int:
    """`vbw-ci run`: the push's check, run now as the hook runs it and recorded as the hook
    records it, so the push of this commit skips its run (card 0156).

    A run in a session's own shell is no evidence (decision 0063); this one the plugin starts
    and reads the exit code of. Only on a committed tree, stamped with the tree as it began
    (`ran_on`): a pass over uncommitted work or a moving tree spares no push.
    `push` is the pre-push hook's own run (`vbw-ci run --push`, card 0166): it runs over
    uncommitted work too, a pass there stamped with no tree, and only ever `push_check`, never a
    caller-named command (a pass of `true` would count for the merge).
    """
    import sys

    from . import evidence

    if push and _lite(ctx):
        print("vibecode-bestway: this clone runs lite, which runs no check before a push "
              "(`vbw profile full` brings it back)", file=sys.stderr)
        return 0
    if push:
        # A hook of ours an older version stamped is replaced from inside its own push, as
        # `record-green` replaces one from before this mode: a session waiting on a pass is sent
        # back to `git push`, and only a session start rewrote the hook (card 0166).
        refresh(ctx)
    ran_on = evidence.tree_hash(ctx)
    if not ran_on and not push:
        print("vibecode-bestway: this tree has uncommitted work, and a pass over it could spare "
              "no push: a push carries commits. Commit it, then `vbw-ci run`.",
              file=sys.stderr)
        return 1
    command = push_check(ctx)
    refused = _not_run(command, ctx.worktree_root, push)
    if refused is not None:
        return refused
    code = _run_check(ctx, command, summary, ran_on)
    if code != 0:
        recorded = _landed(push, lambda: evidence.record_run(ctx, command, passed=False))
        if summary:
            return code
        spelled = " ".join(command)
        if recorded:
            print(f"recorded a FAILED run: {spelled} on {ctx.branch}")
            print(f"  {evidence._run_path(ctx)}")
        print(f"vibecode-bestway: `{spelled}` FAILED (exit {code}), and the push runs it again",
              file=sys.stderr)
        return code
    _record_check_pass(ctx, command, ran_on, push, summary)
    return 0


def _record_check_pass(ctx: GitContext, command: list[str], ran_on: str,
                       push: bool, summary: bool) -> None:
    """Record the same evidence in both modes and surface any outstanding failure."""
    from . import evidence

    cleared: list[bool] = []
    if _landed(push, lambda: cleared.append(evidence.record_green(ctx, command, ran_on=ran_on))):
        if not summary:
            _say_green(ctx, command, cleared[0], ran_on)
        elif evidence.red(ctx):
            print("A different recorded failure remains. Run its own command to clear it.")


def _check_log():
    """Keep the five most recent logs and anything still open in another runner."""
    import tempfile

    directory = heavy_lock().parent / "checks"
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    with contextlib.suppress(OSError):
        logs = sorted(directory.glob("run-*-*.log"), key=lambda p: p.stat().st_mtime_ns)
        for path in logs[:-4]:
            pid = path.name.split("-")[1]
            if re.fullmatch(r"[0-9]{1,9}", pid) and not hostos.pid_alive(int(pid)):
                hostos.unlink(path)
    return tempfile.NamedTemporaryFile(dir=directory, prefix=f"run-{os.getpid()}-",
                                       suffix=".log", delete=False)


def _check_excerpt(path: Path, code: int) -> tuple[str, list[str]]:
    """Quote what the tool reported. Only its exit status decides the run."""
    from collections import deque

    counts: deque[str] = deque(maxlen=3)
    tail: deque[str] = deque(maxlen=4)
    reasons: dict[str, None] = {}
    note = "Test counts unknown"
    with path.open(encoding="utf-8", errors="replace") as log:
        while chunk := log.readline(4096):
            line = re.sub(r"\x1b\[[0-9;?]*[A-Za-z]|[\x00-\x1f\x7f]", "", chunk).strip()
            if not line:
                continue
            if len(line) > 240:
                line = line[:150] + " ... " + line[-80:]
            tail.append(line)
            if re.search(r"\b(?:\d+ (?:passed|failed|errors?|tests?|skipped)|tests?(?: run)?:|"
                         r"test result:)", line, re.I):
                counts.append(line)
                note = "Reported counts only"
            # A green shard's "0 failed" must never crowd out the reason another failed.
            diagnostic = re.sub(r"\b(?:0 (?:failed|errors?|failures?)|(?:errors|failures)[:=] *0)\b",
                                "", line, flags=re.I)
            if len(reasons) < 5 and re.search(
                r"\b(?:errors?|fail(?:ed|ures?)?|panic|fatal|no tests? ran|"
                r"0 (?:tests?|items|passing|passed))\b|Error:", diagnostic, re.I
            ):
                reasons[line] = None
    if reasons:
        note = "Possible failure or empty run in output. Review the log"
    lines = dict.fromkeys([*reasons, *counts, *(tail if code else list(tail)[-1:])])
    return note, list(lines)


def _run_check(ctx: GitContext, command: list[str], summary: bool, ran_on: str) -> int:
    """Run the same check in both modes. Only a summary sends the two streams to a private file."""
    import sys
    import time

    argv = [*_one_at_a_time_argv(), *command]
    spelled = " ".join(command)
    if not summary:
        print(f"vibecode-bestway: running `{spelled}`, the check `git push` runs here", flush=True)
        return _in_its_own_group(argv, ctx.worktree_root)
    try:
        log = _check_log()
    except OSError as exc:
        print(f"Cannot save the check log ({exc}). Showing live output.", file=sys.stderr)
        log = None
    started = time.monotonic()
    with log or contextlib.nullcontext():
        code = _in_its_own_group(argv, ctx.worktree_root, log)
    _check_result(ctx, spelled, ran_on, code, time.monotonic() - started, log)
    return code


def _check_result(ctx: GitContext, spelled: str, ran_on: str, code: int, elapsed: float, log) -> None:
    """Distinguish a command's exit status from the output it reported."""
    import sys

    from . import evidence

    tree = f"tree {ran_on[:12]}" if ran_on else "dirty or unreadable tree"
    if evidence.tree_hash(ctx) != ran_on:
        tree += " (tree changed or dirty, no push covered)"
    status = "FAILED" if code else "completed"
    stream = sys.stderr if code else sys.stdout
    if len(spelled) > 320:
        spelled = spelled[:315] + " ..."
    print(f"`{spelled}` {status}, exit {code} in {elapsed:.1f}s, {tree}", file=stream)
    if log is not None:
        print(f"Log: {log.name}", file=stream)
        try:
            note, lines = _check_excerpt(Path(log.name), code)
            print(note, file=stream)
            for line in lines:
                print(f"  | {line}", file=stream)
        except OSError as exc:
            print(f"Cannot read the check log ({exc}).", file=stream)


def _landed(push: bool, record: Callable[[], object]) -> bool:
    """Write a run's record, and whether it landed. In the hook's run a write Tier B refuses
    (read-only, full, a file held on Windows) is said in one line and the push goes by its check:
    the hook ran its recorder with `|| true`, since a push that passed its checks is never refused
    because the bookkeeping did not land (card 0166 review). `vbw-ci run` exists for its
    record, so there it is the error it is."""
    import sys

    try:
        record()
    except OSError as unwritten:
        if not push:
            raise
        print(f"vibecode-bestway: the run's record did not land ({unwritten}); the push goes by "
              "its check, and the next push runs it again", file=sys.stderr)
        return False
    return True


def _not_run(command: list[str], root: Path, push: bool) -> int | None:
    """Why `run` runs nothing here, said, and its exit status; None when the check can run."""
    import sys

    if not command and push:
        # Allowed, and the reason is a true statement rather than a swallowed failure, as the
        # hook's last tier says it.
        print("vibecode-bestway: nothing to run — no 'make check' target and no test runner\n"
              "was detectable here. Run 'vbw-ci local' once this project has a suite.",
              file=sys.stderr)
        return 0
    if not command:
        print("vibecode-bestway: nothing to run: no `make check` target and no test_command "
              "here, and the push runs nothing either.")
        return 0
    missing = _missing_runner(command, root)
    if missing and push:
        # The hook's own refusal, as its baked tier says it where the plugin cannot run.
        module = _module_run(command)
        remedy = (f"Install it ({command[0]} -m pip install {module}), or name the command this "
                  "project runs as test_command in .claude/vibecode-bestway/config.json and run "
                  "'vbw-ci local'," if module and missing.endswith(f"import {module}") else
                  "Fix the environment, run 'vbw-ci local' if the runner changed,")
        print(f"vibecode-bestway: {missing}, so this project's suite could not run.\n"
              "Refusing the push rather than reporting a check that never happened.\n"
              f"{remedy} or push with --no-verify.", file=sys.stderr)
        return 1
    if missing:
        print(f"vibecode-bestway: {missing}, so the push's check cannot run here. Nothing is "
              "recorded; the push refuses for the same reason.", file=sys.stderr)
        return 1
    return None


def _say_green(ctx: GitContext, command: list[str], cleared: bool, ran_on: str) -> None:
    """What a watched pass put on record, as `record-green` said it, and whether it spares a push."""
    from . import evidence

    spelled = " ".join(command)
    print(f"recorded green: {spelled} on {ctx.branch}")
    print(f"  {evidence._green_path(ctx)}")
    if cleared:
        print("  cleared the recorded failure for this branch")
    elif evidence.red(ctx):
        # The one sentence every surface says it with, which names the run that clears it:
        # "only that same command passing" named none a session could make (#287).
        print(f"  a recorded failure REMAINS: {evidence.red_problem(ctx)}")
    if evidence.green_covers_tree(ctx, command=command):
        print(f"vibecode-bestway: `{spelled}` passed and is on record for this commit: its "
              "push runs it no more")
    elif not ran_on:
        print(f"vibecode-bestway: `{spelled}` passed over uncommitted work, so it spares no "
              "push")
    else:
        print(f"vibecode-bestway: `{spelled}` passed, but the tree moved while it ran, so "
              "it spares no push: `vbw-ci run` again on the commit to push")


def _missing_runner(command: list[str], root: Path) -> str:
    """Why the founder's test command cannot start here, as the hook's baked tier refuses it, or
    "". A runner that is not there is not a red check, and is never recorded as one."""
    if command[0] == "make" and len(command) == 2 and command[1] in PUSH_TARGETS:
        return "" if shutil.which("make") else "make is not on PATH"
    if not shutil.which(command[0]):
        return f"{command[0]} is not on PATH"
    module = _module_run(command)
    if module and subprocess.run([command[0], "-c", f"import {module}"], cwd=str(root),
                                 capture_output=True, timeout=60).returncode != 0:
        return f"{command[0]} cannot import {module}"
    return ""


def _in_its_own_group(argv: list[str], cwd: Path, log=None) -> int:
    """Run `argv` in its own process group, as the hook's `_cbp_run` does, and return its exit
    status. Stopped by SIGTERM, SIGINT or SIGHUP, it stops the whole group and exits as the hook's
    trap does: killing the child alone leaves the suite running, reparented to init (#198)."""
    import signal

    env = {key: value for key, value in os.environ.items() if key not in GIT_RETARGETING}
    child: subprocess.Popen | None = None
    held: list[int] = []

    def stop(signum: int, _frame: object) -> None:
        # Until Popen hands the check over there is no group to stop, and raising here, inside
        # Popen once the check has started, left it running in its own session (card 0162):
        # the signal is held, and acted on once the check is held.
        if child is None:
            held.append(signum)
            return
        _end_check(child, signum)

    caught = [getattr(signal, name) for name in ("SIGTERM", "SIGINT", "SIGHUP")
              if hasattr(signal, name)]
    before = {signum: signal.signal(signum, stop) for signum in caught}
    try:
        try:
            child = subprocess.Popen(argv, cwd=str(cwd), env=env, start_new_session=True,
                                     stdout=log, stderr=subprocess.STDOUT if log else None)
        finally:
            if held:
                _end_check(child, held[0])
        code = child.wait()
    finally:
        for signum, handler in before.items():
            signal.signal(signum, handler)
    return code if code >= 0 else 128 - code


def _end_check(child: subprocess.Popen | None, signum: int) -> None:
    """Stop a check's whole group, or the check alone where there are no process groups
    (Windows), and exit as the hook's trap does."""
    if child is not None and not hostos.kill_group(child.pid, force=False):
        with contextlib.suppress(OSError):
            child.terminate()
    raise SystemExit(128 + signum)


def stamped_version(ctx: GitContext) -> str:
    """The plugin version that wrote the installed hook, or "" when there is none."""
    try:
        text = hook_path(ctx).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""
    for line in text.splitlines():
        for stamp in (STAMP, formerly.PRE_PUSH_STAMP):
            if line.startswith(stamp):
                return line[len(stamp):].strip()
    # Ours, but from before stamping existed — in any spelling. Any stamped version
    # is newer than that, so "0" is what makes `refresh()` rewrite it.
    return "0" if any(marker in text for marker in _OUR_MARKERS) else ""


def refresh(ctx: GitContext) -> bool:
    """Replace our own hook when it was written by an older plugin.

    At its own path, and only over our own file: `install()` displaces whatever was at this path
    into `pre-push.vibecode-bestway-original` and chains it. Reusing that path here
    would move OUR hook onto theirs and destroy the founder's husky or lefthook script,
    which this module must never do.
    """
    from . import __version__

    current = stamped_version(ctx)
    if not current or current == __version__:
        return False
    _carry_the_displaced_hook(ctx)
    from . import store

    try:
        # Replaced, never rewritten in place: `record-green` refreshes the hook from inside a push
        # that hook is running (card 0166), and a shell reads its script as it goes, so the same
        # file rewritten under it would run whatever stands at its offset in the new body.
        store.atomic_write(hook_path(ctx), hook_body(ctx), mode=0o755)
        _make_executable(hook_path(ctx))
    except OSError:
        return False
    return True


def before_a_push(ctx: GitContext) -> bool:
    """Replace a hook of ours an older version stamped before a session's `git push` runs it.

    A chat open across an update pushed through the old body, which records nothing since card
    0166 (#506, card 0181), so `pre-tool` calls this for each tree a push runs in. Never arms
    (that is `ensure`'s), never touches a foreign hook (`stamped_version` is "" for one), never
    writes where every repository reads hooks. A current or foreign hook costs one `git config` read.
    """
    from . import __version__

    if stamped_version(ctx) in ("", __version__) or shared_hooks(ctx):
        return False
    return refresh(ctx)


def _carry_the_displaced_hook(ctx: GitContext) -> None:
    """Move a hook an OLD name displaced to where the new body looks for it.

    The old bodies chained `pre-push.founder-os-original` and, through 3.x, the name in
    `formerly.PRE_PUSH_DISPLACED`; the new one `pre-push.vibecode-bestway-original`. Rewriting
    without moving would leave the founder's hook unreferenced and silently not running. Never
    overwrites an existing file under the new name.
    """
    new = hooks_dir(ctx) / DISPLACED_NAME
    for name in (FOUNDER_OS_DISPLACED_NAME, formerly.PRE_PUSH_DISPLACED):
        old = hooks_dir(ctx) / name
        with contextlib.suppress(OSError):
            if hostos.exists(old) and not hostos.exists(new):
                hostos.replace(old, new)


# The scopes whose core.hooksPath names a directory belonging to this repository. A GLOBAL (or
# system) hooksPath points every repository at one directory, and a hook baked for one
# repository must not be written there.
_OWN_SCOPES = ("local", "worktree")


def _hooks_setting(ctx: GitContext) -> tuple[str, str]:
    """core.hooksPath as git resolves it here: (scope, path), or ("", "") when unset.

    `--type=path` because git expands a leading `~/` in this value when it runs hooks and a
    plain `--get` does not: `~/.githooks` put the hook in a directory literally named `~`
    inside the repository, which git never reads and `git status` then listed as untracked.
    """
    proc = _read_hooks_path(ctx, "--show-scope", "--type=path")
    if proc.returncode == _UNKNOWN_OPTION:
        return _hooks_setting_scope_by_scope(ctx)
    scope, _, value = proc.stdout.rstrip("\n").partition("\t")
    return (scope, value) if proc.returncode == 0 and value else ("", "")


# What git exits with for an option it does not know. `--show-scope` arrived in 2.26.
_UNKNOWN_OPTION = 129


def _hooks_setting_scope_by_scope(ctx: GitContext) -> tuple[str, str]:
    """The same answer from a git older than 2.26, which cannot say where a value came from.

    Treated as unset, a hooks directory this repository's own config names — husky's —
    would be passed over for one git never reads. So this repository's config is asked
    first, and a value only some other config holds is not this repository's to write in.
    """
    own = _read_hooks_path(ctx, "--local", "--path").stdout.strip()
    if own:
        return "local", own
    other = _read_hooks_path(ctx, "--path").stdout.strip()
    return ("global", other) if other else ("", "")


def _read_hooks_path(ctx: GitContext, *flags: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["git", "config", *flags, "--get", "core.hooksPath"],
        cwd=str(ctx.worktree_root), capture_output=True, encoding="utf-8", errors="surrogateescape", timeout=30,
    )


def hooks_dir(ctx: GitContext) -> Path:
    """Honour core.hooksPath, or a repo that configured one gets a hook nothing reads.

    Worktrees share the common directory's hooks, which is what we want: the gate should
    not depend on which checkout the push happens from.
    """
    _, configured = _hooks_setting(ctx)
    if configured:
        path = Path(configured)
        return path if path.is_absolute() else ctx.worktree_root / path
    return ctx.common_dir / "hooks"


def shared_hooks(ctx: GitContext) -> str:
    """The scope of a core.hooksPath that is not this repository's own, or "".

    Where it is, git runs the hooks in that directory for every repository that reads the
    same config, and nothing written for this one belongs there.
    """
    scope, configured = _hooks_setting(ctx)
    return scope if configured and scope not in _OWN_SCOPES else ""


def _shared_note(ctx: GitContext, scope: str) -> str:
    """Why the hook was not installed, and the two commands that give this repository one."""
    from shlex import quote

    return (
        f"not installed: core.hooksPath comes from your {scope} git config "
        f"({hooks_dir(ctx)}), so git runs the hooks in that one directory for every "
        "repository that reads it — and this hook carries this repository's own checks.\n"
        "  To check this repository's pushes, give it a hooks directory of its own (copy in "
        "any of the shared hooks it still needs first), then install:\n"
        f"    git config core.hooksPath {quote(str(ctx.common_dir / 'hooks'))}\n"
        "    vbw-ci local"
    )


def hook_path(ctx: GitContext) -> Path:
    return hooks_dir(ctx) / HOOK_NAME


def installed(ctx: GitContext) -> bool:
    """Ours, in either spelling of our name.

    The old spelling has to count, or `ensure()` treats our own hook as a stranger's and
    DISPLACES it — chaining `exec make check` in front of a body that then runs the suite
    a second time. Worse than the staleness it was trying to fix.
    """
    return our_hook(hook_path(ctx))


def our_hook(path: Path) -> bool:
    """Whether the file at `path` is a hook this plugin wrote, under any name it has had."""
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return False
    return any(marker in text for marker in _OUR_MARKERS)


def _make_executable(path: Path) -> None:
    path.chmod(path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


def _write_new_file(path: Path, body: str) -> None:
    """Create the hook, refusing to follow a symlink that appeared under us.

    The displacement above already moves any existing entry aside, so by the time we
    get here the path should be free — but `write_text` follows a symlink, and a
    symlink is precisely what husky and lefthook leave at this path. O_EXCL|O_NOFOLLOW
    turns "something raced us, or the displacement missed a case" into an error
    instead of into a founder's tracked source file being overwritten in place.
    """
    flags = os.O_CREAT | os.O_EXCL | os.O_WRONLY | getattr(os, "O_NOFOLLOW", 0)
    fd = os.open(str(path), flags, 0o755)
    try:
        os.write(fd, body.encode("utf-8"))
    finally:
        os.close(fd)
    _make_executable(path)


def _declined_path(ctx: GitContext):
    from .store import tier_b

    return tier_b(ctx, DECLINED_NAME)


def declined(ctx: GitContext) -> bool:
    """Did a human take this hook out on purpose?

    Tier B, because that is exactly the lifetime of the thing it describes: a git hook
    is per-clone and never committed, and so is the decision to be rid of one. Recording
    it in Tier A would push one machine's opt-out onto every other checkout of the branch.
    """
    return hostos.exists(_declined_path(ctx))


def ensure(ctx: GitContext) -> tuple[bool, str]:
    """Arm the gate if it is absent and nobody declined it. Returns (changed, note).

    `Setup` fires only on `--init`, so an ordinary `/plugin install` left pushes unguarded.
    SessionStart reliably fires, so it arms this. Skipped once the hook exists; done under the
    install lock, so concurrent sessions produce one hook, never one that chains itself.
    """
    if shared_hooks(ctx):
        # Nothing of this repository's goes where every repository reads hooks, and nothing
        # is said about it at a session start either: `vbw-ci status` and `local` do.
        return False, ""
    from . import store

    try:
        with _installing(ctx):
            if installed(ctx):
                # Installed, but possibly by an older plugin. An upgrade that fixes the hook
                # has to reach the repositories that already have one, or the fix ships to
                # nobody who was already using it.
                return (True, "refreshed") if refresh(ctx) else (False, "")
            if declined(ctx):
                return False, ""
            return _arm(ctx)
    except (store.LockTimeout, OSError):
        # A sibling has held the lock for as long as a start will wait — it is arming this
        # same gate — or there was no lock to be had. Either way this start arms nothing,
        # and the next one looks again.
        return False, ""


# `ensure` and `install` hold this while they look at the hooks directory and change it.
# Looking and moving were separate steps, and three to eight sessions start at once: one
# that looked before a sibling wrote its hook then moved that hook onto the founder's —
# their hook gone, and ours chained to itself, so the next push forked `sh` until killed.
INSTALL_LOCK = "pre-push-install.lock"


def _installing(ctx: GitContext):
    from . import store

    return store.file_lock(store.tier_b(ctx, INSTALL_LOCK))


def install(ctx: GitContext) -> tuple[bool, str]:
    """Put the hook in place, chaining any hook already there. Returns (changed, note)."""
    shared = shared_hooks(ctx)
    if shared:
        return False, _shared_note(ctx, shared)
    # Asking for it back is consent, and it has to clear the opt-out or `vbw-ci local`
    # would appear to work and be undone by the next session start.
    with contextlib.suppress(OSError):
        _declined_path(ctx).unlink(missing_ok=True)
    from . import store

    try:
        with _installing(ctx):
            return _update(ctx) if installed(ctx) else _arm(ctx)
    except store.LockTimeout:
        return False, "another session is installing the pre-push hook right now; run this again"


def _arm(ctx: GitContext) -> tuple[bool, str]:
    """Write our hook, chaining whatever is at its path. Called holding the install lock."""
    path = hook_path(ctx)
    displaced = ""
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        if hostos.is_symlink(path) or hostos.exists(path):
            if our_hook(path):
                # Written since this session looked, by one that does not take the lock — an
                # older copy of this plugin still running in another session. Displacing it
                # is how ours came to be chained to itself.
                return False, f"pre-push hook already installed: {path}"
            # Moved with the mode it has. git runs a hook only when it is executable, and
            # clearing the bit is how a founder switches one off: setting it here ran their
            # disabled deploy hook on the next push, and `off` put it back enabled for good.
            # Through a symlink the chmod also landed on the tracked script it points at.
            displaced = _displace(path)
            if not displaced:
                return False, (
                    f"not installed: {path} and {DISPLACED_NAME} beside it are two different "
                    "hooks of yours, and chaining the first would overwrite the second. Remove "
                    "the one you no longer need, then: vbw-ci local"
                )
        _write_new_file(path, hook_body(ctx))
    except OSError as exc:
        return False, f"could not install the pre-push hook: {exc}"

    if displaced:
        return True, (
            f"installed {path}\n"
            f"  Your existing {HOOK_NAME} was moved to {displaced} and now runs FIRST, "
            "before these checks. Nothing it used to refuse is allowed through."
        )
    return True, f"installed {path}"


def _displace(path: Path) -> str:
    """Move the hook at `path` to where ours chains it. Its new name, or "" when that would
    overwrite a different hook already chained there.

    Move, never copy: husky and lefthook symlink pre-push at a tracked script, and
    `write_text` writes THROUGH a symlink. Never over anything: `os.link` refuses an existing
    target, where `os.replace` let two concurrent sessions move one's hook onto the founder's.
    """
    target = path.parent / DISPLACED_NAME
    if our_hook(target):
        # Ours, chained as the founder's — what that race left behind: a hook that runs
        # itself. Nothing of theirs is in it to keep.
        target.unlink()
    elif _same_hook(path, target):
        # Already chained. husky and lefthook rewrite the hook they own, and what was moved
        # aside last time is this same hook.
        path.unlink()
        return target.name
    try:
        os.link(path, target, follow_symlinks=False)
    except FileExistsError:
        return ""
    except (NotImplementedError, OSError):
        # No hard links here. Looked at, then moved: the install lock is what keeps a
        # sibling out of the gap between the two.
        if hostos.is_symlink(target) or hostos.exists(target):
            return ""
        hostos.replace(path, target)
        return target.name
    path.unlink()
    return target.name


def _same_hook(one: Path, other: Path) -> bool:
    """Whether two entries are the same hook: one link target, or one content."""
    try:
        if hostos.is_symlink(one) or hostos.is_symlink(other):
            return hostos.is_symlink(one) and hostos.is_symlink(other) and os.readlink(one) == os.readlink(other)
        return one.read_bytes() == other.read_bytes()
    except OSError:
        return False


def _update(ctx: GitContext) -> tuple[bool, str]:
    """`install` over a hook that is already ours. Returns (changed, note).

    Installed is not current: `install` must upgrade a stale hook (#85). Not routed through
    `ensure()`, which honours the opt-out: asking for the hook back is consent, and `install`
    has cleared it by now.
    """
    from . import __version__

    before = stamped_version(ctx) or "unknown"
    if refresh(ctx):
        return True, f"pre-push hook updated {before} -> {__version__}"
    if _rebaked(ctx):
        return True, f"pre-push hook rewritten for this project as it is now ({__version__})"
    return False, f"pre-push hook already current ({__version__})"


def _rebaked(ctx: GitContext) -> bool:
    """Rewrite our hook when this project would now get a different one. True when it did.

    This command is the remedy the hook itself names — "run 'vbw-ci local' if the
    runner changed" — and it compared versions only: a hook of this version still baking
    `go`, in a project that had moved to `make test`, was reported "already current" and
    every push stayed refused. Here and not at a session start, which keeps comparing
    versions: the body carries the interpreter that wrote it, and eight sessions each
    rewriting it in their own would churn a file the founder may be reading.
    """
    path = hook_path(ctx)
    body = hook_body(ctx)
    try:
        if path.read_text(encoding="utf-8", errors="replace") == body:
            return False
        path.write_text(body, encoding="utf-8")
        _make_executable(path)
    except OSError:
        return False
    return True


def remove(ctx: GitContext) -> tuple[bool, str]:
    """Take the hook out and put back whatever was there before it."""
    # Recorded before the unlink, and recorded even when there was nothing to remove, so
    # that `off` means "stay off". Without this, SessionStart re-arms what the founder
    # just switched off and the only way to keep it off is to keep running `off` — which
    # is not a tool obeying its owner, it is a tool arguing with them.
    with contextlib.suppress(OSError):
        from . import store

        store.ensure_dir(_declined_path(ctx).parent)
        _declined_path(ctx).write_text("", encoding="utf-8")

    if not installed(ctx):
        return False, "no vibecode-bestway pre-push hook installed"
    return True, take_out(ctx)


def take_out(ctx: GitContext) -> str:
    """Unlink our hook and put back what it displaced. Returns what was done, for a person.

    Apart from `remove` because not every removal is somebody declining the gate: a hook in
    a directory every repository reads was only ever in the wrong place, and an opt-out
    recorded for it would leave this repository unguarded once it has hooks of its own.
    """
    path = hook_path(ctx)
    path.unlink(missing_ok=True)

    displaced = path.parent / DISPLACED_NAME
    if our_hook(displaced):
        # Ours chained as theirs, by two sessions arming at once before that was locked.
        # Put back, it would be this hook again — calling itself.
        displaced.unlink()
    if hostos.is_symlink(displaced) or hostos.exists(displaced):
        hostos.replace(displaced, path)
        return f"removed, and put your original {HOOK_NAME} back"

    # The old shape, still honoured so an install from before the chaining change can be
    # undone by a plugin from after it.
    for suffix in (BACKUP_SUFFIX, formerly.PRE_PUSH_BACKUP_SUFFIX):
        backup = path.with_suffix(path.suffix + suffix)
        if hostos.exists(backup):
            path.write_text(backup.read_text(encoding="utf-8", errors="replace"), encoding="utf-8")
            _make_executable(path)
            backup.unlink(missing_ok=True)
            return f"removed, and restored the previous {HOOK_NAME}"
    return "removed. Nothing checks your pushes from this machine now."


def workflow_state(ctx: GitContext) -> str:
    """`absent`, `gated` (opt-in, costs nothing) or `always` (runs on every push)."""
    path = ctx.worktree_root / WORKFLOW
    if not hostos.is_file(path):
        return "absent"
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return "absent"
    return "gated" if CI_VARIABLE in text or formerly.CI_VARIABLE in text else "always"


def _foreign_workflows(ctx: GitContext) -> int:
    """How many workflows this repository has that are not the one we ship."""
    directory = ctx.worktree_root / ".github" / "workflows"
    try:
        return sum(
            1
            for entry in directory.iterdir()
            if hostos.is_file(entry)
            and entry.suffix in (".yml", ".yaml")
            and entry.name != Path(WORKFLOW).name
        )
    except OSError:
        return 0


# How long `gh` may take to answer. It talks to the network, and a `gh` that hung held
# `vbw status` for a minute and then ended it in a TimeoutExpired traceback, with not
# one line of the view printed. Unknown is an answer; a traceback is not.
_GH_LOOK_SECONDS = 10
_GH_SET_SECONDS = 30


def hosted_enabled(ctx: GitContext) -> bool | None:
    """Whether the hosted workflow is switched on. None when it cannot be determined."""
    if not shutil.which("gh"):
        return None
    try:
        proc = subprocess.run(
            ["gh", "variable", "list", "--json", "name,value"],
            cwd=str(ctx.worktree_root), capture_output=True, encoding="utf-8", errors="surrogateescape",
            timeout=_GH_LOOK_SECONDS,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if proc.returncode != 0:
        return None
    import json

    try:
        entries = json.loads(proc.stdout or "[]")
    except json.JSONDecodeError:
        return None
    # Under the new name, else the one a repository set before 4.0.0 (`formerly.CI_VARIABLE`).
    named = {entry.get("name"): entry.get("value", "") for entry in entries if isinstance(entry, dict)}
    for name in (CI_VARIABLE, formerly.CI_VARIABLE):
        if name in named:
            return str(named[name]).strip().lower() == "on"
    return False


def set_hosted(ctx: GitContext, on: bool) -> tuple[bool, str]:
    """Flip the repository variable the workflow is gated on."""
    if workflow_state(ctx) == "absent":
        return False, f"no {WORKFLOW} in this repository"
    by_hand = (
        f"    gh variable set {CI_VARIABLE} --body {'on' if on else 'off'}\n"
        "or Settings -> Secrets and variables -> Actions -> Variables."
    )
    if not shutil.which("gh"):
        return False, f"gh is not installed, so set it by hand:\n{by_hand}"
    try:
        proc = subprocess.run(
            ["gh", "variable", "set", CI_VARIABLE, "--body", "on" if on else "off"],
            cwd=str(ctx.worktree_root), capture_output=True, encoding="utf-8", errors="surrogateescape",
            timeout=_GH_SET_SECONDS,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        return False, f"gh did not answer ({type(exc).__name__}), so set it by hand:\n{by_hand}"
    if proc.returncode != 0:
        return False, f"gh refused: {(proc.stderr or proc.stdout).strip()[:300]}"
    return True, f"hosted CI is now {'on' if on else 'off'} for this repository"


def status_lines(ctx: GitContext) -> list[str]:
    """What runs where, in the terms a founder cares about: cost and coverage."""
    shared = shared_hooks(ctx)
    local = installed(ctx) and not shared
    out = [f"local pre-push: {'ON — ' + str(hook_path(ctx)) if local else 'OFF'}"]
    if shared:
        out[0] += (f" — core.hooksPath comes from your {shared} git config, which every "
                   "repository reads, so no hook of this repository's goes there")

    state = workflow_state(ctx)
    if state == "absent":
        # "no workflow in this repository" was a claim about the repository made from a
        # test for one specific file. A repo with four workflows of its own was told it
        # had none, beside another line of the same output that had found them — the wrong
        # one sounded authoritative.
        others = _foreign_workflows(ctx)
        if others:
            # Not "`vbw-ci github` adds one": that command switches a workflow gated on
            # VIBECODE_BESTWAY_CI and writes none, so it refused the very step this named.
            out.append(f"hosted CI:      {others} workflow(s) of your own, none of them ours")
        else:
            out.append("hosted CI:      no workflow in this repository")
    elif state == "always":
        out.append("hosted CI:      present and UNGATED — every push spends minutes")
    else:
        enabled = hosted_enabled(ctx)
        where = {True: "ON", False: "off", None: "unknown (gh unavailable)"}[enabled]
        out.append(f"hosted CI:      gated on {CI_VARIABLE}, currently {where}")

    if not local:
        out.append("")
        fix = "says how to give this repository hooks of its own" if shared else "fixes that"
        out.append(f"Nothing checks a push from this machine. `vbw-ci local` {fix}.")
    return out
