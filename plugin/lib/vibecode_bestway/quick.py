"""What a hook answers before the library loads (decision 0197).

On Windows a hook's process start and imports are most of the 0.15-0.3 s it costs, and `pr-opened` runs at
every batch and the Stop gate at every turn. Where the answer is already known from the event and a few small
files, they give it from here: a batch with no edit, a lite turn with no agent tree to put away, and a reply
not in the founder's language. `contextlib`, `io`, `json`, `os`, `re` and `sys` only, and anything this module
cannot tell goes on to the library, which decides as it always did.
"""

from __future__ import annotations

import contextlib
import io
import json
import os
import re
import sys
from typing import Any, NoReturn

from . import MARKETPLACE, PLUGIN, formerly

# `editcheck.EDIT_TOOLS` is this set, so the linter reads the batches this lets through.
EDIT_TOOLS = frozenset({"Edit", "Write", "MultiEdit"})
# `store.TIER_B_DIRNAME`, `config.PROFILE_FILE`, `config.PROFILE`, `config.LITE` and `config.FULL`, spelled again here so
# none of those modules loads; a test holds them equal.
TIER_B_DIRNAME = "vibecode-bestway"
PROFILE_FILE = "profile.json"
PROFILE = "profile"
LITE = "lite"
FULL = "full"
CORP = "corp"


def assignment_file(chat: str, transcript: str) -> str:
    """The per-chat reservation path, also checked before loading the Stop gate in Lite."""
    import hashlib

    folder = os.environ.get("CLAUDE_PLUGIN_DATA") or os.path.join(
        os.path.expanduser("~"), ".claude", "plugins", "data", f"{PLUGIN}-{MARKETPLACE}")
    tag = hashlib.sha256((chat + "\0" + transcript).encode("utf-8", "replace")).hexdigest()[:12]
    return os.path.join(folder, "assignments", tag + ".json")


def needs_assignment_stop(path: str, tasks: list) -> bool:
    """Retained history alone does not require the library on another idle Lite turn."""
    held = _read(path)
    if not isinstance(held, dict) or not held:
        return False
    last = _read(os.path.splitext(path)[0] + ".stop.json")
    if tasks or not isinstance(last, dict) or last.get("running") != []:
        return True
    at = last.get("at", 0)
    return last.get("contact", 0) > at or any(
        row.get("at", 0) > at for row in held.values() if isinstance(row, dict))


def payload() -> dict[str, Any]:
    """The event on stdin, put back for `hookio.read_event` to read as it was. {} for anything but an
    object, which the library then refuses or reads as it always did."""
    try:
        text = sys.stdin.read()
    except (OSError, ValueError):
        return {}
    sys.stdin = io.StringIO(text)
    raw = _loads(text)
    return raw if isinstance(raw, dict) else {}


def codex() -> bool:
    """`hookio.codex()`, without loading it: the flag is still in `argv` until `hookio` loads and takes
    it out, and from then on `hookio` holds what it said."""
    hookio = sys.modules.get("vibecode_bestway.hookio")
    return getattr(hookio, "HOST", "") == "codex" if hookio else "--host=codex" in sys.argv[1:]


def silent() -> NoReturn:
    """`hookio.emit_silent()`, byte for byte: under Codex, nothing at all."""
    if codex():
        raise SystemExit(0)
    sys.stdout.write(json.dumps({"continue": True, "suppressOutput": True}))
    sys.stdout.flush()
    raise SystemExit(0)


def batch_without_an_edit(raw: dict[str, Any]) -> bool:
    """A PostToolBatch none of whose calls is an edit: `pr-opened` lints a batch's edits and does nothing
    else at that event (decision 0164)."""
    if raw.get("hook_event_name") != "PostToolBatch":
        return False
    calls = raw.get("tool_calls")
    return not any(isinstance(call, dict) and call.get("tool_name") in EDIT_TOOLS
                   for call in (calls if isinstance(calls, list) else []))


# What a Stop's `background_tasks` lists that reports back, and the statuses of one still at it: the evidence gate's
# `_REPORTS_BACK` and `subagents.UNDER_WAY`, spelled again here so neither loads; a test holds them equal.
AGENT_KINDS = frozenset({"subagent", "workflow", "cloud session"})
UNDER_WAY = frozenset({"running", "pending", "in_progress", "starting", "queued"})
# The context the keep-alive waits for (`keepalive`): under it a cold re-read costs too little to bother.
KEEP_WARM_FLOOR = 150_000
# How much of the transcript's end is read for its last request.
TAIL_BYTES = 4 * 1024 * 1024


def agents_running(raw: dict[str, Any]) -> int:
    """How many of this chat's agents the Stop says are still at work: agent kinds only, never a shell, which
    may never end (the evidence gate's `_agents_at_work`)."""
    tasks = raw.get("background_tasks")
    return sum(1 for task in (tasks if isinstance(tasks, list) else [])
               if isinstance(task, dict) and str(task.get("type") or "").strip().lower() in AGENT_KINDS
               and str(task.get("status") or "").strip().lower() in UNDER_WAY)


def tail_lines(path: str, size: int = TAIL_BYTES) -> list[str]:
    """The whole lines in the last `size` bytes of `path`, oldest first; [] where it cannot be read."""
    try:
        with open(path, "rb") as handle:
            handle.seek(0, os.SEEK_END)
            end = handle.tell()
            handle.seek(max(0, end - size))
            text = handle.read(size)
    except (OSError, TypeError, ValueError):
        return []
    lines = text.decode("utf-8", "replace").split("\n")
    return lines[1:] if end > size else lines


def context_of(path: str) -> int:
    """The context of the chat's last request: input + cache writes + cache reads of the transcript's last
    main-thread assistant row (`spend.Turn.context`); 0 where the tail holds none."""
    for line in reversed(tail_lines(path)):
        usage = _main_usage(line) if '"usage"' in line else None
        if usage is not None:
            return sum(value for value in (usage.get(key) for key in (
                "input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens"))
                if isinstance(value, int) and value > 0)
    return 0


def _main_usage(line: str) -> dict | None:
    """The `usage` of a main-thread reply the model made (not one the harness wrote, `<synthetic>`), or None."""
    row = _loads(line)
    message = row.get("message") if isinstance(row, dict) else None
    if not isinstance(message, dict) or row.get("type") != "assistant" or row.get("isSidechain") \
            or str(message.get("model") or "").startswith("<"):
        return None
    usage = message.get("usage")
    return usage if isinstance(usage, dict) else None


def worth_keeping_warm(raw: dict[str, Any]) -> int:
    """The agents a Stop waits on when its chat's prompt cache is worth keeping warm, else 0: at least one
    agent still running and a context of `KEEP_WARM_FLOOR` or more. Under Codex, 0."""
    if codex():
        return 0
    running = agents_running(raw)
    return running if running and context_of(str(raw.get("transcript_path") or "")) >= KEEP_WARM_FLOOR else 0


def a_lite_turn_with_no_tree_to_put_away(raw: dict[str, Any]) -> bool:
    """A Stop in a clone running lite, by a chat with no agent tree of its own on disk. The lite Stop judges
    nothing; what a turn still owes there is its spent agents' trees (decision 0077), and with one recorded
    the library goes on and decides."""
    common = common_dir(str(raw.get("cwd") or os.getcwd()))
    return bool(common) and lite(common) and not _agents_trees(common, str(raw.get("session_id") or ""))


def common_dir(cwd: str) -> str:
    """The git common dir of the repository holding `cwd`, read off `.git` up the tree; "" where that is
    not all git would do (`GIT_DIR` and the like set, a `.git` file naming nothing) or no repository holds it.
    A tree's `.git` file names its own git dir, whose `commondir` names the clone's."""
    if not cwd or any(os.environ.get(name) for name in ("GIT_DIR", "GIT_COMMON_DIR", "GIT_WORK_TREE",
                                                       "GIT_CEILING_DIRECTORIES")):
        return ""
    here = os.path.abspath(cwd)
    while True:
        dot = os.path.join(here, ".git")
        if os.path.isdir(dot):
            return _common_of(dot)
        if os.path.isfile(dot):
            return _common_of(_named_in(dot, here))
        parent = os.path.dirname(here)
        if parent == here:
            return ""
        here = parent


def _named_in(dot: str, here: str) -> str:
    """The git dir a tree's `.git` file names, from `here`; "" when it names none."""
    try:
        with open(dot, encoding="utf-8-sig") as kept:
            line = kept.readline().strip()
    except (OSError, ValueError):
        return ""
    return os.path.normpath(os.path.join(here, line[len("gitdir:"):].strip())) \
        if line.startswith("gitdir:") else ""


def _common_of(git_dir: str) -> str:
    """The common dir of `git_dir`: the one its `commondir` names, else itself; "" for no directory."""
    if not git_dir or not os.path.isdir(git_dir):
        return ""
    try:
        with open(os.path.join(git_dir, "commondir"), encoding="utf-8") as kept:
            named = kept.read().strip()
    except OSError:
        return git_dir
    return os.path.normpath(os.path.join(git_dir, named)) if named else ""


def tier_b(common: str) -> str:
    """`store.tier_b_at`, read the same way: 3.x's folder while only that one is there."""
    now, before = os.path.join(common, TIER_B_DIRNAME), os.path.join(common, formerly.STATE_DIRNAME)
    return before if os.path.isdir(before) and not os.path.isdir(now) else now


def profile(common: str) -> str:
    """The same clone pin for the cheap Stop, normal hooks and private storage."""
    kept = _read(os.path.join(tier_b(common), PROFILE_FILE))
    if isinstance(kept, dict) and kept.get(PROFILE) in (LITE, FULL, CORP):
        return kept[PROFILE]
    return CORP if corp_folder(common) else LITE


def workspace_file() -> str:
    home = os.environ.get("CODEX_HOME") or os.path.expanduser("~/.codex")
    return os.path.join(home, "plugins", "data", f"{PLUGIN}-{MARKETPLACE}", "workspaces.txt")


def registrations() -> dict[str, bool]:
    """Legacy rows are paths. Only a marked row supplies a corporate default."""
    try:
        with open(workspace_file(), encoding="utf-8") as file:
            lines = file.read().splitlines()
    except FileNotFoundError:
        return {}
    roots = {}
    for line in lines:
        path = line.removeprefix("corp\t")
        if os.path.isabs(path):
            roots[path] = path != line
    return roots


def corp_folder(place: str) -> bool:
    """An explicitly linked folder supplies the default for new clones."""
    roots = [root for root, corporate in registrations().items() if corporate]
    if not roots:
        return False
    from . import hostos

    path = os.path.normcase(hostos.realpath(place))
    return any(path == root or path.startswith(root + os.sep) for root in map(os.path.normcase, roots))


def lite(common: str) -> bool:
    return bool(common) and profile(common) == LITE


def _agents_trees(common: str, chat: str) -> bool:
    """Whether a tree `worktree-create` made for one of `chat`'s agents is on disk: the records
    `worktree._agents_trees` reads, read the same way."""
    if not chat:
        return False
    records = os.path.join(tier_b(common), "worktrees")
    try:
        names = [name for name in os.listdir(records) if name.endswith(".json")]
    except OSError:
        return False
    return any(_an_agents_tree_of(_read(os.path.join(records, name)), chat) for name in names)


def _an_agents_tree_of(body: Any, chat: str) -> bool:
    """Whether one record is of a tree made for `chat`'s agent and still on disk."""
    return isinstance(body, dict) and bool(body.get("provisioned_by_plugin")) and bool(body.get("path")) \
        and not body.get("session_id") and body.get("harness_id") == chat and os.path.isdir(str(body["path"]))


def _read(path: str) -> Any:
    """A JSON file as `store.read_json` reads it, None for one absent or torn."""
    try:
        with open(path, encoding="utf-8-sig") as kept:
            return _loads(kept.read())
    except (OSError, ValueError):
        return None


# The founder's language (Claude Code's `language` setting) and the scripts it is written in, for the
# Stop's check that the reply they read is in it. Latin-script languages are not checked: their letters
# cannot tell them from English.
_CYRILLIC = ((0x0400, 0x052F),)
_SCRIPTS: dict[str, tuple[tuple[int, int], ...]] = {
    **{name: _CYRILLIC for name in ("russian", "ukrainian", "belarusian", "bulgarian", "macedonian", "kazakh",
                                    "kyrgyz", "tajik", "mongolian", "serbian", "tatar", "bashkir", "cyrillic", "ru",
                                    "uk", "be", "bg", "kk", "sr")},
    **{name: ((0x0370, 0x03FF),) for name in ("greek", "el")},
    **{name: ((0x3040, 0x30FF), (0x4E00, 0x9FFF)) for name in ("japanese", "ja")},
    **{name: ((0x4E00, 0x9FFF),) for name in ("chinese", "mandarin", "cantonese", "hanzi", "zh")},
    **{name: ((0xAC00, 0xD7AF), (0x1100, 0x11FF)) for name in ("korean", "ko")},
    **{name: ((0x0600, 0x06FF),) for name in ("arabic", "persian", "farsi", "urdu", "ar", "fa")},
    **{name: ((0x0590, 0x05FF),) for name in ("hebrew", "he")},
    **{name: ((0x0900, 0x097F),) for name in ("hindi", "marathi", "nepali", "hi")},
    **{name: ((0x0E00, 0x0E7F),) for name in ("thai", "th")},
    **{name: ((0x10A0, 0x10FF),) for name in ("georgian", "ka")},
    **{name: ((0x0530, 0x058F),) for name in ("armenian", "hy")},
}
# The last code point of the Latin blocks (Basic Latin to Latin Extended-B).
_LATIN_END = 0x024F
# What the founder reads as prose: code blocks (fenced or indented), quoted lines and backtick spans are
# not, whatever they say; nor is a word holding a slash, a link or a path (`_IS_A_PATH`). Every branch is
# matched in time linear in the reply, which every Stop reads before the lite exit.
_NOT_PROSE = re.compile(r"(```|~~~)[\s\S]*?(?:\1|\Z)|^(?: {4}|\t| {0,3}>).*$|`[^`\n]*`", re.M)
_WORD = re.compile(r"\S+")
# A two-letter code names the language only as the setting's first word: "English (UK)" is not Ukrainian.
_CODE_LENGTH = 2
# A reply this many Latin letters long, and under this share of the founder's script, goes back once.
REPLY_LATIN_FLOOR = 200
REPLY_SCRIPT_SHARE = 0.30
RESTATED_DIR = "restated"


def founders_language(cwd: str) -> str:
    """The `language` Claude Code answers the founder in, as its settings name it: the project's local
    file over its shared one over the user's. "" where none names one."""
    project = _project_root(cwd)
    named = os.environ.get("CLAUDE_CONFIG_DIR")
    user = os.path.join(named, "settings.json") if named else os.path.join(os.path.expanduser("~"), ".claude",
                                                                            "settings.json")
    files = [os.path.join(project, ".claude", name) for name in ("settings.local.json", "settings.json")] \
        if project else []
    for path in [*files, user]:
        kept = _read(path)
        if isinstance(kept, dict) and isinstance(kept.get("language"), str) and kept["language"].strip():
            return kept["language"].strip()
    return ""


def _project_root(cwd: str) -> str:
    """The checkout holding `cwd`: the nearest directory up the tree with a `.git`; "" for none."""
    here = os.path.abspath(cwd) if cwd else ""
    while here:
        if os.path.exists(os.path.join(here, ".git")):
            return here
        parent = os.path.dirname(here)
        here = "" if parent == here else parent
    return ""


def script_of(language: str) -> tuple[tuple[int, int], ...]:
    """The code point ranges `language` is written in; () for a Latin-script or unknown one. Any word of
    the name counts ("Simplified Chinese", "zh-TW"), and one written in its own script ("русский", "日本語")
    is read by that script; a name saying "Latin" ("Serbian (Latin)") is not checked."""
    words = re.findall(r"\w+", language.lower())
    if "latin" in words:
        return ()
    for place, word in enumerate(words):
        if word in _SCRIPTS and (place == 0 or len(word) > _CODE_LENGTH):
            return _SCRIPTS[word]
    return next((spans for spans in _SCRIPTS.values()
                 if any(_within(char, spans) for char in language)), ())


def _within(char: str, spans: tuple[tuple[int, int], ...]) -> bool:
    return any(low <= ord(char) <= high for low, high in spans)


def not_in_the_language(text: str, spans: tuple[tuple[int, int], ...]) -> bool:
    """Whether the prose of `text` is mostly Latin letters where the founder reads `spans`: at least
    `REPLY_LATIN_FLOOR` of them, and under `REPLY_SCRIPT_SHARE` of its letters in that script."""
    prose = _WORD.sub(lambda word: " " if "/" in word[0] or "\\" in word[0] else word[0],
                      _NOT_PROSE.sub(" ", text))
    latin = sum(1 for char in prose if char.isalpha() and ord(char) <= _LATIN_END)
    theirs = sum(1 for char in prose if _within(char, spans))
    return latin >= REPLY_LATIN_FLOOR and theirs < REPLY_SCRIPT_SHARE * (latin + theirs)


def _mark(raw: dict[str, Any]) -> str:
    """Where this chat's reply sent back for its language is marked; "" outside a repository."""
    common = common_dir(str(raw.get("cwd") or os.getcwd()))
    chat = re.sub(r"[^\w.-]", "_", str(raw.get("session_id") or ""))
    return os.path.join(tier_b(common), RESTATED_DIR, chat) if common and chat else ""


def reply_to_restate(raw: dict[str, Any]) -> str:
    """The founder's language when the reply this Stop ends on is not in it and should go back, else "".

    Never twice in a row: a Stop after one sent back (`restated`) lets the reply through and forgets the
    mark, as does one Claude Code already continued (`stop_hook_active`)."""
    mark = _mark(raw)
    if not mark:
        return ""
    if os.path.exists(mark):
        with contextlib.suppress(OSError):
            os.remove(mark)
        return ""
    message = raw.get("last_assistant_message")
    if raw.get("stop_hook_active") or not isinstance(message, str):
        return ""
    language = founders_language(str(raw.get("cwd") or ""))
    spans = script_of(language) if language else ()
    return language if spans and not_in_the_language(message, spans) else ""


def restated(raw: dict[str, Any]) -> None:
    """Mark this chat's reply as sent back, so its next Stop lets the reply through."""
    mark = _mark(raw)
    with contextlib.suppress(OSError):
        os.makedirs(os.path.dirname(mark), exist_ok=True)
        with open(mark, "w", encoding="utf-8"):
            pass


# How deep this module reads JSON. `json` reads nesting by recursion and has no depth of its own to set
# (#437); a hook event is a few levels deep, so anything deeper goes to the library, which reads it as it
# always did (`hookio.read_event`).
MAX_NESTING = 64
_STRING = re.compile(r'"[^"\\]*(?:\\.[^"\\]*)*"')
_BRACKET = re.compile(r"[\[\]{}]")


def _loads(text: str) -> Any:
    """`text` parsed, or None where it does not parse or nests past `MAX_NESTING`: counted over its
    brackets with its strings taken out, before `json` recurses into it."""
    depth = 0
    for bracket in _BRACKET.findall(_STRING.sub("", text)):
        depth += 1 if bracket in "[{" else -1
        if depth > MAX_NESTING:
            return None
    try:
        return json.loads(text)
    except ValueError:
        return None
