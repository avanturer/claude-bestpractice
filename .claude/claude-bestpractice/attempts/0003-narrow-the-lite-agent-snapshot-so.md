---
title: Narrow the lite agent snapshot so a folder counts as secret only by form (dot-folder, .ssh/.aws/.gnupg, exact names)
outcome: failed
paths: plugin/lib/claude_bestpractice/worktree.py
branch: lite-ror2
session: 
recorded_at: 1796748813
---

it let secrets/ and credentials/ without a dot into the agent branch again (review of f774bbb6); reverted. Card 0240: add exact folder names secrets/secret/credentials, scan content of carried untracked files, say in the brief what was not carried