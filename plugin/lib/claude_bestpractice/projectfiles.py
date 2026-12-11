"""Where a project keeps its own files: its directories, and the ones holding its migrations.

What reads the repository's shape reads it here, so two readers cannot disagree about what the
project is: the write-time migration gate in `pre-tool` and the merge gate by
`is_migration_path`, the safety net and the freeze by `project_dirs` and `migration_dirs`;
`MIGRATION_DIR` is read here alone, by `MIGRATION_PATH`. Nothing here starts a process.
"""

from __future__ import annotations

import os
import re
from pathlib import Path

from . import hostos

# A prefix match against `migrations/` missed fuddy's backend/src/fuddy/db/migrations/, so the
# gate never saw a path it was there for.
MIGRATION_DIR_NAMES = ("migrations", "migration", "migrate", "drizzle")
MIGRATION_DIR = "(?:" + "|".join(MIGRATION_DIR_NAMES) + "|alembic/versions)"
MIGRATION_PATH = re.compile(rf"(?:^|/){MIGRATION_DIR}/")


def is_migration_path(rel: str) -> bool:
    """Whether `rel`, relative to the tree, is a migration file. Windows spells `str(Path)` with
    backslashes, which a `/` pattern never matched."""
    return bool(MIGRATION_PATH.search(rel.replace("\\", "/")))


# Directories that hold someone else's code, the build's output or code that is not the
# product, never the project's own migrations or manifests. Hidden directories are skipped too,
# which keeps `.git` and every sibling worktree under `.claude/worktrees/` out of the walk.
_NOT_THE_PROJECT = frozenset({
    "node_modules", "venv", "env", "site-packages", "dist", "build", "Pods", "vendor",
    "__pycache__", "target", "coverage",
    "tests", "test", "fixtures", "examples", "example", "samples", "docs", "tmp",
    "third_party", "deps", "_build", "experiments",
})
# Bounds on the walk for nested migration directories, counted in directory entries: a data
# directory of a million files under a cap counted in directories cost seconds.
_WALK_DEPTH = 6
_WALK_ENTRIES = 30_000
# The workspace level of a monorepo, apps/<name>/: read for manifests.
_GRANDCHILDREN = 80


def project_dirs(root: Path) -> list[Path]:
    """The root and the directories two levels under it that can hold a project's own files.

    A monorepo keeps its manifests at backend/pyproject.toml and mobile/package.json, or at
    apps/<name>/package.json, which a root-only look never read. The second level is capped at
    `_GRANDCHILDREN`.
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
                  and not hostos.is_symlink(where / name))
    return dirs, len(names) + len(files)


def _is_migration_dir(path: Path) -> bool:
    return path.name in MIGRATION_DIR_NAMES or (path.name == "versions" and path.parent.name == "alembic")


def migration_dirs(root: Path) -> list[Path]:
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
