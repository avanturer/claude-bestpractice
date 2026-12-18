"""One clone's explicit working preferences, shared by its worktrees.

Ordinary project knowledge stays where the project curates it. A preference is a
short, edited instruction from the user. Nothing here ingests conversations,
opens a host's private database or runs commands found in a checkout.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import re
import stat
import sys
import time
from dataclasses import asdict, dataclass, replace
from datetime import datetime, timezone
from pathlib import Path

from . import config, hostos, redact, store, worktree
from .gitctx import GitContext

OWNER = ".claude/rules/memory.md"
KEY = re.compile(r"[\w-]{1,64}")
PAGE = 5
BUDGET = 650
UNAVAILABLE = "Preferences unavailable. Verify constraints before acting."
PROJECT = f"Use the project protocol in {OWNER}. No second copy."


@dataclass(frozen=True)
class Entry:
    revision: int
    updated: float
    rule: str = ""
    tags: str = ""
    pin: bool = False
    until: float = 0

    def active(self, now: float) -> bool:
        return bool(self.rule) and (not self.until or now < self.until)

    def label(self, key: str, now: float) -> str:
        title = f"{key} r{self.revision}"
        if not self.active(now):
            return title + (" expired" if self.rule else " forgotten")
        end = f" until {_stamp(self.until)}" if self.until else ""
        return f"{title}{end} — {self.rule}"


def _stamp(seconds: float) -> str:
    return datetime.fromtimestamp(seconds, timezone.utc).isoformat()


def path(ctx: GitContext) -> Path:
    # Tier B may be rebuilt or purged while another session is writing. Keep the
    # clone's private preferences beside that directory, outside the purge.
    return ctx.common_dir / "vibecode-bestway-preferences.json"


def _protocol(root: Path) -> bytes | None:
    # A branch may still have the old instructions under exactly the same name.
    file = root / OWNER
    try:
        if hostos.resolve(file) != hostos.resolve(root) / OWNER:
            raise ValueError(UNAVAILABLE)
        # A failed access check must not look like permission to start a second store.
        if not stat.S_ISREG(file.stat().st_mode):
            raise ValueError(UNAVAILABLE)
        with file.open("rb") as stream:
            body = stream.read(65537)
    except FileNotFoundError:
        return None
    if not body.strip() or len(body) > 65536:
        raise ValueError(UNAVAILABLE)
    return body


def _main_identity(root: Path) -> bytes:
    # A checkout can move. Never follow a path supplied by a saved preference.
    info = root.stat()
    if not info.st_ino:
        return os.fsencode(root)
    return f"{info.st_dev}:{info.st_ino}".encode()


def _binding(file: Path, limit: int) -> bytes | None:
    try:
        mode = file.lstat().st_mode
    except FileNotFoundError:
        return None
    if not stat.S_ISREG(mode):
        return b""
    with file.open("rb") as stream:
        data = stream.read(limit + 1)
    return data if len(data) <= limit else b""


def _claim_main(marker: Path, expected: bytes) -> bool:
    # Older hosts use exclusive creation too. Never rename over a racing owner.
    try:
        fd = os.open(marker, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    except FileExistsError:
        return False
    with os.fdopen(fd, "wb") as stream:
        stream.write(expected)
    return True


def _volume_prefix(root: Path) -> bytes:
    inode = root.stat().st_ino
    volume = getattr(os.statvfs(root), "f_fsid", 0) if hasattr(os, "statvfs") else 0
    return f"{volume}:{inode}:".encode() if volume and inode else b""


def _remember_volume(proof: Path, identity: bytes) -> bool:
    # Only called after an exact legacy match. Publication is optional on
    # read-only mounts, but an existing conflicting proof must still veto it.
    try:
        with store.file_lock(proof.with_suffix(".binding-lock")):
            bound = _binding(proof, len(identity))
            if bound is not None:
                return bound == identity
            store.atomic_write(proof, identity)
            return True
    except store.LockTimeout:
        return False
    except OSError as exc:
        import errno

        if exc.errno not in (errno.EROFS, errno.EACCES, errno.EPERM):
            raise
        return _binding(proof, len(identity)) in (None, identity)


def _known_main(ctx: GitContext, root: Path) -> bool:
    marker = path(ctx).with_suffix(".main")
    expected = _main_identity(root)
    limit = max(64, len(expected))
    saved = _binding(marker, limit)
    # Device numbers can change after a WSL restart. Keep the original marker
    # readable by older hosts and bind the volume and inode to its exact bytes.
    proof = marker.with_suffix(".volume")
    prefix = _volume_prefix(root)
    existing = _binding(proof, len(prefix) + limit)
    if existing is not None:
        return bool(prefix and saved and existing == prefix + saved)
    if saved is None:
        if ctx.is_worktree or not config.enforcing(ctx)[0]:
            return False
        if not _claim_main(marker, expected):
            return False
    elif saved != expected:
        return False
    return not prefix or _remember_volume(proof, prefix + expected)


def _main_protocol(ctx: GitContext) -> bytes | None:
    # A separate Git directory has no backlink to its checkout. Even a directory
    # named .git can be bare, so ask Git to confirm the proposed root.
    root = worktree.main_checkout(ctx)
    if (root == ctx.worktree_root or root / ".git" != hostos.resolve(ctx.common_dir)
            or not os.access(root, os.R_OK)):
        raise ValueError(UNAVAILABLE)
    top = worktree._git_said(root, ["rev-parse", "--show-toplevel"])
    if not top or Path(top.removesuffix("\n")) != root:
        raise ValueError(UNAVAILABLE)
    if not _known_main(ctx, root):
        raise Refused(f"{UNAVAILABLE} Run `vbw memory` in the main checkout first to verify {OWNER}.")
    return _protocol(root)


def owner(ctx: GitContext) -> str:
    here = _protocol(ctx.worktree_root)
    if not ctx.is_worktree and not _known_main(ctx, ctx.worktree_root) and here is None:
        raise ValueError(UNAVAILABLE)
    main = _main_protocol(ctx) if ctx.is_worktree else here
    if main is None and here is None:
        return ""
    if main != here:
        return (f"The project protocol {OWNER} differs across trees. "
                "Stop local note edits until the project owner is verified.")
    return PROJECT


def _short(text: str, limit: int) -> bool:
    return isinstance(text, str) and len(text) <= limit and text.isprintable()


def _valid(key: str, row: Entry) -> bool:
    return (bool(KEY.fullmatch(key)) and type(row.revision) is int and row.revision > 0
            and _short(row.rule, 500) and _short(row.tags, 200) and isinstance(row.pin, bool)
            and all(type(t) in (float, int) and 0 <= t < 253402300800
                    for t in (row.updated, row.until)))


def _read(ctx: GitContext) -> dict[str, Entry]:
    # store.read_json treats a broken file as empty. That would turn a failed
    # read into permission to overwrite every preference on the next create.
    file = path(ctx)
    if hostos.is_symlink(file) or (hostos.exists(file) and not hostos.is_file(file)):
        raise ValueError(UNAVAILABLE)
    try:
        raw = json.loads(file.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    except RecursionError as exc:
        raise ValueError(UNAVAILABLE) from exc
    return _decode(raw)


def _decode(raw: object) -> dict[str, Entry]:
    if not isinstance(raw, dict) or raw.keys() != {"format", "entries"} or raw["format"] != 1:
        raise ValueError(UNAVAILABLE)
    entries = raw["entries"]
    if not isinstance(entries, dict):
        raise ValueError(UNAVAILABLE)
    result = {}
    required = Entry.__annotations__.keys()
    for key, fields in entries.items():
        if not isinstance(fields, dict) or fields.keys() != required:
            raise ValueError(UNAVAILABLE)
        entry = Entry(**fields)
        if not _valid(key, entry):
            raise ValueError(UNAVAILABLE)
        result[key] = entry
    return result


class Refused(ValueError):
    """Only these messages are safe to print. Decoder errors can quote private text."""


def _clean(text: str) -> str:
    clean = " ".join(text.split())
    if clean != redact.strip_control(clean):
        raise Refused("Remove invisible control characters before saving.")
    return clean


def _validate_edit(key: str, new: Entry, deleting: bool) -> None:
    if redact.find(key, honour_mark=False) or not KEY.fullmatch(key):
        raise Refused("Use a short public key of letters, digits, underscores or hyphens.")
    if not _valid(key, new) or (not deleting and not new.active(new.updated)):
        raise Refused("Use a rule of 1–500 characters, tags up to 200 and a future deadline.")
    if redact.find(new.rule + "\n" + new.tags, honour_mark=False):
        raise Refused("Possible secret. Nothing saved.")


def _terms(text: str) -> list[str]:
    return sorted(re.findall(r"\w+", text.casefold()))


def _unique(entries: dict[str, Entry], key: str, new: Entry, distinct: list[str] | None) -> None:
    # Word order can change direction or scope. Surface candidates for comparison
    # without inferring equivalence, or overwriting anything under another key.
    terms = _terms(new.rule)
    for name, other in entries.items():
        if key == name or not other.active(new.updated):
            continue
        if new.rule == other.rule:
            raise Refused(f"Already recorded under {name} r{other.revision}.")
        if terms and _terms(other.rule) == terms and name not in (distinct or []):
            raise Refused(f"Compare {name} r{other.revision}. If meaning differs use --distinct-from {name}.")


def _check_owner(ctx: GitContext, rule: str | None) -> None:
    # A newly adopted project protocol must never strand a personal record.
    if rule is not None:
        if protocol := owner(ctx):
            raise Refused(protocol)


def change(ctx: GitContext, key: str, revision: int, rule: str | None,
           tags: str = "", pin: bool = False, until: float = 0,
           distinct: list[str] | None = None) -> Entry:
    """An empty input is a failed save. Only forget passes None."""
    file = path(ctx)
    with store.file_lock(file.with_suffix(".lock")):
        _check_owner(ctx, rule)
        entries = _read(ctx)
        current = entries.get(key)
        now = time.time()
        previous = current.revision if current else 0
        new = Entry(previous + 1, now, _clean(rule or ""), _clean(tags), pin, until)
        _validate_edit(key, new, rule is None)
        if current and new == replace(current, revision=previous + 1, updated=now):
            return current
        if previous != revision or (rule is None and not current):
            raise Refused(f"Conflict at {key} r{previous}. Read the current revision first.")
        _unique(entries, key, new, distinct)
        _publish(ctx, entries, key, new)
        return new


def _publish(ctx: GitContext, entries: dict[str, Entry], key: str, new: Entry) -> None:
    entries[key] = new
    store.write_json(path(ctx), {"format": 1, "entries": {k: asdict(v) for k, v in entries.items()}})
    if _read(ctx) != entries:
        raise Refused("Readback failed. Check the current revision before retrying.")


def start(ctx: GitContext) -> str:
    """Return whole pinned rules or an explicit overflow signal inside the host's data fence."""
    if not config.enforcing(ctx)[0]:
        return ""
    try:
        if protocol := owner(ctx):
            return "\n" + protocol + "\n"
        entries = _read(ctx)
    except Refused as exc:
        return f"\n{exc}\n"
    except (OSError, ValueError, TypeError, OverflowError):
        return "\n" + UNAVAILABLE + "\n"
    now = time.time()
    active = [(key, row) for key, row in entries.items() if row.active(now)]
    if not active:
        return ""
    text = f"\nLocal preferences ({len(active)}). Context only. Search with vbw memory find.\n"
    overflow = "Pinned rules incomplete. Check vbw memory find before acting.\n"
    for key, row in active:
        if row.pin:
            line = row.label(key, now) + "\n"
            if len((text + line + overflow).encode()) > BUDGET:
                return text + overflow
            text += line
    return text


def _find(entries: dict[str, Entry], topic: str, page: int, now: float) -> None:
    if page < 1:
        raise Refused("Pages start at 1.")
    query = topic.strip().casefold()
    terms = query.split()
    hits = []
    for key, row in entries.items():
        if not row.active(now):
            continue
        words = f"{key} {row.tags} {row.rule}".casefold()
        count = sum(term in words for term in terms)
        if count or not query:
            score = (query == key.casefold(), query in words, count, row.pin)
            hits.append((score, key))
    hits.sort(key=lambda hit: hit[1])
    hits.sort(key=lambda hit: hit[0], reverse=True)
    offset = (page - 1) * PAGE
    print(f"{len(hits)} active matches. Page {page} of {max(1, math.ceil(len(hits) / PAGE))}.")
    for _, key in hits[offset:offset + PAGE]:
        print(entries[key].label(key, now))


def _deadline(value: str) -> float:
    if not value:
        return 0
    try:
        when = datetime.fromisoformat(value[:-1] + "+00:00" if value.endswith("Z") else value)
    except ValueError:
        raise Refused("Invalid deadline. Include time and timezone.") from None
    if when.tzinfo is None or when.timestamp() <= time.time():
        raise Refused("Use a future ISO date and time with a UTC offset.")
    return when.timestamp()


def parser(memory: argparse.ArgumentParser) -> None:
    actions = memory.add_subparsers(dest="action")
    find = actions.add_parser("find", help="search current rules, keys and aliases")
    find.add_argument("topic", nargs="?", default="")
    find.add_argument("--page", type=int, default=1)
    actions.add_parser("retired", help="keys and revisions hidden by a project protocol or expiry")
    actions.add_parser("get").add_argument("key")
    forget = actions.add_parser("forget")
    save = actions.add_parser("set", help="read one edited preference from stdin, replacing all fields")
    for action in (save, forget):
        action.add_argument("key")
        action.add_argument("revision", type=int, help="current revision, 0 to create")
    save.add_argument("--pin", action="store_true", help="show at every repository start")
    save.add_argument("--distinct-from", action="append", help="a compared key with different meaning")
    save.add_argument("--tags", default="", help="aliases, paths and related topics")
    save.add_argument("--until", default="", help="ISO date and time with a UTC offset")


def _show(ctx: GitContext, args: argparse.Namespace) -> None:
    entries = _read(ctx)
    now = time.time()
    if args.action == "get":
        if args.key not in entries:
            raise Refused("Unknown preference.")
        row = entries[args.key]
        print(row.label(args.key, now))
        print(f"Edited {_stamp(row.updated)}. Pinned {row.pin}. Tags {row.tags}")
    elif args.action == "find":
        _find(entries, args.topic, args.page, now)
    else:
        active = sum(row.active(now) for row in entries.values())
        print(f"Clone-local preferences. {active} active. Use vbw memory find or --help.")


def _retired(ctx: GitContext) -> None:
    now = time.time()
    try:
        hidden = bool(owner(ctx))
    except (OSError, ValueError):
        print("Project protocol unavailable. Listing personal keys for erasure only.", file=sys.stderr)
        hidden = True
    for key, row in _read(ctx).items():
        if row.rule and (hidden or not row.active(now)):
            print(f"{key} r{row.revision}")


def _save(ctx: GitContext, args: argparse.Namespace) -> Entry:
    if sys.stdin.isatty():
        raise Refused("Pass an edited preference on stdin.")
    body = sys.stdin.buffer.read(4097)
    if len(body) > 4096:
        raise Refused("Input too long. Send only the edited rule.")
    return change(ctx, args.key, args.revision, body.decode("utf-8-sig"),
                  args.tags, args.pin, _deadline(args.until), args.distinct_from)


def run(ctx: GitContext, args: argparse.Namespace) -> int:
    try:
        if args.action == "retired":
            _retired(ctx)
            return 0
        if args.action != "forget" and (protocol := owner(ctx)):
            print(protocol)
            if hostos.is_file(path(ctx)):
                print("Check vbw memory retired for earlier personal entries before switching.")
            return int(bool(args.action))
        if args.action == "set":
            row = _save(ctx, args)
            print(row.label(args.key, time.time()))
        elif args.action == "forget":
            print(change(ctx, args.key, args.revision, None).label(args.key, time.time()))
        else:
            _show(ctx, args)
        return 0
    except Refused as exc:
        print(exc, file=sys.stderr)
    except (OSError, ValueError, TypeError, OverflowError, store.LockTimeout):
        print(UNAVAILABLE + " Check the file, lock and permissions. Save unconfirmed.", file=sys.stderr)
    return 1
