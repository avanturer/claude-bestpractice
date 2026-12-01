"""The safety net a repository's `make ci` should carry, filed as ledger cards.

The founder's plan names it: semgrep and gitleaks, a test that a request with no credentials
gets 401, migration lint with expand/contract, up-down-up on a filled database and a verified
dump, a build with a smoke test of the start, e2e with mobile flows one at a time, and two or
three screenshots for the founder. The plugin writes none of it into the repository: each
piece the repository lacks becomes one card on the ledger, filed once, and a session builds it
under every gate it already meets (decisions 0122, 0143). A piece is proposed where the thing it
guards is in the repository: a web backend, a web or mobile app, a migrations directory. Writing CI into someone's repository from a
hook would be the one change no gate here checks.

What applies and what is present are both read from the tree with no process started: a few
manifests, the Makefile's `ci` and `check` targets with the targets they reach, the pre-commit
config, `package.json` scripts and the CI workflows. Only the 401 piece reads test files, and
only where a web backend makes it apply.
"""

from __future__ import annotations

import os
import re
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from . import manifests, plan, projectfiles, store, testcount
from .gitctx import GitContext

# What the cards are filed under, and what `plan.withdraw_filed` takes them back by.
SOURCE = "safety net"

# Tier B, beside the ledger it guards: the ledger is out of git and lives in the main
# checkout (decision 0018), so a record with the clone's lifetime is the ledger's lifetime. In
# Tier A it would be an untracked file in the founder's tree that a merge can trip on (#219).
FILE = "safety-net.json"

# Set to anything and nothing is proposed. The suite sets it: a fixture with a web backend would
# otherwise take card numbers 0001 onwards before its own, and dozens of tests name them.
OFF_ENV = "CLAUDE_BESTPRACTICE_NO_SAFETY_NET"

# A session start looks at most this often; a piece that newly applies waits a day at most.
LOOK_EVERY_SECONDS = 86_400.0

_MAKE_ROOTS = ("ci", "check")
_WORKFLOWS_READ = 40
_TEST_FILES_READ = 300
_TEST_WALK_ENTRIES = 20_000
_READ_LIMIT = 64_000
# Other people's code and build output, never where the repository keeps its own tests.
_NOT_SEARCHED = frozenset({"node_modules", "venv", "env", "site-packages", "dist", "build",
                           "Pods", "vendor", "__pycache__", "target", "coverage"})

_NODE_BACKEND = frozenset({"express", "fastify", "@nestjs/core", "hono", "koa", "@hapi/hapi"})
_NODE_WEB = frozenset({"next", "react-dom", "vue", "svelte", "@sveltejs/kit", "nuxt",
                       "@angular/core", "astro", "solid-js"})
_NODE_MOBILE = frozenset({"expo", "react-native"})
# A server framework of another language, by the name its manifest lists it under (`manifests`):
# read as a word anywhere in the text, `flask` in a comment or a description was a backend.
_OTHER_BACKEND = frozenset({"fastapi", "django", "flask", "starlette", "litestar", "aiohttp", "sanic",
                            "rails", "sinatra", "github.com/gin-gonic/gin", "github.com/labstack/echo",
                            "github.com/go-chi/chi", "github.com/gofiber/fiber"})

_UNAUTHENTICATED = re.compile(r"(?i)unauth|no[ _-]?token|without[ _-]?(?:auth|token|credential)|"
                              r"anonymous|not[ _-]?authenticated|missing[ _-]?(?:auth|token)|"
                              r"no[ _-]?(?:auth|credential)")
_STATUS_401 = re.compile(r"\b401\b")


@dataclass(frozen=True)
class Shape:
    """What the repository is, as far as the pieces care."""

    web_backend: bool = False
    web_frontend: bool = False
    mobile: bool = False
    migrations: bool = False

    @property
    def ships(self) -> bool:
        """A server, a website or an app: code that takes input and runs somewhere else."""
        return self.web_backend or self.web_frontend or self.mobile


@dataclass(frozen=True)
class Piece:
    """One part of the net. `markers` all found in the CI's text mean it is there; a piece with
    none is looked for in the repository's tests instead."""

    id: str
    title: str
    body: str
    done_when: str
    applies: Callable[[Shape], bool]
    markers: tuple[str, ...] = ()


@dataclass(frozen=True)
class Row:
    piece: Piece
    applies: bool
    present: bool


_VERIFY = "Verify it in `make ci` itself: "

PIECES: tuple[Piece, ...] = (
    Piece(
        "semgrep", "Safety net: semgrep static analysis in make ci",
        "Add a `semgrep scan --config p/default --error --metrics=off` step to `make ci` over the "
        "repository's own code, its version pinned where CI installs it, with a `.semgrepignore` "
        "for vendored and generated paths. A finding fails the target; a false positive is "
        "answered with `# nosemgrep: <rule-id>` and the reason on that line, never by dropping "
        "the rule. " + _VERIFY + "a scratch branch with a known-bad line (a shell command built "
        "from input) fails it naming the rule, and passes once the line goes.",
        "`make ci` runs semgrep and fails on a finding",
        lambda shape: shape.ships, (r"\bsemgrep\b",)),
    Piece(
        "gitleaks", "Safety net: gitleaks secret scan in make ci",
        "Add `gitleaks git --redact --exit-code 1` to `make ci` over the history (`gitleaks "
        "detect --redact` before 8.19), and the gitleaks pre-commit hook for what is about to be "
        "committed. Test fixtures go in a `.gitleaks.toml` allowlist, each entry saying why. "
        + _VERIFY + "a throwaway commit holding a fake key of a real provider's shape fails it, "
        "and dropping that commit passes it.",
        "`make ci` runs gitleaks over the history and fails on a secret",
        lambda shape: shape.ships, (r"\b(?:gitleaks|trufflehog)\b",)),
    Piece(
        "unauthenticated-401", "Safety net: every API route answers 401 without credentials",
        "A test `make ci` runs that calls every route of the API with no credentials and asserts "
        "401. The routes come from the app itself (FastAPI `app.routes`, Django `get_resolver()`, "
        "Flask `app.url_map`, Express's router stack), so a route added tomorrow is covered the "
        "day it lands; public routes (health, login, signature-checked webhooks) are an explicit "
        "allowlist, each saying why. " + _VERIFY + "a new route without the auth dependency fails "
        "the test, naming the route.",
        "a test in `make ci` calls each non-public route without a token and expects 401",
        lambda shape: shape.web_backend),
    Piece(
        "migrations", "Safety net: migration lint and an up-down-up round trip in make ci",
        "Four steps in `make ci`. (1) A migration linter on every new migration (squawk for "
        "Postgres SQL, django-migration-linter, strong_migrations, `atlas migrate lint`), failing "
        "on a lock-taking or destructive step. (2) Expand/contract: a column or table is renamed "
        "or removed only in a migration after the release that stopped reading it, never in one "
        "step; the linter or a test refuses a drop of what the current code still uses. (3) A "
        "round trip on a filled database: seed realistic rows, migrate up, down, up again "
        "(`alembic upgrade head && alembic downgrade -1 && alembic upgrade head` or the "
        "framework's own) and assert the rows survive. (4) A verified dump: dump the filled "
        "database, restore it into a fresh one and compare row counts, so the backup is known "
        "to restore. " + _VERIFY + "a migration dropping a column the code reads fails it.",
        "`make ci` lints migrations and runs up, down, up on a seeded database",
        lambda shape: shape.migrations,
        (r"\b(?:squawk|django-migration-linter|lintmigrations|strong_migrations|migrate lint)\b",
         r"\b(?:downgrade|rollback|migrate\s+down)\b|--reverse")),
    Piece(
        "smoke", "Safety net: build and smoke-test the start in make ci",
        "Build what is shipped (the image, bundle, wheel or binary) and start it the way "
        "production does, then a `smoke` target against the running thing: the process stays "
        "up, its health endpoint or main command answers within a timeout, and it is stopped "
        "afterwards. " + _VERIFY + "a start that cannot (a required variable unset) fails it "
        "at the smoke step.",
        "`make ci` builds the app, starts it and checks it answers",
        lambda shape: shape.web_backend, (r"\bsmoke",)),
    Piece(
        "web-e2e", "Safety net: browser e2e of the main flow in make ci",
        "Playwright (or Cypress) in `make ci` against the built web app started locally: "
        "sign-in and the one flow the product exists for, headless, retries off, a trace kept "
        "on failure. " + _VERIFY + "breaking the main flow's button fails it in the e2e step.",
        "`make ci` runs browser e2e tests of the main flow",
        lambda shape: shape.web_frontend, (r"\b(?:playwright|cypress)\b",)),
    Piece(
        "mobile-e2e", "Safety net: mobile e2e flows in make ci",
        "Maestro (or Detox) flows in `make ci` on a release build: sign-in and the main flow, "
        "on ONE emulator or simulator, the flows one at a time, since every emulator shares one "
        "machine's memory with every other session's; the emulator is shut down when the run "
        "ends. " + _VERIFY + "breaking the main flow fails it, naming the flow.",
        "`make ci` runs the mobile e2e flows one at a time on one emulator",
        lambda shape: shape.mobile, (r"\b(?:maestro|detox)\b",)),
    Piece(
        "screenshots", "Safety net: two or three screenshots for the founder from make ci",
        "The e2e run in `make ci` saves two or three screenshots of the key screens (Playwright "
        "`page.screenshot`, Maestro `takeScreenshot`), named after the screen, to a fixed path "
        "such as `artifacts/screenshots/` and as the CI run's artifacts, and the session that ran "
        "it shows them to the founder. Not a visual diff suite: the point is that the founder "
        "sees what ships without opening the app. " + _VERIFY + "after a run the files exist "
        "and are not blank.",
        "`make ci` leaves 2-3 screenshots of the key screens for the founder",
        lambda shape: shape.web_frontend or shape.mobile, (r"screenshot",)),
)


def _read(path: Path) -> str:
    try:
        with path.open(encoding="utf-8", errors="replace") as handle:
            return handle.read(_READ_LIMIT)
    except OSError:
        return ""


def _package(where: Path) -> dict:
    """`package.json` in `where`, {} when there is none or it does not parse."""
    data = store.read_json(where / "package.json", default={})
    return data if isinstance(data, dict) else {}


def shape(root: Path) -> Shape:
    """Read per manifest, so an Expo app's `react-dom` is not taken for a website while a
    monorepo's web app beside it still is. The directories and the migration walk are
    `projectfiles`', the ones the migration gate and the freeze read."""
    backend = frontend = mobile = False
    for where in projectfiles.project_dirs(root):
        listed = manifests.dependencies(where)
        deps = {name for name, manifest in listed.items() if manifest == "package.json"}
        backend = backend or bool(deps & _NODE_BACKEND) or bool(set(listed) & _OTHER_BACKEND)
        mobile = mobile or bool(deps & _NODE_MOBILE)
        frontend = frontend or bool(deps & _NODE_WEB and not deps & _NODE_MOBILE)
    migrations = bool(projectfiles.migration_dirs(root))
    return Shape(web_backend=backend, web_frontend=frontend, mobile=mobile, migrations=migrations)


_RULE = re.compile(r"^(?P<targets>[A-Za-z0-9_.%/-]+(?:[ \t]+[A-Za-z0-9_.%/-]+)*)[ \t]*::?(?!=)"
                   r"(?P<prereqs>[^;=]*)")


def _targets(text: str) -> dict[str, tuple[list[str], list[str]]]:
    """Each Makefile target: (its prerequisites, its recipe lines). A blank or comment line
    keeps the recipe going, as make reads it; any other line ends it."""
    found: dict[str, tuple[list[str], list[str]]] = {}
    current: list[str] = []
    for line in text.splitlines():
        if line.startswith("\t"):
            for name in current:
                found[name][1].append(line.strip())
            continue
        rule = _RULE.match(line)
        if rule:
            current = rule["targets"].split()
            for name in current:
                found.setdefault(name, ([], []))[0].extend(rule["prereqs"].split())
        elif line.strip() and not line.lstrip().startswith("#"):
            current = []
    return found


def _make_text(root: Path) -> str | None:
    """The recipes `make ci` (or `make check`) runs: its own and every target it reaches by a
    prerequisite or a `$(MAKE) <target>` in a recipe. None where the Makefile has neither
    target. A target nothing calls is not the CI's."""
    targets = _targets(_read(root / "Makefile"))
    queue = [name for name in _MAKE_ROOTS if name in targets]
    if not queue:
        return None
    seen: set[str] = set()
    recipes: list[str] = []
    while queue:
        name = queue.pop()
        if name in seen:
            continue
        seen.add(name)
        prereqs, recipe = targets[name]
        recipes += recipe
        called = [word for line in recipe for word in line.split()]
        queue += [word for word in prereqs + called if word in targets]
    return "\n".join(recipes)


# `npm run lint`, `yarn e2e`, `pnpm test`: the script a recipe or another script runs.
_SCRIPT_RUN = re.compile(r"\b(?:npm|pnpm|yarn|bun)\s+(?:run(?:-script)?\s+)?([\w:.-]+)")


def _scripts(root: Path) -> dict[str, list[str]]:
    """Every `package.json` script in the project's directories, by name."""
    found: dict[str, list[str]] = {}
    for where in projectfiles.project_dirs(root):
        scripts = _package(where).get("scripts")
        for name, value in (scripts.items() if isinstance(scripts, dict) else ()):
            found.setdefault(str(name), []).append(str(value))
    return found


def _scripts_run(text: str, scripts: dict[str, list[str]]) -> list[str]:
    """The scripts `text` runs, and the ones those run in turn."""
    queue, seen, out = _SCRIPT_RUN.findall(text), set(), []
    while queue:
        name = queue.pop()
        if name in seen:
            continue
        seen.add(name)
        for value in scripts.get(name, []):
            out.append(value)
            queue += _SCRIPT_RUN.findall(value)
    return out


def _anywhere(root: Path) -> list[str]:
    """Every CI a repository with no `make ci` may have: the workflows, GitLab's, pre-commit and
    every `package.json` script."""
    workflows = root / ".github" / "workflows"
    try:
        found = sorted(workflows.glob("*.y*ml"))[:_WORKFLOWS_READ]
    except OSError:
        found = []
    chunks = [_read(path) for path in found]
    chunks += [_read(root / ".gitlab-ci.yml"), _read(root / ".pre-commit-config.yaml")]
    return chunks + [value for values in _scripts(root).values() for value in values]


def ci_text(root: Path) -> str:
    """What the repository's CI runs, as lower-case text. Where the Makefile has `ci` or
    `check`, only what those reach: the founder asked for the net in `make ci`, the gate the
    pre-push hook runs, and a workflow alone does not count. One product's gitleaks lived only
    in a GitHub workflow while its Actions were off. With no such target, any CI it has."""
    made = _make_text(root)
    if made is None:
        return "\n".join(_anywhere(root)).lower()
    chunks = [made, *_scripts_run(made, _scripts(root))]
    if "pre-commit" in made:
        chunks.append(_read(root / ".pre-commit-config.yaml"))
    return "\n".join(chunks).lower()


def _test_files(root: Path) -> list[Path]:
    """The repository's test files (`testcount.a_test_path`), from a walk bounded in entries,
    outside other people's code."""
    out: list[Path] = []
    budget = _TEST_WALK_ENTRIES
    for where, dirs, files in os.walk(root):
        dirs[:] = [name for name in dirs if not name.startswith(".") and name not in _NOT_SEARCHED]
        budget -= len(dirs) + len(files)
        out += [path for path in (Path(where) / name for name in files)
                if testcount.a_test_path(path.relative_to(root).as_posix(), root, support=False)]
        if budget < 0 or len(out) >= _TEST_FILES_READ:
            break
    return out[:_TEST_FILES_READ]


def has_unauthenticated_test(root: Path) -> bool:
    """A test file that both says 401 and names a request made without credentials."""
    for path in _test_files(root):
        text = _read(path)
        if _STATUS_401.search(text) and _UNAUTHENTICATED.search(text):
            return True
    return False


def survey(ctx: GitContext) -> list[Row]:
    """Each piece, whether it applies here, and whether the CI already has it. Presence is only
    looked for where the piece applies."""
    root = ctx.worktree_root
    found = shape(root)
    text = ci_text(root)
    rows = []
    for piece in PIECES:
        applies = piece.applies(found)
        if not applies:
            present = False
        elif piece.markers:
            present = all(re.search(marker, text) for marker in piece.markers)
        else:
            present = has_unauthenticated_test(root)
        rows.append(Row(piece, applies, present))
    return rows


def on_ledger(ctx: GitContext, piece: Piece) -> str:
    """The id of the card filed for `piece` in any state, withdrawn included, or "". By its file
    name, so nothing is read: the cards are filed in the main checkout and stay there."""
    name = plan.slug(piece.title)
    for state in (*plan.STATES, plan.WITHDRAWN):
        for path in plan.plan_dir(ctx, state).glob(f"[0-9][0-9][0-9][0-9]-{name}.md"):
            return path.name.split("-", 1)[0]
    return ""


def _due(record: object, now: float) -> bool:
    checked = record.get("checked_at") if isinstance(record, dict) else None
    return not isinstance(checked, (int, float)) or now - checked >= LOOK_EVERY_SECONDS


def _file(ctx: GitContext, rows: list[Row], proposed: dict) -> list[tuple[Piece, plan.Task]]:
    """A card for each piece that applies, is missing and was never proposed. One already on the
    ledger, in any state, is recorded rather than filed again."""
    added = []
    for row in rows:
        if not row.applies or row.present or row.piece.id in proposed:
            continue
        existing = on_ledger(ctx, row.piece)
        if existing:
            proposed[row.piece.id] = existing
            continue
        task = plan.add(ctx, row.piece.title, body=row.piece.body, paths=["Makefile"],
                        done_when=row.piece.done_when, source=SOURCE)
        proposed[row.piece.id] = task.id
        added.append((row.piece, task))
    return added


def propose(ctx: GitContext, now: float | None = None) -> list[tuple[Piece, plan.Task]]:
    """File the cards for what `make ci` lacks, at most once a day: the pieces and the cards filed
    now. A piece is proposed once per clone, and only where what it guards is in the repository;
    a card withdrawn or finished is never filed again, and a piece the repository adds by itself
    is simply present. Switched off, nothing is read or written."""
    if os.environ.get(OFF_ENV):
        return []
    now = time.time() if now is None else now
    path = store.tier_b(ctx, FILE)
    if not _due(store.read_json(path, default={}), now):
        return []
    # Claimed under the lock before the look, so sessions starting together look once.
    with store.guarded_json(path, default={}) as box:
        record = box[0] if isinstance(box[0], dict) else {}
        if not _due(record, now):
            return []
        proposed = record.get("proposed") if isinstance(record.get("proposed"), dict) else {}
        added = _file(ctx, survey(ctx), proposed)
        box[0] = {**record, "checked_at": now, "proposed": proposed}
    return added


def line(ctx: GitContext) -> str:
    """The session-start line on the one start that filed cards, "" on every other."""
    added = propose(ctx)
    if not added:
        return ""
    named = ", ".join(f"{task.id} {piece.id}" for piece, task in added)
    return (f"\nadded {len(added)} safety-net card(s) for what `make ci` lacks: "
            f"{named}. `claude-bp safetynet` lists every piece.")


# Where a full run of the suite starts to cost a card: CPU-seconds of the gate's own pytest run over
# a clean tree, and a card for each doubling past it (300, 600, 1200, ...), each filed once.
DIET_FROM = 300.0
DIET_SOURCE = "test diet"
# How many of the heaviest files a diet card names.
DIET_FILES = 10


def test_diet(ctx: GitContext, cpu_seconds: float, files: dict[str, float], parallel: bool) -> str:
    """File the card for the step a heavy suite has reached: the id of the card filed now, or "".

    Asked by the Stop gate after its own full pytest run over a clean tree, with the CPU-seconds
    the run spent, the seconds each test file took (its report's `file=`), and whether the
    project declares xdist's `-n`. Past `DIET_FROM` the step is the largest of 300, 600, 1200, ...
    at or under it, named in the title within the six words its file is named by, so a card for
    that step anywhere on the ledger, done and withdrawn included (`on_ledger`), is found by its
    file name and never filed again; nothing else is kept (decision 0159). The body names the
    total, the heaviest files first, and `-n` where the project declares none.
    """
    if os.environ.get(OFF_ENV) or cpu_seconds < DIET_FROM:
        return ""
    step = DIET_FROM
    while step * 2 <= cpu_seconds:
        step *= 2
    piece = Piece(f"test-diet-{int(step)}", f"Test diet: {int(step)} CPU-seconds per full run",
                  "", "", lambda _shape: True)
    if on_ledger(ctx, piece):
        return ""
    heaviest = sorted(files.items(), key=lambda item: (-item[1], item[0]))[:DIET_FILES]
    lines = [f"A full run of the suite took {cpu_seconds:.0f} CPU-seconds on the Stop gate's own "
             f"pytest, past the {int(step)} this card is for. Every Stop after a commit and every "
             "push pays it.", ""]
    if heaviest:
        lines += ["The heaviest test files, by the seconds their tests took:"]
        lines += [f"- {rel}: {seconds:.1f}s" for rel, seconds in heaviest]
        lines.append("")
    lines.append("Make the slowest tests cheaper where a cheaper level shows the same thing, and "
                 "delete the ones another test already answers for.")
    if not parallel:
        lines.append("The project declares no `-n`: with pytest-xdist installed, `addopts = -n auto` "
                     "in its pytest configuration runs the suite on the CPUs the gate allows.")
    task = plan.add(ctx, piece.title, body="\n".join(lines),
                    paths=[rel for rel, _ in heaviest[:3]],
                    done_when=f"a full run of the suite spends under {int(step)} CPU-seconds, or "
                              "the card says why it cannot",
                    source=DIET_SOURCE)
    return task.id


def report(ctx: GitContext) -> list[str]:
    """`claude-bp safetynet`: each piece, whether it applies, whether the CI has it, its card."""
    proposed = store.read_json(store.tier_b(ctx, FILE), default={})
    proposed = proposed.get("proposed") if isinstance(proposed, dict) else None
    proposed = proposed if isinstance(proposed, dict) else {}
    rows = survey(ctx)
    width = max(len(piece.id) for piece in PIECES)
    out = ["safety net for `make ci` (a piece applies where what it guards is here)"]
    for row in rows:
        card = proposed.get(row.piece.id) or on_ledger(ctx, row.piece)
        said = ("present" if row.present else "missing") if row.applies else "does not apply"
        out.append(f"  {row.piece.id:<{width}}  {said:<14}  {f'card {card}' if card else ''}".rstrip())
    return out
