"""claude-bestpractice: enforcement, memory and parallel-session coordination for Claude Code.

Design rule that governs every module here: nothing that matters is asked of the
model. Enforcement lives in the harness or in git; the model's context carries only
what no program can check.

Standard library only, deliberately. Hooks run on every tool call in every session; a
dependency tree is latency, a failure mode, and a supply-chain surface for a component
whose entire job is to be trustworthy.
"""

__version__ = "2.27.1"

# What Claude Code calls this plugin, and the marketplace that lists it: `plugin.json` and
# `marketplace.json` say the same, and `PLUGIN@MARKETPLACE` is the id `enabledPlugins` and
# `claude plugin install` use. The plugin is not called `claude-bestpractice` because Claude
# Code 2.1.289 reserves every plugin name that starts `claude-` (decision 0029).
PLUGIN = "bestpractice"
MARKETPLACE = "claude-bestpractice"

MIN_PYTHON = (3, 9)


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
