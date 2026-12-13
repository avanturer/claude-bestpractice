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

Codex reads a manifest of its own, `plugin/.codex-plugin/plugin.json` (card 0273), and caches an
install by its version: one left behind at a release keeps every Codex install on the old code.
No `claude` is asked about it, so it is held to Claude Code's name and version first, CLI or not.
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

# Codex's manifest and the one it must agree with (card 0273).
CODEX_MANIFEST = "plugin/.codex-plugin/plugin.json"
CLAUDE_MANIFEST = "plugin/.claude-plugin/plugin.json"

# Validation reads local files. A CLI that takes longer than this is not answering.
TIMEOUT = 120

# The one warning let through under --strict, as the CLI prints it (`path: message`), matched
# whole: 2.1.336 gives it `"code": null`, so there is no code to match, and a reworded one (say,
# that Claude Code no longer loads it) fails. claude.ai's catalog refuses a plugin with files in
# bin/; this plugin is not published there, and bin/ is how Claude Code puts its commands on PATH
# (decision 0177). Only as a warning, and only when the CLI accepts the target without --strict.
ALLOWED_WARNING = ("bin: claude.ai refuses a plugin with files in its bin/ folder, though Claude "
                   "Code loads it. To publish there, move the files to another folder and run "
                   "them by path.")
ALLOWED_WHY = ("allowed: this plugin is not published on claude.ai, and bin/ is how Claude Code "
               "puts its commands on PATH (decision 0177)")


def _complaints(report: object) -> tuple[list[str], bool]:
    """Every error and warning in `claude plugin validate --json` output, as `path: message`,
    but ALLOWED_WARNING; and whether that warning was among them."""
    found: list[str] = []
    allowed = False
    for kind, said in _issues(report):
        if kind == "warnings" and said == ALLOWED_WARNING:
            allowed = True
        else:
            found.append(said)
    return found, allowed


def _issues(report: object) -> list[tuple[str, str]]:
    """Each error and warning in the report, its top level included, as
    `("errors" | "warnings", "path: message")`; one that is not an object, as the CLI gave it."""
    if not isinstance(report, dict):
        return []
    manifests = [m for m in [report, report.get("manifest"), *(report.get("contents") or [])]
                 if isinstance(m, dict)]
    return [(kind, _said(issue)) for manifest in manifests for kind in ("errors", "warnings")
            for issue in manifest.get(kind) or []]


def _said(issue: object) -> str:
    """One issue as `path: message`, or as it came when it is not an object."""
    if not isinstance(issue, dict):
        return str(issue)
    return f"{issue.get('path') or '(manifest)'}: {issue.get('message', '')}"


def _validate(claude: str, target: pathlib.Path, *flags: str) -> subprocess.CompletedProcess | str:
    """`claude plugin validate --json` on `target`; what went wrong instead, when it did not run."""
    try:
        return subprocess.run(
            [claude, "plugin", "validate", *flags, "--json", str(target)],
            capture_output=True, text=True, timeout=TIMEOUT,
        )
    except subprocess.TimeoutExpired:
        return f"`claude plugin validate` did not answer within {TIMEOUT}s"
    except OSError as exc:
        return f"`claude plugin validate` could not run: {exc}"


def ask(claude: str, target: pathlib.Path) -> tuple[list[str], bool]:
    """What the CLI holds against `target`, under `--strict`, empty when it accepts it; and
    whether it was accepted only by letting ALLOWED_WARNING through.

    The report has places this check does not read (a bare-string issue, a top-level `error`,
    `directory.findings`), so ALLOWED_WARNING alone is let through only when the CLI also accepts
    the target without `--strict`: what `--strict` adds is the warnings, all of them read here."""
    proc = _validate(claude, target, "--strict")
    if isinstance(proc, str):
        return [proc], False
    if proc.returncode == 0:
        return [], False
    try:
        complaints, allowed = _complaints(json.loads(proc.stdout))
    except ValueError:
        complaints, allowed = [], False
    if complaints:
        return complaints, False
    if allowed:
        lenient = _validate(claude, target)
        if isinstance(lenient, str):
            return [lenient], False
        if lenient.returncode == 0:
            return [], True
        return [f"`claude plugin validate` exits {lenient.returncode} without --strict too, for a "
                "reason that is not among the errors and warnings this check reads"], False
    said = (proc.stdout.strip() or proc.stderr.strip()).splitlines()
    return [said[-1] if said else f"`claude plugin validate` exited {proc.returncode}"], False


def codex_disagreement(root: pathlib.Path = ROOT) -> str | None:
    """Why Codex's manifest does not name the plugin at Claude Code's version; None when it does."""
    try:
        codex, claude = (json.loads((root / rel).read_text(encoding="utf-8"))
                         for rel in (CODEX_MANIFEST, CLAUDE_MANIFEST))
    except (OSError, ValueError) as exc:
        return f"{CODEX_MANIFEST} or {CLAUDE_MANIFEST} cannot be read: {exc}"
    for key in ("name", "version"):
        if codex.get(key) != claude.get(key):
            return (f"{CODEX_MANIFEST} says {key} {codex.get(key)!r} and {CLAUDE_MANIFEST} says "
                    f"{claude.get(key)!r}: Codex would cache this release as another one")
    return None


def _codex_refused() -> int:
    """1, said on stderr, when Codex's manifest disagrees with Claude Code's; else 0."""
    codex = codex_disagreement()
    if codex:
        print(f"manifests: {codex}", file=sys.stderr)
    return int(bool(codex))


def _ask_the_cli() -> int:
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
    seen = (f"; warned on {', '.join(let_through)} \"{ALLOWED_WARNING}\", {ALLOWED_WHY}"
            if let_through else "")
    print(f"manifests: claude {version} accepts all {len(TARGETS)}, under --strict{seen}")
    return 0


def main() -> int:
    return max(_codex_refused(), _ask_the_cli())


if __name__ == "__main__":
    raise SystemExit(main())
