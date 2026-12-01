"""What the project's own linter says about the lines the edits of a batch wrote (decision 0112).

The Stop gate runs the suite once a turn ends, after every edit of the turn, so a typo in
the first one is found ten edits later, by the slowest check there is, and paid for as a
turn the gate refuses. The linter the project already configured answers in a fraction of a
second about one file. Asked once a batch of calls has resolved, its findings on the lines
that batch's `Edit`, `Write` and `MultiEdit` calls wrote reach the session before its next
request, and nothing else does.

Linted at `PostToolBatch`, never at `PostToolUse` (#448). A Code Mode script's
`edit(path, [[old, new], ...])` is one `Edit` call per pair, each written to disk before the
next pair is applied. Linted per call, pair 1's import was F401 because pair 2 had not yet
written its use. PostToolBatch fires once every call has resolved, when the file on disk is the
one the batch wrote, and it alone runs: one hook process per batch, not three per edit (card
0105, decision 0164). Its `tool_calls` carry each call's input, `old_string`/`new_string`
included, and no patch (measured on 2.1.333), so an edit's lines are where its `new_string`
stands in the file the batch left (`written_in`, `lines_written`).

Only a linter the project configured AND installed is run, found where the project keeps it:
ruff where a `ruff.toml`, `.ruff.toml` or a `[tool.ruff]` table governs the file, ESLint where
an `eslint.config.*` does. Nothing is fetched to run one: no `npx`, no `uv run`, which may
install, and no linter on PATH that the project never asked for. A linter is run so that it
writes nothing (`--no-fix`), never a formatter: a file rewritten under the session would no
longer hold the text its next `Edit` was written against.

Only the lines the batch's edits wrote are reported.
A file the session opens carries whatever its history left in it, and a finding on every edit
of a legacy file is a finding the session learns to read past (`discipline` holds the same
line for stubs). Advisory: the edit has already happened, and the suite still decides.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from . import hostos
from .gitctx import GitContext

EDIT_TOOLS = frozenset({"Edit", "Write", "MultiEdit"})

# How long one linter may take on one file before the batch's result goes on without it. The
# hook holds the session's next step, and a cold ESLint start is about a second.
SECONDS = 10
# How many findings are listed; the rest are counted, with the command that shows them all.
MOST = 12

_WINDOWS = os.name == "nt"


@dataclass(frozen=True)
class Finding:
    """One thing a linter said, where it said it."""

    line: int
    column: int
    code: str
    message: str


@dataclass(frozen=True)
class Linter:
    """A linter as this module runs it: which files, which directory configures it, how it is
    started from that directory, and how its JSON is read."""

    name: str
    suffixes: tuple[str, ...]
    configures: Callable[[Path], bool]
    program: Callable[[Path, Path], list[str]]
    arguments: tuple[str, ...]
    read: Callable[[str], list[Finding]]


def _ruff_configures(directory: Path) -> bool:
    if hostos.is_file(directory / "ruff.toml") or hostos.is_file(directory / ".ruff.toml"):
        return True
    try:
        return "[tool.ruff" in (directory / "pyproject.toml").read_text(encoding="utf-8",
                                                                         errors="replace")
    except OSError:
        return False


def _ruff_program(configured: Path, root: Path) -> list[str]:
    """The project's own ruff: a virtual environment's beside its configuration or at the top
    of the tree, else the one on PATH, which the configuration says the project uses."""
    inside = ("Scripts", "ruff.exe") if _WINDOWS else ("bin", "ruff")
    for base in dict.fromkeys((configured, root)):
        for venv in (".venv", "venv"):
            candidate = base.joinpath(venv, *inside)
            if hostos.is_file(candidate):
                return [str(candidate)]
    found = shutil.which("ruff")
    return [found] if found else []


def _ruff_read(text: str) -> list[Finding]:
    rows = json.loads(text or "[]")
    return [Finding(int(row["location"]["row"]), int(row["location"]["column"]),
                    str(row.get("code") or "syntax"), str(row.get("message") or ""))
            for row in rows if isinstance(row, dict) and isinstance(row.get("location"), dict)]


# Flat configuration only: ESLint 10 removed `.eslintrc`, and 9 needs a switch to read it.
_ESLINT_CONFIGS = tuple(f"eslint.config.{ext}" for ext in ("js", "mjs", "cjs", "ts", "mts", "cts"))


def _eslint_configures(directory: Path) -> bool:
    return any(hostos.is_file(directory / name) for name in _ESLINT_CONFIGS)


def _eslint_program(configured: Path, root: Path) -> list[str]:
    """The project's installed ESLint, the nearest `node_modules/.bin` from its configuration
    up to the top of the tree. Never `npx`, which fetches one where none is installed."""
    name = "eslint.cmd" if _WINDOWS else "eslint"
    for directory in (configured, *configured.parents):
        candidate = directory / "node_modules" / ".bin" / name
        if hostos.is_file(candidate):
            return [str(candidate)]
        if directory == root:
            break
    return []


def _eslint_read(text: str) -> list[Finding]:
    found = []
    for result in json.loads(text or "[]"):
        for message in result.get("messages", []) if isinstance(result, dict) else []:
            if isinstance(message, dict) and message.get("line"):
                found.append(Finding(int(message["line"]), int(message.get("column") or 1),
                                     str(message.get("ruleId") or "parse"),
                                     str(message.get("message") or "")))
    return found


LINTERS = (
    Linter("ruff", (".py", ".pyi"), _ruff_configures, _ruff_program,
           ("check", "--output-format", "json", "--no-fix", "--force-exclude"), _ruff_read),
    Linter("eslint", (".js", ".jsx", ".mjs", ".cjs", ".ts", ".tsx", ".mts", ".cts"),
           _eslint_configures, _eslint_program,
           ("--format", "json", "--no-warn-ignored"), _eslint_read),
)


def edited(tool_input: dict, response: object) -> Path | None:
    """The file an edit's call wrote, as an absolute path, or None."""
    named = tool_input.get("file_path") if isinstance(tool_input, dict) else None
    if not named and isinstance(response, dict):
        named = response.get("filePath")
    path = Path(str(named)) if named else None
    return path if path is not None and path.is_absolute() else None


def written_in(calls: object) -> dict[Path, list[str] | None]:
    """Each file a PostToolBatch's edit calls wrote, in the order first written, with the text
    they wrote into it: every `new_string`, or None where a call wrote the whole file (`Write`)
    or carries no string to find, and every line is then the batch's."""
    written: dict[Path, list[str] | None] = {}
    for call in calls if isinstance(calls, list) else []:
        if not isinstance(call, dict) or call.get("tool_name") not in EDIT_TOOLS:
            continue
        tool_input = call.get("tool_input") if isinstance(call.get("tool_input"), dict) else {}
        path = edited(tool_input, call.get("tool_response"))
        if path is not None:
            new, before = _new_strings(str(call.get("tool_name")), tool_input), written.get(path, [])
            written[path] = None if new is None or before is None else before + new
    return written


def _new_strings(tool: str, tool_input: dict) -> list[str] | None:
    """What one call wrote into its file, or None for all of it."""
    edits = tool_input.get("edits") if tool == "MultiEdit" else [tool_input]
    if tool == "Write" or not isinstance(edits, list):
        return None
    new = [edit.get("new_string") if isinstance(edit, dict) else None for edit in edits]
    return [str(text) for text in new] if all(isinstance(text, str) for text in new) else None


def lines_written(path: Path, strings: list[str] | None) -> set[int] | None:
    """The lines of `path` as it stands that `strings` wrote, or None for every line.

    A string is found as a run of whole lines, every place it stands. One that stands only
    inside a line is an edit within it: the whole file. One a later call of the batch changed
    marks those of its lines that still stand whole; the lines that call wrote, its own string
    marks. None too when `strings` is None: a Write, or a call without its string. An empty
    string deleted, and wrote no line."""
    if strings is None:
        return None
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return None
    held = text.splitlines()
    lines: set[int] = set()
    for string in filter(None, (string.strip("\r\n") for string in strings)):
        wrote = string.splitlines()
        runs = _runs(held, wrote)
        if not runs and string in text:
            return None
        lines.update(runs or {at + 1 for at, line in enumerate(held) if line.strip() and line in wrote})
    return lines


def _runs(held: list[str], wrote: list[str]) -> set[int]:
    """The lines, 1-based, of each run of `held` equal to `wrote`."""
    return {at + 1 + k for at in range(len(held) - len(wrote) + 1)
            if held[at:at + len(wrote)] == wrote for k in range(len(wrote))}


def lintable(path: Path) -> bool:
    """Whether any linter here reads a file of this kind; nothing is kept for one that none does."""
    return any(path.suffix.lower() in linter.suffixes for linter in LINTERS)


def _governing(path: Path, linter: Linter, root: Path) -> Path | None:
    """The nearest directory from the file up to the top of the tree that configures it."""
    for directory in path.parents:
        if linter.configures(directory):
            return directory
        if directory == root:
            return None
    return None


def findings(ctx: GitContext, path: Path) -> tuple[str, list[Finding]]:
    """The first configured, installed linter for `path` and what it says about the file,
    or ("", []) where none is, or it could not be run or read."""
    root = ctx.worktree_root
    for linter in LINTERS:
        if path.suffix.lower() not in linter.suffixes:
            continue
        configured = _governing(path, linter, root)
        program = linter.program(configured, root) if configured else []
        if not program:
            continue
        try:
            ran = subprocess.run([*program, *linter.arguments, str(path)], cwd=str(configured),
                                 capture_output=True, text=True, timeout=SECONDS,
                                 stdin=subprocess.DEVNULL)
            return linter.name, linter.read(ran.stdout)
        except (OSError, subprocess.SubprocessError, ValueError, TypeError, KeyError):
            return "", []
    return "", []


def said(ctx: GitContext, path: Path, lines: set[int] | None) -> str:
    """What the session is told about the file a batch wrote, or "" where nothing on the lines
    its edits wrote was found. Run once a batch has resolved and from nowhere else (#448)."""
    name, found = findings(ctx, path)
    mine = sorted((item for item in found if lines is None or item.line in lines),
                  key=lambda item: (item.line, item.column))
    if not mine:
        return ""
    try:
        shown = path.relative_to(ctx.worktree_root).as_posix()
    except ValueError:
        shown = str(path)
    text = [f"claude-bestpractice: {name} finds {len(mine)} problem(s) on the lines these edits "
            f"wrote in {shown}:"]
    text += [f"  {item.line}:{item.column}  {item.code}  {item.message}" for item in mine[:MOST]]
    if len(mine) > MOST:
        text.append(f"  and {len(mine) - MOST} more.")
    return "\n".join(text)
