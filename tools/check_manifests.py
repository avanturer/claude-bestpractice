#!/usr/bin/env python3
"""Refuse a release whose manifests the Claude Code CLI on this machine rejects.

Claude Code 2.1.289 began failing `claude plugin validate` for every plugin whose name starts
`claude-`, and this plugin's did. Its changelog said nothing about it; the plugin still
installed and still loaded; the README went on promising that `validate --strict` passed,
because somebody had run it once against 2.1.281 and nothing ever ran it again. Found by
running it by hand on 2.1.289, the day after that release.

What a reserved name costs next is already on record. In 2.1.280 a marketplace name the CLI
came to reserve went straight from accepted to refused, and a marketplace already added
under one stopped loading, its plugins with it — every gate gone, and nothing said.

So `make check` asks the CLI, every time, about both manifests: the marketplace at the
repository root and the plugin it lists. With no `claude` on PATH there is nobody to ask,
and it says so instead of passing in silence.
"""

from __future__ import annotations

import json
import pathlib
import shutil
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent

# The marketplace and the plugin, each asked about on its own. They are judged differently:
# on 2.1.289 the root run named the reserved name in the marketplace's entry, and only the
# `plugin/` run named it in `plugin.json`.
# The marketplace, the plugin, and each optional plugin the marketplace lists beside it.
TARGETS = (".", "plugin", *sorted(str(manifest.parent.parent.relative_to(ROOT))
                                  for manifest in ROOT.glob("extras/*/.claude-plugin/plugin.json")))

# Validation reads local files. A CLI that takes longer than this is not answering.
TIMEOUT = 120

# The one warning let through under --strict, as the CLI prints it (`path: message`), matched by
# its opening: 2.1.336 gives it `"code": null`, so there is no code to match. claude.ai's catalog
# refuses a plugin with files in bin/; this plugin is not published there, and bin/ is how Claude
# Code puts its commands on PATH (decision 0177). Only as a warning: as an error it still fails.
ALLOWED_WARNING = "bin: claude.ai refuses a plugin with files in its bin/ folder"
ALLOWED_WHY = ("allowed: this plugin is not published on claude.ai, and bin/ is how Claude Code "
               "puts its commands on PATH (decision 0177)")


def _complaints(report: object) -> tuple[list[str], bool]:
    """Every error and warning in `claude plugin validate --json` output, as `path: message`,
    but ALLOWED_WARNING; and whether that warning was among them."""
    found: list[str] = []
    allowed = False
    for kind, said in _issues(report):
        if kind == "warnings" and said.startswith(ALLOWED_WARNING):
            allowed = True
        else:
            found.append(said)
    return found, allowed


def _issues(report: object) -> list[tuple[str, str]]:
    """Each error and warning in the report, as `("errors" | "warnings", "path: message")`."""
    if not isinstance(report, dict):
        return []
    manifests = [m for m in [report.get("manifest"), *(report.get("contents") or [])]
                 if isinstance(m, dict)]
    return [(kind, f"{issue.get('path') or '(manifest)'}: {issue.get('message', '')}")
            for manifest in manifests for kind in ("errors", "warnings")
            for issue in manifest.get(kind) or [] if isinstance(issue, dict)]


def ask(claude: str, target: pathlib.Path) -> tuple[list[str], bool]:
    """What the CLI holds against `target`, under `--strict`, empty when it accepts it; and
    whether it was accepted only by letting ALLOWED_WARNING through."""
    try:
        proc = subprocess.run(
            [claude, "plugin", "validate", "--strict", "--json", str(target)],
            capture_output=True, text=True, timeout=TIMEOUT,
        )
    except subprocess.TimeoutExpired:
        return [f"`claude plugin validate` did not answer within {TIMEOUT}s"], False
    except OSError as exc:
        return [f"`claude plugin validate` could not run: {exc}"], False
    if proc.returncode == 0:
        return [], False
    try:
        complaints, allowed = _complaints(json.loads(proc.stdout))
    except ValueError:
        complaints, allowed = [], False
    if complaints or allowed:
        return complaints, allowed
    said = (proc.stdout.strip() or proc.stderr.strip()).splitlines()
    return [said[-1] if said else f"`claude plugin validate` exited {proc.returncode}"], False


def main() -> int:
    claude = shutil.which("claude")
    if not claude:
        print("manifests: no `claude` on PATH, so no CLI was asked — not checked")
        return 0

    try:
        version = subprocess.run(
            [claude, "--version"], capture_output=True, text=True, timeout=30,
        ).stdout.strip() or "an unknown version"
    except (OSError, subprocess.SubprocessError):
        version = "an unknown version"

    failed = False
    let_through: list[str] = []
    for rel in TARGETS:
        complaints, allowed = ask(claude, ROOT / rel)
        for complaint in complaints:
            print(f"manifests: {rel}: {complaint}", file=sys.stderr)
        failed = failed or bool(complaints)
        if allowed:
            let_through.append(rel)

    if failed:
        print(f"manifests: claude {version} rejects this plugin's manifests (above).",
              file=sys.stderr)
        return 1
    seen = (f"; warned on {', '.join(let_through)} \"{ALLOWED_WARNING} ...\", {ALLOWED_WHY}"
            if let_through else "")
    print(f"manifests: claude {version} accepts all {len(TARGETS)}, under --strict{seen}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
