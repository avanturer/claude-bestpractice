"""Every name this plugin had before 4.0.0, read and never written.

Before 4.0.0 the marketplace was `claude-bestpractice`, the plugin `bestpractice` (before 2.0.0,
`claude-bestpractice` too), the commands `claude-bp*` and the environment `CLAUDE_BESTPRACTICE_*` and
`CLAUDE_BP_*`. A machine, a clone, a committed doc or a running 3.x chat still carries those, so
whatever reads such state reads the old spelling from here, beside the new one, and writes only the
new. Nothing else in the plugin may spell an old name: `tests/test_the_plugin_is_named_vibecode_bestway.py`
holds every other file to that. A spelling leaves here when its reader goes: the commands and the
environment once the repairs that shipped with the rename are gone; the plugin's words, enablement keys,
hook markers and state folders not before no copy can have written them.
"""

from __future__ import annotations

import os
from collections.abc import Mapping

# The marketplace and the plugin ids under it: `<plugin>@claude-bestpractice` for each plugin name it
# ever listed, the 2.x one first. `vibecode-bestway@claude-bestpractice` is how a 3.x self-update
# that read the renamed manifest under the old marketplace would key it.
MARKETPLACE = "claude-bestpractice"
PLUGIN = "bestpractice"
PLUGINS = (PLUGIN, MARKETPLACE)
REPOSITORY = "avanturer/claude-bestpractice"
# The Python package under `plugin/lib`, where a commit made before the rename keeps `__version__`.
PACKAGE = "claude_bestpractice"

# The state folders: `.claude/claude-bestpractice/` (Tier A) and `<git common dir>/claude-bestpractice/`
# (Tier B); the install script's clone, `~/.claude-bestpractice`.
STATE_DIRNAME = "claude-bestpractice"
HOME_CLONE = ".claude-bestpractice"

# The files a machine keeps of the plugin: the held settings, their lock, Codex's install record.
HELD = "claude-bestpractice-held.json"
HELD_LOCK = "claude-bestpractice-held.lock"
CODEX_STATE = "claude-bestpractice-install.json"
# What marked a Codex agent role the plugin wrote, and the folder in `<CODEX_HOME>` its gates'
# launcher lay in, which the user hooks it wrote name.
CODEX_ROLE_MARKER = "# managed by bestpractice"
CODEX_LAUNCHER_DIR = f"plugins/data/{PLUGIN}-{MARKETPLACE}"

# The pre-push hook 3.x wrote: its marker and version stamp, the backup of what it replaced, and
# the name a hook it chained was kept under.
PRE_PUSH_MARKER = "# claude-bestpractice pre-push gate"
PRE_PUSH_STAMP = "# claude-bestpractice hook version:"
PRE_PUSH_BACKUP_SUFFIX = ".claude-bestpractice.bak"
PRE_PUSH_DISPLACED = "pre-push.claude-bestpractice-original"
# The GitHub variable a hosted check was gated on.
CI_VARIABLE = "CLAUDE_BESTPRACTICE_CI"

# The commands: `claude-bp` and `claude-bp-<x>`, aliases of `vbw` and `vbw-<x>` in `plugin/bin`.
COMMAND = "claude-bp"
# What the plugin said under the old name: the voice every message opened with, the markers in
# front of a delivered fact, and the line over an injected block.
VOICE = "claude-bestpractice:"
INBOX_MARKERS = ("[claude-bp]", "[claude-bestpractice]")
# The settings key quarantined hooks were parked under, and the trailer on a commit lite carried.
QUARANTINE_KEY = "_claudeBestpracticeQuarantined"
CARRIED_TRAILER = "Carried-by: claude-bestpractice"
# The head of an auto-mode environment entry the plugin wrote, before the repository's path.
POLICY_MARK = "[claude-bestpractice"
# Temporary folders 3.x made, which cleanup still takes.
TEMP_PREFIXES = ("claude-bestpractice-", "claude-bp-")

# The environment: each new prefix and the 3.x one it replaced.
_ENVIRONMENT = (("VIBECODE_BESTWAY_", "CLAUDE_BESTPRACTICE_"), ("VBW_", "CLAUDE_BP_"))


def command(name: str) -> str:
    """The 3.x name of command `name`: `vbw-plan` -> `claude-bp-plan`; any other name as it is."""
    return COMMAND + name[len("vbw"):] if name == "vbw" or name.startswith(("vbw-", "vbw.")) else name


def environment_name(name: str) -> str:
    """The 3.x name of environment variable `name`, or `name` where it had none."""
    for now, then in _ENVIRONMENT:
        if name.startswith(now):
            return then + name[len(now):]
    return name


def getenv(name: str, default: str | None = None, environ: Mapping[str, str] | None = None) -> str | None:
    """`name` from the environment, else its 3.x name, else `default`: a switch the founder set
    under the old name still holds."""
    environ = os.environ if environ is None else environ
    value = environ.get(name)
    return environ.get(environment_name(name), default) if value is None else value
