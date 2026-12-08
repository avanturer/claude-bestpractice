"""What a hook answers before the library loads (decision 0197).

On Windows a hook's process start and imports are most of the 0.15-0.3 s it costs, and `pr-opened` runs at
every batch and the Stop gate at every turn. Where the answer is already known from the event and two small
files, they give it from here: a batch with no edit, and a lite turn with no agent tree to put away. `json`,
`io`, `os` and `sys` only, and anything this module cannot tell goes on to the library, which decides as
it always did.
"""

from __future__ import annotations

import io
import json
import os
import re
import sys
from typing import Any, NoReturn

# `editcheck.EDIT_TOOLS` is this set, so the linter reads the batches this lets through.
EDIT_TOOLS = frozenset({"Edit", "Write", "MultiEdit"})
# `store.TIER_B_DIRNAME`, `config.PROFILE_FILE`, `config.PROFILE` and `config.LITE`, spelled again here so
# none of those modules loads; a test holds them equal.
TIER_B_DIRNAME = "claude-bestpractice"
PROFILE_FILE = "profile.json"
PROFILE = "profile"
LITE = "lite"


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


def silent() -> NoReturn:
    """`hookio.emit_silent()`, byte for byte."""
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


def lite(common: str) -> bool:
    """Whether the clone of `common` runs lite, as `config.profile` reads it: no file, a torn one or
    another name is full."""
    kept = _read(os.path.join(common, TIER_B_DIRNAME, PROFILE_FILE)) if common else None
    return isinstance(kept, dict) and kept.get(PROFILE) == LITE


def _agents_trees(common: str, chat: str) -> bool:
    """Whether a tree `worktree-create` made for one of `chat`'s agents is on disk: the records
    `worktree._agents_trees` reads, read the same way."""
    if not chat:
        return False
    records = os.path.join(common, TIER_B_DIRNAME, "worktrees")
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
