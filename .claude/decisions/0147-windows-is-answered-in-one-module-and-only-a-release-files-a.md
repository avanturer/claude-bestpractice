---
title: Windows is answered in one module, and only a release files a defect
paths: plugin/lib/claude_bestpractice/hostos.py,plugin/lib/claude_bestpractice/store.py,plugin/lib/claude_bestpractice/sessions.py,plugin/lib/claude_bestpractice/worktree.py,plugin/lib/claude_bestpractice/defects.py,plugin/bin/claude-bp-report,plugin/bin/claude-bp-doctor
date: 2026-11-30
---

## Decision
**Every call that differs on Windows goes through `hostos`**: `replace`/`unlink` with a bounded
retry (about 1 s) on a sharing violation, `EACCES` on a lock file read as busy, the one
`pid_alive` (never `os.kill` there; "cannot tell" is alive), stopping a process, the one
`kernel32` loader, the `/proc` reads and the pid namespace, and `sandbox_env` for the doctor and the tests:
**built up, never filtered down** — only what Windows and the interpreter need to start a program
(`_CARRIED`) and the caller's `keep`, with `HOME`, `USERPROFILE`, `APPDATA`, `LOCALAPPDATA` set
to the sandbox; every `GIT_*`, `GH_*`, `CLAUDE*`, `XDG_*` and `PYTHONPATH` stays out.
An ast sweep (`tests/test_hostos.py`) refuses `os.replace`, `os.rename`, `os.kill`, `killpg`,
`ctypes` and a `/proc` literal anywhere else. Paths compared with git's are `as_posix()`.
**A defect report publishes no path**: `defects.sanitize` takes out the home directory in every
separator form, then drive, UNC, doubled-backslash and spaced paths, session ids and the login,
from every field of the title and body (`defects._published`, the one reader of a report there). An unquoted path is cut at its last separator, so a space in its final part can leave the word after it. **Only an installed release files a defect on its own**; a copy run from a
checkout records it locally, stamped `<version>+checkout`. **A session reports through a quoted
heredoc on stdin**, one instruction (`defects.HOW_TO_REPORT`) quoted by every refusal, the CLI
and the founder-defaults skill. A `RecursionError` names the frame that repeats most.
CI runs the Windows-relevant tests on `windows-latest` beside Ubuntu.

## Why
#439, #440, #442 and #443 were one cause: each Windows fix reached the site it was made at
(store's own probe had it, `sessions.pid_alive` returned True; the one probe is now
`hostos.pid_alive`), and the next site
shipped the same defect. #439 was filed by the reporter with a local path and session id in a
public issue, under a footer saying it carried nothing from the repository. #437 was filed
automatically from a reviewer's probe of a dev tree, under a version that did not name the code.
#436's report lost the code span it described: a double-quoted argument ran its backticks.

## Rejected
- **Fixing each site the reports named.** That is how two probes and seven unretried replaces
  came to exist.
- **Inheriting the whole environment into the doctor's sandbox.** The founder's own variables
  would leak into gates under test.

## Cost accepted
A Windows write behind a reader waits up to a second. Where Windows cannot name a session's own
CLI (no `/proc`), its record stays parent-trusted and is cleared by the heartbeat ceiling, not by
its pid. A dev copy's crash is never filed by
itself. The Windows CI job runs only where the repository's CI switch is on.
