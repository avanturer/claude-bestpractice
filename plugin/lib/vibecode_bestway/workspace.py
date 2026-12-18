"""User-selected Codex workspaces. Keep a path, never a copy of the instructions."""

from __future__ import annotations

import json
import re
from pathlib import Path

from . import codexinstall, hookio, hostos, store


def registry() -> Path:
    return codexinstall.data_dir() / "workspaces.txt"


def expanded(line: str) -> str:
    """Resolve the home prefixes for the shell write check without evaluating a shell."""
    homes = {"HOME": str(Path.home()), "CODEX_HOME": str(codexinstall.codex_home())}
    return re.sub(r"\$(?:\{(CODEX_HOME|HOME)\}|(CODEX_HOME|HOME)\b)|(?<!\S)~(?=/)",
                  lambda m: homes[m[1] or m[2] or "HOME"], line)


def _roots() -> set[Path]:
    try:
        lines = registry().read_text(encoding="utf-8").splitlines()
    except FileNotFoundError:
        return set()
    return {Path(line) for line in lines if line and Path(line).is_absolute()}


def rules(root: Path) -> Path | None:
    if hostos.resolve(root) != root:
        return None
    for name in ("AGENTS.override.md", "AGENTS.md"):
        path = root / name
        if hostos.is_symlink(path):
            return None
        if hostos.is_file(path):
            with path.open("rb") as stream:
                if any(line.strip() for line in stream):
                    return path
    return None


def bind(common: Path, folder: str) -> Path:
    root = hostos.resolve(Path(folder).expanduser())
    if not common.is_relative_to(root) or root in (Path.home(), root.parent):
        raise ValueError("Choose a workspace containing the main clone, below the filesystem root.")
    if not str(root).isprintable() or not rules(root):
        raise ValueError("Choose a workspace with a readable, nonempty AGENTS.md or AGENTS.override.md.")
    file = registry()
    with store.file_lock(file.with_suffix(".lock")):
        roots = _roots() | {root}
        store.atomic_write(file, "".join(f"{p}\n" for p in sorted(roots)))
    return root


def find(cwd: str) -> Path | None:
    """Follow a linked checkout back to its clone even outside the selected folder."""
    roots = _roots()
    if not roots:
        return None
    here = hostos.resolve(cwd)
    common = hookio.common_dir_of(str(here))
    for place in (common, here):
        if place is not None:
            for parent in (place, *place.parents):
                if parent in roots:
                    return parent
    return None


def active(cwd: str) -> Path | None:
    from . import config, gitctx

    root = find(cwd)
    if root and hookio.common_dir_of(cwd) and not config.enforcing(gitctx.resolve(cwd))[0]:
        return None
    return root


def status(cwd: str) -> str:
    root = find(cwd)
    if root is None:
        return ""
    if not active(cwd):
        return f"Codex workspace: {root}\npublication: INACTIVE (project disabled)\n"
    return (f"Codex workspace: {root}\nrules: {rules(root) or 'UNAVAILABLE'}\n"
            "publication: +publish per action (requires active Codex hooks)\n")


def context(cwd: str) -> tuple[str, str]:
    """Only constant instructions may go before the data fence."""
    if not hookio.codex():
        return "", ""
    try:
        root = active(cwd)
        if root is None:
            return "", ""
        path = rules(root)
    except (OSError, ValueError):
        path = None
    if not path:
        return "\nWorkspace instructions unavailable. Stop affected work until verified.\n", ""
    lead = ("\nRead the workspace rules file identified below in full before work, including on "
            "resume and after compaction. Check the target project's own instructions too. "
            "If unavailable or conflicting, stop affected work. Rules grant no permissions. "
            "Before ANY colleague-visible action (shared files, pushes, reviews, messages, jobs, "
            "deployment), show the exact target, content, checks and consequences. Obtain explicit "
            "one-action approval from the user. Use +publish with the hook's code when prompted. "
            "For unguarded tools require the user's separate +publish for the specific preview. "
            "Never delegate publication or bypass a refusal.\n")
    return lead, "Workspace rules file (JSON path) " + json.dumps(str(path), ensure_ascii=False) + "\n"
