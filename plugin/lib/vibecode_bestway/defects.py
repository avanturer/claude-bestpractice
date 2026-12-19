"""Defects in this plugin, caught where they happen and reported without costing a turn.

Every failure this plugin has fixed was found by someone hitting it and writing it up by
hand. That works because the founder who owns the repository is also the one hitting it.
It stops working the moment anyone else installs it: they hit the same defect, work
around it, and nothing here ever learns.

Two things must both be true, and they pull against each other.

**It must not cost the session anything.** A crash report the agent has to read, or
summarise, or decide about, is worse than the crash — it spends context on the plugin's
problems instead of the founder's work. So capture writes to disk and injects nothing.
The only visible trace is a count on a surface the founder already looks at.

**It must not send anything on its own** for anyone but the owner. Filing a GitHub issue
uses the installer's own credentials and posts publicly under their name, in a repository
they do not own, carrying whatever the report holds. Nobody installing a plugin expects
that, so for them the default is capture-and-hold. Where `gh` files as the owner of the
repository the reports go to, consent is real — they own both ends — and a report is filed
the moment it is captured: held, fifty piled up unread for a month and went in one burst,
most of them about defects fixed long before (#313–#362).

The network never touches a hook. That is the property the five-hour-limit audit rests
on: a usage limit, an outage or an expired token cannot reach the gates, because the gates
never call anything. Sending lives in a CLI, which is the only place allowed to be slow
and the only place allowed to fail.
"""

from __future__ import annotations

import hashlib
import os
import platform
import re
import subprocess
import sys
import time
from collections import Counter
from pathlib import Path
from typing import Any

from . import store
from .gitctx import GitContext

DEFECTS_FILE = "defects.jsonl"

# Where `vbw-report send` holds its lock: on the machine, not in a clone, because the
# machine's own store (below) is sent from every clone and from outside them all.
SEND_LOCK = "defects-send.lock"
REPORT_REPO = "avanturer/vibecode-bestway"

# Enough to see a pattern, few enough that a gate stuck in a crash loop cannot fill a
# disk. Deduplication does most of the work; this is the backstop for the rest.
MAX_DEFECTS = 50

MAX_ERROR_CHARS = 300

# What a session writes about a wrong refusal is the whole of the evidence: no frame, no
# exception. Cut at the crash limit, #367 and #368 reached GitHub stopped mid-sentence, and
# #368 without the part that said which session was refused and why it held no card.
MAX_OBSERVATION_CHARS = 2000

# A report shorter than this says nothing a fix could use. Deliberately low: the cost of
# a thin report is one line the founder deletes, and the cost of a threshold that turns
# reporting into work is a session that goes back to interrupting them instead.
MIN_OBSERVATION_CHARS = 20

# Where a session-filed report sits in the `where` field, which for a crash holds the
# frame. There is no frame: nothing failed, the gate refused correctly as written.
OBSERVED = "observed"
CRASH = "crash"
UNNAMED_GATE = "gate"

# Modes. `local` captures and holds, and is the default because sending is not the
# plugin's call to make. `auto` also sends, and is only ever set by someone who owns both
# ends. `off` does not even capture.
LOCAL, AUTO, OFF = "local", "auto", "off"

# How a session files a report: said once, here, and quoted by every surface that tells a
# session (pre-tool's refusal, `vbw-report --help` and its docstring, founder-defaults).
# The words go on stdin through a quoted heredoc, where bash expands nothing. Taught as an
# argument in double quotes, the shell ran every backtick and `$(…)` inside them: a report
# lost exactly the code it quoted (#436), and a quoted command would have run.
REPORT_COMMAND = "vbw-report defect <<'EOF'"
REPORT_PLACEHOLDER = "<what it refused or did, and why that is wrong>"
HOW_TO_REPORT = f"{REPORT_COMMAND}\n{REPORT_PLACEHOLDER}\nEOF"

# A path in an exception message is the founder's directory layout, which is theirs and is not
# needed to fix anything; the plugin's own files are kept, because they are the only part that
# says where the defect is. Every system's form (#440): a separator is `/`, `\`, or `\\` as
# `str()` of an OSError writes a Windows path; a path starts at a drive (`C:\`, `C:/`), a UNC
# share (`\\\\server`), `~` or a root separator; a folder name may hold Unicode letters and, where
# another separator follows it, spaces. A quoted path is taken whole, spaces and all.
_SEP = r"(?:\\\\|[\\/])"
_SEGMENT = r"[\w.@+~-]+"
_ROOT = rf"(?:(?<![\w])[A-Za-z]:{_SEP}|(?<![\w:/\\.~]){_SEP}{{2}}(?=\w)|(?<![\w])~{_SEP}|(?<![\w:/\\.]){_SEP})"
_ABSOLUTE = re.compile(rf"{_ROOT}{_SEGMENT}(?:(?: {_SEGMENT})*{_SEP}{_SEGMENT})*")
_QUOTED = re.compile(rf"(['\"])({_ROOT}[^'\"\n]*)\1")
_SESSION_ID = re.compile(r"\b[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}\b")
_OURS = "vibecode_bestway"
# A gate's own file: the checkout's `plugin/bin/<gate>`, or an install's `<version>/bin/<gate>`.
_OUR_GATE = re.compile(r"/(?:plugin|\d+(?:\.\d+)+[^/]*)/bin/([^/]+)$")


def _forward(path: str) -> str:
    """`path` with every separator form written `/`, so one test reads every system's paths."""
    return path.replace("\\\\", "/").replace("\\", "/")


def _ours(path: str) -> bool:
    """Is this file the plugin's own: its library, or one of its gates?"""
    forward = _forward(path)
    return _OURS in forward or _OUR_GATE.search(forward) is not None


def _shorten(path: str) -> str:
    """Keep our own files whole; erase everything else, basename included.

    Keeping the last segment was the first version, and it put `billing.py` — a filename
    out of a private repository — into a public issue whose own last line promised
    "nothing from the repository it ran in". For a defect in THIS plugin the founder's
    filename is never the useful part; the frame in our code is. So the claim is made
    true rather than softened.
    """
    forward = _forward(path)
    if _OURS in forward:
        return forward[forward.find(_OURS):]
    gate = _OUR_GATE.search(forward)
    return gate.group(1) if gate else "<path>"


def _homes() -> list[str]:
    """The founder's home directory in every form a message can carry it, longest first."""
    found = set()
    for home in (os.path.expanduser("~"), os.environ.get("HOME"), os.environ.get("USERPROFILE")):
        if home and len(home) > 3:
            found |= {home, home.replace("\\", "/"), home.replace("/", "\\"),
                      home.replace("/", "\\").replace("\\", "\\\\")}
    return sorted(found, key=len, reverse=True)


def _logins() -> set[str]:
    """The founder's login names: the home's last folder and what the environment says."""
    names = {os.path.basename(_forward(os.path.expanduser("~")).rstrip("/"))}
    names |= {os.environ.get(name, "") for name in ("USERNAME", "USER", "LOGNAME")}
    return {name for name in names if len(name) >= 3}


def sanitize(text: str, limit: int = MAX_ERROR_CHARS) -> str:
    """What is safe to put in a public issue: no credentials, no directory layout, no session
    id, no login name, no more than `limit` characters.

    Scrubbed with the same pass the pre-write gate uses; then the home directory, written in any
    separator form, becomes `~`; then every absolute path, quoted ones whole, is shortened by
    `_shorten`; then what is left of the login name goes. The report is worth nothing if it cannot
    be shown to a stranger, and a report that carries a founder's tree — or worse, a token that
    happened to be in an error string — is not a report, it is a leak with a title.
    """
    from . import redact

    cleaned = redact.scrub(redact.strip_control(text))
    for home in _homes():
        cleaned = re.sub(re.escape(home), "~", cleaned, flags=re.IGNORECASE)
    cleaned = _QUOTED.sub(lambda m: m.group(1) + _shorten(m.group(2)) + m.group(1), cleaned)
    cleaned = _ABSOLUTE.sub(lambda m: _shorten(m.group(0)), cleaned)
    cleaned = _SESSION_ID.sub("<id>", cleaned)
    for login in _logins():
        cleaned = re.sub(rf"(?<!\w){re.escape(login)}(?!\w)", "<user>", cleaned, flags=re.IGNORECASE)
    return cleaned[:limit]


def signature(gate: str, what: str, where: str) -> str:
    """What makes two reports the same report: the gate, what distinguishes it, the place.

    `what` is already reduced to the part that discriminates, by the caller that knows
    which part that is. For a crash it is the exception TYPE and never the message:
    `KeyError: 'artifact_globs'` and `KeyError: 'test_command'` at the same line are one
    defect in one place, and keying on the message would file a fresh report for every
    value the data happened to take — which is how a gate stuck in a loop turns into
    fifty issues in a stranger's repository. For a refusal a session reports, it is the
    sentence the session wrote, because two different wrong refusals from one gate are
    two defects.
    """
    payload = "\x00".join([gate, what, where])
    return hashlib.sha256(payload.encode("utf-8", "replace")).hexdigest()[:12]


def _origin(exc: BaseException) -> str:
    """The deepest frame inside this plugin — where the defect actually is — and for a
    RecursionError the frame of ours that repeats most, which is the loop.

    The last frame is often in the standard library, which says what broke and not whose
    fault it is. Ours is the one a fix has to touch. A recursion's deepest frame is wherever
    the limit happened to land, a different line from one run to the next.
    """
    tb = exc.__traceback__
    frames: list[str] = []
    while tb is not None:
        name = tb.tb_frame.f_code.co_filename
        if _ours(name):
            frames.append(f"{_shorten(name)}:{tb.tb_lineno}")
        tb = tb.tb_next
    if not frames:
        return ""
    if isinstance(exc, RecursionError):
        counts = Counter(frames)
        return max(counts, key=lambda frame: counts[frame])
    return frames[-1]


# A report is kept in the clone it was made in, and one made outside every repository in the
# plugin's own directory on this machine (`selfupdate.data_dir`), which outlives its versions.
# A session standing in a folder that is no repository was told by a refusal to run
# `vbw-report defect`, and the command answered "not inside a git repository" (#379).
# `ctx` None below is that place: outside every repository.


def machine_store(home: Path | None = None) -> Path:
    """The store of the reports made outside every repository on this machine."""
    from . import selfupdate

    return selfupdate.data_dir(home) / DEFECTS_FILE


def _store(ctx: GitContext | None) -> Path:
    """Where a report made at `ctx` is written."""
    return store.tier_b(ctx, DEFECTS_FILE) if ctx is not None else machine_store()


def send_lock(home: Path | None = None) -> Path:
    """The one lock every sender on this machine takes, from a clone or from outside them."""
    from . import selfupdate

    return store.ensure_dir(selfupdate.data_dir(home)) / SEND_LOCK


def record(ctx: GitContext | None, gate: str, exc: BaseException) -> None:
    """File a crash, or count it again if this one has been seen before.

    Never raises. This runs inside the handler that is already dealing with a failure, and
    a reporter that throws while reporting turns one defect into two.
    """
    try:
        chosen = mode(ctx)
        if chosen == OFF:
            return
        error = sanitize(f"{type(exc).__name__}: {exc}")
        where = _origin(exc)
        _file(ctx, signature(gate, error.split(":")[0], where), gate, error, where)
        if chosen == AUTO:
            send_soon(ctx)
    except Exception:  # noqa: BLE001 - a reporter that throws makes one defect into two
        return


# Words every refusal and every report about one share, which tell none of them apart.
_COMMON_STEMS = frozenset({
    "clau", "best", "prac", "gate", "refu", "this", "that", "with", "from", "what", "when",
    "whic", "wron", "sess", "here", "ther", "were", "into", "only", "pret", "tool", "expe",
    "shou", "does", "have", "been", "call", "line", "comm", "plug", "said", "work",
})
_WORD = re.compile(r"[a-z0-9]+")


# A path or a file name: `src/app.py`, `.claude/`, `.env.example`. Shared, it names the refusal.
# Read as a run of path characters, trimmed to its last word character, that holds a `/` or a
# `.`: the one pattern `[\w.-]*[/.][\w./-]*\w` it replaces matched the same, but backtracked
# from every start of a long run with neither, and a 20 kB word took 1.7 s (card 0178).
_PATH_RUN = re.compile(r"[\w./-]+")
# How much of a report is read for the refusal it names: what the report keeps of it.
MAX_MATCHED_CHARS = MAX_OBSERVATION_CHARS
# How many distinctive words a report shares with a refusal it names without a path.
NAMED_BY_WORDS = 2


def _stems(text: str) -> set[str]:
    return {word[:4] for word in _WORD.findall(text.casefold()) if len(word) >= 4} - _COMMON_STEMS


def _paths(text: str) -> set[str]:
    runs = (run.rstrip("./-") for run in _PATH_RUN.findall(text.casefold()))
    return {path for path in runs
            if len(path) >= 4 and ("/" in path or "." in path) and re.search("[a-z]", path)}


def refusal_meant(what: str, said: list[str], fresh: bool = False) -> str:
    """The refusal of `said` (first lines, newest last) that a report's words `what` are about,
    the one sharing the most with them, the newest of equals, or "": a report carrying the wrong
    refusal misleads whoever fixes it. #422 and #423 quoted a card refusal that came after the one
    each described; #424-#435, reports about no refusal at all, the one credential refusal their
    session had been given.

    The words name a refusal by a path they share with it, or by `NAMED_BY_WORDS` distinctive
    words. One shared word carries only the newest, and only when it is `fresh` (the report came
    right after it): #503, about sweep keeping trees, shared "name" with a `.claude/` refusal
    thirteen minutes older and went out titled "gate refused wrongly".

    Only the words the report keeps (`MAX_MATCHED_CHARS`) are read: a refusal named past them
    is named nowhere the report shows."""
    what = _one_line(what)[:MAX_MATCHED_CHARS]
    wanted, paths = _stems(what), _paths(what)
    scored = []
    for at, line in enumerate(said):
        words, named = len(wanted & _stems(line)), len(paths & _paths(line))
        if named or words >= NAMED_BY_WORDS or (fresh and words and at == len(said) - 1):
            scored.append((named + words, at))
    return said[max(scored)[1]] if scored else ""


def observed(ctx: GitContext | None, what: str, gate: str = "",
             refused: str = "") -> tuple[bool, str]:
    """A gate that refused the wrong thing, filed by the session it refused, with `refused`,
    the first line of the refusal that session last got, where the caller knows it.

    The other half of `record`. A crash files itself; a gate that runs perfectly and
    refuses the wrong call cannot, because nothing failed — and that is the whole of this
    plugin's defect history: an SQL operator read as a file path, a React variable read as
    a credential, a merged pull request reported as open. Every one was found by a person
    hitting it and writing it up, and the session that hit it first said nothing because
    saying it meant interrupting the founder with a question about a hook.

    So the session files it and carries on. The founder reads a count on a surface they
    already look at, `vbw-report` shows exactly what would be sent, and nothing
    leaves this machine without `send` — the same consent rule crash reports have.

    Returns whether it was recorded and what to print — the first half because the
    command exited 0 over a report it refused, and a session reads 0 as "filed". Never
    raises, and holds nothing back for judgement: a report that is wrong costs one line in
    a list the founder can clear.
    """
    try:
        chosen = mode(ctx)
        if chosen == OFF:
            return False, "defect capture is off (`report_defects`), so nothing was recorded"
        text = sanitize(_one_line(what), MAX_OBSERVATION_CHARS)
        if len(text) < MIN_OBSERVATION_CHARS:
            return False, ("say what was refused or done, and why that is wrong — a report "
                           "that names neither cannot be acted on")
        named = _one_line(gate)[:40] or UNNAMED_GATE
        _file(ctx, signature(named, text, OBSERVED), named, text, OBSERVED, kind=OBSERVED,
              refused=sanitize(_one_line(refused)))
        if chosen == AUTO:
            send_soon(ctx)
            return True, f"recorded against {named}, and being filed at {REPORT_REPO}"
        return True, f"recorded against {named} — `vbw-report` shows what would be sent"
    except Exception:  # noqa: BLE001 - a reporter that throws makes one defect into two
        return False, "the report could not be written"


def mode(ctx: GitContext | None) -> str:
    """`local`, `auto` or `off`: the founder's `report_defects` where they wrote one.

    Unwritten, it is `auto` where this machine's `gh` files as the owner of the repository
    the reports go to, and `local` everywhere else. Outside every repository nobody wrote one.

    Never `auto` from a copy that is not a release (`from_a_release`): its version number does
    not name the code that ran, and a dev tree's gate, run by a reviewer probing it, filed a
    public issue under one (#437). Held there, the founder can still `send` by hand.
    """
    from . import config

    if _private(ctx):
        return OFF
    if ctx is not None and config.is_set(ctx, "report_defects"):
        chosen = config.load(ctx).report_defects
    else:
        owner = REPORT_REPO.split("/", 1)[0].lower()
        chosen = AUTO if gh_account().lower() == owner else LOCAL
    return LOCAL if chosen == AUTO and not from_a_release() else chosen


def _private(ctx: GitContext | None) -> bool:
    from . import workspace

    # A linked folder can contain non-Git work. Even a local capture there would
    # enter the machine queue, which an unrelated checkout can send later.
    try:
        places = {os.getcwd()}
        if ctx:
            places.add(str(ctx.worktree_root))
        return any(workspace.find(place) or workspace.corporate(place) for place in places)
    except (OSError, ValueError):
        return True


# What a report's version says where the copy that made it is not a release: a git checkout,
# a dev tree, whatever was not unpacked by the CLI. Such a report is held back by every release
# (`unsent` compares versions), so a checkout's report never goes out under a release's number.
CHECKOUT = "+checkout"


def from_a_release() -> bool:
    """Is this copy one Claude Code unpacked into its plugin cache, whose version names its code?
    A git working tree of the plugin is not, whatever its `__version__` says."""
    from . import upgrade

    return upgrade.installed_copy()


def gh_account() -> str:
    """The github.com account `gh` files issues as, read from its own config, else empty.

    Local, so a hook may ask: the active account is the host's `user` in `hosts.yml`, in
    the directory gh reads (`GH_CONFIG_DIR`, `XDG_CONFIG_HOME/gh`, `%AppData%/GitHub CLI`,
    `~/.config/gh`). A token in the environment decides the account instead, and says
    nothing here about whose it is.
    """
    if os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN"):
        return ""
    if os.environ.get("GH_CONFIG_DIR"):
        where = Path(os.environ["GH_CONFIG_DIR"])
    elif os.environ.get("XDG_CONFIG_HOME"):
        where = Path(os.environ["XDG_CONFIG_HOME"]) / "gh"
    elif os.name == "nt" and os.environ.get("APPDATA"):
        where = Path(os.environ["APPDATA"]) / "GitHub CLI"
    else:
        where = Path.home() / ".config" / "gh"
    try:
        text = (where / "hosts.yml").read_text(encoding="utf-8")
    except (OSError, ValueError):
        return ""
    return _active_user(text, "github.com")


def _active_user(hosts_yml: str, host: str) -> str:
    """`user` directly under `host`, not one nested in its `users` map of every account."""
    inside, depth = False, None
    for line in hosts_yml.splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        indent = len(line) - len(line.lstrip())
        if indent == 0:
            inside, depth = line.split(":", 1)[0].strip().strip("'\"") == host, None
            continue
        depth = indent if inside and depth is None else depth
        key, _, value = line.strip().partition(":")
        if inside and indent == depth and key == "user":
            return value.strip().strip("'\"")
    return ""


def send_soon(ctx: GitContext | None) -> None:
    """Start `vbw-report send` and walk away, when there is something to file.

    Detached and never waited on: a hook must not pay for the network or fail because of
    it, and what is not filed now stays captured for the next try.
    """
    if not unsent(ctx):
        return
    sender = Path(__file__).resolve().parents[2] / "bin" / "vbw-report"
    try:
        subprocess.Popen(
            [sys.executable, str(sender), "send"],
            cwd=str(ctx.worktree_root if ctx is not None else Path.home()),
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
    except OSError:
        return


def _file(ctx: GitContext | None, key: str, gate: str, error: str, where: str,
          kind: str = CRASH, refused: str = "") -> None:
    """Append one report, or count an identical one again. `refused` is the gate's own line,
    kept for a session-filed report.

    The counting is why both kinds share this: a report seen five times has to keep its
    first sighting and its sent state, and two copies of that arithmetic are two places
    for the count to be wrong.
    """
    path = _store(ctx)
    prior = next((r for r in _latest(path) if r.get("signature") == key), None)
    now = time.time()
    store.append_jsonl(path, {
        "signature": key,
        "kind": kind,
        "gate": gate,
        "error": error,
        "where": where,
        **({"refused": refused} if refused else {}),
        "version": _version(),
        "python": f"{sys.version_info.major}.{sys.version_info.minor}",
        "platform": platform.system().lower(),
        "first_at": float(prior.get("first_at", now)) if prior else now,
        "last_at": now,
        "seen": int(prior.get("seen", 0)) + 1 if prior else 1,
        "sent_at": float(prior.get("sent_at", 0)) if prior else 0.0,
    })


def _one_line(text: str) -> str:
    """Collapse to one line, so a report cannot be read as several fields."""
    return " ".join(str(text).split())


def _version() -> str:
    """The version this copy's reports are stamped with and compared against (`CHECKOUT`)."""
    from . import __version__

    return __version__ if from_a_release() else f"{__version__}{CHECKOUT}"


# The key a loaded report carries naming the store it was read from, so `mark_sent` writes the
# sent row beside it. Never written to a store.
KEPT_IN = "_kept_in"


def _latest(path: Path) -> list[dict[str, Any]]:
    """The latest record per signature in one store. Append-only, so a later row wins."""
    latest: dict[str, dict[str, Any]] = {}
    for row in store.read_jsonl(path):
        if isinstance(row, dict) and row.get("signature"):
            latest[str(row["signature"])] = {**row, KEPT_IN: str(path)}
    return list(latest.values())


def _one_report(one: dict[str, Any], other: dict[str, Any]) -> dict[str, Any]:
    """One report kept in both stores, as one: the later sighting, sent if either copy was.
    Listed twice, one `send` filed it twice (independent review of 2.20.0)."""
    def at(row: dict[str, Any], key: str) -> float:
        return float(row.get(key) or 0)

    later = other if at(other, "last_at") >= at(one, "last_at") else one
    return {**later, "sent_at": max(at(one, "sent_at"), at(other, "sent_at"))}


def load(ctx: GitContext | None) -> list[dict[str, Any]]:
    """The latest record per signature, newest first: this clone's, and the ones made outside
    every repository on this machine, which are shown and sent from wherever the founder is."""
    paths = [_store(ctx)] + ([machine_store()] if ctx is not None else [])
    merged: dict[str, dict[str, Any]] = {}
    for row in (row for path in paths for row in _latest(path)):
        key = str(row["signature"])
        merged[key] = _one_report(merged[key], row) if key in merged else row
    rows = sorted(merged.values(), key=lambda r: float(r.get("last_at") or 0), reverse=True)
    return rows[:MAX_DEFECTS]


def unsent(ctx: GitContext | None) -> list[dict[str, Any]]:
    """What `send` files: not filed yet, and last seen on the version that runs now.

    A report says what one version did. Held unsent across upgrades, it says nothing about
    the code that runs now: one `send` filed fifty, captured over a month on 2.2.0 to
    2.14.3, most about defects that hand-filed issues had long since had fixed (#313–#362).
    A defect still there is seen again, and a sighting stamps the version it was seen on.
    """
    return [r for r in load(ctx) if not r.get("sent_at") and _seen_on_this_version(r)]


def held_back(ctx: GitContext | None) -> list[dict[str, Any]]:
    """Not filed, and not seen since an upgrade: kept for `vbw-report`, never sent."""
    return [r for r in load(ctx) if not r.get("sent_at") and not _seen_on_this_version(r)]


def _seen_on_this_version(report: dict[str, Any]) -> bool:
    return str(report.get("version") or "") == _version()


def mark_sent(ctx: GitContext | None, report: dict[str, Any], url: str = "") -> None:
    """Write `report` as sent, in the store it was read from."""
    kept = {k: v for k, v in report.items() if k != KEPT_IN}
    path = Path(report[KEPT_IN]) if report.get(KEPT_IN) else _store(ctx)
    store.append_jsonl(path, {**kept, "sent_at": time.time(), "url": url})


def _published(report: dict[str, Any]) -> dict[str, Any]:
    """`report` as it may be shown to a stranger: every string in it through `sanitize`, so no
    field of it, the `--gate` a session typed included, reaches an issue unscrubbed. `title` and
    `body` read a report only through this (a test walks their code for any other read)."""
    return {key: sanitize(value, MAX_OBSERVATION_CHARS) if isinstance(value, str) else value
            for key, value in report.items()}


def title(report: dict[str, Any]) -> str:
    """`<gate> crashed:`, `<gate> refused wrongly:` for a session's report that carries the
    refusal it is about, and `plugin misbehaved:` for one that carries none. Every session's
    report was titled a refusal, and status wording, spend and restored context were filed as
    refusals nothing had made (#430). The title is not the report's identity (`signature`).
    Scrubbed again as it is published, as is the body: a report kept by an older scrub (#440)."""
    shown = _published(report)
    said = str(shown.get("error", ""))[:80]
    gate = str(shown.get("gate") or "gate")[:40]
    if shown.get("kind") != OBSERVED:
        return f"{gate} crashed: {said}"
    if shown.get("refused"):
        return f"{gate} refused wrongly: {said}"
    return f"plugin misbehaved: {said}"


def body(report: dict[str, Any]) -> str:
    """Short on purpose. Everything here is mechanical; nothing is a description.

    A long report from a machine is a long report nobody reads, and the parts a fix
    actually needs are the gate, the exception and the line. What is deliberately absent
    is as important as what is here: no repository name, no branch, no task statement, no
    file contents, no paths outside this plugin.
    """
    shown = _published(report)
    seen = int(shown.get("seen", 1))
    repeats = f" (seen {seen}×)" if seen > 1 else ""
    watched = shown.get("kind") == OBSERVED
    refused = str(shown.get("refused") or "")[:MAX_ERROR_CHARS]
    error = str(shown.get("error", ""))
    headline = "crashed" if not watched else "refused the wrong thing" if refused else (
        "did the wrong thing")
    return "\n".join([
        f"`{shown.get('gate')}` {headline}{repeats}.",
        "",
        "```",
        # In the block, where a backtick in it cannot end the formatting and no `@` notifies.
        *([f"refused: {refused}", ""] if watched and refused else []),
        error,
        *([] if watched else [f"  at {shown.get('where') or 'unknown'}"]),
        "```",
        "",
        f"vibecode-bestway {shown.get('version')} · "
        f"Python {shown.get('python')} · {shown.get('platform')} · "
        # What `vbw-report send` finds a crash's issue by, to add a `+1` and not a copy.
        f"signature {shown.get('signature')}",
        "",
        f"_Filed by the plugin's own defect reporter, from a session {_whose(refused)}._"
        if watched else
        "_Filed by the plugin's own defect reporter. It carries the gate, the exception "
        "and the line, and nothing from the repository it ran in._",
    ])


def _whose(refused: str) -> str:
    return "this gate refused" if refused else "that saw it"


def line(ctx: GitContext | None) -> str:
    """One line, and only when there is something. Never injected — a surface, not context."""
    waiting = unsent(ctx)
    if not waiting:
        return ""
    gates = ", ".join(sorted({str(r.get("gate")) for r in waiting})[:3])
    return (
        f"{len(waiting)} plugin defect(s) captured ({gates}) — "
        "`vbw-report` to see them, `vbw-report send` to file them"
    )
