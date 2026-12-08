"""Provisioning a worktree, shared by the hook that owns creation and the gate that needs one.

Extracted because the refusal used to hand the agent a command to run, and a command the
agent runs is a question the founder gets asked — either as a permission prompt for
`git worktree add`, or as the agent stopping to ask whether it should. Reported as exactly
that: a chip in the chat asking whether to use a worktree.

Neither is a decision the founder owns. The plugin's own autonomy line says to ask them for
money, legal exposure and product direction, and this is none of those — it is the plugin's
own rule being satisfied. A hook runs without a permission prompt, so the way to stop asking
is for the plugin to do it itself.

Same semantics as the `WorktreeCreate` hook, because it is the same code: outside the
repository so it never shows up in a status or a glob, trusted at birth or project settings
and hooks silently never load, and a port and database name derived per tree so two sessions
do not race on one dev server.
"""

from __future__ import annotations

import contextlib
import fnmatch
import hashlib
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
from dataclasses import replace
from pathlib import Path
from typing import NamedTuple

from . import claude_process, hostos, store
from .gitctx import GitContext, GitError, Trunk, quiet_env, resolve
from .gitctx import trunk as the_trunk

PORT_BASE = 41000
PORT_RANGE = 900


def derive_port(worktree_path: str) -> int:
    digest = hashlib.sha256(worktree_path.encode()).hexdigest()
    return PORT_BASE + (int(digest[:8], 16) % PORT_RANGE)


# Postgres keeps 63 bytes of an identifier and silently drops the rest.
DB_NAME_MAX = 60


def derive_db_name(repo_name: str, branch: str) -> str:
    """The database a tree gets, unique to it for as long as its name is.

    Cut at the limit, a long name lost its tail — and the tail is the per-session hash that
    tells two trees apart, so two sessions given the same instruction in a repository with
    a forty-character name derived one database between them, the collision this exists to
    prevent. So a name that has to be cut keeps a hash of all of it in place of what went.
    """
    safe = re.sub(r"[^a-z0-9_]", "_", f"{repo_name}_{branch}".lower())
    if len(safe) <= DB_NAME_MAX:
        return safe or "claude_bestpractice_dev"
    whole = hashlib.sha256(safe.encode()).hexdigest()[:8]
    return f"{safe[:DB_NAME_MAX - len(whole) - 1]}_{whole}"


ENV_FILE = ".env"
# The record key holding the sha256 of the .env text this plugin seeded into a tree, as read back
# (card 0224): that .env is the plugin's own at removal whatever the main checkout's says since.
# A record without it is a tree seeded before 2.32.0, judged by `_seeded_envs` alone.
SEEDED_ENV_SHA = "seeded_env_sha256"
ENV_EXAMPLE = (".env.example", ".env.sample", ".env.template")
# The dotenv files a framework loads in development, the nearest first: a key one of them sets is
# not read from the ones after it (Next.js, Vite, dotenv-flow, Rails' dotenv). A database named
# in `.env.local` was a tree with no database at all here, and a shared one in fact.
DOTENV = (".env.development.local", ".env.local", ".env.development", ENV_FILE)
_ASSIGNMENT = re.compile(r"\s*(?:export\s+)?(?P<key>[A-Za-z_][A-Za-z0-9_.]*)\s*=\s*")


def _entry(line: str) -> tuple[str, str, int, int] | None:
    """(key, value, where the value starts, where it ends) of a dotenv assignment, else None.
    A quoted value runs to its closing quote; a bare one to a `#` after whitespace."""
    found = _ASSIGNMENT.match(line)
    if not found or line.lstrip().startswith("#"):
        return None
    start = found.end()
    if line[start:start + 1] in ("'", '"'):
        end = line.find(line[start], start + 1)
        end = len(line) if end < 0 else end
        return found["key"], line[start + 1:end], start + 1, end
    comment = re.search(r"\s#", line[start:])
    value = (line[start:start + comment.start()] if comment else line[start:]).rstrip()
    return found["key"], value, start, start + len(value)


def databases_in(text: str) -> list[tuple[str, str]]:
    """(key, url) of every Postgres URL a dotenv file assigns, whatever the key: a database is
    known by its value, and `POSTGRES_URL`, `DIRECT_URL` or `DB_URL` was no database here."""
    entries = (_entry(line) for line in text.splitlines())
    return [(entry[0], entry[1]) for entry in entries if entry and is_postgres(entry[1])]


def _databases_with_keys(tree: Path) -> list[tuple[str, str]]:
    """(key, url) of every Postgres URL this tree loads, nearest file first; a key a nearer file
    already set is not read again."""
    seen: set[str] = set()
    found = []
    for name in DOTENV:
        text = _read(tree / name)
        for key, url in databases_in(text):
            if key not in seen:
                found.append((key, url))
        seen.update(entry[0] for entry in map(_entry, text.splitlines()) if entry)
    return found


def databases_of(tree: Path) -> list[str]:
    """Every database this tree is configured to use, the nearest first, each once."""
    return list(dict.fromkeys(url for _key, url in _databases_with_keys(tree)))


def _with_database(text: str, url: str, key: str, shared: str) -> str:
    """Rename the database `shared` to the one `url` names in every URL of this dotenv text that
    names it, each keeping its own host, port and query; where none does, set `key` to `url`.
    Everything else untouched.

    Merged rather than overwritten because the file is usually the founder's: it carries
    keys, hosts and secrets that a worktree needs as much as the main checkout does, and
    rewriting it would be this plugin destroying configuration to fix a database name.
    """
    name, out, renamed = split_dsn(url)[1], [], False
    for line in text.splitlines():
        entry = _entry(line)
        if entry and is_postgres(entry[1]) and split_dsn(entry[1])[1] == shared:
            head, _was, query = split_dsn(entry[1])
            line = f"{line[:entry[2]]}{head}/{name}{query}{line[entry[3]:]}"
            renamed = True
        out.append(line)
    if not renamed:
        out.append(f"{key}={url}")
    return "\n".join(out).strip() + "\n"


def _seed_for(tree: Path, seed_from: Path | None, examples: bool = True) -> str:
    """The dotenv body a new tree should start from.

    Its own file first. Then the MAIN CHECKOUT's, because a fresh `git worktree add`
    checks out no gitignored file and `.env` is gitignored in every project that has one
    — so without this the tree is born with a database name and nothing else: no host, no
    keys, no credentials, and the isolation is the thing that broke the session.

    `.env.example` last, for a repository whose main checkout has no `.env` either — and
    only when there is a database to name, because a template is where that URL is taken
    from, not a file a tree needs for its own sake.
    """
    for candidate in (tree / ENV_FILE, (seed_from / ENV_FILE) if seed_from else None):
        if candidate is not None and hostos.is_file(candidate):
            return candidate.read_text(encoding="utf-8", errors="surrogateescape")
    for name in ENV_EXAMPLE if examples else ():
        if hostos.is_file(tree / name):
            return (tree / name).read_text(encoding="utf-8", errors="surrogateescape")
    return ""


def isolate_database(tree: Path, url: str, seed_from: Path | None = None) -> bool:
    """Give this worktree the main checkout's `.env`, on its own DATABASE_URL when it has one.

    Worktrees isolate files and nothing else: every one of them points at the same
    database daemon, so one session's `idle in transaction` blocks every sibling's tests
    on its locks. Measured on a real repository: seventy seconds became twenty minutes,
    and the transaction holding it had been open for nearly a day (#164).

    Only the database NAME changes; see `_seed_for` for where the rest comes from. An empty
    `url` means no database is configured, and then nothing is added to what is copied.
    False when nothing was written.
    """
    try:
        body = _seed_for(tree, seed_from, examples=bool(url))
        if url:
            key, shared = _shared_database(seed_from or tree)
            body = _with_database(body, url, key, split_dsn(shared)[1])
        if not body.strip():
            return False
        (tree / ENV_FILE).write_text(body, encoding="utf-8")
    except OSError:
        return False
    return True


def split_dsn(url: str) -> tuple[str, str, str]:
    """(everything before the database, the database name, the query string).

    The query is carried separately because it is not decoration: `?sslmode=require` is
    how every managed Postgres is reached, and rebuilding the URL without it produces a
    tree that cannot connect at all — a worse failure than the one isolation prevents.
    """
    # The query first: `?sslrootcert=/etc/ssl/ca.pem` carries a slash of its own, and
    # splitting the whole URL on its last one renamed the certificate instead of the
    # database — leaving the tree on the shared database with a broken CA path.
    base, mark, query = url.partition("?")
    head, _, name = base.rpartition("/")
    return head, name, mark + query


def dsn_for(ctx: GitContext, database: str) -> str:
    """This tree's DSN, keeping whatever the main checkout already points at. "" for none.

    Host, port, user and password come from the founder's own `.env`, or the template the
    repository ships; only the database NAME is replaced. Inventing a connection string
    would be this plugin guessing credentials it has never seen — and it did exactly that:
    a project with no database at all got `postgresql://localhost:5432/<tree>` written
    into an untracked `.env` in every tree, which then stood in `git status` and in the
    paths the Stop gate asked a session to claim.
    """
    _key, existing = _shared_database(main_checkout(ctx))
    if "/" not in existing:
        return ""
    head, _name, query = split_dsn(existing)
    return f"{head}/{database}{query}"


def _shared_database(root: Path) -> tuple[str, str]:
    """(key, url) of the database a tree is derived from: the first the checkout loads, else the
    template's. ("", "") for none."""
    found = _databases_with_keys(root) or [
        entry for name in ENV_EXAMPLE for entry in databases_in(_read(root / name))]
    return found[0] if found else ("", "")


def _read(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="surrogateescape")
    except OSError:
        return ""


# The scheme this plugin knows how to ask about. Everything else is `worktree_setup`'s,
# exactly as before: the point is not to guess at databases in general, it is that a DSN
# saying `postgresql://` has already told us what it is.
_POSTGRES = ("postgres://", "postgresql://")

# Every Postgres server has it, and asking the SERVER is the only way to get an answer
# that means what it says: connecting to a database that is not there fails, and so does
# a server that is down, an address that is wrong, and a password that has changed.
_MAINTENANCE = "postgres"

# Long enough for a managed server across the Atlantic, short enough that an unreachable
# one does not hold up a worktree the founder is waiting for.
_PSQL_TIMEOUT = 5.0


def is_postgres(url: str) -> bool:
    return url.strip().lower().startswith(_POSTGRES)


def _literal(text: str) -> str:
    return "'" + text.replace("'", "''") + "'"


def _identifier(text: str) -> str:
    return '"' + text.replace('"', '""') + '"'


def has_client() -> bool:
    """Is there a `psql` on this machine at all?

    Asked separately from whether the server answered, because the two produce opposite
    advice and were coming out as one sentence: a developer machine talking to Postgres
    through `psycopg` from a virtualenv has no command-line client and never needed one,
    and telling that machine "could not reach the server" is both wrong and a dead end
    (#175). The server was fine. The client was never installed.
    """
    return shutil.which("psql") is not None


def _psql(dsn: str, sql: str) -> tuple[bool, str]:
    """Run one statement. (reached the server, what it printed)."""
    try:
        done = subprocess.run(
            ["psql", dsn, "-Atqc", sql], capture_output=True,
            encoding="utf-8", errors="surrogateescape", timeout=_PSQL_TIMEOUT,
        )
    except (OSError, subprocess.SubprocessError):
        return False, ""
    return done.returncode == 0, done.stdout.strip()


def database_present(url: str) -> bool | None:
    """Does the database this URL names exist? None when it cannot be told.

    None is not a synonym for False anywhere it is read. No `psql`, a scheme we do not
    know, a server that is asleep — every one of those means this plugin has learned
    nothing, and saying "missing" on the strength of it would put a false alarm on the
    board of every repository that does not use Postgres.
    """
    if not is_postgres(url):
        return None
    head, name, query = split_dsn(url)
    if not name:
        return None
    reached, answer = _psql(f"{head}/{_MAINTENANCE}{query}",
                            f"select 1 from pg_database where datname = {_literal(name)}")
    return (answer == "1") if reached else None


def create_database(url: str) -> tuple[bool, str]:
    """Create the database this URL names. (done, what to say about it).

    This is the one thing in the whole isolation path that touches a server rather than a
    file, and it never happens on its own: `worktree_setup` is the founder's line, and
    this runs only when they have put it there. A plugin that issues DDL because it
    inferred that it should is a plugin that will one day infer it about production.
    """
    if not is_postgres(url):
        return False, "not a Postgres URL; `worktree_setup` is where this project says how"
    head, name, query = split_dsn(url)
    if not name:
        return False, "no database name in DATABASE_URL"
    if not has_client():
        return False, (
            f"there is no `psql` on this machine, so nothing here can create {name}. "
            "Either install one (`postgresql-client`), or let the project do it, which is "
            "what `worktree_setup` is for — a repository whose DATABASE_URL works at all "
            "already has a driver behind it"
        )
    present = database_present(url)
    if present is None:
        return False, f"could not reach the server that holds {name}"
    if present:
        return True, f"{name} is already there"
    reached, _out = _psql(f"{head}/{_MAINTENANCE}{query}",
                          f"create database {_identifier(name)}")
    return (True, f"created {name}") if reached else (False, f"the server refused to create {name}")


def run_setup(tree: Path, command: list[str]) -> bool:
    """Let the project set up a new tree its own way. False when it could not.

    Its database above all, but not only: the same line installs what a fresh checkout does
    not have. The command is the project's, because creating a database is the one part of
    this a plugin cannot know: `createdb` is Postgres, and hardcoding it breaks the first
    repository that is not. It lives in `config.json`, which `pre-tool` refuses to the
    session — so it is the founder's line, not one an agent rewrites when it is in the way.

    Fails open. A worktree that exists without its database is recoverable by hand; a
    worktree that failed to be created is a session that cannot start.
    """
    if not command:
        return True
    try:
        done = subprocess.run(
            list(command), cwd=str(tree), capture_output=True,
            encoding="utf-8", errors="surrogateescape", timeout=300,
        )
    except (OSError, subprocess.SubprocessError):
        return False
    return done.returncode == 0


def database_of(tree: Path) -> str:
    """The database this tree is configured to use first (`databases_of`), or "" for none."""
    return next(iter(databases_of(tree)), "")


def _in_both(here: list[str], tree: Path) -> str:
    """The first of `here` that `tree` is configured to use too, or ""."""
    theirs = databases_of(tree)
    return next((url for url in here if url in theirs), "")


def shared_database(ctx: GitContext) -> tuple[Path, str] | None:
    """Another working tree of this clone naming this tree's database, as (tree, name).

    Not a liveness question, and deliberately not. A database is shared with whatever
    points at it: the main checkout, a tree made by hand, the dev server the founder runs
    out of the main checkout. None of those is a session in the registry, and asking the
    registry answered "nothing is sharing this" in the case that produced #182 — one
    worktree made with plain `git worktree add` inherited the main checkout's `.env`,
    every live session was properly isolated, and the run in that tree was still being
    perturbed by neighbours the registry could not see.

    So the question is asked of the TREES, which is where the answer is written down. None
    where git cannot list them: the board names no neighbour for that start.
    """
    from . import gitpolicy
    from .gitctx import GitError

    here = databases_of(ctx.worktree_root)
    if not here:
        return None
    mine = hostos.resolve(ctx.worktree_root)
    try:
        trees = gitpolicy.working_trees(ctx)
    except GitError:
        return None
    for tree in trees:
        both = _in_both(here, tree) if tree != mine else ""
        if both:
            return tree, split_dsn(both)[1] or both
    return None


def slugify(text: str, fallback: str = "work") -> str:
    """An ASCII, git-safe, filesystem-safe slug — or the fallback when nothing survives.

    Transliterated (`store.ascii_words`), because a branch called `work` says nothing."""
    return "-".join(store.ascii_words(text)[:5])[:60].strip("-") or fallback


# Beside the founder's `~/.claude.json` and named as ours, so it can never be mistaken for a
# lock the CLI itself takes on that file.
TRUST_LOCK = ".claude.json.claude-bestpractice.lock"


def trust(path: str) -> bool:
    """Mark a worktree trusted so project settings and hooks actually load.

    In an untrusted worktree every project `permissions.allow` entry is ignored, plugin
    hooks never run, and in headless mode prompting means auto-denial — it fails safe and
    looks exactly like a model failure.

    Under a lock, with the file re-read inside it, because trees are made several at once —
    parallel isolation agents, two sessions refused in the same second — and each of them
    wrote back the file it had read: of six trusted at one instant, one survived, and five
    trees ran with their hooks switched off. Only this one key is changed; everything else
    is written back exactly as it was read under the lock.
    """
    try:
        with store.file_lock(Path.home() / TRUST_LOCK):
            return _trusted_in(Path.home() / ".claude.json", path)
    except (OSError, store.LockTimeout):
        return False


def _trusted_in(config: Path, path: str) -> bool:
    """Set this one path's trust in the file at `config`. False when it cannot be done."""
    try:
        data = json.loads(config.read_text(encoding="utf-8")) if hostos.exists(config) else {}
    except (OSError, json.JSONDecodeError):
        return False
    if not isinstance(data, dict):
        return False

    projects = data.setdefault("projects", {})
    if not isinstance(projects, dict):
        return False
    entry = projects.setdefault(path, {})
    if not isinstance(entry, dict):
        return False
    entry["hasTrustDialogAccepted"] = True

    try:
        store.atomic_write(config, json.dumps(data, indent=2), mode=0o600, follow_symlink=True)
    except OSError:
        return False
    return True


def record(ctx: GitContext, slug: str, absolute: str, branch: str, trusted: bool,
           session_id: str = "", harness_id: str = "") -> dict:
    body = {
        "path": absolute,
        "branch": branch,
        "port": derive_port(absolute),
        "database": derive_db_name(ctx.worktree_root.name, slug),
        "trusted": trusted,
        # Who it was made for, and the fact that WE made it. Both are read by the reaper:
        # it may only remove trees this plugin provisioned, for sessions that are gone.
        "session_id": session_id,
        "provisioned_by_plugin": True,
    }
    # The session a tree was made for when it has no id to name yet: `worktree-create`
    # makes the tree before the session has ever stood in it. Only the harness id, and never
    # in `session_id`'s place — the reaper reads that one, and those trees stay out of it.
    if harness_id:
        body["harness_id"] = harness_id
    store.write_json(store.tier_b(ctx, "worktrees", f"{slug}.json"), body)
    remember_database(ctx, body["database"])
    return body


# Every database name a record of this clone named, kept after the record goes with its tree: the
# evidence that a database on the server is this clone's. A name read off the server only LOOKS
# like this clone's — a second clone in a directory of the same name, on the same dev server,
# derives names of exactly that form for its own live trees (`orphaned_databases`).
DATABASES_RECORDED = "databases-recorded.jsonl"
DATABASES_RECORDED_MAX = 2000


def remember_database(ctx: GitContext, name: str) -> None:
    """Write down that this clone derived `name` for a tree of its own, once. Fails open: what is
    not written down is later listed as "no record here", never dropped."""
    if not name:
        return
    path = store.tier_b(ctx, DATABASES_RECORDED)
    with contextlib.suppress(OSError, store.LockTimeout):
        if name in _remembered(path):
            return
        store.append_jsonl(path, {"database": name, "at": time.time()}, locked=True)
        store.compact_jsonl(path, lambda rows: rows[-DATABASES_RECORDED_MAX:],
                            past_bytes=DATABASES_RECORDED_MAX * 64)


def _remembered(path: Path) -> set[str]:
    return {str(row.get("database") or "") for row in store.read_jsonl(path)
            if isinstance(row, dict)} - {""}


def recorded_databases(ctx: GitContext) -> set[str]:
    """Every database name this clone has a record of: its trees' records, and the names those
    records carried before they went (`remember_database`)."""
    names = {str(body.get("database") or "") for body in _provisioned(ctx)}
    return (names | _remembered(store.tier_b(ctx, DATABASES_RECORDED))) - {""}


def _forget_record(ctx: GitContext, record_path: Path) -> None:
    """Delete a tree's record, its database's name kept first: a record written before
    `remember_database` existed carries the only trace of it."""
    body = store.read_json(record_path, default={}) or {}
    if isinstance(body, dict):
        remember_database(ctx, str(body.get("database") or ""))
    with contextlib.suppress(OSError):
        record_path.unlink()


def record_for(ctx: GitContext, tree: Path) -> tuple[Path, dict]:
    """The record this plugin wrote for a tree, found by the path in it. ("", {}) if none."""
    try:
        records = sorted(store.tier_b(ctx, "worktrees").glob("*.json"))
    except OSError:
        return Path(""), {}
    wanted = str(tree)
    for path in records:
        body = store.read_json(path, default={}) or {}
        if isinstance(body, dict) and str(body.get("path") or "") == wanted:
            return path, body
    return Path(""), {}


DATABASE_MISSING = "database_missing"


def note_database(ctx: GitContext, tree: Path, url: str) -> bool | None:
    """Ask the server whether this tree's database is there, and write down the answer.

    Asked ONCE, when the tree is made, because that is the moment this plugin has written
    a name nothing has created — and because a probe on every session start is a database
    connection it has no business opening on a schedule.

    Returns what was learned, `None` when nothing was.
    """
    present = database_present(url)
    path, body = record_for(ctx, tree)
    # `Path("")` stringifies to `"."`, which is truthy AND is a directory — so the guard
    # read "there is a record" for every tree this plugin never made, and the write landed
    # on `os.replace(tmp, ".")`: `Device or resource busy`, out of `claude-bp database`,
    # after the database had already been created. Asked of the NAME, which is empty
    # exactly when there is no record (#216).
    if not path.name or not isinstance(body, dict):
        return present
    if present is False:
        body[DATABASE_MISSING] = True
    else:
        body.pop(DATABASE_MISSING, None)
    store.write_json(path, body)
    return present


def missing_database_line(ctx: GitContext) -> str:
    """The one alert a tree born without its database gets, and only that tree.

    Without it the tree is simply broken: every command in it fails with `database "..."
    does not exist`, which reads as a broken project rather than a setup step nobody ran,
    and the founder is the one who has to work out which switch is the cure (#167).
    """
    _path, body = record_for(ctx, ctx.worktree_root)
    if not body.get(DATABASE_MISSING):
        return ""
    name = str(body.get("database") or "this tree's database")
    return (f"DATABASE: the server has no `{name}`, which is what this tree points at. "
            f"Run `claude-bp database` to create it, and set `worktree_setup claude-bp "
            f"database` so every later tree is born with one.")


def unisolated_database_line(ctx: GitContext) -> str:
    """The one alert a worktree gets when the database it points at is not its own.

    A tree made with plain `git worktree add` never reaches the hook that derives a
    database name, and `.env` is gitignored in every project that has one — so it is born
    reading the main checkout's file and pointing at the shared database. Nothing fails
    loudly: the suite in that tree fails intermittently, in whichever file talks to the
    database, for whatever the neighbours are doing to it. Three failures, then one on a
    rerun, then 3293 passed in 23s once the tree had a database nobody else held — same
    commit every time (#182).

    A worktree only. The main checkout is where the shared database legitimately lives —
    it is the file every tree is seeded FROM — so telling it to move would break every
    tree seeded after it, which is the deadlock #181 reports from the other direction.
    """
    if not ctx.is_worktree:
        return ""
    shared = shared_database(ctx)
    if shared is not None:
        tree, name = shared
        return (f"DATABASE: this tree points at `{name}`, which is also {tree.name}'s. "
                "Worktrees isolate files and nothing else, so a suite run here can fail for "
                "the neighbours rather than for the code. `claude-bp database` after giving "
                f"its URL in {ENV_FILE} a name nobody else holds.")
    foreign = _not_derived(ctx)
    if not foreign:
        return ""
    return (f"DATABASE: this tree is not isolated: it also reads `{split_dsn(foreign)[1] or foreign}`, "
            "which is not the database this plugin derived for it, so nothing here can say who "
            f"else uses it. Point it at this tree's own in {' or '.join(DOTENV)}, or say so with "
            "`isolate_databases off`.")


def _not_derived(ctx: GitContext) -> str:
    """A database this plugin's tree is configured to use besides the one it derived, or ""."""
    _record, body = record_for(ctx, ctx.worktree_root)
    derived = str(body.get("database") or "") if isinstance(body, dict) else ""
    return next((url for url in databases_of(ctx.worktree_root)
                 if derived and split_dsn(url)[1] != derived), "")


# The first half of a branch this plugin makes, `work/<topic>`. Not a Conventional Commits type:
# when the tree is made nothing has been done yet, and the type is what the commits on the
# branch turn out to be, which the commit gate holds to `type(scope): summary` and the pull
# request's title carries. Guessed from words in the task, "Add tests for the bug report form"
# went to `fix/` (decision 0136).
BRANCH_PREFIX = "work"


def session_slug(task: str, session_id: str) -> str:
    """Task-derived, and unique per session — because sharing one is the whole failure.

    Two sessions with no recorded prompt both slugged to `work`, and two sessions given the
    same instruction both slugged the same. `provision` returns an existing directory, so
    the second session would have been sent into the first one's tree — by the gate whose
    entire purpose is to stop exactly that. Reported as a naming nit; it is the silent
    overwrite, arrived at from the other side.

    The suffix is short and derived from the session, so the same session refused twice is
    still sent to the same place.
    """
    base = slugify(task)
    if not session_id:
        return base
    return f"{base}-{hashlib.sha256(session_id.encode()).hexdigest()[:8]}"


# Where Claude Code makes its own worktrees, and the only location its `EnterWorktree`
# enters without asking. Every other path returns `ask` from that tool's own safety check,
# which no hook approval and no `permissions.allow` entry can clear (#91, #111).
HOME = Path(".claude") / "worktrees"


def _within(path: Path, directory: Path) -> bool:
    return hostos.resolve(directory) in hostos.resolve(path).parents


def level_with_the_trunk(ctx: GitContext, others: list) -> str:
    """Fast-forward the main checkout to the trunk it lags, from a session starting in it.
    What was done or why it was not, for the board; "" where nothing needed doing.

    Nothing else moves that tree: sessions work in their own trees and merge on GitHub, so a
    founder's main checkout stood 107 commits behind `origin/main` while every session started
    in it read, and was told to fix, code the trunk had replaced. Only from the tree itself,
    only where no other live session is in it, only on the trunk's own branch, and only
    `--ff-only`, which makes no commit and which git refuses over anything uncommitted it
    would touch. Nothing is fetched: the trunk is as the clone last saw it.
    """
    main = hostos.resolve(main_checkout(ctx))
    found = the_trunk(ctx)
    trunk = found.remote
    if hostos.resolve(ctx.worktree_root) != main or not trunk or ctx.branch != found.name \
            or any(hostos.resolve(Path(record.worktree)) == main for record in others):
        return ""
    ahead, behind = _lag(main, trunk)
    if not behind:
        return ""
    if ahead:
        return (f"the main checkout has {ahead} commit(s) {trunk} does not, and is {behind} "
                f"behind it: nothing here moves it")
    # `--no-overwrite-ignore`: git refuses a fast-forward over a modified or untracked file and
    # writes over an ignored one without a word. The founder's own `local.json`, ignored here
    # and tracked on the trunk since, came out of a session start holding the trunk's copy.
    merged = subprocess.run(["git", "merge", "--ff-only", "--no-overwrite-ignore", "--quiet",
                             trunk], cwd=str(main),
                            capture_output=True, encoding="utf-8", errors="surrogateescape",
                            timeout=60)
    if merged.returncode == 0:
        return f"the main checkout was {behind} commit(s) behind {trunk}, and now is level with it"
    reason = next((line for line in merged.stderr.splitlines() if line.strip()), "git refused")
    return (f"the main checkout is {behind} commit(s) behind {trunk}, and `git -C {main} merge "
            f"--ff-only {trunk}` was refused: {reason.strip()[:160]}")


def _lag(tree: Path, trunk: str) -> tuple[int, int]:
    """(commits the tree has that `trunk` lacks, commits `trunk` has that the tree lacks);
    (0, 0) where git cannot say."""
    from .gitctx import _status

    code, counted = _status(["rev-list", "--left-right", "--count", f"HEAD...{trunk}"], tree)
    numbers = counted.split()
    if code != 0 or len(numbers) != 2 or not all(number.isdigit() for number in numbers):
        return 0, 0
    return int(numbers[0]), int(numbers[1])


# One fetch of the trunk after a merge, at most this long and never past the deadline pr-opened
# passes down: its fifteen seconds may already have gone ten on asking GitHub whether the merge is
# its own (decision 0187).
_FETCH_SECONDS = 4.0
# The least time left before the deadline that a fast-forward is started with: a merge's few files.
# One stopped part way, past the deadline, leaves part of the new trunk written over the old HEAD
# and the next follow refused over the files it changed, so with less left none is started.
_FOLLOW_SECONDS = 8.0
# The clock the deadline is read on; tests patch it.
_clock = time.monotonic


def follow_the_trunk(ctx: GitContext, others: list, deadline: float | None = None) -> str:
    """Bring the clone's trunk level with GitHub's after a merge the gate let through: one fetch
    of it, then a fast-forward of the local branch, in the tree that has it out or, where none
    has, of the ref alone. What stops it, for the chat that merged; "" where it followed, was
    level already, or the clone names no remote trunk.

    `gh pr merge` merges on GitHub and fetches nothing, and a chat that merged all night left
    the clone's `main` at the commit it had when it began, and every chat starting there on it
    (#500). Decision 0061 levels only at a session start in the main checkout, which such a chat
    never makes again. `others` are the live sessions of every other chat: one standing in the
    tree with the trunk out keeps it, as 0061 keeps it, since its files would change under it.
    Never over a commit the trunk lacks, never over a change to a tracked file, staged or not,
    and never over an untracked or ignored file the trunk would write. With GitHub out of reach
    the trunk followed is the one this clone last fetched.

    `deadline`, on `_clock`, is when the hook that runs this must be done with it: the fetch gets
    what is left of it, up to `_FETCH_SECONDS`, and a fast-forward in a tree is started only
    with `_FOLLOW_SECONDS` left, and then gets all of it. None: the fetch's and the merge's own
    times, from now.
    """
    found = the_trunk(ctx)
    name, remote = found.name, found.remote
    if not name or not remote:
        return ""
    if deadline is None:
        deadline = _clock() + _FETCH_SECONDS + _FOLLOW_SECONDS
    _fetch_the_trunk(ctx, name, remote, min(_FETCH_SECONDS, deadline - _clock()))
    ahead, behind = _branch_lag(main_checkout(ctx), name, remote)
    if not behind:
        return ""
    stays = f"Local `{name}` stays {behind} commit(s) behind `{remote}`"
    if ahead:
        return (f"{stays}: it has {ahead} commit(s) of its own `{remote}` does not, and nothing "
                "here merges, rebases or resets it.")
    tree = next((path for path, branch, state in _trees_as_git_lists_them(ctx)
                 if branch == name and state != _PRUNABLE), None)
    if tree is None:
        return _move_the_ref(ctx, name, remote, stays)
    return _follow_in(ctx, tree, remote, stays, others, deadline)


def _fetch_the_trunk(ctx: GitContext, name: str, remote: str, seconds: float) -> None:
    """One fetch of the trunk into `remote`, from the main checkout, never prompting, stopped
    with SIGTERM past `seconds` so git drops its locks; none with no time left. Whatever it
    answers, the trunk followed is the one this clone then holds."""
    from . import mergecheck

    origin = remote[:-len(name) - 1] if remote.endswith("/" + name) else ""
    if origin:
        mergecheck._run(replace(ctx, worktree_root=main_checkout(ctx)),
                        ["git", "fetch", "-q", "--no-tags", origin,
                         f"+refs/heads/{name}:refs/remotes/{remote}"], seconds, None)


def _branch_lag(where: Path, name: str, remote: str) -> tuple[int, int]:
    """(commits the local branch `name` has that `remote` lacks, commits it lacks); (0, 0)
    where git cannot say."""
    from .gitctx import _status

    code, counted = _status(["rev-list", "--left-right", "--count",
                             f"refs/heads/{name}...refs/remotes/{remote}"], where)
    numbers = counted.split()
    if code != 0 or len(numbers) != 2 or not all(number.isdigit() for number in numbers):
        return 0, 0
    return int(numbers[0]), int(numbers[1])


def _follow_in(ctx: GitContext, tree: Path, remote: str, stays: str, others: list,
               deadline: float) -> str:
    """Fast-forward `tree`, which has the trunk out, to `remote` before `deadline`; why not,
    or ""."""
    held = hostos.resolve(tree)
    there = [record.session_id for record in others if hostos.resolve(Path(record.worktree)) == held]
    if there:
        return (f"{stays}: another chat's session ({there[0]}) is in {tree}, which has it out, "
                "and its files would change under it. A session starting there with none other "
                "in it, or the next merge, brings it level.")
    command = f"`git -C {tree} merge --ff-only {remote}`"
    late = (f"{stays}: too little of the merge hook's time was left to finish {command}, so it was "
            "not started. Run it, or the next merge, or a session starting there with none other "
            "in it, brings it level.")
    changed = _changed_tracked(tree, deadline - _clock())
    if changed is None:
        return late if _clock() >= deadline else ""
    if changed:
        return (f"{stays}: {tree} holds uncommitted changes to {', '.join(changed[:3])}"
                f"{' and more' if len(changed) > 3 else ''}. Commit or set them aside, then "
                f"`git -C {tree} merge --ff-only {remote}`.")
    # Never started where it could not finish: the status above spent some of the time.
    left = deadline - _clock()
    if left < _FOLLOW_SECONDS:
        return late
    reason = _fast_forward(ctx, tree, remote, left)
    return f"{stays}: {command} was refused: {reason}" if reason else ""


def _fast_forward(ctx: GitContext, tree: Path, remote: str, seconds: float) -> str:
    """`git merge --ff-only` of `remote` in `tree`, stopped with SIGTERM past `seconds`; why
    git did not, or "" where it did."""
    from . import mergecheck

    # `--no-overwrite-ignore`, as 0061: git writes over an ignored file the trunk now tracks
    # without a word, and refuses over an untracked one.
    merged = mergecheck._run(replace(ctx, worktree_root=Path(tree)),
                             ["git", "merge", "--ff-only", "--no-overwrite-ignore", "--quiet",
                              remote], seconds, None)
    if merged is not None and merged.returncode == 0:
        return ""
    said = merged.stderr if merged is not None else ""
    reason = next((line for line in said.splitlines() if line.strip()), "it did not finish in time")
    return reason.strip()[:160]


def _move_the_ref(ctx: GitContext, name: str, remote: str, stays: str) -> str:
    """Fast-forward `refs/heads/<name>`, which no tree has out, to `remote`: only from the
    commit it was measured at, so one that moved in the meantime is not written over."""
    from .gitctx import _status

    code, old = _status(["rev-parse", "--verify", "-q", f"refs/heads/{name}"], ctx.worktree_root)
    code_new, new = _status(["rev-parse", "--verify", "-q", f"refs/remotes/{remote}"],
                            ctx.worktree_root)
    if code != 0 or code_new != 0 or not old or not new:
        return ""
    if _status(["merge-base", "--is-ancestor", old, new], ctx.worktree_root)[0] != 0:
        return ""
    moved = subprocess.run(["git", "update-ref", "-m", f"fast-forward to {remote} after a merge",
                            f"refs/heads/{name}", new, old], cwd=str(ctx.worktree_root),
                           capture_output=True, encoding="utf-8", errors="surrogateescape",
                           timeout=30)
    if moved.returncode == 0:
        return ""
    reason = next((line for line in moved.stderr.splitlines() if line.strip()), "git refused")
    return f"{stays}: `git update-ref refs/heads/{name}` was refused: {reason.strip()[:160]}"


def _changed_tracked(tree: Path | str, seconds: float = 30.0) -> list[str] | None:
    """The tracked files `tree` holds a change to, staged or not, conflicted or deleted; None
    where git cannot say within `seconds`. Untracked files are not counted: git refuses a
    fast-forward over one it would write, and a main checkout carrying `.claude/` would otherwise
    never move."""
    try:
        proc = subprocess.run(["git", "status", "--porcelain", "-z", "--untracked-files=no"],
                              cwd=str(tree), capture_output=True, encoding="utf-8",
                              errors="surrogateescape", timeout=seconds, env=quiet_env())
    except (OSError, subprocess.SubprocessError):
        return None
    if proc.returncode != 0:
        return None
    entries = proc.stdout.split("\0")
    changed: list[str] = []
    rename = False
    for entry in entries:
        if rename:
            rename = False
            continue
        if len(entry) > 3:
            changed.append(entry[3:])
            rename = entry[0] in "RC" or entry[1] in "RC"
    return changed


def main_checkout(ctx: GitContext) -> Path:
    """The tree everything is provisioned under, from whichever tree is asking.

    Anchored so trees do not nest inside trees: a session refused inside
    `.claude/worktrees/a` would otherwise be sent to `.claude/worktrees/a/.claude/
    worktrees/b`, and removing `a` would then take somebody else's tree with it.

    Worked out as git works out the first entry of `git worktree list` (`get_main_worktree`,
    the same in git 2.56): the common dir's real path, less a trailing `/.git`. Not read off
    that listing, which dies while a sibling's add has `commondir` half written: this then
    answered with the asking tree itself, so a card from a linked tree was written into that
    tree, and its `.env` seeded from it (decision 0105). A bare clone or a separate git dir
    answers with the git dir, as git's listing does, and `home_of` steps out of it.
    """
    common = hostos.resolve(ctx.common_dir)
    return common.parent if common.name == ".git" else common


def home_of(ctx: GitContext) -> Path:
    """Where this plugin's trees go: `.claude/worktrees/` in the main checkout.

    A clone whose first entry is a BARE repository has no checkout to put them in, and
    `main_checkout` answers with the git directory itself — so trees were made inside
    `proj.git/`, among its objects and refs. They go beside it instead, which is where that
    layout keeps every other working tree it has.
    """
    root = main_checkout(ctx)
    bare = hostos.resolve(root) == hostos.resolve(ctx.common_dir)
    return (root.parent if bare else root) / HOME


def target_for(ctx: GitContext, slug: str) -> Path:
    """Under `.claude/worktrees/`, because that is the one place entering never prompts.

    These were siblings of the repository, and the argument for it was real: a worktree
    inside the working tree shows up in every status, every glob and every scan the
    sibling sessions run. It was answered by the layer above — since CLI v2.1.206
    `EnterWorktree` prompts for approval on any path outside `.claude/worktrees/`,
    unconditionally, before permissions are consulted at all. So the gate ordered a move
    the founder was then asked to authorise, every time, in a repository with eight
    sibling trees (#111).

    The original argument is paid for rather than dismissed: `hide` excludes this from
    git, and `.claude/` is a dot-directory, which the search tools skip by default.
    """
    return home_of(ctx) / slug


# `.git/info/exclude` and not the founder's `.gitignore`: this is a fact about one clone,
# not about the project, and a plugin that edits a tracked file to make room for its own
# scratch space is one that shows up in the founder's next diff. Same reasoning as
# decision 0001 puts Tier B in the common dir.
_EXCLUDE_LINE = "/.claude/worktrees/"

# The ledger, for the same reason and a louder one. Its files are written by EVERY session
# in the clone, into the one checkout they all share, so tracking them meant the founder's
# shared tree carried 67 modified cards belonging to a dozen branches — which refuses
# `git merge --ff-only`, which leaves that tree lagging `origin/main`, which makes its suite
# red on code nobody present wrote, which is #216, #217 and #218 in one chain (#219).
#
# Untracked is the founder's own answer to it: "если журнал всё же в репозитории — он обязан
# быть untracked". The cards stay exactly where v1.60.0 put them — in the main checkout, the
# one tree that outlives the others — so nothing about their durability changes, and
# `git worktree remove` still cannot take them.
_LEDGER_EXCLUDE = "/.claude/claude-bestpractice/plan/"

# The reports of the gate's own runs (`evidence.REPORTS_DIR`). A report git can see is
# uncommitted work to every check that asks git, and the merge was refused over one (#261).
_REPORTS_EXCLUDE = "/.claude/claude-bestpractice/test-reports/"

# The whole outputs a digest stands for (`outputs.keep`), kept for the session to read.
_OUTPUTS_EXCLUDE = "/.claude/claude-bestpractice/out/"

# The compaction checkpoints (`store.checkpoint_dir`): written into the main checkout by every
# session, read back only by the session that wrote it, pruned after `store.CHECKPOINT_DAYS`, and
# committed by nothing. Without a rule each one was untracked work in the main checkout's
# `git status`, one `git add -A` from the founder's history; fuddy showed them the day a founder's
# own rule over the whole folder was removed (card 0131).
CHECKPOINTS_EXCLUDE = "/.claude/claude-bestpractice/checkpoints/"

_EXCLUDED = (
    (_EXCLUDE_LINE, "worktrees this plugin provisions"),
    (_LEDGER_EXCLUDE, "the task ledger, written by every session and committed by none"),
    (_REPORTS_EXCLUDE, "the test reports the Stop gate asks for and reads"),
    (_OUTPUTS_EXCLUDE, "the whole outputs the digests a session read stand for"),
    (CHECKPOINTS_EXCLUDE, "the checkpoints a compaction writes and only its session reads"),
)


def hide(ctx: GitContext) -> bool:
    """Keep this plugin's own files out of `git status`, once per clone.

    Without it every session start reports the plugin's own scratch trees as untracked work
    in the founder's repository — which is the exact complaint that put them outside the
    repository in the first place — and every card any session writes lands in the shared
    checkout's `git status` (#219).
    """
    exclude = ctx.common_dir / "info" / "exclude"
    try:
        current = exclude.read_text(encoding="utf-8") if hostos.exists(exclude) else ""
    except OSError:
        return False
    present = {line.strip() for line in current.splitlines()}
    missing = [(rule, why) for rule, why in _EXCLUDED if rule not in present]
    if not missing:
        return True
    body = current if not current or current.endswith("\n") else current + "\n"
    added = "".join(f"# claude-bestpractice: {why}\n{rule}\n" for rule, why in missing)
    try:
        exclude.parent.mkdir(parents=True, exist_ok=True)
        store.atomic_write(exclude, body + added, mode=0o644)
    except OSError:
        return False
    return True


def reap_unused(ctx: GitContext, live: set, notes: list[str] | None = None) -> list[str]:
    """Remove trees this plugin made for sessions that are gone and that hold no work. `notes`
    collects what went with them, and the database one left on the server (#513): computed
    and dropped here, a session start removed the tree and said nothing of its database.

    They accumulated one per task phrasing and stayed even when the refusal was the only
    thing that ever happened in them — nine on one test repository in a single run, each
    with an empty branch and an empty directory. The plugin made them unasked, so cleaning
    them up is the plugin's job too.

    Deliberately built out of commands that REFUSE rather than checks that decide:
    `git worktree remove` without `--force` will not touch a tree with modifications, and
    the branch goes only on proof that its own work is in the trunk (`_delete_branch`). If
    either has anything to say, the tree or the branch stays. Nothing here passes a flag
    that overrides a refusal, and that is the whole safety argument — not the conditions
    below, which are only there to avoid asking.
    """
    removed: list[str] = []
    directory = store.tier_b(ctx, "worktrees")
    try:
        records = sorted(directory.glob("*.json"))
    except OSError:
        return removed

    for path in records:
        tree = _abandoned(ctx, store.read_json(path, default={}) or {}, live)
        if not tree:
            continue
        # The one thing git's refusal does not cover: it takes every ignored file. A tree
        # holding data no other tree has stays, and `stranded` names it.
        if lost_with(ctx, Path(tree[0])) != []:
            continue
        # And the other: commits on a detached HEAD are on no branch, so there is no branch
        # for `_release` to keep, and a clean tree over them went with them, under a line
        # saying nothing committed was gone. `sweep_named` already left such a tree standing.
        if _adrift(Path(tree[0])):
            continue
        # The branch is proven by `_release` itself, never handed a proof from here. This
        # passed one along — computed for the branch the tree stood on NOW — and the branch
        # it was applied to was the RECORDED one: a session that had switched to a small
        # fix, squash-merged, had its original branch force-deleted with unmerged work on
        # it, under a line saying the branches were kept.
        if _release(ctx, tree, path, notes=notes):
            removed.append(tree[0])
    return removed


def stranded(ctx: GitContext) -> list[str]:
    """Trees this plugin made, that nobody is standing in, that git refused to remove.

    The reaper is built out of commands that REFUSE — `git worktree remove` without
    `--force` will not touch a tree with modifications — so a session that died mid-edit
    leaves a tree no sweep will ever clear. That is correct, and it is also how eight of
    them accumulate: the plugin will not delete the work and nothing names it either.

    Reported, never removed. Naming them is the whole fix: an agent can finish one, commit
    it, or remove it deliberately; a sweep cannot decide which.
    """
    from . import sessions

    try:
        live = {record.session_id for record in sessions.live_sessions(ctx)}
    except Exception:  # noqa: BLE001 - a report must never be what breaks a session start
        return []
    out: list[str] = []
    try:
        records = sorted(store.tier_b(ctx, "worktrees").glob("*.json"))
    except OSError:
        return out
    for record in records:
        found = _abandoned(ctx, store.read_json(record, default={}) or {}, live)
        if not found:
            continue
        path = Path(found[0])
        if hostos.is_dir(path) and (_holds_work(path) or lost_with(ctx, path) != []):
            out.append(found[0])
    return out


# What git will say to `git worktree remove <path>` before it says anything about the work
# in it, which decides the command a tree can be named with (decision 0020). IGNORED is what
# git will NOT say: the removal goes through and takes data that exists nowhere else.
GONE = "gone"
SUBMODULES = "submodules"
IGNORED = "ignored"

# How long a tree has to have been left alone before the board calls it nobody's. A branch
# cut from the trunk a second ago is "already in the trunk" too: measured live, the board
# told one session that `worktree remove` and `branch -D` lost nothing in a tree another
# session had made one second before and was writing into. The founder's own sweep waits
# two hours for the same reason.
_QUIET_SECONDS = 2 * 3600.0


def needs_a_decision(ctx: GitContext, held: list | None = None) -> list[tuple[str, str, str]]:
    """Trees nobody is in that somebody has to decide about: (path, branch, what git says).

    Two kinds, and the empty branch is the second: a tree whose branch is already in the
    trunk, which can simply go, and a tree on a DETACHED HEAD, whose commits are on no
    branch at all and disappear with the directory. Three of the thirty-eight were the
    second kind (#220).

    The sweep and the self-removal only ever touch trees THIS PLUGIN provisioned, and most
    of those thirty-eight were not ours — a session that ran its own `git worktree add`
    leaves nothing in the registry to find, and deleting another tool's directory on a guess
    is not a thing a plugin gets to do.

    So they are named instead, which is what the founder asked for as the alternative:
    "на SessionStart печатать поимённо «эти деревья принадлежат влитым веткам, их можно
    снять»". Empty in a clone whose trees are all occupied or all still being worked on,
    which is the steady state once the plugin is putting its own away.

    Named with a command that runs, which is what the third field is for: "" where `git
    worktree remove` takes the tree as it stands, `GONE` for a registration whose directory
    was deleted by hand — `git worktree prune`, whatever its branch — and `SUBMODULES` for
    one git refuses without `--force`. A LOCKED tree is not named at all: Claude Code locks
    the tree of every agent it is running, and a lock set by hand says to leave it.

    `held`, where given, collects (path, the chats) for each tree that would be named but for a
    live chat's record there: the sweep says so, where it said nothing of such a tree (#516).
    """
    try:
        trunk = the_trunk(ctx).remote
        trees = _trees_as_git_lists_them(ctx) if trunk else []
        holders, main = _holders(ctx)
        skip = set(holders) | {main}
    except Exception:  # noqa: BLE001 - a naming line must never be what fails a session start
        return []
    out: list[tuple[str, str, str]] = []
    for listed in trees:
        said = _what_git_says(ctx, listed, trunk, skip)
        if said is not None:
            out.append((str(listed[0]), listed[1], said))
        elif held is not None and _held_only_by_a_chat(ctx, listed, trunk, (holders, main)):
            held.append((str(listed[0]), ", ".join(sorted(holders[hostos.resolve(listed[0])]))))
    return out


def _holders(ctx: GitContext) -> tuple[dict[Path, set[str]], Path]:
    """The trees a live chat's record holds, each with those chats, less the records a finished
    agent or a passing visit left (`_left_by_finished_agents`, `_left_after_a_visit`); and the main
    checkout. Every path resolved."""
    from . import sessions

    live = sessions.live_sessions(ctx)
    spent = _left_by_finished_agents(ctx, live) | _left_after_a_visit(ctx, live)
    holders: dict[Path, set[str]] = {}
    for rec in live:
        if rec.session_id not in spent:
            holders.setdefault(hostos.resolve(Path(rec.worktree)), set()).add(sessions.label(rec))
    return holders, hostos.resolve(main_checkout(ctx))


def _held_only_by_a_chat(ctx: GitContext, listed: tuple, trunk: str,
                         holders: tuple[dict, Path]) -> bool:
    """Is a tree `needs_a_decision` left out kept only by a live chat's record in it?"""
    chats, main = holders
    try:
        where = hostos.resolve(listed[0])
    except OSError:
        return False
    return where in chats and where != main and _what_git_says(ctx, listed, trunk, {main}) is not None


def removable_line(ctx: GitContext) -> str:
    """Trees standing over a branch that is already in, that this plugin may not remove.

    It removes its OWN the moment the work in them lands (`worktree.release_mine`), and the run a
    session start sets off at most once an hour (`put_away_merged`) takes those under
    `.claude/worktrees/` quiet for two hours; one made elsewhere is another tool's, so it is named.
    Fifteen of the thirty-eight trees on the reporting repository were in exactly this state, with a
    project rule that said to remove them and nothing that did (#220).

    Empty once the trees are the plugin's own, which is the steady state it is now driving
    towards, and empty in any clone with one checkout.

    Worked out when `claude-bp status` reads it (`board.housekeeping`), never at a session
    start: about twelve git commands a tree, 640 a start in a clone of 51 (decision 0182).
    """
    left = needs_a_decision(ctx)
    if not left:
        return ""
    main = main_checkout(ctx)
    merged = [(path, branch) for path, branch, held in left if branch and not held]
    shown = ", ".join(f"{Path(path).name} ({branch})" for path, branch in merged[:3])
    more = f" (+{len(merged) - 3} more)" if len(merged) > 3 else ""
    # `-D` and not `-d`: `-d` asks this checkout's HEAD, which lags the trunk for as long as
    # nobody pulls, and refused the very branches this line had just called merged.
    said = (
        f"\nTREES NOBODY IS IN: {len(merged)} whose branch is already in the trunk — "
        f"{shown}{more}; nothing in them is unmerged, so `claude-bp sweep` removes them "
        f"and loses nothing, or one by one `git -C {main} worktree remove <path>`. "
        + ("Those under `.claude/worktrees/` this plugin puts away on its own within the hour, once "
           "nothing runs in them; the others wait for the sweep." if hostos.has_proc() else
           "Here no process in a tree can be seen, so none goes on its own: they wait for the sweep.")
    ) if merged else "\nTREES NOBODY IS IN:"
    return said + _on_no_branch(left) + _held_by_git(main, left)


def _on_no_branch(left: list) -> str:
    """The trees on that line on a DETACHED HEAD, and how to keep what is in one.

    A detached HEAD is worse than a stale tree and reads the same from outside: the commits in
    it are on no branch, so removing the directory is what loses them. One holding ignored files
    only it has is named here too, never beside the salvage, which takes no detached tree (#524).
    """
    adrift = [path for path, branch, held in left if not branch and held in ("", IGNORED)]
    if not adrift:
        return ""
    files = sum(1 for _path, branch, held in left if not branch and held == IGNORED)
    return (
        f" {len(adrift)} on a DETACHED HEAD ({', '.join(Path(p).name for p in adrift[:3])})"
        " — whatever was committed there is on no branch and goes with the directory"
        + (f", and {files} of them hold gitignored files no other tree has, which no sweep "
           "moves off a detached HEAD" if files else "")
        + ". `git -C <path> log --oneline -3` says what is in one; `git -C <path> switch -c "
        "<name>` keeps it."
    )


def _held_by_git(main: Path, left: list) -> str:
    """The trees on that line that `git worktree remove` refuses as it stands, and what runs.

    The ordinary command named for them was a dead end (decision 0020): a directory deleted
    by hand read as a DETACHED HEAD and its `git -C <path> …` died on `cannot change to`,
    and a tree holding a submodule answered `worktree remove` with exit 128.
    """
    gone = [Path(path).name for path, _branch, held in left if held == GONE]
    tied = [Path(path).name for path, _branch, held in left if held == SUBMODULES]
    # A detached one is `_on_no_branch`'s: the salvage takes only a tree on a branch (#524).
    kept = [Path(path).name for path, branch, held in left if held == IGNORED and branch]
    said = ""
    if kept:
        # The one case where git says nothing at all: the removal succeeds, and takes them.
        said += (f" {len(kept)} holding gitignored files no other tree has ({', '.join(kept[:3])})"
                 " — `worktree remove` deletes those without a word, so `git -C <path> "
                 "ls-files --others --ignored --exclude-standard --directory` first, and copy "
                 "out what is wanted, or, the founder agreeing, `claude-bp sweep --salvage "
                 "<dir>` moves them to `<dir>/<tree>/` and removes those trees.")
    if gone:
        said += (f" {len(gone)} whose directory is already gone ({', '.join(gone[:3])}) — "
                 f"`git -C {main} worktree prune` forgets them, and their branches stay.")
    if tied:
        said += (f" {len(tied)} holding a submodule ({', '.join(tied[:3])}), which `worktree "
                 "remove` refuses without `--force` — and `--force` also takes anything "
                 "uncommitted, so `git -C <path> status --porcelain` first.")
    return said


def _left_after_a_visit(ctx: GitContext, live: list) -> set[str]:
    """The ids of `live` records a chat's shell left in a tree it only stood in: it wrote
    nothing there, has written in another tree since, and a turn of it ended after that.

    Such a record names the chat's CLI and read live for as long as the chat ran: one `cd` into
    a tree cut from the trunk, and the sweep neither removed it nor said why (#516). A tree this
    plugin made for the chat, or on the branch of a card it holds, stays its own (card 0179).
    """
    from . import sessions

    out: set[str] = set()
    for rec in live:
        if rec.last_touched or not sessions.settled_since(ctx, rec):
            continue
        owners = sessions.identities(ctx, rec.session_id)
        if any(other.session_id in owners and other.worktree != rec.worktree
               and other.heartbeat_at > rec.heartbeat_at for other in live) \
                and not _the_chats_own(ctx, rec, owners):
            out.add(rec.session_id)
    return out


def _the_chats_own(ctx: GitContext, rec, owners: set[str]) -> bool:
    """Is `rec`'s tree one this plugin made for the chat, or on a card's branch it holds?"""
    from . import plan

    tree = hostos.resolve(Path(rec.worktree))
    if any(body.get("session_id") in owners and body.get("path")
           and hostos.resolve(Path(str(body["path"]))) == tree for body in _provisioned(ctx)):
        return True
    branch = _branch_in(tree)
    return bool(branch) and any(card.branch == branch for card in plan.held_by(ctx, rec.session_id))


def _left_by_finished_agents(ctx: GitContext, live: list) -> set[str]:
    """The ids of `live` records that are only what a finished agent left in the tree
    `worktree-create` made for it, which keep that tree from nobody.

    Such a record names the chat's CLI, so it reads live all the while the chat runs. Decision
    0077 removes the tree at the chat's Stop, before the agent's work has landed; afterwards
    the record held it for good: 37 of 41 delivered trees on one clone, none swept (card 0179).
    A process still in the tree keeps it all the same (`_why_it_stays`).
    """
    from . import hookio, sessions

    made: dict[str, set[Path]] = {}
    for body in _provisioned(ctx):
        if body.get("path") and body.get("harness_id") and not body.get("session_id"):
            made.setdefault(str(body["harness_id"]), set()).add(
                hostos.resolve(Path(str(body["path"]))))
    return {rec.session_id for rec in live
            if hostos.resolve(Path(rec.worktree))
            in made.get(hookio.harness_of(rec.session_id, rec.worktree), set())
            and sessions.settled_since(ctx, rec)}


def _what_git_says(ctx: GitContext, listed: tuple, trunk: str, skip: set,
                   top: bool = True) -> str | None:
    """`needs_a_decision`'s third field for one listed tree, or None when it is not named.
    `top` false: the tree's quiet is read off its HEAD and reflog alone (`_left_alone`)."""
    from .gitctx import is_ancestor

    tree, branch, state = listed
    try:
        if state == _LOCKED or hostos.resolve(tree) in skip:
            return None
    except OSError:
        return None
    if state == _PRUNABLE:
        return GONE
    # Somebody's, whatever the branch says: touched lately, or holding work git would refuse
    # to remove. Neither is a tree "nobody is in", and the line says removing it loses nothing.
    if not _left_alone(tree, top):
        return None
    if branch and not is_ancestor(ctx, own_tip(tree, branch), trunk) and not _delivered(tree, trunk):
        return None
    if not _nothing_but_ledger_copies(ctx, tree):
        return None
    return _what_removal_takes(ctx, tree)


def _delivered(tree: Path, trunk: str) -> bool:
    """Whether everything the tree's branch carries is in the trunk already, by patch or by
    content, as decision 0041 asks of a branch owed a pull request.

    Ancestry alone never said so in a repository that squash-merges: 24 trees of a founder's
    clone, 22 GB, stood over branches whose pull requests had merged, and the board named none.
    """
    from . import delivery
    from .gitctx import GitError, resolve

    try:
        here = resolve(tree)
    except (GitError, OSError):
        return False
    return not delivery.carries_its_own(here, trunk.split("/", 1)[-1])


def sweep_named(ctx: GitContext, salvage: Path | None = None, salvaged: list | None = None,
                deleted: list | None = None, notes: list[str] | None = None,
                ) -> tuple[list[str], list[str], list[tuple[str, str]]]:
    """Remove the trees `needs_a_decision` names as losing nothing, as the plugin removes its
    own: `git worktree remove` without `--force`, and a branch only on proof its work is in
    the trunk. Returns (trees removed, branches kept for work only they carry, trees left
    with why).

    Run when somebody asks for it. The run a session start sets off (`put_away_merged`, decision
    0191) takes the trees under `.claude/worktrees/` on its own, under rules of its own: no process
    in them, no secret salvaged, none over the cap. Every other tree is another tool's, and decision
    0019 leaves that call to whoever runs this. A tree the board named and this
    leaves is said with its reason: "nothing to remove" over six named trees told the founder
    nothing of the ignored files that kept every one of them (#285).

    `salvage` is the directory the founder named with `claude-bp sweep --salvage` (card 0187):
    a merged tree kept only for ignored files nothing else holds has them moved to
    `<salvage>/<tree name>/` first and goes too, each recorded in `salvaged` as (tree, where
    they went, what moved). 25 trees kept at every sweep for a test run's `data/board.json`
    had no way out but `--force` by hand, one at a time (#511).

    `deleted` collects (branch, sha) for every branch that went, the trees' own and the merged
    ones beside them: `tmp/mm-queue` went with another tree and nothing said so (#515). A tree
    kept only by a live chat's record is left with that chat named (#516). `notes` collects what
    else went with the trees, and the database one left on the server (#513).
    """
    removed: list[str] = []
    kept: list[str] = []
    left: list[tuple[str, str]] = []
    held: list[tuple[str, str]] = []
    for path, branch, said in needs_a_decision(ctx, held):
        why = _why_it_stays(ctx, Path(path), branch, said)
        # Only a merged tree: a detached HEAD's commits go with the directory, files moved or not.
        if salvage is not None and branch and why.startswith(HOLDS_IGNORED):
            why = _salvage(ctx, (Path(path), branch), why, salvage, salvaged)
        if why:
            left.append((path, why))
        elif _release(ctx, (path, branch), Path(), notes=notes, kept=kept, deleted=deleted):
            removed.append(path)
        else:
            left.append((path, f"git refused to remove it; `git -C {path} status` says why"))
    left.extend((path, f"the live chat {chats} has a session record there: it stands there, "
                       "worked there, or has not ended a turn elsewhere since; it is that "
                       "chat's to remove, or the sweep's once the chat has ended")
                for path, chats in held)
    return removed, kept, left


def _stays_put(ctx: GitContext, main: Path, tree: Path, notes: list[str] | None) -> bool:
    """Is `tree` one `_release` leaves where it is before asking git: the main checkout, a
    tree a session's process still runs in, or one still holding a card only it has once every
    such card that can be has been carried to the main checkout?"""
    return tree == hostos.resolve(main) or _a_session_still_works_in(tree, notes) \
        or not _its_cards_carried(ctx, tree, notes)


def _its_cards_carried(ctx: GitContext, tree: Path, notes: list[str] | None) -> bool:
    """Carry the cards only `tree` holds to the main checkout, said in `notes`; whether none is
    left there. Its ledger folder is ignored, and git takes it without a word: a card only this
    tree held went with it (decision 0106). One that cannot be carried keeps the tree."""
    from . import plan

    moved, left = plan.carry_home(ctx, tree)
    said = (f"kept: it holds {len(left)} card(s) the main checkout has no copy of and could not "
            f"take ({', '.join(card.name for card in left[:3])})" if left else
            f"{moved} card(s) only it held, moved to the main checkout" if moved else "")
    if said and notes is not None:
        notes.append(said)
    return not left


def _a_session_still_works_in(tree: Path, notes: list[str] | None) -> bool:
    """Does a process a Claude Code session started still run in `tree`? Said in `notes` when
    it does: that keeps the tree, as that process is the session's to end (#310)."""
    working = sessions_work_in(tree)
    if working and notes is not None:
        notes.append(f"kept: {_named_processes(working)} a Claude Code session started still "
                     "run(s) in it")
    return bool(working)


def still_working(tree: Path, working: dict[int, tuple[str, str]], harness: str) -> str:
    """Why `tree` is not removed while processes a session started run in it, and what ends
    this chat's: `harness` is the id of the chat asking."""
    mine = sorted(pid for pid, (_name, session) in working.items() if session == harness)
    said = (f"claude-bestpractice: {tree} is not removed: {_named_processes(working)} still "
            "run(s) in it, started by a Claude Code session"
            + (", this chat" if len(mine) == len(working) else "") + ". This plugin ends no "
            "process a session started, and the removal goes through once they have ended.")
    if mine:
        said += ("\n  Ending this chat's now, if they are done with:\n"
                 f"  kill {' '.join(str(pid) for pid in mine)}")
    return said


def _named_processes(working: dict[int, tuple[str, str]]) -> str:
    """`ssh` (pid 4242), `bash` (pid 4240): what runs, as a person reads it."""
    named = ", ".join(f"`{name}` (pid {pid})" for pid, (name, _session) in sorted(working.items())[:6])
    return named + (f" (+{len(working) - 6} more)" if len(working) > 6 else "")


# How the sweep begins its reason for a tree kept for ignored files only it holds: what
# `--salvage` can move out, and what `claude-bp sweep` offers that step for.
HOLDS_IGNORED = "holds ignored files no other tree has"


def _salvage(ctx: GitContext, tree: tuple[Path, str], why: str, into: Path,
             salvaged: list | None, suffix: str = "", vet=None) -> str:
    """Move the ignored files only `tree` holds into `into/<its name><suffix>/`, the place the
    founder named; "" once the removal takes nothing else, or why it stays.

    Moved only when every entry the removal would lose is such a file, and over nothing: a
    tracked edit git was told not to show, or a card only it holds, is not the salvage's to
    move, and an entry already at the target keeps the tree with all of its files. A rename
    on one filesystem, a copy then a delete across two (`shutil.move`). `vet`, where given, is
    asked about the tree and its files before anything moves, and a reason it gives keeps the
    tree with all of them (`put_away_merged`: the cap and the secrets)."""
    path, branch = tree
    plain = _ignored_lost(ctx, path)
    if not plain or lost_with(ctx, path) != plain:
        return why
    refused = vet(path, plain) if vet else ""
    if refused:
        return f"{why}; not moved, as {refused}"
    target = into / f"{path.name}{suffix}"
    taken = [rel for rel in plain if os.path.lexists(target / rel.rstrip("/"))]
    if taken:
        return (f"{why}; not moved, as {target / taken[0].rstrip('/')} is there already and the "
                "salvage writes over nothing")
    moved, failed = _move_each(path, plain, target)
    if moved and salvaged is not None:
        salvaged.append((str(path), target, moved))
    if failed:
        return f"{why}; {failed}"
    return _why_it_stays(ctx, path, branch, _what_removal_takes(ctx, path))


def _move_each(tree: Path, plain: list[str], target: Path) -> tuple[list[str], str]:
    """Move each entry `plain` names from `tree` to the same path under `target`, in order:
    (those moved, why the next one could not be, or "")."""
    moved: list[str] = []
    for rel in plain:
        name = rel.rstrip("/")
        try:
            (target / name).parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(tree / name), str(target / name))
        except (OSError, shutil.Error) as err:
            return moved, f"moving {rel} to {target} failed ({err}), and the tree stays"
        moved.append(rel)
    return moved, ""


# Card 0219 (#534): a merged tree in the worktree home kept only for ignored files no other tree
# has is put away on its own, by a process a session start sets off and does not wait for.
# The most the salvage takes from one tree unasked, by apparent size, inclusive: hundreds of MB
# of unique ignored data is likelier a dataset than logs, and across filesystems a move is a copy.
SALVAGE_CAP_BYTES = 200 * 1024 * 1024
# A clone sets off at most one run in this many seconds, claimed under a lock.
PUT_AWAY_EVERY_SECONDS = 3600.0
# Set, a session start sets nothing off: the suite sets it (tests/helpers.py) so no fixture of
# another test has its trees put away under it.
PUT_AWAY_OFF_ENV = "CLAUDE_BESTPRACTICE_NO_PUT_AWAY"
# An entry `<tree>-<YYYYMMDD-HHMM>` goes this long after the minute in its name.
SALVAGE_KEPT_SECONDS = 30 * 86_400.0
SALVAGE_DIR = "salvage"
# The run's stamp and lock, in Tier B beside the salvage, never in it: status counts its entries.
_PUT_AWAY_STATE = "put-away.json"
_STAMP_FORMAT = "%Y%m%d-%H%M"
_STAMPED_ENTRY = re.compile(r"^.+-(?P<stamp>\d{8}-\d{4})$")


def put_away_soon(ctx: GitContext, now: float | None = None) -> bool:
    """Set `put_away_merged` off in a process nobody waits on, when a run is due; whether one was.

    No tree is read here (decision 0182: about twelve git commands a tree, 75% of a start in a
    clone of 50): a start pays one lock and one small read, and a start that claims the run one
    process launch more."""
    # Where no process can be read (no /proc: Windows, macOS) a tree someone works in looks
    # empty, so nothing is put away unasked there; `claude-bp sweep` still is.
    if os.environ.get(PUT_AWAY_OFF_ENV) or not hostos.has_proc() or not _put_away_due(ctx, now):
        return False
    library = Path(__file__).resolve().parent.parent
    code = ("import sys; sys.path.insert(0, sys.argv[1]); "
            "from claude_bestpractice import gitctx, worktree; "
            "worktree.put_away_merged(gitctx.resolve(sys.argv[2]))")
    with contextlib.suppress(OSError):
        subprocess.Popen(
            [sys.executable, "-c", code, str(library), str(ctx.worktree_root)],
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
    return True


def _put_away_due(ctx: GitContext, now: float | None) -> bool:
    """Whether a run may start now, claimed when it may: the run's start is stamped under the
    lock, so two sessions starting together set off one."""
    path = store.tier_b(ctx, _PUT_AWAY_STATE)
    moment = time.time() if now is None else now
    with store.file_lock(path.with_suffix(".lock")):
        state = store.read_json(path, default={})
        try:
            last = float(state.get("started_at") or 0) if isinstance(state, dict) else 0.0
        except (TypeError, ValueError):
            last = 0.0
        if 0 <= moment - last < PUT_AWAY_EVERY_SECONDS:
            return False
        store.write_json(path, {"started_at": moment})
    return True


def put_away_merged(ctx: GitContext, now: float | None = None) -> list[tuple[str, Path | None, list[str]]]:
    """What a run `put_away_soon` set off does: (tree, its salvage entry or None, what moved)
    for each tree that went.

    First the salvage entries past `SALVAGE_KEPT_SECONDS` go. Then, unless the config's
    `remove_finished_trees` is false, each tree `needs_a_decision` names under the worktree home
    on a branch whose work is in the trunk goes as `claude-bp sweep` removes it: one that loses
    nothing on removal as it is, and one the sweep keeps only for ignored files no other tree has
    once `_salvage` has moved them to `<salvage>/<tree>-<YYYYMMDD-HHMM>/` under
    `_fit_for_the_salvage`'s cap and secret rules. A tree made by hand elsewhere is the founder's
    (decision 0019), and a detached HEAD's commits go with its directory: both stay.
    """
    from . import config

    moment = time.time() if now is None else now
    _expire_salvage(ctx, moment)
    if not config.load(ctx).remove_finished_trees:
        return []
    home = home_of(ctx)
    into = store.tier_b(ctx, SALVAGE_DIR)
    stamp = time.strftime(_STAMP_FORMAT, time.localtime(moment))
    named = [(path, branch, said) for path, branch, said in needs_a_decision(ctx)
             if branch and said in (IGNORED, "") and _within(Path(path), home)]
    went = [_put_away(ctx, listed, into, stamp) for listed in named]
    return [one for one in went if one is not None]


def _put_away(ctx: GitContext, listed: tuple[str, str, str], into: Path,
              stamp: str) -> tuple[str, Path | None, list[str]] | None:
    """One tree `put_away_merged` takes, removed as the sweep removes it once its own ignored
    files are in `into/<tree>-<stamp>/`: (tree, the entry or None, what moved), or None where
    it stays."""
    path, branch, said = listed
    tree = Path(path)
    # The list is the run's start, and a tree may have been taken since: each is read again,
    # before its files move and once more right before the removal (independent review, 2.31.0).
    why = _why_it_stays(ctx, tree, branch, said) if _still_to_put_away(ctx, tree, branch, said) \
        else "changed since the run listed it"
    salvaged: list = []
    if said == IGNORED and why.startswith(HOLDS_IGNORED):
        why = _salvage(ctx, (tree, branch), why, into, salvaged, suffix=f"-{stamp}",
                       vet=_fit_for_the_salvage)
    if why or not _still_to_put_away(ctx, tree, branch, "", moved=bool(salvaged)) \
            or not _release(ctx, (path, branch), Path(), notes=[], kept=[], deleted=[], stop=False):
        return None
    return (path, salvaged[0][1], salvaged[0][2]) if salvaged else (path, None, [])


def _still_to_put_away(ctx: GitContext, tree: Path, branch: str, said: str, moved: bool = False) -> bool:
    """Is `tree` still one `put_away_merged` takes, read again now: listed by git on `branch`, not
    locked, no live chat's record in it, no process of anyone's running in it, and named by
    `needs_a_decision`'s rules as `said` (quiet two hours, its branch in the trunk, nothing git would
    refuse, and what its removal takes). `moved`: its own ignored files have just gone to the
    salvage, which touched its top, so its quiet is read off its HEAD and reflog alone; anything
    written there since is in what the removal takes, or is what git refuses."""
    try:
        where = hostos.resolve(tree)
        listed = next((one for one in _trees_as_git_lists_them(ctx)
                       if hostos.resolve(one[0]) == where), None)
        if listed is None or listed[1] != branch or _running_in(where, everyone=True):
            return False
        trunk = the_trunk(ctx).remote
        holders, main = _holders(ctx)
        return bool(trunk) and _what_git_says(ctx, listed, trunk, set(holders) | {main},
                                              top=not moved) == said
    except Exception:  # noqa: BLE001 - a tree that cannot be read again is left where it is
        return False


# What a secret is kept in by name, read in any case (independent review, 2.31.0): `.env`-shaped
# names alone let `.envrc`, `credentials.json`, `id_rsa` and `secrets.yaml` into the salvage.
_SECRET_FILES = frozenset({".envrc", ".dev.vars", ".netrc", ".npmrc", ".pypirc"})
_SECRET_KEY_FILES = ("id_rsa", "id_ed25519", "id_ecdsa", "id_dsa")
# `.p8`: an App Store Connect key (`AuthKey_<id>.p8`).
_SECRET_SUFFIXES = (".pem", ".key", ".p8", ".p12", ".pfx", ".jks", ".keystore", ".kdbx")
_SECRET_WORDS = ("secret", "credential", "token", "password", "passwd", "apikey", "api_key", "private")
# A cloud service account's key is a JSON file named for it (`gcp-service-account.json`); the words
# alone are a module's or a doc's name too (`service_account.py`, `service-accounts.md`).
_SERVICE_ACCOUNT_WORDS = ("service-account", "service_account", "serviceaccount")
# The dot-folders tools keep keys in, whatever their files are called.
_SECRET_DIRS = frozenset({".ssh", ".aws", ".gnupg"})


def _secret_named(name: str) -> bool:
    """Is a file or directory called `name` where a secret is kept, by its name alone: `.env`,
    `.env.<anything>`, `<anything>.env`, a dotfile of keys (`.envrc`, `.netrc`, `.npmrc`…), an SSH
    key, a certificate or key store (`.p8` included), or a name holding `secret`, `token`,
    `password`, `service-account` and the like."""
    return _secret_by_form(name) or any(word in name.lower() for word in _SECRET_WORDS)


def _secret_by_form(name: str) -> bool:
    """`_secret_named` without the words anywhere in a name: an exact name, a key file, a key
    suffix, a service account's JSON key, or a dot-folder of keys (`.ssh`, or one with a word in
    it, `.secrets`). What a FOLDER is asked: `app/(private)/` and `src/tokens/` hold code."""
    low = name.lower()
    return (low == ENV_FILE or low.startswith(f"{ENV_FILE}.") or low.endswith(ENV_FILE)
            or low in _SECRET_FILES or low.startswith(_SECRET_KEY_FILES)
            or low.endswith(_SECRET_SUFFIXES) or _a_key_folder_or_account(low))


def _a_key_folder_or_account(low: str) -> bool:
    """A lower-cased name of a dot-folder of keys or of a service account's JSON key."""
    if low.startswith("."):
        return low in _SECRET_DIRS or any(word in low for word in _SECRET_WORDS)
    return low.endswith(".json") and any(word in low for word in _SERVICE_ACCOUNT_WORDS)


def _fit_for_the_salvage(tree: Path, plain: list[str]) -> str:
    """Why the files `plain` names in `tree` stay where they are rather than go to the salvage
    unasked, or "": a file or directory named as a secret is kept (`_secret_named`) at any depth, a total over
    `SALVAGE_CAP_BYTES`, or a file the credential scan flags or that cannot be read. A secret
    the plugin moved would sit where no working tree's rules reach, unasked; such a tree waits for
    `claude-bp sweep --salvage <dir>`, where the founder picks the place."""
    found = [rel for top in plain for rel in _everything_in(tree, top.rstrip("/"))]
    named = next((rel for rel in found if _secret_named(Path(rel).name)), "")
    if named:
        return f"{named} is named as a secret is kept, and no secret goes to the salvage unasked"
    files = [rel for rel in found if hostos.is_symlink(tree / rel) or not hostos.is_dir(tree / rel)]
    return _over_the_cap(tree, files) or _a_secret_in(
        tree, [rel for rel in files if not hostos.is_symlink(tree / rel)])


def _over_the_cap(tree: Path, files: list[str]) -> str:
    """Why `files` in `tree` are too big to move unasked: over `SALVAGE_CAP_BYTES` by apparent
    size, which a move across filesystems copies, or of a size that cannot be read; "" if not."""
    try:
        size = sum(os.lstat(tree / rel).st_size for rel in files)
    except OSError as err:
        return f"one of them could not be read ({err})"
    if size > SALVAGE_CAP_BYTES:
        return (f"they total {_in_units(size)}, over the {_in_units(SALVAGE_CAP_BYTES)} the salvage "
                "takes unasked")
    return ""


def _everything_in(tree: Path, name: str) -> list[str]:
    """`name` and, for a directory that is no link, every directory and file below it, as paths
    relative to `tree`."""
    found = [name]
    if hostos.is_symlink(tree / name) or not hostos.is_dir(tree / name):
        return found
    for where, dirs, names in os.walk(tree / name):
        base = Path(where).relative_to(tree).as_posix()
        found += [f"{base}/{each}" for each in (*dirs, *names)]
    return found


def _a_secret_in(tree: Path, files: list[str]) -> str:
    """Why one of `files` in `tree` is kept from the salvage: it holds what `redact.find` flags,
    a mark that allows it counting for nothing in a file leaving a working tree, or it cannot be
    read; "" for none."""
    from . import redact

    for rel in files:
        try:
            text = (tree / rel).read_bytes().decode("utf-8", errors="replace")
        except OSError as err:
            return f"{rel} could not be read ({err})"
        flagged = redact.find(text, rel, honour_mark=False)
        if flagged:
            return (f"{rel} holds what the credential scan flags ({', '.join(flagged)}), and no "
                    "secret goes to the salvage unasked")
    return ""


def _expire_salvage(ctx: GitContext, now: float) -> list[Path]:
    """Delete the salvage entries whose name's minute is past `SALVAGE_KEPT_SECONDS`; those gone.
    Anything not named `<tree>-<YYYYMMDD-HHMM>` stays, and so does every folder the founder named
    for `claude-bp sweep --salvage <dir>`: only the plugin's own folder is read."""
    folder = store.tier_b(ctx, SALVAGE_DIR)
    try:
        names = sorted(os.listdir(folder))
    except OSError:
        return []
    gone: list[Path] = []
    for name in names:
        match = _STAMPED_ENTRY.match(name)
        entry = folder / name
        if not match or hostos.is_symlink(entry) or not hostos.is_dir(entry):
            continue
        try:
            made = time.mktime(time.strptime(match["stamp"], _STAMP_FORMAT))
        except (ValueError, OverflowError):
            continue
        if now - made > SALVAGE_KEPT_SECONDS:
            hostos.remove_tree(entry)
            gone.append(entry)
    return gone


def salvage_line(ctx: GitContext) -> str:
    """For `claude-bp status`: the plugin's salvage folder, how many entries it holds and their
    size; "" when it is missing or empty. Said best-effort: it is Tier B, which decision 0168
    resets whole on a clone left past its repairs, and each entry goes after 30 days."""
    folder = store.tier_b(ctx, SALVAGE_DIR)
    try:
        held = os.listdir(folder)
    except OSError:
        return ""
    if not held:
        return ""
    size = sum(_apparent_size(folder / name) for name in held)
    count = f"{len(held)} entr{'y' if len(held) == 1 else 'ies'}"
    return (f"SALVAGE: {count}, {_in_units(size)} in {folder} (best-effort: Tier B, which a clone "
            "past its repairs loses whole; each entry goes 30 days after the time in its name). "
            "The ignored files of merged trees put away on their own.")


def _apparent_size(path: Path) -> int:
    """Bytes in `path` by `lstat`, every file below it counted when it is a directory."""
    try:
        if hostos.is_symlink(path) or not hostos.is_dir(path):
            return os.lstat(path).st_size
    except OSError:
        return 0
    total = 0
    for where, _dirs, names in os.walk(path):
        for name in names:
            with contextlib.suppress(OSError):
                total += os.lstat(os.path.join(where, name)).st_size
    return total


def _in_units(size: float) -> str:
    """`812 bytes`, `3.0 MiB`: a size as a person reads it."""
    for unit in ("bytes", "KiB", "MiB"):
        if size < 1024:
            return f"{int(size)} bytes" if unit == "bytes" else f"{size:.1f} {unit}"
        size /= 1024
    return f"{size:.1f} GiB"


def tree_holding(ctx: GitContext, path: Path) -> Path | None:
    """The working tree of this clone that `path` is or lies in, or None: a salvage put there
    is something a removal could take, or the main checkout's untracked clutter."""
    for tree, _branch, _state in _trees_as_git_lists_them(ctx):
        if hostos.resolve(path) == hostos.resolve(tree) or _within(path, tree):
            return tree
    return None


def _why_it_stays(ctx: GitContext, tree: Path, branch: str, said: str) -> str:
    """Why the sweep leaves a tree the board names, by what is in it; "" for one it removes."""
    working = sessions_work_in(tree)
    if working:
        return f"{_named_processes(working)}, started by a Claude Code session, still run(s) in it"
    if said == IGNORED:
        lost = lost_with(ctx, tree) or []
        more = f" (+{len(lost) - 3} more)" if len(lost) > 3 else ""
        files = f"{', '.join(lost[:3]) or 'git would not list them'}{more}"
        if not branch:
            # Not HOLDS_IGNORED first: the salvage takes no detached tree, so none is offered (#524).
            return ("is on a detached HEAD, so what was committed there is on no branch, and it "
                    f"{HOLDS_IGNORED}, which `worktree remove` would delete: {files}; "
                    f"`git -C {tree} switch -c <name>` puts it on a branch, and the sweep then takes "
                    "it as any tree on one")
        return f"{HOLDS_IGNORED}, which `worktree remove` would delete: {files}"
    if said == SUBMODULES:
        return "holds a submodule, which `git worktree remove` refuses without --force"
    if said == GONE:
        return (f"its directory is gone already; `git -C {main_checkout(ctx)} worktree prune` "
                "forgets it")
    return "" if branch else "is on a detached HEAD, so what was committed there is on no branch"


def _what_removal_takes(ctx: GitContext, tree: Path) -> str:
    """What `git worktree remove` does to a finished tree: refuses it for a submodule, takes
    data nothing else has without a word, or takes nothing that is not already elsewhere."""
    if _holds_submodules(tree):
        return SUBMODULES
    return IGNORED if lost_with(ctx, tree) != [] else ""


def _left_alone(tree: Path, top: bool = True) -> bool:
    """Has nothing — a checkout, a commit, a new entry at its top — touched this tree for
    `_QUIET_SECONDS`? `top` false: its HEAD and reflog alone, not its top directory.

    Not the index: `git status` refreshes it, and so does this plugin's own upkeep of every
    tree at session start, so it says only that somebody looked. The reflog moves when work
    does, and a tree cut a second ago has one a second old.
    """
    import time

    meta = _gitdir_of(tree)
    newest = 0.0
    for path in ((tree,) if top else ()) + ((meta / "HEAD", meta / "logs" / "HEAD") if meta else ()):
        with contextlib.suppress(OSError):
            newest = max(newest, path.stat().st_mtime)
    return time.time() - newest > _QUIET_SECONDS


def _gitdir_of(tree: Path) -> Path | None:
    """The directory git keeps this linked tree's HEAD and index in, read from its `.git`."""
    try:
        pointer = (tree / ".git").read_text(encoding="utf-8", errors="replace").strip()
    except OSError:
        return None
    if not pointer.startswith("gitdir:"):
        return None
    found = Path(pointer.split(":", 1)[1].strip())
    return found if found.is_absolute() else hostos.resolve(tree / found)


def _nothing_but_ledger_copies(ctx: GitContext, tree: Path) -> bool:
    entries = _status_of(tree)
    return entries is not None and len(_copies_of_the_ledger(ctx, entries)) == len(entries)


_LOCKED = "locked"
_PRUNABLE = "prunable"


def _trees_as_git_lists_them(ctx: GitContext) -> list[tuple[Path, str, str]]:
    """(path, branch, state) for every working tree, from one `git worktree list --porcelain`.

    `branch` is "" on a detached HEAD, and `state` is git's own word for why a tree cannot
    be removed as it stands, `prunable` or `locked`, or "". Read off git's listing because
    asking the directory failed exactly where there is none: a tree deleted by hand read as
    a DETACHED HEAD, and the `git -C <path> …` offered for it died on `cannot change to`.
    """
    trees: list[tuple[Path, str, str]] = []
    for line in _git_lines(ctx.worktree_root, ["worktree", "list", "--porcelain"]):
        word, _, rest = line.partition(" ")
        if word == "worktree":
            trees.append((Path(rest), "", ""))
        elif trees and word == "branch":
            trees[-1] = (trees[-1][0], rest.removeprefix("refs/heads/"), trees[-1][2])
        elif trees and word in (_LOCKED, _PRUNABLE):
            trees[-1] = (trees[-1][0], trees[-1][1], word)
    return trees


def _holds_submodules(tree: Path) -> bool:
    """Would `git worktree remove` refuse this tree for a checked-out submodule?

    git's own test, as near as a file read gets: a path `.gitmodules` names that is a
    non-empty directory. A submodule declared and never initialised does not stop it.
    """
    try:
        declared = (tree / ".gitmodules").read_text(encoding="utf-8", errors="replace")
    except OSError:
        return False
    for line in declared.splitlines():
        key, _, value = line.partition("=")
        if key.strip() != "path" or not value.strip():
            continue
        with contextlib.suppress(OSError):
            if any((tree / value.strip()).iterdir()):
                return True
    return False


def on_detached_head(tree: Path) -> bool:
    """Is this tree there and on a detached HEAD, which no sweep, salvage or not, removes?"""
    return hostos.is_dir(tree) and not _branch_in(tree)


def _branch_in(tree: Path) -> str:
    """The branch a tree stands on, or "" for a detached HEAD or a tree that is gone."""
    try:
        proc = subprocess.run(
            ["git", "rev-parse", "--abbrev-ref", "HEAD"],
            cwd=str(tree), capture_output=True,
            encoding="utf-8", errors="surrogateescape", timeout=30,
        )
    except (OSError, subprocess.SubprocessError):
        return ""
    name = proc.stdout.strip() if proc.returncode == 0 else ""
    return "" if name in ("", "HEAD") else name


def _adrift(tree: Path) -> bool:
    """Whether this tree stands on a detached HEAD whose commit no branch holds, here or on a
    remote. False for a tree that is gone, which has nothing left to lose."""
    if not hostos.is_dir(tree) or _branch_in(tree):
        return False
    try:
        held = subprocess.run(
            ["git", "for-each-ref", "--contains", "HEAD", "--format=%(refname)",
             "refs/heads", "refs/remotes"],
            cwd=str(tree), capture_output=True,
            encoding="utf-8", errors="surrogateescape", timeout=30,
        )
    except (OSError, subprocess.SubprocessError):
        return False
    return held.returncode == 0 and not held.stdout.strip()


def _holds_work(tree: Path) -> bool:
    """Is there anything in this tree a `git worktree remove` would refuse to lose?"""
    from . import delivery
    from .gitctx import GitError, resolve

    try:
        return delivery.dirty(resolve(tree))
    except (GitError, OSError):
        return False


def _abandoned(ctx: GitContext, body: dict, live: set) -> tuple | None:
    """(path, branch) when this record describes a tree we made and nobody is in."""
    if not body.get("provisioned_by_plugin"):
        return None
    owner = str(body.get("session_id") or "")
    if not owner or owner in live:
        return None
    tree = str(body.get("path") or "")
    if not tree or hostos.resolve(Path(tree)) == hostos.resolve(ctx.worktree_root):
        return None
    # The record names the session that made the tree, and `/clear` gives the conversation
    # standing in it a new id: asked only about its maker, the first sibling to start
    # removed the tree a conversation was working in.
    from . import gitpolicy

    if gitpolicy.stood_in(ctx, hostos.resolve(Path(tree))):
        return None
    return tree, str(body.get("branch") or "")


def drop_database(url: str, database: str) -> str:
    """Give back the database this plugin made for a tree it is removing. Its name, or "".

    The tree goes and the database it pointed at stays, sixteen megabytes at a time, one
    per finished task — the second half of the pile #224 reports, and invisible where the
    first half is not: nothing lists it, `git worktree list` does not know about it, and
    the session that made it is gone.

    Two conditions here and one at every caller, all three about never dropping a database
    this plugin did not create: the URL has to be Postgres, the database it names has to be
    the name this plugin derived for that tree (`derive_db_name`, written into the record at
    provisioning) — and the callers ask `_points_at` first, so a database another working
    tree also names is never touched. That last one is what keeps `isolate_databases: false`
    safe, where every tree shares the main checkout's database and none of them owns it.

    `drop database` with no FORCE, which is the same argument the rest of this file makes:
    the server refuses while anything is connected, so a dev server still holding it keeps
    it. Nothing here overrides that.
    """
    return _drop(url, database)[0]


def _drop(url: str, database: str) -> tuple[str, str]:
    """(the name dropped, "") or ("", the line naming the database that stays and why); ("", "")
    when it is not this plugin's to drop or the server never had it.

    The drop is `psql`'s, and a project whose `worktree_setup` makes each tree's database
    through its own driver has none: the tree, its branch and its record went, the database
    stayed, and nothing said so — dozens on one dev server (#513).
    """
    if not database or not is_postgres(url):
        return "", ""
    head, name, query = split_dsn(url)
    if not name or name != database:
        return "", ""
    remedy = f"`drop database {_identifier(name)}`"
    if not has_client():
        return "", (f"the database {name} stays on the server: there is no `psql` on this "
                    f"machine to drop it with; {remedy} through the driver `worktree_setup` "
                    "made it with, or install `postgresql-client`")
    reached, _out = _psql(f"{head}/{_MAINTENANCE}{query}", f"drop database {_identifier(name)}")
    if reached:
        return name, ""
    present = database_present(url)
    if present is False:
        return "", ""
    why = ("could not reach the server that holds it" if present is None else
           "the server refused the drop, so something is still connected to it")
    return "", f"the database {name} stays on the server: {why}; {remedy} once it can go"


# The tail `derive_db_name` gives a tree's database, after the name of the tree the session that
# made it stood in: an agent's tree as Claude Code names it (`agent-a` and 16 hex), and a
# session's or a cut name's 8 hex (`session_slug`, `DB_NAME_MAX`). A tail of 8 digits is left
# out, which is how a dated backup (`app_backup_20241201`) is named too.
_DERIVED_TAIL = r"(?:agent_a[0-9a-f]{16}|[a-z0-9_]*_[0-9a-f]{8})"
_DATED_TAIL = r"_[0-9]{8}$"


def _sanitized(name: str) -> str:
    return re.sub(r"[^a-z0-9_]", "_", name.lower())


def _derived_pattern(ctx: GitContext) -> tuple[str, set[str]]:
    """(the anchored pattern of a database name this plugin derives in this clone, the names a
    tree here still names). The heads are the names of the trees a session could have made one
    from: the main checkout, every tree here, and what each record this plugin keeps was made
    under; a tree's database is `<the maker's tree>_<slug>` (`record`)."""
    from . import gitpolicy

    try:
        trees = gitpolicy.working_trees(ctx)
    except (OSError, GitError):
        trees = [main_checkout(ctx)]
    heads, used = _what_the_records_name(ctx)
    heads |= {_sanitized(tree.name) for tree in [main_checkout(ctx), *trees]}
    used |= {split_dsn(url)[1] for tree in trees for url in databases_of(tree)}
    heads = {head for head in heads if head.strip("_")}
    return f"^(?:{'|'.join(sorted(heads))})_{_DERIVED_TAIL}$", used


def _what_the_records_name(ctx: GitContext) -> tuple[set[str], set[str]]:
    """(the tree each record's database was made under, the databases of records whose tree
    still stands)."""
    heads: set[str] = set()
    used: set[str] = set()
    for body in _provisioned(ctx):
        name = str(body.get("database") or "")
        where = Path(str(body.get("path") or ""))
        slug = _sanitized(where.name)
        if name and slug and name.endswith(f"_{slug}"):
            heads.add(name[:-len(slug) - 1])
        if name and hostos.is_dir(where):
            used.add(name)
    return heads, used


class Orphans(NamedTuple):
    """What `orphaned_databases` read off the server, split by whether this clone recorded it."""

    ours: list[str]          # recorded by this clone, and no tree here names it: its drop is given
    unrecorded: list[str]    # named like this clone's, and no record here: maybe another clone's
    why: str                 # why the server could not be asked, or ""
    query: str               # what lists the candidates, for a driver where there is no `psql`
    recorded: list[str]      # what this clone recorded and no tree here names: `ours` is of these


# The Postgres drivers a Python project reaches its server through, by the package each installs
# (#521), and what lists the server's databases through whichever the interpreter has. The DSN and
# the statement go in its environment, never on a command line or in what is printed.
_DRIVERS = ("psycopg", "psycopg2")
_THROUGH_THE_DRIVER = (
    "import os\n"
    "try:\n    import psycopg as driver\nexcept ImportError:\n    import psycopg2 as driver\n"
    "with driver.connect(os.environ['CLAUDE_BP_DSN'], connect_timeout=5) as connection:\n"
    "    cursor = connection.cursor()\n"
    "    cursor.execute(os.environ['CLAUDE_BP_SQL'])\n"
    "    print('\\n'.join(str(row[0]) for row in cursor.fetchall()))\n")


def python_with_a_driver(ctx: GitContext) -> str:
    """The interpreter of the active virtualenv or the main checkout's that has `psycopg` or
    `psycopg2` installed, read off its site-packages; "" for none. Never run from here: the
    command that lists through it is given, and the session runs it (`--python`). A snippet the
    plugin chose on its own to run in somebody else's virtualenv was rejected in v1.50.0."""
    main = main_checkout(ctx)
    active = os.environ.get("VIRTUAL_ENV", "")
    venvs = [Path(active)] if active else []
    for venv in [*venvs, main / ".venv", main / "venv"]:
        for python, packages in ((venv / "bin" / "python", "lib/python*/site-packages"),
                                 (venv / "Scripts" / "python.exe", "Lib/site-packages")):
            with contextlib.suppress(OSError):
                if hostos.is_file(python) and any(
                        hostos.is_dir(where / driver)
                        for where in venv.glob(packages) for driver in _DRIVERS):
                    return str(python)
    return ""


def _through(python: str, dsn: str, sql: str) -> tuple[bool, str]:
    """Run one statement through `python`'s driver. (answered, what it printed or the last line
    of what it said instead)."""
    try:
        done = subprocess.run(
            [python, "-c", _THROUGH_THE_DRIVER], capture_output=True,
            env={**os.environ, "CLAUDE_BP_DSN": dsn, "CLAUDE_BP_SQL": sql},
            encoding="utf-8", errors="surrogateescape", timeout=_PSQL_TIMEOUT * 3,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        return False, str(exc)
    if done.returncode == 0:
        return True, done.stdout.strip()
    return False, (done.stderr.strip().splitlines() or [f"exit {done.returncode}"])[-1]


def orphaned_databases(ctx: GitContext, python: str = "") -> Orphans:
    """The databases on the server that no tree here names, split into those this clone has a
    record of (`recorded_databases`) and those only named like its trees' (`_derived_pattern`).

    A tree removed before its removal said what stayed (#513) left its database and lost its
    record: dozens on one dev server. Listed, never dropped: only the name this plugin derived
    is ever its to drop (decision 0022). And only a recorded name is called this clone's: the
    pattern is made of directory names, so a second clone in a directory of the same name on
    the same server derives exactly these names for its own live trees. Asked of the server the
    main checkout's database is on, once, within `_PSQL_TIMEOUT`: through `psql`, or through the
    driver of the interpreter `python` names, which is how a machine with none lists (#521).
    """
    _key, shared = _shared_database(main_checkout(ctx))
    if not is_postgres(shared):
        return Orphans([], [], (f"no Postgres URL in {', '.join(DOTENV)} or "
                                f"{', '.join(ENV_EXAMPLE)} of the main checkout, so there is no "
                                "server to ask"), "", [])
    pattern, used = _derived_pattern(ctx)
    used.add(split_dsn(shared)[1])
    recorded = recorded_databases(ctx) - used
    kept = ", ".join(_literal(name) for name in sorted(used))
    # A recorded name is this clone's whatever its shape, and the query returns it as `_by_record`
    # takes it: a tree named with no session hash was called this clone's and no query listed it.
    mine = ", ".join(_literal(name) for name in sorted(recorded))
    either = f"datname in ({mine}) or " if mine else ""
    query = (f"select datname from pg_database where ({either}"
             f"datname ~ {_literal(pattern)} and datname !~ {_literal(_DATED_TAIL)}) "
             f"and datname not in ({kept}) order by 1")
    if not python and not has_client():
        return Orphans([], [], "there is no `psql` on this machine to ask the server with", query,
                       sorted(recorded))
    head, _name, extra = split_dsn(shared)
    listing = (f"{head}/{_MAINTENANCE}{extra}",
               "select datname from pg_database where not datistemplate order by 1")
    reached, out = _through(python, *listing) if python else _psql(*listing)
    if not reached:
        why = (f"{python} could not list them: {out}" if python else
               "could not reach the server the main checkout's database is on")
        return Orphans([], [], why, query, sorted(recorded))
    ours, unrecorded = _by_record(out.splitlines(), pattern, used, recorded)
    return Orphans(ours, unrecorded, "", query, sorted(recorded))


def _by_record(listed: list[str], pattern: str, used: set[str],
               recorded: set[str]) -> tuple[list[str], list[str]]:
    """(the names this clone recorded, those only named like its trees'), no tree's here."""
    listed = [name for name in listed if name and name not in used]
    return ([name for name in listed if name in recorded],
            [name for name in listed if name not in recorded
             and re.match(pattern, name) and not re.search(_DATED_TAIL, name)])


def drop_statement(name: str) -> str:
    """The statement that drops `name`, with no FORCE: a server still connected to it keeps it."""
    return f"drop database {_identifier(name)}"


def orphans_line(ctx: GitContext) -> str:
    """One line naming the databases this clone recorded that `orphaned_databases` finds, for
    `claude-bp status`. "" for none, and wherever the server cannot be asked. Those only named
    like this clone's are not counted: they may be another clone's live trees'."""
    names = orphaned_databases(ctx).ours
    if not names:
        return ""
    shown = ", ".join(names[:3]) + (f" (+{len(names) - 3} more)" if len(names) > 3 else "")
    return (f"{len(names)} database(s) on the server were made for trees of this clone that are "
            f"gone, and no tree here names them: {shown}. `claude-bp database --orphans` lists "
            "each with its drop command; nothing drops them on its own")


def _points_at(ctx: GitContext, url: str, exclude: Path) -> bool:
    """Does any other working tree of this clone name this database? Yes where git cannot list
    the trees: read as none, a removal dropped its tree's database while another tree still
    named it (decision 0105)."""
    from . import gitpolicy
    from .gitctx import GitError

    try:
        skip = hostos.resolve(exclude)
        trees = gitpolicy.working_trees(ctx)
    except (OSError, GitError):
        return True
    for tree in trees:
        if tree == skip:
            continue
        if url in databases_of(tree):
            return True
    return False


def _delivers_the_same_bytes(where: Path, branch: str, trunk: str) -> bool:
    """Is every file this branch delivers already identical in the trunk, mode included?

    The proof decision 0019 accepts for `-D`, asked here of a branch NOBODY is standing on
    — `pullrequest.landed` can only answer for the tree it is called in, and the branches
    a finished tree leaves behind (`fix/…`, `docs/…` from the same session) are branches no
    tree holds at all. Same question, asked of two revisions instead of a revision and a
    working tree.

    Asked as a diff between the two tips, which compares what git stores for a path —
    mode as well as content. Comparing blob ids alone read `chmod +x deploy.sh` as already
    delivered while the trunk still had 100644, and `-D` took the only commit making the
    script executable. `--no-renames`, so a rename is its deletion as well as its addition.

    A branch that delivers no file proves nothing and is never claimed: that is a branch
    with commits git can still see and this cannot read.

    Every file any of its commits touched, not only what its tip changed. Squash-merged and
    then given a commit putting one of its files back, a branch no longer changed that file,
    so the net diff did not name it, and `-D` took the only commit holding the revert.
    """
    delivered = set(_git_lines(where, ["diff", "--no-renames", "--name-only",
                                       f"{trunk}...{branch}"]))
    delivered |= {line for line in _git_lines(where, ["log", "--no-renames", "--name-only",
                                                      "--format=", f"{trunk}..{branch}"]) if line}
    if not delivered:
        return False
    differs = subprocess.run(
        ["git", "diff", "--no-renames", "--name-only", trunk, branch],
        cwd=str(where), capture_output=True, encoding="utf-8", errors="surrogateescape", timeout=60,
    )
    return differs.returncode == 0 and not set(differs.stdout.splitlines()) & set(delivered)


def _merged_into(where: Path, branch: str, trunk: str) -> bool:
    """Is the branch tip already an ancestor of the trunk?"""
    done = subprocess.run(
        ["git", "merge-base", "--is-ancestor", branch, trunk],
        cwd=str(where), capture_output=True, timeout=60,
    )
    return done.returncode == 0


def _trunk_of(where: Path) -> Trunk:
    """The trunk a branch's work has to be in before this plugin deletes it, as git names it to
    the clone `where` belongs to (`gitctx.trunk`); empty where it names none.

    Its `ref` is the remote's copy first: that is where a pull request lands, and a clone's
    own `main` lags it for as long as nobody pulls. The local trunk only where the clone has
    no remote copy, where it is the only trunk there is.
    """
    try:
        return the_trunk(resolve(where))
    except (GitError, OSError):
        return Trunk()


def _trees_under(where: Path) -> list[Path]:
    """Every working tree of the clone `where` belongs to, asked from `where`."""
    out: list[Path] = []
    for line in _git_lines(where, ["worktree", "list", "--porcelain"]):
        if not line.startswith("worktree "):
            continue
        with contextlib.suppress(OSError):
            out.append(hostos.resolve(Path(line.split(" ", 1)[1])))
    return out


def _git_lines(where: Path, args: list[str]) -> list[str]:
    """git's stdout as lines, or [] for anything that was not a clean answer.

    Lines and not tokens: a path with a space in it is one answer, and splitting on
    whitespace turns it into two that name nothing.
    """
    try:
        proc = subprocess.run(
            ["git", *args], cwd=str(where), capture_output=True,
            encoding="utf-8", errors="surrogateescape", timeout=60,
        )
    except (OSError, subprocess.SubprocessError):
        return []
    return [line for line in proc.stdout.splitlines() if line.strip()] if proc.returncode == 0 else []


def _sweepable(branch: str, held: set, trunk: str) -> bool:
    """Is this a branch the sweep may even ask git about?

    Not the trunk (`trunk` is its name), and not one a working tree is standing on — git
    would refuse that anyway, and a refusal is not how a rule should be expressed.
    """
    return bool(branch) and branch not in held and branch != trunk


def reap_merged_branches(ctx: GitContext, where: Path | None = None,
                         deleted: list | None = None) -> list[str]:
    """Delete local branches whose work is in the trunk and that no working tree holds.

    A session does not make one branch. It makes the one its tree stands on and then, over
    the same afternoon, the small ones beside it — the reporting repository finished with
    `feat/card-corrections` removed and `fix/correct-sheet-one-layer` and
    `docs/one-layer-close-semantics` left behind, all three merged and deleted on GitHub
    (#224). Thirty-one of a hundred and thirty-five were in that state when #220 measured
    it, and the tree-shaped half of the sweep could never have reached them: they belong to
    no tree.

    So it is asked of the BRANCHES, once, when a tree is released. The proof is decision
    0019's — the work is in the trunk by ancestry, or every file the branch delivers is
    already identical there, which is what a squash merge leaves — asked of the trunk
    itself (`_delete_branch`). A branch any working tree is standing on is never touched,
    and git would refuse it anyway.

    `deleted` collects (branch, sha) for each one taken, for the caller that says so: the sweep
    took `tmp/mm-queue` with a tree beside it and named only the tree (#515).
    """
    # Every git call here runs in `where` and every path it needs comes from `where`.
    # `ctx` is the tree being removed on the caller that matters, and by the time this runs
    # that directory is gone — anything asked of it dies on `getcwd` inside a gate that
    # then reports nothing at all (the shape evidence-gate already carries a comment about).
    where = where or main_checkout(ctx)
    trunk = _trunk_of(where)
    if not trunk.ref:
        return []
    held = {_branch_in(tree) for tree in _trees_under(where)}
    candidates = [
        branch for branch in _git_lines(where, ["branch", "--format=%(refname:short)"])
        if _sweepable(branch, held, trunk.name)
    ]
    return [branch for branch in candidates if _delete_branch(where, branch, trunk.ref, deleted)]


def _release(ctx: GitContext, tree: tuple, record_path: Path, notes: list[str] | None = None,
             force: bool = False, kept: list[str] | None = None,
             deleted: list | None = None, stop: bool = True) -> bool:
    """Hand a tree back to git, and its branch, its database and its siblings with it.

    False if git refused the removal, a process a session started still runs in the tree, or
    it holds a card only it has that the main checkout could not take (`_its_cards_carried`).
    `notes` collects what went besides the tree, for the
    one line the founder reads — the removal used to end at the directory, and everything
    it had created around that directory stayed (#224). `kept` collects the tree's branch
    when it stayed, because its work is not in the trunk: a caller that reports the branch
    as gone without asking is reporting what it hoped for. `deleted` collects (branch, sha) for
    each branch that went, its own and the merged ones beside it (`reap_merged_branches`). `stop`
    false: what still runs in the tree is left running (`put_away_merged` stops nothing).

    Run from the MAIN checkout, never from `ctx.worktree_root`: a session removing its own
    tree is removing the directory this process is standing in, and git obliges — it
    deletes the tree and leaves the caller with a working directory that no longer exists,
    after which every later command in that process fails on `getcwd`. Measured, not
    feared: `git worktree remove .` from inside returns 0 and the next `pwd` errors.
    """
    path, branch = tree
    where = main_checkout(ctx)
    standing = hostos.resolve(Path(path))
    if _stays_put(ctx, where, standing, notes):
        return False
    ours = _database_of_ours(ctx, Path(path))
    # `--force` is never this plugin's idea: it is passed only where the session typed it
    # itself, and every path that decides on its own to remove a tree leaves it off, so
    # git's refusal over a modified or untracked file stays the thing protecting the work.
    # What git would refuse over that is NOT work — a ledger copy the trunk gave this tree,
    # moved by a transition run elsewhere — is set aside in this tree's own index first, or
    # every tree cut from a trunk that tracks the cards stood forever (#254).
    _set_the_ledger_copies_aside(ctx, Path(path))
    gone = subprocess.run(
        ["git", "worktree", "remove", *(["--force"] if force else []), path],
        cwd=str(where), capture_output=True,
        encoding="utf-8", errors="surrogateescape", timeout=60,
    )
    if gone.returncode != 0:
        return False

    # Never the trunk, as for the sweep: a tree a session had switched to `main` is no
    # licence to delete the clone's own `main`.
    trunk = _trunk_of(where)
    if _sweepable(branch, set(), trunk.name) \
            and not _delete_branch(where, branch, trunk.ref, deleted) and kept is not None:
        kept.append(branch)
    if record_path.name:
        _forget_record(ctx, record_path)

    _carry_the_rest(ctx, (where, standing), branch, ours, notes if notes is not None else [],
                    deleted, stop)
    return True


# How long a process left running in a removed tree has to stop before it is killed.
STOP_GRACE_SECONDS = 5.0


def stop_what_ran_in(tree: Path) -> list[str]:
    """Stop the processes still running in a tree that was just removed. Each as "name (pid N)":
    a name alone, "python3", left a session unable to tell which of its processes went (#518).

    A dev server started in a tree outlives `git worktree remove`: Metro, expo and uvicorn
    went on holding the tree's port and its database, serving code no longer on disk, until
    somebody went looking. This user's only, only those whose directory was in the tree, and
    never this process, its parents, a Claude Code CLI or anything a session started: a
    command one ran keeps the tree instead (`sessions_work_in`), and its MCP server is as much
    the session as the CLI is. Where processes cannot be read that way, macOS and Windows
    among them, nothing is stopped.
    """
    found = {pid: name for pid, name in _running_in(tree).items() if not _part_of_a_session(pid)}
    for pid in found:
        hostos.stop(pid)
    deadline = time.monotonic() + STOP_GRACE_SECONDS
    while time.monotonic() < deadline and any(_alive(pid) for pid in found):
        time.sleep(0.1)
    for pid in [pid for pid in found if _alive(pid)]:
        hostos.stop(pid, force=True)
    return [f"{found[pid]} (pid {pid})" for pid in sorted(found)]


def _running_in(tree: Path, everyone: bool = False) -> dict[int, str]:
    """This user's processes whose directory is `tree` or under it, by pid, with their names, less
    Claude Code's CLIs; `everyone`: every process whose directory can be read, those CLIs among them."""
    procs = hostos.proc()
    if not hostos.is_dir(procs):
        return {}
    spared = _this_and_its_parents()
    found: dict[int, str] = {}
    for entry in procs.iterdir():
        if not entry.name.isdigit() or int(entry.name) in spared:
            continue
        seen = _where_and_what(entry, everyone)
        # A CLI is the one Claude Code lists, never one by its name: a server started as
        # `exec -a claude` kept the tree, and a CLI started by its real path was stopped.
        if seen and Path(seen[0]).is_relative_to(tree) and (
                everyone or claude_process.registered(int(entry.name)) is None):
            found[int(entry.name)] = seen[1]
    return found


def _where_and_what(entry: Path, everyone: bool) -> tuple[str, str] | None:
    """A process's directory and name off `/proc/<pid>`; None where they cannot be read, and for
    another user's process unless `everyone`."""
    try:
        if not everyone and entry.stat().st_uid != os.getuid():
            return None
        return (os.readlink(entry / "cwd").removesuffix(" (deleted)"),
                (entry / "comm").read_text(encoding="utf-8", errors="replace").strip())
    except OSError:
        return None


# What Claude Code puts in the environment of what it starts, by its env-vars reference: the
# session's id on its tools' commands, its hooks and its stdio MCP servers, and the child flag
# on the first two only. `CLAUDECODE=1` says nothing here: an IDE sets it in its own terminals,
# where the founder's servers run.
_SESSION_ENV = b"CLAUDE_CODE_SESSION_ID="
_CHILD_FLAG = b"CLAUDE_CODE_CHILD_SESSION=1"


def _environment(pid: int) -> list[bytes]:
    """A process's environment as it was started; empty where it cannot be read."""
    try:
        return hostos.proc(pid, "environ").read_bytes().split(b"\0")
    except OSError:
        return []


def _harness_in(environ: list[bytes]) -> str:
    """The session id an environment carries, "" for none."""
    for entry in environ:
        if entry.startswith(_SESSION_ENV):
            return os.fsdecode(entry[len(_SESSION_ENV):])
    return ""


def _session_of(pid: int) -> str:
    """The harness id of the Claude Code session whose tool or hook ran this process, "-" where
    that session gave none; "" for anything else, a session's MCP server among them."""
    environ = _environment(pid)
    return (_harness_in(environ) or "-") if _CHILD_FLAG in environ else ""


def _part_of_a_session(pid: int) -> bool:
    """Did a Claude Code session start this process: a command, a hook or its MCP server?"""
    environ = _environment(pid)
    return _CHILD_FLAG in environ or bool(_harness_in(environ))


def sessions_work_in(tree: Path) -> dict[int, tuple[str, str]]:
    """The processes in `tree` a Claude Code session started: pid -> (name, its harness id).

    A session's background command is its own: a removal ended three of them, `ssh` waits on
    a remote job among them, with exit code 144 and nothing said before (#310). So the plugin
    stops none of them, and a tree they run in stays until they end.
    """
    found: dict[int, tuple[str, str]] = {}
    for pid, name in _running_in(hostos.resolve(tree)).items():
        session = _session_of(pid)
        if session:
            found[pid] = (name, session)
    return found


def _this_and_its_parents() -> set[int]:
    """This process and every process above it, read off `/proc/<pid>/stat`."""
    return {os.getpid()} | (claude_process.ancestors(os.getpid()) or set())


def _alive(pid: int) -> bool:
    """Running, and not a zombie: `hostos.pid_alive` counts a child nobody reaped yet."""
    return hostos.pid_alive(pid) and not _a_zombie(pid)


def _a_zombie(pid: int) -> bool:
    """A child that exited and was not yet reaped answers `kill 0`, and is stopped already."""
    try:
        stat = hostos.proc(pid, "stat").read_text(encoding="utf-8", errors="replace")
    except OSError:
        return False
    return stat.rsplit(")", 1)[-1].split()[:1] == ["Z"]


def _carry_the_rest(ctx: GitContext, trees: tuple[Path, Path], branch: str,
                    ours: tuple | None, notes: list[str], deleted: list | None = None,
                    stop: bool = True) -> None:
    """Everything the tree was given that is not the tree: what still ran in it, the database,
    and the siblings. `trees` is the main checkout and the tree that went.

    What ran there goes first, unless `stop` is false: a server holding the database keeps it from
    being dropped."""
    where, gone = trees
    stopped = stop_what_ran_in(gone) if stop else []
    if stopped:
        notes.append(f"stopped {len(stopped)} process(es) still running there: "
                     f"{', '.join(stopped[:4])}")
    dropped, stays = _drop(*ours) if ours else ("", "")
    if dropped:
        notes.append(f"the database {dropped}")
    if stays:
        notes.append(stays)
    others = [name for name in reap_merged_branches(ctx, where, deleted) if name != branch]
    # A caller collecting `deleted` names every branch with its sha already (the sweep).
    if others and deleted is None:
        notes.append(f"{len(others)} merged branch(es): {', '.join(others[:5])}")


def _database_of_ours(ctx: GitContext, tree: Path) -> tuple[str, str] | None:
    """(url, name) when this tree's database is this plugin's to give back, else None.

    Asked BEFORE the removal, always: the tree's `.env` is the only place its DATABASE_URL
    is written down, and `git worktree remove` deletes it with everything else.
    """
    _record, body = record_for(ctx, tree)
    owned = str(body.get("database") or "") if isinstance(body, dict) else ""
    url = next((url for url in databases_of(tree) if owned and split_dsn(url)[1] == owned), "")
    if not url or _points_at(ctx, url, tree):
        return None
    return url, owned


def _delete_branch(where: Path, branch: str, trunk: str, deleted: list | None = None) -> bool:
    """Take a branch whose work is provably in the trunk, added to `deleted` as (branch, the sha
    it stood at), which is what brings it back. False when it stays.

    An unmerged branch is work somebody did, and the fact that its session died does not
    make it disposable. So the branch goes on one proof, asked of THIS branch against the
    trunk: its tip is an ancestor of the trunk, or every file it delivers is already
    identical there, which is what a squash merge leaves (decision 0019). Then `-D`, which
    asks nothing further — what it removes is a label over content that is in, exactly what
    `gh pr merge --delete-branch` removes on the remote.

    `git branch -d` was the first half of this, and it answers a different question:
    merged into the branch's UPSTREAM when it has one, into HEAD when it does not. So a
    pushed branch with its pull request still open went with the sweep, and one merged on
    GitHub stayed for as long as the main checkout lagged `origin/main` — the pile #220
    measured, rebuilding itself.
    """
    if not trunk or not (_merged_into(where, own_tip(where, branch), trunk)
                         or _delivers_the_same_bytes(where, branch, trunk)):
        return False
    sha = next(iter(_git_lines(where, ["rev-parse", "--verify", "--quiet", f"refs/heads/{branch}"])),
               "")
    done = subprocess.run(
        ["git", "branch", "-D", branch], cwd=str(where), capture_output=True,
        encoding="utf-8", errors="surrogateescape", timeout=60,
    )
    if done.returncode == 0 and deleted is not None:
        deleted.append((branch, sha.strip()))
    return done.returncode == 0


def _nothing_left_in(ctx: GitContext, tree: Path) -> bool:
    """git's own answer to "would removing this lose a byte?", asked the way git asks it.

    `git status --porcelain -uall` and not `delivery.dirty`, which exempts `.claude/`: that
    exemption is right for judging whether a session delivered something and wrong here,
    where the question is whether a directory can be deleted. Ignored files are invisible
    to both this and to `git worktree remove` — verified, including the `.env` this plugin
    writes into every tree it provisions.

    Less the ledger copies a trunk that still tracks the cards gave this tree
    (`_copies_of_the_ledger`): every one is a card the main checkout holds, and a
    transition run from another tree moves it here on disk and nowhere in git (#254).

    And the ignored files are asked separately (`lost_with`), because git does not ask: a
    removal without `--force` deletes everything it ignores.
    """
    return _nothing_but_ledger_copies(ctx, tree) and lost_with(ctx, tree) == []


# The first bytes of every `CACHEDIR.TAG` (https://bford.info/cachedir/): the tool that made a
# directory says by it that the directory is a cache it makes again. Cargo's `target/`, pytest,
# ruff and mypy write it, and uv into the virtual environments it makes.
_CACHEDIR_SIGNATURE = b"Signature: 8a477f597d28d172789f06886806bc55"

# A wholly ignored directory counts as a copy only where every file in it is byte-identical
# in the main checkout, compared up to this many files. Past that it is kept rather than read.
_COMPARED_AT_MOST = 2_000

# What Gradle runs a build from, beside which it keeps the project's `.gradle` cache.
_GRADLE_SCRIPTS = ("settings.gradle", "settings.gradle.kts", "build.gradle", "build.gradle.kts")


def lost_with(ctx: GitContext, tree: Path) -> list[str] | None:
    """The gitignored entries in `tree` that removing it would destroy for good, or None
    when git will not list them — which every caller reads as "keep the tree".

    `git worktree remove` without `--force` refuses a modified or untracked file and takes
    every ignored one without a word: measured on a founder's repository, a tree that read
    clean in `git status` went with 75 exported product photos in it that existed nowhere
    else. What may go is what comes back by itself — a directory its producing tool marked as
    one it makes again (`_made_again`), this plugin's own reports, a file the main checkout holds byte for byte (what `.worktreeinclude`
    copied in), and the `.env` this plugin seeded — and a symbolic link, which is no content of
    the tree: the removal unlinks it and leaves what it points at (#503: a `node_modules` linked
    to another tree's kept a merged tree). Anything else is somebody's data.

    So is a tracked file changed under `--skip-worktree` or `--assume-unchanged`
    (`_changed_unseen`): git was told not to look at it, and the removal takes it the same way.

    And a card only this tree holds that the main checkout cannot take, its number another
    card's there (`plan.strays`). One it can take is not lost: every removal this plugin makes
    carries it there first (decision 0106).
    """
    ignored = _ignored_lost(ctx, tree)
    unseen = _changed_unseen(tree)
    if ignored is None or unseen is None:
        return None
    from . import plan

    return ignored + [f"{rel} (changed, and marked for git not to show)" for rel in unseen] + [
        f"{card.relative_to(tree).as_posix()} (a card no other tree has, its number another's)"
        for card in plan.strays(ctx, tree)[1]]


def _ignored_lost(ctx: GitContext, tree: Path) -> list[str] | None:
    """The gitignored entries of `tree` that nothing gives back (`lost_with`), as git lists
    them, a wholly ignored directory as one entry ending in `/`; None where git will not."""
    listed = _ignored_listing(tree)
    if listed is None:
        return None
    main = main_checkout(ctx)
    seeded = _seeded_envs(ctx, main, tree)
    return [rel for rel in listed
            if not hostos.is_symlink(tree / rel.rstrip("/")) and not _regrows_in(tree, rel)
            and not rel.startswith(f"{store.TIER_A_DIRNAME}/")
            and not _held_in(main, tree, rel) and not _seeded_here(tree, rel, seeded)]


def _changed_unseen(tree: Path) -> list[str] | None:
    """The tracked files of `tree` that git was told not to look at and that differ from what
    its index holds, or None when git will not say.

    `git update-index --skip-worktree` (or `--assume-unchanged`) is how a local edit to a
    tracked settings file is kept out of every commit. `git status` then reads the tree as
    clean, and `git worktree remove` without `--force` takes the edit with it. The ledger's
    copies are left out: this plugin marks them that way itself before a removal
    (`_set_the_ledger_copies_aside`), and a removal git then refused leaves them marked.
    """
    marked = _marked_unseen(tree)
    if not marked:
        return marked
    held = _git_said(tree, ["-c", "core.quotePath=false", "ls-files", "-s", "-z", "--", *marked])
    now = _git_said(tree, ["hash-object", "--stdin-paths"], "\n".join(marked) + "\n")
    if held is None or now is None or len(now.split()) != len(marked):
        return None
    in_index = {entry.split("\t", 1)[1]: entry.split()[1]
                for entry in held.split("\0") if "\t" in entry}
    return [rel for rel, digest in zip(marked, now.split()) if in_index.get(rel) != digest]


def _marked_unseen(tree: Path) -> list[str] | None:
    """The tracked files of `tree` marked `--skip-worktree` or `--assume-unchanged` that are
    on disk, the ledger's copies aside; None when git will not list them."""
    from . import plan

    ledger = f"{store.TIER_A_DIRNAME}/{plan.PLAN_DIR}/"
    listing = _git_said(tree, ["-c", "core.quotePath=false", "ls-files", "-v", "-z"])
    if listing is None:
        return None
    # `ls-files -v`: `S` is skip-worktree, a lowercase tag is assume-unchanged.
    return [entry[2:] for entry in listing.split("\0")
            if len(entry) > 2 and (entry[0] == "S" or entry[0].islower())
            and not entry[2:].startswith(ledger) and hostos.is_file(tree / entry[2:])]


def _git_said(tree: Path, args: list[str], stdin: str | None = None) -> str | None:
    """What git printed for `args` in `tree`, without taking the index lock; None where it
    failed or could not be run, which is not the same answer as printing nothing."""
    try:
        proc = subprocess.run(
            ["git", *args], cwd=str(tree), env=quiet_env(), input=stdin, capture_output=True,
            encoding="utf-8", errors="surrogateescape", timeout=60)
    except (OSError, subprocess.SubprocessError):
        return None
    return proc.stdout if proc.returncode == 0 else None


def _regrows_in(tree: Path, rel: str) -> bool:
    """Whether an ignored entry grows back: it lies in a directory its producing tool marked
    (`_made_again`), or it is a directory git reports whole, because nothing in it is
    tracked, that holds no file outside such a directory but symbolic links, which point at
    content and hold none. Read down to the first file that is not, never into a directory
    that is."""
    parts = [part for part in rel.split("/") if part]
    if any(_made_again(tree.joinpath(*parts[:depth])) for depth in range(1, len(parts) + 1)):
        return True
    if not rel.endswith("/"):
        return False
    for where, dirs, files in os.walk(tree / rel):
        if any(not hostos.is_symlink(Path(where) / name) for name in files):
            return False
        dirs[:] = [name for name in dirs if not _made_again(Path(where) / name)]
    return True


def _made_again(directory: Path) -> bool:
    """Did the tool that made `directory` leave the mark that it makes it again?

    Read off the producing tool, never off the folder's name: `target`, `build`, `logs` are
    what anybody may call their data, and a name list counted `exports/target/photo1.png` as a
    cache (card 0039). The marks are the tools' own: a `CACHEDIR.TAG` with its signature, the
    `pyvenv.cfg` at a virtual environment's root (PEP 405), the `package.json` that npm,
    pnpm, yarn and bun all install `node_modules` beside (bun leaves nothing inside it), and
    beside which Expo keeps its per-project `.expo` (often only the ESLint cache `expo lint`
    writes there, nothing of Expo's own inside it), the Gradle build script beside which Gradle
    keeps its project cache `.gradle` (moved only by `--project-cache-dir`, never by the build
    script, unlike `build/`), bytecode alone in the `__pycache__` Python writes it to
    (PEP 3147), setuptools' `PKG-INFO` in an `.egg-info`. A directory with none of them is
    data, and keeps its tree.
    """
    if not hostos.is_dir(directory) or hostos.is_symlink(directory):
        return False
    if directory.name in ("node_modules", ".expo"):
        return hostos.is_file(directory.parent / "package.json")
    if directory.name == ".gradle":
        return any(hostos.is_file(directory.parent / script) for script in _GRADLE_SCRIPTS)
    if directory.name == "__pycache__":
        return _holds_only_bytecode(directory)
    if directory.name.endswith(".egg-info"):
        return hostos.is_file(directory / "PKG-INFO")
    return hostos.is_file(directory / "pyvenv.cfg") or _tagged_a_cache(directory)


def _tagged_a_cache(directory: Path) -> bool:
    try:
        with (directory / "CACHEDIR.TAG").open("rb") as tag:
            return tag.read(len(_CACHEDIR_SIGNATURE)) == _CACHEDIR_SIGNATURE
    except OSError:
        return False


def _holds_only_bytecode(directory: Path) -> bool:
    try:
        return all(entry.is_file(follow_symlinks=False) and entry.name.endswith(".pyc")
                   for entry in os.scandir(directory))
    except OSError:
        return False


def _held_in(main: Path, tree: Path, rel: str) -> bool:
    """Does the main checkout hold this ignored entry of the tree, byte for byte?"""
    import filecmp
    import itertools

    name = rel.rstrip("/")
    files = ([name] if hostos.is_file(tree / name)
             else list(itertools.islice(_walk_files(tree, name), _COMPARED_AT_MOST + 1)))
    if not files or len(files) > _COMPARED_AT_MOST or hostos.resolve(main) == hostos.resolve(tree):
        return False
    try:
        return all(hostos.is_file(main / name) and filecmp.cmp(tree / name, main / name, shallow=False)
                   for name in files)
    except OSError:
        return False


def _env_sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8", "surrogateescape")).hexdigest()


def _note_seeded_env(ctx: GitContext, tree: Path) -> None:
    """Write the hash of the .env just seeded into the tree's own record. Of the text read back,
    so a Windows text-mode write (CRLF on disk) hashes as `_read` will read it at removal."""
    path, body = record_for(ctx, tree)
    text = _read(tree / ENV_FILE)
    # `Path("")` is no record: see `note_database` (#216).
    if path.name and isinstance(body, dict) and text:
        with contextlib.suppress(OSError):
            store.write_json(path, {**body, SEEDED_ENV_SHA: _env_sha(text)})


def _seeded_envs(ctx: GitContext, main: Path, tree: Path) -> tuple[set[str], str]:
    """Every `.env` body `isolate_database` could have written into this tree from the main
    checkout as it is now, and the hash of the one it did write ("" for a tree seeded before
    2.32.0, or not by the plugin)."""
    _record, body = record_for(ctx, tree)
    body = body if isinstance(body, dict) else {}
    database = str(body.get("database") or "")
    url = dsn_for(ctx, database) if database else ""
    key, shared = _shared_database(main)
    seeds = [_read(main / ENV_FILE), *(_read(tree / name) for name in ENV_EXAMPLE)]
    return {text for seed in seeds if seed.strip()
            for text in (seed, _with_database(seed, url, key, split_dsn(shared)[1]) if url else seed)
            }, str(body.get(SEEDED_ENV_SHA) or "")


def _seeded_here(tree: Path, rel: str, seeded: tuple[set[str], str]) -> bool:
    if rel != ENV_FILE:
        return False
    texts, written = seeded
    text = _read(tree / ENV_FILE)
    return text in texts or bool(written) and _env_sha(text) == written


def _status_of(tree: Path) -> list[tuple[str, str]] | None:
    """`git status` of one tree as (XY, path) pairs, untracked files included. None when git
    would not say, which every caller reads as "keep the tree"."""
    try:
        proc = subprocess.run(
            ["git", "-c", "core.quotePath=false", "status", "--porcelain", "-z",
             "--untracked-files=all"],
            cwd=str(tree), env=quiet_env(), capture_output=True,
            encoding="utf-8", errors="surrogateescape", timeout=60,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if proc.returncode != 0:
        return None
    entries: list[tuple[str, str]] = []
    fields = iter(proc.stdout.split("\0"))
    for field in fields:
        if len(field) < 4:
            continue
        entries.append((field[:2], field[3:]))
        # A rename or copy is followed by the path it came from, in a field of its own.
        if field[0] in "RC":
            next(fields, None)
    return entries


def _copies_of_the_ledger(ctx: GitContext, entries: list[tuple[str, str]]) -> list[str]:
    """The entries that are only a tracked copy of a card the main checkout holds.

    A tree cut from a trunk that still tracks the ledger carries a copy of every card in
    it, and every transition moves that copy wherever it is. Since #254 the move reaches
    this tree's disk and never its index, so git reads it as a tracked file deleted or
    changed — and `git worktree remove` refuses the tree over a card the main checkout,
    where the ledger lives (decision 0018), holds under the same file name. Deleted or
    changed only: a card this tree added to git, or one git was never given, is not a copy
    the trunk handed it, and stays git's to refuse.
    """
    from . import plan

    try:
        home = main_checkout(ctx).joinpath(store.TIER_A_DIRNAME, plan.PLAN_DIR)
    except Exception:  # noqa: BLE001 - no main checkout to compare with means no copies
        return []
    prefix = f"{store.TIER_A_DIRNAME}/{plan.PLAN_DIR}/"
    copies: list[str] = []
    for status, path in entries:
        if not path.startswith(prefix) or not set(status) <= {" ", "M", "D"}:
            continue
        name = path.rsplit("/", 1)[-1]
        if any(hostos.is_file(home / state / name) for state in plan.STATES):
            copies.append(path)
    return copies


def _set_the_ledger_copies_aside(ctx: GitContext, tree: Path) -> bool:
    """Tell git, in this tree's own index, that its ledger copies are not its work.

    Called by a removal and nothing else, on the tree being removed, and only when those
    copies are ALL that stands between it and `git worktree remove`. A staged change goes
    back to what HEAD has, then the entry is marked `--assume-unchanged`, which `git status`
    — and so the removal's own check — reads as unchanged. Everything else in the tree is
    still git's to refuse, so a write that lands before the removal still keeps the tree.
    Left in place if git then refuses anyway: a copy git no longer notices in this tree is
    one no commit from it can carry.
    """
    entries = _status_of(tree)
    if not entries:
        return False
    copies = _copies_of_the_ledger(ctx, entries)
    if len(copies) != len(entries):
        return False
    staged = [path for status, path in entries if path in copies and status[0] != " "]
    steps = ([["reset", "-q", "--", *staged]] if staged else []) + [
        ["update-index", "--assume-unchanged", "--", *copies]]
    for step in steps:
        try:
            done = subprocess.run(
                ["git", *step], cwd=str(tree), capture_output=True,
                encoding="utf-8", errors="surrogateescape", timeout=60,
            )
        except (OSError, subprocess.SubprocessError):
            return False
        if done.returncode != 0:
            return False
    return True


def _board_is_clear(ctx: GitContext, session_id: str, branch: str) -> bool:
    """Has this session closed every card it holds, and closed at least one?

    At least one, because that is the difference between finished and not yet started: a
    session whose board is empty has an empty branch too, and removing the tree it is
    about to work in would be this plugin taking away what it had just provisioned.

    A paused card is read by BRANCH rather than by owner. Pausing hands the work back and
    clears the owner by design, so "nothing is mine" is true of a card whose blocker this
    session wrote ten seconds ago — and the tree it was written in is the tree that work
    is in.
    """
    from . import plan

    if plan.held_by(ctx, session_id):
        return False
    if branch and any(task.branch == branch for task in plan.load_all(ctx, plan.PAUSED)):
        return False
    return bool(plan.closed_by(ctx, session_id))


def _in_the_trunk(tree: Path) -> tuple[str, str] | None:
    """(path, branch) when this tree's branch is already in the trunk, else None.

    Asked of `pullrequest.landed`, which is where this repository's one definition of
    "the work is in" lives — ancestry for an ordinary merge, content identity for a squash.
    It decides whether the TREE may go. Whether the branch goes with it is proven again by
    `_delete_branch`, for that branch, when the tree is gone.
    """
    from . import pullrequest
    from .gitctx import is_ancestor

    try:
        here = resolve(tree)
    except (GitError, OSError):
        return None
    branch = here.branch
    found = the_trunk(here)
    if not branch or branch == found.name:
        return None
    if (found.remote and is_ancestor(here, own_tip(tree, branch), found.remote)) \
            or pullrequest.landed(here, {"branch": branch, "base": found.name}):
        return str(tree), branch
    return None


def finished(ctx: GitContext, session_id: str) -> tuple[str, str] | None:
    """This session's own tree and its branch, when nothing is left in it or left to do.

    The founder's standing instruction, in their words: "когда из ворктри уже все
    замерджили и модель даже ВСЕ свои задачи закрыла — то она сама его удаляла, так ничего
    мы не теряем". Fifteen of thirty-eight trees on the reporting repository stood over a
    merged pull request, and the rule that said to remove them was written in that
    project's own instructions — an instruction is not a mechanism (#220).

    Four conditions, every one of them a fact rather than a judgement:
      - the plugin provisioned this tree for THIS session, and it is not the main checkout,
      - this session has closed every card it holds and closed at least one,
      - `git status` in the tree is empty, untracked files included,
      - the branch's work has reached the trunk, by ancestry or by content.

    The act that follows still goes through commands that REFUSE — `git worktree remove`
    without `--force` — so losing a race against a write that lands between the check and
    the removal costs the tree nothing.
    """
    tree = mine(ctx, session_id)
    if tree is None:
        return None
    try:
        if hostos.resolve(tree) == hostos.resolve(main_checkout(ctx)):
            return None
    except OSError:
        return None
    found = _in_the_trunk(tree)
    if not found or not _board_is_clear(ctx, session_id, found[1]):
        return None
    return found if _nothing_left_in(ctx, tree) else None


def release_mine(ctx: GitContext, session_id: str) -> tuple[str, str, list[str]] | None:
    """Remove this session's finished tree and everything it was given along with it.

    (path, branch, what else went) when the tree is gone, None when there was nothing to do
    or git said no.
    Called from the Stop gate on the turn that finishes the work, rather than left to the
    sweep that runs when the session is already dead: the founder's complaint is not that
    the trees are never collected, it is that they pile up while they are being worked in
    — and asking them first, every time, is the other half of what they asked to stop.
    """
    found = finished(ctx, session_id)
    if not found:
        return None
    path, branch = found
    record_path, _body = record_for(ctx, Path(path))
    notes: list[str] = []
    if _release(ctx, (path, branch), record_path, notes=notes):
        return path, branch, notes
    return None


def release_agents_trees(ctx: GitContext, harness_id: str, session_id: str = "",
                         shell: Path | None = None, notes: list[str] | None = None) -> list[str]:
    """Remove the trees `worktree-create` made for this chat's agents, once they are spent.

    Claude Code keeps the tree a WorktreeCreate hook made for a subagent with `isolation:
    worktree` or for a workflow agent, and never runs a removal for it: "Remove those worktrees
    yourself when the work is done." This plugin's hook makes every such tree, and recorded it
    for no session the reaper reads, so each one an agent ran in stayed (decision 0077).

    Only a tree nobody stands in, with `git status` empty, whose branch is in the trunk: an
    agent's committed work that never reached it stays, its branch with it. The Stop gate asks
    on a turn it lets end with none of this chat's agents still at work. The paths removed.

    The record an agent's own tool calls leave in its tree is this chat's, and is nobody
    standing in it: read as a sibling, it kept every tree an agent had worked in. The tree the
    session's own shell (`shell`) stands in is never removed from under it. `notes` collects
    what went with them, and the database one left on the server (#513).
    """
    here = hostos.resolve(shell) if shell is not None else None
    gone: list[str] = []
    for tree in _agents_trees(ctx, harness_id):
        if _someone_in(ctx, hostos.resolve(tree), session_id, here):
            continue
        found = _in_the_trunk(tree)
        if found and _nothing_left_in(ctx, tree) and _release(ctx, found, record_for(ctx, tree)[0],
                                                              notes=notes):
            gone.append(found[0])
    return gone


def _someone_in(ctx: GitContext, tree: Path, session_id: str, here: Path | None) -> bool:
    """Whether `tree` holds the shell standing at `here`, or a session other than this one."""
    from . import gitpolicy

    if here is not None and (here == tree or tree in here.parents):
        return True
    return gitpolicy.stood_in(ctx, tree) and not (
        session_id and gitpolicy.nobody_else_in(ctx, tree, session_id))


def _agents_trees(ctx: GitContext, harness_id: str) -> list[Path]:
    """The trees `worktree-create` made for this chat, still on disk, the main checkout never.

    A record that names no path names no tree: `Path("")` is the directory this process stands in.
    """
    if not harness_id:
        return []
    main = hostos.resolve(main_checkout(ctx))
    trees = [Path(str(body["path"])) for body in _provisioned(ctx)
             if body.get("path") and not body.get("session_id") and body.get("harness_id") == harness_id]
    return [tree for tree in trees if hostos.is_dir(tree) and hostos.resolve(tree) != main]


def release_now(ctx: GitContext, tree: Path, force: bool = False,
                kept: list[str] | None = None) -> tuple[str, str, list[str]] | None:
    """Remove the session's own `tree` because the session asked to, not because it is finished.

    `tree` is what `removable_by` answered. The act is identical to `release_mine`'s and it
    is run from the main checkout, which is the whole point: `git worktree remove` on your own
    tree succeeds and leaves the shell standing in a directory that is gone, after which Claude
    Code refuses every git command the cleanup still needs — the branch, the database, the
    siblings — because the session is isolated in a worktree that no longer exists (#224).

    So the removal the session asked for happens HERE, in a hook, where nothing is standing
    in the tree and nothing is left to run afterwards. None when git refused it — `git
    worktree remove` without `--force` refuses a tree with anything in it, and that refusal is
    still the only thing deciding whether work is lost. A tree removed over a branch whose work
    is not in the trunk leaves the branch, named in `kept`, which is the only way the caller
    can say so.
    """
    # A tree switched onto the trunk has no branch of its own to take with it, and the
    # clone's `main` is not one to report as taken or as kept.
    branch = _branch_in(tree)
    branch = "" if branch == the_trunk(ctx).name else branch
    record_path, _body = record_for(ctx, tree)
    notes: list[str] = []
    if _release(ctx, (str(tree), branch), record_path, notes=notes, force=force, kept=kept):
        return str(tree), branch, notes
    return None


def removable_by(ctx: GitContext, session_id: str, tree: Path) -> bool:
    """Is `tree` this session's own to remove: the one this plugin made for it, or the linked
    tree it stands in, where no other chat is working?

    Only the first was ever taken over, so a tree made by hand — `git worktree add
    ../proj-topic`, the convention a project's own instructions give — was removed by the
    shell standing in it. Claude Code then held the session in a tree that no longer existed,
    and refused the cleanup the project's rules required of it (#271).
    """
    from . import gitpolicy

    target = hostos.resolve(tree)
    made = mine(ctx, session_id)
    if made is not None and hostos.resolve(made) == target:
        return True
    here = hostos.resolve(ctx.worktree_root)
    if target != here or not ctx.is_worktree or here == hostos.resolve(main_checkout(ctx)):
        return False
    return gitpolicy.nobody_else_in(ctx, here, session_id)


def way_out_of(where: Path) -> str:
    """What a session standing in a tree removed from under it does next.

    Measured on Claude Code 2.1.301: once a tree a session entered with `EnterWorktree` is
    gone, every git command aimed anywhere else is refused as "isolated in the worktree
    <gone>", reads included, and `ExitWorktree` with `keep` still works and ends it (#271).
    """
    return (
        "This session still stands in the removed tree. Call `ExitWorktree` with action "
        "\"keep\": the tree is already gone, and it takes the session back to where it "
        "started. Until it does, Claude Code refuses every git command aimed outside the "
        "removed tree. A session that came in with `cd` rather than `EnterWorktree` gets a "
        f"no-op from it and leaves with `cd {shlex.quote(str(where))}` instead."
    )


def finish_removals(ctx: GitContext, notes: list[str] | None = None) -> list[str]:
    """Finish the cleanups a tree removed by hand left half-done. What was cleaned up; `notes`
    collects the line naming each database that stays on the server, and why (#513).

    A session that removed its own tree with plain `git worktree remove` got the directory
    and nothing else: git still holds the registration until something prunes it, the branch
    stays, the database stays, and the session could not do any of it — every git command it
    tried was refused for being isolated in a tree that no longer existed (#224). The state
    is already on the founder's machine, so the fix has to reach backwards as well as
    forwards.

    Only records THIS plugin wrote, and only for trees that are already gone from disk.
    Everything it then does refuses rather than decides: a branch goes only on proof that
    its work is in the trunk, and `drop database` runs without FORCE.
    """
    cleaned: list[str] = []
    where = main_checkout(ctx)
    try:
        records = sorted(store.tier_b(ctx, "worktrees").glob("*.json"))
    except OSError:
        return cleaned
    for record_path in records:
        cleaned.extend(_finish_one_removal(ctx, where, record_path, notes))
    if cleaned:
        cleaned.extend(reap_merged_branches(ctx, where))
    return cleaned


def _finish_one_removal(ctx: GitContext, where: Path, record_path: Path,
                        notes: list[str] | None = None) -> list[str]:
    """What one record of an already-deleted tree still owns, given back. [] for the rest."""
    body = store.read_json(record_path, default={}) or {}
    path = _a_tree_that_is_gone(body)
    if path is None:
        return []
    subprocess.run(
        ["git", "worktree", "prune"], cwd=str(where), capture_output=True,
        encoding="utf-8", errors="surrogateescape", timeout=60,
    )
    cleaned: list[str] = []
    dropped, stays = _give_back_recorded_database(ctx, str(body.get("database") or ""), path)
    if dropped:
        cleaned.append(dropped)
    if stays and notes is not None:
        notes.append(stays)
    _forget_record(ctx, record_path)
    cleaned.append(str(path))
    return cleaned


def _a_tree_that_is_gone(body) -> Path | None:
    """The path this record describes, when it is ours and no longer on disk."""
    if not isinstance(body, dict) or not body.get("provisioned_by_plugin"):
        return None
    where = str(body.get("path") or "")
    return None if not where or hostos.is_dir(Path(where)) else Path(where)


def _give_back_recorded_database(ctx: GitContext, database: str, tree: Path) -> tuple[str, str]:
    """The database a vanished tree left behind, dropped: (its name, "") or ("", the line naming
    the one that stays and why), as `_drop` says it; ("", "") when it is not this plugin's.

    Its `.env` went with the directory, so the name comes from the record and the rest of
    the URL from the main checkout's own — which is where every tree's came from. The tree
    is already gone, so the only trees that can still be pointing at it are the ones that
    were never ours.
    """
    url = dsn_for(ctx, database) if database else ""
    if not url or _points_at(ctx, url, tree):
        return "", ""
    return _drop(url, database)


def mine(ctx: GitContext, session_id: str) -> Path | None:
    """The tree this plugin already made for this session, if it is still on disk.

    The registry is the record of what was provisioned and for whom, so this asks it
    rather than re-deriving a name that has since changed.

    For whom means the SESSION, under any id it has had. The tree is recorded for the id it
    was refused under in the main checkout, and standing in the tree makes it a new one
    (`sessions.identities`) — so from inside, where a session asks to remove its own tree,
    this found nothing: `git worktree remove` was approved and run by the shell standing in
    the directory, which is the stranding decision 0022 intercepts it to prevent. The
    record made for this exact id still answers first.
    """
    if not session_id:
        return None
    from . import sessions

    ours = _provisioned(ctx)
    owners = sessions.identities(ctx, session_id) if ours else set()
    for body in sorted(ours, key=lambda body: body.get("session_id") != session_id):
        candidate = Path(str(body.get("path") or ""))
        if body.get("session_id") in owners and hostos.is_dir(candidate):
            return candidate
    return None


def own_tree(ctx: GitContext, session_id: str) -> Path | None:
    """The tree this session's work is in: the one this plugin made for it, else the one checked
    out on the branch of a card it holds, where no other chat works.

    `mine` knows only the trees this plugin made. A chat whose tree was made by hand, or by
    Claude Code's `--worktree`, came back in the main checkout after its machine restarted:
    the board named no tree, the refused write was sent to a new one cut beside its own, and
    the work the chat had left uncommitted was in the tree nobody sent it back to.

    Raises `GitError` where that takes the listing and git cannot give it: "none" is what
    makes `provision` cut a second tree, the same defect from a listing caught halfway
    (decision 0105).
    """
    made = mine(ctx, session_id)
    if made is not None or not session_id:
        return made
    from . import plan

    trees = trees_by_branch(ctx)
    main = hostos.resolve(main_checkout(ctx))
    held = [trees.get(card.branch) for card in plan.held_by(ctx, session_id) if card.branch]
    for tree in [*held, _where_the_chat_worked(ctx, session_id)]:
        if tree is not None and tree != main and hostos.is_dir(tree) \
                and not _another_chat_in(ctx, tree, session_id):
            return tree
    return None


def _where_the_chat_worked(ctx: GitContext, session_id: str) -> Path | None:
    """The tree of the clone this chat last worked in, read off its records, live or reaped.

    An identity is the chat's harness id composed with a tree, so each tree is asked whether
    this chat has an identity there. A card claimed in the main checkout names the trunk, and
    is no way back to a tree made by hand; the record the chat left there is.
    """
    from . import hookio
    from .gitctx import worktree_paths

    harness = hookio.harness_of(session_id, str(ctx.worktree_root))
    if not harness:
        return None
    seen = _last_seen(ctx)
    main = hostos.resolve(main_checkout(ctx))
    worked = []
    for tree in worktree_paths(ctx):
        ident = hookio.compose_session_id(harness, str(tree))
        if tree != main and ident in seen:
            worked.append((seen[ident], str(tree)))
    return Path(max(worked)[1]) if worked else None


def _last_seen(ctx: GitContext) -> dict[str, float]:
    """When each identity was last seen: its record's heartbeat, or when the reaper took it."""
    from . import sessions

    seen: dict[str, float] = {}
    for record in sessions.load_all(ctx):
        seen[record.session_id] = max(seen.get(record.session_id, 0.0),
                                      float(record.heartbeat_at or 0))
    for entry in store.read_jsonl(store.tier_b(ctx, sessions.REAPED_LOG)):
        if isinstance(entry, dict) and entry.get("session_id"):
            ident = str(entry["session_id"])
            seen[ident] = max(seen.get(ident, 0.0), float(entry.get("reaped_at") or 0))
    return seen


def trees_by_branch(ctx: GitContext) -> dict[str, Path]:
    """Each branch checked out in a tree of this clone, and where, as git lists them. Raises
    `GitError` when git cannot list them, which is not a clone with none checked out."""
    from .gitctx import _run

    out = _run(["worktree", "list", "--porcelain"], ctx.worktree_root)
    found: dict[str, Path] = {}
    path = ""
    for line in out.splitlines():
        if line.startswith("worktree "):
            path = line[len("worktree "):]
        elif line.startswith("branch refs/heads/") and path:
            found[line[len("branch refs/heads/"):]] = hostos.resolve(Path(path))
    return found


def _another_chat_in(ctx: GitContext, tree: Path, session_id: str) -> str:
    """The label of a live session of another chat working in `tree`, or ""."""
    from . import hookio, sessions

    mine_ = hookio.harness_of(session_id, str(ctx.worktree_root))
    for record in sessions.live_sessions(ctx):
        if hostos.resolve(Path(record.worktree)) != hostos.resolve(tree):
            continue
        theirs = hookio.harness_of(record.session_id, record.worktree)
        if not mine_ or theirs != mine_:
            return sessions.label(record)
    return ""


def bring_home(ctx: GitContext, tree: Path, session_id: str) -> tuple[Path | None, str]:
    """Move a tree of this clone under `.claude/worktrees/`, where entering it asks nobody:
    (where it is now, "") or (None, why it stays where it is).

    Claude Code asks the founder before `EnterWorktree` takes a path outside that directory,
    and "an `EnterWorktree` permission rule or choosing 'don't ask again' doesn't suppress
    this prompt; only `bypassPermissions` mode skips it" (Claude Code's worktree docs). A hook
    allow does not either (#91). So a session sent back to a tree made beside the repository,
    as one is after its machine restarts, asked the founder whether it could go home.

    Moved as repair 0005 moves this plugin's trees: `git worktree move` without `--force`, so
    a locked tree or one with submodules stays, carrying its branch and its uncommitted work.
    Never from under another chat's live session, nor a process working in it (an editor, a
    server), which a move breaks; where processes cannot be read, only a tree this plugin made.
    """
    home = home_of(ctx)
    tree = hostos.resolve(tree)
    if _within(tree, home):
        return tree, ""
    target = home / tree.name
    why = _why_it_cannot_go_home(ctx, tree, target, session_id)
    if why:
        return None, why
    hide(ctx)
    home.mkdir(parents=True, exist_ok=True)
    moved = subprocess.run(
        ["git", "worktree", "move", str(tree), str(target)], cwd=str(main_checkout(ctx)),
        capture_output=True, encoding="utf-8", errors="surrogateescape", timeout=120,
    )
    if moved.returncode != 0:
        said = (moved.stderr or moved.stdout).strip().splitlines()
        return None, f"git refused the move: {said[0] if said else moved.returncode}"
    for body_path in sorted(store.tier_b(ctx, "worktrees").glob("*.json")):
        body = store.read_json(body_path, default={}) or {}
        if hostos.resolve(Path(str(body.get("path") or ""))) == tree:
            store.write_json(body_path, {**body, "path": str(target)})
    _follow_the_move(ctx, tree, target)
    return target, ""


def _follow_the_move(ctx: GitContext, was: Path, now: Path) -> None:
    """Carry each identity a moved tree held to where the tree is now, with its cards.

    An identity is a harness id and its tree, and a record whose tree git no longer lists is
    reaped at the next session start, its cards released: left as they were, the session that
    asked to go home would have found its own card handed back to the queue.
    """
    from . import hookio, plan, sessions

    for record in sessions.load_all(ctx):
        if hostos.resolve(Path(record.worktree)) != was:
            continue
        harness = hookio.harness_of(record.session_id, record.worktree)
        if not harness:
            continue
        before = record.session_id
        record.session_id = hookio.compose_session_id(harness, str(now))
        record.worktree = now.as_posix()
        sessions.register(ctx, record)
        for card in plan.load_all(ctx, plan.DOING):
            if card.owner == before:
                plan.claim(ctx, card.id, record.session_id, card.branch)
        sessions.unregister(ctx, before)


def _why_it_cannot_go_home(ctx: GitContext, tree: Path, target: Path, session_id: str) -> str:
    """Why `tree` is not moved to `target`, or "" when nothing keeps it where it is."""
    unlisted = _not_a_linked_tree(ctx, tree)
    if unlisted:
        return unlisted
    who = _another_chat_in(ctx, tree, session_id)
    if who:
        return f"{who} works in it"
    running = sorted(set(_running_in(tree).values()))
    if running:
        return f"{', '.join(running[:3])} runs in it, and a move breaks what runs there"
    if not hostos.has_proc() and tree not in {hostos.resolve(Path(str(b.get("path") or "")))
                                                   for b in _provisioned(ctx)}:
        return "what runs in it cannot be read on this machine"
    return f"{target} is taken" if hostos.exists(target) else ""


def _not_a_linked_tree(ctx: GitContext, tree: Path) -> str:
    """Why `tree` is no linked tree of this clone's for `git worktree move` to take, or "".
    Unknown where git cannot list the trees, and nothing is moved on that."""
    from .gitctx import GitError, worktree_paths

    try:
        listed = tree in worktree_paths(ctx)
    except GitError:
        return "git could not list this clone's trees to say it is one of them"
    if not listed or tree == hostos.resolve(main_checkout(ctx)):
        return f"{tree} is no working tree of this repository's to move"
    return ""


def _provisioned(ctx: GitContext) -> list[dict]:
    """Every record this plugin wrote for a tree it provisioned, in the registry's order."""
    try:
        records = sorted(store.tier_b(ctx, "worktrees").glob("*.json"))
    except OSError:
        return []
    bodies = [store.read_json(path, default={}) or {} for path in records]
    return [body for body in bodies if body.get("provisioned_by_plugin")]


def made_for(ctx: GitContext, harness: str) -> set[Path]:
    """Every tree this plugin made for one harness id, whichever way it made it.

    The gate records the id the session was refused under in the main checkout, which
    carries the harness id; `worktree-create` records the harness id itself. A record from
    before that field names nobody and links nothing, which is what it did before.
    """
    from . import hookio

    if not harness:
        return set()
    main = hostos.resolve(ctx.common_dir.parent).as_posix()
    out: set[Path] = set()
    for body in _provisioned(ctx):
        made = body.get("harness_id") or hookio.harness_of(str(body.get("session_id") or ""), main)
        if made != harness or not body.get("path"):
            continue
        try:
            out.add(hostos.resolve(Path(str(body["path"]))))
        except (OSError, RuntimeError):
            continue
    return out


def working_context(ctx: GitContext, session_id: str) -> GitContext:
    """The context of the tree this session actually works in, from wherever it is asked.

    A hook is handed the directory the session is standing in, and that is not always the
    tree its work is in. Claude Code reports the tree itself once the session has `cd`-ed
    or used `EnterWorktree` into it (measured on 2.1.280 and 2.1.281), and then there is
    nothing to redirect. But a session can still stand in the main checkout with its work
    in the tree this plugin made for it — written there by absolute path, or through a
    `(cd <tree> && …)` that leaves the shell where it was. Judged where it stood, the Stop
    gate ran the suite, counted the diff and read the scope in a checkout the session had
    been forbidden to write in, and which in a repository with three to eight sessions is
    shared by all of them: it reported a failing test from somebody else's stale tree and
    335 changed files belonging to nobody present, and the only way to clear it was to
    commit or update a tree this plugin's own rule says not to touch (#213).

    Only ever redirects to a tree THIS PLUGIN provisioned for THIS session and that git
    still has registered. A tree that is gone, or one nobody recorded, leaves the context
    exactly where it was — a gate that guesses which checkout to judge is worse than one
    that judges the wrong one loudly.

    And only ever away from the main checkout, which is the one place a tree is provisioned
    from. A session standing in any worktree is judged where it stands: that is where its
    work went. `mine` knows the session under every id it has had, so without this a session
    that went into some other tree would have been judged in the one it was handed and left.
    """
    from .gitctx import GitError, resolve, worktree_paths

    tree = None if ctx.is_worktree else mine(ctx, session_id)
    if tree is None:
        return ctx
    try:
        if hostos.resolve(tree) == hostos.resolve(ctx.worktree_root):
            return ctx
        there = resolve(tree)
        try:
            registered = hostos.resolve(tree) in {hostos.resolve(p) for p in worktree_paths(ctx)}
        except GitError:
            # Registered is what git does in the tree itself when the listing is caught
            # halfway: judged in the main checkout, a finish over work in this tree was
            # judged where nothing had changed (decision 0105).
            registered = hostos.resolve(there.common_dir) == hostos.resolve(ctx.common_dir)
        return there if registered else ctx
    except (GitError, OSError):
        return ctx


def provision(ctx: GitContext, task: str = "", session_id: str = "") -> Path | None:
    """Create the worktree this session should be working in, or None if git refused.

    Returns the existing path when it is already there, so a session that is refused twice
    is sent to the same place rather than accumulating trees.

    None is not a failure to handle loudly: the caller falls back to naming the command,
    which is where this started. Better to say something true than to crash a fail-closed
    gate over a convenience.

    Raises `GitError` when git cannot list the trees to find the session's own (`own_tree`):
    a tree cut then would be its second, and the command named instead would make one too.
    """
    # One tree per SESSION, whatever the task statement says now. The name is derived from
    # the task, and the task statement is re-captured on every substantive message — so a
    # session that was refused under one instruction and again under the next got a second
    # tree with a second branch, named after a slug of whatever the founder had just said.
    # Forty-two of them across four transcripts of one day, each removed by hand (#81).
    already = own_tree(ctx, session_id)
    if already is not None:
        return already

    slug = session_slug(task, session_id)
    branch = f"{BRANCH_PREFIX}/{slug}"
    target, refused = make_tree(ctx, slug, branch, wait=GATE_WAIT_SECONDS)
    if refused or target is None:
        return None

    absolute = str(target)
    body = record(ctx, slug, absolute, branch, trust(absolute), session_id)
    furnish(ctx, target, str(body.get("database") or ""), later=True)
    return target


def furnish(ctx: GitContext, tree: Path, database: str, later: bool = False) -> None:
    """Everything a new tree needs besides its files, the same whichever way it was made.

    The gate's trees got none of it. `WorktreeCreate` seeded `.env` and gave its tree a
    database of its own; `provision`, which makes the tree a session refused in the main
    checkout is sent to, made the directory and stopped — so that session ran with no config
    at all, copied the main checkout's `.env` by hand (#42) and shared its database (#164,
    #182), while the record beside it named a database nothing pointed at.

    First the main checkout's `.env`, on this tree's own DATABASE_URL where there is one to
    rename and never an invented one; then `settle`. `later` sends `settle` to a process of
    its own: the gate calls this inside a PreToolUse hook with fifteen seconds to answer,
    and a hook that runs out of time lets the refused write through — a project's `npm ci`
    would have opened the very gate it was run behind.
    """
    from . import config

    cfg = config.load(ctx)
    url = dsn_for(ctx, database) if cfg.isolate_databases else ""
    if cfg.isolate_databases and isolate_database(tree, url, seed_from=main_checkout(ctx)):
        _note_seeded_env(ctx, tree)
    if not later:
        settle(ctx, tree, url, cfg.worktree_setup)
    elif url or cfg.worktree_setup or _include_rules(main_checkout(ctx)):
        _settle_later(ctx, tree, url, cfg.worktree_setup)


def settle(ctx: GitContext, tree: Path, url: str, setup: list[str]) -> None:
    """The slow half of a new tree: its included files, the project's own setup, then
    whether its database is there.

    What `.worktreeinclude` names comes first, because the setup is what needs it — an
    `.npmrc`, a local config. `worktree_setup` runs for EVERY tree, database or not. It is
    the founder's per-tree line, and a project reaches for it for `npm ci` as often as for
    `createdb`; run only where a DATABASE_URL existed, a repository without one never had
    it run at all. The database is asked about AFTER the project has had its turn, because
    `worktree_setup` is where a project creates it and the answer before it ran would be
    about nothing.
    """
    copy_included(ctx, tree)
    run_setup(tree, setup)
    if url:
        note_database(ctx, tree, url)


INCLUDE_FILE = ".worktreeinclude"


def copy_included(ctx: GitContext, tree: Path) -> list[str]:
    """Copy into a new tree the gitignored files `.worktreeinclude` names. What was copied.

    Claude Code does this for every tree it makes — and not for one a `WorktreeCreate` hook
    makes: "Because the hook replaces the default behavior entirely, `.worktreeinclude` is
    not processed … do it inside your hook script." So installing this plugin switched off
    every project's `.worktreeinclude`, in every tree, with nothing said.

    Claude Code's own rules: `.gitignore` syntax in the main checkout's file, only files
    that match AND are gitignored, and a wholly ignored directory entered only where the
    pattern could name something inside it — so `.env` never walks `node_modules/`. Never
    over a file the tree already has.
    """
    source = main_checkout(ctx)
    rules = _include_rules(source)
    copied = []
    for rel in _ignored_files_to_include(source, rules) if rules else []:
        if _copy_new(source / rel, tree / rel):
            copied.append(rel)
    return copied


def _include_rules(root: Path) -> list[tuple]:
    """`.worktreeinclude` as (pattern, regex, negated, directories only), in file order."""
    try:
        lines = (root / INCLUDE_FILE).read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return []
    rules = []
    for line in lines:
        text = line.strip()
        if not text or text.startswith("#"):
            continue
        negated = text.startswith("!")
        pattern = text[1:] if negated else text
        body = pattern.rstrip("/").lstrip("/")
        anywhere = "/" not in pattern.rstrip("/")
        regex = re.compile(("(?:.*/)?" if anywhere else "") + _glob(body))
        rules.append((body, regex, negated, pattern.endswith("/")))
    return rules


_GLOB_TOKEN = re.compile(r"\*\*/|\*\*|\*|\?|\[[^\]]*\]|\\.|.")
_GLOB_REGEX = {"**/": "(?:.*/)?", "**": ".*", "*": "[^/]*", "?": "[^/]"}


def _glob(pattern: str) -> str:
    """A gitignore glob as a regular expression over a slash-separated path."""
    out = []
    for token in _GLOB_TOKEN.findall(pattern):
        if token in _GLOB_REGEX:
            out.append(_GLOB_REGEX[token])
        elif token.startswith("[") and len(token) > 1:
            out.append("[" + ("^" + token[2:-1] if token[1] == "!" else token[1:-1]) + "]")
        else:
            out.append(re.escape(token[-1]))
    return "".join(out)


def _included(rules: list[tuple], rel: str) -> bool:
    """Does `.worktreeinclude` take this path? The last rule to match decides, as in gitignore.

    A pattern that names a directory takes everything in it, which is why the path's
    parents are asked as well as the path.
    """
    parts = rel.split("/")
    names = ["/".join(parts[:depth]) for depth in range(1, len(parts) + 1)]
    taken = False
    for _pattern, regex, negated, directories in rules:
        if any(regex.fullmatch(name) for name in (names[:-1] if directories else names)):
            taken = not negated
    return taken


def _reaches_into(pattern: str, directory: str) -> bool:
    """Could a pattern name something inside this wholly ignored directory?

    Claude Code's rule, which is what keeps a `.env` pattern from walking `node_modules/`:
    one that starts with `**/` — or names no directory at all, which means the same — only
    when its first name is one of the directory's own; any other only when its leading
    names match the directory's.
    """
    wanted, have = pattern.split("/"), directory.split("/")
    if len(wanted) == 1 or wanted[0] == "**":
        return wanted[-1 if len(wanted) == 1 else 1] in have
    for mine, theirs in zip(have, wanted):
        if theirs == "**":
            return True
        if not fnmatch.fnmatchcase(mine, theirs):
            return False
    return len(have) < len(wanted)


def _ignored_files_to_include(root: Path, rules: list[tuple]) -> list[str]:
    """The gitignored files under `root` that the rules take."""
    found: list[str] = []
    for entry in _ignored_entries(root):
        if entry.endswith("/"):
            found.extend(_included_under(root, rules, entry.rstrip("/")))
        elif _included(rules, entry):
            found.append(entry)
    return found


def _ignored_entries(root: Path) -> list[str]:
    """What git ignores under `root`, asked once: files, and whole directories ending "/".

    `--directory`, so a wholly ignored directory is one entry rather than every file in
    it — `node_modules/` is not walked to find out that nobody asked for it.
    """
    return _ignored_listing(root) or []


def _ignored_listing(root: Path) -> list[str] | None:
    """`_ignored_entries`, with None where git would not answer rather than nothing found."""
    try:
        listed = subprocess.run(
            ["git", "ls-files", "-z", "--others", "--ignored", "--exclude-standard", "--directory"],
            cwd=str(root), capture_output=True, encoding="utf-8", errors="surrogateescape",
            timeout=60,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if listed.returncode != 0:
        return None
    return [entry for entry in listed.stdout.split("\0") if entry]


def _included_under(root: Path, rules: list[tuple], directory: str) -> list[str]:
    """The files in a wholly ignored directory that the rules take, if any rule reaches it."""
    if not (_included(rules, directory)
            or any(_reaches_into(rule[0], directory) for rule in rules if not rule[2])):
        return []
    return [rel for rel in _files_under(root, directory) if _included(rules, rel)]


def _files_under(root: Path, directory: str) -> list[str]:
    """Every file below a directory, as paths relative to `root`."""
    return list(_walk_files(root, directory))


def _walk_files(root: Path, directory: str):
    """The files below a directory, relative to `root`, as they are found — so a caller that
    needs only the first few never walks the rest."""
    for where, _dirs, files in os.walk(root / directory):
        base = Path(where).relative_to(root).as_posix()
        yield from (f"{base}/{name}" for name in files)


def _copy_new(source: Path, target: Path) -> bool:
    """Copy one file where nothing is yet. False when something was, or the copy failed."""
    if hostos.exists(target) or hostos.is_symlink(target):
        return False
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, target, follow_symlinks=False)
    except OSError:
        return False
    return True


# What `_settle_later` runs. Handed this library's own directory, so the process imports
# this copy of the plugin and not whichever one is first on its path.
_SETTLE = (
    "import sys; from pathlib import Path; sys.path.insert(0, sys.argv[1]); "
    "from claude_bestpractice import gitctx, worktree; "
    "worktree.settle(gitctx.resolve(sys.argv[2]), Path(sys.argv[3]), sys.argv[4], sys.argv[5:])"
)


def _settle_later(ctx: GitContext, tree: Path, url: str, setup: list[str]) -> None:
    """`settle`, in a detached process nobody waits on. Nothing here may cost the gate its answer."""
    library = Path(__file__).resolve().parent.parent
    with contextlib.suppress(OSError):
        subprocess.Popen(
            [sys.executable, "-c", _SETTLE, str(library), str(ctx.worktree_root), str(tree),
             url, *setup],
            cwd=str(tree), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL, start_new_session=True,
        )


def _base_of(ctx: GitContext) -> str:
    """The commit a new tree starts from, when it is not HEAD. "" for HEAD.

    Claude Code cuts its own trees from the remote's default branch — `worktree.baseRef`,
    `"fresh"` by default — and a `WorktreeCreate` hook REPLACES that, so every tree this
    plugin made started from whatever the checkout it was asked from had checked out. The
    main checkout lags the trunk until somebody pulls: `origin/main: fix the crash (#41) |
    local main: init`, and the session sent into a new tree worked without a fix already
    merged — on the tree decision 0019 calls "cut from a trunk that has moved on".

    So the trunk the remote has, as `"fresh"` would, where HEAD is only behind it. HEAD
    itself where the founder set `"head"`, where there is no remote trunk, and where HEAD
    carries commits the trunk does not: cutting past those is how unpushed work silently
    vanishes from a new tree, the cost DESIGN §4.3 names. A subagent isolated from a
    branch in progress keeps that branch.
    """
    from .gitctx import is_ancestor

    if _base_ref_setting(ctx) == "head" or not ctx.head:
        return ""
    trunk = the_trunk(ctx).remote
    return trunk if trunk and is_ancestor(ctx, ctx.head, trunk) else ""


def _base_ref_setting(ctx: GitContext) -> str:
    """`worktree.baseRef` as the founder's settings say it, most specific first. "" for unset.

    The local file from the main checkout, which is where Claude Code keeps it for every
    tree of a repository; the committed one from this tree; then the founder's own.
    """
    for settings in (main_checkout(ctx) / ".claude" / "settings.local.json",
                     ctx.worktree_root / ".claude" / "settings.json",
                     Path.home() / ".claude" / "settings.json"):
        raw = store.read_json(settings, default={})
        chosen = raw.get("worktree") if isinstance(raw, dict) else None
        if isinstance(chosen, dict) and isinstance(chosen.get("baseRef"), str):
            return chosen["baseRef"]
    return ""


# One tree made at a time in a clone (decision 0104). Each `git worktree add` lists the
# clone's trees as it starts, and git reads every listed tree's `commondir` through a `die`
# on an empty file (`get_common_dir_noenv`), while the `add` that makes a tree creates that
# file and fills it in two steps (`write_file`, no rename). Four isolation agents of one
# message read one another's half-made trees — `fatal: failed to read
# .git/worktrees/agent-1/commondir: Success`, exit 128 — in 3 of 60 bursts on a loaded
# container, on git 2.43; git 2.56's source reads and writes it the same way. `git worktree
# list` dies on the same file, so the path is chosen under the lock too: `main_checkout`
# reads an empty listing as "the asking tree is the main one", and a tree asked for from
# inside another would be made inside it.
ADD_LOCK = "worktree-add.lock"

# How long a tree waits for the ones asked for before it in this clone. The WorktreeCreate
# hook has sixty seconds (`hooks.json`) and can say why it failed only while it still runs.
# The tool gate's `provision` has fifteen for everything, and a tool gate out of time lets
# the refused write through, so it gives up sooner and names the command instead.
HOOK_WAIT_SECONDS = 45.0
GATE_WAIT_SECONDS = 5.0


# The commit an agent's tree starts on under lite, holding the session's uncommitted work: the
# trailer finds it again (`carried_on`, `own_tip`), and the identity is the plugin's, as for the
# baseline's commits, so a machine with no identity configured still makes it.
CARRIED_TRAILER = "Carried-by: claude-bestpractice"
_CARRIED_MESSAGE = ("The session's uncommitted work, carried into an agent's tree\n\n"
                    "Its own commits come back with `claude-bp take <branch>`.\n\n")
# The trailer that counts the untracked files named like a secret the commit left out.
NOT_CARRIED = "Not-carried"
_CARRIED_IDENTITY = {
    "GIT_AUTHOR_NAME": "claude-bestpractice", "GIT_AUTHOR_EMAIL": "carried@claude-bestpractice",
    "GIT_COMMITTER_NAME": "claude-bestpractice",
    "GIT_COMMITTER_EMAIL": "carried@claude-bestpractice",
}
# Past these an agent's tree is cut from HEAD as under full: a folder of data nobody ignored would
# hold the WorktreeCreate hook past its sixty seconds, and the agent would not start at all.
CARRY_MOST_FILES = 5_000
CARRY_MOST_BYTES = 256 * 1024 * 1024


def snapshot(root: Path, parent: str, always: bool = False) -> str:
    """A commit on `parent` of the tree at `root` as it is on disk: tracked changes, staged or
    not, and the untracked files its ignore rules let through, save a nested repository and a file
    named like a secret (`_a_secrets_path`), which a commit would carry to wherever the branch
    goes; how many of those is the commit's `Not-carried` trailer.
    "" where the tree holds nothing over HEAD (unless `always`), more than `CARRY_MOST_FILES` or
    `CARRY_MOST_BYTES` untracked, or git would not build it.

    Plumbing: `commit-tree` runs no hook, and `--no-gpg-sign` keeps a signing prompt from
    holding the hook.
    """
    from .gitctx import _object

    env = {**quiet_env(), **_CARRIED_IDENTITY}
    left = _left_out(root, env, always)
    tree = _tree_on_disk(root, parent, env, left) if left is not None else ""
    if not tree or (not always and tree == _object(root, ["rev-parse", "HEAD^{tree}"], env)):
        return ""
    secrets = sum(not name.endswith("/") for name in left)
    told = f"{NOT_CARRIED}: {secrets}\n" if secrets else ""
    return _object(root, ["commit-tree", "--no-gpg-sign", tree, "-p", parent,
                          "-m", _CARRIED_MESSAGE + told + CARRIED_TRAILER], env)


def _left_out(root: Path, env: dict[str, str], always: bool) -> list[str] | None:
    """The untracked paths `snapshot` leaves out, a nested repository's with its trailing `/`, or
    None where it takes none at all: a clean tree (unless `always`), one past the caps, or a status
    git would not give."""
    try:
        listed = subprocess.run(["git", "status", "--porcelain=v1", "-z", "--untracked-files=all"],
                                cwd=str(root), env=env, capture_output=True, timeout=60)
    except (OSError, subprocess.SubprocessError):
        return None
    if listed.returncode != 0 or (not listed.stdout and not always):
        return None
    untracked = [os.fsdecode(entry[3:]) for entry in listed.stdout.split(b"\0")
                 if entry.startswith(b"?? ")]
    if _past_the_carry_caps(root, untracked):
        return None
    return [name for name in untracked if name.endswith("/") or _a_secrets_path(name)]


def _a_secrets_path(name: str) -> bool:
    """Is the untracked file `name` a secret's: its own name by `_secret_named`, or a folder on its
    way by `_secret_by_form` (`.secrets/fuddy_vps`), never by a word alone (2.32.4 reviews)."""
    *folders, own = Path(name).parts
    return _secret_named(own) or any(_secret_by_form(part) for part in folders)


def _past_the_carry_caps(root: Path, untracked: list[str]) -> bool:
    """More untracked files than `snapshot` takes, by count or by size on disk."""
    return len(untracked) > CARRY_MOST_FILES or \
        sum(_apparent_size(root / name) for name in untracked) > CARRY_MOST_BYTES


def _tree_on_disk(root: Path, parent: str, env: dict[str, str], left: list[str]) -> str:
    """The tree object of `root` as `add -A` sees it, `left` aside, or "". In a copy of the
    tree's own index, so only what changed is hashed and the tree's index is never touched."""
    from .gitctx import _object

    with tempfile.TemporaryDirectory() as scratch:
        own = {**env, "GIT_INDEX_FILE": str(Path(scratch) / "index")}
        index = _object(root, ["rev-parse", "--git-path", "index"], env)
        if index and hostos.exists(root / index):
            shutil.copyfile(root / index, own["GIT_INDEX_FILE"])
        elif subprocess.run(["git", "read-tree", parent], cwd=str(root), env=own,
                            capture_output=True, timeout=60).returncode != 0:
            return ""
        added = subprocess.run(["git", "add", "-A", "--", ".",
                                *(f":(exclude,literal){name.rstrip('/')}" for name in left)],
                               cwd=str(root), env=own, capture_output=True, timeout=300)
        return _object(root, ["write-tree"], own) if added.returncode == 0 else ""


def _carried(where: Path, rev: str) -> list[str]:
    """The carried commits on `rev` that HEAD has not, newest first."""
    return _git_lines(where, ["rev-list", "--fixed-strings", f"--grep={CARRIED_TRAILER}",
                              rev, "--not", "HEAD", "--"])


def own_tip(where: Path, rev: str) -> str:
    """`rev`, or its parent where `rev` is a carried commit: the tip of an agent that committed
    nothing on the session's work is that work, which is the session's and not the agent's."""
    return f"{rev}^" if _git_lines(where, ["rev-list", "-n", "1", "--fixed-strings",
                                           f"--grep={CARRIED_TRAILER}", "--no-walk", rev, "--"]) \
        else rev


def carried_line(ctx: GitContext) -> str:
    """What an agent whose tree starts on a carried commit is told of it, or ""."""
    told = _git_lines(ctx.worktree_root, ["log", "-1", "--format=%B", "HEAD", "--"])
    if not ctx.branch or CARRIED_TRAILER not in told:
        return ""
    left = next((line.split(":", 1)[1].strip() for line in told
                 if line.startswith(f"{NOT_CARRIED}:")), "")
    unseen = (f" {left} untracked file(s) named like a secret were not carried: ask the session "
              f"if the work needs one.") if left else ""
    return (f"Your tree starts at {ctx.head[:9]}, a commit of the session's uncommitted work: commit "
            f"your own on top of it. The session takes back only your commits with "
            f"`claude-bp take {ctx.branch}`: say so in your report, never `git merge`.{unseen}")


def take(ctx: GitContext, branch: str) -> tuple[int, str]:
    """Bring an agent's own commits into this tree's files as they are now, uncommitted: (exit
    status, what to say).

    The agent's tree started on `snapshot` of this one (S), and `git merge` refuses the branch
    over every file S holds, since they are this tree's own uncommitted changes. So this tree is
    snapshotted again on S (C), `git merge-tree` merges C with the branch from S, and the
    difference from C to that is applied to the files: what the agent changed and nothing that was
    already here. HEAD and the index stay; a file both sides changed is left with git's markers.
    """
    root = ctx.worktree_root
    found = _carried(root, branch)
    if not found:
        return 1, (f"claude-bestpractice: {branch} carries no work of this tree's: "
                   f"`git merge {branch}` takes it.")
    now = snapshot(root, found[-1], always=True)
    if not now:
        return 1, "claude-bestpractice: git would not take a snapshot of this tree; nothing changed."
    result, conflicted, refused = _merged_with(root, now, branch)
    files, refused = ([], refused) if refused else _applied(root, now, result)
    if refused:
        return 1, f"claude-bestpractice: {refused}; nothing changed."
    took = f"Took {len(files)} file(s) of {branch}'s own commits, uncommitted"
    shown = f": {', '.join(files[:SHOWN_FILES])}" + (" …" if len(files) > SHOWN_FILES else "")
    back = f" This tree before it is commit {now[:12]}: `git checkout {now[:12]} -- <file>` puts one back."
    if conflicted:
        return 1, (f"claude-bestpractice: {took}{shown}. Both sides changed "
                   f"{', '.join(conflicted)}: resolve git's markers there.{back}")
    return 0, f"claude-bestpractice: {took}{shown}.{back}"


def _merged_with(root: Path, now: str, branch: str) -> tuple[str, list[str], str]:
    """(the merged tree, the paths both sides changed, why git could not) of `now` and `branch`."""
    merged = subprocess.run(["git", "merge-tree", "--write-tree", "--name-only", "-z",
                             "--no-messages", now, branch],
                            cwd=str(root), env=quiet_env(), capture_output=True, timeout=300)
    fields = [os.fsdecode(part) for part in merged.stdout.split(b"\0") if part]
    if merged.returncode not in (0, 1) or not fields:
        return "", [], (f"git could not merge {branch}: "
                        f"{merged.stderr.decode(errors='replace').strip()}")
    return fields[0], list(dict.fromkeys(fields[1:])), ""


def _applied(root: Path, now: str, result: str) -> tuple[list[str], str]:
    """(the files changed, why git refused) applying the difference from `now` to `result` to the
    files at `root`, which are `now` unless something wrote since; `git apply` takes all or none."""
    patch = subprocess.run(["git", "diff", "--binary", "--no-renames", "--full-index", now, result],
                           cwd=str(root), env=quiet_env(), capture_output=True, timeout=300)
    if patch.returncode != 0:
        return [], "git could not diff the merge"
    if patch.stdout:
        applied = subprocess.run(["git", "apply", "--whitespace=nowarn", "-"], input=patch.stdout,
                                 cwd=str(root), env=quiet_env(), capture_output=True, timeout=300)
        if applied.returncode != 0:
            return [], (f"the files changed while it was taken, and git refused: "
                        f"{applied.stderr.decode(errors='replace').strip()}")
    return _git_lines(root, ["diff", "--name-only", "--no-renames", now, result]), ""


# How many of the files a take changed it names.
SHOWN_FILES = 12


def make_tree(ctx: GitContext, slug: str, branch: str, requested: str = "",
              wait: float = GATE_WAIT_SECONDS, carry: bool = False) -> tuple[Path | None, str]:
    """Choose a new tree's path and make it there, one at a time in a clone.

    (the path, "") once a tree stands there, a directory already at the path included, so a
    session refused twice is sent to the same place. Otherwise what stopped it, git's own
    words where git refused, and the path when it was chosen. `carry`: the new tree starts on
    `snapshot` of the asking tree, where that holds anything over HEAD.
    """
    try:
        with store.file_lock(store.tier_b(ctx, ADD_LOCK), timeout=wait):
            target = Path(requested) if requested else target_for(ctx, slug)
            # Before the tree exists, so it is never visible as untracked work even for the
            # moment between `git worktree add` and the next status.
            hide(ctx)
            if hostos.is_dir(target):
                return target, ""
            start = snapshot(ctx.worktree_root, "HEAD") if carry and ctx.head else ""
            return target, add_tree(ctx, str(target), branch, start)
    except store.LockTimeout:
        return None, (f"the trees asked for before it in this clone were still being made "
                      f"after {wait:g}s; ask for it again once they are")


def add_tree(ctx: GitContext, absolute: str, branch: str, start: str = "") -> str:
    """`git worktree add`, with the one recoverable failure handled. What git said refusing
    it, or "" once the tree is there. Called under `make_tree`'s lock, never beside it.

    Shared with the `WorktreeCreate` hook rather than written twice: that hook echoed a
    path it had never created — only the path's PARENT was made — so the harness refused
    the agent with "the hook must create the directory before echoing its path", and
    `isolation: "worktree"` could not start at all (#148).

    Cut from `_base_of`, not from wherever HEAD happens to be; from `start` where one is given.
    """
    base = start or _base_of(ctx)
    cut = ["--no-track", "-b", branch, absolute, base] if base else ["-b", branch, absolute]
    made = _worktree_add(ctx, cut)
    if not made:
        return ""
    # A branch of that name already exists is the common one, and it is recoverable:
    # attach a worktree to the branch instead of creating it again.
    attached = _worktree_add(ctx, [absolute, branch])
    if not attached:
        return ""
    return "; ".join(dict.fromkeys((made, attached)))


def _worktree_add(ctx: GitContext, args: list[str]) -> str:
    """One `git worktree add`: "" when it made the tree, else git's last word on why not."""
    proc = subprocess.run(
        ["git", "worktree", "add", *args],
        cwd=str(ctx.worktree_root), capture_output=True,
        encoding="utf-8", errors="surrogateescape", timeout=120,
    )
    if proc.returncode == 0:
        return ""
    said = proc.stderr.strip().splitlines()
    fatal = [line for line in said if line.startswith(("fatal:", "error:"))]
    return (fatal or said or [f"git worktree add exited {proc.returncode}"])[-1]


def permission_advice(ctx: GitContext | None = None, session_id: str = "") -> str:
    """What entering this session's tree costs, where it is outside `.claude/worktrees/`.

    It used to say that `"EnterWorktree"` in the founder's `permissions.allow` ends the
    prompt. Claude Code's worktree docs say it does not: "An `EnterWorktree` permission rule
    or choosing 'don't ask again' doesn't suppress this prompt; only `bypassPermissions` mode
    skips it." So the line now says what does: the gate moves the tree home on the way in
    (`bring_home`), and the session asks nobody.
    """
    from .gitctx import GitError

    if ctx is None:
        return ""
    try:
        standing = own_tree(ctx, session_id)
    except GitError:
        return ""
    if standing is None or _within(standing, home_of(ctx)):
        return ""
    return (
        f"\n`{standing}` is outside .claude/worktrees/, and Claude Code asks the founder before "
        "`EnterWorktree` takes such a path, whatever a hook or permission rule says. "
        "`EnterWorktree` into it has this gate move it there first and name where it went."
    )
