---
paths: plugin/hooks/codex.json
---

# What `plugin/hooks/codex.json` cannot say itself

Codex's hooks file, named by `plugin/.codex-plugin/plugin.json` (card 0273, decision on card 0270).
Claude Code never reads it: it reads `hooks/hooks.json`, whose notes are `hooks-json.md`. Change
one host's file and the other host is unchanged.

## The whole file

Codex 0.177.4 parses a hooks file with `deny_unknown_fields`: one key it does not know and the
whole file is refused, every gate gone. Top level `description`, `hooks`; a group `matcher`,
`hooks`; a handler `type`, `command`, `commandWindows`, `timeout`, `async`, `statusMessage`,
`onFailure`, `additionalContextLimit`. No `$comment`, `once`, `if`, `asyncRewake`,
`rewakeMessage`, `modules`: that is why Claude's file cannot be shared.
`tests/test_codex_reads_its_own_manifest_and_hooks_file.py` holds all of this.

Every command ends `--host=codex`. It is the only signal a gate has of whom it answers; hookio
reads and strips it (card 0272). hooks.json never carries it, so no flag is Claude Code.

POSIX: `"${CLAUDE_PLUGIN_ROOT}/bin/<gate>" --host=codex`, run by `$SHELL -lc`; quoted for an
install path with a space, as in hooks.json. Windows: `commandWindows`
`& "${CLAUDE_PLUGIN_ROOT}/bin/<gate>.cmd" --host=codex`, run by `powershell -NoProfile -Command`.
Measured: an extensionless path, or a `.cmd` without `&`, runs nothing, and the call goes on.

A handler that cannot start, exits non-zero but 2, times out or prints JSON Codex refuses has
"failed", and the call goes on, unless it says `"onFailure": "block"`. Codex refuses `onFailure`
on an `async` handler and on SessionEnd, PreModelRequest, PostModelRequest.

Matchers: empty or `*` is every tool; only letters, digits, `_` and `|` is an exact list;
anything else a regex searched, not anchored, so each alternative carries its own `^…$` or `…$`.
A Code Mode script's nested calls arrive with separators stripped (`collaborationspawn_agent`,
`collaborationwait_agent`, `webrun`); outside Code Mode the same tools are `spawn_agent`,
`wait_agent`, `web_search`. Each matcher names both. A shell line is `Bash` either way; a patch
is `apply_patch`, one event for every file it touches.

Any byte changed here makes every plugin hook "modified" in Codex until re-trusted (cards 0278,
0279): it ships with a version bump like any file under `plugin/`.

## SessionStart: session-start, 30 s

No matcher: every source (startup, resume, clear, compact, fork) gets the board and the
registration, for the reason hooks-json.md gives for `fork`.

## UserPromptSubmit: prompt-capture, 15 s

The founder's words, `+merge`, `+release`, `+migration` among them, are recorded only here.

## PreToolUse: pre-tool, 15 s, onFailure block

Every tool that writes (`Bash`, `apply_patch`), spawns (`spawn_agent` both names), searches
(`web_search` both names, MCP search and fetch tools), or opens, reads, updates or merges a pull
request through MCP. `onFailure: block`: a pre-tool that cannot start holds the call, as on
Claude Code. Codex refuses `ask`, `continue:false`, `stopReason`, `suppressOutput`, and an
`allow` without `updatedInput` here, and with `block` any of them would refuse the call: hookio
writes none of them under `--host=codex` (card 0272).

## PostToolUse: pr-opened, 15 s

The only event that carries a call's result: the pull request number `gh pr create` printed, that
a merge ran, what an agent answered. `apply_patch` for the lint after an edit: Codex has no
PostToolBatch. `wait_agent` both names for an agent's reply. No `if` in Codex, so it starts on
every shell line and leaves before any git when the line runs no `gh pr`.

## SubagentStart: subagent-brief, 60 s

The brief and the founder's words to every agent. Codex lets it add context, not stop the agent.
Codex has no WorktreeCreate: here the tree of a role whose definition says `isolation: worktree` is
made (card 0286), waiting up to `worktree.HOOK_WAIT_SECONDS` for the clone's tree lock, hence the
60 s WorktreeCreate has on Claude Code.

## SubagentStop: subagent-brief, 60 s

The one event that carries an agent's last message on Codex: an `independent-reviewer`'s verdict
is recorded from it, and the agent's tree removed when it left nothing there (`git worktree
remove`, hence the time). Silent: a block would send the agent on.

## PreCompact: checkpoint, 60 s

Writes the checkpoint; SessionStart `compact` restores it. Codex takes no instructions for the
summary here.

## Stop: evidence-gate, 3600 s, not async

Codex acts on a Stop answer only from a handler it waits for, and has no `asyncRewake`: the gate
judges in the turn, `{"decision":"block","reason":…}` on exit 0 holds it, and the founder waits
for the run. An hour, as on Claude Code. Not `evidence-gate-after-the-turn`, which exists to
answer after the turn.

## Later

PermissionRequest (card 0283), SessionEnd (0281, Codex clamps it to 3 s, no `onFailure`) are
added by their cards, each with its section here.
