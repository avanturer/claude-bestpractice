"""What the instruction layer costs, how it is scoped, and the rules governing a write.

Claude Code loads a rule with `paths:` only when a session reads, writes or edits a file the
globs match, and drops it at compaction until such a file is touched again
(code.claude.com/docs/en/memory.md). That is what lets a large instruction layer cost nothing
in a session that never goes near its subject. A NEW file is written with no read first, so its
rule arrives after the write: `pre-tool` names the rules governing it in one line of context
beside that write (`governing`), and refuses nothing (decision 0145). The refusal it replaced
fired 176 times in a month; in 85 retries reading the rule changed nothing, and 79 of them were
the same call byte for byte.

The rest is `vbw rules` and `/vibecode-bestway:scope-rules` (decision 0114): what each file
costs, what is wrong with its scoping, and whether every line is still somewhere after a move.
"""

from __future__ import annotations

import functools
import json
import os
import re
import subprocess
import tempfile
import time
import uuid
from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

from . import hostos, store
from .gitctx import GitContext
from .worktree import main_checkout

RULES_DIR = ".claude/rules"
# Claude Code truncates a path-scoped rule past 40,000 characters (at a 200K window).
LOAD_LIMIT_CHARS = 40_000
# Auto memory loads the first 200 lines or 25 KB of MEMORY.md, whichever comes first.
MEMORY_LIMIT_BYTES = 25_000
MEMORY_LIMIT_LINES = 200
# Measured against `/context` on the founder's mixed Russian and English rules: 58,385 bytes
# were 16.3k tokens. Bytes, not characters: Cyrillic is two bytes a character and close to
# twice the tokens, so a character count understated those files by about a third.
BYTES_PER_TOKEN = 3.55

# Past this many always-on tokens of the founder's own, `status`, `rules` and the board point at
# `/vibecode-bestway:scope-rules` (decision 0114).
SCOPE_RULES_AT = 8_000
# An always-on file past this is listed by its sections when the layer is past `SCOPE_RULES_AT`:
# one file of the founder's was 43 KB, most of it about one area of the code or one command each,
# and `rules` said `PROBLEMS none` over it (#395).
SECTIONED_FROM_BYTES = 8_000
# The words a line carries when its author meant it for every session. Moved from a file
# loaded at launch into a scoped one, such a line stops applying where it was meant to.
_EVERYWHERE = re.compile(
    r"во всех чатах|в каждом чате|в каждой сессии|всегда|железно|никогда|"
    r"\bevery (?:session|chat|turn)\b|\balways\b|\bnever\b",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class Rule:
    """One instruction file and the files it is loaded beside."""

    path: Path
    shown: str
    paths: tuple[str, ...]


# --- reading a rule's scope -------------------------------------------------------------------

def _block(text: str) -> str:
    """The frontmatter between the first two `---` lines, or ""."""
    if not text.startswith("---"):
        return ""
    lines = text.splitlines()
    for index, line in enumerate(lines[1:], start=1):
        if line.strip() == "---":
            return "\n".join(lines[1:index])
    return ""


def _unquote(value: str) -> str:
    value = value.strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
        return value[1:-1]
    return value


def _without_comment(value: str) -> str:
    """A YAML comment starts at a separated hash outside a quoted item."""
    quote, previous = "", " "
    chars = enumerate(value)
    for index, char in chars:
        if quote:
            if char == quote:
                quote = ""
            elif quote == '"' and char == "\\":
                next(chars, None)
        elif char in "\"'" and previous in " \t[,'":
            quote = char
        elif char == "#" and previous.isspace():
            return value[:index].strip()
        previous = char
    return value.strip()


def field(text: str, key: str) -> tuple[str, ...]:
    """A frontmatter list in any of the three spellings rule files use.

    `key: a, b` (this plugin's decision records), `key: ["a", "b"]` (inline YAML) and a
    `- a` list under `key:`. Quotes come off each item.
    """
    lines = _block(text).splitlines()
    for index, line in enumerate(lines):
        if re.match(rf"{re.escape(key)}\s*:", line):
            value = _without_comment(line.split(":", 1)[1])
            found = _inline_items(value) if value else _listed_items(lines[index + 1:])
            return tuple(item for item in found if item)
    return ()


def _inline_items(value: str) -> list[str]:
    inner = value[1:-1] if value.startswith("[") and value.endswith("]") else value
    return [_unquote(part) for part in _split_items(inner)]


def _listed_items(lines: list[str]) -> list[str]:
    """The `- item` lines under a key, up to the next key."""
    found = []
    for line in lines:
        stripped = _without_comment(line)
        if stripped.startswith("- "):
            found.append(_unquote(stripped[2:]))
        elif stripped and not line.startswith((" ", "\t")):
            break
    return found


def _split_items(value: str) -> list[str]:
    """Split on commas outside quotes and braces: `"src/**/*.{ts,tsx}", docs/*` is two."""
    items, current, depth, quote = [], [], 0, ""
    for char in value:
        if quote:
            current.append(char)
            if char == quote:
                quote = ""
        elif char in "\"'":
            quote = char
            current.append(char)
        elif char == "{":
            depth += 1
            current.append(char)
        elif char == "}":
            depth = max(0, depth - 1)
            current.append(char)
        elif char == "," and depth == 0:
            items.append("".join(current))
            current = []
        else:
            current.append(char)
    items.append("".join(current))
    return [item.strip() for item in items if item.strip()]


# --- matching ---------------------------------------------------------------------------------

_TOKEN = re.compile(r"\*\*/|/\*\*$|\*\*|\*|\?|\[[^\]]*\]|.", re.DOTALL)


# Past this many alternatives a rule's glob matches nothing: `{a,b}` twenty times over is a
# million, and a rule file is a repository's text, read on every edit (#437).
_MOST_ALTERNATIVES = 256


def _expand(pattern: str) -> list[str]:
    """Brace expansion, innermost first: `src/*.{ts,tsx}` is `src/*.ts` and `src/*.tsx`. A
    worklist, not recursion: 1,100 groups raised RecursionError. Empty past
    `_MOST_ALTERNATIVES`."""
    done: list[str] = []
    pending = [pattern]
    while pending:
        if len(done) + len(pending) > _MOST_ALTERNATIVES:
            return []
        one = pending.pop()
        match = re.search(r"\{([^{}]*)\}", one)
        if not match:
            done.append(one)
            continue
        head, tail = one[:match.start()], one[match.end():]
        pending += [head + option + tail for option in reversed(match.group(1).split(","))]
    return done


@functools.lru_cache(maxsize=512)
def glob_regex(pattern: str) -> re.Pattern[str]:
    """A rule's glob as Claude Code reads it, relative to the project root.

    `**` crosses directories, `*` and `?` stay inside one, `[...]` is a class, `{a,b}` is
    either. A pattern with no slash still names a path from the root (`MEMORY.md` is the file
    at the top), as in the documentation's examples. A pattern also covers everything under
    what it names: `plugin/bin` loads beside `plugin/bin/pre-tool`, as Claude Code was seen
    to do with this repository's decision 0102.
    """
    alternatives = ["".join(_token_regex(token) for token in _TOKEN.findall(one)) + "(?:/.*)?"
                    for one in _expand(pattern.strip().lstrip("/").rstrip("/"))]
    return re.compile("(?:" + "|".join(alternatives) + ")")


_WILDCARDS = {"**/": "(?:.*/)?", "/**": "(?:/.*)?", "**": ".*", "*": "[^/]*", "?": "[^/]"}


def _token_regex(token: str) -> str:
    if token in _WILDCARDS:
        return _WILDCARDS[token]
    if token.startswith("[") and len(token) > 2:
        return "[" + ("^" + token[2:-1] if token[1] == "!" else token[1:-1]) + "]"
    return re.escape(token)


def matches(rule: Rule, relative: str) -> bool:
    relative = relative.replace(os.sep, "/").removeprefix("./")
    return any(glob_regex(pattern).fullmatch(relative) for pattern in rule.paths)


# --- the rules here ---------------------------------------------------------------------------

def _user_rules_dir() -> Path:
    return Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude") / "rules"


def _read(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""


def rules(ctx: GitContext, user_dir: Path | None = None) -> list[Rule]:
    """Every rule file a session here loads, project and user, with what scopes it.

    Rules that scope nothing are listed too: `check` reports them, the gate passes them by.
    """
    found: list[Rule] = []
    places = [(ctx.worktree_root / RULES_DIR, ctx.worktree_root, "")]
    user = user_dir if user_dir is not None else _user_rules_dir()
    places.append((user, user, "~/.claude/rules/"))
    for directory, base, prefix in places:
        if not hostos.is_dir(directory):
            continue
        for path in sorted(store.files_under(directory)):
            if not path.name.endswith(".md"):
                continue
            text = _read(path)
            shown = prefix + path.relative_to(base).as_posix()
            found.append(Rule(path, shown, field(text, "paths")))
    return found


# --- what a write is governed by ------------------------------------------------------------

def project_rules_for(root: Path, targets: set[str]) -> list[str]:
    """Codex gets pointers to matching project files only. A link out of the tree must
    not bring the user's private Claude rules into that list."""
    directory = hostos.resolve(root) / RULES_DIR
    if not hostos.is_dir(directory) or hostos.resolve(directory) != directory:
        return []
    found = []
    for path in sorted(store.files_under(directory)):
        if not path.name.endswith(".md") or not hostos.is_file(path) or hostos.resolve(path) != path:
            continue
        if any(_matches_write(pattern, targets) for pattern in field(_read(path), "paths")):
            found.append(f"`{path}`")
    return found


def _matches_write(pattern: str, targets: set[str]) -> bool:
    try:
        glob = glob_regex(pattern)
    except re.error:
        # An invalid range in one glob cannot turn a hint into a refused patch.
        return False
    return any(glob.fullmatch(target) for target in targets)


def governing(ctx: GitContext, relative: str) -> list[Rule]:
    """The scoped rules whose `paths:` match `relative`, a path from the project root."""
    return [rule for rule in rules(ctx) if rule.paths and matches(rule, relative)]


def named(needed: list[Rule], subject: str) -> str:
    """The one line a write of a new file is told: the rules governing it, by the file to read."""
    files = ", ".join(f"`{rule.path}`" for rule in needed)
    return (f"vibecode-bestway: {subject} is new, and {files} governs it; Claude Code loads "
            "it only after this write.")


# --- what the layer costs ---------------------------------------------------------------------

def tokens(size_bytes: int) -> int:
    return round(size_bytes / BYTES_PER_TOKEN)


def sections(text: str) -> list[tuple[str, int]]:
    """A file's `##` and `###` sections with their bytes, heading included, in file order; what
    comes before the first is `(before the first heading)`. Frontmatter and a fenced block's
    lines are not headings."""
    out: list[tuple[str, int]] = []
    heading, size, fenced = "(before the first heading)", 0, False
    for line in _without_frontmatter(text).splitlines(keepends=True):
        fenced = fenced != line.lstrip().startswith("```")
        if not fenced and re.match(r"#{2,3} ", line):
            if size:
                out.append((heading, size))
            heading, size = line.strip().lstrip("#").strip(), 0
        size += len(line.encode("utf-8"))
    if size:
        out.append((heading, size))
    return out


def _without_frontmatter(text: str) -> str:
    if not text.startswith("---"):
        return text
    lines = text.splitlines(keepends=True)
    for index, line in enumerate(lines[1:], start=1):
        if line.strip() == "---":
            return "".join(lines[index + 1:])
    return text


def over_budget(ctx: GitContext) -> list[tuple[str, int, list[tuple[str, int]]]]:
    """When the always-on layer is past `SCOPE_RULES_AT`: each always-on file past
    `SECTIONED_FROM_BYTES`, its bytes, and its sections largest first. Empty under the line."""
    total, files = cost(ctx)
    if tokens(total) <= SCOPE_RULES_AT:
        return []
    out = []
    for name, size in files:
        if size < SECTIONED_FROM_BYTES:
            continue
        out.append((name, size, sorted(sections(_text_of(ctx, name)), key=lambda part: -part[1])))
    return out


def _text_of(ctx: GitContext, name: str) -> str:
    """What `cost` counted under `name`: MEMORY.md as far as it loads, any other file whole.
    MEMORY.md's name is no path, and turned into one it read as nothing, so its entry had no
    sections."""
    if name != MEMORY_AS_LOADED:
        return _read(Path.home() / name[2:] if name.startswith("~/") else ctx.worktree_root / name)
    index = memory_index(ctx)
    try:
        return _memory_loaded(index).decode("utf-8", errors="ignore") if index else ""
    except OSError:
        return ""


def memory_index(ctx: GitContext) -> Path | None:
    """This repository's auto-memory index, where Claude Code keeps it on this machine.

    The project key is the main checkout's path with every character that is not a letter or
    a digit turned into `-`; an older spelling replaced only the slashes, so both are tried.
    """
    from . import worktree

    try:
        main = str(worktree.main_checkout(ctx))
    except Exception:  # noqa: BLE001 - an unlistable clone still has the tree it is in
        main = str(ctx.worktree_root)
    projects = Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude") / "projects"
    for key in (re.sub(r"[^A-Za-z0-9]", "-", main), main.replace("/", "-")):
        index = projects / key / "memory" / "MEMORY.md"
        if hostos.is_file(index):
            return index
    return None


def memory_overflow(ctx: GitContext) -> str:
    """One line when MEMORY.md is past what Claude Code loads, and "" otherwise, or where auto
    memory is off and nothing of it loads anyway."""
    index = memory_index(ctx) if auto_memory_on(ctx) else None
    if index is None:
        return ""
    raw = index.read_bytes() if hostos.is_file(index) else b""
    lines = raw.count(b"\n")
    if len(raw) <= MEMORY_LIMIT_BYTES and lines <= MEMORY_LIMIT_LINES:
        return ""
    return (f"MEMORY.md is {len(raw):,} bytes, {lines} lines: Claude Code loads the first "
            f"{MEMORY_LIMIT_LINES} lines or {MEMORY_LIMIT_BYTES // 1000} KB, so the rest of the "
            "index reaches no session")


# --- checking a layer -------------------------------------------------------------------------

# A project rule named from the root; `~/.claude/rules/x.md` and an absolute path are not one.
_REFERENCE = re.compile(r"(?<![~\w/.-])(\.claude/rules/[\w./-]+\.md)(?:`)?(?:\s*→\s*«([^»]+)»)?")
_HEADING = re.compile(r"^#{1,6}\s+(.*)$", re.MULTILINE)


def _tracked(ctx: GitContext) -> list[str]:
    try:
        out = subprocess.run(["git", "-C", str(ctx.worktree_root), "ls-files", "-z"],
                             capture_output=True, check=True, timeout=30).stdout
    except (OSError, subprocess.SubprocessError):
        return []
    return [name for name in out.decode("utf-8", "replace").split("\0") if name]


_INSTRUCTION_DIRS = (RULES_DIR + "/", ".claude/skills/", ".claude/commands/", ".claude/agents/")


def _an_instruction_file(name: str) -> bool:
    """`CLAUDE.md` and `CLAUDE.local.md` at any depth, and the markdown of rules, skills,
    commands and agents: everything an instruction can be moved into."""
    if Path(name).name in ("CLAUDE.md", "CLAUDE.local.md"):
        return True
    return name.endswith(".md") and name.startswith(_INSTRUCTION_DIRS)


def _instruction_files(root: Path) -> list[Path]:
    try:
        out = subprocess.run(["git", "-C", str(root), "ls-files", "-z", "--cached", "--others",
                              "--exclude-standard"], capture_output=True, check=True,
                             timeout=30).stdout
    except (OSError, subprocess.SubprocessError):
        return []
    names = sorted({n for n in out.decode("utf-8", "replace").split("\0") if n})
    return [root / name for name in names if _an_instruction_file(name) and hostos.is_file(root / name)]


def problems(ctx: GitContext) -> list[str]:
    """What is wrong with the scoping as it stands: each finding is a fix someone can make."""
    tracked = _tracked(ctx)
    out = [said for rule in rules(ctx) for said in _rule_problems(rule, tracked)]
    root = ctx.worktree_root
    for path in _instruction_files(root):
        out += _reference_problems(root, path)
    return out


def _rule_problems(rule: Rule, tracked: list[str]) -> list[str]:
    out = []
    if rule.paths and len(_read(rule.path)) > LOAD_LIMIT_CHARS:
        out.append(f"{rule.shown}: {len(_read(rule.path)):,} characters; Claude Code truncates a "
                   f"scoped rule past {LOAD_LIMIT_CHARS:,}. Split it.")
    if tracked and not rule.shown.startswith("~"):
        out += [f"{rule.shown}: `paths:` entry `{pattern}` matches no tracked file, so this part "
                "of the rule never loads (Claude Code matches a rule's `paths:` from the "
                "project root)." for pattern in rule.paths
                if not any(glob_regex(pattern).fullmatch(name) for name in tracked)]
    return out


def _reference_problems(root: Path, path: Path) -> list[str]:
    """Each `.claude/rules/x.md` an instruction file names that is gone, and each
    `→ «heading»` after one that the file it names does not have."""
    out = []
    shown = path.relative_to(root).as_posix()
    for match in _REFERENCE.finditer(_read(path)):
        target = root / match.group(1)
        if not hostos.is_file(target):
            out.append(f"{shown}: names `{match.group(1)}`, which is not there.")
        elif match.group(2) and not _has_heading(target, match.group(2)):
            out.append(f"{shown}: points to «{match.group(2)}» in `{match.group(1)}`, which "
                       "has no such heading.")
    return out


def _has_heading(target: Path, wanted: str) -> bool:
    # A reference wraps where its line does; a heading never does.
    wanted = " ".join(wanted.split()).lower()
    return any(wanted in " ".join(h.split()).lower() for h in _HEADING.findall(_read(target)))


def _git_show(ctx: GitContext, rev: str, name: str) -> str:
    try:
        return subprocess.run(["git", "-C", str(ctx.worktree_root), "show", f"{rev}:{name}"],
                              capture_output=True, check=True, timeout=30).stdout.decode(
            "utf-8", "replace")
    except (OSError, subprocess.SubprocessError):
        return ""


def _files_at(ctx: GitContext, rev: str) -> list[str]:
    try:
        out = subprocess.run(["git", "-C", str(ctx.worktree_root), "ls-tree", "-r", "-z",
                              "--name-only", rev], capture_output=True, check=True, timeout=30)
    except (OSError, subprocess.SubprocessError):
        return []
    names = [n for n in out.stdout.decode("utf-8", "replace").split("\0") if n]
    return [n for n in names if _an_instruction_file(n)]


def _lines_of(text: str) -> list[tuple[str, str]]:
    """(line, the heading it sits under) for every line of substance, frontmatter left out."""
    body = text
    if text.startswith("---"):
        parts = text.split("\n---", 1)
        body = parts[1].split("\n", 1)[1] if len(parts) == 2 and "\n" in parts[1] else ""
    heading, out = "", []
    for raw in body.splitlines():
        line = raw.strip()
        found = _HEADING.match(line)
        if found:
            heading = found.group(1).strip()
        if len(line) < 3 or set(line) <= set("-*_=|:# `"):
            continue
        out.append((line, heading))
    return out


def _scoped_text(text: str, name: str) -> bool:
    """Whether this file's lines load only on some condition: a skill, a command or an agent
    when used, a rule with `paths:`, a `CLAUDE.md` below the root beside its directory's files."""
    if name.startswith(_INSTRUCTION_DIRS[1:]):
        return True
    if Path(name).name in ("CLAUDE.md", "CLAUDE.local.md"):
        return name not in ("CLAUDE.md", "CLAUDE.local.md", ".claude/CLAUDE.md")
    return bool(field(text, "paths"))


@dataclass
class Moves:
    dropped: list[tuple[str, str]]
    scope_changed: list[tuple[str, str, str, bool]]
    lost_heading: list[tuple[str, str, str]]


def resolves(ctx: GitContext, rev: str) -> bool:
    """Whether `rev` names a commit here. A typo must not read as a layer with nothing lost."""
    try:
        subprocess.run(["git", "-C", str(ctx.worktree_root), "rev-parse", "--verify", "--quiet",
                        f"{rev}^{{commit}}"], capture_output=True, check=True, timeout=30)
    except (OSError, subprocess.SubprocessError):
        return False
    return True


def compare(ctx: GitContext, since: str) -> Moves:
    """Every line of the instruction layer at `since`, found again now, or named.

    Dropped: a line that is in no instruction file any more. Scope changed: a line that
    loaded at every launch and now loads only beside files or as a skill — flagged when it
    reads as meant for every session. Lost heading: a line now in another file whose heading
    is not there, so it reads without the context it was written under.
    """
    now: dict[str, list[tuple[str, str, bool]]] = {}
    root = ctx.worktree_root
    for path in _instruction_files(root):
        name = path.relative_to(root).as_posix()
        text = _read(path)
        scoped = _scoped_text(text, name)
        for line, heading in _lines_of(text):
            now.setdefault(line, []).append((name, heading, scoped))
    moves = Moves([], [], [])
    for name in _files_at(ctx, since):
        text = _git_show(ctx, since, name)
        was_scoped = _scoped_text(text, name)
        for line, heading in _lines_of(text):
            _place(moves, root, name, was_scoped, line, heading, now.get(line))
    return moves


def _place(moves: Moves, root: Path, name: str, was_scoped: bool, line: str, heading: str,
           places: list[tuple[str, str, bool]] | None) -> None:
    """Where one line of the old layer went: nowhere, its own file, or another one."""
    if not places:
        moves.dropped.append((name, line))
        return
    if not was_scoped and all(scoped for _n, _h, scoped in places):
        # The same file counts: a rule that gained `paths:` keeps every line where it was,
        # and every one of them stopped loading at launch.
        moves.scope_changed.append((name, places[0][0], line, bool(_EVERYWHERE.search(line))))
    if any(place == name for place, _h, _s in places):
        return
    if heading and not any(heading in _read(root / place) for place, _h, _s in places):
        moves.lost_heading.append((name, places[0][0], line))


def _config_dir() -> Path:
    return Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude")


def _switched_off(value: object) -> bool:
    return str(value).strip().lower() not in ("", "0", "false", "none")


def auto_memory_on(ctx: GitContext) -> bool:
    """Whether Claude Code loads MEMORY.md here: off by `CLAUDE_CODE_DISABLE_AUTO_MEMORY` in the
    environment or a settings file's `env`, or by `autoMemoryEnabled: false`. The founder's
    machine runs with it off, where the index reaches no session on its own."""
    if _switched_off(os.environ.get("CLAUDE_CODE_DISABLE_AUTO_MEMORY", "")):
        return False
    root = ctx.worktree_root
    for settings in (_config_dir() / "settings.json", root / ".claude" / "settings.json",
                     root / ".claude" / "settings.local.json"):
        data = store.read_json(settings, default={})
        if not isinstance(data, dict):
            continue
        env = data.get("env") if isinstance(data.get("env"), dict) else {}
        if _switched_off(env.get("CLAUDE_CODE_DISABLE_AUTO_MEMORY", "")) or \
                data.get("autoMemoryEnabled") is False:
            return False
    return True


def _shown(ctx: GitContext, path: Path) -> str:
    """A path as a person would type it: from the root, from home, or whole."""
    for base, prefix in ((ctx.worktree_root, ""), (Path.home(), "~/")):
        try:
            return prefix + path.relative_to(base).as_posix()
        except ValueError:
            continue
    return str(path)


# `cost`'s name for MEMORY.md, which is no path: `_text_of` reads it from `memory_index`.
MEMORY_AS_LOADED = "MEMORY.md (auto memory, as loaded)"


def _memory_loaded(index: Path) -> bytes:
    """The part of MEMORY.md Claude Code loads: the first 200 lines, at most 25 KB."""
    head = b"".join(index.read_bytes().splitlines(keepends=True)[:MEMORY_LIMIT_LINES])
    return head[:MEMORY_LIMIT_BYTES]


def cost(ctx: GitContext) -> tuple[int, list[tuple[str, int]]]:
    """Bytes loaded at every launch and the files, largest first: `CLAUDE.md` with what it
    imports, `.claude/CLAUDE.md`, every rule without `paths:` (this plugin's own included),
    the founder's `~/.claude/CLAUDE.md` and rules, and MEMORY.md as far as it loads."""
    from . import knowledge

    candidates = [*knowledge.at_launch(ctx), ctx.worktree_root / ".claude" / "CLAUDE.md",
                  _config_dir() / "CLAUDE.md"]
    candidates += [rule.path for rule in rules(ctx) if not rule.paths]
    seen: set[str] = set()
    files: list[tuple[str, int]] = []
    for path in candidates:
        key = hostos.realpath(path)
        if key in seen or not hostos.is_file(path):
            continue
        seen.add(key)
        files.append((_shown(ctx, path), path.stat().st_size))
    index = memory_index(ctx) if auto_memory_on(ctx) else None
    if index is not None:
        files.append((MEMORY_AS_LOADED, len(_memory_loaded(index))))
    files.sort(key=lambda item: -item[1])
    return sum(size for _name, size in files), files


# --- proving it loads -------------------------------------------------------------------------

PROBE_PROMPT = "Read the file {file} with the Read tool, then reply with the single word: done"
PROBE_TIMEOUT = 240
# Headless sessions at once. Fifteen in a row held fuddy's turn 3 min 39 s (#491); each is a model
# call on the founder's account, so a few at a time, not all.
PROBES_AT_ONCE = 4
# `Read` alone, or `Read(pattern)`, in a `permissions.deny` or `permissions.ask` list.
_READ_DENIED = re.compile(r"Read(?:\((.*)\))?", re.DOTALL)


# Lines of a transcript's head read for its first prompt; a probe's is its tenth.
_HEAD_LINES = 64
# A session id as `claude -p` prints it: nothing a glob or a path would read otherwise.
SESSION_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]*")


def kept_transcript(cwd: Path, session: str) -> Path | None:
    projects = _config_dir() / "projects"
    for key in (re.sub(r"[^A-Za-z0-9]", "-", str(cwd)), str(cwd).replace("/", "-")):
        found = projects / key / f"{session}.jsonl"
        if hostos.is_file(found):
            return found
    hits = list(projects.glob(f"*/{session}.jsonl"))
    return hits[0] if hits else None


def _probed(rule: Rule, only: str) -> bool:
    if rule.shown.startswith("~") or not rule.paths:
        return False
    return only in rule.shown


def _probe_one(ctx: GitContext, rule: Rule, target: str, claude: str) -> str:
    """One headless session reads `target`; whether `rule` reached it.

    The session's id is chosen here and passed as `--session-id`, so its transcript is removed
    also when `claude -p` printed nothing to learn it from: killed at `PROBE_TIMEOUT` it had
    already persisted, and only repair 0082 took it, once per clone."""
    chosen = str(uuid.uuid4())
    told = ""
    try:
        try:
            ran = subprocess.run(
                [claude, "-p", PROBE_PROMPT.format(file=target), "--output-format", "json",
                 "--allowedTools", "Read", "--max-turns", "3", "--session-id", chosen],
                cwd=ctx.worktree_root, capture_output=True, text=True, timeout=PROBE_TIMEOUT)
        except FileNotFoundError:
            return f"`{claude}` is not on PATH"
        except subprocess.TimeoutExpired:
            return f"no answer in {PROBE_TIMEOUT} s"
        told = _session_of(ran.stdout)
        session = told or chosen
        return _verdict(rule, kept_transcript(ctx.worktree_root, session))
    finally:
        for session in {chosen, told} - {""}:
            forget_session(session)


def _verdict(rule: Rule, transcript: Path | None) -> str:
    if transcript is None:
        return "the session left no transcript to read"
    try:
        text = transcript.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return "the session's transcript could not be read"
    return "loaded" if str(rule.path) in text else "not loaded"


def forget_session(session: str) -> None:
    """Card 0180: a probe's session, gone once read. Each persisted session is listed in the VS Code
    extension's Sessions as the founder's own, and stayed there for good (31, about 800 KB each). Every
    copy goes, with the folder beside it: one probe's transcript stood under the tree's project folder
    and the main checkout's, byte for byte. `--no-session-persistence` would leave nothing to read."""
    if not SESSION_ID.fullmatch(session):
        return
    for project in (_config_dir() / "projects").glob("*"):
        if hostos.is_dir(project):
            remove_transcript(project / f"{session}.jsonl")


def remove_transcript(transcript: Path) -> None:
    """A session's `<id>.jsonl` and its `<id>/` folder beside it (subagents, tool results)."""
    hostos.unlink(transcript)
    folder = transcript.with_suffix("")
    if hostos.is_dir(folder) and not hostos.is_symlink(folder):
        hostos.remove_tree(folder)


def probe_sessions_left() -> list[Path]:
    """Card 0180: every transcript an earlier probe left in a project folder, for repair 0082. Only a
    session a subprocess started (its `derived-from` record says `via: subprocess`) whose first prompt
    is `PROBE_PROMPT` word for word: a person's session asking the same, or one that only quotes it,
    stays."""
    before, _, after = PROBE_PROMPT.partition("{file}")
    asked = re.compile(re.escape(before) + r"[^\n]+" + re.escape(after))
    projects = _config_dir() / "projects"
    return [path for path in sorted(projects.glob("*/*.jsonl")) if _probe_left(path, asked)]


# Card 0218: where this repository's own live checks start `claude -p`, a directory of the temp
# directory by these prefixes (`tools/checkup.py`, `tools/capture_payloads.py`). Claude Code keeps a
# session's transcript in a project folder named for its directory, so theirs begin so.
# Temp-folder prefixes of tools/checkup.py and tools/capture_payloads.py, not commands: written in
# two parts so the release check that runs every `vbw-<name>` a string names does not run one.
CHECKUP_TEMP_PREFIXES = ("vbw" + "-checkup-", "payload-capture-")


def checkup_sessions_left() -> list[Path]:
    """Card 0218: every transcript this repository's live checks left in a project folder before they
    removed their own, for repair 0084. Only in a folder whose name begins with a
    `CHECKUP_TEMP_PREFIXES` directory of the temp directory, encoded as Claude Code names it, and
    only a session a subprocess started (its `derived-from` record says `via: subprocess`, or, before
    Claude Code wrote that record, its first records say `entrypoint: sdk-cli`), and not touched in
    the last hour: a running checkup resumes its own transcript. A person's session there stays."""
    temp = tempfile.gettempdir()
    starts = tuple(re.sub(r"[^A-Za-z0-9]", "-", os.path.join(where, prefix))
                   for where in sorted({temp, hostos.realpath(temp)}) for prefix in CHECKUP_TEMP_PREFIXES)
    projects = _config_dir() / "projects"
    return [path for path in sorted(projects.glob("*/*.jsonl"))
            if path.parent.name.startswith(starts) and _quiet_for_an_hour(path)
            and _started_by_a_subprocess(path)]


def _quiet_for_an_hour(path: Path) -> bool:
    try:
        return time.time() - path.stat().st_mtime > 3600
    except OSError:
        return False


def _started_by_a_subprocess(path: Path) -> bool:
    return any((entry.get("type") == "derived-from" and _by_subprocess(entry))
               or entry.get("entrypoint") == "sdk-cli" for entry in _head_of(path))


def _probe_left(path: Path, asked: re.Pattern[str]) -> bool:
    by_subprocess = False
    for entry in _head_of(path):
        if entry.get("type") == "derived-from":
            by_subprocess = by_subprocess or _by_subprocess(entry)
        elif entry.get("type") == "user":
            return by_subprocess and bool(asked.fullmatch(_prompt_of(entry)))
    return False


def _head_of(path: Path) -> Iterator[dict]:
    """A transcript's first `_HEAD_LINES` records, read as asked for, up to the first that is no
    JSON object: a probe's prompt is its tenth line, and a transcript runs to megabytes."""
    try:
        with open(path, encoding="utf-8", errors="replace") as lines:
            for _n, line in zip(range(_HEAD_LINES), lines):
                try:
                    entry = json.loads(line)
                except ValueError:
                    return
                if not isinstance(entry, dict):
                    return
                yield entry
    except OSError:
        return


def _by_subprocess(entry: dict) -> bool:
    sessions = entry.get("sessions")
    return isinstance(sessions, list) and any(
        isinstance(one, dict) and one.get("via") == "subprocess" for one in sessions)


def _prompt_of(entry: dict) -> str:
    message = entry.get("message")
    content = message.get("content") if isinstance(message, dict) else None
    if isinstance(content, list):
        content = "".join(str(part.get("text") or "") for part in content if isinstance(part, dict))
    return content if isinstance(content, str) else ""


def _session_of(stdout: str) -> str:
    try:
        answer = json.loads(stdout)
    except ValueError:
        return ""
    return str(answer.get("session_id") or "") if isinstance(answer, dict) else ""


@dataclass(frozen=True)
class _Glob:
    """A deny pattern below the directory it is anchored at (no leading slash, "" for the
    filesystem root). The directory is a place, never part of the pattern: pasted into it, a
    project at `re[p]o` or `a{b,c}` matched nothing and every deny was off there."""

    anchor: str
    regex: re.Pattern[str]

    def reaches(self, path: str) -> bool:
        if self.anchor:
            if not path.startswith(self.anchor + "/"):
                return False
            path = path[len(self.anchor) + 1:]
        return self.regex.fullmatch(path) is not None


@dataclass(frozen=True)
class _Denied:
    """One settings file's `Read` deny rules, over an absolute path without its leading slash.
    `anchored` (`//p`, `~/p`, `/p`, a bare `Read`) no `!` reaches; `relative` (`p`, `./p`)
    in the order written, each with whether it is a `!` carve-out."""

    anchored: tuple[_Glob, ...]
    relative: tuple[tuple[_Glob, bool], ...]

    def blocks(self, root: str, name: str) -> bool:
        """Gitignore's reading: the last relative rule to match a path decides it, and a file
        under a folder so blocked stays blocked whatever matches the file itself."""
        if any(glob.reaches(f"{root}/{name}") for glob in self.anchored):
            return True
        place = root
        for part in name.split("/"):
            place = f"{place}/{part}"
            last = False
            for glob, frees in self.relative:
                if glob.reaches(place):
                    last = not frees
            if last:
                return True
        return False


def _posix(path: Path) -> str:
    """An absolute path as Claude Code matches rules against it: resolved, in POSIX form, a
    Windows drive as `/c/...` (`C:\\Users\\alice` is `/c/Users/alice`), no trailing slash."""
    text = hostos.resolve(path).as_posix().rstrip("/")
    drive = re.fullmatch(r"([A-Za-z]):(/.*)?", text)
    return f"/{drive.group(1).lower()}{drive.group(2) or ''}" if drive else text


def _read_denied(ctx: GitContext) -> Callable[[str], bool]:
    """Whether the founder's or the project's `permissions.deny` or `permissions.ask` keeps `Read`
    from a tracked file in the probe's `claude -p`. An ask rule outranks `--allowedTools Read` and
    is auto-approved in no mode, and a headless run has no one to answer it, so it is denied there
    (permissions.md, "Manage permissions"; permission-modes.md, "Actions no mode auto-approves";
    headless.md). The local file is read where Claude Code reads it (`_local_settings`).

    Patterns (code.claude.com/docs/en/permissions.md, "How path patterns match"). Where a pattern anchors:
    `//p` at the filesystem root, `~/p` at home, `/p` at its settings file's source (the config
    dir for the founder's, the project root for the project's and the local), `p` or `./p` at the
    current directory, the root here. Depth: a bare name matches at any depth (`.env` is
    `**/.env`), and in a deny rule one folder then `/**` does too (`src/**` blocks
    `vendor/pkg/src/lib.js`); every other shape only where anchored. A bare `Read` is every file,
    and a folder named covers what is under it. A `!p` carves what it matches out of the `p` and
    `./p` rules before it in the same file, read from the current directory whatever follows the
    `!`, and reopens nothing under a folder those rules block."""
    root = _posix(ctx.worktree_root)
    home = _posix(Path.home())
    sources = [(_config_dir() / "settings.json", _posix(_config_dir())),
               (ctx.worktree_root / ".claude" / "settings.json", root),
               *((local, root) for local in _local_settings(ctx))]
    each = [_denied_in(settings, key, root, home, source)
            for settings, source in sources for key in ("deny", "ask")]
    bare = root.lstrip("/")
    return lambda name: any(one.blocks(bare, name) for one in each)


def _local_settings(ctx: GitContext) -> list[Path]:
    """Where Claude Code reads `.claude/settings.local.json` from (settings.md, "Where Claude Code
    keeps the local file in a git repository"): the repository root, in a worktree the main
    checkout's, and beside it a file a version before 2.1.211 left in the starting directory.
    The file stays in the starting directory alone on Windows, with the repository root at home,
    or where the root, its `.git` or its `.claude` is not the founder's own. A `/p` in either is
    anchored at the session's directory, not the root (the caller passes it)."""
    here = ctx.worktree_root / ".claude" / "settings.local.json"
    top = main_checkout(ctx)
    if (hostos.windows() or hostos.resolve(top) == hostos.resolve(Path.home())
            or not _owned(top, top / ".git", top / ".claude")
            or hostos.resolve(top) == hostos.resolve(ctx.worktree_root)):
        return [here]
    return [here, top / ".claude" / "settings.local.json"]


def _owned(*entries: Path) -> bool:
    """Every entry that exists belongs to this user; one not there is nobody else's."""
    me = os.getuid()
    for entry in entries:
        try:
            if os.lstat(entry).st_uid != me:
                return False
        except OSError:
            continue
    return True


def _read_patterns(settings: Path, key: str) -> list[str]:
    """The `Read` patterns of a settings file's `permissions.<key>`, in order; "" for a bare `Read`."""
    data = store.read_json(settings, default={})
    block = data.get("permissions") if isinstance(data, dict) else None
    entries = block.get(key) if isinstance(block, dict) else None
    found = (_READ_DENIED.fullmatch(str(entry).strip())
             for entry in (entries if isinstance(entries, list) else ()))
    return [(one.group(1) or "").strip() for one in found if one]


def _denied_in(settings: Path, key: str, root: str, home: str, source: str) -> _Denied:
    anchored: list[_Glob] = []
    relative: list[tuple[_Glob, bool]] = []
    for pattern in _read_patterns(settings, key):
        anchor, glob, where = _deny_glob(pattern, root, home, source)
        if where == "anchored":
            anchored.append(_Glob(anchor.strip("/"), glob_regex(glob)))
        else:
            relative.append((_Glob(anchor.strip("/"), _gitignore_regex(glob)), where == "carve-out"))
    return _Denied(tuple(anchored), tuple(relative))


def _deny_glob(pattern: str, root: str, home: str, source: str) -> tuple[str, str, str]:
    """(the directory it is anchored at, the glob below it, "anchored" / "relative" /
    "carve-out") of one `Read` deny pattern."""
    if pattern in ("", "*"):
        return "", "**", "anchored"
    if pattern.startswith("!"):
        carved = pattern[1:]
        if carved.startswith("/"):
            return root, carved.lstrip("/"), "carve-out"
        return root, _relative_glob(carved), "carve-out"
    if pattern.startswith("//"):
        return "", pattern[2:], "anchored"
    if pattern.startswith("~/"):
        return home, pattern[2:], "anchored"
    if pattern.startswith("/"):
        return source, pattern[1:], "anchored"
    return root, _relative_glob(pattern), "relative"


def _relative_glob(pattern: str) -> str:
    relative = pattern.removeprefix("./")
    if "/" not in relative.rstrip("/") or re.fullmatch(r"[^/]+/\*\*", relative):
        return f"**/{relative}"
    return relative


@functools.lru_cache(maxsize=512)
def _gitignore_regex(pattern: str) -> re.Pattern[str]:
    """A relative deny or carve-out as gitignore reads it: the path it names and nothing under
    it, and a trailing `/**` what is inside the folder, not the folder (`/.+`, as ignore@7 and
    Claude Code 2.1.337's own matcher compile it). What is under a blocked folder is
    `_Denied.blocks`' walk, so `infra/**` then `!infra/.env.example` frees that file, while
    `secrets/**` then `!secrets/public/**` still blocks `secrets/public` and all in it."""
    alternatives = ["".join("/.+" if token == "/**" else _token_regex(token)
                            for token in _TOKEN.findall(one))
                    for one in _expand(pattern.strip().rstrip("/"))]
    return re.compile("(?:" + "|".join(alternatives) + ")")


def _planned(rule: Rule, tracked: list[str], denied: Callable[[str], bool]) -> tuple[str, str]:
    """(the file to read, or "" and why none): the first tracked match a session may read."""
    matched = [name for name in tracked if matches(rule, name)]
    if not matched:
        return "", "no tracked file matches its paths"
    target = next((name for name in matched if not denied(name)), "")
    if target:
        return target, ""
    return "", (f"all {len(matched)} tracked files its paths match are denied to Read by "
                "permissions.deny, or held by permissions.ask, which a headless session cannot "
                "answer, so none can be probed")


def probe(ctx: GitContext, only: str = "", claude: str = "claude") -> list[tuple[str, str, str]]:
    """Ask a real headless session to read one file per scoped rule, and look in its transcript
    for the rule's text having been attached: (rule, file, "loaded" / "not loaded" / why not).

    The one check that does not take Claude Code's loading on trust. A rule whose globs match
    nothing tracked is named here as such, as `problems` names it. The file read is the first
    tracked match `permissions.deny` and `permissions.ask` let a headless session read: a refused
    read attaches no rule, and was reported "not loaded" (#491). `PROBES_AT_ONCE` sessions run at a time, in rule order.
    """
    tracked = _tracked(ctx)
    denied = _read_denied(ctx)
    planned = [(rule, *_planned(rule, tracked, denied))
               for rule in rules(ctx) if _probed(rule, only)]
    with ThreadPoolExecutor(max_workers=PROBES_AT_ONCE) as pool:
        verdicts = list(pool.map(lambda one: one[2] or _probe_one(ctx, one[0], one[1], claude),
                                 planned))
    out: list[tuple[str, str, str]] = []
    for (rule, target, _said), verdict in zip(planned, verdicts):
        out.append((rule.shown, target, verdict))
        if verdict.endswith("is not on PATH"):
            break
    return out


# --- one service, connected more than once ----------------------------------------------------

def _claude_json() -> dict:
    config = os.environ.get("CLAUDE_CONFIG_DIR")
    data = store.read_json(Path(config) / ".claude.json" if config else Path.home() / ".claude.json",
                           default={})
    return data if isinstance(data, dict) else {}


def _servers_in(block: object, prefix: str, scope: str) -> list[tuple[str, str, str]]:
    """(name as `/mcp` shows it, what it connects to, scope) for each server in an `mcpServers`."""
    out = []
    for name, spec in (block.items() if isinstance(block, dict) else ()):
        if not isinstance(spec, dict):
            continue
        target = str(spec.get("url") or " ".join([str(spec.get("command") or ""),
                                                   *map(str, spec.get("args") or [])])).strip()
        if target:
            out.append((prefix + str(name), target, scope))
    return out


def _denied(ctx: GitContext) -> set[str]:
    names: set[str] = set()
    for settings in (_config_dir() / "settings.json", ctx.worktree_root / ".claude" / "settings.json",
                     ctx.worktree_root / ".claude" / "settings.local.json"):
        data = store.read_json(settings, default={})
        entries = data.get("deniedMcpServers") if isinstance(data, dict) else None
        names |= {str(entry.get("serverName")) for entry in (entries or [])
                  if isinstance(entry, dict) and entry.get("serverName")}
    return names


def mcp_servers(ctx: GitContext) -> list[tuple[str, str, str]]:
    """Every MCP server a session here connects to that this machine's files name: the founder's
    (`~/.claude.json`), this project's local entry there, `.mcp.json`, and each enabled plugin's.
    Denied ones are left out; claude.ai connectors arrive at runtime and are not on disk."""
    data = _claude_json()
    found = _servers_in(data.get("mcpServers"), "", "user")
    project = (data.get("projects") or {}).get(str(ctx.worktree_root)) if isinstance(
        data.get("projects"), dict) else None
    found += _servers_in((project or {}).get("mcpServers"), "", "local")
    shared = store.read_json(ctx.worktree_root / ".mcp.json", default={})
    found += _servers_in(shared.get("mcpServers") if isinstance(shared, dict) else None, "",
                         "project")
    for plugin_id, copy in _plugin_copies(ctx.worktree_root, Path.home()):
        declared = store.read_json(copy / ".mcp.json", default={})
        name = plugin_id.partition("@")[0]
        found += _servers_in(declared.get("mcpServers") if isinstance(declared, dict) else None,
                             f"plugin:{name}:", "plugin")
    denied = _denied(ctx)
    return [server for server in found if server[0] not in denied]


def _plugin_copies(root: Path, home: Path) -> list[tuple[str, Path]]:
    """(`<plugin>@<marketplace>`, the copy Claude Code unpacked last) for each plugin the settings
    enable: `<plugins>/cache/<marketplace>/<plugin>/<version>/`."""
    cache = Path(os.environ.get("CLAUDE_CODE_PLUGIN_CACHE_DIR") or home / ".claude" / "plugins")
    found = []
    for plugin_id in _enabled_plugins(root, home):
        name, _, marketplace = plugin_id.partition("@")
        copy = _unpacked(cache / "cache" / marketplace / name)
        if copy is not None:
            found.append((plugin_id, copy))
    return found


def _enabled_plugins(root: Path, home: Path) -> list[str]:
    """`<plugin>@<marketplace>` for each plugin `enabledPlugins` turns on: the user's settings,
    then the project's, then the project's local file, a later one overriding an earlier."""
    enabled: dict[str, bool] = {}
    for settings in (home / ".claude" / "settings.json", root / ".claude" / "settings.json",
                     root / ".claude" / "settings.local.json"):
        data = store.read_json(settings, default={})
        plugins = data.get("enabledPlugins") if isinstance(data, dict) else None
        for plugin_id, on in (plugins.items() if isinstance(plugins, dict) else ()):
            if "@" in str(plugin_id) and isinstance(on, bool):
                enabled[str(plugin_id)] = on
    return sorted(plugin_id for plugin_id, on in enabled.items() if on)


def _unpacked(plugin_dir: Path) -> Path | None:
    """The newest version directory of a plugin in the cache that the CLI has not marked as
    superseded. Newest by time, since a version may be a commit's twelve characters."""
    try:
        copies = [path for path in plugin_dir.iterdir()
                  if hostos.is_dir(path) and not hostos.exists(path / ".orphaned_at")]
    except OSError:
        return None
    return max(copies, key=lambda path: path.stat().st_mtime, default=None)


def _service(target: str) -> str:
    """What a server connects to, as one service: a URL's domain without its subdomain
    (`search.parallel.ai` and `mcp.parallel.ai` are both Parallel), a command as written."""
    host = re.match(r"https?://([^/:?#]+)", target)
    if not host:
        return target
    labels = host.group(1).lower().split(".")
    return ".".join(labels[-2:])


def duplicate_servers(ctx: GitContext) -> list[str]:
    """One line per service connected more than once: each copy brings its tools, and its
    instructions, into every session. Two entries with the same URL are one connection, as
    Claude Code merges them; two URLs of one service are two."""
    groups: dict[str, dict[str, tuple[str, str, str]]] = {}
    for server in mcp_servers(ctx):
        groups.setdefault(_service(server[1]), {}).setdefault(server[1], server)
    out = []
    for service, by_target in sorted(groups.items()):
        if len(by_target) < 2:
            continue
        named = ", ".join(f"`{name}` ({scope})" for name, _t, scope in by_target.values())
        out.append(f"{service} is connected {len(by_target)} times: {named}. Keep one; "
                   "`deniedMcpServers` in ~/.claude/settings.json turns the others off by name.")
    return out
