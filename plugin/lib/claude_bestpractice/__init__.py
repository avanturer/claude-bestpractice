"""claude-bestpractice: enforcement, memory and parallel-session coordination for Claude Code.

Design rule that governs every module here: nothing that matters is asked of the
model. Enforcement lives in the harness or in git; the model's context carries only
what no program can check.

Standard library only, deliberately. Hooks run on every tool call in every session; a
dependency tree is latency, a failure mode, and a supply-chain surface for a component
whose entire job is to be trustworthy.
"""

__version__ = "3.4.0"

# What Claude Code calls this plugin, and the marketplace that lists it: `plugin.json` and
# `marketplace.json` say the same, and `PLUGIN@MARKETPLACE` is the id `enabledPlugins` and
# `claude plugin install` use. The plugin is not called `claude-bestpractice` because Claude
# Code 2.1.289 reserves every plugin name that starts `claude-` (decision 0029).
PLUGIN = "bestpractice"
MARKETPLACE = "claude-bestpractice"

# MIN_PYTHON: the oldest Python the hooks run on. Not python.org's oldest (3.10 is past its end of
# life): a project of the founder's runs its hooks on 3.10, and the floor rises only once none pins
# it and `ubuntu-latest` has no build of it (decision 0170). SUPPORTED_FROM: python.org's oldest;
# below it SessionStart says how to raise the project's Python. The workflows, `install.sh` and
# the READMEs are held to MIN_PYTHON by tests/test_an_old_python_is_told_to_upgrade.py.
MIN_PYTHON = (3, 10)
SUPPORTED_FROM = (3, 11)

PYTHON_UPGRADE = (
    "Upgrade this project's Python to {need} or newer where it is pinned (`mise.toml`, "
    "`.python-version`, `requires-python` in `pyproject.toml`, the venv first on PATH), "
    "recreate the venv, raise the project's CI matrix to match, and run the project's tests."
)


def _below_the_floor():
    """Under a Python older than MIN_PYTHON, say so in one line and end the command before a
    module that needs a newer one is imported. A hook exits 0: `pre-tool` is on `onFailure:
    block`, so crashing on a newer syntax would refuse every call in that project. SessionStart's
    stdout reaches the model; a command of the founder's (`claude-bp*`) exits 1; `worktree-create`
    exits 2, as a tree it cannot make does (decision 0104): at 0 with no path Claude Code fails the
    tree and shows no reason. Kept to what any Python 3 parses: no annotations, no f-strings."""
    import os
    import sys

    if sys.version_info >= MIN_PYTHON:
        return
    name = os.path.basename(sys.argv[0]) if sys.argv else ""
    line = ("claude-bestpractice: this project's hooks run on Python %d.%d at %s, older than the "
            "%d.%d its gates need, so they are off. " % (sys.version_info[:2] + (sys.executable,)
                                                        + MIN_PYTHON)
            + PYTHON_UPGRADE.format(need="%d.%d" % SUPPORTED_FROM))
    print(line, file=sys.stdout if name == "session-start" else sys.stderr)
    sys.exit(2 if name == "worktree-create" else 1 if name.startswith("claude-bp") else 0)


_below_the_floor()


def _speak_utf8() -> None:
    """Read and write the standard streams as UTF-8, whatever the locale says.

    Claude Code writes each hook's event to stdin and reads its stdout and stderr as UTF-8, and
    so does the hooks module's `$.process.run`. Python decodes a pipe with the locale's code
    page where that is not UTF-8: cp1251 on a Russian Windows, measured. There `prompt-capture`
    kept «продолжи всё» as «РїСЂРѕРґРѕР»Р¶Рё РІСЃС‘», the commit gate counted a 66-character
    Russian subject as 107, and every `—` of a digest reached the model as U+FFFD. Every command
    in `bin/` imports this package before it reads or writes anything, so this is the one place.
    A stream already UTF-8 (a console, `PYTHONUTF8=1`) is left alone.
    """
    import sys

    for name in ("stdin", "stdout", "stderr"):
        stream = getattr(sys, name, None)
        encoding = str(getattr(stream, "encoding", "") or "").lower().replace("-", "").replace("_", "")
        reconfigure = getattr(stream, "reconfigure", None)
        if encoding == "utf8" or reconfigure is None:
            continue
        try:
            reconfigure(encoding="utf-8", errors="replace")
        except (ValueError, OSError):
            continue


_speak_utf8()
