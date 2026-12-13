"""Shared fixtures — and, before anything else, a sandbox HOME.

Set HERE and not only in `conftest.py` because `make test` runs unittest, which never loads
a conftest: the sandbox appeared to work under pytest while the gate that actually decides
whether a release ships was still writing to whoever ran it. Found by the test that asserts
this, on the first full run after it was written (#121).

Every test module imports this one, so the environment is set before any test executes,
whichever runner is driving.
"""

from __future__ import annotations

import os as _os
import sys as _sys
import tempfile as _tempfile

_sys.path.insert(0, _os.path.join(_os.path.dirname(_os.path.dirname(_os.path.abspath(__file__))),
                                  "plugin", "lib"))
from claude_bestpractice import hostos as _hostos  # noqa: E402

# Removed when the process that made it ends; one handed down by a parent process is the parent's.
# Never removed until 2.29.5: one directory per test process, 182 in the founder's %TEMP% (card 0126).
if not _os.environ.get("CLAUDE_BP_TEST_HOME"):
    import atexit as _atexit

    _os.environ["CLAUDE_BP_TEST_HOME"] = _tempfile.mkdtemp(prefix="claude-bestpractice-home-")
    _atexit.register(_hostos.remove_tree, _os.environ["CLAUDE_BP_TEST_HOME"])
# This process's home, as `RepoCase.setUp` keeps it fresh (see there).
_HOME = _os.environ["CLAUDE_BP_TEST_HOME"]

# Every home a program reads, on every system (`hostos.sandbox_env`, the doctor's sandbox too):
# HOME, and Windows' USERPROFILE, APPDATA and LOCALAPPDATA, where gh keeps its config.
#
# And nothing of the Claude Code session the suite may run under: every variable it exports,
# as CI has none of them. Named one by one, the list was always one short. Every process a test
# starts carried the session's id and child flag, so a fixture's server kept its tree (#310);
# then its messaging socket and token, so a fixture's "feat/other was merged" was delivered
# into the live session running the suite; and `CLAUDE_CONFIG_DIR` points past the sandbox
# HOME at the founder's own. The tests about these set them on what they start. The plugin's
# own switches (`CLAUDE_BP_*`, `CLAUDE_BESTPRACTICE_*`) are the suite's, and stay, as do its
# runner's (`tools/run_tests.py` puts `tests/` and the library on PYTHONPATH; pytest and coverage
# talk to their workers through PYTEST_* and COV_CORE_*). Nothing else of the shell the suite was
# started from comes in: the GIT_DIR and GIT_INDEX_FILE a git hook exports would point every
# fixture's git at the founder's repository. git keeps its config: the tests about a global
# `core.hooksPath` write one into the sandbox home.
_hostos.enter_sandbox(_os.environ["CLAUDE_BP_TEST_HOME"],
                      keep=("CLAUDE_BP_", "CLAUDE_BESTPRACTICE_", "PYTHONPATH", "PYTEST_",
                            "COV_CORE_", "COVERAGE_"), git=False)
# Not the suite's switch but the running plugin's: an old copy that handed over to a newer one
# marks its children with it (`upgrade.LOADED_FROM`). The pre-push hook runs `make check-fast`
# through such a copy, and the suite then read the live chat's "started on 2.25.0" as its own.
_os.environ.pop("CLAUDE_BESTPRACTICE_LOADED_FROM", None)


import atexit
import contextlib
import json
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

import forked_hook

REPO_ROOT = Path(__file__).resolve().parent.parent
LIB = REPO_ROOT / "plugin" / "lib"
BIN = REPO_ROOT / "plugin" / "bin"

if str(LIB) not in sys.path:
    sys.path.insert(0, str(LIB))

from claude_bestpractice import config as _config  # noqa: E402

# No wait for the founder's word in the hooks the suite runs: each refusal it provokes paid
# five seconds for a word nobody was going to send, about four minutes of `make check`. The
# tests about the wait itself restore it with `real_acceptance_grace` (#232).
_os.environ[_config.GRACE_ENV] = "0"

# And no word with the Claude Code running the suite. A session start asks `claude agents
# --json` what is live, and a real `claude` on PATH would answer about that machine's own
# sessions — a third of a second each time, about whatever is open there. The tests about
# the asking put a `claude` of their own first on PATH and take this away.
from claude_bestpractice import sessions as _sessions  # noqa: E402

_os.environ[_sessions.NO_AGENTS_ENV] = "1"

# And no safety-net cards (decision 0122). A fixture past prototype would be filed them at its
# first session start, numbered from 0001, ahead of the cards its own test files and names.
# `test_the_safety_net_comes_as_cards.py` takes this away.
from claude_bestpractice import safetynet as _safetynet  # noqa: E402

_os.environ[_safetynet.OFF_ENV] = "1"

# And no run that puts merged trees away (card 0219): a start would set one off in a process
# nobody waits on, removing a fixture's trees under the test that made them.
# `test_a_merged_tree_is_salvaged_on_its_own.py` takes this away.
from claude_bestpractice import worktree as _worktree  # noqa: E402

_os.environ[_worktree.PUT_AWAY_OFF_ENV] = "1"

# And no word with GitHub. The Stop gate asks `gh` whether a branch already has a pull
# request before it demands one (#239), and a `gh` logged in where the suite runs would
# answer about whatever repository a fixture's remote names. With no token (the sandbox drops
# them) and an empty config it is logged out, and refuses before it reaches the network. The
# tests about the asking put a `gh` of their own first on PATH.
_os.environ["GH_CONFIG_DIR"] = _os.path.join(_os.environ["CLAUDE_BP_TEST_HOME"], "gh")
# And no github.com for a real `gh` that a test's stub failed to shadow. A stub is a shell
# script, which Windows never finds on PATH, so the real `gh.exe` ran there; a test writing a
# hosts.yml that names the owner was all it needed to take the owner's token from the keyring,
# and one run filed three fixtures at the reports' repository (#398, #399, #400). `--repo
# owner/name` resolves against this host, which answers nobody. `stub_program` is how a test's
# own program runs on Windows too.
_os.environ["GH_HOST"] = "github.invalid"

def stub_program(directory: Path, name: str, script: str) -> Path:
    """Write the shell script `name` into `directory`, found on PATH on every platform.

    Windows looks a bare name up through PATHEXT, so a file with no extension is never what
    `shutil.which` or `CreateProcess` finds there: the real program ran instead. Beside the
    script goes `name.cmd`, which hands it to Git's `sh`. cmd.exe ends an argument at its first
    newline, so a stub there sees a multi-line argument only up to it. With no `sh` the stub
    cannot run, and the test is skipped rather than left to reach the real program.
    """
    path = directory / name
    path.write_bytes(script.encode("utf-8"))
    path.chmod(0o755)
    if _os.name == "nt":
        shell = shutil.which("sh")
        if not shell:
            raise unittest.SkipTest(f"no sh on PATH to run the {name} stub with")
        (directory / f"{name}.cmd").write_text(f'@"{shell}" "%~dp0{name}" %*\r\n', newline="")
    return path


def an_installed_copy(parent: Path) -> Path:
    """This checkout's plugin laid out as Claude Code unpacks a release, under `parent`: the
    version directory of `<cache>/<marketplace>/<plugin>/<version>/`, with its manifest, gates
    and library. Code that behaves differently in a release (`upgrade.installed_copy`) is run
    from here; the checkout itself is a git working tree, never a release."""
    from claude_bestpractice import MARKETPLACE, PLUGIN, __version__

    root = parent / "cache" / MARKETPLACE / PLUGIN / __version__
    for part in (".claude-plugin", "bin", "lib"):
        shutil.copytree(REPO_ROOT / "plugin" / part, root / part,
                        ignore=shutil.ignore_patterns("__pycache__"))
    return root


def harness_matches(matcher: str, value: str) -> bool:
    """Whether Claude Code fires a hook with this `matcher` for `value` (a tool's name).

    The rules as the hooks reference states them: "*", "" or none match everything; a
    matcher of only letters, digits, `_`, `-`, spaces, `,` and `|` is a list of exact names;
    anything else is an unanchored regular expression. A test that splits the matcher on `|`
    instead asserts a rule the harness does not apply.
    """
    import re

    if matcher in ("", "*"):
        return True
    if re.fullmatch(r"[A-Za-z0-9_\- ,|]+", matcher):
        return value in {part.strip() for part in re.split(r"[|,]", matcher)}
    return re.search(matcher, value) is not None


# The card the hidden-ledger tests park, with a note long enough for `park` to take.
IMPORTER_NOTE = ("The CSV reader lands rows but the date column stays a string; "
                 "tried strptime in the reader and it belongs in the mapper instead.")


def park_the_importer(repo: Path) -> subprocess.CompletedProcess:
    """`claude-bp-plan park` of one card with a note, run from `repo` as a session runs it."""
    argv = [sys.executable, str(BIN / "claude-bp-plan"), "park", "Finish the importer",
            "--paths", "a.py", "--note", IMPORTER_NOTE]
    return subprocess.run(argv, cwd=str(repo), capture_output=True, text=True, timeout=60)


def git(args: list[str], cwd: Path) -> str:
    proc = subprocess.run(
        ["git", *args], cwd=str(cwd), capture_output=True, text=True, timeout=60
    )
    if proc.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)}: {proc.stderr}")
    return proc.stdout.strip()


# One fixture repository per shape and process, copied for every test (card 0160): `git init`, four
# settings and a seed commit were seven gits a test, in the 3,500 tests that make one.
_TEMPLATES: dict[tuple[bool, bool], Path] = {}


def make_repo(parent: Path, name: str = "repo", seed: bool = True, relax_git_policy: bool = False) -> Path:
    """A repository on `main`, with a seed commit unless `seed` is False: a copy of the one this
    process built first, its index refreshed so the copied files read as unchanged."""
    shape = (seed, relax_git_policy)
    template = _TEMPLATES.get(shape)
    if template is None or not template.is_dir():
        home = Path(tempfile.mkdtemp(prefix="claude-bestpractice-template-"))
        atexit.register(_hostos.remove_tree, home)
        template = _TEMPLATES[shape] = _built_repo(home, "repo", seed, relax_git_policy)
    repo = parent / name
    if repo.exists():
        raise FileExistsError(f"{repo} already exists")
    shutil.copytree(template, repo, symlinks=True)
    if seed:
        git(["update-index", "-q", "--refresh"], repo)
    return repo


def pin_full(git_dir: Path) -> None:
    """Lite is the default since 3.6.0 (decision 0204) and the suite was written for full, so every
    clone a fixture makes is pinned full, as `claude-bp profile full` pins one; a test of lite says so."""
    kept = git_dir / "claude-bestpractice" / "profile.json"
    kept.parent.mkdir(parents=True, exist_ok=True)
    kept.write_text(json.dumps({"profile": "full"}), encoding="utf-8")


def _built_repo(parent: Path, name: str, seed: bool, relax_git_policy: bool) -> Path:
    repo = parent / name
    repo.mkdir(parents=True)
    git(["init", "-q", "-b", "main"], repo)
    git(["config", "user.email", "test@claude-bestpractice"], repo)
    git(["config", "user.name", "test"], repo)
    # Never sign fixture commits: signing reaches outside the test, and a host
    # signing helper that is unavailable would fail every repository-backed test
    # for a reason that has nothing to do with the code under test.
    git(["config", "commit.gpgsign", "false"], repo)
    git(["config", "tag.gpgsign", "false"], repo)
    # The seed commit would start a detached `git maintenance run --auto`, still writing
    # objects/maintenance.lock while make_repo copies the template (release run 48874398992).
    git(["config", "maintenance.auto", "false"], repo)
    git(["config", "gc.auto", "0"], repo)
    pin_full(repo / ".git")
    if seed:
        (repo / "README.md").write_text("seed\n")
        if relax_git_policy:
            # Committed, not just written: config is Tier A by design, and leaving it
            # untracked would make every "the tree is clean" assertion false.
            cfg = repo / ".claude" / "claude-bestpractice" / "config.json"
            cfg.parent.mkdir(parents=True, exist_ok=True)
            cfg.write_text(json.dumps({"require_worktree": False, "protect_trunk": False}))
        git(["add", "-A"], repo)
        git(["commit", "-qm", "seed"], repo)
    return repo


def add_origin(repo: Path, parent: Path) -> Path:
    """A bare `origin` for `repo`, pushed to and set as its remote HEAD.

    The shape every rule about "the trunk" is written for: `origin/HEAD` resolves, a branch
    can have an upstream, and the clone's own `main` can lag the remote's.
    """
    origin = parent / "origin.git"
    git(["init", "-q", "--bare", "-b", "main", str(origin)], parent)
    git(["remote", "add", "origin", str(origin)], repo)
    # Seeding the remote is no push under test, and `main` is often not the commit checked out:
    # the pre-push hook refuses a commit not at HEAD with no green on record for its tree.
    git(["push", "-q", "--no-verify", "-u", "origin", "main"], repo)
    git(["remote", "set-head", "origin", "main"], repo)
    return origin


def another_clone(origin: Path, where: Path) -> Path:
    """A second clone of `origin`, committing as somebody else: how another session's work
    reaches this one, through the remote."""
    git(["clone", "-q", str(origin), str(where)], where.parent)
    pin_full(where / ".git")
    for key, value in (("user.email", "other@claude-bestpractice"), ("user.name", "other"),
                       ("commit.gpgsign", "false")):
        git(["config", key, value], where)
    return where


def push_from(clone: Path, branch: str, rel: str, text: str, base: str = "") -> None:
    """One commit writing `rel` on `branch` — cut from `base`, or from where `clone` stands —
    pushed to its `origin`."""
    git(["checkout", "-q", "-B", branch, *([base] if base else [])], clone)
    path = clone / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    git(["add", "-A"], clone)
    git(["commit", "-qm", f"{branch}: {rel}"], clone)
    git(["push", "-q", "origin", branch], clone)


def gate_module(name: str):
    """A script of `plugin/bin` loaded as a module, for a test that calls one of its functions."""
    import importlib.machinery
    import importlib.util

    loader = importlib.machinery.SourceFileLoader(name.replace("-", "_"), str(BIN / name))
    module = importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name, loader))
    loader.exec_module(module)
    return module


def a_tree_halfway_made(repo: Path, name: str = "sibling") -> Path:
    """A sibling's `git worktree add` frozen where git has made `commondir` and not yet written
    it, as git leaves it then: locked "initializing", `gitdir` written. Until the directory
    returned goes, `git worktree list`, `git branch` and `git worktree add` in `repo` die with
    128 on `failed to read .git/worktrees/<name>/commondir` (decision 0104)."""
    halfway = repo / ".git" / "worktrees" / name
    halfway.mkdir(parents=True)
    (halfway / "locked").write_text("initializing\n")
    (halfway / "gitdir").write_text(f"{repo.parent / name / '.git'}\n")
    (halfway / "commondir").write_text("")
    return halfway


class RepoCase(unittest.TestCase):
    """Base class providing a throwaway repository per test."""

    # The fixture repository is a main checkout on the trunk, which the git policy
    # refuses by default — correctly, since that is the state where parallel sessions
    # silently overwrite each other. Every test that is not ABOUT that rule opts out
    # here; `test_gitpolicy.py` opts back in and is where the default is proven.
    relax_git_policy = True
    # The copy whose gates `run_hook` runs: this checkout's, or an installed one (`an_installed_copy`).
    plugin_bin = BIN
    # A class whose fixture is dear builds it once and puts it back for every test: `keep(key)`
    # after building, `restored(key)` before. A session-start hook is half a second, and in
    # `TestAPauseIsNotAFinish` the fixture was 12 of the class's 14 s (card 0071). The tree is
    # then at one path for the whole class, because the plugin's state names a tree by its path.
    tree_kept = False
    # `run_hook` forks the gate from this process rather than starting a new interpreter
    # (`forked_hook`, card 0160); a class about how the gate starts spawns it as the harness does.
    hooks_spawned = False

    @classmethod
    def setUpClass(cls) -> None:
        super().setUpClass()
        if cls.tree_kept:
            cls.kept = Path(tempfile.mkdtemp(prefix="claude-bestpractice-kept-"))
            cls.addClassCleanup(_hostos.remove_tree, cls.kept)

    def setUp(self) -> None:
        # Every fixture's session start runs repair 0076 against the real temp directory, which on
        # Windows removes a `claude-bestpractice-home-*` untouched for an hour (card 0126). A home
        # lives as long as its process, so each fixture test touches it: 3,499 of the 4,284 tests
        # are `RepoCase`, and no run goes an hour between two of them. A pid in the home, read by
        # the repair, would be product code for the tests' sake, and pids are reused on Windows.
        with contextlib.suppress(OSError):
            _os.utime(_HOME)
        if self.tree_kept:
            self.tmp = self.kept / "case"
            _hostos.remove_tree(self.tmp)
            self.tmp.mkdir()
        else:
            self.tmp = Path(tempfile.mkdtemp(prefix="claude-bestpractice-test-"))
        self.addCleanup(_hostos.remove_tree, self.tmp)
        self.repo = make_repo(self.tmp, relax_git_policy=self.relax_git_policy)

    def keep(self, key: str) -> None:
        """Save this test's whole directory as the fixture `key` (`tree_kept` classes)."""
        shutil.copytree(self.tmp, self.kept / key, symlinks=True)

    def restored(self, key: str) -> bool:
        """Put the fixture `key` back in place of this test's directory; False when none is kept."""
        saved = self.kept / key
        if not saved.is_dir():
            return False
        _hostos.remove_tree(self.tmp, ignore_errors=False)
        shutil.copytree(saved, self.tmp, symlinks=True)
        return True

    def configure(self, **values) -> None:
        """Merge keys into this repository's claude-bestpractice config."""
        import json

        path = self.repo / ".claude" / "claude-bestpractice" / "config.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        current = {}
        if path.exists():
            try:
                current = json.loads(path.read_text(encoding="utf-8"))
            except (json.JSONDecodeError, OSError):
                current = {}
        current.update(values)
        path.write_text(json.dumps(current), encoding="utf-8")

    def ctx(self):
        from claude_bestpractice.gitctx import resolve

        return resolve(self.repo)

    def write(self, relpath: str, content: str) -> Path:
        path = self.repo / relpath
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content)
        return path

    def commit(self, message: str = "change") -> str:
        git(["add", "-A"], self.repo)
        git(["commit", "-qm", message], self.repo)
        return git(["rev-parse", "HEAD"], self.repo)

    def housekeeping(self, where: Path | None = None) -> str:
        """What the last session start in `where` (this repository) kept for `claude-bp status`
        and did not inject (card 0101), one string."""
        from claude_bestpractice import board
        from claude_bestpractice.gitctx import resolve

        return "\n".join(board.housekeeping(resolve(where or self.repo)))

    def claim_a_task(self, session_id: str = "s1", *paths: str):
        """Put a turn's work on the board, which the Stop gate requires it to be on.

        The identity is the COMPOSED one — (harness id, worktree) — because that is what
        every gate reads. A task owned by the raw id is owned by somebody the registry has
        never heard of, which is the defect this helper exists not to reproduce.
        """
        from claude_bestpractice import plan

        ctx = self.ctx()
        task = plan.add(ctx, "what this turn is doing", paths=list(paths), done_when="stated")
        plan.claim(ctx, task.id, sid(self.repo, session_id), ctx.branch)
        return task

    def add_worktree(self, name: str) -> Path:
        target = self.tmp / name
        git(["worktree", "add", "-q", "-b", name, str(target)], self.repo)
        return target

    def session_record(self, session_id: str, pid: int | None = None):
        """A session record for this case's repository."""
        return session_record_for(self.ctx(), session_id, pid)

    def hook_decision(self, proc):
        """What a PreToolUse gate decided, or None when it expressed no opinion.

        None and "deny" are different facts and the tests turn on the difference: a gate
        that says nothing leaves the permission layer to decide, which is the correct
        outcome for everything outside the boundaries this plugin publishes.

        Here rather than in each test module because three of them ask the same question of
        the same JSON shape, and the slop gate counts a fourth copy as what it is.
        """
        import json

        try:
            payload = json.loads(proc.stdout or "{}")
        except json.JSONDecodeError:
            return None
        return payload.get("hookSpecificOutput", {}).get("permissionDecision")

    def hook_reason(self, proc) -> str:
        """The text that decision carried, for the assertions that are about the message."""
        import json

        try:
            payload = json.loads(proc.stdout or "{}")
        except json.JSONDecodeError:
            return ""
        return payload.get("hookSpecificOutput", {}).get("permissionDecisionReason") or ""

    def run_hook(self, name: str, event: dict, env: dict | None = None, cwd=None):
        """Invoke a gate as the harness does: its own process, event JSON on stdin. Forked from
        this one unless the class spawns its hooks (`forked_hook`).

        `cwd` overrides the repository so a test can fire a gate from a worktree or from
        a different repository — the worktree rules are only testable that way.
        """
        where = cwd or self.repo
        return forked_hook.run_gate(self.plugin_bin / name, json.dumps({"cwd": str(where), **event}),
                                    where, env=env, timeout=180, spawn=self.hooks_spawned)


    def before_it_writes(self, relpath: str, session_id: str = "s1", cwd=None):
        """The `pre-tool` call Claude Code makes before the chat's Write of `relpath`: a hook
        that sees the chat before it writes, as every real write is seen. A chat's first hook
        in a tree takes the tree as it finds it for its baseline (card 0135), so a fixture that
        writes and then fires the chat's first Stop models nothing that happens."""
        where = cwd or self.repo
        return self.run_hook("pre-tool", {
            "session_id": session_id, "hook_event_name": "PreToolUse", "tool_name": "Write",
            "tool_input": {"file_path": str(Path(where) / relpath), "content": ""},
        }, cwd=where)


def hooks_at_once(name: str, events: list[dict], cwd, env: dict | None = None) -> list[str]:
    """One gate per event, all in the same instant: what each printed.

    The way the harness runs the hooks of one message's parallel calls — every process
    already started and waiting on its stdin, then every event handed over together. Run
    one after another, a race between them cannot happen and a test of it proves nothing.
    """
    gates = [
        subprocess.Popen([sys.executable, str(BIN / name)], cwd=str(cwd), env=env,
                         stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                         stderr=subprocess.DEVNULL, text=True)
        for _ in events
    ]
    time.sleep(1.5)
    for gate, event in zip(gates, events):
        gate.stdin.write(json.dumps({"cwd": str(cwd), **event}))
        gate.stdin.close()
    said = []
    for gate in gates:
        with gate.stdout:
            said.append(gate.stdout.read())
        gate.wait()
    return said


def real_acceptance_grace(case: unittest.TestCase) -> None:
    """The gates `case` runs wait for the founder's word as long as they do for real.

    For the tests about that wait (#232). Every other test runs its gates with none.
    """
    from unittest import mock

    patched = mock.patch.dict(_os.environ, {_config.GRACE_ENV: str(_config.ACCEPTANCE_GRACE)})
    patched.start()
    case.addCleanup(patched.stop)


def a_gate_underway(name: str, event: dict, cwd) -> subprocess.Popen:
    """A gate the harness has already started and handed its event, and not yet heard from.

    For what can happen WHILE a gate runs: the founder's `+merge` recorded after the merge
    it allows was asked for, and before the gate answered (#232).
    """
    gate = subprocess.Popen([sys.executable, str(BIN / name)], cwd=str(cwd),
                            stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                            stderr=subprocess.DEVNULL, text=True)
    gate.stdin.write(json.dumps({"cwd": str(cwd), **event}))
    gate.stdin.close()
    return gate


def answer_of(gate: subprocess.Popen) -> subprocess.CompletedProcess:
    """What a gate started by `a_gate_underway` finally said: one small JSON on stdout."""
    gate.wait(timeout=60)
    with gate.stdout:
        said = gate.stdout.read()
    return subprocess.CompletedProcess(gate.args, gate.returncode, said, "")


def session_record_for(ctx, session_id: str, pid: int | None = None):
    """Build a session record for an arbitrary context.

    Free function rather than a method because several tests need a record for a
    SIBLING worktree's context, which is the whole point of the coordination layer.
    """
    import os
    import time

    from claude_bestpractice import sessions

    now = time.time()
    return sessions.SessionRecord(
        session_id=session_id,
        pid=pid if pid is not None else os.getpid(),
        # A pid is only evidence of life or death when it was resolved to the CLI itself.
        # Tests that hand in a dead pid are asserting about a session whose owner died,
        # so they have to say the pid was the owner's — the default, an unresolved pid,
        # deliberately proves nothing. This is the distinction the fleet-wide invisibility
        # bug hid behind: under test the hook's parent is the test runner, which stays
        # alive, so watching the wrong process looked exactly like watching the right one.
        pid_trust=sessions.PID_TRUST_OWNER,
        worktree=ctx.worktree_root.as_posix(),
        branch=ctx.branch,
        baseline_commit=ctx.head,
        started_at=now,
        heartbeat_at=now,
    )


def process_gone(pid: int, within: float = 5.0) -> bool:
    """Whether a process has exited within a few seconds. A zombie counts as exited.

    Zombies count because who reaps an orphan is the machine's business, not the gate's:
    in a container whose init never waits, a killed process stays in the table forever.
    """
    import os
    import time

    end = time.time() + within
    while time.time() < end:
        try:
            with open(f"/proc/{pid}/stat", "rb") as handle:
                if handle.read().rsplit(b")", 1)[1].split()[0] == b"Z":
                    return True
        except OSError:
            try:
                os.kill(pid, 0)
            except ProcessLookupError:
                return True
        time.sleep(0.05)
    return False


def sid(cwd, session_id: str) -> str:
    """The identity a gate will actually register under, for a raw harness id.

    Identity is (harness id, worktree) since four concurrent `claude -p` children were
    found to inherit one `CLAUDE_CODE_SESSION_ID` and collapse into a single, incoherent
    record. A test that looks a session up by the raw id is asking the wrong question.
    """
    sys.path.insert(0, str(REPO_ROOT / "plugin" / "lib"))
    from claude_bestpractice.hookio import HookEvent

    return HookEvent({"session_id": session_id, "cwd": str(cwd)}).session_id


# A transcript entry the way the harness writes one, for the gates that read the founder's word
# back from it (#251). The format is internal to Claude Code; these are the shapes it has.
def stamped(at: float) -> str:
    """A moment the way the harness writes one."""
    from datetime import datetime, timezone

    return datetime.fromtimestamp(at, timezone.utc).isoformat(timespec="milliseconds").replace(
        "+00:00", "Z")


def turn(text: str, at: float, **extra) -> dict:
    """A turn the founder started."""
    return {"type": "user", "message": {"role": "user", "content": text},
            "origin": {"kind": "human"}, "promptSource": "typed", "promptId": "p-1",
            "uuid": "u-1", "timestamp": stamped(at), "isSidechain": False, **extra}


def queued(text: str, at: float, **extra) -> dict:
    """A message the founder sent while the session worked, folded into the running turn."""
    attachment = {"type": "queued_command", "prompt": text, "commandMode": "prompt",
                  "origin": {"kind": "human"}, "source_uuid": "q-1", "timestamp": stamped(at),
                  **extra}
    return {"type": "attachment", "uuid": "a-1", "timestamp": stamped(at), "isSidechain": False,
            "attachment": attachment}


def gone_as_it_is_walked(name: str = "gone"):
    """`os.scandir` meeting a directory a sibling's tree or a reinstall removed a moment before:
    the directory called `name` goes as the walk reaches it (#340)."""
    from unittest import mock

    real = _os.scandir

    def scandir(path="."):
        if str(path).endswith(name):
            _hostos.remove_tree(path)
        return real(path)

    return mock.patch("os.scandir", scandir)


# A spawn and what became of it, as Claude Code 2.1.322 wrote them: the `Agent` call, its result
# under the call's id, and the notification an agent in the background ends with (#316, #318).
def spawned(call: str, at: float, description: str = "look into it") -> dict:
    """The assistant's `Agent` call."""
    block = {"type": "tool_use", "id": call, "name": "Agent",
             "input": {"description": description, "subagent_type": "general-purpose",
                       "model": "sonnet", "prompt": description}}
    return {"type": "assistant", "timestamp": stamped(at), "isSidechain": False,
            "message": {"role": "assistant", "content": [block]}}


def spawn_result(call: str, at: float, error: bool = False, agent: str = "") -> dict:
    """The call's result: an error (no agent ran), the agent sent to the background (`agent` is
    its id), or else a foreground agent's answer."""
    if error:
        said, returned = "Agent type 'x' not found.", "Error: Agent type 'x' not found."
    elif agent:
        said = "Async agent launched successfully."
        returned = {"isAsync": True, "status": "async_launched", "agentId": agent}
    else:
        said, returned = "done", {"status": "completed"}
    block = {"type": "tool_result", "tool_use_id": call, "content": said}
    if error:
        block["is_error"] = True
    return {"type": "user", "timestamp": stamped(at), "isSidechain": False,
            "toolUseResult": returned, "message": {"role": "user", "content": [block]}}


def reported(call: str, at: float, agent: str = "a1") -> dict:
    """An agent in the background ending, queued for the session the moment it does."""
    said = (f"<task-notification>\n<task-id>{agent}</task-id>\n<tool-use-id>{call}</tool-use-id>\n"
            "<status>completed</status>\n<summary>Agent completed</summary>\n</task-notification>")
    return {"type": "queue-operation", "operation": "enqueue", "timestamp": stamped(at),
            "content": said}


def a_transcript(path, *entries: dict):
    """A transcript holding these entries, a compact JSON line each, as the harness writes it."""
    target = Path(path)
    target.write_text("".join(json.dumps(e, separators=(",", ":")) + "\n" for e in entries),
                      encoding="utf-8")
    return target


def a_session_created(repo, file_path, moment: float | None = None, kind: str = "create") -> Path:
    """A transcript of one of `repo`'s sessions recording that its Write created `file_path`
    (`kind` "update": wrote over one already there), filed where Claude Code files that
    repository's sessions: under its main checkout's path, each character not a letter or a
    digit written as `-`. An hour ago by default, before anything a test commits."""
    import re
    from datetime import datetime, timezone

    from claude_bestpractice import worktree
    from claude_bestpractice.gitctx import resolve

    key = re.sub(r"[^A-Za-z0-9]", "-", worktree.main_checkout(resolve(Path(repo))).as_posix())
    when = datetime.fromtimestamp(time.time() - 3600 if moment is None else moment, timezone.utc)
    where = Path.home() / ".claude" / "projects" / key
    where.mkdir(parents=True, exist_ok=True)
    return a_transcript(where / f"wrote-{kind}-{Path(file_path).name}-{time.time_ns()}.jsonl", {
        "type": "user", "timestamp": when.strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z",
        "cwd": str(repo),
        "message": {"role": "user", "content": [
            {"type": "tool_result", "tool_use_id": "toolu_1", "content": "File created"}]},
        "toolUseResult": {"type": kind, "filePath": str(file_path), "content": ""},
    })


# The part of a fake `codex` the Codex install tests share, spliced into each one's script after it
# defines `here` and `config_path`: config.json there stands in for config.toml, edited by keyPath
# as codex app-server edits it, and `serve` answers the app-server's JSON lines, the config methods
# here, any other method by the script's own `answer(method, params)` (None: not its own).
FAKE_CODEX_CONFIG = r'''
def config():
    return json.loads(config_path.read_text(encoding="utf-8")) if config_path.exists() else {}

def segments(path):
    out, seg, quoted, chars = [], "", False, iter(path)
    for ch in chars:
        if ch == '"' and not seg and not quoted:
            quoted = True
        elif ch == '"' and quoted:
            quoted = False
        elif ch == "\\" and quoted:
            seg += next(chars)
        elif ch == "." and not quoted:
            out.append(seg); seg = ""
        else:
            seg += ch
    return out + [seg]

def merge(into, value):
    for key, item in value.items():
        if isinstance(item, dict) and isinstance(into.get(key), dict):
            merge(into[key], item)
        else:
            into[key] = item

def edit(data, key_path, value, strategy):
    *parents, leaf = segments(key_path)
    node = data
    for part in parents:
        node = node.setdefault(part, {})
    if value is None:
        node.pop(leaf, None)
    elif strategy == "upsert" and isinstance(value, dict) and isinstance(node.get(leaf), dict):
        merge(node[leaf], value)
    else:
        node[leaf] = value

def serve(answer, layer_file):
    for line in sys.stdin:
        message = json.loads(line)
        if "id" not in message:
            continue
        method, params, data = message.get("method"), message.get("params") or {}, config()
        result = answer(method, params)
        if result is not None:
            pass
        elif method == "config/read":
            result = {"config": data, "origins": {}, "layers": [
                {"name": {"type": "user", "file": str(layer_file), "profile": None},
                 "version": "1", "config": data}]}
        elif method in ("config/value/write", "config/batchWrite"):
            for p in params["edits"] if method == "config/batchWrite" else [params]:
                edit(data, p["keyPath"], p["value"], p["mergeStrategy"])
            config_path.write_text(json.dumps(data), encoding="utf-8")
            result = {"status": "ok"}
        else:
            result = {}
        sys.stdout.write(json.dumps({"id": message["id"], "result": result}) + "\n")
        sys.stdout.flush()
'''
