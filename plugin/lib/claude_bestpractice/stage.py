"""Project stage, inferred from the repository. Never a setting the founder maintains.

No surveyed tool does this: every one applies a fixed ceremony whether the repo is a
three-day prototype or a revenue system. The consequence is that heavy methodologies
get abandoned on small projects and light ones ship untested payment code.

Signals are cheap, purely local, and each one is a fact rather than a judgement. The
ratchet only tightens: a stage reached is recorded, and a later probe that would lower
it is ignored. Deleting a CI file must not silently disable the gates it turned on.
"""

from __future__ import annotations

import itertools
import json
import os
import re
import time
from dataclasses import dataclass, field
from pathlib import Path

from . import store
from .gitctx import GitContext

PROTOTYPE = "prototype"
TRACTION = "traction"
REVENUE = "revenue"

ORDER = {PROTOTYPE: 0, TRACTION: 1, REVENUE: 2}

# The ratchet is committed as one file per stage REACHED, holding a constant. That shape
# is not tidiness, it is merge behaviour, and it is decision 0001 applied to the one place
# that had ignored it.
#
# A single `stage.json` carried `reached_at` and the full signal dump, so every branch
# rewrote every byte of it. Two branches that both merely ran a gate — no stage change,
# nothing anyone did on purpose — came back with a conflict in a file the founder has
# never heard of, in a workflow whose entire premise is that they do not read code. The
# first merge of two parallel sessions was the trigger, which is the normal case here.
#
# Same stage on both sides now means the identical path with identical bytes, and git
# resolves add/add silently when the content matches. Different stages mean two different
# files, both survive the merge, and `current()` takes the highest — which is precisely
# what a ratchet means. The conflict is gone by construction rather than by a merge driver
# the founder would have to install.
STAGE_DIR = "stage"

# Volatile by nature and derived from the tree, so it is Tier B: never committed, never
# merged, rebuilt by `reindex` from the same probe that wrote it.
SIGNALS_FILE = "stage-signals.json"

_PAYMENT_DEPS = (
    "stripe",
    "paddle",
    "lemonsqueezy",
    "braintree",
    "adyen",
    "razorpay",
    "paypal",
    "yookassa",
    "cloudpayments",
    "react-native-purchases",
    "revenuecat",
)
# A bank's name is not its SDK: `@tinkoff/utils` and `tinkoff-investments` would have raised a
# repository to revenue for good, since the ratchet never lowers.
_AUTH_DEPS = ("next-auth", "authlib", "passport", "devise", "supabase", "clerk", "auth0", "firebase",
              "expo-auth-session", "expo-apple-authentication", "google-signin")
# Not PyJWT, python-jose or jsonwebtoken: a service signs App Store Connect and GitHub App tokens
# with them and has no users at all.
_LIVE_KEY = re.compile(r"\b(?:sk|pk|rk)_live_[A-Za-z0-9]{8,}")
_MIGRATION_DIRS = ("migrations", "db/migrate", "prisma/migrations", "alembic/versions")

# The one definition of where migrations live. The write-time gate in `pre-tool`, this probe and
# `migration_numbers` all build on it, so they cannot disagree. A prefix match against
# `migrations/` missed fuddy's backend/src/fuddy/db/migrations/: the probe said prototype for a
# product with users and store releases, which switched the migration gate off, and the gate
# itself would not have seen the path anyway.
MIGRATION_DIR_NAMES = ("migrations", "migration", "migrate", "drizzle")
MIGRATION_DIR = "(?:" + "|".join(MIGRATION_DIR_NAMES) + "|alembic/versions)"
MIGRATION_PATH = re.compile(rf"(?:^|/){MIGRATION_DIR}/")


def is_migration_path(rel: str) -> bool:
    """Whether `rel`, relative to the tree, is a migration file. Windows spells `str(Path)` with
    backslashes, which a `/` pattern never matched."""
    return bool(MIGRATION_PATH.search(rel.replace("\\", "/")))


# Irreversible and data-shaped: the tests pass either way, and corruption only shows up
# under production concurrency long after the change looked fine. Read by the write gate in
# `pre-tool` and by the merge gate (`mergecheck`), which reads the whole pull request's diff.
DESTRUCTIVE_DDL = re.compile(
    r"(?i)\b(?:DROP\s+(?:TABLE|COLUMN|SCHEMA|DATABASE)|TRUNCATE\b|"
    # Dropping a constraint, a default or NOT NULL loses no row: fuddy drops a CHECK to add a
    # wider one in 14 of its migrations.
    r"ALTER\s+(?:TABLE\s+\w+\s+)?(?:DROP(?!\s+(?:CONSTRAINT|DEFAULT|NOT\s+NULL)\b)|"
    r"ALTER\s+COLUMN\s+\w+\s+TYPE)|RENAME\s+COLUMN|"
    # The same loss spelled in Python: Alembic operations and Django's migration ops.
    r"op\.(?:drop_(?:table|column)|rename_table)\s*\(|"
    r"migrations\.(?:RemoveField|DeleteModel)\s*\()"
)

# The rollback half of a migration, which undoes the change and is not the change. Alembic writes
# `downgrade()` beside every `upgrade()`, and for an added table it drops it; dbmate, goose and
# sql-migrate keep theirs under a marker in the same file. Read whole, every ordinary additive
# migration was refused. A Python rollback ends at the next line at column 0 (the next definition,
# or a heredoc's terminator); an SQL one at the next forward marker or a heredoc's terminator.
# An Edit whose new text is only lines inside `downgrade()` is still read as the change.
_PY_ROLLBACK = re.compile(r"def\s+downgrade\b")
_SQL_COMMENT = re.compile(r"--.*$")
_SQL_ROLLBACK = re.compile(r"(?i)\s*--\s*(?:migrate:down|\+goose\s+down|\+migrate\s+down)\b")
_SQL_FORWARD = re.compile(r"(?i)\s*--\s*(?:migrate:up|\+goose\s+up|\+migrate\s+up)\b|[A-Za-z_]+\s*$")


def forward_half(body: str, paths: list[str]) -> str:
    """`body` without its rollback sections; nothing for a write of rollback files alone
    (`000012_orders.down.sql`)."""
    if paths and all(path.endswith(".down.sql") for path in paths):
        return ""
    kept, skipping = [], ""
    for line in body.splitlines():
        skipping = _still_rolling_back(skipping, line)
        if skipping:
            continue
        skipping = "py" if _PY_ROLLBACK.match(line) else "sql" if _SQL_ROLLBACK.match(line) else ""
        if not skipping:
            # An SQL comment says what a statement does; it is not one. fuddy's 0116 explains
            # in a comment that `TRUNCATE products` clears the index, and it truncates nothing.
            kept.append(_SQL_COMMENT.sub("", line))
    return "\n".join(kept)


def _still_rolling_back(skipping: str, line: str) -> str:
    """The rollback section ("py", "sql") `line` is still inside, or "" where it ends there."""
    if skipping == "py" and line[:1].strip():
        return ""
    if skipping == "sql" and _SQL_FORWARD.match(line):
        return ""
    return skipping


# Directories that hold someone else's code or the build's output, never the project's own
# migrations or manifests. Hidden directories are skipped too, which keeps `.git` and every
# sibling worktree under `.claude/worktrees/` out of the walk.
_NOT_THE_PROJECT = frozenset({
    "node_modules", "venv", "env", "site-packages", "dist", "build", "Pods", "vendor",
    "__pycache__", "target", "coverage",
    # Code that is not the product. Read as the product's, a fixture's users table or an
    # example's Stripe dependency held a repository at traction or revenue for good.
    "tests", "test", "fixtures", "examples", "example", "samples", "docs", "tmp",
    "third_party", "deps", "_build", "experiments",
})
# Bounds on the walk for nested migration directories, counted in directory entries: a data
# directory of a million files under a cap counted in directories cost seconds on every call.
# It runs only while the ratchet holds below traction, and it starts no process
# (`test_resolving_the_stage_starts_no_process`).
_WALK_DEPTH = 6
_WALK_ENTRIES = 30_000
# The workspace level of a monorepo, apps/<name>/: read for manifests and deploy configs.
_GRANDCHILDREN = 80
_MIGRATIONS_READ = 200
_USER_TABLE = re.compile(r"(?i)\bcreate\s+table\s+(?:if\s+not\s+exists\s+)?[\"`']?(users?|accounts?|sessions?)\b")


@dataclass
class StageSignals:
    has_ci: bool = False
    has_deploy_config: bool = False
    has_migrations: bool = False
    has_user_table: bool = False
    has_auth_dep: bool = False
    has_payment_dep: bool = False
    has_live_key_shape: bool = False
    has_error_tracking: bool = False
    reasons: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "has_ci": self.has_ci,
            "has_deploy_config": self.has_deploy_config,
            "has_migrations": self.has_migrations,
            "has_user_table": self.has_user_table,
            "has_auth_dep": self.has_auth_dep,
            "has_payment_dep": self.has_payment_dep,
            "has_live_key_shape": self.has_live_key_shape,
            "has_error_tracking": self.has_error_tracking,
            "reasons": self.reasons,
        }


def _read(path: Path, limit: int = 200_000) -> str:
    """The first `limit` characters of `path`, never more of it: a migration of megabytes was
    read whole and cut afterwards, on every tool call."""
    try:
        with path.open(encoding="utf-8", errors="replace") as handle:
            return handle.read(limit)
    except OSError:
        return ""


_MANIFESTS = ("package.json", "requirements.txt", "pyproject.toml", "Gemfile", "go.mod", "Cargo.toml")


def _project_dirs(root: Path) -> list[Path]:
    """The root and the directories two levels under it that can hold a project's own files.

    A monorepo keeps its manifests at backend/pyproject.toml and mobile/package.json, or at
    apps/<name>/package.json, which a root-only look never read. A few directory listings and
    stats on every tool call, the second level capped at `_GRANDCHILDREN`.
    """
    children = _listing(root)[0]
    grandchildren = [sub for child in children for sub in _listing(child)[0]]
    return [root, *children, *grandchildren[:_GRANDCHILDREN]]


def _listing(where: Path) -> tuple[list[Path], int]:
    """(the directories directly under `where` that can hold the project's own files, sorted;
    how many entries `where` holds).

    `os.walk` lists them and passes by a directory it cannot read or one already gone, so
    a sibling's reinstall mid-call ends nothing here (#340).
    """
    _, names, files = next(os.walk(where), (None, [], []))
    dirs = sorted(where / name for name in names
                  if not name.startswith(".") and name not in _NOT_THE_PROJECT
                  and not (where / name).is_symlink())
    return dirs, len(names) + len(files)


def _is_migration_dir(path: Path) -> bool:
    return path.name in MIGRATION_DIR_NAMES or (path.name == "versions" and path.parent.name == "alembic")


def _manifest_text(root: Path) -> str:
    chunks = []
    for where in _project_dirs(root):
        for name in _MANIFESTS:
            p = where / name
            if p.is_file():
                chunks.append(_read(p).lower())
    return "\n".join(chunks)


def _migration_dirs(root: Path) -> list[Path]:
    """Every directory holding the project's migrations, at any depth up to `_WALK_DEPTH`.

    Breadth first, so the source tree near the root is reached before the budget of
    `_WALK_ENTRIES` is spent deep in a data directory; a migrations directory found is not
    walked into.
    """
    found: list[Path] = []
    level, budget = [root], _WALK_ENTRIES
    for _depth in range(_WALK_DEPTH):
        below: list[Path] = []
        for where in level:
            dirs, entries = _listing(where)
            budget -= entries
            if budget < 0:
                return found
            below += dirs
        found += [sub for sub in below if _is_migration_dir(sub)]
        level = [sub for sub in below if not _is_migration_dir(sub)]
        if not level:
            break
    return found


def _migration_dirs_to_look_at(root: Path, held: str | None) -> list[Path]:
    """Held where a users table cannot move the stage, the root-level look is enough to say
    migrations exist, and the walk for nested ones is not spent on every call (decision 0081)."""
    if ORDER.get(held or "", 0) >= ORDER[TRACTION]:
        return [root / rel for rel in _MIGRATION_DIRS if (root / rel).is_dir()]
    return _migration_dirs(root)


def _migrations(root: Path, sig: StageSignals, held: str | None) -> None:
    """Whether the repository has migrations, and below traction whether one makes a users table.

    A users table makes traction and nothing more, so a stage held at traction or above is not
    scanned for one, and the reason says so. On a project whose migrations never spell `create
    table` — Django's `CreateModel`, Alembic's `create_table(` — every migration was read on
    every tool call (decision 0081).
    """
    dirs = _migration_dirs_to_look_at(root, held)
    if not dirs:
        return
    sig.has_migrations = True
    if ORDER.get(held or "", 0) >= ORDER[TRACTION]:
        sig.reasons.append(f"migrations directory present, not read: the ratchet holds {held}")
        return
    sig.reasons.append("migrations directory present")
    # Past a directory gone mid-walk, which `rglob` raised for on Python 3.10 (#340).
    files = (path for found in dirs for path in store.files_under(found) if path.is_file())
    for path in itertools.islice(files, _MIGRATIONS_READ):
        if _USER_TABLE.search(_read(path, 40_000)):
            sig.has_user_table = True
            sig.reasons.append(f"user-shaped table in {path.name}")
            return


def probe(ctx: GitContext, held: str | None = None) -> StageSignals:
    """The signals the repository shows now. `held` is the stage the ratchet already holds: a
    scan that could only find what that stage already is is not run (decision 0081)."""
    root = ctx.worktree_root
    sig = StageSignals()

    if (root / ".github" / "workflows").is_dir() or (root / ".gitlab-ci.yml").exists():
        sig.has_ci = True
        sig.reasons.append("CI config present")

    for where in _project_dirs(root):
        name = next((name for name in ("vercel.json", "fly.toml", "railway.json", "Procfile",
                                       "Dockerfile", "render.yaml") if (where / name).exists()), None)
        if name:
            sig.has_deploy_config = True
            sig.reasons.append(f"deploy config {(where / name).relative_to(root).as_posix()}")
            break

    _migrations(root, sig, held)

    manifest = _manifest_text(root)
    if any(dep in manifest for dep in _AUTH_DEPS):
        sig.has_auth_dep = True
        sig.reasons.append("auth dependency in manifest")
    if any(dep in manifest for dep in _PAYMENT_DEPS):
        sig.has_payment_dep = True
        sig.reasons.append("payment dependency in manifest")
    if "sentry" in manifest or "glitchtip" in manifest or "bugsnag" in manifest:
        sig.has_error_tracking = True
        sig.reasons.append("error tracking in manifest")

    # Committed config only. Scanning the whole tree would read node_modules and would
    # itself become a way to surface secrets.
    for name in (".env.example", "app.json", "vercel.json", "fly.toml", "render.yaml"):
        p = root / name
        if p.exists() and _LIVE_KEY.search(_read(p, 40_000)):
            sig.has_live_key_shape = True
            sig.reasons.append(f"live-mode key shape in {name}")
            break
    return sig


def classify(sig: StageSignals) -> str:
    if sig.has_payment_dep or sig.has_live_key_shape:
        return REVENUE
    if sig.has_user_table or sig.has_auth_dep:
        return TRACTION
    if sig.has_ci and sig.has_deploy_config:
        return TRACTION
    return PROTOTYPE


def _reached_path(ctx: GitContext, stage: str) -> Path:
    return store.tier_a(ctx, STAGE_DIR, f"reached-{stage}.json")


def recorded_stage(ctx: GitContext) -> str | None:
    """The highest stage this branch has ever reached, or None.

    No reader for the older single-file shape, deliberately. Nothing has been released,
    so there is no installation to stay compatible with — and a compat path for a format
    that never shipped is the exact thing `check_slop.py` refuses, from the project that
    wrote the rule.
    """
    reached = [name for name in ORDER if _reached_path(ctx, name).exists()]
    return max(reached, key=lambda name: ORDER[name]) if reached else None


def _resolve(sig: StageSignals, previous: str | None, override: str | None) -> str:
    """The stage `sig` shows, raised by an override and held by the ratchet, never lowered.

    An override is honoured upward but not downward: the point of the ratchet is that
    a deleted CI file cannot silently switch off the gates it enabled. Where the ratchet
    holds, it says so among `sig`'s reasons.
    """
    detected = classify(sig)
    if override and override in ORDER:
        detected = override if ORDER[override] > ORDER[detected] else detected
    if previous in ORDER and ORDER[previous] > ORDER[detected]:
        sig.reasons.append(f"ratchet held at {previous} (probe said {detected})")
        return previous
    return detected


def _record(ctx: GitContext, resolved: str, sig: StageSignals) -> None:
    """The ratchet's marker for `resolved`, written once, and the signals that resolved it."""
    marker = _reached_path(ctx, resolved)
    # Never for the floor. `prototype` is order 0, so a `reached-prototype.json` cannot
    # prevent a regression — there is nothing below it to regress to — and writing one
    # put an untracked file into the working tree of every repository that merely
    # started a session. Reported from a real install where `git status` must be clean.
    # A marker above the floor is real state, and is yours to commit.
    if ORDER[resolved] > 0 and not marker.exists():
        # A constant, and deliberately so: anything varying here — a timestamp, a
        # host, a signal dump — reintroduces the conflict this shape exists to remove.
        store.write_json(marker, {"stage": resolved}, mode=0o644)

    store.write_json(
        store.tier_b(ctx, SIGNALS_FILE),
        {"stage": resolved, "observed_at": time.time(), "signals": sig.to_dict()},
    )


def current(
    ctx: GitContext, override: str | None = None, record: bool = True
) -> tuple[str, StageSignals]:
    """Resolve the stage, applying the ratchet so it never regresses.

    `record=False` resolves without writing anything. `claude-bp status` needs that: it
    was creating `.claude/claude-bestpractice/stage/reached-<stage>.json` in the working
    tree and leaving it untracked, so merely *looking* at the repository dirtied it. A
    command named `status` must not mutate what it reports on, and it shows every signal,
    so it probes them all.

    The gates still record — they are the ones with a mandate to change state — and they
    resolve the stage on every tool call, so their probe skips what cannot move the stage
    the ratchet holds, and at the top it is not run (decision 0081).
    """
    previous = recorded_stage(ctx)
    if not record:
        sig = probe(ctx)
        return _resolve(sig, previous, override), sig
    if previous == REVENUE:
        resolved, sig = REVENUE, StageSignals(reasons=[f"ratchet held at {REVENUE}, the top: not probed"])
    else:
        sig = probe(ctx, held=previous)
        resolved = _resolve(sig, previous, override)
    _record(ctx, resolved, sig)
    return resolved, sig


def gates_for(stage: str) -> dict[str, bool]:
    """Which gates this stage governs. Every key here is read by a gate; see below.

    The prototype row is deliberately short, and nothing in the table ever switches off
    as the stage rises — the founder's most valuable repository must not be the least
    protected one.
    """
    return {
        # Always. The spine does not scale down: a prototype that lies about passing
        # tests is exactly as useless as a revenue system that does.
        "evidence_gate": True,
        "scope_drift": True,
        # The board has to be true from the first day. A prototype with three sessions on
        # it needs to know what the other two are holding exactly as much as a revenue
        # system does — more, because nothing else is written down yet.
        "ledger": True,
        "clean_rerun": ORDER[stage] >= ORDER[TRACTION],
        "migration_gate": ORDER[stage] >= ORDER[TRACTION],
    }


# Deliberately absent, and this list is the point of the table rather than a footnote to
# it. `triple_run_critical`, `backup_restore_check`, `forbid_compat_shims`,
# `worktree_db_isolation` and `secret_scan` were all declared here and read by nothing.
# A flag no consumer reads is not a feature behind a switch, it is a claim — and an
# unimplemented claim in a project whose thesis is "verify, do not assert" is the worst
# kind of bug it can have. Three of those five were promised by name in three READMEs.
#
# The last two are subtler and worth naming separately, because they were true:
# the credential pre-write scan and the loop detector really do fire at every stage.
# But this table did not make them fire — `pre-tool` runs the scan unconditionally and
# reads the loop switch from `config`. A row that merely agrees with behaviour it does
# not control is a second source of truth, and the moment the two disagree the table is
# the one that gets believed. `test_every_declared_gate_has_a_consumer` keeps it empty.
