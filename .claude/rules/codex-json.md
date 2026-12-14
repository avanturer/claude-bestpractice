---
paths: plugin/hooks/codex.json
---

# What `plugin/hooks/codex.json` cannot say itself

The template of the gates Codex runs (decision 0208). The plugin's Codex manifest registers no hook
(`"hooks": {}`); every sync writes each handler here into `<CODEX_HOME>/hooks.json` as a user hook,
its commands rewritten to `"<launcher>" <gate> --host=codex` and `& "<launcher>.cmd" <gate> --host=codex`,
every other key as written here. Claude Code never reads this file: it reads `plugin/hooks/hooks.json`,
whose notes are `hooks-json.md`. Change one host's file and the other host is unchanged.

## The whole file

Codex 0.177.4 parses a hooks file with `deny_unknown_fields`: one key it does not know and the
whole file is refused, every gate gone. Top level `description`, `hooks`; a group `matcher`,
`hooks`; a handler `type`, `command`, `commandWindows`, `timeout`, `async`, `statusMessage`,
`onFailure`, `additionalContextLimit`. No `$comment`, `once`, `if`, `asyncRewake`,
`rewakeMessage`, `modules`: that is why Claude's file cannot be shared.
`tests/test_codex_reads_its_own_manifest_and_hooks_file.py` holds all of this.

Every command ends `--host=codex`. It is the only signal a gate has of whom it answers; hookio
reads and strips it (card 0272). hooks.json never carries it, so no flag is Claude Code.

The commands keep the plugin-hook form, which `vbw doctor --host=codex` runs from the checkout
and the installer reads the gate name from. POSIX: `"${CLAUDE_PLUGIN_ROOT}/bin/<gate>" --host=codex`, run by `$SHELL -lc`; quoted for an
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

Codex trusts a user hook by its declaration (event, matcher, handler with its command): a change to
a handler here makes that entry untrusted until the next sync trusts it again, at the next session
start of the new version. A version bump ships it like any file under `plugin/`.

## SessionStart: session-start, 30 s, additionalContextLimit 5000

No matcher: every source (startup, resume, clear, compact, fork) gets the board and the
registration, for the reason hooks-json.md gives for `fork`. Codex has no output styles, so the
Orchestrator's body leads the main session's start here at every source.

`additionalContextLimit` is in tokens (Codex's default 2,500) and Codex counts four bytes a token;
past it the text is replaced by a head, a tail and a file path the model may never open. 5,000 holds
the most the start can say: the style's lead plus `hookio.MAX_ADDITIONAL_CONTEXT_CHARS` of board,
Russian at two bytes a char. A longer style or a larger fence raises it, and
`tests/test_the_main_session_runs_the_orchestrator_style.py` fails until it does.

## SessionEnd: session-end, 3 s, no onFailure

The chat closed, or sat idle 30 minutes; main thread only, `reason` "other". Codex clamps the
timeout to 1-3 s and refuses `onFailure` here. The gate writes `ended_at` on the chat's record and
nothing else, no git: one app serves many chats, so its process cannot say this one ended. A
`resume` start stands the record up again.

## UserPromptSubmit: prompt-capture, 15 s

The founder's words, `+merge`, `+release`, `+migration` among them, are recorded only here.

## PreToolUse: pre-tool, 15 s, onFailure block

Every tool that writes (`Bash`, `apply_patch`, an MCP server's file tools), spawns
(`spawn_agent` both names), searches (`web_search` both names, MCP search and fetch tools), or
opens, reads, updates or merges a pull request through MCP. Codex names a server's tool
`mcp__<server>__<tool>` as Claude Code does; the file-writing names are `servers.WRITING`, and
`tests/test_a_servers_writes.py` holds this matcher and hooks.json's to every one of them. `onFailure: block`: a pre-tool that cannot start holds the call, as on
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

## PermissionRequest: pre-tool, 15 s, matcher `^Bash$`, no onFailure

Codex asks it when the sandbox holds a shell call back (a write to `.git`, the network, the home
directory), before its `auto_review` reviewer, and an allow there approves the call outright. The
call has been through PreToolUse already. pre-tool answers `{"decision": {"behavior": "allow"}}`
for what `vouch.for_bash` vouches for on Claude Code, and a push of a non-trunk branch, once every
refusal rule lets it through; `behavior: deny` with a refusal rule's reason; nothing otherwise, and
the reviewer decides, never the founder. Codex refuses `updatedInput`, `updatedPermissions` and
`interrupt` here (`hookio.answer_the_permission_request`). No `onFailure`: a hook that fails
leaves the call to the reviewer, which is where it would go anyway.
