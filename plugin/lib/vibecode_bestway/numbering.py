"""The next number of a numbered record, from one counter per kind in the git common dir.

Decisions and attempts are committed per branch and named `<NNNN>-<slug>.md`. Each tree took
the highest number it could see plus one, so two trees writing at once took the same number,
and every merge of parallel work renumbered (decision 0143). The counter is Tier B, shared by
every tree of the clone, and read and advanced under its lock, so two trees asking at once get
two numbers. It is seeded, and kept ahead, by what is on disk in every tree and on the trunk:
a record written by hand, or merged from another clone, is never numbered over.
"""

from __future__ import annotations

from .gitctx import GitContext


def next_number(ctx: GitContext, series: str, *rel_dirs: str) -> int:
    """A number no tree of this clone, the trunk nor this counter has handed out for `series`,
    whose records live in `rel_dirs` of every tree.

    Raises `GitError` when git cannot list the trees: this tree's records alone are the
    collision the counter exists to prevent (decision 0105).
    """
    from . import store

    seen = max((highest_seen(ctx, rel_dir) for rel_dir in rel_dirs), default=0)
    with store.guarded_json(store.tier_b(ctx, f"numbers-{series}.json"), default={}) as box:
        held = box[0].get("last") if isinstance(box[0], dict) else None
        number = max(held if isinstance(held, int) else 0, seen) + 1
        box[0] = {"last": number}
    return number


def highest_seen(ctx: GitContext, rel_dir: str) -> int:
    """The highest `NNNN-` number in `rel_dir` of every tree of the clone and of the trunk."""
    from . import gitpolicy

    names = on_the_trunk(ctx, rel_dir)
    for root in gitpolicy.working_trees(ctx):
        names += [path.name for path in (root / rel_dir).glob("[0-9][0-9][0-9][0-9]-*")]
    return max((int(name[:4]) for name in names if name[:4].isdigit()), default=0)


def on_the_trunk(ctx: GitContext, rel_dir: str) -> list[str]:
    """The file names in `rel_dir` on the trunk as this clone last fetched it. A tree cut before
    a sibling's record merged sees none of it on disk."""
    from .gitctx import _status
    from .gitctx import trunk as the_trunk

    trunk = the_trunk(ctx).remote
    if not trunk:
        return []
    code, listed = _status(["ls-tree", "--name-only", f"{trunk}:{rel_dir}"], ctx.worktree_root)
    return listed.splitlines() if code == 0 else []
