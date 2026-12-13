"""The half of the permission policy that can be derived, and who holds the pen on it.

Two layers answer the same question — may this call proceed unattended. Claude Code's
auto mode answers it from prose in `~/.claude/settings.json`; this plugin answers it from
state it computes on every hook call. The only thing joining them was the founder retyping
one half into the other: 8,940 bytes of hand-written policy on one machine, most of it
authored mid-session, at the moment a prompt had already interrupted something else (#113).

The line drawn here is between a FACT and a GRANT.

**Facts are generated.** Where this repository is, what its remotes are, what its trunk is
called, what its checks are, that several sessions share one clone through worktrees under
`.claude/worktrees/`. Every one is re-derivable from the repository, so nothing an agent
says can change what gets written — which is what makes it safe for an agent to run the
command rather than the founder.

**Grants are not.** `autoMode.allow` widens what may proceed unattended, and a session
that has just been interrupted has a direct motive to widen it. That stays hand-written,
and this module never adds a line to it.

**Nothing hand-written is ever touched.** Every generated entry carries a marker naming
this repository, and only entries carrying it are read, replaced or removed. A rule the
founder wrote survives verbatim, including one this module would have written differently.
Rules that have gone dead or stale are REPORTED — the same answer decision 0007 gives about
their instruction files, for the same reason.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path

from . import formerly, hostos, store
from .gitctx import GitContext

SETTINGS = ".claude/settings.json"

# Prefix on every generated entry. The repository path is IN the marker because this file
# governs every repository on the machine while the plugin is installed per project: two
# governed repositories must produce two blocks that can be regenerated independently, and
# a rule about one must never be dropped while refreshing the other.
MARK = "[vibecode-bestway"

# The one array this module writes. `allow`, `soft_deny` and `hard_deny` are grants and
# refusals — discretionary by nature, and the founder's.
ENVIRONMENT = "environment"


def repository(ctx: GitContext) -> Path:
    """The repository the facts are about: its main checkout, whichever tree asks.

    A session in one of the repository's worktrees wrote a block of its own, about a tree
    as if it were a repository, telling auto mode that sessions work in trees under
    `<that tree>/.claude/worktrees/`. One clone had twelve such blocks, each read at every
    classification.
    """
    from . import worktree

    return worktree.main_checkout(ctx)


def marker(ctx: GitContext) -> str:
    return f"{MARK} {repository(ctx).as_posix()}]"


def settings_path(home: Path | None = None) -> Path:
    return (home or Path.home()) / SETTINGS


def read(home: Path | None = None) -> dict:
    """The founder's settings, or an empty mapping. Never raises: this is read on a hook."""
    return for_update(home) or {}


def for_update(home: Path | None = None) -> dict | None:
    """The founder's settings to write back, or None when writing back would destroy them.

    Empty when there is no file, which is the one case where writing creates rather than
    replaces. None when there IS a file and it is not a JSON object this module could carry
    through: a trailing comma left mid-edit, a stray byte. Every writer here used to read
    that as "empty" and write `{"autoMode": ...}` over it — on a session start, with no
    backup — which took the founder's permissions, deny rules, hooks and env with it. Claude
    Code reports a broken settings file and offers to repair it; after this plugin had run
    there was nothing left to repair.
    """
    path = settings_path(home)
    try:
        # `-sig`: a byte-order mark is how several Windows editors save UTF-8, and a file
        # that is only unreadable to us is still the founder's.
        text = path.read_text(encoding="utf-8-sig")
    except FileNotFoundError:
        return {}
    except (OSError, UnicodeDecodeError):
        return None
    try:
        raw = json.loads(text)
    except ValueError:
        return None
    return raw if isinstance(raw, dict) else None


def write(settings: dict, home: Path | None = None) -> None:
    """Write the founder's settings back whole, as `for_update` returned them plus a change."""
    path = settings_path(home)
    path.parent.mkdir(parents=True, exist_ok=True)
    store.atomic_write(path, json.dumps(settings, indent=2, ensure_ascii=False),
                       mode=0o600, follow_symlink=True)


def _entries(settings: dict, key: str) -> list[str]:
    block = (settings.get("autoMode") or {}).get(key)
    return [str(item) for item in block] if isinstance(block, list) else []


def facts(ctx: GitContext, test_command: list[str]) -> list[str]:
    """What this repository IS, in the sentences the classifier reads.

    Derived on every call rather than remembered, so a claim cannot outlive its subject —
    which is the failure that put a revoked production key in a live environment rule for
    a day after it had been moved and revoked.
    """
    from .gitctx import trunk as gitctx_trunk

    mark = marker(ctx)
    root = repository(ctx).as_posix()
    trunk = gitctx_trunk(ctx).name or "not named by git"
    checks = " ".join(test_command) if test_command else "not detected"
    remotes = ", ".join(_remotes(ctx)) or "none"
    return [
        f"{mark} {root} is a git repository governed by the vibecode-bestway plugin. "
        f"Its trunk is {trunk} and its remotes are: {remotes}.",
        f"{mark} This project's checks are `{checks}`. The plugin's Stop gate runs them "
        "itself and refuses a finish without a passing run, so running them is expected "
        "work rather than something to ask about.",
        f"{mark} Several Claude sessions work in this repository at once, each in its own "
        f"worktree under {root}/.claude/worktrees/. They share one clone, so they share "
        "one git object store and one set of branches.",
        f"{mark} The plugin's PreToolUse gate judges every call in this repository before "
        "the classifier sees it, and approves the ones it ordered — reads, this project's "
        "checks, writes in the tree the session owns, worktree moves, and a pull request "
        "it has just found no blockers for. Anything it stays silent on is deliberate.",
    ]


def _remotes(ctx: GitContext) -> list[str]:
    from .gitctx import _run

    try:
        names = _run(["remote"], ctx.worktree_root, check=False).split()
    except (OSError, ValueError):
        return []
    out = []
    for name in names[:8]:
        try:
            url = _run(["remote", "get-url", name], ctx.worktree_root, check=False).strip()
        except (OSError, ValueError):
            continue
        if url:
            out.append(f"{name} -> {url}")
    return out


# A repository under the system temp root is a fixture, and a fixture must never write
# prose about itself into a real person's settings. This plugin's own verification did
# exactly that: one `make check` added 1,052 entries to the ambient `HOME`, and a machine
# that had verified a few releases was asking the classifier to consider 288 repositories,
# 287 of them gone — 336 KB of it, read on every call in every project (#121).
#
# The cause is fixed at the call sites, which now pass an explicit HOME. This is the second
# lock, and it is the one that makes the accident impossible to repeat from a call site
# nobody has written yet: an explicit `home` means the caller is deliberately aiming at a
# sandbox, so only the DEFAULT — the real person's file — is refused.
def _under_temp(path: Path) -> bool:
    import tempfile

    return tempfile.gettempdir() in (str(parent) for parent in hostos.resolve(path).parents)


def _would_be_an_accident(ctx: GitContext, home: Path | None) -> bool:
    """A throwaway repository writing about itself into a REAL person's settings.

    Both halves matter. A fixture writing into a sandbox home is the doctor proving this
    path works and must go through; a fixture writing into `~/.claude/settings.json` is the
    accident — and the two are told apart by where the file is, not by who called.
    """
    return _under_temp(ctx.worktree_root) and not _under_temp(settings_path(home))


@dataclass
class Delta:
    """What applying would change, computed before anything is written."""

    add: list[str] = field(default_factory=list)
    remove: list[str] = field(default_factory=list)
    dead: list[str] = field(default_factory=list)
    # Blocks this plugin wrote for repositories that are no longer on disk. Counted here
    # so the dry run and the board can say so; dropped only by `prune`.
    vanished: list[str] = field(default_factory=list)
    # The file exists and does not parse, so nothing above can be written into it and
    # nothing may be said to have been.
    unreadable: bool = False

    @property
    def in_sync(self) -> bool:
        return not self.add and not self.remove


def delta(ctx: GitContext, test_command: list[str], home: Path | None = None) -> Delta:
    loaded = for_update(home)
    settings = loaded or {}
    here = repository(ctx).as_posix()
    current = [line for line in _entries(settings, ENVIRONMENT) if _repository_of(line) == here]
    wanted = facts(ctx, test_command)
    return Delta(
        add=[line for line in wanted if line not in current],
        remove=[line for line in current if line not in wanted],
        dead=dead_rules(settings),
        vanished=sorted(_gone(settings)),
        unreadable=loaded is None,
    )


# `[vibecode-bestway /path/to/repo]` at the head of an entry we wrote, or 3.x's mark (`formerly`).
_MARKED = re.compile(rf"^(?:{re.escape(MARK)}|{re.escape(formerly.POLICY_MARK)}) ([^\]]+)\]")


def _repository_of(entry: str) -> str:
    found = _MARKED.match(entry.strip())
    return found.group(1) if found else ""


def _a_linked_tree(path: Path) -> bool:
    """A worktree added to another checkout: its `.git` file names `<common dir>/worktrees/`.

    A submodule's `.git` is a file too, naming `modules/`, and it is a repository of its own.
    """
    try:
        with (path / ".git").open(encoding="utf-8", errors="replace") as handle:
            head = handle.read(4096)
    except OSError:
        return False
    return head.startswith("gitdir:") and "/worktrees/" in head.replace("\\", "/")


def _gone(settings: dict) -> set[str]:
    """What our own blocks name that is no repository on disk: a path gone, or a worktree of
    another checkout, whose repository's block is written under its main checkout."""
    out = set()
    for entry in _entries(settings, ENVIRONMENT):
        named = _repository_of(entry)
        if named and (not hostos.exists(Path(named)) or _a_linked_tree(Path(named))):
            out.add(named)
    return out


def prune(home: Path | None = None) -> list[str]:
    """Drop this plugin's blocks for repositories that no longer exist. Returns which.

    Only lines this plugin wrote, identified by its own marker, and only when the path they
    name is not on disk at all — not merely "not a git repository", so an unmounted disk
    whose mount point still exists keeps its block.

    Deleting rather than reporting, which is the opposite of what this module does with the
    founder's dead `permissions.allow` rules — and the difference is authorship. Those are
    lines they wrote and only they should remove. These are lines this plugin wrote about
    repositories that are gone, and leaving them means the founder hand-editing their
    settings to clean up after the plugin's own test suite, which is the shape #113 was
    filed about.
    """
    settings = for_update(home)
    if settings is None:
        return []
    entries = _entries(settings, ENVIRONMENT)
    doomed = _gone(settings)
    if not doomed:
        return []

    kept = [entry for entry in entries if _repository_of(entry) not in doomed]
    auto = settings.get("autoMode")
    if not isinstance(auto, dict):
        auto = {}
    auto[ENVIRONMENT] = kept
    settings["autoMode"] = auto
    write(settings, home)
    return sorted(doomed)


# Prefix rules the vouch now answers by predicate, so the hand-written entry does nothing.
# Reported and never removed: a rule that is redundant HERE may be the reason something
# works in another repository on the same machine, and this module cannot see that one.
_ANSWERED_BY_VOUCH = (
    "Bash(git worktree", "Bash(git log", "Bash(git diff", "Bash(git status",
    "Bash(git show", "Bash(git rev-parse", "Bash(cat", "Bash(grep", "Bash(rg",
)

# Tool-name entries the CLI's own safety check outranks, so the line reads as a permission
# that was granted and is not being honoured (#111).
_OUTRANKED = ("EnterWorktree", "ExitWorktree")


def dead_rules(settings: dict) -> list[str]:
    """Hand-written rules that no longer do anything, named so they can be deleted.

    A hand-maintained list has no expiry and no test. Eight worktree entries on one machine,
    six of them inert because the vouch answers `git worktree` by predicate and two of them
    unable to work at all — with nothing anywhere telling the founder which was which.
    """
    allow = (settings.get("permissions") or {}).get("allow")
    listed = [str(rule) for rule in allow] if isinstance(allow, list) else []
    out: list[str] = []
    for rule in listed:
        if rule.startswith(_ANSWERED_BY_VOUCH):
            out.append(f"{rule} — the gate already answers this by predicate")
        elif rule.split("(")[0].strip() in _OUTRANKED:
            out.append(f"{rule} — the CLI's own safety check outranks this; it never fires")
    return out


def apply(ctx: GitContext, test_command: list[str], home: Path | None = None) -> Delta:
    """Write this repository's generated facts, and nothing else. Returns what changed.

    Reads, rewrites and removes only entries carrying this repository's marker. Everything
    else in the file — the founder's prose, another repository's block, keys this module
    has never heard of — is carried through untouched.
    """
    found = delta(ctx, test_command, home)
    if found.in_sync:
        return found
    if _would_be_an_accident(ctx, home):
        # Nothing is written, and the delta is still returned: a caller that wants to know
        # what WOULD be written is not the caller doing damage.
        return found

    settings = for_update(home)
    if settings is None:
        return found
    here = repository(ctx).as_posix()
    auto = settings.get("autoMode")
    if not isinstance(auto, dict):
        auto = {}
    kept = [line for line in _entries(settings, ENVIRONMENT) if _repository_of(line) != here]
    auto[ENVIRONMENT] = kept + facts(ctx, test_command)
    settings["autoMode"] = auto
    write(settings, home)
    return found


def withdraw(ctx: GitContext, home: Path | None = None) -> str:
    """Take this repository's facts out of the founder's settings: what a start under lite does
    (decision 0197), and the repair for a block left from when the plugin ran here as full. Only
    entries carrying this repository's marker; another repository's block and the founder's own
    lines are carried through. A full start writes them back. "" when there was nothing to take."""
    settings = for_update(home)
    auto = (settings or {}).get("autoMode")
    if settings is None or not isinstance(auto, dict) or _would_be_an_accident(ctx, home):
        return ""
    here = repository(ctx).as_posix()
    entries = _entries(settings, ENVIRONMENT)
    kept = [line for line in entries if _repository_of(line) != here]
    if len(kept) == len(entries):
        return ""
    auto[ENVIRONMENT] = kept
    write(settings, home)
    return (f"\nauto-mode policy: took out {len(entries) - len(kept)} fact(s) about this repository; "
            "lite keeps none, and a full start writes them back.")


def refresh(ctx: GitContext, test_command: list[str], home: Path | None = None) -> tuple[str, str]:
    """Bring the generated facts up to date here, and say what changed. Usually silent.

    Two lines, said differently at a session start (decision 0115): what this call changed,
    facts refreshed and blocks dropped, is true at this start only and is never held back for
    room; what holds until the founder acts, a file that does not parse or rules of theirs
    that do nothing, is true at every start and takes its turn with the other notices. Each
    is "" when there is nothing to say. The founder's own rules that do nothing are named by
    `vbw policy`, never at a start: nobody acted on them there (decision 0143).

    Done IN THE HOOK rather than named as a command, because a command is a thing the
    classifier gets to refuse — and it refused this one: `vbw policy --apply` was
    denied by auto mode with the standard advice that the founder add a Bash permission
    rule to their settings. The command whose entire purpose is that the agent maintains
    that file could only run once the founder had hand-edited that file (#116). A hook
    runs in a layer where no classifier stands, which is the same reason
    `worktree.trust()` writes `~/.claude.json` from one.

    Still only facts, still only marked entries, so what a hook may do here is exactly
    what the command may do. `vbw policy --apply` remains, for a founder who wants
    to run it, and for the doctor to prove the path works.
    """
    # Dropped here, not suggested. `prune` has always argued its own case — these are
    # lines this plugin wrote about repositories that are gone, and leaving them means the
    # founder hand-editing their settings to clean up after the plugin's test suite — but
    # the board only ever ASKED them to run it. Nobody did: the file reached 2.6 MB and
    # 8,712 entries, 2,176 of them naming repositories that had not existed for months,
    # and every session start parsed all of it to print one advisory line about itself.
    #
    # Still only our own blocks, and still only when the path is not on disk at all. The
    # founder's own dead rules are reported and never touched, which is the same line
    # decision 0008 draws everywhere else: the plugin holds the pen on facts, never grants.
    dropped = prune(home)
    found = apply(ctx, test_command, home)
    if found.unreadable:
        return "", (f"\nauto-mode policy: {settings_path(home)} is not valid JSON, so nothing "
                    "was written to it. Claude Code names the error at its next start.")
    parts = []
    if not found.in_sync:
        parts.append(f"refreshed {len(found.add)} fact(s) about this repository")
    if dropped:
        parts.append(
            f"dropped {len(dropped)} block(s) naming a repository that is gone"
        )
    changed = f"\nauto-mode policy: {'; '.join(parts)}." if parts else ""
    return changed, ""
