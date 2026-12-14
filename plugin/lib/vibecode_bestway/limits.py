"""What the account has left, carried from where it is shown to where it is decided.

Claude Code knows the five-hour and weekly usage of the account it is running under, and
hands both to exactly one place: the `statusLine` command, on stdin, as
`rate_limits.five_hour` and `rate_limits.seven_day`. Hooks do not receive it, there is no
`claude usage` subcommand, and nothing on disk holds it — checked all four before building
this.

That one place shows the numbers to the FOUNDER. The model, which is the thing deciding
whether to start a two-hour rehearsal or a forty-agent sweep, cannot see them at all. So
this module is a bridge: the status line records what it was given, and the board reads it
back at session start.

Read-only about the account. Nothing here throttles anything — a plugin that decided on the
founder's behalf when to stop working would be making a spending decision that is theirs.
It reports, and a session that knows it has 4% of the week left can say so before starting
something long instead of dying in the middle of it.
"""

from __future__ import annotations

import contextlib
import shlex
import time
from pathlib import Path

from . import formerly, rollout, store
from .gitctx import GitContext

FILE = "rate-limits.json"
# Codex's account is not Claude Code's: its numbers, read off the rollout (`record_rollout`), are
# kept apart, and a Codex session's board reads them.
CODEX_FILE = "rate-limits.codex.json"

# Older than this and the numbers are not worth printing: usage moves, and a stale
# percentage is worse than none because it reads as current.
MAX_AGE_SECONDS = 6 * 3600


def record(ctx: GitContext, payload: dict, file: str = "") -> dict:
    """Keep what the status line was handed, if it was handed anything, in `file`: the one this
    host's board reads, unless named."""
    limits = (payload or {}).get("rate_limits")
    if not isinstance(limits, dict):
        return {}
    kept = {"at": int(time.time())}
    for window in ("five_hour", "seven_day"):
        found = limits.get(window)
        if not isinstance(found, dict):
            continue
        used = found.get("used_percentage")
        resets = found.get("resets_at")
        if used is None and resets is None:
            continue
        kept[window] = {"used_percentage": used, "resets_at": resets}
    if len(kept) == 1:
        return {}
    store.write_json(store.tier_b(ctx, file or _file()), kept)
    return kept


def record_rollout(ctx: GitContext, transcript_path: str) -> dict[str, object]:
    """Concurrent chats share the Codex account. A resumed chat can have an older sample."""
    from . import founder

    sample = rollout.rate_limits(founder.lines(transcript_path))
    stamp = sample.get("sampled_at")
    if not isinstance(stamp, (int, float)):
        return {}
    path = store.tier_b(ctx, CODEX_FILE)
    with store.file_lock(path.with_suffix(".lock")):
        current = store.read_json(path, default={})
        # Older Codex caches stamped `at` when the rollout was read, even on a replay.
        at = current.get("sampled_at") if isinstance(current, dict) else None
        if isinstance(at, (int, float)) and stamp <= at <= time.time():
            return {}
        store.write_json(path, sample)
    return sample


def record_under_codex(ctx: GitContext, transcript_path: str) -> None:
    """Under Codex, which hands no status line its rate limits, `record_rollout`; nothing under
    Claude Code. Never raises: a hook goes on without the numbers."""
    from . import hookio

    if hookio.codex():
        with contextlib.suppress(Exception):
            record_rollout(ctx, transcript_path)


def _file() -> str:
    from . import hookio

    return CODEX_FILE if hookio.codex() else FILE


def load(ctx: GitContext) -> dict:
    found = store.read_json(store.tier_b(ctx, _file()), default={})
    return found if isinstance(found, dict) else {}


def _in(seconds: float) -> str:
    """`2h11m`, `3d4h`, or `now` — short enough for a line nobody asked for."""
    seconds = int(max(0, seconds))
    if seconds < 60:
        return "now"
    if seconds < 3600:
        return f"{seconds // 60}m"
    if seconds < 86_400:
        return f"{seconds // 3600}h{(seconds % 3600) // 60:02d}m"
    return f"{seconds // 86_400}d{(seconds % 86_400) // 3600}h"


def _window(name: str, body: object, now: float) -> str:
    if not isinstance(body, dict):
        return ""
    used = body.get("used_percentage")
    resets = body.get("resets_at")
    if used is None:
        return ""
    if _file() == CODEX_FILE and not rollout.active_window(used, resets, now):
        return ""
    shown = f"{name} {float(used):.0f}%"
    if isinstance(resets, (int, float)) and resets > now:
        shown += f" (resets in {_in(float(resets) - now)})"
    return shown


def line(ctx: GitContext, now: float | None = None) -> str:
    """One line for the board, or nothing. Silent until a status line has run once.

    Deliberately not a warning. What counts as "too little left" depends on what the
    founder is about to spend it on, which this cannot know — so it states the number and
    leaves the judgement where it belongs.
    """
    now = time.time() if now is None else now
    kept = load(ctx)
    codex = _file() == CODEX_FILE
    stamped = kept.get("sampled_at" if codex else "at")
    if not isinstance(stamped, (int, float)) or stamped < now - MAX_AGE_SECONDS:
        return ""
    parts = [p for p in (_window("5h", kept.get("five_hour"), now),
                         _window("week", kept.get("seven_day"), now)) if p]
    if not parts:
        return ""
    shown = "\nlimits: " + " · ".join(parts)
    if codex:
        if not 0 < stamped <= now:
            return ""
        return shown + time.strftime(" (sampled %Y-%m-%d %H:%M UTC)", time.gmtime(stamped))
    # Where the LIVE number is, because this one ages. The status line rewrites that file
    # continuously while the session runs, but the board is injected once at session start
    # — decision 0003, and re-injecting per turn costs O(T^2) against O(T). So an
    # eleven-hour session is holding an eleven-hour-old percentage unless it goes and looks,
    # and the only thing that makes looking possible is knowing where.
    return shown + f" (as at session start; live: {store.tier_b(ctx, _file())})"


# `~/.claude/settings.json`, the only place a status line can be configured.
SETTING = "statusLine"
SCRIPT = "vbw-statusline"


def command(script: Path) -> str:
    """The command `statusline --install` writes for `script`, run through a shell as written.

    A copy the CLI unpacked sits in a version directory that the next update leaves behind and
    the CLI's cleanup deletes; a command naming it then showed nothing, silently (issue #492). So
    for such a copy the command names the plugin's directory and runs, at each call, the
    last copy there the CLI has not left behind (`.orphaned_at`, which a downgrade writes on
    the newer one); that copy hands over to the newest (`upgrade.handover`), because a shell
    glob sorts `2.29.10` before `2.29.9`. The directory is written with forward slashes, as
    Claude Code asks of a status line command on Windows, where Git Bash expands the glob. A
    checkout's path is written quoted, as it is.
    """
    plugin_dir = _pinned_to(script)
    if plugin_dir is None:
        return shlex.quote(str(script))
    from .upgrade import ORPHAN_MARKER

    found = f"bin/{SCRIPT}"
    return (f"s=; for d in {shlex.quote(plugin_dir.as_posix())}/*/; do "
            f'[ -e "${{d}}{ORPHAN_MARKER}" ] || [ ! -f "${{d}}{found}" ] || s="${{d}}{found}"; done; '
            f'exec "$s"')


def _pinned_to(script: Path) -> Path | None:
    """The plugin's directory, when `script` is our status line inside one of the version
    directories the CLI unpacks (`.../vibecode-bestway/<version>/bin/vbw-statusline`); None
    otherwise, as for a checkout's `plugin/bin/`.
    Read off the path alone: the directory may be gone already."""
    from .upgrade import _VERSION_DIR

    parents = script.parents
    if script.name != SCRIPT or len(parents) < 3 or parents[0].name != "bin":
        return None
    return parents[2] if _VERSION_DIR.match(parents[1].name) else None


def installed(home=None) -> str:
    """The status line configured today, or "" when there is none."""
    from . import policy

    found = (policy.read(home) or {}).get(SETTING)
    if isinstance(found, dict):
        return str(found.get("command") or "")
    return str(found or "")


def install(command: str, home=None) -> tuple:
    """Wire the plugin's status line in, but never over one that is already there.

    A status line is the founder's own display, not state this plugin owns, so the rule is
    the opposite of `policy`: nothing is written when the key is taken. Decision 0008 lets
    this plugin write FACTS about the repository into that file; somebody's status bar is
    neither a fact nor a grant, and taking it over unasked is how a tool gets uninstalled.

    Ours, under this name or the 3.x one, is brought up to date when it differs: written before its path was quoted, it split
    at the first space in an install path and showed nothing, and calling that installed
    left the founder no way to repair it.
    """
    from . import policy

    current = installed(home)
    if current and not _ours(current):
        return False, current
    if current == command:
        return True, current

    settings = policy.for_update(home)
    if settings is None:
        # Not ours to overwrite: see `policy.for_update`. Reported as not installed, with
        # nothing in the way, so the caller says the file needs fixing rather than naming a
        # status line that is not there.
        return False, ""
    settings[SETTING] = {"type": "command", "command": command}
    policy.write(settings, home)
    return True, command


def _ours(current: str) -> bool:
    """Whether a status line command runs this plugin's script, under its name or its 3.x one."""
    return SCRIPT in current or formerly.command(SCRIPT) in current


def unpin(home=None) -> str:
    """Ours, written by an earlier version as the path into its version directory: rewritten to
    the command `command` writes, which no update breaks. The directory may be gone already,
    which is when the founder's status line went blank. Only that shape, quoted or not; the
    founder's own status line is never touched. The command
    now installed, or "" when there was nothing of ours to fix.
    """
    current = installed(home)
    if SCRIPT not in current:
        return ""
    try:
        words = shlex.split(current)
    except ValueError:
        words = []
    # Unquoted from a path with a space in it, a shell split it: then the whole is the path.
    path = Path(words[0]) if len(words) == 1 else Path(current.strip())
    if _pinned_to(path) is None:
        return ""
    ok, found = install(command(path), home)
    return found if ok else ""
