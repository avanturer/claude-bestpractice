---
title: A clone runs lite or full, and lite keeps the orchestration and drops what costs time
paths: plugin/lib/claude_bestpractice/config.py,plugin/bin/claude-bp,plugin/bin/pre-tool,plugin/bin/evidence-gate,plugin/bin/session-start,plugin/bin/setup,plugin/bin/claude-bp-mod,plugin/hooks/bestpractice.ts,plugin/lib/claude_bestpractice/board.py,plugin/lib/claude_bestpractice/policy.py,plugin/lib/claude_bestpractice/sessions.py,plugin/lib/claude_bestpractice/claude_process.py,plugin/bin/claude-bp-plan,plugin/lib/claude_bestpractice/freeze.py,plugin/lib/claude_bestpractice/quick.py,plugin/bin/pr-opened,plugin/bin/evidence-gate-after-the-turn,plugin/bin/checkpoint
date: 2026-12-06
---

## Decision
**One profile a clone, `lite` or `full`, in Tier B `profile.json`** (`config.profile`, read at every hook
call; since 3.6.0 only `{"profile": "full"}` is full, anything else lite: 0204). `claude-bp profile lite|full` writes that file only; under
Claude Code with the plugin on it needs the founder's line `profile lite|full`, spent on use (0006). "Under
Claude Code" is 0184's test, shared with `claude-bp-ci off` (`claude_process.under_claude_code`). pre-tool
refuses the spellings `shellcmd` reads early (`profiles_switched`), where only `config.PROFILES` name a
profile, read past redirections: `profile 2>&1` or `| head` is a look (card 0229). `profile.json` is guarded. The switch to lite names the open pull requests it leaves without the merge gate (card 0220).
**Lite keeps full's orchestration** (the board, the implementer's furnished agent tree, the planner-first line,
secret scan, plugin state, `+release`, `+migration`) **and drops what costs time**: no cards (card 0236, the
founder 07.12: «lite режим без карточек»): `claude-bp-plan add` makes none (the task goes in the agent's brief,
the planner's spec in its report), `claude-bp freeze` freezes none (the merge gate that reads one is off),
those from full stay for a switch back and no board or restore names them; a write claims none (card 0230);
the Stop judges nothing; no merge gate, `protect_trunk`, main-session worktree, conflict markers, "already tried", held-file wording, safety net,
vouch, digest, init request, auto-mode facts or pre-push hook. General-purpose, like Explore, runs on Sonnet as
under full (`on_sonnet`): the founder reversed lite's own-model exception 12.12.2026 («Агент general-purpose
везде де сонет должен быть»): the model is cost, not overhead. Both profiles carry the Orchestrator style (0198). Under lite pre-tool and the Stop read
the session record, write none and take no lease; every gate fails closed on a crash (card 0222). The profile
outranks config.json for what lite drops (`config._LITE_TAKES_OFF`). A hook with nothing to do leaves before
the library (`quick`): `pr-opened` at a batch with no edit (either profile), and the lite Stop with no agent
tree of the chat on disk. A lite start runs no card work; a resume or compaction takes no new baseline.

## Why
The founder, 06.12: «просто должна быть такая же оркестрация как в full без траты времени на лишнее»; «в fuddy
мы буквально оставляем все что есть сейчас». The hackathon's agent spawns came from the card pipeline, not a
line (0189). A Windows PreToolUse took ~0.7 s, each a locked rewrite of record and lease; ror2_mods' one crash
(#439) was such a write. fuddy's config.json pins every default. Tier B: a committed file flips with a checkout.
ror2_mods, lite on Windows, 06-08.12: `pr-opened` ran at 2,290 batches, 0.3 s each, and no pull request; a resume 10.2 s.

## Rejected
- **A `profile` key in config.json**: a checkout flips it. **config.json outranking the profile**: lite does
  nothing in fuddy. **A roles line**: 0189 measured it ignored 6/6. **Fail-open under lite**: lite writes
  nothing that can fail. **The word from every terminal**: with the plugin off no hook records it.

## Cost accepted
Closed at review: a stripped `CLAUDECODE`, a name built at run time, a script file, `python3 -c` or a direct
write of `profile.json`. Still open, as for `claude-bp-ci off` (0184): on Linux `env -u CLAUDECODE -u
CLAUDE_PID setsid -f …`; on Windows, with no /proc to find the parent, stripping both variables is enough.
Leases taken under full stand until their TTL. Merges under lite are the founder's to judge. Amended 12.12, the reviewer under both profiles (the Orchestrator style, step 5, after the merge in step 4): one background round on the merged diff once a finished change alters product or game behaviour, so its verdict names the merge's diff id and full's merge gate counts it (0161) instead of asking a second round, again only after a blocking finding, the first clean verdict ends it; a plan review only when the founder asks, two rounds at most; full's merge gate asks as before. Measured: under full the you_kassa hackathon ran 113 reviewer rounds (274M input tokens; one chat 66, 26 of them plan reviews that never converged); under lite ror2_mods ran 5, session-initiated, 3.1% of its tokens, and they found 4 real blocking bugs. Lite's style said the reviewer ran where the merge gate asks, which lite never does.