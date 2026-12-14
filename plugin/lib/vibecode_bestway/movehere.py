"""`vbw move-here`: a tree's committed state from its 3.x names to this plugin's, staged.

A clone 3.x left keeps its Tier A in `.claude/<formerly.STATE_DIRNAME>/` and its project settings
keyed by the old plugin ids. Both are files the founder commits, which no repair rewrites: every
session start names this command (`start_line`) while the tree holds either, and the session runs
it in its own tree and ships the result in a pull request. What git never held there (the ledger)
moves with the folder and stays out of git.
"""

from __future__ import annotations

import json
import subprocess
from collections.abc import Callable
from pathlib import Path

from . import MARKETPLACE, PLUGIN, formerly, hostos, store
from .gitctx import GitContext, quiet_env

COMMAND = "vbw move-here"
OLD_TIER_A = f".claude/{formerly.STATE_DIRNAME}"
SETTINGS = ".claude/settings.json"
REPOSITORY = "avanturer/vibecode-bestway"
# The fields of a marketplace source that name its repository.
_SOURCE_FIELDS = ("repo", "url")


def new_id(key: str) -> str:
    """`key` under this marketplace: any name this plugin had at the old marketplace is
    `PLUGIN@MARKETPLACE`, another plugin of the old marketplace `<name>@MARKETPLACE`; any other
    key as it is."""
    name, at, marketplace = key.rpartition("@")
    if not at or marketplace != formerly.MARKETPLACE:
        return key
    return f"{PLUGIN if name in (*formerly.PLUGINS, PLUGIN) else name}@{MARKETPLACE}"


def _rekeyed(values: dict, rename: Callable[[str], str]) -> dict:
    """`values` in their order with each key renamed; where the new key is already there, its own
    value is kept."""
    out = {}
    for key, value in values.items():
        new = rename(key)
        if new != key and new in values:
            continue
        out[new] = value
    return out


def _switches(values: dict) -> dict:
    """`enabledPlugins` under the new ids: a plugin switched off under any id that becomes this one
    stays off, as `config.PLUGIN_KEYS` reads it, over a `true` an install wrote under the new id."""
    out = _rekeyed(values, new_id)
    for key, value in values.items():
        if value is False:
            out[new_id(key)] = False
    return out


def _new_source(entry: object) -> object:
    """A marketplace entry with its source pointed at the renamed repository; any other value kept."""
    if not isinstance(entry, dict) or not isinstance(entry.get("source"), dict):
        return entry
    source = {key: value.replace(formerly.REPOSITORY, REPOSITORY)
              if key in _SOURCE_FIELDS and isinstance(value, str) else value
              for key, value in entry["source"].items()}
    return {**entry, "source": source}


def moved_settings(settings: dict) -> dict:
    """Project settings with every plugin id and the marketplace under the new names, every value
    and every other key kept."""
    out = dict(settings)
    if isinstance(out.get("enabledPlugins"), dict):
        out["enabledPlugins"] = _switches(out["enabledPlugins"])
    if isinstance(out.get("pluginConfigs"), dict):
        out["pluginConfigs"] = _rekeyed(out["pluginConfigs"], new_id)
    markets = out.get("extraKnownMarketplaces")
    if isinstance(markets, dict):
        markets = _rekeyed(markets, lambda key: MARKETPLACE if key == formerly.MARKETPLACE else key)
        if MARKETPLACE in markets:
            markets[MARKETPLACE] = _new_source(markets[MARKETPLACE])
        out["extraKnownMarketplaces"] = markets
    return out


def _read_settings(root: Path) -> dict | None:
    """The tree's project settings, or None where there are none or they do not parse."""
    try:
        settings = json.loads((root / SETTINGS).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return settings if isinstance(settings, dict) else None


def _git(ctx: GitContext, *args: str, stdin: str | None = None) -> subprocess.CompletedProcess:
    return subprocess.run(["git", *args], cwd=str(ctx.worktree_root), env=quiet_env(), input=stdin,
                          capture_output=True, encoding="utf-8", errors="surrogateescape", timeout=60)


def _tracked(ctx: GitContext) -> list[tuple[str, str, str, str]]:
    """Each index entry under the old folder: (mode, object, stage, path)."""
    out = _git(ctx, "ls-files", "-s", "-z", "--", OLD_TIER_A).stdout
    entries = []
    for record in filter(None, out.split("\0")):
        head, _, path = record.partition("\t")
        mode, obj, stage = head.split()
        entries.append((mode, obj, stage, path))
    return entries


def _old_folder(ctx: GitContext) -> bool:
    """Whether the tree keeps the old folder for this command to move: one git tracks, or the only
    one there is. Untracked files beside a committed new folder are the start's to carry."""
    root = ctx.worktree_root
    return hostos.is_dir(root / OLD_TIER_A) and (
        not hostos.is_dir(root / store.TIER_A_DIRNAME) or bool(_tracked(ctx)))


def _old_settings(root: Path) -> bool:
    settings = _read_settings(root)
    return settings is not None and moved_settings(settings) != settings


def start_line(ctx: GitContext) -> str:
    """One line at a session's start while this tree keeps a 3.x name: what does, and the command
    that moves it; "" once nothing does, or where git cannot say."""
    try:
        what = [f"`{OLD_TIER_A}/`"] if _old_folder(ctx) else []
        if _old_settings(ctx.worktree_root):
            what.append(f"the plugin ids in `{SETTINGS}`")
    except (OSError, ValueError, subprocess.SubprocessError):
        return ""
    if not what:
        return ""
    return (f"\nThis tree keeps {' and '.join(what)} under the plugin's names before 4.0.0. In your own "
            f"worktree, not the main checkout: `{COMMAND}`, then commit it in your next pull request.")


def _clashes(old: Path, new: Path) -> list[str]:
    """The files both folders hold with different bytes, by path under them."""
    if not hostos.is_dir(new):
        return []
    clashing = []
    for path in store.files_under(old):
        twin = new / path.relative_to(old)
        try:
            if hostos.exists(twin) and twin.read_bytes() != path.read_bytes():
                clashing.append(path.relative_to(old).as_posix())
        except OSError:
            clashing.append(path.relative_to(old).as_posix())
    return clashing


def _move_files(old: Path, new: Path) -> None:
    """Every file under `old`, tracked or not, to the same place under `new`; then `old` goes.
    A file `new` already holds, the same bytes (`_clashes`), stays as it is."""
    if not hostos.exists(new):
        new.parent.mkdir(parents=True, exist_ok=True)
        hostos.replace(old, new)
        return
    for path in list(store.files_under(old)):
        twin = new / path.relative_to(old)
        if hostos.exists(twin):
            hostos.unlink(path)
            continue
        twin.parent.mkdir(parents=True, exist_ok=True)
        hostos.replace(path, twin)
    hostos.remove_tree(old, ignore_errors=False)


def _restage(ctx: GitContext, entries: list[tuple[str, str, str, str]]) -> bool:
    """The index entries under the old folder moved to the new one, each with the object it had, as
    `git mv` moves them: a change not staged before stays unstaged."""
    lines = []
    for mode, obj, _, path in entries:
        lines.append(f"0 {'0' * len(obj)}\t{path}")
        lines.append(f"{mode} {obj} 0\t{store.TIER_A_DIRNAME}{path[len(OLD_TIER_A):]}")
    stdin = "".join(line + "\0" for line in lines)
    return _git(ctx, "update-index", "-z", "--index-info", stdin=stdin).returncode == 0


def _move_folder(ctx: GitContext) -> tuple[int, str]:
    root = ctx.worktree_root
    old, new = root / OLD_TIER_A, root / store.TIER_A_DIRNAME
    clashing = _clashes(old, new)
    if clashing:
        return 1, (f"{OLD_TIER_A}/ and {store.TIER_A_DIRNAME}/ both hold {', '.join(clashing[:5])}, with "
                   f"different contents. Keep the copy you mean, remove the other, then run `{COMMAND}` "
                   "again. Nothing was moved.")
    entries = _tracked(ctx)
    if any(stage != "0" for _, _, stage, _ in entries):
        return 1, f"{OLD_TIER_A}/ has unmerged files: finish that merge first. Nothing was moved."
    try:
        _move_files(old, new)
    except OSError as exc:
        return 1, (f"{OLD_TIER_A}/ could not be moved ({exc}); a file in it may be open in another "
                   f"program. Close it and run `{COMMAND}` again.")
    if entries and not _restage(ctx, entries):
        return 1, (f"moved {OLD_TIER_A}/ to {store.TIER_A_DIRNAME}/, but git would not stage it: "
                   f"`git add -A {OLD_TIER_A} {store.TIER_A_DIRNAME}` after checking what is new there.")
    from . import worktree

    worktree.hide(ctx)
    return 0, f"moved {OLD_TIER_A}/ to {store.TIER_A_DIRNAME}/: {len(entries)} tracked file(s), staged"


def _move_settings(ctx: GitContext) -> tuple[int, str]:
    root = ctx.worktree_root
    settings = _read_settings(root)
    if settings is None:
        return 0, ""
    moved = moved_settings(settings)
    if moved == settings:
        return 0, ""
    try:
        store.atomic_write(root / SETTINGS, json.dumps(moved, indent=2, ensure_ascii=False) + "\n", mode=0o644)
    except OSError as exc:
        return 1, f"{SETTINGS} could not be written: {exc}"
    if not _git(ctx, "ls-files", "--", SETTINGS).stdout.strip():
        return 0, f"re-keyed {SETTINGS} to vibecode-bestway (git does not track it)"
    if _git(ctx, "add", "--", SETTINGS).returncode != 0:
        return 1, f"re-keyed {SETTINGS}, but git would not stage it: `git add {SETTINGS}`"
    return 0, f"re-keyed {SETTINGS} to vibecode-bestway, staged"


def move(ctx: GitContext) -> tuple[int, str]:
    """Move this tree's old Tier A folder and re-key its project settings, staging both. Returns
    (exit code, what was done)."""
    said, code = [], 0
    if _old_folder(ctx):
        code, line = _move_folder(ctx)
        said.append(line)
        if code:
            return code, "\n".join(said)
    code, line = _move_settings(ctx)
    said += [line] if line else []
    if not said:
        return 0, "nothing to move here: this tree keeps no name from before 4.0.0."
    if not code:
        said.append("Commit it in your next pull request.")
    return code, "\n".join(said)
