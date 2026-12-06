---
title: On Windows a session's CLI is the CLAUDE_PID Claude Code lists under its conversation
paths: plugin/lib/claude_bestpractice/claude_process.py,plugin/lib/claude_bestpractice/hostos.py
date: 2026-12-06
---

## Decision
Amends 0134 for a machine with no `/proc`. **On Windows `CLAUDE_PID` names the hook's CLI only
where Claude Code's registry lists that pid, with the start Windows gives it now, under the
conversation `CLAUDE_CODE_SESSION_ID` names** (`claude_process.cli_of_this_process`); otherwise
the hook's parent with PARENT trust, as before. A start on Windows is GetProcessTimes' creation
FILETIME in decimal (`hostos.process_created`), and `pidDomain` is `win32:<platform.node()
lower-cased>`, both as Claude Code 2.1.337 writes them. Where /proc exists, and on macOS, nothing
changes.

## Why
Every Windows record was stamped with the hook's bash.exe (PARENT), whose death proves nothing, so
a closed session stood on every board until the 36 h ceiling: the founder's Windows clone showed
"OTHER LIVE SESSIONS (10)" on 28.11 with 13 PARENT records, ror2_mods "(2)" on 30.11. Measured on
the founder's machine 06.12: CLAUDE_PID and CLAUDE_CODE_SESSION_ID reach the hooks, the registry
file exists by SessionStart, procStart equals the GetProcessTimes creation time, pidDomain is the
host lower-cased. The registry's sessionId match stands in for the ancestry check /proc gives: a
CLAUDE_PID inherited past its CLI names no listed process, one with another start, or a CLI listed
under another conversation.

## Rejected
- **A Toolhelp32 parent walk**: a second Windows-only process API for what the sessionId match
  already settles, and it still could not tell a reused pid without the start time.
- **The 36 h ceiling over a live Windows CLI** (`_pid_proves_life` needs a boot id): no incident.
- **A repair step**: a running session's record is restamped with its CLI at its next hook; records
  of sessions gone before the upgrade carry no CLAUDE_PID to check and age out at the ceiling.

## Cost accepted
Where Windows will not answer (no kernel32, a process this user may not open) the start is "", so
nothing is named and nothing is declared dead. `claude-bp doctor` still calls a CLAUDE_PID
"unchecked" on Windows when the registry does not confirm it.
