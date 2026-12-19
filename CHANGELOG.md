# Changelog

## v4.8.0

- Added `corp` for Claude Code and Codex. It keeps team changes focused,
  separates private work from delivery and asks for one approval per recognised
  commit or visible action. An optional parent folder supplies shared rules.
- All profiles check current public evidence before architecture, stack and model decisions.

## v4.7.1

- Claude Code checks overlapping Bestway implementer assignments and writes in
  the same chat. Both hosts keep follow-ups with the owner and reserve new
  implementer assignments for the lead.
- Reviewers get a warning when a diff cannot be registered. `vbw diff-id` fails
  if no matching registration can be verified. Codex role commands on macOS use
  the hook's interpreter. `vbw codex status` shows the current folder's settings.
- Linked workspaces disable defect reporting and require separate merge consent
  for recognised GitLab merges. Unlinked projects keep their publication settings.

## v4.7.0

- Codex users can link an outer folder with `vbw profile full --workspace DIR`.
  New chats, resumed chats and linked worktrees get the path to the live rules.
  Recognised publication actions require a one-use `+publish` reply in that chat.
  Existing profiles keep their current behaviour until a folder is linked.
- On macOS, the Codex gate launcher uses the installer's Python interpreter
  when launched by a desktop app with a different PATH.

- When Git could not resolve a review base, `vbw diff-id` said nothing changed.
  It now distinguishes unavailable comparisons from a verified empty diff.

- A Python project using only unittest was assigned pytest, which was missing.
  Bestway now detects standard TestCase suites that one discovery run can cover,
  including a tests directory without an __init__.py. Mixed suites keep pytest.

- A WSL checkout lost access to preferences when its device number changed.
  On filesystems that provide a stable ID, Bestway now records it alongside
  the verified main directory so a later device change preserves access.
  An already mismatched legacy marker still requires manual verification.

## v4.6.8

- Keep the original and reviewed versions available for comparison, including outside
  Git. Check recurring failures across affected entry points before the next review.
- Leave a delegated read to one reader. Verify the exact changes on every affected path
  before chaining checks after an edit with no success signal.

## v4.6.7

- A follow-up about a growing chat was delayed behind an unrelated check. Reassess
  new requests before resuming a wait. Reuse verified coverage for appended messages.

- Keep measuring shared instructions without failing a build over an estimated token count.
  Shortening instructions to fit that estimate lost search and worktree guidance in testing.
  Host delivery checks still apply.

- A clipped preview of a chat was mistaken for a full read. Route long user documents
  and chats to the local reader, including outside Git. Ask for cited coverage, gaps
  and changes of position. Keep targeted questions local.
- Avoid 1 ms yields and repeated one-second polls and verify edits returning `{}` before dependent
  checks. Codex usage reports now state the limits of saved rollouts and thread links.

## v4.6.6

- Route even a single web lookup to the web researcher by default. Keep follow-ups
  with the same researcher when available. Reuse verified findings across roles
  without skipping independent review or required checks.

- Both hosts group independent reads for one decision and chain predictable local
  work only after confirmed success. Stop for uncertainty, cancellation or approval.
  Reuse project scripts and wait when the next step needs a result.
- Deliver search and log guidance directly to leads and implementers even when
  no skill is loaded. A missing Git executable no longer drops the agent brief.
- The 4.6.5 release failed after merge because the shared style grew to about 813
  tokens and the fast check missed its 730-token cap. Run the budget first in
  the fast check. Allow 1,050 tokens for the shared style.

## v4.6.5

- Codex explorer no longer receives the extra copy of the user's messages (up to
  3,000 characters per search). Reviewers and implementers retain the request.
- Both hosts direct the owner to look up known symbols and hand off independent bulk
  reads before scanning. Readers can use Code Mode without delegating the search again.
- Review a completed behaviour change once. Fix blockers together, review the affected
  delta and stop on a clean verdict for the current diff. Full's merge rules still apply.

## v4.6.4

- A numbered merge from another checkout now runs the final checks in the open
  pull request's own worktree. Destructive migrations still need separate approval.

- Choose an owner before reading implementation details. A backlog alone leaves the
  current outcome with the lead. Send bulk local searches to the read-only explorer
  and reserve the web researcher for web sources. Check a stable revision and resume
  the same Codex operation on timeout.
- Codex returns to model defaults once when the user configuration sets a 1,000,000-token window and a 600,000-token compaction threshold together. Later edits and other combinations stay intact. Claude Code context settings are unchanged.

## v4.6.2

- Related edits could trigger separate handoffs and reviews before one outcome was ready. Both hosts now group edits by outcome and ask the owner to check affected paths for the same cause before handoff. Independent review covers the completed outcome. Required checks and follow-up reviews still apply.

## v4.6.1

- Upgrading from 4.5.0 also brings the changes tested locally in 4.6.0. Both hosts follow the project's memory protocol when present. Otherwise they can save explicit preferences locally for this clone. Codex also finds project rules when editing existing files.

- Large batches could bury errors or unfinished calls in truncated output. Both hosts now ask the lead to keep the combined output brief, retain each call's status, errors and pending IDs, and check the original output when evidence is missing.

## v4.6.0

- Both hosts locate the project's memory protocol. For repositories without one, the memory skill curates explicit clone-local preferences with revision checks, expiry, bounded recall and erasure.

- Codex missed project rules on edits to existing files. In both profiles, `apply_patch` now names each matching file under `.claude/rules/` once, even when several files in the patch share a rule. Invalid glob ranges no longer block a Codex patch.

## v4.5.0

- Claude Code and Codex now ask the owner for concise results and keep logs local. Leads use notifications and request specific excerpts. A fresh reviewer checks fixes against the last verified review where allowed. Required checks still apply.
- Listing every plugin could delay Codex Git marketplace updates on Windows by minutes. With an explicit enabled flag, Codex reads the active version from the launcher. Older installs without the flag or launcher keep the CLI check.

## v4.4.0

- Active chats in Claude Code and Codex now check for releases in the background on startup and user prompts, at most once every 15 minutes across chats. The default installer clone fast-forwards only on a clean main tracking the official repository. Open chats use updated gates on their next call. Instructions already loaded by the host wait for a reload or new chat.
- Codex refreshes the launcher and managed agent roles from the new installed copy. Git marketplaces use Codex's own upgrade. A local install receives a new version only when enabled.
- Claude Code and Codex keep implementation with the lead in a chat dedicated to one outcome. Leads coordinating other work, preserving unrelated changes or required to delegate use one isolated implementer per outcome. Both profiles keep independent behaviour review and verification.
- An agent could start at a newer remote commit than its lead. Both hosts now keep the linked parent worktree's selected commit, including detached HEAD. Main checkout refresh and Lite snapshots are unchanged.
- Separate planning runs only on explicit request for independent planning or when the project requires a separate spec or independent acceptance tests. The lead answers status from current evidence and follows up on research gaps with the author.
- Codex now receives the shared lead instructions outside Git at startup, on resume and after compaction. No repository state is created there.
- Claude Code auto mode can return a review through `SubagentHandback`. The merge check now counts the independent reviewer's report for the diff it names, so a placeholder no longer forces another review (#561).
- The README records the 15 December 2026 check of Codex 0.177.4 and Claude Code 2.1.347.
- The release replay test disables automatic Git maintenance in its temporary repository so a lock cannot disappear during the copy (#555).

## v4.1.0

- `vbw spend --codex` breaks down requests, cached and uncached input tokens and output tokens by role and model. It counts compactions and agent follow-up turns across the whole report. Select a project, a thread with its agents or all projects, and narrow the time range with `--between`.
- Claude Code and Codex keep fixes and local checks with one owner per module. Codex uses `followup_task` to wake an idle owner. The lead runs the integrated check once and verifies the user journey on the merged revision. A fresh reviewer checks behaviour changes.
- Codex chooses when to compact context unless you set a limit. On upgrade the plugin releases its old override, restores any previous limit and respects later edits. Claude Code's compaction settings, models and effort levels stay unchanged.
- Fresh installs leave Codex access settings and defaults alone. If all three access settings still match the old plugin's overrides, sync or removal restores your prior choices once, including Full Access if you chose it, and removes overrides for originally unset keys. All three settings stay as they are if you edited or deleted one or if Codex explicitly rejects the retired `untrusted` policy.
- `vbw-ci run --summary` gives a short report with the same checks and exit codes. Full logs rotate under `vibecode-bestway/checks` in the machine's cache. Other tools' output stays unchanged.
- On Windows, `vbw-ci` runs heavy checks one at a time across all working directories that share the machine's lock.
- In the full profile, merging by number after a background `gh pr create` now verifies the PR before applying merge checks. A late PR number could let a destructive migration through without `+migration`.
- `vbw codex status` reads the plugin list even when the Codex CLI writes warnings to stderr. Codex usage limits retain the sample time so reading an old rollout again cannot make stale usage look current.

## v4.0.0

- **The plugin, its marketplace and its repository are `vibecode-bestway`** (card 0319, decision 0209, on the founder's word): id `vibecode-bestway@vibecode-bestway` from `avanturer/vibecode-bestway`; `landing-not-slop@vibecode-bestway`; package `plugin/lib/vibecode_bestway`; hooks module `plugin/hooks/vibecode-bestway.ts`; agents and commands `vibecode-bestway:*`; commands `vbw` and `vbw-<x>` (with `.cmd` twins); environment `VIBECODE_BESTWAY_<X>` and `VBW_<X>`; the voice "vibecode-bestway: " and the inbox marker `[vbw]`. The marketplace's `renames` maps `claude-bestpractice` and `bestpractice` to `vibecode-bestway`. Plugin MCP tools are `mcp__plugin_vibecode-bestway_<server>__<tool>`: Claude Code keeps a plugin name's hyphen in a tool name (its own `mcp__plugin_claude-science_*` rules, 2.1.346).
- Every old name is still read where state or habit carries it, from one module, `formerly.py`: each `claude-bp*` command runs as an alias of its `vbw*` namesake (gates that judge a command, `profile`, the ledger's card verbs, `claude-bp-ci` verbs and vouching, know both); an old `CLAUDE_BESTPRACTICE_<X>` / `CLAUDE_BP_<X>` switch holds when the new one is unset; `enabledPlugins` `false` under any id the plugin has had switches it off; the plugin's 3.x words ("claude-bestpractice: ", `[claude-bp]`, `[claude-bestpractice]`) are still known as its own; 3.x's auto-mode policy entries, quarantined hooks and lite's carried commits are still found. `tools/refusals.py` and `tools/checkup.py` read both voices.
- Every new name, and what still answers to the old ones: README, "From 3.x to 4.0".
- On Codex a `spawn_agent` of a plugin role (planner, implementer, independent-reviewer, web-researcher, explorer) without `fork_turns: "none"` is refused with that fix (card 0320): Codex's default copies the chat's whole history, and in one chat 9 spawns of 9 left it out, two independent reviewers started at 101k and 178k tokens and agents worked on the chat's tree paths. Refused rather than rewritten through `updatedInput`, which no real Codex has been seen to apply to a spawn. The Codex start says `fork_turns` `none` beside the roles. Other agent types and Claude Code are unchanged.
- A Codex agent's brief opens in Codex's terms (card 0320): its roles by Codex's names, `spawn_agent` with fork_turns `none`, and a compound git line said to go to Codex's approvals reviewer; it opened with Claude Code's `vibecode-bestway:` names, Explore and "which Claude Code refuses". Claude Code's brief is unchanged.
- The Codex start says to wait on a running cell once, `wait` with yield_time_ms set to its expected run time, and to put independent operations in one `exec` with Promise.all (card 0320): in one chat 266 cell waits were 17% of its cost, 50 of them of 5 s or less, and about 5% of execs batched.
- `install.sh` no longer takes out the 1.x id `claude-bestpractice@claude-bestpractice`: every id under the old marketplace is the machine move's to take.

## v3.8.5

- A Codex escalation no longer refuses what the founder's word allowed (card 0292): PermissionRequest re-ran every refusal rule after PreToolUse, and the promotion and migration rules, which spend `+release` / `+migration` as they let a call through, found the word already spent and denied the call. The request now skips those two rules; PreToolUse judged that very call.
- A failed `codex plugin marketplace upgrade` reads as a failure unless Codex answers that the marketplace "is not configured as a Git marketplace" (card 0303); a Git marketplace whose fetch failed read as ok.
- Codex `hooks.json` is written through a dotfile manager's symlink instead of replacing it, and its non-ASCII text stays as written instead of `\uXXXX` (card 0307).
- `claude-bp codex remove` takes out our hook trust keys when Codex printed hooks.json in the `\\?\C:\` long form (card 0308).
- A held Codex key that a 3.8.1 sync left out of `written` (the compaction limit) is still said in one line when it is put back over a hand edit (card 0309).
- `claude-bp codex remove` drops the `[projects]`, `[hooks]` and `[hooks.state]` tables the install created once they are left empty; a table the founder had stays, even empty (card 0310). An install made before 3.8.5 names no table as created, so its remove leaves them as before.
- A credential a PowerShell line sets in a variable and then writes by the variable's name (`$line='KEY=...'` then `Set-Content -Value $line`) is refused (card 0311, live on Codex 13.12); a variable no write names stays unscanned.
- A Codex key the plugin wrote back over a hand edit is said at the next session start, once, in the session's context; it was kept only for `claude-bp status` (card 0312).
- A per-model held global setting under a model id with dots (`modelSettings.us.anthropic.<model>.autoCompactWindow`) is one path segment and is written back (card 0313).
- Kept, not changed: the "trunk is red too" hint stays silent while the session's diff differs from the trunk (card 0301): a third fix on it would be a classifier of what a test imports.
- Nothing to repair: each fix reads the state earlier versions left.

## v3.8.4

- **After this update, run `claude-bp codex install` once on each machine with Codex.** The 3.8.1 updater runs the old code, which cannot write the user hooks; a Claude Code session start on that machine does it too, once per version. A Codex chat open from before needs one restart, the last one ever: it holds the old plugin hooks.
- Codex gates are user hooks (decision 0208): an update made every open Codex chat refuse every tool call until Codex restarted, as Codex trusts a plugin's hooks by a hash of the whole plugin directory. Every sync now writes each handler of `plugin/hooks/codex.json` into `<CODEX_HOME>/hooks.json`, after the founder's own entries, its command calling one launcher (`plugins/data/bestpractice-claude-bestpractice/codex-gate` and `.cmd`) that runs `bin/<gate>` of the version Codex loads, and trusts exactly those entries; Codex trusts them by declaration, which an update does not change. The Codex manifest registers no hook (`"hooks": {}`). A hooks.json that is not JSON is left as it is and the sync says so. `claude-bp codex remove` takes our entries and their trust out. With the plugin removed in Codex, or an old copy registering its own hooks, the launcher exits 0 and runs nothing.
- `claude-bp doctor --host=codex` checks the user hooks on the machine: present, trusted, and the version the launcher reaches.
- Codex's held keys are the plugin's own: a value set by hand since is written back at the next sync, each put-back said once in one line (it was kept). `model_auto_compact_token_limit` is held at Claude Code's `autoCompactWindow` (400,000); `claude-bp codex remove` puts back what was there. Each Codex role carries its definition's compaction limit (implementer, planner 400,000; independent-reviewer, web-researcher 300,000).
- LSP is off (card 0306): the implementer, planner and independent-reviewer no longer list it or are told to call it; they find definitions and callers with `rg` by name, several searches in one script, and claim "no other callers" only from a search of the whole repository. The style and `founder-defaults` say the same; the Codex start drops its "No LSP" line. Codex roles regenerated.
- Nothing to repair in Tier B: the first sync of 3.8.4 (`codexinstall.due`, once per version) moves a machine from the plugin hooks to the user hooks.
## v3.8.3

- The Stop gate keeps the main session's prompt cache warm while its agents work (decision 0207). A Stop it lets end with exit 0 (under lite too) while an agent of the chat still runs, over a context of 150k or more, waits in 60-second steps and at 55 minutes wakes the session with one line: "Prompt-cache keep-alive: N agents still running. Do nothing — no tool calls; one short line in <language>, end the turn." It ends at once, silently, when the founder or the session is heard (an older wait of the chat with it), when the chat's Claude Code is gone, under Codex, in a `claude -p`, where the plugin stands down, and after 4 wakes in a row. Real City, 13.12: four waits of over an hour re-wrote ~400k of cache each, $26, 30% of the main session's spend; a wake costs ~$0.1-0.34. `plugin/bin/evidence-gate-after-the-turn`, `keepalive`, `quick`; no new hook entry.
- The plugin's held global settings win on every session start (decision 0117 amended; the founder: «наш плагин должен иметь самую высокую политику»). A value set since the plugin wrote it (`/effort`, a hand edit) is written back and said once with the value it replaced, instead of kept. A per-model `modelSettings.<model>` `autoCompactWindow` / `maxEffortLevel` in a held file goes to the top-level value: in Real City a Fable 600000 beat 400000 for a whole chat. A project's settings are only reported, never written; `model` is not held; rollback restores and stops as before. `globalsettings`; no repair: the held record keeps its format and the next start writes back.
- Not measured: whether the entry's "claude-bestpractice: verifying" status stays on screen during the wait.
- Nothing to repair: the wake count is a new Tier B file per chat (`keepalive/<chat>`).

## v3.8.1

- The line a first write to a risky path was told when nothing was frozen ("bestpractice:planner before the code", #428) is gone: in the Real City chat it fired 7 times, 7 false (`route`, `session` in game paths), and went to implementers, which cannot start a planner (decision 0172 amended). The planner-first rule stays advisory in the style and `founder-defaults`; `mergecheck._RISKY_WORDS` and the full profile's merge gate are unchanged. Repair `0087-drop-the-risky-path-notes` removes Tier B `risky-writes/`, where the line kept which trees it had told.
- The vibecode line at session start says "decide yourself; ask the founder only for what is genuinely theirs" instead of "do it yourself", which contradicted the Orchestrator style (agents write the code).
- Style step 5 and `founder-defaults`: "Two rounds at most; a plan review only when the founder asks", so the cap reads as one on every review, not on plan reviews alone (style 721/730 tokens, unchanged).
- Decision 0153 records the 13.12 re-measurement of the implementer's ceiling: 400,000 kept (mid-task compaction 18.5% of 416 implementer transcripts at 400k; 300k, 240k and 200k are over 25%). No value changed.

## v3.8.0

- Codex support: one plugin for Claude Code and OpenAI Codex 0.177+, on Windows and Linux/WSL, from one `plugin/` tree (decision 0206, spec on card 0270, cards 0271-0287). Codex reads its own manifest (`plugin/.codex-plugin/plugin.json`), hooks file (`plugin/hooks/codex.json`, every command ending `--host=codex`, notes in `.claude/rules/codex-json.md`), agent TOMLs (`plugin/codex/agents`, `make codex-agents`) and marketplace (`.agents/plugins/marketplace.json`). `hookio` reads the flag and writes each decision in the host's wire; no flag is Claude Code, which reads the same files as before and behaves byte for byte as before.
- Install and update without a click (`codexinstall`, `codextrust`): `install.sh` / `install.ps1` and every session start of either host, once per version, run `codex plugin marketplace add/upgrade` + `plugin add`, trust the hooks and the project through `codex app-server`, copy the agent roles to `~/.codex/agents` (only files with the managed marker) and hold `approval_policy` on-request, `approvals_reviewer` auto_review, `sandbox_mode` workspace-write. `claude-bp codex install|remove|status`; `claude-bp doctor --host=codex`.
- Binding on Codex: the credential scan on `apply_patch` (each file of a patch judged as a Write) and on shell lines, PowerShell 5.1 included (`pwsh`: its write targets, and its git lines read in POSIX words by the other-tree, removal, staging and stash rules); plugin state, protected and risky paths, call ceiling, leases, card before code; conflict markers, destructive migrations, production deploys; writes and git in other trees; the off switch; push to trunk and the implementer's push; the merge gate and `+merge`/`+release`/`+migration` only from the founder's typed prompt (read from the rollout's `UserMessage` items); the Stop gate's suite evidence, files beyond the card, put-away tree and escalation ceiling, held in the turn as `{"decision": "block"}`; the reviewer read-only and the implementer in its own tree by `agent_id`; the reviewer's verdict at SubagentStop; pull request numbers, closes and merges at PostToolUse; agent models and effort from the TOMLs; global keys in `config.toml`; self-update re-trusted in one run. PermissionRequest approves what `vouch` vouches for, plus a push of a non-trunk branch; everything else goes to `auto_review`, never to the founder.
- Advisory or absent on Codex: the Orchestrator style arrives as session-start text (no output styles); the main session is told to use a worktree, not moved into one; LEARNED/RULED OUT asked as a block reason; waiting for own agents; board, inbox and agent briefs as context; lint once per patch (no PostToolBatch); checkpoint written, restored at the `compact` start, no summary instructions; rate limits read off the rollout's last `token_count` at each start and message. No board line under the prompt or statusline, no AskUserQuestion, no reply-language restate, no handover (a running thread keeps its version), no asyncRewake (the founder waits for the Stop run).
- Liveness under Codex: a chat is live while no SessionEnd came since its last hook and its codex process runs or its rollout was written within the dead ceiling; the new `session-end` gate writes `ended_at` only. A CLI run from a Codex shell line learns its chat from `CLAUDE_BP_SESSION_ID`, set by pre-tool's rewrite of that line. The Stop gate hears a message the founder types into a Codex chat while it holds the turn.
- Not checked on a real Codex in this release: the rewritten line that sets `CLAUDE_BP_SESSION_ID`, and `install.ps1`; a WSL session does not install into the Windows Codex app. `claude-bp doctor --host=codex` on the founder's machine is the check.
- Nothing to repair: nothing a Claude Code install has changes shape; Codex's state is new Tier B files only.

## v3.7.0

- The Orchestrator style sends many files, a log, a transcript or an archive to an agent again, only its conclusion back (decision 0205). 836b00d deleted the sentence on a count of the name `Explore` (12 of 136 spawns), while 114 of the 124 general-purpose agents were only reading. In the one chat that ran both ways: 206 reading tokens a main-session call with the sentence (483 calls, one result over 5,000), 1,542 without (85 calls, six over 5,000, all from one incident; 412 a call before it). One incident proves no cause. Style step 3 names what the main session writes itself: what no commit carries (scratchpad, cards), ML experiments whose next edit waits on the last run, and a merge's conflicts; its ~450k figure is gone, the window being owned at 400k since 3.4.0. Style cap 700 -> 730 tokens (real count 721).
- `tools/reading.py --since DATE` (not shipped): main-session reading tokens a call, results over 10,000 tokens per 100 calls, and with `--repo` the committed lines by main session and agents. Counts only.
- The new-version notice is checked again when it is delivered and is not sent after the founder already reloaded the plugins.
- The `llm-first-code` skill, shipped to every project, no longer names or promises checks only this repository has (rules 5 and 7, the staleness section); the `founder-defaults` skill's "Who writes what" names the same exceptions as step 3 of the style.
- This repository's rules: `hooks-json.md` counts eleven entries and drops the edit tools from PostToolUse, whose matcher no longer names them; `product.md` loses "Current priority" (provenance-linked staleness): findings and attempts are checked by blob SHA, glossary anchors and rules' `paths:` globs only that they resolve.
- Nothing to repair: the style is read from the installed copy at each session start, and no state changed shape.

## v3.6.0

- Lite is the default profile (card 0266, decision 0204 amends 0197's default clause; the founder 12.12.2026). A clone runs full only where Tier B `profile.json` holds `{"profile": "full"}` (`claude-bp profile full`); no file, an unreadable one or any other name is lite. Measured 12.12: of 12 clones on this machine 10 had no `profile.json` and ran full by default; they now run lite unless pinned. fuddy and this repository are to be pinned full by the founder (`profile full`). No repair: the profile is read at every hook call, so a clone without the file reads lite at its next call and there is nothing to move. Test fixtures are pinned full in `tests/helpers._built_repo`.
- `claude-bp-reindex` keeps `profile.json` (review of 3.6.0): it was not in `store.CARRIED`, so a reindex on a clone pinned full deleted the pin and the clone read lite, its Stop gate, merge gate and protect_trunk off with no `profile` line said.
- Under lite the plugin's pre-push hook runs nothing (review of 3.6.0): setup only stopped installing it, so a clone that ran full kept its hook and ran the suite on every push. Its calls into the plugin, `claude-bp-ci green-covers-tree` and `run --push`, now answer 0 at once under lite; no hook file is deleted.

## v3.5.0

- Planner and implementer `autoCompactWindow` 300,000 -> 400,000; reviewer and web-researcher stay 300,000 (decision 0153 amended). 1,760 agent transcripts at 300k: 42% of planners and 16.5% of implementers compacted mid-task at 267-271k, est. 23% / 10% at 400k, seconds per turn flat to 700k. 400,000 is the ceiling: a subagent's value "still never raises" the session's window (Claude Code 2.1.312), the owned 400,000, so 500,000 would be ignored. Planner, implementer and reviewer now find the place with `grep -n`/`LSP` and read a slice of at most ~150 lines, never a whole file (whole-file reads: 21% / 14% / 10% of their result text).
- The output digest is gone (decision 0203, supersedes 0048 and 0196): over 157k Bash calls it never reached its target (0 of 132 direct test/build runs hit 6k) and its 8 firings, all past Claude Code's own ~30k spill, traded a ~2.2k preview for a ~2.15k excerpt. No Bash hook, `digest.py`/`outputs.py` deleted, `compress_output` a retired key read past in silence; repair `0086-drop-the-kept-outputs` removes `.claude/claude-bestpractice/out/` from every tree.
- Reviewer policy stated for both profiles in the Orchestrator style: after the merge, one background round on the merged diff once a finished change alters behaviour, again only after a blocking finding, plan review only when asked and two rounds at most (decision 0197 amended: full's hackathon 113 rounds, 274M input tokens; lite's ror2_mods 5 rounds, 3.1%, 4 real bugs). The founder-defaults skill and decisions 0118/0178 drop the reviewer's automatic pass on the planner's tests and its second security pass (the lens folds into the one round). In both profiles (implementer.md, the founder-defaults skill's solo mode, decision 0172) a feature in a project with no test runner (only a build, or nothing) gets no failing test first, the build or a smoke run being its check; a fixed bug keeps one regression test where a runner exists (decision 0202 amended).
- Windows: the state gate refuses a Tier A file named on a shell line again (card 0259). Its Tier A targets were built with "/" while every word it read went through `ntpath` to backslashes, so 7 of the 14 Tier A spellings of tests/test_state_named_on_a_line.py's TAKEN (git checkout/restore, `git -C .claude` checkout/clean, `perl -pi`, `find -delete`) passed on real Windows; now targets are resolved as Tier B's are, compared with `os.sep`, and a Git Bash `/c/...` word is read as drive C:. Measured on Windows (Python 3.12, cmd.exe): 7 of 17 TAKEN allowed before, 0 after.
- Card 0247: 15 repairs past their 30 days retired (decision 0168 amended, case (c)). On 2026-12-12 every clone with a `migrations.json` had them on record, or ran them and they found nothing: ecup ran its 12 for real, and mtc_media_direct ran its 11 on a byte-for-byte copy, since its real start stages the deletion of its 11 committed cards. 0001, 0002, 0003, 0011, 0012, 0025, 0026, 0031, 0032, 0033, 0034, 0038, 0040 and 0041 are gone. 0037 (`founder.begin`) now runs in `migrate.settle`, so a fresh clone still begins the log of the founder's words at its first start. Dead helpers went too: `plan.name_the_pauser`, `plan.follow_across_trees`, `witness.configured_apart` and `limits.requote`. `migrate.py` is 3,433 -> 2,872 lines.

## v3.4.0

- Owned `autoCompactWindow` 600,000 -> 400,000 (Claude Code's 1M-model default since 2.1.334; decision 0117 amended). 11.12 data, two independent reviews (78k turns, 144 compactions + external benchmarks): quality flat to ~700k Opus / ~900k Fable, ~16% cheaper per turn compacting near 367k than 567k, Opus multi-hop drops past 256k. Installs whose file still holds the plugin's 600k move on the next start (`_due` vs the record's `written`); a value the founder set since is kept and said. Per-model `modelSettings` untouched.
- This repository's `.claude/settings.json` drops `autoCompactWindow: 600000`: a project key outranks the user file.
- web-researcher `autoCompactWindow` 200,000 -> 300,000 (19 compactions at 151–201k, 11 after research ended; citations 27 vs 41, n.s.; decision 0153). Other roles stay at 300,000.
- Test fixtures: the template repository turns off git auto-maintenance and auto-gc, so no detached `git maintenance run` writes into it while tests copy it (card 0253, release run 48874398992).
- A general-purpose agent that names no model runs on Sonnet under lite too, as under full (`config.ON_SONNET`; the founder 12.12.2026, decision 0197 amended); read live at each spawn, so no repair.

## v3.3.1

- The Stop gate no longer demands a pull request from a tree on a detached HEAD (card 0244).
- config keys written once: to_dict and _EXPECTED derived from Config; each key commented (card 0248).
- pre-push refuses a pushed commit that is not HEAD without a green on record for its tree (card 0245); tests/helpers.add_origin seeds its remote with --no-verify.

## v3.3.0

- Ten repairs past 30 days (0005, 0013–0015, 0017, 0019–0023) retired: setup brings an old clone to their end state, and a session start does once on a clone that missed it; decision 0168 amended.
- pre-tool and evidence-gate: each main is a short loop over RULES (39 and 21 named rules, mains 14 and 25 lines, were 1,022 and 399); 14 days of recorded calls (96,377 calls, 2,982 Stops) get the same answers as 3.2.0 (card 0242).
- make docs ratchets history markers in plugin prose (precision 96/100 on a sample); make slop caps plugin functions at the measured p99 (53 lines) — functions over it average 4.97 fix commits vs 0.63.

## v3.2.0

- Agent texts measured as ignored are gone: the reviewer's read-entities.yaml step, the orchestrator's searches-are-Explore's sentence, and the short-reply line in every agent's brief.
- Docs and docstrings: dropped the removed loop detector, features with no code, and hard-coded counts; corrected Tier A/ledger, reindex, MIN_PYTHON claims; new check_docstrings --ids ratchet on cited ids.
- Docstring size caps set from the 11.12 measurement: a function 14 lines (keeps 97% of needed lines; 10 kept 90%), a module 30; `tools/docstring_size_allowlist.txt` regenerated to the items over them (106 -> 25).
- Dead weight out: ten uncalled or test-only functions, MAX_PER_TURN_CHARS, loop-detector leftovers, and 16 retired decision records (0001 stays live).

## v3.1.0

- **Agents write fewer, sharper tests** (decision 0202): planner.md and implementer.md define a test as a promise a behaviour must not break (name the caller's behaviour and the plausible bug, assert what a caller observes, extend existing tests first, cheapest layer, one regression test per fixed bug). The implementer extends an existing test file before starting a new one; the planner's acceptance tests stay in a new file, as the freeze runs and holds files whole (card 0079 parked). independent-reviewer.md: a test another kept test subsumes, shown by per-test coverage or a mutation run, may be deleted or merged without counting as weakened. Nothing stored, no repair.
- **The founder is answered in the language Claude Code's `language` setting names**: the Orchestrator style says so every turn (think and brief agents in English, reply in that language). `quick.reply_to_restate` reads the effective `language` (project local > project > user settings) and counts prose letters outside code fences, backtick spans and paths; a reply over 200 Latin letters with under 30% of the language's script makes `evidence-gate-after-the-turn` send it back once (mark in Tier B `restated/<chat>`, cleared by the next Stop). Lite too, before the library loads. Nothing stored beyond that mark, no repair.
- **An agent's tree waits on its own chat's settle**: a hook inside a subagent carries its chat's `transcript_path` (probed on 2.1.345). `sessions.adopt` keeps the `subagents.transcript_tag` in the record, and `sessions.settled_since` (the sweep's `_holders`) reads `subagents.settled_under` by that tag, so a `claude -p` child's settle no longer frees a tree whose agent is at work (the "known and left" of 3.0.0). A record adopted before falls back to the shared `SETTLED_AT`. No repair.
- **Plugin prose trimmed, docstring size capped**: docstrings and comments of the 15 heaviest plugin/lib and plugin/bin modules rewritten to invariants, reasons and contracts, no code changed (AST and tokens compared equal); plugin prose 1,263,676 -> 1,120,922 bytes (-143 KB). `tools/check_docstrings.py --size` (in `make docs`): a function docstring at most 10 lines, a module's 20; `tools/docstring_size_allowlist.txt` holds the items over the cap at their size and may only shrink (an unlisted oversize, a listed one grown, or an entry back under the cap fails).
- **The suite forks its gates and copies its fixture repository** (card 0160): `RepoCase.run_hook` forks the gate from the test process (`tests/forked_hook.py`: modules re-imported, script run as `__main__`, only the open descriptors closed), so pid, parent, cwd, env and exit status are a spawned gate's; spawned still without fork (Windows), with `CLAUDE_BP_TEST_SPAWN_HOOKS=1`, an env changing `PYTHON*`/`LC_*`/`LANG`, and classes with `hooks_spawned = True`. `make_repo` copies one template repository per shape and process. `make test` prints the run's CPU-s, on a failure too: 2,837 -> 2,524 CPU-s; card 0160's 1,200 not reached.

## v3.0.0

Major: a gate refuses what it used to allow (RELEASING.md).

- **A founder's `+merge`, `+release` and `+migration` are spent only by the chat they were said to** (card 0241, decision 0201): fuddy, 07.12: `gh pr merge 1361 --admin` and #1362 went through in a chat never told `+merge`, on chat ed1c79d9's bare `+merge` said 10.5 h earlier and kept for the clone (`approve:merge: "yes"`); `+release`/`+migration` had the same shape. Each is now one token per chat (`founder.chat_of`: the harness id, kept by `--resume`; `id:<identity>` without one) under a new key, `approve:merge:chats` / `approve:release:chats` / `approve:migration:chats` (a 2.32.x session in the same clone reads any value under the old key as the clone-wide word and its `clear_switch` spends everyone's), read by `config.holds_word` and spent by `config.spend_word` for that chat alone. The one merge covers only a pull request that chat opened or no session here opened; `pullrequest.acceptance`, `bind`, `spend` and `merge_waiting_on_the_run` take the chat's `session_id`, and one asked for none never answers `ONCE` (the Stop's "Merge it now" included). `founder.awaited` and the migration item of a merge's list (`mergecheck._losing_data`) read the asking chat's word; `pullrequest.blockers` judges with that chat, so the Stop's list and `merge_waiting_on_the_run` agree with the merge gate, and with no chat the drop stays listed. A token naming no chat (`config.ANY_CHAT`) covers nothing, including one an older version in the same clone writes after the upgrade. Each merge the word allowed is logged once it ran in `founder-words.jsonl` (`spent`, `cover`, `harness`, `number`, `at`; never `kinds`/`id`, so never read as a word said). Do not undo: no expiry (0010, 0023), parser unchanged (0047), the pool of named pull requests stays clone-wide (0023). Repair `0085-keep-each-word-by-its-chat` (Tier B): drops the "yes" tokens of the three old keys, and takes pull requests recorded MERGED off `approve:merge:pool` (CLOSED stay, #279).
- **A chat's own earlier conversation in the same CLI is not another live session on the board, the roster or the glance**: on Windows after `/resume` the new CLI wrote its startup record under a new harness id and its resume record under the old one, one OWNER pid and one start time, and the board listed the chat as its own sibling. `board._not_this_session`, `sessions.identities(..., its_past=True)`, is now the one listing behind `render`, `roster` and `glance`; the last two drop their harness-id filter and name the asking session by its record in the cwd's tree (every record of the harness id where it wrote none there). A `claude -p` the chat started (its own CLI pid) is now listed by the roster and the glance too, as the board already listed it; an unresolved pid is judged by the tree registry, as the board judged it. Identity itself and decision 0028 are unchanged: the earlier conversation's cards are still not this one's. Nothing stored, no repair.
- **A chat's agents at work are counted off final notifications and each Stop's own list**: only a `<task-notification>` whose harness-written `<status>` is final (completed/failed/killed/stopped) and reports no interim result ends an agent; an unreadable status keeps it at work, and `came_back` skips interim results. Each Stop keeps `background_tasks`' running ids in Tier B (`agents-at-stop/`), lite included; an agent sent before that Stop and not listed by it reads as ended (no timeout). `chat_at_work`/`chat_agents` and the merge's card settle read it; the checkpoint names agents at work and ended, computed. Each Stop file is keyed by (session id, transcript) and read only by that transcript, and the Stop's settle is kept beside it (`_bump_blocks` → `subagents.note_settled`), so a `claude -p` child sharing the chat's session id releases none of the chat's agents (#318); files untouched for 14 days go. Nothing to repair: the first Stop after the upgrade writes the list.
- **An empty LSP answer is checked with Grep, and the reviewer has LSP**: implementer.md and planner.md say an empty LSP answer proves nothing (ask once more at the definition, then Grep decides; never "unused" from one); independent-reviewer.md gets LSP read-only with the same rule; the Orchestrator style says the same and that agents on one exclusive resource start one at a time (~596 tokens a request). docs/ECONOMICS.md corrected on subagent cache reads; hook payloads recaptured on 2.1.345. Nothing stored, no repair.
- **REPL is listed first in the tools of implementer, planner and independent-reviewer**: on Windows (2.1.345) an explicit `tools:` list gave an agent no Code Mode (Glob/Grep/Read/Bash, one file a turn); with REPL listed it gets REPL and LSP, and without Code Mode the name is ignored. A/B on a fuddy clone, Code Mode vs not: -42% tokens, -35% turns, -19% cost, same correctness. The reviewer stays read-only; `test_agent_definitions` pins REPL on every code-writing role.
- **Test runs are sized by the CPUs the load leaves free**: `tools/run_tests.py` takes the affinity CPUs less the 1-minute load average, never below half of them and two, memory still bounding; `pytest.ini` runs `-n auto`, sized in `tests/conftest.py` by the same function and capped at 8 so parallel sessions do not oversubscribe each other. `CLAUDE_BP_TEST_JOBS` or `-j` wins.

- **The README translations are gone**: docs/README.ru.md and docs/README.zh.md deleted (founder, 11.12), with the language switcher in README.md and the tests that pinned three READMEs; the rest now hold README.md alone. The count badges (tests, doctor, always-on context) in README.md and the test count and shard timings in RELEASING.md went too: nothing regenerated them. The version badge stays (`tools/check_shipped.py` requires it).
- **`make docs` checks that a backticked name resolves**: `tools/check_docstrings.py --refs`: a snake_case name or `Name.attr` in backticks in a plugin docstring or docs/*.md must be an AST name, an identifier-shaped string constant or a file of plugin/, tools/ or tests/; names outside the repository go in `EXTERNAL_NAMES`; decision records are not read. Six dead references corrected.
- **Always-on budget caps from the 11.12 measurement** (chars / 3.55 over December main sessions): descriptions 400, the Orchestrator style 700 (`make budget`, `tools/check_budget.py`), a busy SessionStart 1,700 (`tests/test_a_busy_start_fits_the_measured_budget.py`, reusing the board's byte cap and `MAX_RESTORED`). product.md states the three.
- **The Stop gate's own pause and agents checks read the chat's settle by its transcript**: `_ends_on_a_pause` and `_keep_the_pauses_agents` call `subagents.settled_at(ctx, id, transcript)`, so a `claude -p` child's settle no longer moves them. Known and left: `sessions.settled_since` (the sweep's `_holders`) still reads the shared record's `SETTLED_AT`, as no record carries a transcript to key it by; at worst a child's settle delays a tree's cleanup.

## v2.32.4

From an audit of the ror2_mods chat run under lite on Windows, 06-08.12 (Claude Code 2.1.337).

- **Under lite an agent's tree starts on the session's uncommitted work, and `claude-bp take <branch>` brings back only the agent's commits** (decision 0200): lite sessions never commit, and the WorktreeCreate hook cut every agent tree from HEAD, so in ror2_mods the implementers lacked the session's work (~418 files copied by hand, ~700 hand-merge calls, `git merge` refused over the session's own uncommitted files). Under lite the hook now cuts the tree from `worktree.snapshot`: one commit on HEAD of the asking tree as it is on disk (tracked changes, staged or not, and the untracked files the ignore rules let through), built in a copy of its index, so its index, files and HEAD stay untouched, trailer `Carried-by: claude-bestpractice`. Nested repositories, untracked files named like a secret, and anything past 5,000 untracked files or 256 MB are left out, the tree then cut as before. `claude-bp take <branch>` merges the agent's commits over the files as they are now from that commit and applies the difference uncommitted, HEAD and index kept; a file both sides changed keeps git's markers and exits 1. The agent's brief names the command. A carried tip counts as its parent when a tree or branch is asked whether it is in the trunk, so an agent that committed nothing is put away. Full is unchanged. Nothing stored, no repair.
- **The Orchestrator style says a brief names files relative to the repository root** (decision 0198 revised): in ror2_mods (07-08.12) Claude Code refused the 9 implementers 35 commands and edits as aimed at the shared checkout; 20 named its path, and in every one it came from the brief: 9 of 9 briefs gave `C:\claude-projects\ror2_mods` as "Repository". The style now says the planner and the implementer work in a tree of their own, so a brief names files relative to the root, never this checkout's absolute path. A/B on Sonnet, the ror2 scenario: briefs naming the absolute root 5/5 before, 0/5 after. The style costs ~610 tokens a request (was ~560). Nothing stored, no repair: an installed copy takes it at its next session start.
- **Under lite pr-opened, the Stop and the session start cost only their start, and no board or restore names a card** (decision 0197 revised): in ror2_mods `pr-opened` ran at 2,290 batches, 0.3 s each, with no pull request, and a resume took 10.2 s. `pr-opened` now leaves before the library at a PostToolBatch with no edit (either profile), and the lite Stop leaves before it when no agent tree of the chat is on disk (`quick.py`, json and os alone). A lite start runs no card work (reclaim, sweeps, ledger untrack, evidence sweep) and its board and restore name no card, those left from full included; a resume or compaction takes no new baseline in either profile. Measured on Windows (python.exe direct, small repository): pr-opened at a no-edit batch 150-177 -> 66 ms, lite Stop 550 -> 70 ms, lite resume 1.6 -> 1.15 s (29 -> 18 processes); full Stop and start unchanged. Nothing stored, no repair.

## v2.32.3

- **A chat is live in a repository only while its project or an unfinished agent's tree is there** (card 0231, decision 0199, #1364): a claude-bestpractice chat whose shell visited fuddy once (06.12) stayed live there while its CLI ran and got fuddy's merge notice on 07.12. `sessions.is_live` now takes a record out when the chat's project (the `cwd` of Claude Code's registry entry: the record's own CLI's, else a running CLI's for the chat, else the newest) is in another repository by git common dir, and no agent of the chat without `"finished": true` has its `worktreePath` in this one. A worktree outside the clone is the clone's. No registry entry naming a project in a repository: judged as before. No transcript is read. Such a record is reaped like a dead one, and `sessions.adopt` gives the chat acting there again its baseline, instruction and cards from the reap log; its calls there are gated as before. No stored field changed; the next session start's reap is the repair, under lite and full alike.

## v2.32.2

- **Lite keeps no cards** (card 0236, decision 0197): the founder, 07.12: «lite режим без карточек». Under lite `claude-bp-plan add` makes no card and says in one line that the task goes in the agent's brief; `claude-bp freeze <card> …` freezes nothing and says in one line that its reader, the merge gate, is off (both exit 0); the risky-path line names `bestpractice:planner` without card or freeze words; `plugin/agents/planner.md` puts the spec in its report when there is no card. Cards and freezes made under full stay, and the other plan commands work on them, for a switch back. Full is byte-identical. Nothing stored, no repair.
- **The implementer takes its brief as the spec when no card is named** (card 0233): `plugin/agents/implementer.md` reads a card first when the brief names one; with none, the brief is the spec, as the Orchestrator style (decision 0198) briefs it unless the planner ran. Model and effort stay opus/high. Nothing stored, no repair.

## v2.32.1

- **The main session of every project runs the Orchestrator output style** (card 0232, decision 0198, revises 0189's rejected delegate line for this mechanism): `plugin/output-styles/orchestrator.md` (`force-for-plugin: true`, `keep-coding-instructions: true`), found by Claude Code with no manifest entry, puts in the system prompt of every request, in lite and full alike, that the main session leads and integrates while a card, the planner, the implementer, the independent reviewer, `Explore` and the web-researcher do the work. A/B on 07.12 (dovodchik card 0011): without it the main session wrote all the code itself; with it 3 of 3 sessions handed the code to agents. Costs 4-6x the tokens of a solo run and ~560 tokens a request outside the 400-token cap; under headless `-p` a background agent is killed ~10 min after the main turn ends. Subagents do not get it. Whatever goes into a commit is the implementer's, even one line; cards are the plugin's, and the main session makes one only for the planner, in both profiles. Nothing stored, no repair: an installed copy takes the style at its next session start.
- **A redirect or a pipe after `claude-bp profile` is not a profile name** (card 0229, decision 0197): a fuddy session's `(claude-bp profile 2>&1 || ls …/bin | head); cat .git/claude-bestpractice/profile.json` was refused on 06.12 (~23:58 мск) with "the founder has not asked for profile 2": the shell reader hands `2>&1` on as `2`, `>&`, `1`, and pre-tool took the first word after `profile` for a name. Only `lite` and `full` now name a profile, read from the words the program receives (redirections and their targets gone), and in the by-words reading of a line the shell reader cannot parse, only as a whole word. A look at the profile however redirected or piped passes; `claude-bp profile lite` in every shape, redirected or piped too, still needs the founder's line. Nothing stored, no repair.
- **Under lite a write claims no card on its own** (card 0230, decision 0197): in ror2_mods (lite, Windows, 2.32.0, 06-07.12) the main session wrote 110 files and its compaction checkpoint said it held no card; the founder decided on 07.12 that under lite cards are made and claimed by the session or the planner (`claude-bp-plan add`/`claim`, the planner's spec on the card), never by a write. pre-tool's claim path (decision 0145) no longer runs under lite, and nothing under lite asks for a card: the Stop judges nothing and the start nudges toward none. `claude-bp-plan add`/`claim`/`show`/`update` and `claude-bp freeze` work as before, and the planner-first line on a risky path is still said. Full is unchanged. The 0221 test that asserted a lite write is put on a card now asserts the opposite, by the founder's decision. Nothing stored, no repair: a card a lite write claimed before stays as it is.

## v2.32.0

- **On Windows a closed session leaves OTHER LIVE SESSIONS at once** (card 0225, decision 0192): every Windows record was stamped with the hook's bash.exe, whose death proves nothing, so a closed chat stood on the board until the 36 h ceiling (the founder's Windows clone showed "OTHER LIVE SESSIONS (10)" on 28.11, ror2_mods "(2)" on 30.11). A hook there now records the CLI `CLAUDE_PID` names when Claude Code's registry lists it under this conversation (`CLAUDE_CODE_SESSION_ID`), with the start Windows gives it (GetProcessTimes' creation FILETIME, as Claude Code writes `procStart`) and on this machine (`pidDomain` `win32:<host lower-cased>`); anything unconfirmed stays as before, and where Windows will not answer nothing is declared dead. Linux, WSL and macOS unchanged. No repair: a running session's record takes its CLI at its next hook; ones gone before the upgrade age out at the ceiling.
- **A merged tree whose seeded .env nobody changed goes, also after the main .env was edited** (card 0224, decision 0193): in dovodchik an edit to the main checkout's `.env` (05.12 16:40 мск) left six seeded, untouched agent trees holding '.env' as a file only they had, three of them merged, kept for good by the put-away and the sweep. The plugin now writes into the tree's own Tier B record the sha256 of the `.env` it seeded, of the text read back (so a Windows CRLF write matches), and at removal a `.env` with that hash is the plugin's own; today's comparison with the main `.env` stays beside it. A `.env` changed after the seeding still keeps its tree. Nothing to repair: a tree seeded before 2.32.0 has no hash and no hard signal can give it one, so it is judged as before.
- **A background session that never got a prompt leaves the list whatever Claude Code calls its wait** (card 0224, decision 0193, #532): 2.31.0 took one only while `needs` read exactly 2.1.337's "send a prompt to start". It is now known by its structure: working, nothing ended, no output, no tokens, no transcript read, and, after the two-hour grace, no transcript of its session under `<config dir>/projects/` (a stat, never opened). A session with a transcript or spent tokens stays whatever its text says. Nothing to repair: the next start takes them.
- **An agent's brief carries no project rules and no `git -C` advice; under lite the built-in Plan is not given the founder's words** (card 0223, decision 0194): every agent but the built-in Explore and Plan inherits the project rules from Claude Code and the session that starts those two has them, so the non-goals and entities are no longer handed at an agent's start (`claude-bp-knowledge brief` still prints them). The plain-git line names no `git -C`: Claude Code refused 164 of them from isolated agents aimed at the shared checkout. Under the lite profile (Tier B `profile.json`) the built-in Plan, like Explore always, starts without the founder's words; every other agent's brief is what full gives. Nothing stored, nothing to repair.
- **The empty-Poll guard waits while a script of this turn still runs** (card 0226, decision 0195, revises 0171): in 82 of the 94 refusals of 02-06.12 a script of the session was still running, and the Poll after the refusal delivered events 54 times. The hooks module now keeps the scripts `REPL` dispatched in this turn (`asyncDispatched`/`evalId`) and forgets each at its `repl-eval` end (`settled` or `lost`), read from Poll's answer (nonce-checked) and from the queue message Claude Code appends at every script end; a Poll after an empty one is refused only when none is left. The refusal says only what was checked. A new turn forgets the scripts. Nothing on disk, no repair.
- **A Bash output a REPL script made is never digested** (card 0227, decision 0196, revises 0116 for the digest only): a digest broke a script's JSON parse in you_kassa on 04.12 and cut a probe's records on 06.12. A call whose `tool_use_id` starts with `repl_` (8,857 of 8,857 script calls in 02-06.12) comes back to the script whole, saved-file path kept; direct calls are digested as before. Nothing on disk, no repair.
- **One profile a clone, lite or full, switched by `claude-bp profile`** (card 0220, decision 0197): Tier B `profile.json`, read at every hook call, so every tree follows a switch at its next call; no file, bad JSON or another name is full, so fuddy and every clone today are unchanged. The switch writes that file and nothing else (config.json, cards, trees and pull requests stay), names the open pull requests lite leaves without the merge gate, and survives the Tier B reset of decision 0168. Under Claude Code with the plugin on it needs the founder's line `profile lite` / `profile full`, spent by the switch; from a terminal, or where the plugin is off for the project, none. A session cannot go round that: "under Claude Code" is the test `claude-bp-ci off` makes (decision 0184, now one function both use: `CLAUDECODE` or `CLAUDE_PID` set, or a Claude Code CLI listed above the command), so a line that strips `CLAUDECODE`, builds the name at run time (`x=claude-bp; $x profile lite`), runs a script file or `python3 -c` is refused by the command itself; pre-tool refuses the spellings its shell reader knows before they run, and `profile.json` is guarded Tier B state, so no Write, `echo >`, `tee` or `rm` reaches it. Still open, as for `claude-bp-ci off`: `env -u CLAUDECODE -u CLAUDE_PID setsid -f …`. No repair: a new file no older version wrote.
- **Lite keeps full's orchestration and drops what costs time** (card 0221, decision 0197): cards claimed on a write, the board's cards and sessions, the planner and frozen tests, the implementer's furnished agent tree, the planner-first line, the secret scan and the plugin's state stay. Gone under lite, whatever config.json pins: the Stop's judging (no run, no closure or pull-request demand, no unfinished-work refusal, no notes ask; spent agents' trees still go), the merge gate, `protect_trunk`, the main session's worktree, conflict markers, "already tried", the held-file wording, the safety net, the auto-mode facts, the gate's own approvals, the output digest and the `claude-bp init` request; lite installs no pre-push hook (one already installed stays); a general-purpose agent runs on the founder's model (`on_sonnet` from `claude-bp-mod settings`, which the hooks module now reads; Explore stays on Sonnet). Repair: a lite start takes this repository's marked auto-mode facts out of `~/.claude/settings.json` (ror2_mods' stale block among them); a full start writes them back.
- **Under lite a call and a Stop write no session record and take no lease** (card 0222): the record is read, never adopted, stamped, counted or touched, so the locked rewrites behind ~0.7 s per call on Windows and #439's PermissionError are not made. Every gate still fails closed on a crash in both profiles; full is unchanged.

## v2.31.0

- **The plugin's own live checks leave no chat behind** (card 0218, #533): 112 of the 114 headless transcripts on this machine in 30 days came from this repository's own probes (`make checkup`, `tools/capture_payloads.py`) and cluttered the Sessions list. Each now runs under a `--session-id` it chose and removes that transcript when its steps end, stopped or failed, as the rule probe does; RELEASING step 4 says a hand-run headless check takes `--no-session-persistence` and a `claude --bg` check ends with `claude rm <id>`. No gate: a refusal that prints its own fix protects nothing (decision 0145). Repair 0084 removes the transcripts earlier checks left: only in a project folder named for a `claude-bp-checkup-*` or `payload-capture-*` directory of the temp directory, and only a session a subprocess started (`derived-from` says `via: subprocess`), with its folder beside it.
- **Finished background sessions of this repository leave the list by `claude rm`** (card 0217, #532): fuddy held nine in `claude agents` and the VS Code Sessions pane until each was removed by hand. A session start now hands every background session of this repository (its checkout, any of its trees, any folder below) that is done, or never got a prompt, and has been so for over two hours to plain `claude rm <id>`, one after another in one process nobody waits on, saying nothing, and never two `claude rm` at once on the machine: a lock beside the heavy-run lock in the user's cache takes every repository's start and `claude-bp sweep` in turn, and a run that waits for it past 75 s leaves its sessions to the next start, their cooldown unspent; Claude Code keeps the conversation for `claude --resume` and keeps what is unsafe (unpushed work, an attached session), and a start asks about one it kept at most once in six hours. Blocked, working, failed and busy sessions, other kinds of job and other repositories' sessions are never touched. `claude-bp sweep` does the same at once and says per session removed, or kept with Claude Code's reason. `{"remove_finished_background_sessions": false}` stops the start's part. Read from `<config dir>/jobs/*/state.json`; nothing there is written or deleted. Nothing to repair: the first start after the upgrade hands off what accumulated before it.
- **A merged tree nobody is in goes on its own, its own ignored files salvaged first** (card 0219, #534, decision 0191): fuddy's `test-card-probe-plan`, squash-merged, stood for its CI logs until `claude-bp sweep --salvage <dir>` was run by hand; bp-2300 counted 13 such trees. At most once an hour a session start sets off a process it does not wait for. A tree under `.claude/worktrees/` on a branch in the trunk, quiet for two hours, with no session or lock in it and no process of anyone's running in it (where `/proc` says; the run stops none), goes as the sweep removes it, each tree read again before its files move and right before its removal; ignored files only it holds (200 MB at most, none named as a secret is kept — `.env`, `.env.*`, `*.env`, `.envrc`, `.dev.vars`, `.netrc`, `.npmrc`, `.pypirc`, `id_rsa*`/`id_ed25519*`/`id_ecdsa*`/`id_dsa*`, `*.pem`/`.key`/`.p12`/`.pfx`/`.jks`/`.keystore`/`.kdbx`, or a name holding secret, credential, token, password, passwd, apikey, api_key or private, file or directory, in any case — and none the credential scan flags) move first to `<git common dir>/claude-bestpractice/salvage/<tree>-<YYYYMMDD-HHMM>/`, deleted after 30 days. A merged tree that loses nothing goes the same way. `claude-bp status` names the salvage folder, its size and entries; `remove_finished_trees: false` turns it off. No repair step: the first run after the upgrade takes the trees standing today, and no file the founder commits changes. Without `/proc` (macOS, Windows), where no process in a tree can be seen, no automatic run starts; `claude-bp sweep` still works.

## v2.30.5

- **A write after a `cd` the gate cannot follow is not a write to the main checkout** (card 0216, #529): with the shell in the main checkout, `cd $CLAUDE_JOB_DIR/tmp; cat > show.py` was refused as a main-checkout write and a worktree with a branch was made for it (seen in the fuddy check on 2.30.4). After a `cd` to an unset variable, `cd -` or a bare `cd`, a relative write names no place, as a path holding an unset variable already did (#244); absolute writes and writes after a later `cd` into the checkout are still caught.
- **No cap on what the main session reads or writes itself** (decision 0189): an image budget with a Haiku looker, a refuse-once at the tenth code file, a "delegate" line and a main thread without Write/Edit were measured on four finished sessions and A/B runs and rejected; the decision records the numbers and when to reopen.

## v2.30.4

Found by the fuddy check on 2.30.3 (05.12 17:45-17:56 MSK) and by audits of the ЮKassa chats and of the integrating session, then put through two rounds of independent plan review and cut to what a real incident showed.

- **A branch with commits past its merged pull request is listed** (card 0203, #526): a record under a branch's name kept it off NOBODY IS COMING BACK even when the branch had commits after the merge; fuddy's `fix/ozon-link-card` hid 12 commits no pull request held. A merged record that kept its head now hides its branch only when the tip is inside that head.
- **Detached HEAD advice names a command that works** (card 0204, #527): the sweep, status and the worktree-remove refusal said `git branch <name>`, which leaves HEAD detached, so the sweep repeated it forever; they now say `git -C <tree> switch -c <name>`, and the refusal for a detached tree names it before `--salvage`.

- **A merged head git never fetched still hides its branch by name** (card 0203, #526): only a head git has takes over from the name. A branch with no record reads "no pull request recorded here".
- **The cd gate lets a subagent look around the shared checkout** (card 0205): Claude Code 2.1.337 resets an agent's directory after every Bash call, so `cd <shared checkout> && find …` from a subagent strands nothing and passes; any other command there is still refused, with a message that says the line acts there; a worktree created on the same line is not "the shared checkout" (decision 0188). Seen 3× in the design chat and 6× in the Fable chat.
- **A card keeps its whole title and done-when** (card 0206): they were cut at 120 characters when stored, mid-word; every view (board, list, brief, checkpoint, evidence-gate) now shortens at a word with "…".
- **One +merge covers the pull requests of another repository it names** (card 0207): a dialog +merge linking avanturer/fuddy #1355 and #1356 covered only #1355, and the refusal listed this clone's #408-#463. Foreign pull requests are kept as `owner/repo#n` in the same pool, each covers one merge, `cd <other clone> && gh pr merge N` counts as foreign, and a refusal names only that pull request (decisions 0043, 0066 revised).
- **A clean verdict on a later commit releases an earlier blocking one** (card 0208): "3 blocking" held after clean reviews of the fix until a whole new review; a clean verdict heard later, on the blocking commit or one built on it and included in the merge, now releases it; a big diff still needs a review of what changed since (decision 0161 revised).
- **Agents get one git-simple line and a short-report line; a prompt may widen a review** (card 0209): the delta reviewer's compound git command, refused about ten times by Claude Code, is now `claude-bp diff-since <head> --trunk <trunk>`; every agent's brief says to run git as plain single commands, every agent but the independent reviewer is told to report short; a session asking for the whole diff or a final review widens a delta review, never narrows it.
- **WorktreeCreate outside a repository names the repositories below** (card 0210): the Fable chat started in a folder that is not a repository; the refusal now lists repositories up to two levels down and tells the session to cd into one and retry.
- **The restore block shows a paste as one line and keeps the founder's words after it** (card 0211): Recent turns and the Opening request fold a paste to `[paste, N chars: "first line…"]`; a message over the 20k verbatim cap is cut inside its paste, not in the typed words.
- **founder-defaults: a review loop stops at 0 blocking, "no questions" means decide, try a merge before asking** (card 0212).
- **The url-credentials refusal offers the gitleaks:allow mark for docs and CHANGELOG examples** (card 0213), Markdown form included.

## v2.30.3

- **A recorded data file the repository marks as documentation is not lines of logic** (card 0196, #520): a pull request in you_kassa_mcp changing only documents and a 1115-line recorded `tools/list` answer under `docs/` was sent the full review path as "1115 lines of logic". A folder name still decides nothing (decision 0133, code lives under `docs/` in fuddy); `linguist-documentation` in `.gitattributes` now leaves a file out beside `linguist-generated`/`-vendored`, `.jsonl`/`.ndjson` are data tables, and the refusal names the three files that gave the most lines and, for data files only, the attribute line that leaves one out. A pull request whose own `.gitattributes` change leaves out a file it changes takes the full review path, and so does any `.gitattributes` change on a git older than 2.40, which cannot compare attributes across revisions. The hint is never given for a root or config file (`package.json`, `tsconfig.json`, `pom.xml`…).
- **A TAPE value sending tar into the plugin state is refused in every command shape** (card 0195, predates 2.30): `TAPE=`/`TAPE+=` inline, after `env`, or exported earlier on the line (resolved where the `tar` runs, after a `cd`; `unset` cancels it). The state gate also steps past the words bash reads before a command (`then`, `do`, `{`, `!`, `function f`…), so a `cd` or a read behind one is judged like the bare command: `then cat <state>/config.json` is no longer refused. A `cd` inside `if`/`while`/`case`, a `{ }` group or a function body may not run: what follows it is judged from both the old and the new directory.

- **HOUSEKEEPING's list of abandoned branches is right both ways** (cards 0199, 0200, #522, #523): 2.30.2 hid a branch cut from commits no pull request held when a merged record had no kept head and its branch ref had moved (#523, a regression); it now hides a branch only inside a head a merged record kept. Old records get that head from GitHub once (repair 0083, one `gh pr list` call; retried at a later start while GitHub cannot be asked), a merge settled from GitHub keeps `headRefOid`, and a head outlives its record's 90 days in Tier B, so `build/1.4.0` inside merged #963 is no longer called abandoned (#522).
- **`claude-bp database --orphans` lists with no `psql`** (card 0198, #521): `--python <venv python>` reads the names through the project's psycopg/psycopg2 (offered when a virtualenv has one; the plugin never runs it unasked); the printed query returns every name it calls this clone's, with a drop line for each.
- **`--salvage` is offered only for a tree it takes** (card 0201, #524): a tree on a detached HEAD is named as such, with the `git branch` command that lets the sweep take it.

## v2.30.2

Found by the final fuddy check on 2.30.1 and the you_kassa_mcp cleanup (05.12 13:50-14:10 MSK), plus the founder's ask that checks be several times faster.

- **Checks several times faster, and never twice at once** (card 0185): `make replay` judged ~80k calls in one process per side and took 16-17 min; it now judges both trees in parallel workers against the trunk commit read once at the start, afresh each run (no verdict kept between runs): ~30 s. `make check-fast` ~3.5 min, was ~20. `check-fast`, `replay` and `test*` take a lock per tree: a second one says "already running: <target> pid <n> since <time>", waits, and reuses only the result the run it waited for wrote. `make replay` skips (`--once`) over gate sources a replay already passed; `REPLAY_ONCE=` runs it whole (decision 0124).
- **A path that is only a cp or tar source is a read of the plugin's state** (card 0186, #510): `cp -a .claude/claude-bestpractice/. <outside>` was refused as a write. For cp and tar only the destination and the options are judged; a link-making cp, and tar modes that delete or run a program, are judged word by word as before. A value stuck to its short option (`cp -t<state>`, `tar -cf<state>/x`) is now read as a path and refused.
- **`claude-bp sweep --salvage <dir>` moves a kept merged tree's unique ignored files out, then removes it** (card 0187, #511): 25 clean agent trees in dovodchik and 28 in fuddy were kept forever over `data/`, logs or build output. Never on its own: the founder names the folder; a plain sweep names the step, and so does the worktree-remove refusal (decision 0039 revised).
- **`claude-bp help`** (and `help <command>`, for claude-bp, claude-bp-plan, claude-bp-ci, claude-bp-report) prints the help (card 0188, #512).
- **A removed tree's database is dropped or named** (card 0189, #513): with no `psql` on the machine the drop failed silently and dozens of per-agent databases stayed on the dev server. Every removal (the Stop's agent trees, the session start, `claude-bp sweep`, repair 0017) now says which database stays and why, with the drop command; `claude-bp database --orphans` lists databases named like this clone's trees whose tree is gone, and never drops one (decision 0022).
- **HOUSEKEEPING never calls a branch inside a merged pull request abandoned** (card 0190, #514): agent branches merged locally into a squash-merged PR were listed under NOBODY IS COMING BACK. A settled merge now keeps its head (`merged_head`) and a branch whose tip is inside it is not listed.
- **A whole-host f-string field or a shell default naming a compose service is a variable host** (card 0191, #517): `{PGHOST}` and `${DB_HOST:-db}` with the user's name as password pass like `${PGHOST}`; a default that names a host, and any other password, are still refused (decision 0142).
- **A gate message that reports a success carries no refusal footer** (card 0192, #518): removing the session's own tree said "done" and then "A GATE refused this"; it is no longer saved as a refusal either, and the processes it stopped are named with their pids.
- **sweep prints every branch it deletes with its sha, and a tree a chat only visited does not stay silently** (card 0193, #515, #516).

- **Review fixes before release:** an unknown long option after a `cp` destination (`--sparse always`, `--no-preserve mode`) or a tar letter GNU tar and bsdtar read apart (`H`, `L`, `s`) sends the line back to word-by-word judging, so a write into the state cannot hide behind it (card 0186); `claude-bp database --orphans` gives a drop command only for databases this clone has a record of (a Tier B list of names its trees carried), and lists other pattern matches as "may be another clone's" with none (card 0189).
- **A value stuck to a short option is judged as the path it names** (card 0194, predates 2.30): `bsdtar -cHf<state>/config.json` and `cp -st<state>` wrote into the plugin's state unrefused; on the word-by-word path each tail after an option letter is now judged too (decision 0141 revised). A line that sets `TAR_OPTIONS` sends its `tar` back to word-by-word judging (it can add `--remove-files`).

## v2.30.1

Found by reading the you_kassa_mcp night chat (05.12 00:08-11:34 MSK, 60 agents) and by upgrading fuddy to 2.30.0 by hand (05.12 11:40 MSK on).

- **A reviewer's verdict names the diff of the tree it read** (card 0168, issue #495): reviewers started from the session tree but sent to other worktrees copied the brief's `dafd6394` (the session tree's diff), and their blocking verdicts held PR #58, whose own review was clean. The brief now names the tree whose diff id it hands and tells a reviewer sent elsewhere to run `claude-bp diff-id` there; `diff-id` records the diff it prints, so a verdict naming it counts for that tree's branch (decision 0185). A commit range or sha still counts for nothing.
- **An agent's brief never calls the session's one card the agent's own** (card 0169, issue #497): 22 of 60 agents were told "This agent works under card 0023". One card is now said the way several are: "The session that started this agent holds card …".
- **A merge refusal over the session's own blocking review says fix, push, re-review** (card 0170, issue #498): it said "Do NOT push" while the findings it listed could only be cleared by a push, and a reviewed fix sat unpushed ~3 h. "Do NOT push" now applies only to the founder's items.
- **A frozen test changed only in layout, comments or import order is frozen again after the code** (card 0171, issue #499): a ruff import-order fix to a frozen test was a dead end (plain freeze: "these pass"; `--refactor`: "Freeze before changing product code"). Same syntax tree, imports compared as sets, is frozen again without a run; any other change is refused and left to the merge's reviewer (decision 0186, amends 0165).
- **The local trunk follows a merge the gate let through** (card 0172, issue #500): dovodchik's `main` stayed at 8472f06 while 17 PRs merged on GitHub. After a merge `pr-opened` fetches the trunk (4 s) and fast-forwards it: `merge --ff-only --no-overwrite-ignore` where a tree has it out, else the ref alone; never over a commit of its own, a tracked change or another chat's session in that tree, each said to the merging chat (decision 0187, extends 0061).
- **A pull request folded into another reads "superseded by #N"** (card 0173, issue #501): #58, #63 and #73 stayed "ready to merge" after #77 carried them. Status, the status line, the pane and the board line now say superseded with `gh pr close <n>`; it is not counted as waiting for `+merge`.
- **Repair 0046 never carries an attempt git tracks; repair 0081 puts back what it took** (card 0175, issue #504): in fuddy 27 linked trees showed committed `attempts/0001-0004` as deleted since 12.11, which also kept `sweep` from removing them. 0081 restores them from each tree's index and drops the identical copy 0046 left in the main checkout.
- **`claude-bp-plan` naming `.claude/` in its arguments is not a write to the plugin's state** (card 0176, issue #505): `claude-bp-plan add … --paths .claude/…` was refused; card commands are let through, a real write on the same line still is not.
- **sweep does not keep a merged tree for links or Expo/Gradle state** (card 0177, issue #503): 13 of 14 merged fuddy trees were kept for a linked `node_modules` and `mobile/.expo/`. A link is never unique data; `.expo` beside `package.json` and `.gradle` beside a Gradle build regrow. Logs still keep a tree (decisions 0062, 0132).
- **A defect report carries only the refusal it is about** (card 0178): #503 carried a 13-minute-old unrelated refusal on one shared word and was titled "gate refused wrongly". A refusal is attached when the report names it (a path or two distinctive words) or comes within 5 minutes of it.
- **sweep removes a landed agent tree the chat holds only by record** (card 0179): in dovodchik 37 of 41 trees were delivered and none was swept, each held by its agent's record under the live chat's pid. A tree `worktree-create` made for the chat, whose chat has settled since the record last wrote, delivered, clean and left 2 h, is swept.
- **A rule probe leaves no session behind** (card 0180): each `claude-bp rules --probe` probe was a persisted `claude -p` session, listed in the VS Code Sessions pane (31 on this machine). The probe now runs under its own `--session-id` and removes its transcript and folder after reading it, a timeout included; repair 0082 removes earlier probe transcripts (subprocess-started, first prompt exactly the probe's) and nothing else.
- **A pre-push run that passed counts at the merge across a plugin update** (card 0181, issue #506): you_kassa_mcp pushed 419aece with the 2.29.9 pre-push hook, whose `record-green` 2.30.0 turned into a no-op (decision 0184), and `gh pr merge 77` was refused "the suite has not passed". Before a session's `git push`, `pre-tool` now replaces a hook of ours another version stamped, in the repository the push acts in, so the current hook runs and records what it watched. Never the founder's own hook, never a shared `core.hooksPath`, never a refusal. A push already running when the update lands still records nothing; push again or `claude-bp-ci run`.
- **A DSN to a variable host with the user's name as password is not a credential** (card 0182, issue #507): a Postgres DSN in a CI smoke script (user and password both `fuddy`, host `$db`) was refused as url-credentials. A host that is one whole shell variable (`$db`, `${db}`) now passes like the compose defaults; any other password, or a host a reader can name, is still refused (decision 0142).
- **A +merge after a Stop told the session a newer blocking verdict counts for it** (card 0183, issue #508): PR #77's hand-off showed the verdict on 3bbd356c, a newer one on 7446fa7c reached the record, the founder's `+merge` took off only the first and a second word was asked. The first Stop after a new founder's item reaches a handed-off PR tells the session once and records when; a word at or after that moment takes it off, a word before does not.
- **A freeze in an agent's tree measures product changes from that tree's base** (card 0184): a planner's `freeze --refactor` was refused over product files "changed since cea6894", the parent chat's baseline 159 commits behind the agent's tree. The freeze now measures from the commit the linked tree was made at, when that is after the chat's baseline.
- Review findings fixed before release: two imports binding one name keep their order when a frozen test is compared (0171); the trunk follow keeps to the merge hook's 15 s and never starts a fast-forward it cannot finish (0172); a defect report's path matching is linear and stdin is read to 64 KiB (0178).

- Issue #502 (a `cd` into the shared checkout) closed without a code change: decision 0167 holds (card 0174).

## v2.30.0

Found by reading two live chats on 05.12: you_kassa_mcp 00:08-00:46 MSK and fuddy 00:11-00:49 MSK.

- **A first prompt that is only a paste is the founder's words, and becomes the task** (card 0150):
  you_kassa_mcp's chat opened with an 11k-character spec that was wholly a `<pasted_content>` block;
  `statements.is_harness_block` read a message of markup alone as the harness's, so verbatim kept
  only a later side question and all five agents were briefed it as "the opening request". A paste
  outside every harness element (`founder.holds_a_paste`) now makes the message the founder's, the
  transcript's opening (`verbatim._opening`) reads through the same test, and a record an older
  version began with the aside is mended at the next message (as card 0141 does). Harness markup
  alone (shell mode, notifications, a paste inside a harness block, an empty paste) still is not
  (#118), and a pasted shell session alone still states no task (#106). A card filed from such a
  statement is titled by the paste's first line of words, not its marker.
- **A write by a chat holding no card no longer lands on another chat's waiting card** (card 0151):
  in you_kassa_mcp at 00:46 a planner's new test went on card 0023, which another chat had filed on
  30.11 naming `tests`; from then on the whole chat held 0023, its `also_wrote` filled with another
  package's files, and both reviewers were briefed under it, while the card the planner filed for
  that work was never claimed. `plan.covering` now hands out only the chat's own waiting cards: in
  `next` one whose `opened_by` is this chat's, in `paused` one whose `paused_by` is; the chat's own
  card wins over another chat's lower-numbered one. `claude-bp-plan add` and `park` record the
  filing session in `opened_by`. A card with no filer, which is every card filed before this
  version, is no chat's: the gate no longer hands it out, and `claude-bp-plan claim <id>` still
  hands any card over by number. Decision 0145 is amended: "a waiting one naming the path" is now a
  waiting one of the chat's own. No repair: old cards simply stop being handed out by the gate.
- **A session is not told its own merge left its baseline behind** (card 0152): fuddy at 00:49, a
  session registered in the main checkout and in its `EnterWorktree` tree (one process) got "was
  merged. Your baseline is behind" from itself. `inbox.broadcast` excluded only the id it sent
  under; it now skips every identity of the sender (`sessions.identities`).
- **`claude-bp rules --probe` tests a rule on a file it may read, and probes four at once** (card
  0153, issue #491): for a rule on `infra/**` the probe picked `infra/.env.example`, which the
  project's `permissions.deny` forbids reading, and reported the rule "not loaded"; in fuddy 15
  sequential `claude -p` probes held the turn 3 min 39 s (00:15-00:18). The probe file is now the
  first tracked match the founder's and the project's `permissions.deny` let Read reach; where every
  match is denied the verdict says so instead of "not loaded". Probes run `PROBES_AT_ONCE = 4` at a
  time, reported in rule order.
- **The status line the plugin installs survives a plugin update** (card 0154, issue #492):
  `statusline --install` wrote the path of the version directory it ran from, which the next
  update's cache cleanup deletes, and the status line then showed nothing, silently. For a copy the
  CLI unpacked, `limits.command` now writes a shell command that names the plugin's directory and
  runs its newest live copy at each call (an `.orphaned_at` copy is skipped); a checkout's path stays
  as it was. Repair 0078 (`0078-unpin-the-status-line`) rewrites a status line of ours that an
  earlier version pinned to its version directory, quoted or not, even when that directory is
  gone; a status line of the founder's own is left.
- **`claude-bp carry` moves the plugin's records the main checkout holds uncommitted into a
  worktree, staged** (card 0155, issue #493, decision 0181): fuddy's main checkout held 50 untracked
  `attempts/*.md`, `adoption-ignored.json`, a pre-1.5 `last-green.json` and a `config.json` that
  removed repairs 0004/0006 had stripped of retired keys; a session there cannot get a commit to
  `origin` (trunk not vouched, its push refused), and a copy left behind refuses the trunk's
  `merge --ff-only` once the trunk holds the path. Run in a session's own worktree, `claude-bp
  carry` moves each untracked, not ignored record under `attempts/`, `options/`, `adopted/` into
  the same path there and stages it; `adoption-ignored.json` joins the tree's own file (the tree's
  entry wins). A byte-identical copy is only removed from the main checkout; a different one goes
  under the first free `<stem>-<main dir>[-N]` name, so nothing is overwritten. A destination the
  tree's own rules ignore stays put and is named. `config.json` is never moved: differing from its
  commit only in `config.RETIRED_KEYS` it is put back, any other difference is named and left. In
  the main checkout the command moves nothing and says "run it in a worktree". A start in a linked
  worktree names `claude-bp carry` while anything it would move or put back is left: run it there
  and commit what it staged in the next pull request. Repair 0079
  (`0079-drop-the-green-record-from-before-1-5`) drops an untracked pre-1.5 `last-green.json` from
  every tree; a committed one stays. Records already in a main checkout are not moved by a repair
  (files the founder commits are never rewritten): the command does it.
- **`claude-bp-ci run` runs the push's check where the plugin watches it, so the push of that
  commit runs it no more** (card 0156): fuddy ran `make ci` by hand 00:25-00:30, green, and the
  `git push` that followed ran the same check again 00:30-00:39 (7-11 min a push in you_kassa_mcp
  too): a run in the session's shell is not on record (decision 0063), and nothing a session could
  run was. `claude-bp-ci run` runs in this tree what the pre-push hook would (the Makefile's
  `check-fast`, else `check`, else the founder's `test_command`: `ci.push_check`, one source for
  both), under the machine's heavy-run lock, saying it is waiting, in its own process group with
  SIGTERM, SIGINT and SIGHUP forwarded to it. A pass is recorded green on the tree read as the run
  began, and spares only that tree; a failure shows its output, exits non-zero and is on record as a
  failed push run (`evidence.failed_run`); a run stopped part-way records nothing. On uncommitted
  work (what `evidence.tree_hash` reads as work, not the plugin's own untracked state) it runs
  nothing and says "uncommitted". The `record-green` refusal and the founder-defaults integrating
  sentence name it, and say a run by hand is not on record. A run by hand still spares nothing.
- **The push's skip asks for the push's own check, on the tree that check ran on** (card 0159,
  found by 0156's planner): `evidence.green_covers_tree` never compared commands, so a Stop's
  `pytest` green (or fuddy's `make test`) on the pushed tree spared the hook's `make check`, in
  fuddy skipping the mobile checks and the gitleaks secrets scan. A skip now requires a green of the
  command the hook would run (`ci.push_check`). The push's pass is stamped with
  the tree read before its check ran, so a commit landing during a push's run is no longer stamped
  green: the hook hands no tree to `record-green` at all (no flag, no environment variable), since
  card 0166 has the run that watched the check write its own record. **Greens recorded by an older
  version no longer spare a push**:
  greens count only for the version that wrote them, so the first push of each branch after the
  upgrade runs its check once; `ci.refresh` rebakes the hook on the version change. No repair.
- **The first merge refusal names everything one `+merge` answers** (card 0157): fuddy's #1354 was
  refused at 00:39 for want of `+merge`; the founder answered at 00:46, and a second refusal named
  a Makefile change and asked for `+merge` again (00:48), because the final check ran only after
  the word was found. A merge refused for want of `+merge` now runs the final check too
  (`pullrequest.final_check`), lists what it found (a change to what decides green, a blocking
  review) and records it as put to the founder, so their `+merge` after that refusal answers it
  all. A word said before the warning still does not.
- **A session start in a repository with many worktrees is fast again** (card 0158, decision 0182):
  fuddy's SessionStart took 18.5 s after the update and 7.7-8.4 s warm, against 4-5 s in November.
  Since v2.25.0 `migrate.line` opened every transcript of the repository (607 files, 3.82 GB: 4.3 s
  warm, 20.4 s from disk) at every start while a hand-kept `TODO-*.md` stood, and the trees-nobody-is-in
  line ran about twelve git commands per linked tree (640 a start over 50 trees). Both feed lines
  only `claude-bp status` shows (decision 0160). `board.housekeeping` now works them out when
  `claude-bp status` runs, which pays that cost instead; a start opens no other session's transcript
  and runs no git per tree for them. Revises decision 0054's "once per start". Nothing to repair:
  every start rewrites the kept notices whole, and card 0161 keeps an old copy of the two lines out
  of what `claude-bp status` prints.
- **`claude-bp status` tells what the last start saved from what it works out now** (card 0161,
  found by the review of 0158): everything printed under one HOUSEKEEPING heading, and a status run
  after the upgrade and before the next start showed the trees-nobody-is-in line the old start had
  kept beside the live one, so a tree that had taken new work since was still offered for removal.
  `board.housekeeping` is split into `saved_housekeeping` ("HOUSEKEEPING — saved by the last session
  start, <age>") and `live_housekeeping` ("HOUSEKEEPING — worked out now"), and a kept copy of either
  live line from before decision 0182 is left out of the saved notices. That filter is the repair:
  the next start rewrites the kept notices whole. Decision 0182's accepted cost (both copies printed)
  is amended.
- **`claude-bp-ci run` leaves no check running when a stop lands as the check starts** (card 0162,
  found by the review of 0156/0159): the SIGTERM/SIGINT/SIGHUP handlers were installed before
  `subprocess.Popen` returned, so a signal in that window exited with no child held, and the check,
  already started in a session of its own, ran on holding the machine's heavy-run lock. Until the
  child is held the handler only notes the signal; once `Popen` returns (or fails) the noted signal
  stops the group and the run exits 128+signum, as any other stop does. No repair: nothing is left.
- **`claude-bp carry` takes a tracked leave-alone file's edit, and no rename overwrites a file**
  (card 0163, found by the reviews of 0155; #493 one step later): once the trunk tracks
  `adoption-ignored.json`, a later `--ignore` in the main checkout left it modified (` M`), never
  carried, and blocking the fast-forward again. Now the decisions its commit lacks join the tree's
  file and the main checkout's is put back to its commit. What the tree changed itself is judged
  against the merge base of the tree's HEAD and the main checkout's HEAD (the tree's HEAD where git
  names none), so a tree branched before the trunk moved does not read as changed: a decision the
  main checkout gave again wins where the tree still holds that base's value, and where the tree
  changed the same entry itself, the clash is named and the main checkout's file left as it is, not
  put back. One that does not read, or lacks a committed decision (the put-back would undo a
  removal), is named and left; one with a staged edit (`M `, `MM`) is named with what to do (`git restore
  --staged`, then carry again), and a start does not prompt for it, since nothing moves. The main
  checkout's file goes aside in one rename onto a fresh `.carry-<uuid>` name, never a name a pid
  repeats, so an unreadable aside an earlier carry left is never overwritten and stays under its
  own name, named; the put-back creates the file exclusively and sets aside a `--ignore` that
  landed first. A start does not name the command for an aside the carry would only name. Decision
  0181 records the joining rule.
- **Small corrections from the review of this release** (card 0164): the status line's plugin
  directory (card 0154) is written with forward slashes, which Git Bash's glob needs on Windows (no
  repair: repair 0078, which writes it, ships in this same release); tests now pin that
  `claude-bp-plan park` records the chat that parked the card (dropping it broke no test, and the
  chat's own parked card would take none of its agents' writes), that with two live copies the newer
  one draws the status line, and the first merge refusal's "The final check found" as written (the
  old assertion was case-blind and could not fail); a comment on old hook bodies says what they
  stamp.
- **`claude-bp rules --probe` reads deny and ask rules, and the local settings file, as Claude Code
  does** (card 0165, found by the review of 0153): a single leading slash in a user setting's rule
  was read from the project root instead of the config dir, a `!pattern` carve-out was taken for a
  file name to deny, a Windows `C:/...` path was compared against `//c/...` rules, and a
  `certs/**` rule matched only at the root where Claude Code matches it at any depth, each giving a
  false "not loaded". A relative deny or carve-out is now read as gitignore reads it: `dir/**` is
  what is inside the folder, so `infra/**` then `!infra/.env.example` frees that file, as Claude
  Code does, while `!secrets/public/**` reopens nothing under a `secrets/**` deny. Each pattern is
  matched below its anchor (the project root, home or config dir), never with the anchor pasted into
  the glob, where a project path holding glob characters (`re[p]o{a,b}`) matched nothing and turned
  every deny off. A file an `ask` rule holds is now unreadable to the probe like a denied one
  (`claude -p` has no one to answer it), and a verdict where every match is held names both lists;
  the probe passes no permission mode. `settings.local.json` is read where Claude Code keeps it in
  a git repository: the repository root's, in a worktree the main checkout's, beside one an older
  Claude Code left in the starting directory (checked against Claude Code 2.1.337). No repair:
  nothing is persisted.
- **A pass is written only by the run that watched it** (card 0166, decision 0184, found by the
  reviews of 0159): `claude-bp-ci record-green` recorded a pass because its caller said one
  happened, and only `pre-tool` reading the shell line stood in the way; five rounds of patching
  that reader each met a shape it missed (the verb behind a variable, `bash -c`, `eval`, `xargs`, a
  Python subprocess, `BASH_ENV`, a hook of the session's own under `core.hooksPath`). In fuddy on
  12.11 a session ran `claude-bp-ci record-green "make ci"` to put a pass on record for the merge,
  refused only for its plain spelling. Now the pre-push hook runs `claude-bp-ci run --push`: the
  plugin runs `ci.push_check` itself (never a command its caller names), reads the exit code, and
  writes the pass, stamped with the tree read as the run began (none over uncommitted work), or the
  failed run; the push prints "recorded green", "recorded a FAILED run", "cleared the recorded
  failure" or what still REMAINS. A red push runs its check once. `record-green` and `record-run`
  record nothing, exit 1 and name `claude-bp-ci run`. Where the plugin's copy cannot run, the shell
  tiers still run the check and record nothing. Under Claude Code `claude-bp-ci off` needs the founder's
  `pre_push off` and spends it, in any line shape: under Claude Code means `CLAUDECODE` or
  `CLAUDE_PID` is set, or, with neither set, a Claude Code CLI its registry lists is among the
  command's ancestors; the founder's own terminal needs no word, but an IDE terminal sets
  `CLAUDECODE` and does. No repair step: **a hook an older version wrote heals on its own first
  push**: its `record-green`/`record-run` call replaces it (`ci.refresh`, now an atomic replace,
  never a write under the running shell), so that push records nothing and the next one records;
  a session start replaces it too. Passes already on record are kept.
- **Which card holds a file a session wrote is never said by interrupting its turn** (card 0167,
  issue #494, decision 0183): in dovodchik (you_kassa_mcp) on 05.12 the Stop put files card 0036
  named on card 0023, the chat's one card, claimed for its agent's branch, and each time posted
  "card 0023 now names what this session wrote" into the session's own inbox, which arrived as a
  cross-session message: three turns in forty minutes, 24 such messages across four sessions here
  since 30.11, where the integrating session put every agent's file on the first of its sixteen
  cards. That line now goes to the founder in the Stop's `systemMessage`, never the inbox: it is
  kept on the session's record until a Stop that lets the turn end, which shows it once, so a
  refusing Stop, or one that asks for a merge, says nothing of it and no longer loses it. A file a card waiting in
  `next` or `paused` names by its own path is left to that card (a folder above it does not count);
  any other file goes on the one card held for this tree's branch, else the one held for the trunk,
  and on none where not exactly one answers (`plan.answering`), at the Stop and at each write
  (`also_wrote`). Repair 0080 (`0080-drop-the-queued-lines-of-what-a-card-names`) drops such a line
  still queued and delivers every other. Files already on a wrong card are not moved.

## v2.29.9

- **A subagent's own compaction writes no checkpoint and tells its summary nothing of the chat**
  (card 0147): checkpoint ran on a subagent's PreCompact as the chat's, so it rewrote the chat's
  checkpoint and handed the researcher's summary the chat's KEEP text and its "In play: card"
  lines; a PreCompact carrying `agent_id` now returns at once, as session-start does since 0146.
- **A pull request the plugin merges keeps its commits reachable, so agent worktrees go away**
  (card 0148): Claude Code removes an isolated agent's worktree only when its commits are
  reachable from elsewhere, and release pull requests were squash-merged, so no agent commit ever
  reached main and every agent tree and branch stayed (54 trees, 83 branches in four days here).
  `stack.merge_flag` now names `--merge` wherever the repository allows merge commits, then
  `--squash`, then `--rebase`; the founder defaults and RELEASING.md say the same for a merge
  the session runs itself, and the merge gate's refusals name `--merge` in the command they hand
  back. Each `--merge` named says `--squash` (or `--rebase`) instead where the repository allows
  no merge commit or the trunk requires linear history, which a branch rule enforces while the
  repository still reports merge commits allowed.

## v2.29.8

- **The restore after a compaction lists the founder's recent messages in a long chat** (card
  0145): its Recent turns were read from the transcript's last 8 MiB, and a 68 MB transcript of
  request blobs held none there, so the restore said the transcript was unavailable while the
  record of the founder's words held all 29; messages sent just before a compaction were
  missed too. The checkpoint now takes the opening request and the recent turns alike from
  that record (`verbatim.said`), and reads the transcript only for its head where nothing
  was kept.
- **A subagent's own compaction is handed nothing of the chat that started it** (card 0146): Claude
  Code runs SessionStart `compact` when a subagent compacts, and session-start answered it as the
  chat's own, so a web-researcher got the chat's board, its mode, its worktree advice and its
  restore ("keep working from it"); a SessionStart carrying `agent_id`, which Claude Code sets only
  inside a subagent, now says nothing and touches no record or checkpoint.

## v2.29.7

- **`make test` runs the suite across shards** (card 0142): it was `unittest discover` in one
  process, about twenty minutes (and `make check` with it), while `tools/run_tests.py` ran the
  same classes in about two; `make test` and `make check` now run it, and still record a pass on
  a clean tree for check-fast to skip. The one-process run, where state leaking between tests
  shows, is `make test-serial`, which the release's `serial` job runs; `make test-fast` is gone,
  being what `make test` now is.
- **The restore after a compaction is the chat as it is when the window restarts** (card 0141):
  a chat that began outside the repository and entered it later had its founder's words kept
  there from a later aside on, so the restore and every agent's brief named that aside as the
  opening request; the record (`verbatim.keep`) now opens with the chat's first message, read
  off the head of its transcript (`founder.first_message`), and a record that began late is
  mended at the founder's next message. A precomputed compaction fires PreCompact when its
  summary begins and restarts the window minutes later, and that early checkpoint was restored
  as current; session-start now writes it again at the restart, with the same command. After a
  compaction the worktree line goes only to a chat with a tree to go back to, not to one that
  only read the main checkout. A failed run of the changed tests names the files it ran instead
  of "the card's tests", which a chat holding no card was told.
- **A chat that enters another repository only to read there no longer gets a card filed for
  files it never wrote** (card 0135): a hook that finds no record of the chat in a tree adopts
  it (`sessions.adopt`) with the branch point for a baseline, a bare commit recording nothing of
  the tree, so every untracked or edited file there and every commit of the branch read as the
  chat's, and its Stop filed them and ran that repository's suite. An adopted baseline is now the
  snapshot session-start takes (`gitctx.stash_baseline`), set on the newest first-parent commit
  older than the chat's first transcript entry (the branch point where no transcript says), so
  the chat's own commits stay its work. Records say so (`SessionRecord.snapshot`); one an
  older version wrote is re-snapshotted once at its next hook, and what that chat wrote in that
  tree before it is not verified that once. A line that starts with `cd <tree>` from outside
  every repository is placed in that tree (`hookio.placed`), so the chat is adopted there before
  the line writes; a script that writes into a repository by absolute path, never cd'ing in,
  still has its first write there read as what the tree held. Cards already filed in another
  repository stay (Tier A); withdraw them there.

- **Two cards merged into one release branch no longer conflict in CHANGELOG.md or the decisions
  index** (card 0139): every card adds a bullet under the same heading, and every decision
  rewrites the tail of `.claude/rules/decisions-index.md`, so the second merge into a release
  branch stopped on a conflict the main session resolved by hand. This repository's
  `.gitattributes` merges both with `merge=union`: each side's lines are kept whole, ours
  first, and a heading both sides added once. A line both sides changed differently is kept
  twice, and the index's "older" count can be off by one until `claude-bp-knowledge index`
  (`make knowledge`) rebuilds it. This repository only; nothing to repair.
- **The Stop no longer refuses a turn as unfinished work over a file a merge brought in, or over
  a method with only a docstring or `pass` that a class in the same file overrides** (card 0134):
  on 04.12 it refused six turns with "empty-function — before_the_rules() has no body" on a test
  file another card's planner wrote, which a `git merge` brought into the session's tree; the
  method is a hook a subclass beside it fills in. What `gitctx.brought_in` finds (card 0133) is
  now taken out once, before both checks that judge the session's own writing, the board and the
  unfinished work; the suite still runs over every changed file. `discipline.python_stubs` skips a
  method that a class in the same module overrides, down any line of subclasses, as it skips a
  `Protocol`'s methods; the overriding method and a method nothing overrides are still checked.
  No repair: nothing is stored.
- **The state gate lets `python3 -m json.tool <file>` read a state file** (card 0140): it took every
  Python run for a writer of each word it named and refused `python3 -m json.tool
  .git/claude-bestpractice/reviews/<branch>.json`, which only reads. `shellcmd.module_run` reads
  `python -m <module>` as the module runs it, and `pre-tool` reads json.tool (and `json`, its 3.14
  name) by its grammar, `[infile [outfile]]`: one operand passes, a second one (the output file) is
  still refused, as is any other module, `-c` or a script. No repair: nothing stored changes.
- **`claude-bp diff-id` prints the id of this tree's diff that a reviewer's verdict names**, read
  by `mergecheck.patch_of` as the merge gate reads it (card 0137): a reviewer named a commit sha,
  the gate refused its verdict, and the session rebuilt the id from `git patch-id` by reading the
  module. The founder-defaults skill now sends other repositories' code to a `general-purpose`
  agent with `gh` rather than web-researcher (which has no shell), no longer calls
  `general-purpose` Opus, and says: one agent searches GitHub one call at a time (a
  `Promise.all` of `gh search` hit HTTP 403), an agent that runs the app gets `isolation:
  "worktree"`, a summary names what nobody read, and a push and `gh pr create` are awaited in
  their script. Nothing to repair: a new command and advisory text.
- **An agent started where the session's folder is no git repository is told how to delegate, and
  a subagent's Poll is never refused** (card 0136). `subagent-brief` let `NotApplicable` from
  `hookio.repo()` end the hook before anything was said, so in such a folder every agent started
  with an empty context, without the one-agent-per-stream line that needs no repository; now only
  the brief, the review scope, the card and the founder's words are skipped there. The empty-Poll
  refusal (decision 0171) now holds for the session's own loop alone (no `agentId` on the call): a
  subagent's own agents' results reach it within its turn, and the end of its turn hands it back
  to its parent, so a subagent refused while nine of its agents ran slept on their output files
  and woke its parent three more times. No repair: neither keeps any state.
- **The push after a green check no longer runs the suite or the replay again** (card 0138): the
  v2.29.5 push started 16 s after a green `make check` on the same HEAD and paid ten more minutes,
  and in the v2.29.6 push `replay-if-gates` alone ran about ten. A whole-suite run (`make test`,
  `test-fast`, check-fast's) that passes on a tree with nothing uncommitted writes `HEAD^{tree}` to
  `suite-passed` in the git common dir, and check-fast's suite skips a tree written there;
  `tools/replay.py --sources` remembers a pass by the content of the gate sources here and on
  origin/main, and `replay-if-gates` (`--once`) skips a set already passed. Keyed by content, never
  by time: one edit, an uncommitted file or a moved trunk runs it again. Repository tooling only;
  nothing under `plugin/` changed.

## v2.29.6

- **A merge or a cherry-pick into the session's tree no longer files the merged branch's files on
  a card the session holds** (card 0133): after `git merge --no-ff` of an implementer's branch
  the Stop put every file it carried on the session's first card and said "now names what this
  session wrote" (card 0129 got card 0130's tools and tests). `gitctx.brought_in` reads HEAD's
  first-parent chain since the floor, not the reflog: everything a merge commit changed against
  its first parent, a conflict the session resolved in it included; every commit up to the last
  one a branch a card names (not the one checked out) points at, as a fast-forward leaves it; a
  commit another local branch holds under another sha with the same patch id, a pick. Those
  files go on no card and nothing is said of them; a commit the session makes after the merge
  and a merged file it edits are still filed, and the suite still runs on a merge. Two limits:
  a branch a card names that was cut from the session's chain and has no commit of its own yet
  (an implementer's, cut at the session's HEAD) makes the session's commits up to where it was
  cut read as that branch's until it commits or is deleted, fast-forward or not; after a rebase,
  a backup branch holding the old commits makes the rebased ones read as picked. Either way a
  commit is lost from the board only when no Stop came between it and the cut or the rebase: a
  Stop files what it finds and filing is never undone. No repair: a card's paths do not
  record which a merge put there. A card that gained them is put right with
  `claude-bp-plan update <card> --paths`.
- **`claude-bp adopt` no longer suggests `claudeMdExcludes` at all** (card 0132): it called the
  project's AGENTS.md, your ~/.claude/CLAUDE.md, `.cursorrules` and `.windsurfrules` rival files
  "concatenated into every session" and offered them, and a project CLAUDE.md it had told to trim,
  for exclusion. Claude Code loads AGENTS.md as the project's instructions since 2.1.277 and the
  exclude drops it: in a repository whose CLAUDE.md is `@AGENTS.md` it removed every rule.
  Claude Code 2.1.336 never loads `.cursorrules` or `.windsurfrules` on its own, so their
  exclude did nothing, or removed rules where an instruction file imported one. `claude-bp
  status` stops listing them under CONFLICTS. Nothing to repair: the plugin only printed advice.
- **The planner and the implementer run in a worktree of their own by their definition** (card
  0129, decision 0178): `isolation: worktree` in their frontmatter, which Claude Code 2.1.336 reads
  from a plugin agent and a call cannot turn off. Twelve writer agents sent without it on 02-03.12
  were pinned to the session's tree; one could not commit, one lost its work to a reboot.
- **The session integrates before the next role** (card 0129): the planner commits its tests and
  reports its branch and head; `founder-defaults` has the session merge the planner's branch as
  soon as it reports, before the review of its tests and the implementer, and the implementer's
  before sending the reviewer, and never pass these roles `cwd`.
- **A freeze follows its card across trees** (card 0129, decision 0178): `claude-bp freeze` and the
  Stop's card tests read this tree's freezes and, from any tree, those of the cards the session
  holds (`freeze.applying(ctx, session_id)`); the implementer's tree had shown "nothing is frozen
  in this tree". A freeze also ends when a merged branch holds its branch's tip and its tests
  (`freeze.merged`): a planner's branch never has a pull request of its own.
- **`planner.md`**: each `claude-bp-plan` write is a command of its own, or reads its body from a
  file (`--note - < <file>`): Claude Code refuses a line that chains git after the write or steps
  into another tree, and the write never ran. A frozen test's failure is read to be the criterion's assertion, not the
  test's own driver, fixture or path (card 0113's argv bug).
- **`independent-reviewer.md`**: runs the test files of each module the diff touches and those
  that import it, mutations where useful; the whole suite only on a release's final review. 12 of
  68 reviewers ran it, delta reviews included.
- **`implementer.md`**: before handing back, fix rounds included, it also runs the non-test checks
  the project's instructions name. This repository names `make lint slop shipped`
  (`.claude/rules/implementer-checks.md`).
- **`claude-bp status` and `claude-bp rules` print in full again** (card 0130, #480): card 0105
  removed `startup._bytes` and left two callers, so both ended in NameError wherever a session's
  start was in a transcript, from v2.29.0 on. The helper is back. A test now runs every read-only
  `claude-bp` subcommand (status, rules, spend, doctor --help, policy, settings, safetynet,
  freeze, statusline, adopt --dry-run) on a repository whose home holds a session's start, and
  fails on a traceback or a non-zero exit; no test had run status or rules on one.
- **The "GIT CANNOT SEE" item names the command that fixes it** (card 0131, decision 0179): where
  the rule hiding `.claude/claude-bestpractice/` is in the clone's `.git/info/exclude`, the item
  (session start once, `claude-bp status` until done) gives one `sed -i.bak` line that deletes that
  rule's line alone, by the file's absolute path, runnable from the main checkout and every worktree.
  fuddy's session was told only "fix the rule", wrote its own `cp … exclude.bak && sed …`, and was
  refused from both places.
- **The exclude file and its copy are no working tree's** (card 0131): a new
  `.git/info/exclude.bak` (`cp .git/info/exclude .git/info/exclude.bak`, a Write of it, the `.bak`
  the named `sed` leaves) was refused as the main checkout's from the main checkout and from a
  worktree, with remedies git cannot carry out. Only `info/exclude` and `info/exclude.*` are exempt;
  everything else in the git directory is refused as in 2.29.5.
- **A `.claude/` kept out of git as a whole is not asked to open** (card 0131): where a rule hides
  `.claude/` itself (Polyplastic_HR_AI: `/.claude/` beside `/AGENTS.md` and `/CLAUDE.md`, a shared
  origin), no start, status or `park` asks anyone to change it.
- **The compaction checkpoints are out of `git status`** (card 0131): `worktree.hide` writes
  `/.claude/claude-bestpractice/checkpoints/`, and repair 0077 adds it to an existing clone's
  `.git/info/exclude` (a git-dir file, nothing committed changes). Written to the main checkout and
  committed by nothing, they showed as untracked work, one `git add -A` from the founder's history.

## v2.29.5

- **The state gate reads each word where it acts** (card 0050, decision 0175): a guarded file
  glued to a long option (`git diff --output=.claude/claude-bestpractice/config.json`,
  `sort --output=…`) is refused as the spaced spelling is. A redirection on a `git -C <dir>` line
  is resolved from where the shell stands, so `git -C sub log > ../.claude/claude-bestpractice/config.json`
  goes. An `O` inside a value stuck to its option (`git log -SOME`, `-GOME`,
  `git commit -m'Our change'`) is no longer git's `-O` door (`shellcmd.STUCK_VALUES`);
  `git grep -Otouch` and `-nO` still are. `git -C .claude fetch` and `push` go; `pull`, `clean`
  and `checkout` from there stay refused.
- **A sibling under another `CLAUDE_CONFIG_DIR` is somebody** (card 0050): a session record keeps
  the config dir its hook ran with (`config_dir`), and its CLI is looked up in that dir's
  registry. Its tree is refused as "another session's worktree" while that registry lists its CLI
  under its conversation. A record from 2.29.4 or older is read as before, in the reader's own.
- **The doctor leaves Windows as it was** (card 0113): `hostos.remove_tree` is the one removal of
  a directory tree and takes what it protects with it (Windows: the read-only attribute git puts
  on each loose object; POSIX: a directory without write permission); a `shutil.rmtree`
  anywhere else under `plugin/` fails the suite. Every doctor run on Windows had left its
  `claude-bp-doctor-*` directory in %TEMP%. Each fixture repository now has a `.venv` of the
  doctor's own interpreter, and the fabricated-evidence check a `test_command` on it, so no check
  starts the `python3` on PATH: on Windows that is the Python install manager's alias, which
  installed a CPython into a fixture and registered it in the founder's HKCU and Start menu, and
  `py --version` then failed on it. Repair `0076-take-out-what-the-doctor-left` removes the
  `claude-bp-doctor-*` directories in the temp directory untouched for an hour and, on Windows,
  in HKCU only, each PEP 514 Python and Installed-apps entry whose path names one, and the
  Start-menu shortcuts into one.
- **A test run leaves no temp directory** (card 0126): every tree a test removes goes through
  `hostos.remove_tree`, and a `rmtree` anywhere in `tests/` but card 0113's own test fails the
  suite; the sandbox home `tests/helpers.py` makes per process goes when the process ends, and
  the tests that never removed theirs (`under_a_cli`, the listener and runner tests, the inbox's
  socket directory) do. The founder's %TEMP% held 22,613 `claude-bestpractice-test-*`, 182
  `-home-*` and 20 `-installer-*` from 28-29.11; measured on Linux, one sharded run left 51
  directories and now leaves at most one, a detached `claude-bp-report send` writing after its
  test. Repair `0076-take-out-what-the-doctor-left` (revision 2), on Windows, also removes the
  directories the tests made there untouched for an hour, by each `mkdtemp` prefix of 2.29.4.
  It puts the registry and Start menu right first, then removes folders for 8 s of each session
  start (`_TEMP_DIRS_BUDGET`; the hook is killed at 30 s) and stays pending until none is left.
- **`make manifests` passes on Claude Code 2.1.336 with `bin/` kept** (card 0127, decision 0177):
  2.1.336's `claude plugin validate` warns "bin: claude.ai refuses a plugin with files in its
  bin/ folder", and `--strict` failed check-fast, check and the pre-push on every branch.
  `tools/check_manifests.py` lets exactly that warning through (`ALLOWED_WARNING`, the whole
  `path: message` the CLI prints; its code is null), only when the target also passes
  `claude plugin validate` without `--strict`, and names it on the pass line. The same words as
  an error, a reworded warning, and any other warning still fail.

## v2.29.4

- **`founder-defaults`, delegation** (card 0118, decision 0172): work on the same card goes on in
  the agent that did it, through `SendMessage`; a different card gets a new agent, however
  related. The planner runs first on a bug whose cause the card does not name, or on a path the
  merge gate counts as risky (`mergecheck._RISKY_WORDS`, `_RISKY_NAMES`,
  `projectfiles.is_migration_path`), not on "any card past a small, clear change". The bullet
  that had the main session write a small change itself goes. On a card with no planner the
  implementer writes the failing test first, then the code; `implementer.md` says so too.
- **`founder-defaults`** (card 0116): before relying on Claude Code docs or settings, check the
  newest released version and read that version's docs, not the installed one's.
- **`web-researcher` lists the user-level Parallel tools** (`mcp__parallel__web_search`,
  `mcp__parallel__web_fetch`) beside the plugin's own: where the plugin's Parallel server is
  denied, 28 runs made 0 Parallel calls.
- **An implementer never pushes** (card 0121, decision 0173): `pre-tool` refuses a `git push`
  from a call whose `agent_type` is exactly `implementer` after its last `:` (or as a whole,
  with no `:`), read by the trunk rule's own push reader. The implementer commits on its branch
  and reports the branch and head; the session that started it merges that into its own branch and
  pushes once, where the pre-push hook runs the whole check. Implementers pushing after each round
  took 663 minutes in 44 push-only scripts and queued 13-28 minutes each.
- **A red release on main opens or updates an issue** (card 0122): a new `red` job in
  `release.yml` runs on a failed version, gates, suite or release job on main and opens
  "v<version>: the release failed" with each job's result and the run link, or comments on the
  open one of that title; the serial run reports the same way, on main only. v2.28.0-v2.29.1
  failed for about 26 hours unseen.
- **check-fast runs the strict manifests check** (card 0123): PR #476 passed the pre-push
  check-fast with a type error in `plugin/hooks/bestpractice.ts`, which only
  `claude plugin validate --strict` typechecks. Without `claude` on PATH it says "not checked".
- **A pull request is recorded as GitHub has it** (card 0124, decision 0174): a `--head` on
  `gh pr create` is read in any shell shape, so `(cd <tree> && gh pr create --head …)` is no
  longer filed under the session's branch and settled merged by the trunk (#477). After
  reconciling, the Stop asks `gh pr view <n>` about one open numbered record, the one asked
  longest ago; only MERGED settles it. Repair 0075 reopens, under GitHub's head, a record kept as
  merged that GitHub lists open.

## v2.29.3

- **A Poll right after an empty Poll is refused once** (card 0119, decision 0171): in Claude Code
  2.1.334 a Poll answers `(no pending events)` at once while anything is held for the end of the
  turn, and every Poll after it does the same; one session called it 121 times in a row, five in
  six seconds at 508k of context. The hooks module now answers the second with an error saying
  the turn must end, without calling Claude Code. Any other tool call of that loop, a new turn,
  or the refusal itself lets the next Poll through.

## v2.29.2

v2.29.1 was merged and served but got no tag: the release's `make doctor` failed three checks, and
one suite part failed a test that git 2.56 made racy (card 0117).

- **The doctor gives the Stop gate a suite to run.** Since v2.29.0 (card 0104, decision 0163) a
  finish with no runner and no `test_command` is unverified and refuses nothing, and the doctor's
  repositories had neither: "evidence-gate blocks an unverified finish", "rejects a stale
  artifact" and "every refusal leaves a command that runs" provoked no refusal, on every machine.
  Each now commits one `unittest` test and `test_command`: a failing suite is refused and a
  passing one is accepted verified. "rejects a stale artifact" goes: no report on the disk is read
  as a run any more, which "a fabricated test artifact is refused" already proves. Only v2.29.1
  failed on the doctor: v2.28.0 does not contain 5dda6bd, and its release run (46658630304) and
  v2.29.0's (46889690092) failed at the Python 3.9 setup on Ubuntu 26.04 before the doctor ran;
  v2.29.0 would have failed on it.
- **`make check-fast`, the pre-push gate, runs the doctor** (`make doctor`, 16 s on a 24-thread
  machine): nothing else before a merge ran it, so v2.29.1 merged with it red.
- **A test's half-made worktree is locked as git leaves it.** `test_a_tree_git_will_not_make_is_
  refused_in_gits_words` built the entry without `locked`, so it was prunable, and git 2.56's
  `git maintenance run --auto`, started in the background by the fixture's own commit, pruned it
  on a loaded runner before the hook ran: the tree was made, exit 0. It uses
  `a_tree_halfway_made` now. Nothing in the plugin changes; a real `git worktree add` locks its
  entry "initializing" until it is done, which maintenance never prunes.

## v2.29.1

v2.29.0 was merged and served but got no tag: `ubuntu-latest` had moved to 26.04, with no Python
3.9 for the release workflow to set up.

- **The Python floor is 3.10, one number** (card 0111, decision 0170): Ubuntu 26.04, now
  `ubuntu-latest`, has no 3.9, and every release shard failed to set it up. `MIN_PYTHON` is held
  by tests to the workflows, `install.sh` and the READMEs. Below it every hook says so in one
  line and lets the call through except `worktree-create`, which exits 2 with the reason (0104),
  instead of `pre-tool` refusing every call on a syntax error.
  Below `SUPPORTED_FROM` (3.11, python.org's oldest) SessionStart tells the session how to
  raise the project's Python. The stdlib lint's own 3.9 module list goes.
- **`founder-defaults`**: briefs to subagents and their reports are written in English; the main
  session answers the founder in the founder's language.
- **A comment corrected** (card 0114): the hooks module said `CLAUDE_CODE_SUBAGENT_MODEL` does not
  move an unnamed built-in agent. It moves a general-purpose one; Explore and Plan stay on the
  parent's model. A model the call names outranks both, and the hooks module names one.

## v2.29.0

Stabilization: less context, faster checks, the same gates. Each pull request of the chain adds
its items below; the founder merges the chain whole.

- **Decision records leave the rules Claude Code auto-loads** (card 0101, decision 0160): they live
  in `.claude/decisions/`, and every reader still reads `.claude/rules/decisions/`. Reading
  `plugin/bin/pre-tool` loaded 55 records, about 33k tokens. The index stays in the rules. The
  independent reviewer's brief names the number and title of each record whose `paths:` cover a
  changed file (`mergecheck._decisions_on`). Nothing rewrites the founder's files: while a tree
  still holds records there, its session start names the exact move (`mkdir -p .claude/decisions
  && git mv .claude/rules/decisions/* .claude/decisions/ && claude-bp-knowledge index`), to run in
  the session's own tree and commit in its next pull request. `claude-bp-knowledge
  validate` refuses a record under `.claude/rules/decisions/`, and `claude-bp rules` no longer
  exempts the records.
- **A session start says only what changes the work**: the board, its mode, a config or settings
  file that does not parse, its own card back, what only the founder can settle (once per clone),
  the tree it must work in, the reload advice, and RESTORED. Everything else (sweeps, branches
  nobody comes back to, what an upgrade repaired, the safety net, spend) is kept for
  `claude-bp status` under HOUSEKEEPING
  (`board.keep_for_status`). No notices in turns, no "N left off" line.
- **RESTORED lists paths only**, 15 at most, plus a count of the rest; no blob hashes.
- **A review counts by the diff its verdict names** (card 0102, decision 0161): the reviewer's brief
  names the current diff, and its verdict ends `VERDICT: N blocking on <id>`. The merge counts a
  clean verdict only on the diff it takes; a blocking one holds a fix committed after it until a
  verdict names the fix, or the founder's `+merge`. A plan or design review names no diff and
  counts for nothing, and a start is no longer a review. A reviewer spawned from a script is
  heard by its own id, and each round is kept. Each round after the first is a new reviewer on
  what changed (decision 0169); the same one answers only about the verdict it just gave.
  A record kept before is read as it stands: a branch reviewed before asks one more round.
- **An agent's brief leaves out the founder's messages of two words or fewer** («статус», «+merge»,
  «ок»). The record keeps them, and `+merge`, `+migration` and `+release` still count for the gates.
- **Cut** (card 0105, decision 0164): the map handed to each subagent's task and its cache
  (repair 0074); the skill packs, `curated`, `claude-bp skills` and the skill counting, about
  1,110 always-on tokens in every session (the plugin uninstalls `curated` where it installed it,
  Claude Code removes the packs at the next start); `review-commit` (repair 0073 removes the
  reports git does not track and the board items it opened; a repair deletes nothing committed). `landing-not-slop` stays, installed on request:
  `claude plugin install landing-not-slop@claude-bestpractice`.
- **One hook process per batch of edits, not three per edit**: the project's linter reads the
  lines `git diff -U0 HEAD` shows changed in each file the batch wrote, and the whole of a file
  git does not track yet (decision 0112 revised).
- **Peer notices about one pair of sessions come as one message naming every file** (cards 0075,
  0080), once no file has joined for 30 s.
- **The independent reviewer may name a simpler change**, worth fixing and never blocking, only
  with the lines it deletes.

- **A fake value in a test is written by marking its line `# gitleaks:allow`** (#458, cards 0063
  and 0069, decision 0142), and the credential refusal says so. The write gate (`find`,
  `locate`) does not refuse a marked line, as gitleaks does not; `scrub` takes its key out all
  the same, and a web search or fetch is refused whatever marks it (`search.secrets_in` calls
  `find(..., honour_mark=False)`). A URL's host ends at `?`, `#` and `\` too, so a `.localhost`
  name in a query no longer lets a password through. #462's
  list of hosts reserved for documentation is not taken: the mark covers it. Card 0103 takes this
  from #462 without that pull request's freeze. Five credential refusals the replay found, and three
  writes of `tests/test_gitpolicy.py`, are right ones, accepted in `tools/replay-accepted.json`.
- **`claude-bp verify` answers a failed pre-push run** (#459, card 0064, decision 0063): with no red
  record, a run that failed on this branch with nothing passed since (`evidence.failed_run`) is
  made again, and its pass answers it. Verify exits 1 while that run still stands. The FAILED
  sentence of `unproven` names `claude-bp verify`, then the next Stop and `git push`, and says a
  run in the session's own shell is not one. A red record another branch left in the tree hides
  no failed run of this one: verify still answers it, and a pass here is this branch's green.
  A pass clears only this branch's red record (`clear_red`), and a rerun failing over another
  branch's record leaves that record as it was (decision 0064). A record with no branch is read as
  the asking branch's everywhere (`_on_this_branch`). No repair: run records keep their shape.
- **A message opens no card, and an unproven Stop writes nothing** (card 0104, decision 0163).
  A card appears at the first write (`claim_for`) or at the finish; nothing is withdrawn.
  No «Finished without proof» attempt, `unverified.jsonl` or `unverified-*` board item.
  `claude-bp-ship --pr` asks only what the merge asks of tests: a green on the head.
- **No report on the disk is read as a run** (card 0104): `artifact_globs` and the junit
  demand are gone. No runner and no command: unverified, one line naming `test_command`. A suite
  longer than the hook: unverified, nothing recorded; `git push` or `claude-bp verify` greens it.
- **Decision drafts are gone** (card 0104): `claude-bp-decide`, its inbox and the Stop's harvest.
- **Repair 0072** deletes the uncommitted «Finished without proof» attempts in every tree,
  `unverified.jsonl`, `decision-inbox.jsonl`, `unverified-*` items and `artifact_globs`. A
  committed one stays and is no longer read. Repairs 0008, 0010, 0039 and 0045 are deleted.
- **A frozen test is judged by the review of its diff, not refused at write** (card 0106, decision
  0165). `claude-bp freeze` still runs the tests, refuses ones that pass, and keeps each one's
  blob. Gone: the write refusal, `+refreeze`, `--lift`, `--restore`, the amend window, the walk
  of helpers a test reaches, and the Stop's verdict over a moved freeze. At the merge, at any size,
  an `independent-reviewer` is needed when the diff changes or deletes a test the merge-base had,
  holds a frozen test other than by its blob or not at all (deleted, renamed), touches a runner's
  file by its name (`conftest.py`, `pytest.toml`, `vite.config.*`, `.mocharc*`, …), or moves a
  runner's section (`pyproject.toml`, `setup.cfg`; `package.json` jest, mocha and `test*` scripts). Its brief carries the
  command that shows those changes and asks whether a test is weakened; a weakened test is a
  blocking finding. `claude-bp freeze` refuses on a detached HEAD, and on the trunk under
  `protect_trunk`. A freeze lives until its pull request is settled merged, here or on GitHub's
  page (`pullrequest.settle`); withdrawing its card ends it. Cost: before the merge, the Stop counts green on a weakened test. No repair: a
  lifted freeze is skipped where it is read. Repairs 0060, 0063, 0067 and 0069 are deleted.
- **The state gate lets a plain read through** (card 0107, decision 0166): `du`, `find` with no
  `-delete`, `-exec*`, `-ok*`, `-fprint*` or `-fls`, and `sed` with no `-i` (`-ni`, `-i.bak` and
  `--in-place` and its prefixes `--in`, `--i` included) and no `w` or `e` in its script, nor a
  script file (`-f`, `-nf`). The replay's state-gate refusals go from 12 to the 4 that run
  `python3` or a `for` over the state.
- **The cycle detector is gone** (card 0107): `loop_detect`, `evidence.detect_loop` and the call
  history `pre-tool` kept for it. An old config.json holding `loop_detect` loads with no complaint
  and is left as it is.
- **A crash already filed is a `+1` on its issue** (card 0107): the issue body names the report's
  signature, and `claude-bp-report send` comments `+1, version X` on an open issue with it rather
  than filing another. A refusal a session reported is filed as before.
- **`make refusals` counts each gate's refusals** (card 0108): over two weeks of this machine's
  sessions, per rule, the share where the session retried the same call and the share where the
  founder spoke next (`tools/refusals.py`, in no check). The defect reports undercount wrong
  refusals: `loop_detect` refused 355 calls wrongly and was the subject of no issue.
- **A step into the shared checkout from a linked tree stays refused** (card 0108, decision 0167):
  Claude Code puts the shell back only when the main checkout is outside every working directory
  of the session, and `additionalDirectories` usually holds it.
- **Release fixes** (v2.29.0, the chain's reviews): the state gate reads `sed`'s long options by
  any prefix GNU takes (`--expr`, `--fil`) and skips the number after `--line-length`; an edit's
  lines are the diff's hunks whatever `diff.interHunkContext` joins; `drop_untracked` counts
  the lines git prints; a signal that ends `claude-bp verify` while its suite is being
  started still ends the suite. Decision 0164's number for the freeze is 0165, and the cuts'
  repairs are 0073 and 0074.
- **No repair rewrites the founder's `config.json` to drop a key** (final review): the keys of
  cut features (`artifact_globs`, `witness_timeout_seconds`, the switches of decisions 0143–0145)
  are `config.RETIRED_KEYS`, read past in silence; repairs 0004 and 0006 go, and 0064, 0065, 0066 and
  0072 leave the file as it is. The shared repair test commits a config holding them.
  `check_slop` fails when `git ls-files` does.
- **A frozen test is held whichever branch its tree moves to** (YooKassa, card 0023): a merge
  that changes a test any live freeze of the clone holds, to other than its blob, needs the
  review, and so does one whose commits delete or rename a frozen test; a merged branch lets
  its freeze go only where it holds the frozen tests, so a branch deleted first keeps it.
- **A fix of a fix is a `cascade`**: `independent-reviewer` marks a blocking finding in a change
  that itself fixed an earlier finding `cascade`, and names what to delete or the simpler design,
  with line numbers, instead of a patch.
- **`rm` reads its operands as the shell does** (card 0109, follow-up 0110): `rm -f '<dir>'/x` was read off the
  text with quoted spans blanked as `/x`, and `'/tmp/x'/'y'` as `/`, refused as a parent of the
  plugin's state. `unlink`, `shred` and `truncate` with it; `sed -i` and `mkdir` were right.
- **Timing asserts that failed under load**: in-process bounds count process time; the redaction
  gate's wall-clock bound goes (the scan is bounded in process); the grace test counts the gate's
  `time.sleep` calls; the dead-holder lock test waits up to 60 s and asserts 10.
- **A quoted redirect target is read as the shell reads it**: `> 'dir'/'f'.txt` was scanned with
  its quoted spans blanked, left `/`, and was refused as a parent of the plugin's state (2.28.0
  refused a drill whose output went to the scratchpad). The state is still refused, quoted or not.
- **A repair lives 30 days** (decision 0168): then one that touches Tier B alone goes with its
  tests. Eleven went (0007, 0009, 0016, 0018, 0024, 0028, 0029, 0035, 0036, 0042, 0043), and
  `inbox.drop_unread_boxes` with them. A clone whose last repair ran before
  `migrate.RESET_BEFORE` loses at its next start what those repairs fixed (crash records, old
  tokens, greens) and nothing else; a stranded reindex carry is put back: the founder's words, sessions and
  the pull-request log stay.
  `test_upgrade_compat` dates an old tag's repairs to its release and expects the reset.
- **A general-purpose agent that names no model runs on Sonnet**, as Explore does (decision
  0153). `founder-defaults` says who writes what: related work goes on in the same agent, a
  branch's commits are its implementer's, the first review is fresh and the next ones read only
  what changed, and a finding blocks only with a concrete failure scenario.
- **The pull-request hand-off is one instruction** (card 0081): clear the items that are the
  session's, then report the rest to the founder and stop. `NARROW_RUN_SHORTFALL` lives in
  `testcount`, read by both checks (card 0077), and `make help` gives check-fast's real time.

## v2.28.0

- **A Stop over uncommitted work runs the card's tests, not the whole suite** (card 0067, decision
  0159): the acceptance tests frozen for any card of the tree and the test files changed since the
  baseline that are still on disk, less `witness_exclude` and what git ignores
  (`evidence.the_cards_tests`), handed to the gate's own pytest (`evidence.verify(..., only=)`).
  The session reads "ran the card's tests (N test(s)); the whole suite runs at the Stop after a
  commit, and at push." Such a run writes no green, red, run or cut-short record, the founder
  writing during it included; a red one still refuses the turn. Held to what those files declare
  (a skip mark or a deleted declaration finishes UNVERIFIED), never to the overcount ceiling. The
  whole suite still runs over a clean tree, on a hand-off, at push, in `claude-bp verify`, with a
  red record of this branch, after a conftest, test support file, runner file, `pyproject.toml`,
  `setup.cfg`, `tox.ini`, `uv.lock` or `poetry.lock` changed, where a changed file lies in a suite
  none of the card's tests is in, and wherever go,
  jest, vitest, cargo or the project's command answers instead of the gate's pytest.
- **The gate's pytest keeps the project's `-n`/`--numprocesses`, `--maxprocesses` and `--dist`**
  from `addopts`, `auto` or more than `witness_cpus` held to `witness_cpus`, only where the tests'
  interpreter imports xdist; the rest of `addopts` is still blanked. The second run of 0034
  (`--lf`) runs without them.
- **A full run over a clean tree past 300 CPU-seconds files one "Test diet" card** per step (300,
  600, 1200, ...), never again for that step once done or withdrawn (`safetynet.test_diet`): the
  total, the heaviest files first, and `-n` where the project declares none. CPU read through
  `hostos.children_cpu_seconds`; nothing on Windows.
- **A red run of the gate's pytest names every file it failed in**, read off its report
  (`-o junit_family=xunit1` gives each case its `file=`, `--rootdir` names it from the tree), not
  only those in the 25-line tail; `failing_files` keeps them all.
- The planner writes each card's tests at the cheapest level where the criterion shows, at most one
  through the outer boundary, in a new file. `make check-fast` runs the suite once, on Python 3.9
  through uv; the release workflow runs 3.9 throughout.
- **A project's pytest config in `pyproject.toml` is read on Python 3.9 and 3.10 too**
  (`testcount.pytest_section`, by the plugin's own `manifests.toml` where there is no `tomllib`):
  its `python_files` and its `-n` went unread there. A freeze's stamp still hashes the file whole
  below 3.11 (decision 0135). The suite's own tests that assumed 3.11 now run on 3.9: unittest's
  older `-v` line, `itertools.pairwise`, a relocated interpreter started under another name.
- No repair: no state on disk changes shape. Old green records came from full runs and stand; the
  diet card is filed by the first full run after the upgrade.

## v2.27.2

- **A freeze holds what its tests reach, not the test directory** (#455): `claude-bp freeze A
  tests/test_a1.py …` froze every helper in a test directory changed since the baseline, card B's
  untracked helper being written beside them and a closed card's among them, and refused writes to
  both as "frozen for card A". Now the frozen set is the tests, the helpers and fixtures they import
  or name, transitively (Python by `ast`, other languages by their quoted paths), the conftests pytest
  loads for them, and the runner files: `freeze.reached`. An imported helper is held whether or not it
  changed since the baseline. The command lists every file under "helpers and fixtures they reach".
- **A reference is resolved where the code would open it**: a path from the test's directory and each
  one above it up to the root, a bare file name beside the test or in its `fixtures`/`testdata`; a
  path matched by its suffix anywhere held card B's `tests/b/fixtures/data.json` for card A again.
  Also reached: TypeScript and JavaScript imports through `tsconfig`/`jsconfig` `paths`/`baseUrl`
  and jest's `moduleNameMapper` in `package.json`, else as a path; bare names in `pytest_plugins` and
  `import_module('x')`; Python paths built from `__file__` or from a root another test file binds
  (`from helpers import REPO_ROOT`), evaluated statically: every file the imports reach is read
  afresh each pass against the last until a pass changes nothing, so order, depth and cycles do not
  change what is held; a name keeps each static path it may hold under `try` or `if`
  (`except ImportError: ROOT = None`), and an unconditional module-level import or assignment
  replaces it; a test file a frozen test imports (`from test_base import Base`) where it lies in a
  test directory or beside a frozen test, never product code shaped like one (`testcount.py`). Held
  by convention: a test's
  jest or syrupy snapshots, Go's `testdata/`, `.golden` files named for it; what a test lists of a
  static directory. A loader joining a run-time name onto a directory (`FIX / name`) holds only the
  files there a reached file spells by name or stem; no directory or tree is held whole. The
  refusal says what is held.
- Repair 0069 recomputes standing freezes with the same rule and lets go of what it does not hold; a
  freeze with any held file moved is left as it stands. A test pins the only callers of the
  test-directory check.

## v2.27.1

- **A word of a shell line or a tool's path that can be no file's name never crashes a gate**
  (#452): `grep -rn x <5,000 characters>` failed `pre-tool` closed on ENAMETOOLONG. Every
  `is_file`/`is_dir`/`exists`/`is_symlink`/`resolve`/`realpath` under `plugin/` goes through
  `hostos`, which answers "no such file", and a test fails on the raw call anywhere else; a NUL
  in a tool's path is no path to git either.
- **`+refreeze` sent while the session works lifts the freeze** (#453), on the write to the test and
  by `claude-bp freeze --lift`, read back from the chat's transcript as `+merge` is: every gate
  waits for the founder's word one way (`founder.awaited_word`), and the words are one list. The
  freeze's refusal says a word sent mid-turn counts. The command itself reads no transcript: its
  environment (`CLAUDE_CONFIG_DIR`, `CLAUDE_CODE_SESSION_ID`) is the session's, and a transcript a
  session wrote there was recorded as the founder's `+merge` and `+release`. `pre-tool` reads the
  word back, from the transcript its event names, on the Bash call that runs `claude-bp freeze`.
- **Text beside a tool's result is never the founder's word**: a `+merge` there was read as one.
- The hooks module's Explore rule survives a spawn event with no `provider` (an older Claude Code): it
  reads it optionally rather than throwing and losing the floor and the map with it.

## v2.27.0

Measured on this machine's chats: agents were most of the spend, and three causes the skill only
advised against: Explore inheriting Opus, roles growing to 563k of context under the session's 600k,
and whole re-reviews of the same pull request. Each is now a mechanism, checked live.

- **An Explore that names no model runs on Sonnet** (decision 0153): set by the hooks module, nested
  Explore included; a model named on the call is kept and `subagent_min_model` still lifts it. Only
  the built-in one: an `Explore` the founder defined in `.claude/agents` keeps its own model.
- **Each role compacts at its own ceiling**: planner, implementer and reviewer at 300k,
  web-researcher at 200k, instead of inheriting the session's 600k.
- **The implementer runs the tests its files reach**; the integrating session runs the full check
  once.
- **Every agent, nested ones too, is told in one line when and to whom to delegate**, inside the
  brief's existing budget.
- **A re-review after a returned review reads only what changed** (decision 0154, card 0036), handed
  the earlier findings; a large delta or a new risky area still gets a whole review. Verdicts keep
  their findings, credentials scrubbed, up to 5,000 characters; one cut there gets a whole review.
  The brief's review section has its own 3,000 characters beside the founder's words and the card,
  hands findings past that as a file, and gives a command that lists the pull request's files
  itself, whatever their count; the merge refusal says how to ask for the delta.
- **`make check-fast` runs the hooks module's tests** (`test-mod`, `claude plugin test plugin`).

## v2.26.1

The release workflow runs the suite on Python 3.11; every local run was on 3.13, so v2.24.0, v2.25.0
and v2.26.0 shipped through the marketplace but cut no tag. This is the first tag since v2.23.6 and
carries them.

- **`claude-bp freeze <card> --refactor <tests>` works below Python 3.12**: argparse there left a test
  named after the option unread and refused the command; such words now join the tests.
- **A Python migration too deep for the interpreter's parser is read by its quotes**, never passed:
  below 3.12, 1,500 `+` in a row made `ast.parse` give up and a `DROP TABLE` in it went unseen.
- **`git pull --negotiation-restrict` and `--negotiation-include` take a value**, as newer git lists;
  the test holds the plugin's list to every option the local git lists, older or newer.
- **`make check-fast` runs the suite again on the release's Python** (`test-release-python`, read
  off `release.yml`, through uv), so a release is not the first place an older Python runs it.

## v2.26.0

Issues #436–#449, each fixed at its cause, with the sibling sites of that cause and a check that
keeps the class from coming back.

- **What a gate reads is read in one pass under one budget** (#437, decision 0146): `${…}`, `$((…))`, quotes and heredoc expansions are read by the shell reader at the depth they stand at, so a line nested past `shellcmd.MAX_DEPTH` (16) is unreadable in linear time instead of crashing `pre-tool` with `RecursionError` or outrunning its hook (20 levels of `${a:-$(…)}` took 14 s); `uv run`×600, a self-calling gh alias, a 1,500-term SQL concatenation, a 3,000-deep search query, deep hook JSON and a 1,100-group rule glob no longer crash or hang; a guarded state file spelled in a line too deep to read is taken as written; one `shellcmd.program_name` reads `C:\…\gh.exe` as `gh` everywhere. A test sweeps the code for any recursion not listed with its bound.
- **Windows is answered in one module** (#439, #442, #443, decision 0147): `hostos` retries a replace or unlink a reader holds, reads `EACCES` on a lock as busy, is the one pid probe (`os.kill` never runs there; a record whose own CLI was resolved is reaped by its pid, and the doctor's ghost checks pass; a session whose CLI Windows cannot name without `/proc` is still cleared by the heartbeat ceiling), and gives the doctor a sandbox Windows can run in (15 of 36 checks had failed); an ast sweep refuses the old patterns anywhere else. A Windows job runs the relevant tests in CI.
- **A defect report publishes no path** (#440, #436, #437): Windows drive, UNC, escaped and quoted paths, the home in every separator form, the login and session ids are scrubbed from every field of the title and body (an unquoted path with a space in its last part may leave the word after the space); `claude-bp-report defect` takes its text on stdin from one quoted-heredoc instruction every refusal quotes, so a report keeps the code it describes; only an installed release files a crash on its own, a checkout records it locally as `+checkout`. #436's own false refusal was gone in 2.25.0 (decision 0142) and is now pinned by tests.
- **A freeze is per tree and card** (#438, #445, decision 0148, repair 0067): parallel planners in one tree freeze their own cards' tests side by side; an acceptance test belongs to one card, shared helpers are re-stamped while no product code exists; `+refreeze` lifts only the cards holding the file written and says which; `--lift <card>`; the freeze and `show` list every file held; a freeze a session still on 2.25.0 writes after the upgrade is read as its card's. #444's sequence, tests amended after a review before any code, is pinned without the word (decision 0126).
- **Harness text is never the founder's words** (#441, decision 0149, repair 0068): a known harness block anywhere, and a tag only shaped like one (`<browser_instruction>` from Claude in Chrome among them) where it opens or closes a message, is taken off the task, a card's title, the kept words and decision drafts by one reader; nothing inside a paste is touched, and the founder's own prompt XML in a sentence stays; a closing tag with attributes closes; the stored statements, cards, words and drafts it polluted are repaired.
- **A card's body is its spec** (#447, #446, decision 0150): the planner writes it with `claude-bp-plan update <card> --note -` from stdin, every brief names `claude-bp-plan show <id>`, and no definition points at a spec file or the ledger folder; planner and implementer are shown the LSP call by its input and report the calls they made; a test holds every definition to the tools, commands and flags it actually has.
- **An edit is linted when its batch has resolved** (#448, decision 0151): a script's batch `edit` no longer reports F401/F821/E501 for names or lines a later pair supplies; a new `PostToolBatch` entry (12 of 12) lints each file once, on the lines the batch wrote.
- **A moved upstream comes in as one pull request** (#449, decision 0152): security-and-hardening, aso, expo-upgrade and customer-research refreshed; the weekly job rebuilds moved copies into one pull request it never merges, puts back and names a copy it fails to rebuild, and pushes nothing when the tool breaks; `vendor_skill.py` refuses a link that leaves the upstream's clone; expo-upgrade keeps the project's own `npx expo` where upstream moved to `npx --yes @expo/agent-cli@latest`, and no shipped skill runs a package fetched at run time unasked.
- **The doctor's and the suite's sandbox is built up, never filtered down** (decision 0147): the founder's `GIT_DIR`, `GIT_INDEX_FILE`, `GH_CONFIG_DIR` or any variable a program does not need to start no longer reaches the gates under test.
- **The merge gate sees a substitution bash runs inside single quotes in `${…}`** (`"${x:-'$(gh pr merge 5)'}"`, heredocs, subscripts, offsets), checked against bash on generated lines.

## v2.25.0

The wrong refusals and wrong reports filed in one day from several projects (#417, #420–#434),
the ones this release's own session met, and what keeps the next ones from shipping.
### Cut to what is measured right (decisions 0141–0145)
- **A gate refuses only what it was measured to be right about** (decision 0145, repair 0066): of about 2,049 refusals in 30 days, about 150 were right. A write or a git command with no card is put on one by the gate and goes, one line saying which; a new file a scoped rule governs is told the rule in one line instead of being refused; a spawn naming no model, a role on another model or effort, the fan-out ceilings, the search routing (WebSearch to Parallel, Exa held back), the commit subject convention and the database another session uses refuse nothing, and their keys go from `config.json`; the same-call refusal (`max_repeat_signature`) is gone with its key, and the cycle detector (`loop_detect`) stays; a merge line whose status is another command's (`| tail`, `; gh pr view`) goes and is finished on GitHub's word; from the main checkout `git worktree add`/`lock`/`prune` and `git fetch` go; another tree is refused only while a CLI still runs its occupant's conversation; a removal that does more besides runs as written unless it leaves this shell in the tree.
- **The state gate guards what grants, by its path** (card 0045, decision 0141): only the files whose write or deletion would let a session skip a check are guarded, each named with its reason; a Write is refused at their resolved path and a Bash word where it resolves to one from where it runs, outside a short read list. `.git/claude-bestpractice` from a linked tree, where it names nothing, is no longer refused (199 of 3,000 random lines were), nor is deleting the failing-suite record, attempts or logs, which only makes a gate run again; the brace engine and the name rules are gone.
- **The gate's bookkeeping is the plugin's own folder, and a tree is what git lists** (card 0048): a write under `.claude/` outside `.claude/claude-bestpractice/` (a skill, a setting, a rule) is owed a card like any other, and `EnterWorktree` into a directory named `<repo>-<slug>` beside the repository is no longer approved by its name; a tree git lists for this clone still is.
- **What nobody acted on is cut, each gate reads its own fact, and decision numbers come from one counter** (decision 0143): the inferred stage, its ratchet, `stage_override` and the board's stage line are gone, so the migration and `+release` gates apply in every repository and the clean-checkout re-run (`clean_rerun`) is gone, left to the pull request's CI; the safety net files a card where what it guards is in the repository; the skill check, its cards and its notices, the spend fuse and `spend --fuse`, the AUTO MODE REFUSED notice with its `permission-denied` hook, the dead-allow-rules and checkbox-document notices are gone; GIT CANNOT SEE is said once per clone; decision and attempt numbers come from a counter in the git common dir seeded from every tree and the trunk, and `claude-bp-knowledge decision "<title>"` writes one. Repair 0064 removes what the cut features left: Tier B files, stage markers, the two config keys, the skill check's cards.
- **The Stop gate and the merge refuse only what was right when measured** (cut/stop-and-merge, decision 0144): no Stop refusal for a new dependency (one line, once), scope drift or work no card names (the files go on the session's card and the turn ends), a turn that ended on a refusal, or "merge it now"; a runner missing from the committed checkout is unverified, not red; a merge, its hand-off and the status line list one thing each of the suite on the head, the word against the diff, `+migration`, the reviewer and CI files, and nothing of red records, UNVERIFIED finishes, review findings, migration numbers, GitHub or the base; the commit review reads product code only and has no secret class (repair 0065).
- **One model of a shell line** (`shellcmd.parse`, card 0045, decision 0139): one reader of a line as bash's parser reads it hands every gate the same words, redirections, heredocs and lines run inside, a shell's `-c` line and a document a shell reads judged where they run (the state gate's parts are superseded by decision 0141); one reader list with its doors (`tree -o`, `rg --pre`, `git grep -O` do more than read; `sed -n …p` and `awk '$1 > 5'` read, by their own script grammar), one wrapper stripper (`exec`/`setsid`/`ionice` before a trunk push, `sudo git merge`), staging asked of `git add --dry-run`, gh aliases expanded before a merge, `git worktree remove /x 2>&1` alone, and no commit or credential rule in a repository the session does not work in.
- **A test is what a runner collects by its default naming, asked of one classifier** (card 0047, decision 0140): `testcount.a_test_path` answers for the count, the freeze, the review, the merge's route, the safety net, onboarding, the evidence gate and the credential scan, from each runner's default naming on whole path components and the tree's pytest `python_files`, held to pytest, unittest and `node --test` on generated names; five example lists are gone, so `spec/…_spec.rb` and `FooTest.java` are tests to every gate, `config/latest.py` to none, and a `check_*.py` suite is a suite. Freezes standing at the upgrade have those tests taken out of their product snapshot (repair 0063).
- **A gate switch is read as a grant is** (card 0038, decision 0131): a question, a negation, code, a paste, a quoted line or prose that names `enabled off` no longer switches anything; the switch has to be a clause of the founder's own, and the unspent switches the old reader recorded are forgotten (repair 0059).
- **A run's outcome is read from its runner's own summary, and a freeze reads runner config by its grammar** (card 0044, decision 0135): an exit-0 run that logged "gave up after 3 errors" before "50 passed" is no longer refused as 3 failures, and output with no runner's summary is outcome unknown (unverified, never green); a `[tool]` table or dotted key that deselects a frozen test in `pyproject.toml` is seen, a comment or reordered key inside the section is not, `vite.config.*` is frozen, and the freezes standing at the upgrade are re-stamped (repair 0060).
- **The trunk is the branch git names, asked in one place** (card 0040, decision 0137): `gitctx.trunk` reads `origin/HEAD`, then `init.defaultBranch` and a tracked local branch, and only then the one of `main`/`master` held; the seven readers and their four name lists are gone, so a `develop` trunk with no `origin/HEAD` no longer gives a re-adopted session HEAD as its baseline, `git merge alice/main` and `git rebase upstream/main` ask for a card, `git pull origin feat/x` is read as the merge it is, and a push refuses the trunk rather than every branch called `master` or `develop`.
- **A tree's ignored files go with it only where their tool marked them as made again** (`CACHEDIR.TAG`, `pyvenv.cfg`, `node_modules` beside `package.json`, bytecode alone in `__pycache__`, `.egg-info` with `PKG-INFO`), never by folder name: `exports/target/photo1.png` was counted as cache and deleted with its tree; untagged `build/`, `dist/` and logs now keep it (decision 0132, card 0039).
- **One rule says a path belongs to a card** (`plan.covers`: the file or what a named folder holds, component by component, `./` and a trailing `/` read as a path reads them), used by the delivery that closes a card, the idle sweep, the commit claim check and the exempt paths: a card of `src` touched at `src/app.py` was swept back as idle, and a card of `x.py` covered `src/box.py` in drift (card 0041).
- **The shell models are checked against bash itself** (`tests/test_parsers_agree_with_bash.py`, card 0037): seeded random lines for word splitting and quotes, `$'…'`, heredocs, substitutions, braces and `..` paths, compared with what bash does; a substitution after `$'…\'…'` is no longer missed by the merge gate.
- **A migration is read by the grammar of its text** (card 0042, decision 0133): SQL is lexed as Postgres lexes it and Python's literals by Python's own parser, so `ALTER TABLE public.users DROP email` and `DROP MATERIALIZED VIEW` are refused, a WHERE inside a comment guards nothing, a literal in two pieces is one statement, a trigger function's TRUNCATE is not run, and an Edit or a merge is judged by what it adds to the file.
- **A merge's review route is read off what its files are** (card 0043, decision 0133): generated means `.gitattributes` or the file's own header says so, not a directory named `gen/` or `build/`; prose by extension; every `conftest.py` decides green; risky paths match whole words, `security`, `session`, `middleware` and `wallet` added; a reviewer's verdict counts only on a line of its own, outside a quote or a fenced draft.
- **A session's CLI is the one Claude Code names** (decision 0134): `CLAUDE_PID` on the hook, never a process's name, so a CLI started by its real path and a `claude -p` under a chat are told right and an `exec -a claude` wrapper is no CLI; Claude Code's registry (`~/.claude/sessions/<pid>.json`) says which conversation a CLI holds at every gate, and `claude-bp doctor` checks its fields.
- **What a rule judges is read off its source** (card 0048, decision 0136): a dependency is a name its manifest lists by that manifest's grammar (`pinstripe-css` "not paypal-related" was revenue for good), the safety net reads the same names; a TODO note is adopted only where a transcript records the Write that created it (a committed, hand-kept `docs/TODO-launch-checklist.md` was rewritten to a pointer); a database is any key's Postgres URL in `.env.development.local`, `.env.local`, `.env.development` or `.env`, renamed in the tree under its own key, and a tree reading one the plugin did not derive is said not isolated; a branch the plugin makes is `work/<topic>` ("Add tests for the bug report form" was `fix/`); `someplugin:reviewer` is that plugin's agent, not the project's `reviewer`.
- **A credential is a key in a known format, and nothing else** (card 0049, decision 0142, superseding 0138): the write gate refuses, and every record, signal and kept word is scrubbed of, a vendor's token by its own prefix and shape (110 format rules vendored from gitleaks' default config by `tools/vendor_gitleaks.py`, watched weekly by `tools/check_upstream.py`), a private key block, and a password in a URL that opens something off the machine; a value is no longer judged by the name it is set under or by its characters, so a password of words is for gitleaks in `make ci` and GitHub's push protection. The grammar readers (`literals.py`), the fitted judge (`tools/fit_secret_judge.py`) and the test, template and placeholder exemptions are gone; over 14 days of this machine's writes 42 of `origin/main`'s 47 credential refusals vanish. A write is still scanned only where a commit could carry it, and a read that can reach a git-ignored file is not vouched (repairs 0027, 0030 and 0062 scrub again).


### What the board and the hand-off say is what the merge will do
- **A merged pull request leaves the board**, settled with its hand-off item, and one merged while
  the session stood on another branch is settled too (repair 0058 closes the items left behind).
- **The baseline follows the branch**: switched onto a new branch off the trunk, a session no
  longer lists the whole tree as changed since a commit the branch does not hold.
- **The hand-off lists the merge gate's own items** (no independent review of this diff, CI or
  runner files changed), so the founder's `+merge` after it covers what it was shown, and
  "passes every check" is said only of what the merge lets through.

- **Two trees on one file are a merge to expect, and it is said** (an end-to-end checkup): the board
  says a held file is refused in the same tree and is a merge in another, as leases are keyed, and
  `claude-bp status` and the hand-off name another open pull request git cannot merge beside it.
- **A file written beyond a claimed card is written on the card**, beside its files (`also_wrote`,
  shown by `claude-bp-plan show` and the board), so siblings read every file in flight.

### The next wrong refusal is found before it ships
- **`make check-fast` runs `make replay`** (decision 0124): this tree's gates and `origin/main`'s
  over every call of the last 14 days in every project on the machine, each Bash line in the
  directory it ran in, each Write and Edit inside a repository. A call refused here that the trunk
  let through fails it. Over 14 days of the founder's machine, 34,817 distinct calls: `origin/main`
  refused 194, this branch 17, none newly refused; it caught one this release's own change made
  before it was pushed. The inputs of every filed wrong refusal are in
  `tests/test_ordinary_calls_are_not_refused.py`.
- **`make checkup` runs the plugin end to end before a release** (decision 0130): live `claude -p`
  sessions of this tree on throwaway repositories with a stub `gh`, eight scenarios from the first
  checkup, each log judged on missed, unexpected and hook-error refusals; RELEASING.md requires it.
- **Found by the independent reviews of this release, fixed before it shipped.** A reviewer's
  verdict is filed under the branch its start was recorded on, wherever its reply is heard, so
  another branch's clean verdict clears nothing here. A long heredoc line is judged in
  milliseconds (13 KB of minified JSON from a linked tree took 22 s, past the hook's 15, and was
  refused), and `.claude/worktrees/../` resolves to the state it names. A path with a space in it
  handed to a script is still a path (`/mnt/c/Users/First Last/…`), a test file is told by its
  place and its runner's name shapes and not by a word like `special` or `latest`, and a
  `+migration` sent while the session worked lets the merge through. `tests.py`, `conftest.py`,
  `e2e/` and `*.cy.ts` are tests, `fixtures/` and `SpeedTest.py` are not.

- **`tools/drill.py` reads the clone's calls through `replay.harvest`**, each line asked in the
  tree it ran in: from the main checkout, #417's lines passed the drill, and a `git push` of a
  worktree's own branch read as a push of the copy's trunk.
- **`make test-fast` runs one shard per usable CPU, split by TestCase class and balanced on last
  run's durations** (kept in the git common dir, `run_tests-times.json`), capped by memory at 60% of
  what is free: 383-407s by module on eight shards became 143-169s on 24. `make check` stays serial.

### Wrong refusals
- **The plugin's own commands need no approval by their bare name**, and **this project's check
  piped on after `2>&1` is still the check.** `claude-bp-plan claim 0001`, as the card gate
  prints it, was put to the founder three times in acceptEdits mode where the hook's PATH lacked
  `bin/` (`--plugin-dir`); it is found in this install's `bin/` now. `python3 -m pytest -q 2>&1 |
  tail -3` got no allow: `2>&1` and `>&2` write no file.
- **A write refused in the main checkout also says the card it needs**, with the `claude-bp-plan`
  command: a 20 KB heredoc was generated three times, refused for the checkout, then for no card.
- **What one real session met, from a project's own chat (the YooKassa hackathon, 2.24.1).** A
  placeholder in a test file (`test-session-secret`) is no credential; a `printf` whose value a
  substitution fills at run time holds no literal secret, a whole `ghp_` token still does; a
  refused write names the line it was refused for; a report quotes no refusal its words do not
  name, and its scrubbed prose keeps its words: an empty key followed by a newline, said in a sentence, stays a sentence.
- **A brace names no state (#417).** Any `{` in a word made it a pattern that might
  name the plugin's state, and from a linked tree every word is read under `.claude/worktrees/…`:
  `find … -exec rm {} +`, `docker ps --format '{{.Names}}'`, a `python3 -c` holding a dict and a
  grep for minified JavaScript were refused as writes of it. A word now names the state only where
  it resolves to a guarded file by its path (decision 0141); a brace, a variable or `$(…)` is
  not seen.
- **An empty assignment takes nothing from the next line (#421).**
- **The name of an environment variable is not its value (#422).**
- **A call is judged only where the session works (#420, decision 0124).** A zip copied into
  `~/Downloads`, which was somebody's git repository, was refused as its main checkout and a
  worktree was made in it.
- **The first push of a new repository goes through (#423).**
- **Four writes of one file with four bodies are four calls**, and **a rule the session writes
  is one it has**: both were refused to this release's own session.
- **A status poll with time between its calls is not a repeat.** A script polling CI with
  `sleep(8000)` between the same `gh run list` was refused seven times as "run 4…10 times in a
  row". A line that writes nothing and only asks how something stands (`gh run`/`pr` reads, `git
  status`/`log`/`fetch`, a `curl` that sends nothing, `ls`, `cat`), five seconds or more after
  the call before it, is let through by the cycle detector (`evidence.detect_loop`, three calls
  repeated three times); a write's cycle is still refused however far apart.
- **A shell's `-c` line is judged as the line it is.** An Explore agent's `bash -c 'ls …/reviews/;
  head …'` was refused as not a plain read, and `cd .claude && bash -c 'rm -rf claude-bestpractice'`
  went through.
- **After `+refreeze` the tests are the founder's to replace.** A `cp` onto the frozen test was
  refused, `claude-bp freeze --lift` was denied by Claude Code's classifier, and the freeze after a
  lift by hand refused the amended tests as passing, so none was frozen. On the word the first
  write to the tests goes through and spends it, and a freeze of that card after the code takes
  its amended tests passing or not; no amend window reopens on it.
- **`claude-bp settings` runs from a folder that is no repository** (decision 0117); only
  `rollback` reads one, for the founder's word.
- **A push waiting on the machine's heavy run says how long it may wait**: the run, how long it
  has gone, and how long its last run to the end took, whichever repository it is in.

### Wrong reports and missing ones
- **A chat is not told about its own agents** (decision 0129): two agents of one chat on one file
  queued "… is editing … too" into the chat's own socket, dozens a day; the board and `claude-bp
  status` name the chat's agents' trees as "this chat's agents", never as other live sessions.
- **`claude-bp-plan add/update/park --paths` keeps every file given**: `--paths a b`, `--paths a
  --paths b` and comma lists merge; a second `--paths` was dropped without a word.
- **A branch's type is read off whole words** (`worktree.branch_type`): "latest" is no `test/`,
  "prefix" and "debug" no `fix/`.
- **A report carries the refusal it is about** (#422 and #423 quoted a later one), and **one that
  is about no refusal is titled `plugin misbehaved:`** (#430).
- **The restore after a compaction names the opening request**, a `/goal` as typed, from the
  founder's words kept whole, and **a card says what finishes it** instead of `(no detail)`, at
  the restore and on the board (#424, #432). `claude-bp-plan add` with no `--done-when` says how
  to give one (#434).
- **`claude-bp spend` finds a session started a folder above the repository** by its
  id, and so do the start's skill listing and the servers used (#425, #433).
- **A skill Claude Code ships is never reported gone** (#433).
- **A blocking verdict of `independent-reviewer` holds the pull request** (#426, decision 0125):
  read off the Agent call's result, or from the transcript for one run in the background; a clean
  verdict, new code or the founder's `+merge` after it was shown lets it go.
- **What only the founder can do is one line, said once** at the start that first has it, again
  only when its words change; `claude-bp status` keeps listing it (#427).
- **founder-defaults says what is enforced and what is advice** (#428, #434): the planner before
  code, a failing test first and LSP over grep are marked `[advisory]`. A first write to a risky
  path in a tree with no tests frozen is told so once, naming the planner and `claude-bp freeze`.
- **A freeze holds its own card's tests, and they may be amended until the code begins**
  (#435, decision 0126): another open card's tests stay writable, and the planner's amended tests
  go in without `+refreeze` until a product file changes.
- **The way into a new tree names `EnterWorktree` and the language server** left rooted where the
  session started (#431).
- **The founder's `+nopr` stands the Stop gate's demand for a pull request down** for the branch
  the chat is on (end-to-end checkup, decision 0128): a literal read as `+merge` is, never prose,
  since "no PR, no merge" and "без PR, не мержь" insist on one.
- **A pull request's hand-off is Stop feedback, not a hook error, under `claude -p`** (end-to-end
  checkup): Claude Code holds the turn for the Stop gate there, and an exit of 2 reached the
  founder as "stop hook problem" in five sessions. A chat is still woken by it; a refusal is a block.

No repair: the worktree, branch and records #420 left are in a repository no session starts in.

## v2.24.1

- **`bestpractice:web-researcher` takes any web-only work**: one question, a fact-check of
  many claims, a survey. Its description said "one question", so a session with four
  fact-checks of 25–40 claims each sent four `general-purpose` agents instead: every tool
  loaded, about four times the starting context (11k against 41k measured in a Fuddy clone),
  on Opus rather than Sonnet. The founder-defaults role table says the same.

## v2.24.0

- **`claude-bp spend` prices each model by its tier and reads every project with `--all`.**
  A request is counted in Sonnet-input-token equivalents: Haiku 0.05, Sonnet 1, Opus 2, Fable 4,
  a model none of these names as Sonnet. Replays at 300k, 400k, 500k, 600k and 800k.
- **Once a week a session start says what the week would have cost at lower ceilings**: every
  project's transcripts of the last seven days replayed locally (about a second, no model
  call), against the ceiling in effect. Shown at one start and kept beside the plugin's data
  (`spend-week.json`), so it costs the always-on context nothing the rest of the week.
  Ceilings above the one in effect are not replayed: sessions that compacted lower in fact
  read 800k as dearer than no ceiling.
- **The plugin holds the founder's global defaults (decision 0117).** A session start writes
  `globalsettings.OWNED` into ~/.claude/settings.json and the Windows side's under WSL: effort
  per main-session model (Opus and Sonnet medium, Fable high), `maxEffortLevel` xhigh, the
  600k ceiling with both compaction variables empty (an empty one is ignored, so a shell export
  no longer beats the file), and subagents' fallbacks Opus at high. The first apply keeps what
  it replaced for `claude-bp settings rollback`; a value set since — `/effort` saves itself
  there — is kept and said once. `model` is not held: the model new chats open on is said. A
  write lost to another writer three times stays due for the next start; a rollback keeps
  what a file held until that file is put back, names each one it could not, and spends
  `global_defaults off` only once one is.
- **Roles that pin their model and effort (decision 0118).** `bestpractice:planner` (Opus, xhigh)
  writes the spec, criteria and failing acceptance tests before code; `bestpractice:implementer`
  (Opus, high) the code they ask for; `independent-reviewer` is now Opus at high, reads the
  founder's words and never the implementer's report, and takes a lens from its brief (tests
  against criteria, security and data); `web-researcher` runs at high. A spawn naming another
  model or effort than its role's is refused, as are `max` for an agent that only reads and
  Haiku or Sonnet for one that can write, a model judged by its family (`claude-opus-5-5[1m]`
  is Opus). The founder-defaults skill carries the table.
- **What `make ci` lacks of the safety net comes as cards, from traction up (decision 0122).** A
  session start, at most once a day, files one ledger card per missing piece: semgrep, gitleaks,
  a build with a smoke test; a 401-without-credentials test for a web backend; migration lint,
  expand/contract, up-down-up on a seeded database and a verified dump where migrations exist;
  browser e2e, mobile e2e one flow and one emulator at a time, and 2-3 screenshots for the
  founder where there is a UI. Present means reached from `make ci`/`make check`; a piece is
  filed once per clone (`safety-net.json`), and a withdrawn or finished card is not filed again.
  `claude-bp safetynet` lists each piece, whether it applies, is present, and its card.
- **A fuse on what each card costs (decision 0123).** A card's close books what its holding
  sessions and their subagents spent between claim and done, read off their transcripts alone;
  the first twenty costed cards set the baseline. When the last ten cost over 20% past it, at
  most once per ten cards, rung 1 runs the planner at `high` (a planner call naming no effort is
  sent back for it) and rung 2 asks the second review pass only on auth, payments and
  migrations; back at the baseline it steps back. Fix and revert commits on a card's files
  within 14 days are its escaped bugs, and a rung after which more escape is stepped back and
  never taken again. `claude-bp spend --fuse` lists each card; the board says a move once.
- **A card's acceptance tests are frozen before the code (decision 0121).** `claude-bp freeze
  <card> [tests]` records in this tree the tests (named, or changed since the baseline), every
  file under the test directories, the runner files and the pytest section / `jest` key of the
  shared configs, by hash — only once each pytest or go test fails now, an import of a symbol
  the project lacks counting; `--refactor` asks for green on the untouched baseline code.
  `pre-tool` then refuses writes, removals and new runner files there; the Stop gate's verdict
  over a moved freeze is a refusal, and `--restore` puts the frozen bytes back. A frozen file
  the trunk changed since the freeze and this tree took in as it is there is re-stamped, never
  named or restored. The card's done or withdrawn ends the freeze; otherwise only the founder's
  `+refreeze`, said to the chat holding it, lifts or replaces it. The planner freezes as its
  last step; the reviewer looks for `TESTING`/`PYTEST_CURRENT_TEST` checks, mocks of the
  project's own package and `dependency_overrides`.
- **The founder's words reach the agents word for word (decision 0119).** Every message is kept
  whole, scrubbed of secrets by pattern, in Tier B per chat (20,000 characters a message, 200,000
  a chat, the opening request kept) — not one a `claude -p` the session ran received, nor another
  session's message or a hook's feedback by its opening line — and `redact.scrub` now also takes
  `*_PASS`/`*_KEY`/`*_DSN`-style values, a URL's user part, a Telegram bot token and a value
  after `password`/`пароль`. A planner, implementer, reviewer or general-purpose agent is
  told them at its start: the newest first, then the opening request, up to 3,000 characters,
  with the file that holds all. A card keeps a body up to 20,000 characters, and the checkpoint
  says `claude-bp-plan show` where it cuts one. A dialog of more than three questions is
  refused. Repair 0056 starts a running chat's record from its task statement.
- **A merge is judged by its own head and diff (decision 0120).** `gh pr merge` is refused
  until the repository's suite passed on the very commit it takes (a green of an earlier commit
  no longer stands for it); while GitHub has another head — its checks hold nothing, failed,
  running or never started for billing, `--auto` included, and are one note with no call spent
  on them; while the branch lacks commits of `origin/<base>`, fetched at the merge (a fetch out
  of time is sent SIGTERM, so git leaves no `.lock` behind); past 100 lines of logic (lock
  files, generated code, snapshots, assets, docs and tests not counted) or into auth, routes,
  payments, SQL, env or migrations, until an `independent-reviewer` has started on that diff;
  on a migration whose forward half drops, truncates, or deletes or updates rows with no WHERE
  before the statement's `;` (in a `.sql` file; in code, before the string literal holding it
  ends), until `+migration`. Other data migrations are noted after the merge. A change to CI
  workflows, Makefiles or runner configs merges on the founder's `+merge` after the refusal
  named it. Their `+merge` now keeps the diff it was said about (`git patch-id --stable` over
  `git diff -U0`, so a trunk change beside a hunk changes nothing): a rebase or base merge that
  changes no code keeps it, a code change asks again; repair 0057 stamps the words already on
  record. Merges go one at a time per repository (a lane taken by the last gate a merge meets,
  freed once the merge runs, or after 15 minutes), and the pre-push hook's checks run one per machine
  (`claude-bp-ci one-at-a-time`, `fcntl.flock`), the second waiting and saying for whom.

## v2.23.6

- **The migration gate sees migrations wherever a project keeps them.** `pre-tool` matched
  only paths starting with `migrations/` and only the first file a command wrote, so a `DROP`
  written to fuddy's `backend/src/fuddy/db/migrations/` went through unasked. One definition,
  `stage.MIGRATION_DIR`, now serves the gate, the stage probe and `migration_numbers` (which
  gains drizzle), every file a call writes is checked, and Windows backslash paths match.
  Alembic `op.drop_table/drop_column/rename_table` and Django `RemoveField/DeleteModel` are
  destructive; dropping a constraint, a default or NOT NULL is not. Only the forward half is
  read: Alembic `downgrade()`, dbmate/goose/sql-migrate down sections, `*.down.sql` and SQL
  comments are left out, so an ordinary additive migration with its rollback passes. On
  fuddy's 244 migrations 10 ask for `+migration`: nine drop tables or columns, one defines a
  truncate trigger.
- **A monorepo is no longer taken for a prototype.** The stage probe read manifests, deploy
  configs and migration directories only at the root, so fuddy — users table, auth, store
  releases — resolved to prototype and its migration gate and clean-rerun were off. Manifests
  and deploy configs are read two levels down (`backend/pyproject.toml`,
  `apps/web/package.json`, `backend/Dockerfile`), and migration directories are found by a
  breadth-first walk bounded at depth 6 and 30,000 directory entries (11 ms on fuddy) that runs
  only while the ratchet holds below traction and starts no process. Tests, fixtures, examples,
  docs, tmp and experiments are not read as the product, since the ratchet never lowers.
  YooKassa, CloudPayments and RevenueCat count as payments; Expo and Apple sign-in as auth —
  not a bank's name or a JWT library. Nothing to repair: the stage is resolved on every call,
  so a repository rises on its first call after the update.

## v2.23.5

- **Repair 0055 puts back the words 0054 left as cp1251.** 0054 decoded a stored statement
  whole, but `prompt-capture` had not stored a bare reading: `strip_control` dropped the half
  of a capital Р or Э that cp1251 shows as unprintable, and a long statement carried the
  plugin's own `…`, which no UTF-8 takes. Such a statement stayed garbled and 0054 marked
  itself done. `migrate._read_back_as_utf8` now reads run by run: a byte UTF-8 refuses stays
  the character it was, a D0 that lost its second byte gets Р back, or Э before a small
  consonant. Russian written right is told apart by count and left alone. The code page is
  the locale's own (`GetACP`, `locale.getencoding`), not `getpreferredencoding`, which says
  utf-8 in UTF-8 mode on any machine. A repair edits a record through `sessions.amend`, which
  leaves the heartbeat alone: on Windows a touched record of an ended session read live again.
- **`claude-bp-report send` hands the body to `gh` on stdin.** Where `gh` is a `.cmd` shim,
  cmd.exe ended an argument at its first newline, so a filed defect kept only its first line
  and lost `--label bug`; `%VAR%` expanded and `"&` could run a command. The title is quoted
  for cmd.exe (`claude-bp-report.for_cmd`).
- **Siblings hear each other again.** The #386 fix silenced every holder composed from the
  asking session's harness id, so two worktree agents of one chat, or `claude -p` workers
  sharing one id, were not told they edit the same file. Only a chat and its own agent stay
  silent; a lease records the hook's `agent_id`.
- **A skill's frontmatter is read as YAML reads it.** `skills.not_yaml` no longer refuses flow
  lists, flow maps or a trailing comment, and a double-quoted value has its escapes undone.
- **A notice said once is never held back for room.** `skillcheck.board_line` and what
  `policy.refresh` changed went into the rotation, which assumes each notice holds at every
  start; one left off was lost. `claude-bp status` lists this branch's open items itself,
  rather than this branch's share of the five newest. `claude-bp rules` reads transcripts
  with the lock free, and lists MEMORY.md by the sections that load.
- **The suite on Windows.** `tests/test_encoding.py` loads there (its undecodable file name
  is POSIX only), and every `gh` stub is made by `stub_program`. `tools/check_stdlib_only.py`
  knows `ctypes`, `codecs` and `locale`, whose absence kept `make check` red on 3.9 and
  v2.23.3 unreleased; its notes are above.

## v2.23.4

- **On Windows a killed hook's lock is taken back at once, not after two minutes.** The probe
  that tells a dead holder from a live one answered "alive" for every pid there, as `os.kill`
  would end the process it asks about, so a lock a killed hook left stood for the whole 120 s
  mtime backstop. Every hook of that session waited its ten seconds, raised `LockTimeout` and,
  in `pre-tool`, refused the call it was judging (#406, #407). `store._windows_pid_alive`
  asks Windows through a handle that can only query: `OpenProcess` and `GetExitCodeProcess`,
  from `ctypes`. A pid Windows will not answer for, or one reused, still reads alive.

## v2.23.3

- **Every command reads and writes UTF-8 on Windows.** Python decoded a hook's stdin and encoded
  its stdout with the locale's code page, cp1251 on a Russian Windows, while Claude Code and the
  hooks module speak UTF-8. The founder's «продолжи всё» was kept as «РїСЂРѕРґРѕР»Р¶Рё РІСЃС‘» in
  the session's task and in the title of each card their message opened; the commit gate counted
  a 66-character Russian subject as 107 and refused it; a digest and `claude-bp-plan list`
  reached the session with U+FFFD. The package now sets its own streams to UTF-8 at import.
  **Repair 0054** puts back the task statements and card titles an older version kept wrong.
  The test runners start with `-X utf8`, so the suite reads what the gates now write.

## v2.23.2

- **The suite files nothing at GitHub on Windows.** A test's `gh` was a shell script, which
  Windows never finds on PATH, so the real `gh.exe` ran; a test's hosts.yml naming the owner was
  enough for it to take the owner's token from the keyring, and one run filed three fixtures as
  defects (#398, #399, #400). `tests/helpers.py` points `GH_HOST` at `github.invalid` for every
  test, and `stub_program` puts a `.cmd` beside a stub that runs it with Git's `sh`.
  `claude-bp-report send` runs the `gh` PATH names, as a shell would: a `.cmd` shim of it, a
  scoop install's among them, was passed over.
- **A chat is not told its own agent is editing a file too.** An agent with `isolation:
  "worktree"` edits in its own tree under the chat's harness id, and each file it shared with the
  chat woke the chat with a notice about itself (#386). `sessions.elsewhere_on` passes over every
  record composed from the asking session's harness id.
- **Seven pack skills load with their descriptions again.** Each carried an unquoted `: ` in
  `description`, which YAML refuses, and Claude Code 2.1.332 loaded them with every frontmatter
  field dropped, so nothing told a session when to use them: `aso`, `influencer-marketing`,
  `marketing-loops`, `video`, `react-native-best-practices`, `analytics`,
  `reverse-engineer-marketing`. The descriptions are quoted, `tools/vendor_skill.py` writes
  every one quoted, and `make skills` refuses a frontmatter value YAML cannot read unquoted
  (`skills.not_yaml`); mobile 1.0.2 carries the fix.
- **Five skills refreshed from upstream (#391)**, growth 1.0.1 and research 1.0.1:
  `influencer-marketing`, `marketing-loops` (the reply-fed expansion loop, outliers by the
  author's median), `video` (models and HeyGen plans as of 2026-11-19, a brand file read first),
  `analytics`, `reverse-engineer-marketing` (a scorecard, page families, strongest links and what
  won't transfer). Grown past 5,000 tokens, `video` moves "Video Production Workflows" and
  `reverse-engineer-marketing` "Stage 8: Your Gap" into `references/`.

## v2.23.1

- **The notices' turns are kept only for what a start can say now.** Each notice ever shown
  stayed in `board-notices.json` for good; one that stops holding now drops out.
- **`claude-bp rules` reads a transcript once.** What its answers called is kept with its size
  and time, and read again only once it changed: 5.1 GB of the founder's transcripts took ten
  seconds at every run.

## v2.23.0

A session's start, measured where it is billed (decision 0115).

- **`claude-bp rules` itemises the first request.** Read off the newest transcript here: the
  total, then each SessionStart hook, the skill listing, each MCP server's instructions, the
  instruction files, the agent and deferred-tool listings, the system prompt, and the rest. The
  plugin counted under a third of an 85,000-token start on the founder's product repository.
  It also names the listed skills nobody here read, by whose they are and with the switch that
  keeps each off the list, and the MCP servers no session here called in 30 days, with
  `deniedMcpServers`. Past 8,000 tokens it names the largest sections of the largest always-on
  files, for `/bestpractice:scope-rules`. `status` carries one line of it.
- **A session start adds at most 1,000 tokens.** It added 8.2 KB there: the board's cap counted
  characters, which is half a Cyrillic byte count, and twenty lines after it had none. Now one
  budget in bytes, fence included: the board fits what the start's own lines leave, dropping
  what was tried, then the open items, then the plan, and naming where each is read; the
  housekeeping notices take turns, the one shown longest ago first, and `claude-bp status`
  prints those left off. A run of paused cards waiting on the same thing says it once.
- **A pull request is named once.** One on the OPEN PULL REQUESTS line is not named again under
  NOBODY IS COMING BACK.
- **The knowledge-layer line counts what `rules` counts**: in tokens, the founder's
  `~/.claude` files and MEMORY.md included, where it said 71,332 bytes of another set.
- **A skill in every session's listing is not called gone.** `update-config`, Claude Code's own,
  is on no disk the plugin reads; the newest session's listing now counts as loadable.
- **`tools/drill.py` prints each start's size in bytes.**

## v2.22.2

- **A pull request that has not reached GitHub is not reported as open.** `git push && gh pr
  create` whose push its hook refused left a record with no number, and the Stop gate told the
  founder that a pull request which did not exist "is open and cannot be merged", with an order
  to stop. Where a record has no number and GitHub, asked, lists no open pull request for the
  branch, the gate now says nothing of it; the record keeps waiting for its number, as it must
  for a `gh pr create` still running in the background. GitHub unreachable is not taken as none.

## v2.22.1

Found auditing the founder's product repository live, after 2.22.0.

- **A project's own SessionStart hook is not a conflict.** `status` named the founder's
  `memory-context.sh` and `session-context.sh` as contesting an event this plugin owns and made
  `claude-bp adopt` its next action, which would have quarantined the hook that is the only way
  memory reaches a session on a machine with auto memory off. SessionStart, SubagentStart and
  PreCompact add each hook's context or instructions beside the others' and decide nothing; only
  Stop and PreToolUse, where two verdicts meet, are contested now. The others are reported as
  running alongside.
- **A path written as a pattern is not a missing file.** `claude-bp skills` and the board named
  the founder's `articles` skill broken for `docs/articles/NNN-тема/images.py`, a pattern each
  article fills in. `NNN`, `XXX`, `YYYY`, `X.Y.Z`, `<slug>`, `{name}` and `…` in a path now read
  as a template; a real path that is gone is still named.
- **One service connected more than once is named.** `claude-bp rules` and `status` read every
  MCP server this machine's files give a session (`~/.claude.json`, this project's local entry,
  `.mcp.json`, each enabled plugin's) and say when one service is connected under two names:
  the founder had Parallel three times (their logged-in server, the project's and this plugin's),
  each bringing its tools into every session. The same URL twice is one connection, as Claude
  Code merges them; `deniedMcpServers` names are left out, and the line says how to keep one.
- **`spend` reads the percentage override.** `CLAUDE_AUTOCOMPACT_PCT_OVERRIDE` compacts at that
  share of the window: the founder's 60 of a million was printed as a million, at 600k in fact.
- **A decision draft nobody read for 30 days goes.** 320 waited untouched on the founder's product
  repository; `pending` no longer counts a draft older than `DRAFT_TTL_DAYS`, and the next
  collapse drops it from disk. Its words are still in the transcript it came from.

## v2.22.0

Measured on the founder's product repository: about 46,800 tokens of instruction files in every
turn of every session, two thirds of them about one area of the code each. Claude Code's `paths:`
scoping would keep them out of the sessions that never go near that area, and leaves three holes
this release closes, so scoping stops trading tokens for missed rules.

- **A scoped rule is in the conversation before the act it governs (decision 0113).** A write
  whose path a rule's `paths:` match, or a Bash command its `commands:` match (this plugin's
  field; Claude Code ignores it), is refused once while that rule is not in the loop doing it:
  the main conversation and each subagent apart. The hooks module reports a load from
  `prompt.attachment` of type `nested_memory` (the rule's absolute path in its framing) and from
  a `Read` of a rule file; `checkpoint` forgets a loop's rules at compaction. Once per rule per
  loop, so a report that never arrives costs one refusal; silent until the module says it runs
  for the session. No hook entry added: still twelve. Type-checked against Claude Code 2.1.330's
  declarations. `rules_in_context off` stands it down.
- **`claude-bp rules`, and the founder's `/bestpractice:scope-rules` (decision 0114).** The
  command lists what loads into every turn (the project's files, `~/.claude/rules`, MEMORY.md as
  far as it loads), every scoped rule, and what is wrong: a glob matching no tracked file (the
  founder's `memory.md` points at the memory folder, outside the project, so it never loads), a
  scoped rule over the 40,000 characters Claude Code keeps, `commands:` without `paths:`, a
  broken `→ «heading»` reference. `--since <commit>` names every line in no instruction file any
  more, every line that left the always-on layer (⚑ where it reads as meant for every session)
  and every line moved away from its heading, and fails until the founder agrees to the drops;
  `--probe` has headless sessions read one file per rule and finds the rule in their transcripts.
  The skill is the procedure an agent follows to scope a layer and those two checks, started only
  by the founder (`disable-model-invocation`: no context until then). Decision 0007 still holds
  for everything the plugin does unasked.
- **`status` counts what the layer really costs.** Tokens from bytes at 3.55 a token, measured
  against `/context` on mixed Russian and English rules; a third of a character undercounted
  Cyrillic by about a third. The founder's own rules and MEMORY.md as loaded are counted, and
  MEMORY.md past 200 lines or 25 KB is named: its tail reaches no session. The board asks for
  `paths:` on a new rule unless every session needs it.

Checked live on the founder's machine (Claude Code 2.1.330, VS Code): a `Read` attaches every
matching rule as `Contents of /abs/path:` in the main conversation and in an Explore subagent;
`cat` through Bash attaches none, against the documentation. An independent review then found,
and this release fixes: a glob naming a directory covered nothing under it (Claude Code loads
decision 0102's `plugin/bin` beside `plugin/bin/pre-tool`), so `problems` called live rules dead;
`status` and `rules` crashed on a `CLAUDE.md` import from outside the tree; the gate went silent
after `/clear` (a new session id, no `session.start`), so a reported load now turns it on;
`--since` with a revision that names nothing passed; nested `CLAUDE.md` files were not compared;
`~/.claude/rules/x.md` was read as a project reference; MEMORY.md counted where auto memory is
off and past its 200-line cut; a refusal named a command's redirect target. A load is also known
by the rule's opening words, so a framing without the path costs nothing.

## v2.21.0

The gaps a research report on cheap Claude Code improvements named that held against the code;
the rest it listed were here already, against a decision of the founder's (the Haiku floor,
decision 0051), or the harness's own (LSP: Claude Code offers the plugin itself).

- **An edit is read by the project's own linter (decision 0112).** The Stop gate was the only
  check of an edit, once the turn ended, by the full suite. After `Edit`, `Write` or `MultiEdit`,
  `pr-opened` now runs the project's ruff (`ruff.toml`, `.ruff.toml`, `[tool.ruff]`) or ESLint
  (`eslint.config.*`), only as installed in the project or, for ruff, on PATH, with `--no-fix`,
  and hands back as `additionalContext` what it finds on the lines the edit's `structuredPatch`
  wrote. Never a formatter, never `npx` or `uv run`; silent where nothing is configured or
  installed and past ten seconds. On the PostToolUse entry `pr-opened` already has: still twelve
  entries. `lint_on_edit off` stands it down. Read against ruff 0.16.9 and ESLint 10.1.0.
- **`claude-bp spend` says how much of the context the cache served.** The share over every
  request, the conversations whose last ten requests read under 90% (ECONOMICS.md's check,
  unshipped until now, here rather than in a Stop hook so it costs no context), and the
  conversations that wrote the five-minute cache, which an API key or usage credits get in place
  of the subscription's hour. 98.4% on the transcripts of the session that wrote this.

## v2.20.1

- **A push runs the fast gate (#383).** The pre-push hook ran `make check` wherever the Makefile
  has a `check:` target. In this repository that is the serial suite: 18.8 minutes for the push
  of 2.20.0, which the release workflow then ran again. It now runs `make check-fast` where the
  Makefile names one, the same checks with the suite across processes, about 5 minutes here.
  The serial run stays the release workflow's, once, as RELEASING.md has it. A hook installed
  before this is rebaked at the next session start (`ci.refresh`). Measured: 16 shards took 300
  s against 287 s at 8, because the heaviest module bounds the wall clock, so the shard count
  stays.
- **The merge fallback reads words as bash joins them (#384).** On a line `shellcmd` cannot
  read, `gh 'pr' merge 7 $(true)`, `g\h pr merge 7` and `. <(echo 'gh pr merge 7')` merged
  unread; 2.19.3 missed them too. A quoted span with no whitespace in it is now part of its word,
  an escape is the character it escapes, and `.` where a command starts is `source`. A span
  holding whitespace is still one argument, a pattern being searched for (#367).

## v2.20.0

Every issue open on 2.19.3 is answered (#364–#368, #373, #378, #379), with what each one
neighbours, and the two that landing this release found (#381, #382).

- **Web researchers are counted apart (#378, decision 0107).** Six `general-purpose` agents on six
  web subjects were refused three of six as agents "searching the same tree". The session's shell
  had wandered into a clone (`cd` persists), and the spawn was judged by that clone's ceiling. An
  agent whose definition lists only web tools (WebSearch, WebFetch, the search servers' tools) now
  counts against `research_fanout`, 8 by default, on fields of its own that the founder's next
  message resets. The plugin ships one, `bestpractice:web-researcher`, with Parallel, Exa,
  WebSearch and WebFetch, pinned to sonnet, and the tree ceiling's refusal names it. Built-in
  agents count as before.
- **`claude-bp-report` works outside every repository (#379, decision 0108).** Reports made there,
  by a session or a crashed gate, go to the plugin's data directory. `list`, `send` and every
  clone's board read them as one list, a report in both stores counted and sent once, and a
  sent row is written beside its report. Neighbour: the founder's
  machine had a `~/.git` holding nothing but this plugin's state from before #187 was fixed, plus
  Claude Code's runtime excludes. Every folder under the home read as a tree, so calls from there
  were placed in the folder itself and judged nothing, and Claude Code took the home for a
  repository. `hookio._tree_holding` now takes only a `.git` git would read (`is_a_git_dir`).
  Repair 0052 removes the state, and the `.git` with it where nothing else of anyone's is left.
- **A refusal names the card that covers the path (#368).** Directory entries in FILES were
  matched correctly. What broke was the remedy. The lead's card naming
  `mobile/src/components/product` waited in `next`, because its claim had been refused and
  `| tail -1` hid that. The write refusal then sent the agent to plan the card a founder's reply
  had just opened. Now `plan.covering` names `claim <id>` of a `next` or `paused` card that names
  the path and that `claim` would take. A planned founder's card is told `update --paths` with its
  own paths kept, where it would have been shrunk to one file and renamed. A refused claim ends
  with `not claimed: <id>`. An agent's brief names no card as its own when the session holds
  several.
- **A stack lands one step a call (#366, decision 0109).** `claude-bp-ship --stack` prints the one
  next command and runs none. The order: the next pull request moved onto the trunk, then the
  lowest merged from its tree with `--delete-branch`, then each one above rebased `--onto` the
  trunk past the landed commit (kept in Tier B) and pushed with a lease on what GitHub had of it
  when the rebase was printed. Commits GitHub has and this clone lacks come in first by
  fast-forward. A branch moved since, or rebased by hand, is not pushed. Then the landed tree
  is removed without `--force`, and every printed path is quoted. The merge gate refuses `gh pr merge -d`, or a push
  that deletes a branch, while a pull request recorded here is opened into that branch. The
  refusal names `gh pr edit <n> --base <trunk>`, and `pr-opened` records a retarget once it
  succeeds, by number or by branch. Both deletions are read past `git -C`/`-c` and in a short
  group like `-sd`. A typed `git worktree remove` of a tree not the session's is refused while
  it holds ignored files nothing else has, or while git will not list them, as the plugin's own
  removals already were (decision 0039).
- **`claude-bp skills` stops naming what is there (#364, decision 0110).** 11 of the 17 findings
  on this machine were false. Scripts in a skill's own `scripts/` were looked for in the
  repository alone, and `../` paths passed a guard that `..` always passes. Most of the rest
  were steps of copied upstream skills, which carry their own licence and are now theirs to fix.
  Those findings had filed nine cards in each of two repositories. A card whose skill now has no
  finding is withdrawn at session start, and repair 0053 withdraws the ones filed before this. A
  read of a skill nothing lists is no longer counted: `packs/growth/skills/aso/SKILL.md` read
  here was called a skill that had gone. Every listed skill that dates itself is named once
  overdue, the packs' among them; before, only `plugin/skills` was read. `claude-bp skills` lists
  each skill with its source and reads. Not done, by decision 0099: checking a skill against the
  repository's rules.
- **`landing-not-slop` (#365), design 1.0.2.** Bento grids and dark mode are named a default if
  unchosen, and the em-dash and Inter rows are marked †.
- **`expo-upgrade` refreshed from upstream (#373), mobile 1.0.1.** Its feedback section now asks
  the user before sending anything to Expo.
- **A grep beside a program that runs strings is no merge (#367).** On a line with `$(…)`, any
  `awk`, `env` or `find` on the line kept every quoted span, so `grep 'gh pr merge' $(…) | awk
  -F: '{print $1}'` was refused. The line is still read whole, and any runner on it keeps every
  span (`shellcmd.runs_a_string`). Only two are spared: `awk` in its plain shape (`-F` with an
  unquoted separator, then a single-quoted program with no `system(` or pipe), and `find` with
  no `-exec` or `-ok`. `env` is never spared, since what it starts may be any interpreter.
  `mawk`, `nawk`, `source` and `python3.10`-style names now count as runners; on 2.19.3 a merge
  behind them went unread. Two earlier cuts, one reading the line command by command and one
  sparing `env`, each let real merges through. Two independent reviews ran them under bash and
  caught both before release. 31 such lines are now tests, and every line 2.19.3 read as a
  merge still is one.
- **From PR #369.** `claude-bp status` prints the board's own stale-copy line, so it names a newer
  copy in the CLI's cache for a checkout install. `claude-bp-report send` no longer says to restart
  (decision 0102). The README names Claude Code 2.1.330 for `validate --strict`. The PR's other
  half shipped in 2.17.0 and its wording is superseded by 0102.
- **A merge waiting only on a run is the session's, and the passing run says to merge (#381,
  #382, decision 0111).** On this very release the founder's `+merge` was refused with "no test
  run has ever been observed on this branch". The refusal said "tell the founder and stop" and
  named nothing that makes such a run. The Stop gate's run after the turn was then stopped by
  the founder's next message, and a green one would have woken nobody. Now that item is the
  session's to clear, like a stopped run (`the_sessions_to_clear`), and names what clears it:
  the next finish, or `git push` with `claude-bp-ci local`. A finish whose hand-off would list
  only such items runs its suite instead of handing off. A passing run then blocks once with
  `gh pr merge <n>`, where the founder's word covers the pull request and nothing else stands in
  its way (`pullrequest.merge_waiting_on_the_run`).
- **Repairs.** 0052 (a `.git` that is no repository) and 0053 (skill cards filed in error).
  Session records gain two fields that an older copy reads past.

## v2.19.3

A sibling's tree being made no longer reads as a clone without trees (decision 0105).

- **What dies, measured.** While a `git worktree add` has made `.git/worktrees/<id>/commondir`
  and not yet written it, git 2.43 exits 128 for `worktree list`, `branch` in its default
  format, `branch -d`/`-D`, `worktree remove`, `checkout` and `for-each-ref %(worktreepath)`.
  `branch --format=%(refname:short)`, `status`, `rev-parse`, `merge --ff-only` and
  `worktree prune` survive. The plugin read the dead listing as no trees, outside `ADD_LOCK`.
- **What that did, and does now.** `gitctx.worktree_paths` raises `GitError` instead, and
  `gitpolicy.working_trees` and `plan.sibling_worktrees` read it.
  - A write or `git -C <tree> reset --hard` into a live sibling's tree went through, since no
    tree owned the path. Now refused with git's words and `git worktree list`.
  - `main_checkout` answered with the asking tree, so a card from a linked tree was written
    there. Now taken from the common dir, as git's `get_main_worktree` does: the same as git's
    listing for a plain clone, a linked tree, a subdirectory, bare, separate git dir, symlink.
  - `plan.next_id` counted one tree and gave out a number a card had. The ledger now reads the
    main checkout and this tree. Decision and attempt numbers, kept per branch, are not given:
    `claude-bp-decide accept` and `claude-bp-attempt add` exit 1, and the Stop gate files the
    UNVERIFIED finish without its attempt.
  - A removal could drop a database another tree named. Now kept.
  - The Stop gate judged a session standing in the main checkout there, where nothing had
    changed. Its tree is followed where the tree's own git answers as this clone's.
  - A chat's tree made by hand was not found, and `provision` cut a second or named the command
    that would. Now neither, and the refusal says why.
  - Repairs that read every tree were recorded done having seen one. None runs while the
    listing fails, and each step that reads every tree raises.
- **Left as they were.** `sessions` read an empty listing as a failed probe already, and reaps
  nothing on it; the board and the sweep name nothing that turn; `reap_merged_branches` asks
  `git branch -D` of a branch a tree may hold, which git refuses, and dies on in that instant;
  `default_branch` reads `branch --format`; `worktree_paths_in_use` has no caller.
- **Proof.** `tests/test_a_tree_halfway_made.py` freezes the instant as git leaves it
  (`helpers.a_tree_halfway_made`). 23 mutations, one per fix and one per catch the raise needed,
  each turn their test red.
- **Repair.** A write, a dropped database and a second tree are done. A card written into a
  linked tree is carried home by repair 0051, below; one numbered twice keeps the number a
  session may have been told (decision 0027), and its tree.

A card only a linked tree holds now reaches the main checkout before the tree goes (decision
0106).

- **What went with a tree.** `lost_with` never kept a tree for this plugin's own files, the
  ledger folder is ignored in every tree, and `git worktree remove` takes an ignored file
  without a word. Repair 0012 carried such cards in one tree per clone, since a repair's record
  is the clone's, though it said each tree would carry its own.
- **Carried now.** `plan.carry_home` moves a card git does not track there and whose number no
  card in the main checkout holds, under the claim lock: in `_release` before every removal
  the plugin makes, in `pre-tool` before a `git worktree remove` a session types, and once for
  every linked tree (repair 0051). The same card is told by `created_at`, or by title on a
  card older than that field.
- **Never taken.** A card whose number a different card holds is not moved. `lost_with` names
  it, so no removal the plugin decides takes its tree, `_release` keeps it, and a typed
  removal is refused naming `cat <card>`.
- **Proof.** `tests/test_a_card_only_a_tree_holds.py`. 11 mutations, each turn their test red.

## v2.19.2

Agents started together no longer lose their trees to one another (decision 0104).

- **A clone's trees are made one at a time.** Each `git worktree add` reads every listed tree's
  `commondir` as it starts, and dies on an empty one: `fatal: failed to read
  .git/worktrees/agent-1/commondir: Success`. The add that makes a tree creates that file before
  writing it, and git 2.56's source still does both. Four `worktree-create` hooks at once, beside
  `make test-fast` on four cores: 3 of 60 bursts lost a tree that way, 0 of 60 with the lock.
  The path is chosen, the exclude written and git run under `worktree.ADD_LOCK` in the git common
  dir, by the hook and by `provision`; `git worktree list` dies on the same file, and an empty
  listing made the asking tree the main checkout. The hook waits up to 45 of its 60 seconds, and
  the tool gate 5 of its 15 before it names the command as before.
- **`worktree-create` answers with a path or exits 2 saying why.** It exited 0 with nothing on
  stdout where git refused, and printed `guard`'s `{"continue": true}` outside a repository or on
  a crash. Claude Code reads that stdout as the tree and fails creation without one, with no
  reason given, and makes no default tree instead. Now git's words, the wait that ran out, or the
  crash reach the session that asked for the agent.
- **Nothing to repair.** A dying add leaves only the branch it made, at the commit the tree was to
  be cut from; the merged-branch sweep takes it at the next tree put away where that is the trunk.

## v2.19.1

Session starts no longer show the notes in `hooks.json`. On the founder's machine, Claude Code 2.1.329
printed `bestpractice: hooks.json: unknown keys "$comment", … ignored` for the five `$comment`
keys the file carried. `claude plugin validate --strict` passes the same file, so `make manifests`
never saw them. Nothing to run after the update.

- **`hooks.json` holds only what Claude Code reads.** Its notes now live in `.claude/rules/hooks-json.md`,
  word for word, scoped to that file so a session working on it is handed them. A test refuses
  a `$` key there. `make budget` now counts only the rules loaded every turn. A rule whose `paths`
  name its files is handed over only beside them, as `make knowledge` already counted it.
- **Code Mode is the founder's switch (decision 0103).** Nothing in the plugin changes for
  `CLAUDE_CODE_EXPERIMENTAL_CODE_MODE=1`: `pre-tool` judges each call a script makes at
  PreToolUse, under that call's own tool name. `make payloads-code-mode` measures in a terminal whether PostToolUse and a
  mod's `tool.call` reach those calls too. It refuses a Claude Code older than 2.1.327, puts its
  prompt before `--allowedTools` (which had taken the prompt as a tool name), and says to trust
  its throwaway folder.

## v2.19.0

Nothing to run after an update, and no chat to restart for its gates (decision 0102). The
plugin brings its own updates to disk and installs `curated` once. Every hook command of an old
copy hands over to the newest installed copy, so a chat that was already open is gated by the
version on disk.

- **A chat runs the newest copy's gates.** `upgrade.handover` comes first in every script of
  `bin/`: where a newer copy the CLI has not left behind sits beside this one, its namesake
  runs instead, with the same stdin, arguments and exit status, `CLAUDE_PLUGIN_ROOT` naming it
  and `CLAUDE_BESTPRACTICE_LOADED_FROM` naming the copy the chat loaded. It uses `execve` on
  POSIX and a child process on Windows. Measured on a real install: after `claude plugin update`
  2.19.0 → 2.19.1, the old copy's `claude-bp-plan --version` printed 2.19.1.
  `CLAUDE_BESTPRACTICE_NO_HANDOVER=1` keeps each copy on its own code.
- **Why not `/reload-plugins` for every chat, as asked.** Claude Code refuses it from a plugin.
  `$.command.run({ command: "reload-plugins" })` answered "/reload-plugins isn't available over
  a remote connection in this session", and `$.prompt.submit` of it was refused as running a
  command as the user (2.1.325, a stream-json session like VS Code's). What Claude Code itself
  loaded for a chat therefore waits for the next chat or a `/reload-plugins` the founder types:
  its skills and commands list, `hooks.json` and the hooks module. The chat is told so once,
  `claude-bp status` says it, and the old "restart Claude Code" advice is gone.
- **The plugin updates itself.** At a session's start, at most once in six hours on the machine,
  a detached process asks the CLI to refresh this marketplace, update every plugin installed
  from it for the user or for this project, and install `curated` where it never was; a
  `curated` removed after that is left removed. Measured against the real CLI: one run updated
  2.19.1 → 2.19.2 and installed `curated` with its five packs, in 1.5 s. The next session start
  says once what it brought. It does not run under Claude Code's `DISABLE_AUTOUPDATER`,
  `DISABLE_UPDATES` or `CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC` (unless
  `FORCE_AUTOUPDATE_PLUGINS`), with this marketplace's `autoUpdate` false, with
  `CLAUDE_BESTPRACTICE_NO_SELF_UPDATE=1`, from a development checkout, or with no `claude` on
  the PATH.

## v2.18.0

Curated skills reach every project from one install. `curated@claude-bestpractice` depends on
every pack: installed once at user scope, it brings each pack to every project on the machine,
including ones started later. The same update adds a pack `curated` starts listing, and a pack
retired from the marketplace is uninstalled at the next session start (decision 0101,
superseding 0100). Four packs join `design`, all copied at a commit from their upstreams.

- **`curated` is the one install.** `claude plugin install curated@claude-bestpractice`
  installs `design`, `engineering`, `growth`, `mobile` and `research` at user scope, measured on Claude Code
  2.1.325 in a throwaway HOME. A project that wants none of a pack sets it to `false` in its own
  `enabledPlugins`. Together the packs add about 780 tokens to each session (`claude plugin
  details`), and `make budget` caps all packs at 1,200 tokens.
- **New packs.** `engineering`: `debugging-and-error-recovery` and `security-and-hardening`
  (addyosmani/agent-skills, MIT). `growth`: `aso`, `video`, `marketing-loops` and
  `influencer-marketing`. `research`: `analytics`, `customer-research` and
  `reverse-engineer-marketing`. Those seven are from coreyhaines31/marketingskills, MIT.
  `mobile`: `expo-upgrade` (expo/skills, MIT) and `react-native-best-practices`
  (callstackincubator/agent-skills, MIT). They were picked after reading about 280 skills
  against a Russia-only consumer app. Appeeky's 64 rest on Apple Search Ads, Meta and a paid
  API, LidFly's on a hosted service that holds the founder's tokens, and most of the rest on
  US channels. Where a step of the upstream's would be wrong here,
  the copy opens with a short section saying so: the security skill leaves a history purge
  after a leaked secret to the founder, and the mobile skills send a change to native code to a
  store build, never over the air. `influencer-marketing` names the ERID and the ban on paid
  ads on Meta's platforms in Russia before its FTC steps. `reverse-engineer-marketing`'s review
  counter matched `[a-z]` only and found nothing in a Russian review; its copy is patched to
  count words in any alphabet.
- **A pack leaves by leaving the marketplace.** The marketplace sets
  `forceRemoveDeletedPlugins`, so a deleted entry is uninstalled from every install at the next
  session start. Measured: without the flag a delisted pack stays installed and fails to load;
  a pack dropped from `curated` but still listed stays until `claude plugin prune`; and
  `renames: {<name>: null}`, the way 0100 gave for retiring a pack, removes nothing.
- **`bestpractice` depends on no pack.** A dependency that cannot load keeps the plugin that
  depends on it disabled, so one pack turned off in a project would turn off every gate there.
  A test holds this.
- **`tools/vendor_skill.py NAME` makes the copy `tools/vendored.json` describes.** Every copy
  has an entry: upstream, pack, licence, description, guard, the sections moved out of a
  SKILL.md over the 5,000-token cap into `references/`, and a patch. A refresh is the same
  command on a newer clone, and the five earlier copies rebuilt from their entries byte for
  byte. The weekly upstream issue names the command, and a test holds every copy to its entry.
  It works from a clone of the upstream. It rewrites the frontmatter, keeping the functional
  keys and adding the provenance `make skills` requires. It copies the licence text and brings
  in any file the skill links outside its folder, and it refuses a licence that does not allow a
  changed copy. Images are left out, each replaced by its caption: one upstream's thirteen
  screenshots were 6.2 MB against an 18 MB history, which every clone of the marketplace would
  carry, and no session acts on a profiler screenshot. `make skills` now checks shipped skills
  for links to their own files that are missing. It no longer looks in this repository for paths
  and targets the skill names in other projects. `make polyglot` leaves a copy's code to its
  upstream: rewritten to our rules it would drift from the commit the weekly job compares, so a
  fix goes in the copy's patch.
- **The `landing-not-slop` notice names `curated`**: `claude plugin install
  curated@claude-bestpractice` brings every pack. The `design` pack is 1.0.1, its description
  no longer saying it is enabled per project.

## v2.17.0

Every skill a session can load is the plugin's to keep followable, not only its own three
(#364), and curated skills ship as packs beside the plugin, which Claude Code adds and removes
on the founder's machines as it updates them (decision 0100). A grep for `gh pr merge` is no
merge (#367), a session's defect report keeps what it said (#368), and the hooks module
type-checks on Claude Code 2.1.325.

- **`claude-bp status` lists every skill a session here can load**: the repository's, the
  founder's, the claude.ai account synced last and each enabled plugin's, read off disk, with
  how often each was read, by the Skill tool or a slash command and by reading its file.
  Decision 0080 counted this plugin's three; two of a founder's domain skills were followed 17
  and 2 times by reading `SKILL.md`, which nothing counted (decision 0099).
- **A skill that goes is missed.** One read here that no source lists any longer, and the
  skills of a claude.ai account this machine stopped syncing, are named once on the session
  board. Three synced skills went with an account change and nobody noticed for four weeks.
- **A skill that cannot be followed as written is named `file:line` and filed as a card.**
  `claude-bp skills` reads the repository's and the founder's own skills and names a script or
  path that is gone, a make target or npm script that is not there, `$CLAUDE_PROJECT_DIR`
  unbraced in a step (Claude Code leaves it out of the Bash tool and replaces only the braced
  form when it loads a skill), a merge the merge gate refuses, and a push to a trunk by name.
  Session start files one card per such skill, again only when its findings change.
- **Curated skills ship as packs.** `packs/<name>/` is a plugin of its own in this marketplace,
  `<name>@claude-bestpractice`, enabled per project; a new version's copy replaces the last, so
  a skill added appears and one removed goes. A pack holds skills only, each dated and checked,
  under 600 always-on tokens. A skill copied from another repository names its upstream, the
  commit and a licence that allows the copy, with the licence text beside it; a weekly job
  files an issue when the upstream moves (decision 0100). Measured: `paths:` does not lower a
  skill's always-on cost, so a pack, not a frontmatter field, is what keeps it off a project.
- **`landing-not-slop` moved into the `design` pack.** The plugin's always-on context falls
  from ~332 to ~247 tokens. A repository that read the skill is told once where it went:
  `claude plugin install design@claude-bestpractice --scope project`.
- **The glass row follows the platform (#365).** It said glassmorphism "dates a page
  instantly"; since iOS 26 Apple puts Liquid Glass on navigation and controls and keeps it out
  of the content layer. The row now tells glass that marks a layer from glass on every surface,
  with a solid fallback for Reduce Transparency, and year-bound rows are marked to be checked
  against current guidance. Every shipped skill carries `metadata.reviewed`, and one resting on
  outside facts `metadata.recheck-after-days`: `make skills` fails a missing date and prints an
  overdue one, `status` names it.
- **A pattern searched for is no merge (#367).** On a line `shellcmd` cannot read, a `$(…)` or
  a `<(…)` in it, the merge gate matched `gh pr merge` anywhere in the text, so a grep for it
  was refused. Text a quote keeps from running is now left out of that match, except where a
  program on the line runs a string (`sh -c`, `eval`, `xargs`, `python3 -c`, …).
- **A session's defect report keeps what it said (#368).** It was cut at 300 characters, the
  crash limit, and #367 and #368 reached GitHub mid-sentence; #368 lost which session was
  refused and cannot be reproduced from it. A report now keeps 2,000 characters and the first
  line of the refusal the session was last given. #368 stays open for a report that says it.
- **The hooks module type-checks on Claude Code 2.1.325**, whose `claude plugin validate
  --strict` (`make manifests`) rejected it: a tool name found by pattern is narrowed to an MCP
  tool's, the pane's tree to an element, and the tests build whole `command.run` and
  `agent.spawn` inputs. Nothing changed at run time.

## v2.16.0

The plugin's own defect reports reach the issue tracker as they happen, and only about the code
that runs now: fifty held for a month went in one burst, most about defects fixed long before
(#313–#362). Every one of them was checked against the code; what was still broken is fixed here.
A chat is one session wherever its own process acts (#312), a pull request is filed under its
GitHub head and a `+merge` picked in a dialog counts (#325, #326), a name in code is not a
credential (#336, #337, #348), and a lost connection is no verdict wherever it broke (#339, #355).

- **The owner's defect reports are filed the moment they are captured.** Where this machine's
  `gh` files as the owner of the reports' repository, an unset `report_defects` is `auto`, and a
  session's `claude-bp-report defect` or a crashed gate starts the sender at once, detached.
  Anyone else still holds reports until they send them; a written `report_defects` wins either
  way (decision 0092).
- **A report is sent only if this version was seen to do it.** One last seen on an older version
  is held back, and `claude-bp-report` names how many and from which versions. Nothing is sent
  while a newer version is installed or released: it may have fixed what the reports describe.
  Two senders at once file each report once: they read what is unsent inside a lock.
- **A chat back in its tree after a resume is one session there.** It resumed in the main
  checkout while its old CLI ran on, went back into its tree with `EnterWorktree`, and its own
  calls there wrote the old CLI's record as that CLI's: the removal of the tree, the merge in it
  and its own card were refused from the main checkout as "another process of this chat" (#312,
  #313, #319, #351). A hook now stamps the CLI it runs under onto a record that is the chat's
  past before writing it, from the tool gate, the founder's message and the finish alike; the old
  CLI writing for itself is still live again (decision 0093, revising 0091). Repair 0050 hands a
  resumed chat back the records an older version wrote for it as its old CLI's.
- **An agent writes the files of the card its chat handed it.** After a resume its tree's record
  named the old CLI, so the card SubagentStart named covered nothing there and `claim` called the
  holder a live session, which was the chat (#320, #321). Where no pid is readable, the trees made
  for one chat now hold one session with each other as well as with the main checkout, so a
  parent's write is covered by the card its agent claimed in the agent's tree (#315).
- **`git add -A` after `/clear` takes the session's own files.** The record the conversation
  before `/clear` left in the tree names the same CLI and is no longer read as a sibling's (#361).
  The gates asking whose tree, whose files and whose card now read one definition of this
  session, `sessions.identities`.
- **A refusal over a card the chat holds under another id names `claude-bp-plan claim <id>`.**
  Where the card naming the path is the chat's and `claim` would hand it over, the write, merge
  and finish refusals name that claim instead of `add` and `update`, which filed the same work
  twice (#315, #320).
- **A pull request is filed under the head GitHub opened it on.** `gh pr create` from a branch
  pushed under another name (`git push -u origin tmp/x:fix/y`) opens it on `fix/y`, and the
  record said `tmp/x`: deleting `tmp/x` closed a pull request GitHub still had open, and every
  `+merge` after skipped it. It is now filed under `fix/y` with `tmp/x` beside it, and every gate
  that asks about the branch a tree has checked out finds it under either name (#325, decision
  0095).
- **A branch gone from the clone settles nothing GitHub may still have open.** The record leaves
  the board as before, marked `branch gone`, and the founder's `+merge` names its number again
  where the message they answer names it or a refusal puts it to them; a merge of it that runs
  records it as merged. Records an older version closed that way are marked by repair 0049
  (#325).
- **`+merge` picked in an `AskUserQuestion` dialog is the founder's word.** The answer starts no
  turn, so no hook heard it. `pr-opened` now reads it on the PostToolUse entry it already had:
  what they typed into the dialog, as a message of theirs, and an option they picked whose label
  is the word and nothing else. A question, an option nobody picked, a label that buries the word
  in a sentence and a dialog that closed while they were away grant nothing. The merge refusal
  says a pick in a dialog and a typed message both count (#326, decision 0094).
- **A session cannot answer its own dialog.** An `AskUserQuestion` call that already carries
  `answers`, `response` or `annotations` is refused at PreToolUse: the answers are the founder's
  to give in the dialog. Claude Code writes the dialog's answer into the call's input, so only
  PreToolUse sees what the session sent, and an answer counts only from a dialog it saw asked
  without one (#326, decision 0094).
- **A name in code is not a credential, in the write gate or on the merge.** A constant handed to
  a client (`api_key=NO_NETWORK,`), a name of words assigned the way code assigns one
  (`session_token = new_token`) and anything a member of the object is assigned
  (`self._out_of_tokens = out_of_tokens`) are read as names, not literals; the same passphrase
  where a `.env`, a shell or compose sets it (`DB_PASSWORD=correct_horse_battery`) is still
  refused, and so is any value with a digit (#337, #348).
- **A note quoting code in backticks is read as the code it quotes.** A closing backtick, or the
  period ending a sentence, was taken into the value, so `` `self.out_of_tokens = out_of_tokens`
  `` in a handoff note was refused as a credential; a backtick that opens a value still marks a
  literal (#336).
- **A word of a message is not a password.** `print("password: incorrect")`, `ValueError("token:
  malformed")` and `f"tokens: unlimited {n}"` are written: a lowercase word under a label, inside
  a string that goes on in words or closes after it. #354's own line is redacted and every rebuilt
  form of it already passed; these are its neighbours (#354).
- **A finding an older version filed over such a line stops blocking the merge by itself.** It is
  re-asked of the file at the merge, as every finding is (#80), so no repair is owed (#337).
- **A connection lost in a test's body is no verdict on the code either.** pytest reports a
  connection a fixture opened as an ERROR at setup, and one the test's body opened as a FAILURE.
  One such FAILURE beside 54 ERRORs, every one `server closed the connection unexpectedly`, got no
  second run and was filed red (#355, #339, and #327, #334, #349 wherever the break came in a test
  body). The gate now goes by what the exception says, not by pytest's phase. A FAILURE on a lost
  or refused connection is run again with the ERRORs, and a run in which every test that broke lost
  its connection is UNVERIFIED for the founder's `+merge`. A failed assertion never counts, whatever
  it quotes, and neither does any other exception (decision 0097, revising 0067 and 0034).
- **A red record an older gate filed over such a run goes on the upgrade.** Repair 0044 is now at
  revision 2, so clones that already ran it run it again. It reads the reports the gate kept and
  counts a body disconnect the way the gate now does.
- **A jest project without `jest-junit` is asked for a report it can write.** The gate named
  `--reporters=jest-junit` to a jest app that does not have it (#358). It now names
  `npx jest --ci --json --outputFile=…/test-reports/<suite>/report.json`, which needs nothing
  installed, and reads that report: passed, failed, pending and todo tests, a file that could not
  run counted as a broken test, and jest's own `success`. `jest-junit` is named only to a project
  that depends on it.
- **A spawn that never started no longer counts toward the fan-out ceiling.** Three `Agent` calls
  for an agent type nobody had defined failed inside the tool, and the next three spawns of the
  turn were refused as past `subagent_fanout` (#316). A spawn whose call came back an error, as
  the transcript files it under the call's id, is now given back the moment the ceiling would
  refuse another; one the transcript does not show yet still counts (decision 0098).
- **A merge no longer closes a card while an agent the chat sent off is still at work.** A merge
  of other files closed the card a subagent was writing under, and the agent's next write was
  refused as work no card claimed (#318). As the Stop gate closes none then, the merge now leaves
  each card it carried in `doing`, written what was delivered and that an agent is at work, for
  a later delivery or finish to close. An agent sent off before the chat's last turn that ended
  with none at work is not waited on, nor is the agent that merged (decision 0098).
- **A card a sibling moved first no longer ends a close or a delivery with FileNotFoundError.**
  `done`'s fallback move and a delivery's note on the card went to the path it had been read at;
  a close now reads the card again, as `claim` does, and a delivery passes it by (#343).
- **The walks a hook runs over the repository go on past a directory removed mid-walk.** The
  stage's migrations scan, a directory anchor and the founder's rules were still read with
  `rglob`, which on Python 3.10 raised FileNotFoundError for a sibling's tree or a reinstall
  removed while it walked (#340). They share the one walk the TODO-registry scan already had.
- **The suite carries nothing of the Claude Code session it runs under.** It inherited the
  session's messaging socket, so a fixture's "feat/other was merged" was delivered into the live
  session running it as a peer's message; every `CLAUDE*` variable but the plugin's own switches
  is dropped now, as CI has none.

## v2.15.1

A chat resumed after its window went away owns the tree it worked in, and a removal no longer
ends what a session started there (#310).

- **A resumed chat's own tree is no longer another session's.** The WSL connection dropped, the
  machine stayed up, and the chat's old CLI went on running with nobody in it. Every test of
  life called it live, so the resumed chat was refused its own tree as "another process of this
  chat". A record of the chat's is now its past once the chat resumed in another, unrelated live
  process after the record last wrote. A `claude -p` the chat starts is still a session of its
  own, and an old process that writes again is live again (decision 0091).
- **A removal ends no process a session started.** The gate removed the tree and, with it, three
  background `ssh` waits of the session that asked, with exit code 144. A process a Claude Code
  tool or hook ran (`CLAUDE_CODE_CHILD_SESSION=1`) now keeps its tree. Its removal is refused
  first, whether the gate or git would do it, with the `kill` that ends this chat's own. The Stop
  gate, `claude-bp sweep` and agents' trees leave such a tree and say why.
- **A session's MCP server is never stopped with a tree.** One started in the tree the session
  was launched in was asked to stop with it, like the founder's own server.
- **A server from an IDE's terminal is still the founder's.** VS Code sets `CLAUDECODE=1` in its
  terminals, so that variable marks nothing; decision 0059 stands there.
- **The suite runs the same inside a Claude Code session as in CI.** The tests inherited the
  session's id and child flag, so a fixture's server would have kept its tree.

## v2.15.0

`claude-bp-plan reopen`, and a ledger in which every state a card can stand in has a command
that moves it on (#307). A merge judged on the commit it takes, so a new file for the next pull
request and a run the founder's message stopped no longer hold a pushed commit that passed (#309).
A session goes back into its own tree, wherever it was made, without the founder being asked.

- **A merge is judged on the commit it takes.** The founder said `+merge` and the gate refused
  over a file for the next pull request and a Stop run their message had stopped; the session
  reported, they wrote again, and that stopped the next run. The suite passing on the pushed
  commit's tree, as the pre-push hook stamps it, now stands for that merge; uncommitted edits to
  the pull request's own files and a failure still hold it. Records 2.12.0 left merge as they
  are, with nothing to repair (decision 0089).
- **A branch's green keeps the clean trees its suite passed on**, the last eight, so a pass beside
  a new file, which hashes to no tree, no longer takes the pushed commit's green away.
- **A merge refusal the session can clear is the session's.** One whose every item is a stray
  file or a stopped run says that none of it is the founder's to decide, instead of "tell the
  founder and stop", which is what made the loop.
- **What a pull request is blocked by is judged again.** The status line read the list its
  one-time hand-off wrote, so a pull request stayed "blocked" after its blockers had gone. Each
  Stop on its branch and each merge write it again, and repair 0048 does it once after the upgrade.
- **A session goes back into its tree without the founder being asked.** After a WSL crash a
  chat came back in the main checkout and asked the founder whether it could enter its tree,
  made beside the repository: Claude Code asks before entering any path outside
  `.claude/worktrees/`, and no allow rule or hook ends that. `EnterWorktree` into such a tree has
  the gate move it there first (its branch, uncommitted work, records and cards with it) and name
  where it went, unless another chat or a process works in it (decision 0090).
- **A session's tree is found wherever it was made.** The board and the main-checkout refusal
  knew only trees this plugin made; now also the tree of a card the session holds, or the one
  its chat last worked in. A refused write went to a new tree beside it.
- **No advice says an `EnterWorktree` allow rule ends the prompt.** Claude Code's docs say it
  does not.
- **`make slop` refuses a definition that replaces another of the same name** in a module or a
  class, hook scripts with no suffix included (`shadowed_definitions`, budget zero). This release
  added a helper under a name `worktree.py` already used, and Python kept the new one for the
  sweep's callers without a word; the sharded suite was the first to say.

- **A done or withdrawn card goes back to the queue as the same card.** `done` was the one state
  nothing left: `resume` said "not paused", `claim` "already done", and the rest of the work was
  filed as a second card, its history split and every pointer to the first redone by hand. Its
  files, condition, order and history are kept, a line says it was reopened, and every copy in
  every tree moves, since a `done` copy left anywhere outranks the rest. Whoever holds a card
  `--after` it is told it has not landed after all (decision 0088).
- **The delivery a card was reopened over does not close it again.** The Stop gate closes a
  session's cards whose files reached the trunk, and a card reopened after its work merged would
  have closed at the end of the turn that reopened it, or been demanded closed. The reopen
  fingerprints the card's files where their work can be read back; a delivery of nothing newer
  passes over it.
- **Every refusal about a card's state names the command that works from there**, read off one
  table, and `tests/test_a_closed_card_reopens.py` runs each one from every state. A number a
  Stop withdrew says so and names `reopen`, where it said "no task".
- **A pause's blocker stays with the pause.** It rode `claim` into `doing` and `done` past it,
  and `show` printed WAITING ON over work in flight and work finished. Repair 0047 takes it off
  every card that is not paused, keeping its time.
- **A long card keeps its newest history.** Every move cut a card's body to its first 2,000
  characters, so the line the plugin appends — a reopen, a delivery in part, the agents a pause
  stopped (decision 0082) — was the first thing lost. Past the cap the middle goes: the handoff
  at the top and the last 700 characters of history stay.

## v2.14.3

The cause of three refusals fuddy recorded under 2.12.0, each over a path the session's own
card named ("nothing on the board says this session is working on"), read off the cards and
the defect records on the founder's machine.

- **A record from an earlier boot of this machine is dead.** WSL gives each start of its
  machine a new pid namespace, so every record from before a restart read as "another
  namespace, cannot tell" and stood live for the 36 hours of the ceiling: a resumed chat found
  its card held by its own record of before, and its own trees another session's.
- **A delivery closes a card only when the chat carries nothing else under it.** A card of
  170 files closed on a merge that carried six; every write under it after that was refused,
  a subagent's in its own tree among them. The chat's other open pull requests and its other
  trees with work the trunk lacks, where they touch the card's files, keep it in `doing`, and
  the card says what was delivered and what it waits on (decision 0087).
- **An attempt outlives the tree that found it.** Filed in a worktree where git ignores the
  folder, it went with the tree and the main checkout's list never showed it (recorded twice).
  Such a tree's attempts are written to the main checkout, and repair 0046 carries there the
  ones already in the trees.
- **The board lists the four paused cards set down last, and how many there are.** Fuddy's
  132, the oldest first, took the board's budget at every session start, and NEXT was cut off
  behind them.

## v2.14.2

Found by `tools/drill.py` over a copy of fuddy and its state on the founder's machine: 2.14.1
starts there cleanly, and its rule on state named on a shell line would have refused 37 of the
21,527 distinct lines fuddy's sessions ran in a week, nearly all of them reads.

- A path of the state kept in a variable is judged where the variable is used: `C=<state>;
  ls "$C"` is a read. A command handed it in its environment, or a loop over it, is still
  refused. `tr`, `paste`, `fold` and their like, and an `awk` that writes nothing, read
  (decision 0084).
- The credential scan lets through the name of an HTTP header (`"X-Csrf-Token"`): recorded on
  fuddy under 2.12.0.
- `tools/drill.py` drops an active virtualenv from the hooks' environment.

## v2.14.1

- This repository's context ceiling is 850,000, not 300,000: the large context is used on
  purpose (decision 0085, the founder's word).
- `claude-bp spend` replays under 300k, 500k and 800k, says that what a session reads again
  after a compaction is not counted, and no longer recommends a ceiling.

## v2.14.0

`claude-bp spend` says where a repository's sessions spent their tokens and what a ceiling on
the context would have left of it, this repository's sessions compact at 300,000 tokens, and
a session's older checkpoints go when it writes a new one.

### What broke

Asked how to spend several times fewer tokens with no loss of quality, and measured before it
was answered: the transcript of the session that wrote 2.13.0, read request by request.

**Most of a long session's spend was reading its own conversation again.** Claude Code compacts
a model with a million-token window near 967,000, and every request reads the whole context.
Over 271 requests with a mean context of 478,000, 73% of the spend was cache reads, 64% of
the spend fell on requests past 400,000, and output was 11%. Nothing showed it, and no ceiling was set.

**Checkpoints were written and never removed.** One per compaction, of which only a session's
newest is ever read back: a founder's clone held 169.

### What changed

- `claude-bp spend [--days N]` reads the transcripts of the repository's sessions, its trees'
  and its subagents' among them, each request once. It prints the spend by kind and by how
  full the context was, a session's first and largest context, the prefixes written again
  mid-session, and the same conversations replayed turn by turn under a ceiling of 200k, 300k
  and 400k, with the replay's own check beside it. On the session above a ceiling of 300k
  leaves 58% of the spend over six compactions and 200k leaves 55% over fourteen; nine audit
  agents' 437 requests keep 82%. It names the ceiling in effect and where it is set
  (decision 0085).
- This repository's `.claude/settings.json` sets `autoCompactWindow` to 300000. The plugin
  writes that setting nowhere else: it is the founder's (decision 0008).
- The checkpoint hook removes the session's older checkpoints as it writes a new one, and any
  session's left for thirty days.
- `+merge` names a draft pull request the message it answers named by number, whoever opened
  it: another chat's release draft, named as waiting for the founder, was refused after their
  word (#300, decision 0086).

## v2.13.0

The gate reads what a shell line does to its own state and to the trunk however the line is
spelled, a session start takes nothing that exists nowhere else, a verdict about a suite stands
only for the tree that ran it, and state several chats write at once is written under one lock.
A failed TypeScript build keeps its errors in the digest.

### What broke

Found by reading the plugin end to end beside a read-only snapshot of fuddy on the founder's own
machine (Claude Code 2.1.314, WSL, no managed settings and no sandbox, 50 defects of the plugin on
record, 46 of them a gate that refused wrongly). Each was reproduced by a test that failed before
it was fixed.

**Installing the plugin rewrote a document the founder kept.** The first session start adopted
`TODO-*.md` notes whatever their case, so `docs/todo-app-architecture.md` became a parked task.
An adopted note kept two thousand characters in its card and said the rest was "in git history":
an untracked 24 KB note came out as a 180-byte pointer, the rest nowhere.

**Levelling the main checkout wrote over an ignored file.** `git merge --ff-only` replaces an
ignored file the trunk has since begun to track, without a word.

**The sweep took commits no branch held, and edits git was told not to show.** A clean tree on a
detached HEAD went with the commits made there. A tracked file changed under `--skip-worktree` or
`--assume-unchanged` reads as clean to `git status`, and `git worktree remove` takes the edit.

**A merge spelled another way was nobody's to judge.** `gh -R owner/repo pr merge 5`,
`echo 'gh pr merge 5' | bash`, `gh api -X PUT "repos/o/r/pulls/$PR/merge"`, a `POST` to
`repos/<owner>/<repo>/merges` and `claude -p '+merge'` each merged on nobody's word, and
`git push origin HEAD:main` wrote the trunk from any branch.

**The founder's word was read out of a name.** «удали ветку feat/+merge» and `PATH=+merge`
granted a merge.

**The plugin's own state could be written by any spelling the gate had no list for.** Sixteen
went through, a glob, a variable, `perl -pi`, `dd of=`, `find -delete`, `xargs rm`,
`git checkout <commit> --` and a heredoc among them; one writes the file the founder's `+merge`
is kept in. On a filesystem that folds case, `Config.json` was not `config.json`.

**A verdict stood for a tree the suite had not run.** A branch that had just failed merged from
the main checkout, where no red record was and an older green was. A green was stamped with the
tree read once the run was over, so a commit landed during the run was green, and the pre-push
hook skipped it. Whether a package imports from outside the tree was asked of the gate's own
interpreter and not the suite's, so a `.venv` installed from another tree passed a regression.

**Chats writing at once lost each other's writes.** A lock judged stale was removed by every
waiter that judged it: of 960 updates behind a dead holder's lock one was lost in two runs of
three. Six chats recording 240 switches at once kept between 41 and 48. A session start after a
compaction wrote back the record it had read before its git calls, over what the session's agents
had counted. A card listed as untouched and claimed before the Stop gate moved it was withdrawn
with its owner on it. A hand-off wrote a pull request's record over what was written since.

**A failed TypeScript build came back with none of its errors.** `error TS2322:`, Go's `panic:`
and the lowercase `warning:` of rustc, gcc and clang were ordinary lines to the digest.

### What changed

- A `TODO-*.md` is adopted only under that name in capitals. A note HEAD does not hold as it
  stands is kept whole under `.claude/claude-bestpractice/adopted/`, and its pointer names it.
- The main checkout is levelled with `--no-overwrite-ignore`; git's refusal is on the board.
- A tree on a detached HEAD whose commits no branch holds is not swept. A tracked file changed
  under `--skip-worktree` or `--assume-unchanged` keeps its tree, named with the file.
- `shellcmd.runs` reads past gh's repository option, what `echo` and `printf` print into a shell
  is a script, and both merge endpoints of `gh api` are a merge. A shell line's `claude` whose
  words read as the founder's is refused, as a scheduled prompt is (decision 0072).
- A push that would write the default branch is refused under `protect_trunk`, naming
  `claude-bp-ship --pr`; a tag, a deletion of another branch and the session's own branch go
  through (decision 0083).
- `+merge`, `+release` and `+migration` are words of their own, never the end of a name.
- A shell line that names the plugin's enforcement state is refused unless every command naming
  it is a plain read: by path, directory, pattern, variable, redirection, a `cd` before it or a
  document an interpreter reads. Compared without case (decision 0084).
- A failure the gate watched is recorded as a run of the branch, read from every tree, and a
  green stands until a run after it fails. A green is stamped with the tree its run began on,
  and with none where the tree moved meanwhile. The shadowed-package check asks the suite's
  interpreter.
- A stale lock is reclaimed under a guard and judged again inside it, and a holder releases only
  the lock it wrote. The founder's switch file is read and written under one lock. A restarted
  session's record is changed under its lock and read again inside it. `withdraw_unplanned`,
  `amend` and `resume` take the lock a claim takes. A hand-off writes over the latest record.
- The digest reads `error TS<n>:`, `panic:` and a lowercase `warning:` as what they are.

## v2.12.0

A pause keeps the agents it stops, and its card says which to resume. What 2.11 added is fixed
where an independent review and a run over fuddy on the founder's own machine found it wrong:
an idle teammate no longer holds off every finish, a pause taken after refusals stays taken, the
trees agents worked in are put away, and the founder's board shows only a red suite that stands
and never takes the index lock. Decision drafts come only from the founder's own words, a
scheduled turn's text is read for words the way the recorder reads it, a function called `fit`
is not a focused test, and auto mode is told about a repository once.

And the defects fuddy's sessions recorded are fixed where they still stood: a session start
that crashed, ordinary code refused as a credential, a read-only query over ssh taken for a
write, a removal that lost a tree's files, and the reviewer, the dependency check, the Stop
gate's command and the pre-push hook each reading something wrong.

### What broke

Found by reviewers who had not written the code, each finding reproduced before it was fixed, and
by 2.11.0 run read-only over fuddy on the founder's machine (Claude Code 2.1.314, WSL): its doctor
passed 36 of 36, and `claude-bp status` reported 730 decision drafts waiting.

**A pause stopped the agents for good.** Asked to stop, a session stopped its background agents,
and told to go on, it started new ones that read everything again; one left running spends tokens
and its report wakes the session to carry on.

**An idle teammate held off every finish.** Claude Code keeps an idle teammate's entry `running`
for good (anthropics/claude-code#85955), and an entry with no status, or one the gate did not
know, counted as work under way too.

**A pause taken after refusals was taken once.** The Stop that took it reset the count, so every
later turn on the same pause was refused twice more.

**A tree an agent had worked in was never put away.** The agent's own tool calls leave a record in
its tree under the chat's id, which read as another session standing there.

**The board took the index lock once a minute.** `git status` writes the index back under
`index.lock`, and a commit made in that moment failed on it. Its status line said "suite red" over
a run beside a neighbour's database and over a day-old failure on other code, a read that failed
drew the board as empty, and an agent's every turn started a Python process to redraw it.

**Decision drafts were made from text nobody typed.** Every user entry of the transcript was read
at every Stop, so a task's notification and the instructions `/loop` expands to were drafted as
the founder's decisions, and a long session's transcript was read whole each turn.

**A scheduled turn's text was judged raw and recorded clean.** `+\u200bmerge` passed the check
on `CronCreate`, `ScheduleWakeup` and `SendMessage`, and was recorded as `+merge` when it fired.

**A function called `fit` was a focused test.** Four honest lines in fuddy were named, a merge
waits on a finding shown, and `def fit(self, X, y)` is the usual name in model code.

**Auto mode was told about each worktree as a repository.** The founder's settings held twelve
blocks of facts, each read at every classification.

Then fuddy's 94 captured defects were read against today's code, and every tracked text file
and its last 300 commits put through the gates that read them.

**A session start crashed.** The walk for hand-kept TODO documents entered every
`node_modules` and sibling tree before asking the skip list, and on Python 3.10 a directory
removed while it walked ended the start with `FileNotFoundError`: three times on 2.7.1.

**Ordinary code was refused as a credential.** Sixteen reports, twelve of the lines still
refused today: a parameter's type (`secret: Uint8Array,`), a parameter handed on, an operand,
a coordinate. Across fuddy's tracked text, 28 lines read as credentials, none of them one.

**A read-only query over ssh was a write.** `ssh host "psql -c \"… WHERE x > now() …\""`
ended its quoted span at the escaped quote, and `now` became a file to claim.

**A removal on a longer line lost the tree's files.** `cp -r <tree>/.claude /tmp/kept && git
worktree remove <tree>`: the gate removed the tree first, and the `cp` never ran.

**A note in an ignored folder waited on the database.** Research notes in an ignored
`research_notes/` were refused over a sibling's database three times.

**The reviewer and the checks read the wrong thing.** `split_query(f"{name} {composition}")`
was SQL interpolation, while `f"… WHERE name = '{name}'"` was not; comment words in a
manifest were packages and a Gradle coordinate was none; a jest project was told a vitest
command; a push that only deleted a branch ran the whole suite.

**Most decision drafts were another session's words.** Of the 734 waiting on fuddy's clone,
repair 0045 as first written kept 667, almost all `Another Claude session sent a message:`.

### What changed

- A pause set down while a subagent of the session still works is refused once, naming
  `TaskStop`; each agent the session stops in that turn is written on the paused card by id and
  what it was sent to do, read off `TaskStop`'s result, and `claude-bp-plan claim` lists them for
  a `SendMessage` to resume each with its own context (decision 0082).
- Only a subagent, a workflow or a cloud session whose status says the work goes on spares a
  finish; a teammate, a shell and a monitor spare none (decision 0070).
- A pause taken after two refusals stays taken until the card moves again (decision 0075).
- A chat's agent trees are removed at its finish over the records its own agents left in them,
  and never the tree its shell stands in (decision 0077).
- Every `git status` the plugin runs sets `GIT_OPTIONAL_LOCKS=0`. The status line says "suite red"
  only where `red_line` tells every session to fix it first; the pane names the other records for
  what they are. A failed or timed-out read leaves the last board, an older answer is not drawn
  over a newer one, and an agent's turn ending no longer redraws it (decision 0076).
- The ledger's cards in progress are read once per glance and per listing of agents.
- `claude-bp reindex` keeps the skill count (decision 0080).
- Drafts are made from `founder.messages`, the founder's own messages in the last 8 MB of the
  transcript.
- The check on a scheduled or sent turn reads its text through the same readers as
  `prompt-capture` (decision 0072).
- `fit(`, `fdescribe(`, `xit(` and `xdescribe(` are a test only before the description a runner's
  test call opens with (decision 0074).
- Auto mode's facts are written once per repository, under its main checkout; a block an older
  version wrote under a linked worktree is pruned at the next session start.
- The TODO-document walk prunes skipped directories and goes on past one that is gone.
- The credential scan lets through what cannot be one: a type, a name handed on, an operand or
  a chained assignment, a code name after a quoted key, `$(…)`, a `<placeholder>`, a fetch
  mode, a coordinate, `CHANGE_ME`, an example cut short, a range of numbers, `${VAR:?…}`, a
  key's id, a path, a regular expression, prose. A literal in the same places is still one.
- Shell words are quoted as bash quotes them, a backslash escaping outside quotes and inside
  double ones.
- A removal of a session's own tree on a line that does more is refused, nothing removed, the
  removal named to run alone (decision 0042).
- A write of files git ignores passes while a sibling holds the database.
- `sql-interpolation` reads a string to the quote that opened it, starting with a statement;
  triple-quoted strings are not read, as before. Comments in a manifest are skipped and
  `"group:artifact:version"` is a package. A package.json that uses jest is told jest with
  `jest-junit`. The pre-push hook passes a push whose every ref is a deletion.

`migrate._REPAIRS` gains 0045: the decision drafts made from text nobody typed go, read off their
quotes: harness envelopes with nothing of a person's beside them, a hook's or the harness's own
line (another session's message, a skill's expanded text, a compaction summary, an idle notice),
a command's expanded text. A person's words and every resolved draft stay. Run by the branch over
a copy of fuddy's clone and state, it dropped 464 of 734; of the 270 kept, five are skills' text,
which no rule over the text alone tells from a founder's heading. The agent trees 2.11 kept are
named on the board as any finished tree is, for `claude-bp sweep`. An installed pre-push hook is
refreshed at the next session start, as every version's is.

## v2.11.0

What current Claude Code, DeepSeek Harness and this autumn's research showed this plugin
missing. A fork is no longer asked for a tier, a gate that cannot run refuses, a turn that
waits on its own agents is not judged as a finish, and the compaction summary is told what to
keep and is never read as the founder's word, nor is a prompt a session schedules. The commit
reviewer names what fakes a green run, a pause ends a turn only on the founder's words, the
founder sees the board beside the chat, an agent is told its card and its tree is put away
once spent, and the stage is no longer probed on every tool call for what cannot move it.

### What broke

Found by reading Claude Code's hook reference and changelog through 2.1.319 against what this
plugin does, beside DeepSeek Harness (`dsh`, August 2026), whose compaction and goal loop take
the same questions on.

**Every fork was refused once.** Claude Code runs forks by default, in VS Code and the desktop
app since 2.1.302, on the session's own model whatever the call names. The tier rule looked a
fork up as an agent called `fork`, found nothing pinning a model, and refused it, so the session
added a `model` the harness discards and spawned again.

**A gate that could not run let every call through.** Claude Code runs a tool on any exit but 2.
`hookio.guard` turns a failure inside `pre-tool` into a refusal, and nothing turned one before
it: a library that does not import, a missing `python3`, the fifteen-second timeout.

**A turn waiting for its agents was judged as finished.** Agents run in the background by
default since 2.1.232, and a session that hands work to three of them ends its turn to wait.
The Stop gate ran the suite over files they were still writing, filed UNVERIFIED for work not
done, withdrew the card a message had opened as unplanned, and handed back the leases and the
tree under them. Stop carries `background_tasks` for exactly this; nothing read it.

**The checkpoint told the compaction summary nothing.** Claude Code uses a PreCompact hook's
stdout as the summary's instructions. This one printed `{"continue": true, "suppressOutput":
true}`, fields the event discards; the keep-list reached the summary only through the hooks
module, which is off wherever mods are.

**A scheduled prompt could carry the founder's word.** Claude Code fires UserPromptSubmit for a
scheduled task, a `/loop` iteration and a message from another session, with nothing telling
such a turn from one the founder typed, and `prompt-capture` records `+merge` and gate switches
from that event. A session could schedule `+merge` a minute out.

A second pass, against the papers and plugins of October and November 2026, found the rest.

**The compaction summary could grant `+merge`.** Claude Code writes it as a `user` entry with
no `origin`, the shape this plugin reads by its text, and the summary is told to keep the
founder's words: a `+merge` it repeated was a new word under a new id, given by nobody. arXiv
2610.29869 measured 87–100% of forged approvals surviving compaction where roles are flattened.

**The reviewer caught one way to fake a green run, a skip.** A test command that cannot fail, an
`__eq__` equal to anything, a test that exits the process, a conftest hook that rewrites the
outcome, `assert True` and a return before the assertion all went by; arXiv 2610.12822 found
exactly these passed between agents through code and memory.

**Any pause ended a turn.** A pause skips the suite because it carries the founder's word, and
nothing checked that it did: a blocker of twelve characters, any twelve, ended a turn over a
red suite with no run and nothing on record.

**The founder saw the board only through a session,** once per session start, and asked each
of three to eight what it was doing, a turn each. The VS Code extension runs no custom
`statusLine` command.

**Trees made for agents piled up.** Claude Code keeps the worktree a WorktreeCreate hook made
for a subagent or a workflow agent and leaves its removal to the hook's author; only
`claude-bp sweep`, asked for, took them.

**An agent did not know the card it worked under,** so the files the finish measures drift
against were invisible to the one writing them.

**The board spoke to the model in orders.** Claude Code asks for injected context written as
facts, since text framed as instructions can trip its prompt-injection defences.

**Nothing counted whether a skill was read.** Its description rides in every request and its
body loads only when the model picks it; JetBrains found one plugin's skill self-activated
zero times in ten sessions.

**The stage was probed in full on every tool call.** Django and Alembic migrations never spell
`create table`, so up to two hundred were read, each whole, on every Bash, Edit and Write,
beside a `git rev-list --count` for a number nothing read.

### What changed

- `subagent_type: "fork"` names no tier and is not refused for it; it still counts toward
  `subagent_fanout` (decision 0068).
- The `pre-tool` entry says `"onFailure": "block"`: Claude Code 2.1.295 and later refuse the
  call when the gate cannot start, crashes before its guard or times out (decision 0069).
- A Stop whose `background_tasks` names a running subagent, workflow, teammate or cloud session
  runs no suite, files nothing, demands no pull request, and keeps the card, the leases and the
  tree; what the other sessions are owed is still asked. A background shell or monitor spares
  nothing (decision 0070).
- The checkpoint prints the keep-list as plain text, with this session's claimed cards by id,
  title and condition; the hooks module's `session.compact` is gone (decision 0071).
- `CronCreate`, `ScheduleWakeup` and `SendMessage` are refused when their text would grant
  `+merge`, `+release` or `+migration` or throw a gate switch. A word in backticks is named, not
  given, and goes through (decision 0072).
- A transcript entry marked `isCompactSummary` or `isVisibleInTranscriptOnly` is never read as
  the founder's message. The summary is told to keep their words in backticks, the agents still
  running, and to merge an earlier summary rather than copy it forward (decisions 0073, 0071).
- The commit reviewer reports six more classes: a test command that cannot fail, an `__eq__`
  answering True, and, in test files, a test that exits, a hook that rewrites a result, an
  assertion that cannot fail and a return before the assertion. Focused and skipped tests are
  read in more runners' spellings. Reported, never blocked (decision 0074).
- A pause ends a turn without what a finish owes when its blocker quotes a message of the
  founder's, or after the Stop gate has refused the session twice in a row; any other pause is
  judged as a finish, and the refusal says why (decision 0075).
- The hooks module keeps a status line of the other live sessions, the pull requests waiting
  for `+merge`, the blocked ones and a red suite, and `/sessions` opens a pane with a row each.
  Read at every turn's end and once a minute, at no token cost (decision 0076).
- A Stop the gate lets end, with none of the chat's agents at work, removes the trees made for
  them that nobody stands in, with an empty `git status` and their work in the trunk;
  `remove_finished_trees` switches it off with the rest (decision 0077).
- A subagent's brief names the cards its session holds: id, title, condition and files
  (decision 0078).
- The board's header states that held files are refused to every other session, where it said
  not to edit them (decision 0079).
- `claude-bp status` says how often each of this plugin's skills was read since the count began
  (decision 0080).
- A gate resolving the stage skips what cannot move the stage the ratchet holds: nothing is
  probed at revenue, migrations are not read at traction, and commits are not counted at all.
  `claude-bp status` still probes everything (decision 0081).

No `migrate._REPAIRS` step. None of the fourteen leaves state behind: a card an older gate
withdrew under running agents cannot be told from one no work followed, and stays withdrawn;
the agent trees an older version left are `claude-bp sweep`'s to remove, as they were.

## v2.10.0

The founder's `+merge` covers the pull requests the message it answers names, a pull request a
chat opened stays that chat's however its record was filed, and a database that drops connections
no longer files the code as red.

### What broke

**One `+merge` merged the first of two pull requests the session had opened and named (#295).**
The session opened #1139 and #1140 itself with `gh pr create`, named both by number and link in
its message, and was answered `+merge`. #1139 merged. #1140 was refused, "it was found on GitHub,
opened by no session here", and the founder had to say the word again. The refusal had promised
the word allows "every pull request you have open, and every one you showed them by number since
their last message". #1140 was both, and the word counted it as neither:

- A pull request named in the message counted for nothing. Only one looked at with `gh pr view`,
  read with the GitHub tool or refused to the founder did, though those are the ones the founder
  may never see.
- A line that makes its branch and opens the pull request in one go, `git checkout -b fix/timeout
  && … && gh pr create`, is read by the hook before it runs, on the branch the session stood on.
  That branch already had its pull request, so nothing was filed for the new one. Whenever the
  call's result never came back, the Stop gate then found #1140 on GitHub and filed it as nobody's.

**The gate's pytest on a database that dropped connections was filed as the code failing (#289).**
Behind Docker's proxy on WSL the shared database at 5432 dropped connections. Whole files ERRORed
at setup with `psycopg.OperationalError: server closed the connection unexpectedly`, in different
files on every run, and the second run of the errors (decision 0034) met the same proxy. The red
record held a merge the founder had said `+merge` to, and only a pass on that database could clear
it. The project's own `make test`, on a database of its own, passed 11162.

### What changed

- The Stop gate reads the message that ended the turn (`last_assistant_message`) and notes the
  pull requests it names: a link to one of this repository's, or `#<number>` where a pull request
  open on record here carries it. The founder's next `+merge` names them, as it names one the chat
  looked at (decision 0066). A bare number nothing here records names nothing, since it is as often
  an issue, and a word naming only an issue would lose the one merge it allows.
- A `git checkout` or `git switch` before `gh pr create` on the same line decides which branch the
  pull request is opened from, and one this cannot name (`git checkout "$B"`, `git checkout -`)
  files it under no branch rather than the one the session stood on. The same holds for
  `gh pr close` and `gh pr ready` that name no pull request.
- A pull request GitHub has and no hook filed is recorded as the chat's whose turn it is where that
  chat ran `gh pr create` in this tree shortly before GitHub created it (`createdAt`).
- The merge refusal says what the word allows: what the chat has open, and what it put in front of
  the founder since their last message, named in the message they answer by its link or by a
  `#<number>` on record here, looked at with `gh pr view`, or refused to them.
- A run of the gate's own pytest in which every test that broke ERRORed on a connection to a
  server, lost or refused, and did again on its own, is no verdict on the code: nothing is filed
  red or green, and the finish is UNVERIFIED, for the founder's `+merge` to decide (decision 0067).
  What counts is the error's message, as the driver or the socket says it; a failed assertion, or
  any other error beside it, keeps the run red.

`migrate._REPAIRS` step 0044 drops a red record of the gate's own pytest whose kept reports say
every test that broke lost its connection. A pull request already filed as nobody's stays so;
named in the message the founder answers, the word covers it.

## v2.9.0

The founder's `+merge` covers a stack's pull request that GitHub closed and that was opened again
on the same branch and commit, and a merge the word does not cover is told what the word said in
that chat was used on, never another chat's word.

### What broke

**A refusal after the word ran out pointed at other chats (#293).** The founder said
`+merge +release` once for a stack of four pull requests, none of them open yet: the one merge
decision 0010 makes of a word said with none open. A later merge of the stack was refused with
"the founder's `+merge` on record names #1108, feat/growth-after-value, #1044, and not this
merge: it was said to …". Those were other chats' pull requests, left by their words in the pool
the clone keeps, while the word said in this chat had gone on its own merges. Nothing kept what
a word was used on.

**A stack's pull request opened again was not covered (#293).** The word then named #1120 and
#1121. #1120 merged with its branch deleted, so GitHub closed #1121, whose base it was, and it
never reopens such a one: the same branch and commit came back as #1124. The word names a pull
request by the moment it was opened, so #1124 was new to it, and its merge was refused by number
and by branch.

### What changed

- A `+merge` records, on each pull request it names, the commit its branch is at. A pull request
  opened on a branch whose one named by the word was closed is covered by that word where it is
  opened into another branch than the closed one was, and the branch is still at that commit
  (decision 0065). One opened into the same branch is what a branch opens once its pull request
  merged where no hook heard it, or once the founder closed it, and is put to them again (#279).
- A pull request's record keeps the branch the call that opened it named as its base (`into`:
  `--base` or `-B`, or the tool's `base`). What a merge is judged against stays as it was.
- A merge the word does not cover is told what the word said in this chat was used on, and
  what of this chat's it still names. Another chat's word is the reason given only where none
  was said in this one, and a pull request opened after the word is said to be, read off the
  log of words heard.

No `migrate._REPAIRS` step: a record or a word from before this version carries no commit and no
`into`, and the word carries nothing for it, as before. A refusal names what a word was used on
from the first merge after the upgrade.

## v2.8.1

A pass of the gate's own pytest clears its red record in a tree that also holds Vitest tests, a
red record another branch left in a tree no longer refuses the merge of the branch checked out
there, and an error from Parallel lets a search go on to Exa and WebSearch.

### What broke

**A red pytest record that no pass of pytest could clear, beside a Vitest suite (#290).** The
repository held 27 pytest tests in one folder and a large Vitest suite. The Stop gate's own
`pytest` went red on branch A, and the test was fixed. On A, `claude-bp verify` ran pytest, 27
passed, and the verdict was `pytest passed 27 test(s), but this tree declares 1365`, "something
narrowed the run", UNVERIFIED, with the record still on. The count a run of the gate's own is
held to was taken over every language, so the Vitest tests read as tests pytest had been kept
from, and no pass of pytest could reach it.

**Another branch's record refused this branch's merge (#290).** On branch B, checked out in the
same tree after A and with its CI green, `+merge` was refused over A's record, and `claude-bp
verify` there ran nothing and named A: the merge check asked about every record in the tree,
the command about this branch's.

**A red record carried a bar that was not its own.** The marks it keeps — the tests its run
executed, the tests the tree declared — came from the record before it whatever branch that was
about, so a branch with fewer tests than the one before it could never clear its own. And a
record counted over every language, as every record was, would have carried its 1,365 onto the
next pytest record of the same suite.

**Search was left with no tool once Parallel hit its free-tier limit (#291).** Exa waits until
its loop has searched through Parallel, and only a search Parallel answered with results counted.
Its rate-limit error did not, so Exa was sent back to Parallel, and WebSearch, which goes from
Parallel to Exa, was refused with the same "search with Parallel first" when its call to Exa was.
Research subagents had no search for the rest of the run.

### What changed

- A run of the gate's own is held to the tests its runner runs: pytest to the tree's `.py` test
  files, `go` to its `.go` ones. A pass that reaches them is the run that went red passing, and
  clears its record. Where the tree also declares tests in other languages, which nothing the
  gate drove ran, the finish stays unverified as before, writes no green record (a push would
  skip its own run on one), and the verdict names those tests instead of a narrowed run
  (decision 0064).
- A red record of the gate's own run counts the tree's tests in its runner's language and says
  so (`declared_in`), and a suite that has shed tests is judged in that language: Vitest tests
  added do not hide a Python test deleted, and Vitest tests deleted do not hold a pytest record.
- A red record keeps the bar of its own suite on its own branch: nothing is carried from another
  branch's record, or from one counted in other languages.
- A red record another branch left in the tree no longer refuses the pull request or the merge
  of the branch checked out there, and `claude-bp verify` there exits 0, saying the record is
  that branch's and is cleared with it checked out (decision 0064).
- A search Parallel answered with an error, its rate limit among them, counts as a search
  through Parallel: Exa is let through, and WebSearch goes on to Exa and then to itself
  (decision 0049). The refusal that sends Exa back says so.

No `migrate._REPAIRS` step. A record an older gate wrote carries no `declared_in`, is read as
counted over every language, as it was, and is cleared by a pass of the gate's own run under the
rule above; the next record a gate writes counts in its runner's language. A record that already
carries another branch's count keeps it: where that branch declared more tests than this one,
the refusal says no run clears it, and that it is the founder's to decide.

## v2.8.0

A red suite record says which run clears it, and `claude-bp verify` makes that run on request,
where the plugin watches it: the founder's own test command where they declared one. Their
`test_command` now clears the record of a suite the gate only detected.

### What broke

**A red record that no green run cleared blocked the merge (#287).** The Stop gate's own `pytest`
in `backend/` ran on the shared database at 5432, met 137 dropped connections behind Docker's
proxy on WSL, and was recorded red. In the same tree the session then ran `pytest` from
`backend/`, `pytest -n auto` and `make test`: 10969 passed each time, exit 0. The record did not
change, and `gh pr merge` went on refusing with "that same command passing clears it".

Only a run this plugin makes is evidence, and nothing said so: a Stop's and a push's were the
only such runs, and neither could be asked for. The Stop gate repeats a failure it has seen on an
unchanged tree for an hour (decision 0013), and the session at the merge had been told to stop.
The pre-push hook records the repository's suite, never `backend/`'s. And `backend/` was a suite
the gate had only detected, so the founder's `test_command` could not clear its record, as it
would have before the guess; a `test_commands` entry for the path was named as clearing it, and
nothing ever ran one where its pass would.

### What changed

- `claude-bp verify` makes, now, the run whose pass clears this tree's red record, where the
  plugin watches it: the founder's `test_command` or `test_commands` entry where it answers for
  the gate's own run (decision 0035), run as written, `make test` with whatever it sets up
  included; the run that went red otherwise. It is recorded as the Stop gate records its runs,
  under the same count guards, and the failure remembered for the tree does not answer it. Its
  exit status is the record's: 0 once none stands, 1 while one does. Ended by `SIGTERM` or
  `SIGHUP`, it ends the suite it started. The plugin's own command, so it needs no permission
  prompt (decision 0063).
- It runs only for a record it can clear. With nothing on record it runs nothing and writes no
  green. A record of another branch, left in a tree that moved on, is that branch's code to
  clear, and is named so. A record whose suite is gone from the tree, or has shed tests since it
  went red, no pass can clear: the refusal says why and that it is the founder's to decide.
- The merge refusal, the board, the Stop gate's red verdict, a failure repeated from memory and
  the pre-push hook's report each name that run, and say a run in a session's own shell is not
  watched and clears nothing. A record of the gate's own run is called that, with its suite.
- The founder's `test_command` passing clears the record of the gate's own run in a suite the gate
  only detected, as it did before suites were detected (decision 0012). A suite they named in
  `test_commands` is still its own command's to clear.

The Stop gate still drives the runner itself for a finish: the project's recipe is a session's to
edit, and the witness exists because recipes were forged. `claude-bp verify` running their
command is decision 0035's clearing route, made something that can be asked for.

No `migrate._REPAIRS` step: no state an older version wrote changes meaning, and a 2.7.1 red
record is cleared by `claude-bp verify` or the founder's command like any other.

## v2.7.1

`claude-bp sweep` says why it keeps each tree the board named, and build output and logs no
longer keep a finished tree.

### What broke

**The sweep was silent about why it removed nothing (#285).** It printed `nothing to remove`
over six trees the board had named as finished. Every one was kept for ignored files no other
tree had, and in five of them those were only `backend/logs/`, `logs/` and Android `build/`
directories: decision 0039 counted build output as regrowing, and the code never did.

### What changed

- `claude-bp sweep` prints `kept <path>: <why>` for each tree the board named and it leaves:
  the ignored files no other tree has, a submodule, a directory already gone, a detached HEAD,
  or git's refusal.
- Build output and logs regrow: `build`, `dist`, `target`, `.cxx`, `Pods`, `DerivedData`,
  `coverage`, `htmlcov`, `logs`, `log` and `*.log`. A directory git reports whole, because
  nothing in it is tracked, regrows when everything in it does (decision 0062).

No `migrate._REPAIRS` step: nothing on disk changes meaning; the next sweep or finished turn
reads the trees as they are.

## v2.7.0

Context economy without losing what matters, search through the plugin's own Parallel and Exa,
the founder's word read where they write it, and a plugin that stays true and bounded with many
sessions on one clone. A long successful test, build or install reaches the model as a digest
with the whole kept on disk; WebSearch is answered by Parallel first and Exa next; `+merge` and
`+release` count in an ordinary sentence and together in one message. A pull request GitHub
merged is settled by the number in the trunk's history, the plugin's logs keep only what is
read, the gates' suites take turns on one machine, another tree's stash is not taken, and what
audits of a founder's clone and machine found the plugin had left there is cleaned up.

### What broke

**A passing suite filled the window.** A verbose `pytest` of 10,153 tests printed 2.5 MB, and
the model read twenty thousand lines of `PASSED` to find one summary line, re-read on every
turn until a compaction threw it and everything around it away.

**The gate ran pytest outside the project's environment (#282).** A uv project in `backend/`
was driven with the first `python3` on PATH, and two failing of two were filed over a suite
`uv run pytest` passed 33 of 33.

**The founder's `+merge` could not take a review finding off a merge (#283).** A new test
guarded by `skipif(not _db_ok(), …)` was flagged as a skipped test, and after the refusal was
read and answered with `+merge` the same merge was refused with the same list.

**A word had to be a line of its own.** `+merge +release` on one line granted neither, and
`всё ок, +merge` granted nothing.

**To message another session, a session asked them all.** The board named sessions once, at a
session's start, so one started later was a bare name in `ListAgents`.

**What a founder's machine had kept.** A red record a 1.72.0 gate wrote a month earlier told
every session started in the main checkout "Fix it before new work" over code 103 commits on;
a session start died on a card a sibling had moved since it was read; the decision-draft inbox
had grown to 10.9 MB; 170 tokens of killed runs and 362 inboxes of gone sessions stayed; and a
compaction read a 1.1 GB transcript whole to find the founder's last messages, taking a tool's
result for one of them.

**What a founder's clone had piled up.** 24 trees, 22 GB, stood over branches whose pull
requests had been squash-merged, and the board named none of them, since ancestry never says a
squashed branch is in the trunk. Ten migration numbers were held twice over, each pair by two
sessions that took "the next number" from the same trunk. And a subagent's map was ranked by
reading every source file of the repository on every spawn, the same generic map for every task.

**What the plugin's own records said.** Sixteen of the clone's eighteen open pull-request
records were pull requests GitHub had merged up to ten days before, offered on every board as
ready to merge; twelve of twenty-two without a number had been opened by a `gh pr create` Claude
Code put in the background. The pull-request log held 1,016 rows for 281 branches and the open
items 1,298 rows for 848, three in four about deleted branches; 256 of 290 green records were for
branches gone after their merge; and every gated write read 700 cards to learn what one session
held. «checkpoint save/restore» in a rule was reported on every start as a file that is not here.
And the main checkout stood 107 commits behind `origin/main`, since nothing moved it. Auditing
it, copying the plugin's logs out to `/tmp` was refused as a write to them, twice, while `cp -t
<the plugin's state> x` would have written there unseen.

**Six to twelve sessions on one machine.** Each Stop started its suites the moment its turn
ended; the load reached 30 to 44 on 24 threads, suites that pass alone were filed red, and the
machine went down twice in a day. And `git stash pop` in one session's tree took the unfinished
work another tree had stashed, since every tree of a clone shares one stash list.

### What changed

- The plugin is a mod too: `hooks/hooks.json` names `hooks/bestpractice.ts`, which runs inside
  Claude Code and asks the plugin's library through `claude-bp-mod`. Where mods are off it is
  not loaded and every hook works as before.
- A test suite, build or install that succeeded and printed 6,000 characters or more reaches the
  model as a digest: its summary, every error and warning line, head and tail, and where the
  whole is kept (`.claude/claude-bestpractice/out/`, out of git, forty for a week). Any other
  output Claude Code would have cut to 2 KB gets one too; reads and failures never do.
  `compress_output off` switches it off (decision 0048).
- The plugin ships Parallel's and Exa's search servers (`plugin/.mcp.json`, no key needed).
  WebSearch is answered by Parallel, then Exa, then itself; Exa waits for a Parallel search;
  every query is refused if it carries a credential; Parallel's and Exa's tools run without a
  prompt. `route_search off` switches it off (decision 0049).
- `+merge`, `+release` and `+migration` count in a sentence and together, except in a clause
  that refuses, defers or conditions them, in a question, or quoted (decision 0047).
- A `+merge` sent after a refusal listed review findings takes them off that pull request's
  list; `skipif` with a condition is no longer a skipped test (decision 0052).
- The gate runs pytest through `uv run --frozen` in a uv project, else in the project's own
  `.venv`; a uv project's detected test command is `uv run --frozen python -m pytest -q`
  (decision 0053).
- `ListAgents` says what each other session on the repository is doing, and the board says
  `SendMessage` reaches each by the name its row starts with (decision 0050).
- A subagent spawned below `subagent_min_model`, `sonnet` by default, runs on it (decision 0051).
- Compaction is told to keep the founder's requests and words, the cards, the failing tests and
  the paths of kept outputs.
- A red record older than a day, about other code than the tree it is read in, is shown as
  unconfirmed and asks for a run instead of stopping new work.
- `/plan`, `/review` and `/status` are the founder's to type and are no longer listed to the model.
- A tree nobody is in is named as finished when its branch's work is in the trunk by patch or by
  content too, so trees over squash-merged branches are named; `claude-bp sweep` removes the
  ones the board names (decision 0054).
- A merge is refused while the pull request adds a numbered migration under a number the trunk
  already gave another file, and the refusal names the next free number (decision 0055).
- A subagent is handed a map ranked for its own task when it is spawned. The map lists files
  through git and keeps what it read of each blob, so a repository of 2,000 sources is mapped in
  a third of a second once warm.
- An open pull request whose number the trunk's history names as merged, `Title (#N)` or `Merge
  pull request #N`, is settled as merged. One whose number no hook heard is asked of GitHub at
  the Stop on its branch. The pull-request log and the open items are cut down to what can
  still be read once they pass a size, under a lock their writers take; an item about a branch
  that is gone is not shown; a branch's green and run records go with it; and the board reads a
  card only when it is the copy that answers, in the state asked for (decision 0056).
- `git stash pop`, `drop`, `clear` and `branch` of an entry another branch stashed are refused,
  naming `git stash apply`, which leaves it on the list (decision 0057).
- The suites the Stop gates of one clone start take turns: as many at once as fit in half the
  CPUs at `witness_cpus` each, each pinned to CPUs of its own (decision 0058).
- A dead end's number is not one the trunk already holds.
- A tool an MCP server offers that writes files, the reference filesystem server's and Serena's,
  is judged as the `Write` of the file it names, and a move as `mv`; the gate never approves one
  in its server's place (decision 0060).
- A copy is read off the words the shell hands it. `cp <file> "$W/copy/"` and `cp -t /tmp <file>`
  are no longer refused as writes to the file they only read; `cp -t <dir> x`, and a `cp` whose
  operands are all quoted, are judged as the writes they are; and `mv` counts the sources it
  takes away.
- `claude-bp status` says what the founder's instructions cost in every turn as Claude Code loads
  them: `CLAUDE.md` and `CLAUDE.local.md` with what they import, and every rule without `paths:`
  at any depth, largest first, in rough tokens; a path-scoped rule is counted on its own line.
- A session starting in the main checkout fast-forwards it to the trunk it lags, before its
  baseline is taken, where no other live session is in it; a refusal is named (decision 0061).
- Every field the gates read is held against the hook payloads Claude Code 2.1.314 sends, and
  `make payloads` captures them again after an upgrade; the always-on budget counts a command
  the model is shown.
- Once git has removed a tree, the processes still running in it are stopped, and the removal
  names them: the founder's own, never the gate, its parents or a Claude Code session; through
  `/proc`, so nowhere it is missing (decision 0059).
- A rule's `word/word` is judged as a path only under a directory the tree has or ending in a
  file name, and a path starting with a dot is read whole.

Repairs: `0008-collapse-the-decision-inbox` runs again (revision 2) and the inbox now collapses
itself past 256 KB; `0042-let-go-of-what-dead-runs-and-sessions-left` removes tokens of killed
runs and inboxes of sessions that are gone; `0043-cut-the-logs-down-to-what-is-live` settles the
pull requests the trunk names as merged and cuts the logs and the records of gone branches.

## v2.6.0

The Stop gate checks after the turn, in the background: the founder can write to the session the
moment it answers, and a refusal or a question wakes the session instead of holding the turn. A
second pull request opened on a branch is a new one, and a `+merge` the founder said for the first
no longer merges it.

### What broke

**The founder could not write while the gate ran the suite.** The gate held the turn open for the
whole run, minutes in fuddy and the hook's quarter hour in this repository, and the client the
founder works in takes no message while a hook holds the turn. 2.5.0 stopped the run for a
message typed during it (#277); in that client there was no message to hear.

**A `+merge` said for #279 merged #280.** #279 merged where no hook here heard it, so its
record stayed open. #280, opened on the same branch, was stamped onto that record and took over
when it had been opened, and the founder's acceptance of its finish with it: the word said for
#279 named #280 too, and the merge went through though nobody had shown it to them.

### What changed

- Claude Code runs the Stop gate once the turn is over (`asyncRewake`), with an hour for the run.
  What it refuses, asks or hands off wakes the session with an exit of 2, and a finish it lets go
  is recorded as before (decision 0046).
- A run stops as soon as the founder writes to the idle session or the session goes back to work
  for any other reason, and is recorded as cut short, as one stopped for the founder's message is
  (decision 0044).
- A `claude -p` whose process ends with its turn stops the gate with it; its work is judged by the
  green a merge needs.
- A pull request opened on a branch whose open record names another number settles that record
  and is filed as opened now. GitHub keeps one open pull request per head and base, so the first
  has been merged or closed by then. A word said before the second was opened does not name it
  (decision 0023).

No `migrate._REPAIRS` step: nothing on disk changes meaning, the hook entry changes with the
plugin, and a record that took over another's number cannot be told apart now.

## v2.5.2

From outside every repository, a session is the session of the tree it last worked in: the
founder's word typed there is heard, a merge from there is judged with the word said in the
tree and settled once it has run, and a tree that is gone no longer lets a call through
unjudged.

### What broke

**2.5.1 judged a call from outside, and nothing else looked.** Only the tool-call gate placed a
call away from the shell's directory, and there the session was the bare harness id, which holds
none of its records. The founder's `+merge` typed while the shell stood in `/home/user` was
dropped, a merge from there was refused for want of the word said in the tree, and nothing
settled one that ran: #279, merged from `/home/user`, stayed open on the board with its card in
`doing`.

**A tree that is gone named no repository.** A worktree removed while the transcript or the
project still named it, a directory a write was about to make, and a shell standing inside
`.git` were taken as they were. None of them is a working tree git can answer for, so the call
went through unjudged, as before 2.5.1.

### What changed

- `pre-tool`, `pr-opened` and `prompt-capture` place a call the same way, and the session is
  known there by that tree: the word, the pull requests and the cards are the ones it holds
  there (decision 0045).
- A directory gone from disk is read as the tree that holds it: a removed worktree as its
  clone, a directory a write is about to make as its repository, a place inside `.git` as its
  working tree.

No `migrate._REPAIRS` step: a pull request a merge from outside left open is settled by
`reconcile` once its work is on the trunk or its branch is gone (decision 0038).

## v2.5.1

The tool-call gate judges a call by the repository it acts on, not only by where the shell
stands, and a `TODO` inside a Python string is no longer unfinished work.

### What broke

**From outside every repository, nothing was judged.** The gate found its repository from the
shell's directory and stood down when that was none. A session left standing in `/home/user`
deleted `.claude/claude-bestpractice/failing-suite.json` of a clone by absolute path, one of
the records no session may touch, and a merge with the GitHub tool from there was judged by
nothing: 2.4.1's own release merged that way, over a red record still on its branch.

**A fixture was refused as unfinished work.** The marker check read lines as text, so a test
writing `"x = 1  # TODO: fix this"` into a throwaway repository was refused at Stop, and the
turn was let go UNVERIFIED over it.

### What changed

- From outside every repository, a call is judged by the repository of the first path it
  writes or deletes; failing that, the project the session was started in
  (`CLAUDE_PROJECT_DIR`); failing that, the last directory in a repository the session's
  transcript says it worked in. A call that touches no repository is still none of the gate's
  business (decision 0045).
- In Python, `bare-todo` and `placeholder-return` count only on lines that hold a comment, read
  with `tokenize`; a file that does not tokenize is read as text, as before.

No `migrate._REPAIRS` step: nothing on disk changes meaning.

## v2.5.0

`+merge` answers what the chat put in front of the founder: each pull request it showed them by
number since their previous message merges on the word, as its own open ones do. What the
founder types while the Stop gate runs the suite is no longer held behind the run: the run
stops and the turn ends for their message. An unverified finish is filed under the work it was
about, and a missing pytest in this repository is a suite that never ran, not a red one.

### What broke

**One word, one merge, for pull requests the chat did not open.** Asked to close the hanging
pull requests, a session with none of its own open checked #936, #941 and #967 and listed
them. The founder answered `+merge`; #936 merged, #941 was refused as having no word (#276).
#967, opened by another chat, was refused after every `+merge` in the chat that had shown it
(#272): the word named only the pull requests its own chat had opened.

**The founder's message waited behind the gate's run.** The Stop gate runs the suite while the
turn is still open, and in fuddy that was five minutes of pytest and a minute of jest at a
finish. What the founder typed meanwhile, `+merge` included, reached the session only once the
run ended, or after Esc (#277).

**An unverified finish was titled with whatever the founder said last.** A finish after "pause
for four hours" was committed under `attempts/` as a failed attempt by that name.

**A missing pytest was a red suite nobody could clear.** `make test` stopped at its
`needs-pytest` guard, in words the Stop gate did not read as a missing runner, so it was filed
as `make test` failing. This repository's suite outlives the Stop hook, so no later run could
clear it, and the merge gate refused over a suite nothing had run.

### What changed

- `+merge` also names each pull request the chat showed by number since the founder's previous
  message, one sent into a running turn included: `gh pr view`, `checks` or `diff` of it, the
  GitHub tool reading it, or a merge of it refused to the founder. A recorded one is named by
  its record, any other as `#<number>`, kept by later words until it merges or is recorded
  closed; each merges once. A listing, a draft, one recorded as merged or closed, another
  chat's pull request this chat never showed, and another repository's numbers (`-R` however
  joined, a URL, `GH_REPO`, the tool's owner and repo, a `cd` into another clone) name nothing,
  and with nothing named the word is still the one merge. `pull_request_read` now reaches
  `pre-tool`, which lets it through uncounted (decision 0043).
- Which repository a `gh` line names is read off its `gh` calls alone: `grep -R pattern` was
  read as naming a repository called `pattern`, and asked git for the remotes. A pull
  request's URL names its repository too, whatever follows the number (`/files`, a comment, a
  query), so `gh pr ready`, `close` or `merge` of another repository's URL leaves this clone's
  record of the same number alone: a merge of one was judged by that record's blockers and
  settled it as merged. A remote that is a local path names no repository.
- A suite the Stop gate runs stops, with what it started, as soon as the founder types into the
  session: the gate reads the `queue-operation` entry the harness writes to the transcript the
  moment a message is queued (measured on 2.1.302), and a task's notification is not the
  founder. With nothing else to refuse, the turn ends for their message. The run is no verdict:
  nothing red, green or UNVERIFIED is filed, and no note is asked for. It is recorded as cut
  short with its tree, which the merge check and the ship report read as no green on the branch
  until a run passes or fails; a green of the whole suite on that very tree still stands. A
  refusal the turn ended on is still asked about once (decision 0014), and their message then
  reaches the session with its next call (decision 0044).
- A `cd` into a sibling worktree nested in the main checkout's directory, where Claude Code
  makes them (`.claude/worktrees/<name>`), is no longer refused as a step into the shared
  checkout: the harness runs the shell there (measured on 2.1.302). A directory of the main
  checkout's own is still refused.
- An unverified finish's attempt is titled by the cards the session holds, or "unverified
  finish on <branch>", and its reason is cut at a word.
- This repository's `needs-pytest` guard says `pytest: not found`, which the gate reads as a
  runner missing rather than as code failing.

One `migrate._REPAIRS` step, 0041: the red `make test` record this repository's
`needs-pytest` guard left before this release, with no test run, is dropped at the next session
start. Nothing could clear it: the suite outlives the Stop hook, and the pre-push hook runs
`make check`. A suite that ran and failed stays red; every other repository has no such guard.

## v2.4.1

A line that merges is one merge the gate can read, so a second merge no longer rides the first
one's word. A branch that carries nothing of its own is not asked for a pull request, a refusal
says what the founder's word does cover, a session that removes the tree it stands in is told
how to leave it, and a resumed chat's own hooks stamp it alive.

Found working the three open issues, with reproductions against 2.4.0 and two measurements of
Claude Code 2.1.301 itself. An independent review of the release then read its new shell reading
against bash and found it wrong in places; every line below was checked against bash 5.2.

### What broke

**A second merge on a line merged on nobody's word.** The gate judged the first `gh pr merge` on
a line and nothing past it. With the word on #48 only, `gh pr merge 48 && gh pr merge 49` was
approved by the plugin itself, with no prompt. A merge in a loop, a condition or a group, behind
`!`, `xargs`, `sudo`, `exec`, `eval` or `sh -c`, in a heredoc fed to a shell, inside `"$(…)"` or
through `gh api` was no merge to it at all, and auto-merge through the GitHub tool went through
unasked. Behind `| tail` a
failed merge read as done, spending the word over a pull request still open; `--squash 2>&1`
named pull request #2; and `gh pr merge --help` waited for `+merge` (#272).

**The refusal said no word was on record when one was.** A merge the word did not cover was told
"no `+merge` from the founder is on record", beside a word naming the chat's other pull
requests; #967 was refused that way after every `+merge` sent (#272).

**An integration branch was ordered to open a duplicate.** Two pull requests squash-merged and a
third open, merged together for one build: every commit was in the trunk or in that open pull
request, and the Stop gate demanded a pull request for the branch (#274).

**A session that removed its tree was stranded in it.** Only a tree this plugin made was taken
over, so `git worktree remove` of a tree made by hand ran in the shell standing in it. Claude
Code then refuses every git command aimed outside a removed tree a session entered with
`EnterWorktree`, reads included, and the gate's own advice was `cd`, which leads into the same
refusal (#271).

**A live chat read as dead after its machine restarted.** Its SessionStart ran outside the clone,
so the record kept the previous boot's stamp, and every sibling saw its card as "held by …,
which is gone — reclaimable", its record and leases theirs to reap.

### What changed

- A shell line that merges runs one merge, named by number, URL or nothing, on a line that
  fails whenever it does; anything else is refused with the merge written out to run alone.
  `enable_pr_auto_merge` waits for the word and spends it like `--auto`; `--help` and
  `--disable-auto` need none (decision 0040).
- A shell line is read as bash hands its words over, for every gate: a number written against
  `<` or `>` is a descriptor, so `gh pr merge 5 >log` names #5 and `5>log` names nothing; a
  quoted `;`, `|` or `>` is text, which also lets `find … \( … \)` be read at all; a heredoc a
  shell reads is read as its script; and a substitution runs only its own text, so
  `"Merged at $(date). Next: gh pr merge 6"` merges nothing.
- Where a word naming pull requests is on record, a merge it does not cover is told which it
  names and, where the records say, why this one is not among them: a draft, another chat's or
  found on GitHub, recorded as merged or closed, not on record, or a word said in another chat.
- The Stop gate asks for a pull request only for commits no other place delivers: not in the
  trunk as a patch, not on another remote branch, and changing a file the trunk does not
  already hold as they leave it. A merge counts for what `--cc` shows of it, and a root commit
  for every file it holds (decision 0041).
- `git worktree remove` of the tree a shell stands in is performed from the main checkout
  whoever made the tree, where no other chat works in it. The refusal names `ExitWorktree` with
  `keep`, which still works on a removed tree, and the Stop gate that removes the tree a shell
  stands in asks for it before the turn ends (decision 0042).
- A record whose stamp names a process no longer alive as recorded is stamped again by the
  session's own next hook, under the CLI it resolves to.

No `migrate._REPAIRS` step: no state an older version wrote changes meaning.

## v2.4.0

A merge is finished when it has run, not when it was sent, so a merge that fails keeps the
founder's word. Removals of trees and branches stop taking what nothing else holds: a sibling's
provisioned tree is guarded like any other, a tree somebody stands in is never reaped, a branch
loses `-D` unless every commit's work is in the trunk, and ignored data keeps its tree. A project
can name its own ways to ship, and each then waits for `+release`.

Found by a checkup that ran the plugin live under Claude Code 2.1.301, beside the founder's own
repository, with scripted reproductions against 2.3.0.

### What broke

**A merge that failed had already spent `+merge`.** The gate spent the word, settled the pull
request as merged, closed its cards and told every other session at PreToolUse, which never sees
the result. A merge refused by GitHub on a conflict left the word gone and a card closed over
work that had not landed, and the founder was asked for `+merge` again over the same pull
request: the root #232, #241, #243, #246 and #268 each patched one way into. `gh pr merge --auto`
was recorded as merged while GitHub still waited on its checks.

**One session could destroy another's provisioned tree.** With a process per session, as in
production, a write, `git -C <tree> reset --hard`, `clean -fdx` and `git worktree remove --force`
of a tree a live sibling worked in all went through: provisioned trees lie inside the main
checkout, which ignores `.claude/worktrees/`, and the guard asked the main checkout first.

**A sibling's start removed the tree a conversation stood in.** `/clear` gives the conversation a
new id, and the reaper asked only whether the session that MADE the tree was live.

**The branch sweep deleted a commit no ref held.** A branch squash-merged and then given a commit
putting one of its files back no longer changed that file, so the proof by its net diff held and
`-D` took the revert.

**Removing a finished tree deleted ignored data nothing else had,** a founder's export of store
photos among it, and the board called a tree a sibling had just made one that "loses nothing".

**Production went out with no word asked.** `make mobile-ota` and `deploy_standalone.sh`, one
repository's only over-the-air publish and its production deploy, name neither a deploy tool nor
production. `make -C web release ENV=production` read `web` as the target.

**Other gates read the wrong thing.** A committed `test-results.xml`, one failure in it, was read
as the newest report. The commit review compared every line of a touched file with the whole
baseline and charged a pre-existing fixture password to the session; it also ran on a heredoc
that committed nothing, and its reports were swept into a founder's commit. A write into a tree
beside the checkout (`git worktree add ../shop-x`) owed no card. A resumed chat lost the card it
had claimed in another tree; a branch squash-merged on the remote trunk was demanded as unfinished
work; a trunk merge's dependencies were charged to the branch (#270); git's own merge and revert
subjects were refused as unconventional; and a Russian card title named its file `task`.

### What changed

- A merge is judged at PreToolUse as before and held under its `tool_use_id`; the PostToolUse of
  the same call, which fires only for a call that succeeded, spends the word, settles the pull
  request, closes the cards it carried and tells the other sessions. The single merge a word
  allows when it named nothing is moved onto the pull request it was used on, so its retry is
  covered and nothing else is. `--auto` spends the word and leaves the pull request open until it
  lands. `pr-opened` now also runs for `merge_pull_request` and `gh pr *`, within the twelve hook
  entries (decision 0038).
- The innermost working tree holding a path is the one it is in, for every cross-tree rule.
- A provisioned tree any live session stands in is never reaped.
- `-D` needs every file any of the branch's commits touched to be identical in the trunk.
- A tree's ignored files keep it unless they regrow, match the main checkout, are the `.env` this
  plugin wrote, or are its own state; the board names the rest. A tree touched in the last two
  hours is not called nobody's (decision 0039).
- `release_commands` in config.json names a project's own ways to ship by the name a line runs
  them under, a make target or a script, and each waits for `+release`. make's target is read
  past its options and variable assignments.
- A report git tracks is never read as a run.
- The commit review judges only the lines a commit wrote, runs only on a command that commits,
  writes its reports where git does not look, and keeps the twenty newest.
- A write into another working tree of the repository owes its card there.
- A resumed chat reclaims its card from any tree it worked in; squash-merged work on the remote
  trunk counts as delivered; dependency changes a trunk merge brings in are not the branch's;
  git's generated merge and revert subjects pass the convention check; Cyrillic is transliterated
  in every file name the plugin writes.

No `migrate._REPAIRS` step: no state an older version wrote changes meaning. A review report an
earlier version let a commit take stays tracked where it is; `git rm --cached -r
.claude/claude-bestpractice/reviews` takes it out of the index.

## v2.3.0

The Stop gate no longer calls ERRORs that a second run does not see a failure of the code, and
it keeps the report that says which they were. A suite it starts gets four CPUs, not the
machine. The founder's `+merge` decides an UNVERIFIED finish however it reached the gate, and
their own `test_command` passing clears the record of the gate's `pytest`.

### What broke

**ERRORs on a busy machine were reported as the code failing (#266).** "The suite FAILS on the
code as it stands — 37 failing of 7419 run by the gate itself with pytest." All 37 were ERRORs at
setup, in three files the branch did not touch, while neighbouring sessions ran their suites. The
same three files run straight after passed 41 of 41, and `make check` on the commit passed 7419.
The gate's report was deleted with its temp directory, so the text of the error was gone. In a
second repository, 166 `psycopg.OperationalError`s were then repeated from the record at every
Stop, "not run again", while the project's own `make test` wrote a report of 8228 passed.

**One Stop started a jest worker per CPU (#267).** `npm test` in `mobile/` ran 23 workers of up to
0.9 GB on a 24-thread WSL machine, for a session that was running nothing. Six to twelve sessions
finishing on that machine took free memory to 4.2 GB of 47, and WSL went down twice that evening.

**`+merge` again did not take an UNVERIFIED finish off a merge (#268).** Refused, shown to the
founder, `+merge`, and the same refusal with the same items, by `gh` and by the GitHub tool alike.
Three ways in: a word sent while the session worked reached no hook, and the word already on
record covered the merge, so the transcript was never read for the new one; a finish first filed
on the commit the founder was shown, by the Stop that ended that turn, counted as filed after the
showing; and a pull request the chat did not open was never decided by its word at all. The same
merge was refused over "recorded for `pytest`", a run of the gate made while the pre-push hook's
`make ci` ran beside it, after `make test`, the founder's `test_command`, had passed 7488.

### What changed

- Tests that ERROR in the gate's own pytest run, with nothing failing an assertion and the run not
  stopped at collection, are run once more on their own. pytest picks them from the run's cache,
  which the gate now keeps in its temp directory rather than in the tree. Those that pass then are
  named in the verdict and not counted as a failure. A failed assertion is never run twice
  (decision 0034).
- A red run of the gate's names its first broken test and where its report was kept:
  `.claude/claude-bestpractice/test-reports/<suite>/gate-run/`, scrubbed of credentials, out of
  git, and cleared by the suite's next run.
- A report of the suite passing, written after a remembered failure, sends the suite back to be
  run. It clears nothing and passes nothing (decision 0013 holds).
- `witness_cpus`, four by default, bounds every suite the gate starts by the CPU affinity mask it
  inherits. jest (29.7 and 30.5) and Go size their pools by that mask. `witness_cpus 0` is every
  CPU, and `claude-bp set` sets it on the founder's word. Where no mask can be set, on macOS and
  Windows, a run starts as before (decision 0037).
- The founder's own `test_command`, or a `test_commands` entry for the suite, passing clears the
  red record of the gate's `pytest` or `go` run of it, under the same count guards. A command
  only detected does not. The merge refusal names it (decision 0035).
- A merge refused over an UNVERIFIED finish reads the transcript, once, and judges again. A
  refusal or hand-off that lists the finish records the commit and the chat, and the founder's
  next `+merge` decides a finish on that commit and one shown in that chat (decision 0036). A
  word said before the showing, or a commit at which no finish was listed, decides nothing, as
  before.

No `migrate._REPAIRS` step: no state an older version wrote changes meaning. A pull request record
without the new fields reads as shown at no commit, which is how 2.2.0 read every record, and a
2.2.0 red record of `pytest` is cleared by the founder's command like any other.

37 new tests. 27 fail on 2.2.0; the other ten pin what must not move: a failed assertion and a run
stopped at collection are never re-run into a pass, a failing or older report re-asserts the
failure, a commit nobody was shown a finish at is not decided, another chat's word decides
nothing, and a detected command, another recipe or a smaller suite clears nothing. Each of 16
parts of the change, taken out on its own, turns a test red.

## v2.2.0

A session can remove the worktree it finished in where no pid names a process, and a refusal
no longer tells a session that it works there as somebody else. A turn that ends on a pause is
no longer judged as a finish.

### What broke

**A session was refused the removal of its own finished tree, and told it worked there (#263).**
It made a tree by hand, finished in it, went on in a second one, and ran `git -C <main
checkout> worktree remove ../proj-a`. The guard refused it as another session's worktree, and
said "fuddy-71 (44d9e3a4) works there" to fuddy-71 itself. Seen in three trees from two
sessions in two days, and nine finished trees were removed by hand. Without /proc, macOS among
such machines, no pid names a process, so the rule that let a session past its own earlier
record (#89) never applied, and a tree made by hand is in no registry for the tree link to read.

**A pause the founder asked for was refused like a finish (#264).** Told to stop until tomorrow
over tests left red on purpose, with everything committed, the session was refused twice for
the red suite. It paused its card with the founder's words as the blocker and was refused a
third time, now also with "nothing on the board says this session is working: 58 file(s)
changed" and `add` and `claim` named to take the card back.

### What changed

- `git worktree remove` without `--force` goes through on a tree where every live session
  carries this session's harness id, unless both pids were resolved and name two processes
  (decision 0032). git refuses that removal while anything in the tree is modified or
  untracked. `--force`, `reset`, `clean`, `stash`, a checkout and a write there are refused as
  before, since on that evidence the record may be a `claude -p` this chat started.
- A refusal never names this chat as somebody else. Its own record reads `[this chat]`, another
  process of it ``[another process of this chat, such as a `claude -p` it started]``, and a tree
  only this chat is in is called that, with the removal that is allowed named as the way out.
- A removal's path is read where git reads it, after every `-C`. Read from the shell, `../proj-a`
  given to `git -C <main checkout>` from a tree two levels deeper named a path inside the main
  checkout: another chat's tree went unguarded, and a session's own tree named that way was
  removed by the shell standing in it rather than from the main checkout (decision 0022).
- A turn that ends on a pause is not asked for what only a finish owes (decision 0033). It ends
  on one when the session holds nothing in `doing`, has closed no card since its last turn
  ended, and wrote nothing in the diff after the pause. No suite runs, unfinished work is not
  refused, nothing is filed UNVERIFIED even past the fourth block, and the board is not asked
  for a card. Drift, a question from another session, the dependency comparison and a refusal
  nothing answered still hold, with the paused card's files counted as declared.
- `claude-bp-plan pause` writes who paused the card (`paused_by`), since a pause clears the
  owner. A refusal only a finish owes, for a red suite, unfinished work or a tree green only in
  the working directory, names the pause with the card's id.

Repair 0040 names who paused a card an older version paused: the one live session on the card's
branch. Where there is none, or more than one, the card goes on naming nobody, and pausing it
again names whoever does. The card's time is left as it was, since it is the moment of the pause.

26 new tests. 22 fail on 2.1.0: sixteen on what they assert, six on a name this version adds
(`paused_by`, `plan.moved_at`, repair 0040). The other four pin what the old code already kept
and the new code must not lose: another chat's record keeps the tree, a registry that cannot be
read counts as somebody, and a card still in flight, or one closed in the same turn, keeps the
turn a finish. Each of 49 parts of the change, taken out on its own, turns a test red. Claude
Code 2.1.295 is still `latest` on npm, and both manifests pass `claude plugin validate
--strict` on it.

## v2.1.0

The test report the Stop gate asks for can no longer be what refuses the merge: the gate says
where to write it, and that place is out of git. And a file that came with a fast-forward onto
another pull request's branch is no longer read as this session's work.

### What broke

**The report the gate asked for refused the merge (#261).** The gate's own run of a `backend/`
suite was stopped at 401 seconds, when the Stop hook's time ran out, so it fell back to reading
a JUnit report and asked for one: "run your test suite with a JUnit XML reporter, then finish".
It had looked for the project's runner at the top of the tree rather than in `backend/`, so it
named no command and no place to write. The session wrote `backend/junit-backend.xml`, a file
that repository tracks, and the next merge check refused the pull request with "there are
uncommitted changes". That report was the only one. The gate also looked for reports only at
the top of the tree, so `cd backend && pytest --junitxml=junit.xml` wrote one it never read.

**Another pull request's code was read as this turn's (#258).** A session fast-forwarded onto
another pull request's branch to build on it. The diff the gates read steps over work that
arrived from elsewhere, but only the trunk counted as elsewhere, so every file of that branch
was the session's own, and a stub in one of them refused its finish as "introduced in this
turn". v2.0.1 left this half of #258 open: counting every remote branch as elsewhere would also
take a session's own work out of its diff the moment it pushed it.

### What changed

- Where the gate reads a report because it cannot watch the suite run, it names one command:
  run in the suite's own directory, by the runner it drove when that run was stopped, writing
  `.claude/claude-bestpractice/test-reports/<suite path>/junit.xml`. That directory goes into
  `.git/info/exclude` before the path is first named, so a report there shows in no
  `git status` and refuses no merge (decision 0031).
- The gate reads that report first, then `artifact_globs` in the suite's own directory, then at
  the top of the tree as before. The newest wins, as it always has.
- The Go line runs `go test -v`. go-junit-report reads verbose output, and without it the
  report said no test had run.
- The merge check names what is uncommitted: `there are uncommitted changes:
  backend/junit-backend.xml`.
- The diff steps over what any remote branch carries except the branch's own remote copy, the
  one of the same name (decision 0030). Pushing keeps the work the session's. A branch cut from
  `origin/theirs` does not make theirs its own, though git sets it as the upstream. A local
  branch never takes work away, and with no branch checked out only the trunk counts, as before.

No `migrate._REPAIRS` step: no state this plugin wrote has changed. A report a session already
wrote into the tree stays the tree's own content, and the merge check now says which file it is.

22 new tests. 19 fail on 2.0.1. The other three pin what the old code already kept and the new
one must not lose: a local branch never takes work away, a session with no branch checked out
keeps what it pushed, and a pull request cut before the session started brings no trunk commits
with it. Each of 20 parts of the change, taken out on its own, turns a test red. Both manifests
pass `claude plugin validate --strict` on Claude Code 2.1.295, whose changes since 2.1.294 were
read against the plugin's hooks.

## v2.0.1

The Stop gate no longer reads an interface as unfinished work: a `typing.Protocol`'s methods,
an `@overload` signature, and an abstract method whose body is `pass`.

### What broke

The unfinished-work check flags a Python function whose whole body is a docstring, `...` or
`pass`. That is also how an interface is written. A `Protocol` whose method had only a
docstring blocked a finish four times as `empty-function — exists() has no body`, and the
UNVERIFIED mark it left then held up the merge (#258). `@abstractmethod` was already exempt,
but only with a `...` body, and only the abstract decorator: `pass` under `@abstractmethod`
and every `@overload` signature were refused the same way.

### What changed

- The methods a `Protocol` class declares are never stubs, however the base is spelled:
  `Protocol`, `typing.Protocol`, `typing_extensions.Protocol`, `Protocol[T]`, or one base
  among several. A class that implements a protocol is checked as before, since an empty
  method there is the unfinished work this gate is for.
- `@overload` and `@typing.overload` signatures are never stubs.
- An abstract method is exempt whatever its body says, `pass` included.

The issue's second half, a file brought in by fast-forwarding onto another pull request's
branch being read as this turn's, is still open: the floor rises past the trunk's commits
and no one else's.

Six new tests. Five fail on 2.0.0, and the one that pins a protocol's implementation as
still checked passes on both. Each of the five parts of the change, taken out on its own,
turns at least one test red. Both manifests pass `claude plugin validate --strict` on Claude
Code 2.1.294, the newest release, after its changes since 2.1.289 were read against the
plugin's hooks.

## v2.0.0

The plugin is called `bestpractice` now, because Claude Code 2.1.289 reserves every plugin
name that starts `claude-`, and this one did. Everything else keeps its name: the repository,
the marketplace, the `claude-bp` commands, and `.claude/claude-bestpractice/` with your state
in it. **Upgrading from 1.x takes one install, once.** A major version, because the plugin's
id and its in-session commands changed.

### Upgrading from 1.x

```sh
claude plugin marketplace update claude-bestpractice
claude plugin install bestpractice@claude-bestpractice
```

Add `--scope project` to the second line if you installed it that way. Or run `install.sh`
again, which does both and takes the old id out first. Then restart Claude Code. In a session
the commands are `/bestpractice:status`, `/bestpractice:plan` and `/bestpractice:review`.

The marketplace's `renames` map moves `claude-bestpractice@claude-bestpractice` to the new id
in your user, project and local settings on its own. It does not install the plugin under it.
Measured on 2.1.289 against a git-hosted copy of this marketplace: after the marketplace update,
`claude plugin list` shows nothing installed, and `claude plugin update
bestpractice@claude-bestpractice` answers `Plugin "bestpractice" is not installed`, until the
install above runs. None of this plugin's code runs in that gap, so these notes and the README
are the only places that can tell you.

### What happened

Claude Code's releases since 2.1.286 were read against this plugin, and `claude plugin
validate` was run on 2.1.289. It failed both manifests:

> Plugin name "claude-bestpractice" is reserved: it passes as one of Anthropic's own. A third
> party's plugin name cannot start with "claude-", …

The changelog says nothing about it, and the plugin still installs and loads on 2.1.289. The
README promised `validate --strict` passed: measured once, against 2.1.281, and never again.
What follows has a precedent. In 2.1.280 a marketplace name Claude Code came to reserve went
straight from accepted to refused, and one already added stopped loading with its plugins.

### What changed

- `plugin.json` and the marketplace entry name the plugin `bestpractice`, and the
  marketplace's `renames` map sends `claude-bestpractice` there. Both manifests pass
  `claude plugin validate --strict` on 2.1.289.
- A `false` under the old key is still the founder's off switch, read and guarded like the
  new one. Claude Code never rewrites managed settings, nor a settings file committed on a
  branch nobody has opened since.
- `install.sh` uninstalls `claude-bestpractice@claude-bestpractice` before it installs the
  new id, so the gates never run twice. It also tells the two apart: the new id is the tail
  of the old one, and a plain match found both.
- The board's "a newer version is on disk" line looks under the new name, and the update
  command the plugin prints is `claude plugin update bestpractice@claude-bestpractice`.
- `make check` asks the `claude` on the machine to validate both manifests
  (`tools/check_manifests.py`), and says so when there is no CLI to ask. Decision 0029.
- `/bestpractice:status` ran `claude-bp status` under `Bash(claude-bestpractice:*)`, a
  prefix no command of this plugin has had since the commands became `claude-bp`. It now
  allows exactly the command it runs, and a test holds every command to its own frontmatter.

No `migrate._REPAIRS` step: no state of this plugin is keyed by its id, and the settings that
are, Claude Code rewrites.

### How it was checked

The upgrade was run end to end on Claude Code 2.1.289 in an isolated config: 1.73.0 installed
from a git-hosted copy of this marketplace, the rename published to it, the marketplace
updated, and the new id installed. User and project settings were rewritten to the new key,
and the install was the one step that brought the plugin back. `tools/check_manifests.py`
fails on the 1.73.0 tree and passes on this one. 20 new tests; the ones for the old key, the
installer's match and the `/status` permission each fail with their fix taken out.

## v1.73.0

This release fixes the reports filed from one board on 1.72.0. A card's move no longer reaches
another tree's index (#254). The Stop gate measures a session's own work past a fast-forward,
leaves ignored test files alone, and stops re-running the suite over a tree it already let go
(#255). A chat message opens a card only when it is work (#256). Every session is named the way
`SendMessage` addresses it (#253).

### Another tree's index is that tree's (#254)

Closing seventy-three cards from the main checkout left fourteen staged deletions of ledger
files in every worktree, a live sibling's with an open pull request among them, and that
session's next commit carried them into a pull request about something else.

- A transition still moves every copy of a card, and now stages the move only in the tree the
  command runs in. Repairs 0013 and 0015 stop writing other trees' indexes as well.
- A finished tree whose only dirt is ledger copies the main checkout also holds is removed:
  those copies are masked in its own index just before `git worktree remove`, still without
  `--force`.
- Repair 0038 takes back what earlier versions staged: in each worktree other than the caller's
  and the main checkout, a deletion whose card was moved inside that tree is unstaged. Index
  only; no file is touched. Decision 0025.

A repository whose trunk still tracks the ledger keeps one staged deletion of it in the main
checkout, which decision 0018 leaves for a commit to carry, and nobody commits there. One commit
on the trunk with `git rm -r --cached .claude/claude-bestpractice/plan` ends that, and repair
0032 puts back any card the next pull takes from the disk.

### The Stop gate judges the session's own work, once (#255)

After `git merge --ff-only origin/main` over 94 merged commits, in a main checkout that was dirty
when the session started, every Stop called the stubs in those commits "introduced in this
turn", ran `pytest` from the root into a test file in an ignored directory, called red a suite
whose 5,887 tests passed, and began "[1/4]" again on every message.

- A dirty start's baseline is a `git stash create` commit, which is on no branch, so the check
  that raises the diff's floor past work pulled from upstream never passed. It now asks the
  commit HEAD stood on when the baseline was taken, and what was already dirty then and has not
  been touched since stays out. Stubs are measured from the same floor.
- `git stash create -u` never captured an untracked file: `stash create` takes a message, and
  `-u` became that message. The baseline now records untracked files the way
  `git stash push -u` does, bounded so a start never hashes a data directory.
- A test file git ignores and does not track is in no commit and no clean checkout. The gate's
  pytest run passes `--ignore` for it, and the count the run is judged against leaves it out. A
  test force-added past the rule still runs.
- A tree the gate let go UNVERIFIED stays let go while nothing in it changes: the suite is not
  run again, and only something new is refused. After an hour it is judged afresh. Decision
  0026.

### A message opens a card only when it is work (#256)

Twenty-one of one board's 156 open cards were «статус», «тебя можно закрывать?», «не в тот чат
отправил» and an idle notice, and a real task had been renamed «тебя можно закрывать?».

- A card opens only for a statement of work that is not a question. A session's first message
  still records what the session was told, and opens nothing.
- Claude Code's plain-text cross-session idle notice is the harness, not the founder.
- Once a session has written anything on its card, a later message no longer renames it, and
  `claude-bp-plan update --title` lets the session name it.
- A finish the Stop gate allows withdraws the card its message opened when nothing was planned
  on it: moved to `withdrawn/`, never deleted, and its number never handed out again.
- Repair 0039 withdraws such cards already on the board whose session is gone; a live
  session's goes at its own next Stop. Decision 0027.

### Every session by the name `SendMessage` takes (#253)

Three live chats: `ListAgents` said `fuddy-8b`, and everything this plugin printed said
`80672d34`. The same board listed two sessions nobody was in, one chat in a tree it had only
`cd`-ed into to read, and a `task:` line that was the founder's last message.

- A session start and `claude-bp status` ask `claude agents --json` once. The board, status,
  card owners and notes, pull-request rows, and every refusal or note that sends one session
  to another show `name (id)`. Never on a tool call; five seconds at most, and no answer only
  means no names.
- A record whose process Claude Code lists under another id is a conversation `/clear` or
  `/resume` left in a running CLI, and is reaped.
- A session is listed once, where it last wrote or else where it started, and its `task:` is
  the card it holds. Decision 0028.

### How it was checked

Each report is a set of tests, 89 new in all. The 72 that pin a reported failure fail on 1.72.0
and pass here. The other 17 hold what has to stay, such as a card the session planned or a test
force-added past `.gitignore`, and pass on both. A mutation sweep took the four fixes apart 33
ways, and every one is caught; the two the first sweep missed (a let-go not remembered on an
UNVERIFIED finish, and repair 0039 not registered) each have a test now.

## v1.72.0

The founder's word is heard however it was sent: a `+merge` sent while the session was working,
from the terminal or the phone, is read back from the transcript (#251).

### What happened

On 1.71.4 the founder sent `+merge` from the phone, three times in a row, and every merge
after it was refused with "no `+merge` from the founder is on record". The word was in the
transcript each time, and `claude-bp status` showed no prompt since hours before.

A message sent while the session is working is not a new turn. Claude Code folds it into the
running turn at the next tool result, as a queued message, and `UserPromptSubmit` does not fire
for it. `prompt-capture` was the only thing that recorded the founder's word, so a word sent
that way never existed for the gates. A word sent while the session sat idle was heard, which
is why other messages from the phone did show up.

### What changed

- **A gate that is about to refuse for want of the founder's word reads the transcript first.**
  The merge gate, the release and migration gates, and the Stop gate's demand each look for a
  `+merge`, `+release` or `+migration` the founder sent in this chat that no hook recorded, and
  record it as `prompt-capture` would have, as of the moment it was sent. So it names only the
  pull requests open then, and decides an UNVERIFIED finish only if it was put to them before.
- **Only the founder's own message counts.** A turn or a queued message the harness marks as a
  person's, never a task notification, another agent's report, a sidechain or a meta entry,
  and of that only what they typed: a fenced block, a diff or a sentence about the word is not
  the word, exactly as in a message the hook hears.
- **One word is recorded once.** A word the hook heard carries the harness's prompt id, so the
  same word read back from the transcript is not recorded again. Words said before this
  version are not read back: whatever they allowed is on record already, or was spent.
- **A session may not write the transcript.** It is where the word is read from, so a write
  to any transcript of the project is refused like a write to the plugin's own state. The
  notes the harness keeps beside it are not.

### How it was checked

Each part of the report is a test that fails on 1.71.4:
- three pull requests open and `+merge` sent while the session worked: each merges;
- a turn no hook heard: read back;
- the Stop gate after such a word: it says the word is on record instead of waiting for it;
- `+release` sent while the session worked: one release, not two;
- a write to the transcript, from the shell or the Write tool: refused.

#249, filed against 1.71.2, was the finish marked UNVERIFIED because a plain `import` found
another tree's editable install while the project's `conftest.py` put this tree's `backend/src`
first. 1.71.3 already runs the gate's suite with the tree's own packages first and asks where
they import from under that same environment; the reported layout is now a test, which fails on
1.71.2 with the reported message.

## v1.71.4

`+merge` reaches every pull request the chat opened, a merge is judged as the pull request it
merges, and an issue that quotes a merge is not one (#248).

### What happened

On 1.71.2 one chat had seven pull requests open, and the founder's `+merge` reached three.

- Their bodies were written as `--body "$(cat <<'EOF' … EOF)"`. A quote inside the document
  ended the quoted word around it, so the gate could not read the line and fell back to
  guessing. The `cd <tree>` or `--head` on it was never seen, and the pull request went on
  record for the branch the session stood on: #813's number was written over #794's, and four
  of the seven had no record for the word to name.
- `gh pr merge 794` was then "not a pull request this clone knows by number", and a merge
  from #794's tree was refused as #813.
- The issue about it quoted `gh pr merge 794`, and `gh issue create` was refused as that merge.
- A relative `cd` was read from where the hook process started, not from where the session
  stood.

### What changed

- **The document `$(cat <<'EOF' … EOF)` prints is set aside.** Its delimiter is quoted, so bash
  expands nothing in it: it is text the command reads, and the line around it is read as
  written. One fed to `sh`, or piped on to one, is a script and is still read. It ends where
  bash ends it, and one a shell may end sooner, as bash 5.2 does at `EOF)`, is left whole and
  read the old way, which errs towards seeing a command rather than missing one.
- **A pull request is recorded on the branch it is for.** A relative `cd` is read from where
  the session stands, and only a `cd` before `gh pr create` moves it. A line that moves where
  only the shell can name, such as `cd $TREE`, records nothing rather than the session's own
  branch, which is the one answer certain to be wrong there.
- **A merge is judged in the tree it runs in.** `cd <tree> && gh pr merge` merges that tree's
  pull request, and it was judged, spent from the word and settled as the session's own. It is
  now that tree's on every count. A merge that names no pull request, on a line that moves
  where this cannot place, is refused with the two ways to name it.
- **Repair 0036** takes back the number of a record that learned a second one while it stayed
  open, which is how #794's record came to say #813. Which of the two is the branch's is
  GitHub's to say, so the record forgets both, and a merge from its tree finds it by the branch.

### How it was checked

Each part of the report is a test that fails on 1.71.3:
- two pull requests opened from two trees, with quoting bodies: each on its own branch;
- `+merge`, then a merge of each by number from one tree: both go through;
- an issue whose body quotes `gh pr merge 794`: not a merge;
- `cd ../b && gh pr merge`: judged, spent and settled as #813, refused over tree b's problems,
  and #794 still merges after it.

## v1.71.3

The founder's `+merge` on an UNVERIFIED finish outlives the next Stop, and the gate's own run
imports the code of the tree it judges (#246).

### What happened

On 1.71.2 the founder sent `+merge` for PR #810, and the merge was refused over "this branch
carries an UNVERIFIED finish". So was the next merge, after a second `+merge`.

- The session ran its suite with `PYTHONPATH=<tree>/backend/src`, as the project's recipe does,
  and 5373 passed. The Stop gate ran bare `pytest` in the same tree. There, a shared
  virtualenv's editable install put another worktree's copy of the package first. The gate
  saw the foreign import and filed the branch UNVERIFIED over its own run.
- It filed the finish again on every Stop that ended the same way: three rows in one evening,
  for the same reason and on the same commit.
- The founder's word was read against the newest row. The Stop that ended the turn after the
  refusal had filed a newer row. So the word counted as said before they were shown the
  finish, and every new round ended the same way.

### What changed

- **The gate's own run imports this tree's packages.** If a package here imports from
  somewhere else, the tree's own `src/` (or root) goes first on `PYTHONPATH` for the run. The
  import is then checked again under that same environment. A tree that already imports itself
  runs exactly as before.
- **A finish is filed once per commit and reason.** Rows now carry the commit the branch was at.
  The same finish on the same commit, for the same reason, is not filed again, and neither are
  its attempt and board item.
- **The founder's decision is bound to the commit, not the clock.** It holds while the branch
  stays on the commit the finish was filed on, whatever the next Stop records there. A finish
  on a later commit is put to them again. Rows written before this version carry no commit,
  and they are read as one finish, which is what they were.
- **The refusal says what the word did.** When a finish on a later commit blocks after an
  accepted `+merge`, the line names the commit the word accepted, the commit of the new finish,
  and the reason it was filed.

### How it was checked

Each part of the report is a test that fails on 1.71.2:
- a copy of the package installed elsewhere, then Stop: no UNVERIFIED;
- a regression in this tree while the copy elsewhere passes: refused as the failure it is;
- three Stops on one commit: one row;
- the same finish filed again after the word, and again between the refusal and the word: the
  merge goes through;
- the three rows 1.71.2 left behind: one finish;
- a later commit: put to the founder again, and the refusal names both commits.

## v1.71.2

`+merge` reaches what the chat opened before a restart (#241), it decides an UNVERIFIED finish
that was put to the founder (#243), and a path in a shell variable is where the variable points
(#244).

### What happened

- **#241, again on 1.71.1.** The chat opened #804 from its tree and was restarted with
  `--resume`. It came back in the main checkout as a new process and opened another pull
  request from there. `+merge` named the pull requests of the process it reached, so it named
  only the new one, and the one-merge word was dropped with the pool. `gh pr merge 804` was
  refused as "no `+merge` from the founder is on record", and so was every retry after every
  `+merge`.
- **#243.** The Stop gate put "this branch carries an UNVERIFIED finish" to the founder, the
  founder answered `+merge`, and the merge was refused with the same item. The refusal
  promised the merge "as soon as the list above is empty", but nothing removes an unverified
  finish, so no word of theirs could empty that list. It surfaced on 1.71.1, the first version
  that judges a merge by the number `gh pr create` printed. Before it, that merge went through
  unjudged.
- **#244.** `SP=/tmp/…/scratchpad; …; sed -i … $SP/shot_tiles.py`, run from `backend/`, was
  refused by the board gate as a write to `backend/$SP/shot_tiles.py`. The variable was joined
  to the working directory unexpanded, and the whole command did not run.

### What changed

- **The chat is its harness id, not the process.** A `+merge` names every pull request the
  chat has open, from any tree and any process it ran as: a `--resume` included, and a
  `claude -p` it started. Another chat's pull request is still not named (#192).
- **The founder's `+merge` decides an UNVERIFIED finish once it has been put to them**, by the
  Stop gate's hand-off or by a refused merge. The merge then goes through with that item off
  the list, and only that item: a red suite or uncommitted work still blocks. A word said
  before they were shown it decides nothing, and a finish filed after the word is put to them
  again. Both refusals now say what the word does.
- **A path is expanded with the variables the line itself set.** `NAME=value` and `export`
  count; a `NAME=value` in front of a command does not, because the shell expands the line
  first. A variable the line did not set is the shell's, and a path carrying one is not
  judged as a file of the repository. `$PWD` is where the line stands, and `cd $SP` moves the
  line when `SP` is known. `cp a $SP/b` no longer reads `a` as what the copy writes.

### How it was checked

Each report in its own order, as a test that fails on 1.71.1. For #241: #804 opened from the
tree, the CLI gone, the chat resumed in main, a second pull request opened, and
`+merge\nкати ота и апк`. For #243: the hand-off, `+merge`, then `gh pr merge 48 --admin
--squash`. For #244: the reported line, run from `backend/`. Another chat's pull request, a
word given before the hand-off, a later finish, uncommitted work, a prefix assignment and an
unknown variable are each tested in the direction they must still go.

## v1.71.1

A pull request opened with `gh pr create` merges by its number on the founder's first `+merge`
(#241).

### What happened

On 1.70.1 the founder sent `+merge` on a line of its own, and `gh pr merge <n> --admin
--squash --delete-branch` was refused as "no `+merge` from the founder is on record". So was
the retry, the same after a second `+merge`, and the retry after that. On 1.69.4 the same session
had merged two pull requests on the word.

A pull request is matched to the founder's word by its record, and a merge that gives a number
by the number the record learned. That number is read off the response, which only
`pr-opened` sees, and `pr-opened` was left off shell calls: catching `gh pr create` meant a
process on every one, and an unlearned number only meant the merge was not judged. Since 1.70.0
a `+merge` names the pull requests the chat has open, and a merge by a number that no record
carries matches none of them. The word was spent on a pool that `gh pr merge <n>` could not
reach, so every retry and every repeated `+merge` was refused the same way.

A message reading `merge+merge` is not the word, by design (#192): `+merge` has to be the whole
line, so that «я не говорил +merge» cannot authorise a merge.

### What changed

- **`pr-opened` reads the number `gh pr create` printed.** It gets the shell calls through the
  hook's `if` field, `Bash(gh pr create *)`, so the process starts only for a line that opens a
  pull request, `cd tree && gh pr create` and `git push && gh pr create` included. `if` is
  Claude Code 2.1.85, with compound commands from 2.1.89. Where it is not honoured, the hook
  starts on every shell call and leaves before asking git anything. This spends the twelfth and
  last hook entry the budget allows.
- **A merge by a number the clone never learned is refused for what it is.** When the `+merge`
  on record names this chat's pull request and that record has no number, the refusal says so
  and names the merge that matches by branch: `gh pr merge --squash` from the tree that has the
  branch checked out. It tells the session not to ask the founder for the word again, and the
  refusal is the session's to resolve, not the founder's. That covers the pull requests opened
  before this version, which never learned their numbers.
- A numbered merge of a pull request opened in a shell is now judged like any other, because
  the gate can tell it is this branch's. Before, an unknown number meant it was waved through
  unjudged.

### How it was checked

The report's order: a pull request opened with `gh pr create`, `+merge`, then `gh pr merge 48
--admin --squash --delete-branch`. On 1.71.0 it is refused, and a second `+merge` changes
nothing. Here it goes through on the first word. Each rule has a test that fails when it is
taken out, the hook's wiring included.

## v1.71.0

A draft pull request is paused work, and the Stop gate asks GitHub before it says a branch has
no pull request (#239).

### What happened

At the end of a turn the Stop gate printed:

> feat/foodyllm-v4-5090 carries committed work that passes every check, and this turn was
> about to end with no pull request against main. Open it now … Then merge it yourself once
> the checks pass.

The branch already had an open draft pull request against `main`, #785. The founder had asked
to pause the work, and every merge here waits for their `+merge` (decision 0010).

The gate knows a pull request only from its own record, written when a hook in this clone sees
one opened. One opened from a terminal, on the website or from another clone never reached it.
So it claimed there was none, ordered a second one, and pushed toward a merge the founder had
not accepted. It had no idea of a draft at all: a draft the session had opened itself got "merge
it now" once a `+merge` was on record for other work.

### What changed

- **The Stop gate asks GitHub before it demands a pull request.** Once per branch, only when it
  is about to raise the demand, with `gh pr list --head <branch>` and a ten-second deadline.
  What GitHub has is recorded like a pull request a hook saw opened: on the board, and treated
  as any other. When `gh` cannot answer, the demand says so and names the command that would.
  Nothing on the tool-call path talks to the network, as before.
- **A draft is paused work.** It is recorded as a draft whether it is opened with `--draft` or
  `-d`, with the tool's `draft: true`, or found on GitHub. It is on the board as `(draft)`. No
  demand asks for it, and a `+merge` said over the chat's finished pull requests does not reach
  it. `gh pr ready`, or the tool's `draft: false`, makes it an ordinary pull request again, with
  the one demand it is owed; `gh pr ready --undo` pauses it again.
- **The demand to open one leaves the merge to the founder.** It no longer says "merge it
  yourself once the checks pass". Without a `+merge` on record it says to show them what changed
  and leave it open. With one, it says to merge if the word was meant for this work. It says to
  open paused work as a draft, and it names a command that runs here (decision 0020):
  `gh pr create --base main --fill`, and `claude-bp-ship --pr` where there is no `gh`.
- **`claude-bp-ship --pr` opens a pull request ready for review.** It opened drafts. Its
  finished work would have been held out of every demand as paused, and GitHub merges no draft,
  so a merge on the founder's word needed a `gh pr ready` that nothing mentioned.
- **The board stops saying there is none.** The demand files "NO PULL REQUEST for finished work
  on X", and nothing closed it once the pull request was opened, so it stood beside "OPEN PULL
  REQUESTS: #N on X" for fourteen days. Recording the pull request closes it now, and repair
  0035 closes the ones already on the board.

Decision 0024 records the rule and what was rejected.

### How it was checked

The report's order, against a `gh` that answers the way the founder's did: finished work, an
open draft on GitHub that no hook here saw, then a Stop. The gate records #785 as a draft and
the turn ends. Asked again, it does not call GitHub twice. Each rule has a test that fails when
it is taken out. The suite never reaches GitHub: it runs with `gh` logged out, and the tests
about asking put a `gh` of their own first on `PATH`.

## v1.70.1

The suite and `claude-bp doctor` no longer wait five seconds for a founder's word nobody is
going to send.

### What was slow

v1.69.3 made the gates wait up to five seconds for `+merge`, `+release` or `+migration`
before refusing, because the founder's message can reach the session before it is recorded
(#232). That is right for a session. It was also paid by every refusal the suite provokes on
purpose, where no word ever comes. Profiled across the whole suite, about 235 of 892 seconds
of test time were that wait: 21 tests at 5 to 7 seconds each, and some that refuse several
times over, one of them for 61 seconds. `claude-bp doctor` paid it too.

### What changed

- `CLAUDE_BESTPRACTICE_ACCEPTANCE_GRACE` shortens the wait. It can never lengthen it: a
  longer wait would run `pre-tool` past the harness's timeout, where the call goes through
  unjudged. A shorter one only refuses sooner. A value that does not parse is the real wait.
- The suite sets it to 0 for the gates it runs. The tests about the wait itself, the merge,
  promotion and migration races of #232 and the `+merge` pool, set the real five seconds
  back. All five still fail if the wait is taken out of the gate.
- The doctor runs its gates with no wait. Every word it gives is recorded before the call it
  allows, so the wait only delayed the refusals it provokes.

`make check` on four cores: 900s before, 615s after, over the same suite. `RELEASING.md` now
also records the order that avoids paying for it twice: the module of every changed file,
then `check-fast`, then one `make check`.

## v1.70.0

`+merge` accepts every pull request the chat has open, and the scope-drift gate measures
against the card on the board instead of the founder's last message (#236).

### One `+merge` for the chat's finished work

A session that finished ten pull requests got the founder to write `+merge` ten times, in ten
messages, about work they had already looked at in that chat. Each word allowed one merge.

`+merge` now names the pull requests the session it was said to has open at that moment, and
allows each of them once, in any order, from any of that session's trees. With none open it
is what it was: one merge, of the work just accepted, which the session opens and merges
itself (decision 0010).

It never covers a pull request opened after the word, a sibling session's, or one this plugin
never saw opened. Read across the clone, the word said in one chat would merge a pull request
the founder told another session to leave alone (#192). The pool plus one more merge was
rejected too: that is how a pull request nobody showed them lands. If the pool cannot be
worked out, for example because the session registry is unreadable, the word is still recorded
as the one merge it always was. Decision 0023 records the rule and what was rejected.

### The card is the task (#236)

Two long sessions on 1.69.4, both with a card claimed. In the first a `/goal` was running.
The founder asked a question in passing, «а ты же всё по v2 системе скоринга делаешь…», and
the session rebuilt a training config the goal needed. At the next Stop the gate called the
config drift, quoted the question as the task, and asked for a revert. It also printed
`<unknown>:352: SyntaxWarning: invalid escape sequence '\s'` about a file nobody had named. In
the second, after several compactions, the gate quoted the session's first message as the
task.

- **The gate never read the card.** `claim` requires a card's paths and its refusal says they
  are what the drift gate measures against. The gate read only paths found in the founder's
  messages, and quoted their last message that read as an instruction. A question counts.
  Now the refusal quotes the card this session holds (`Task: 0042 <title>`). The paths on the
  cards it holds or has closed widen the task. They never turn the check on by themselves,
  so a session whose messages named no file is still not measured.
- **The way out is the session's own** (decision 0014). "Ask the founder to name those paths"
  is gone. The refusal prints `claude-bp-plan update <id> --paths …` with what the card
  already names plus what drifted. Run as printed, it clears the drift and puts the file on
  the board.
- **The founder's word reached one of the session's ids.** A compaction puts the shell back
  in the main checkout, so the next message was recorded there. The turn then ended in the
  tree, whose record held the first message. The statement and paths now reach every id of
  the session, and never another process that shares its harness id.
- **`/goal` arrives as typed**, measured on 2.1.282. The command became part of the task.
  `/goal <condition>` now records the condition. `/goal` and `/goal clear` record nothing.
  Repair 0034 takes `/goal` off statements and unclaimed cards already recorded.
- **The warning came from parsing the founder's own Python.** From 3.12 CPython prints it
  by default, onto the Stop hook's stderr. Parsing now prints nothing.

A question still replaces the statement when no card is held. The gate no longer reads the
statement when one is held. Freezing it on a question mark would pin it for founders who ask
for work as a question, which is the stale-statement symptom this fixes.

### How it was checked

Both reports replayed end to end through the real hooks. The printed command is run as
printed, and the next Stop passes. For `+merge`: a pool of three merges on one word, each once;
a pull request opened after the word, a sibling's, and one nobody opened here are refused; a
word arriving late still covers the pool (#232). Each fix has a test that fails against 1.69.4.
The rest guard what must not change.

The first full `make check` caught one regression the module tests had not run into. A test
modelled two `claude -p` children under one harness id. Run inside a Claude Code session, both
hooks resolved that session's CLI as their owner, so the fixture was one session. It now names
each child's process, and a mutation that sends the instruction to every record turns it red.

## v1.69.4

A verdict is repeated only by the gate that reached it (#234).

### What happened

After upgrading from 1.69.0 to 1.69.3, the Stop gate on an unchanged tree did not run the
suite. It repeated the verdict 1.69.0 had reached, the false red of #230, word for word:

```
24 failed, 4554 passed, 3 skipped, 1 warning, 202 errors in 193.17s (0:03:13)
This is the failure already observed on exactly this tree, so it was not run again
```

It was the same witness folder and the same timing as the 1.69.0 run, at every Stop, and only
an edit to the code stopped it. On the same tree `make test` passed 4442.

The gate remembers a failure it has observed and repeats it on the same tree instead of running
the suite again (decision 0013). Repair 0033 in 1.69.2 took that memory off records the old
run had left, and it works on a clone that upgrades in one step. It runs once per clone,
though, and a session started before the upgrade keeps running the hooks it started with. So a
session still on 1.69.0 wrote the false red after the repair had run, and the upgraded gate
repeated it. Replaying that order on this repository reproduces the report on 1.69.3 exactly.

### What changed

- **A red record carries the version of the gate that reached it**, and the gate repeats only
  its own. The same tree judged by a different gate is not the same run, so a record from
  another version, or from before records carried one, is run again.
- **Its count binds only this gate's runs.** The number of tests a failing run executed is the
  mark a later green has to reach, and 1.69.0 counted 4594 over a suite that runs 4384 as
  configured. That mark no longer holds a run of another version back, and it is not carried
  into a record this gate writes. The number of tests the tree declares still guards the record
  as before. It is counted from the test files rather than taken from a run, and it is what
  keeps deleting the failing test from clearing a red suite, across an upgrade too.
- **A green stamp is this gate's own too.** The pre-push hook skips its run for a tree on
  record as green, and a green that another version reached no longer excuses that.

Decision 0013 now names the fourth bound it had been missing: the record must have been reached
by this version of the gate.

### How it was checked

The report's order, replayed against the real code of both versions: a 1.69.3 session starts
and runs the repair, a session still on 1.69.0 hooks writes the false red, and a 1.69.3 Stop
follows on the same tree. Released 1.69.3 repeats the old verdict and leaves the record
standing. This version runs the suite, passes, and clears the record. Each rule has a test that
fails when it is taken out.

## v1.69.3

The founder's `+merge` no longer has to be sent twice (#232).

### What happened

The founder sent `+merge` on a line of its own, as the gate asks. The first merge after it was
refused:

```
this pull request has not been accepted by the founder yet.
```

The same merge a few seconds later went through, with nothing said in between. It happened
twice in a row, on two pull requests, and each time the session took the refusal at its word
and asked for `+merge` again: four times for two merges.

The word is recorded by `prompt-capture`, the hook that reads the founder's messages, and read
by the gate at the merge. Nothing else writes it, so the only way the second attempt could find
what the first did not is that the record landed between them: the founder's message had
reached the session before the hook recording it had finished. And the refusal claimed more
than the gate knows. It had no `+merge` on record; it had no way to tell whether the founder
had said one.

### What changed

- A merge that finds no `+merge` on record waits up to five seconds for one to land before it
  is refused. `+release` and `+migration` wait the same way. Only a call that would otherwise
  be refused pays for the wait, and it stays well inside the fifteen seconds the harness gives
  the gate.
- `prompt-capture` records the founder's word first, before the session's record is looked up.
  A session whose record was missing was registered there, with locks and git calls, before
  the word was written, and a failure in that step ended the hook silently with the word lost.
- The refusal says what is true: no `+merge` is on record, and none arrived while the gate
  waited. If the founder's last message already says `+merge`, the session is told to run the
  merge once more instead of asking them for it again.

### How it was checked

The harness's side of this could not be reproduced here. What the tests pin down is the order
the report shows: the word recorded two seconds after the call that needs it has started. The
merge from the report, compound command and all, a promotion, and a destructive migration each
go through that way. A merge with no word is refused once the wait is over, in the new words,
and a failure in the session lookup no longer loses the word. Each test fails when the rule it
covers is taken out.

## v1.69.2

The gate's own run of the suite reads the configuration the suite is run with (#230).

### What happened

A repository kept its tests in `backend/`, configured by `backend/pyproject.toml` with
`asyncio_mode = "auto"` and `testpaths = ["tests"]`. It had no pytest configuration at its
root, and declared `"test_command": ["make", "test"]`, which is `cd backend && python -m pytest
tests/`. Every finish that reached past `backend/` was refused:

```
The suite FAILS on the code as it stands — 226 failing of 4594 run by the gate itself with pytest.
```

On the same tree `make test` was green: 4384 passed, 5 skipped. The gate does not run the
recipe. It starts pytest itself, so the count comes from a report no recipe can write. It
started it once, at the repository root, and pytest reads one configuration per run, found by
walking up from where the run starts and never down. `backend/pyproject.toml` was never read.
Without `asyncio_mode`, the tests that asked for the async `pool` fixture errored, 202 of them,
and 24 more failed. The run also collected about two hundred tests that `make test` does not.

A change inside `backend/` alone went through, because `backend/` is detected as a suite of its
own and was run there. A change that also touched a file at the root put the repository's suite
in the plan as well, and that was the run that failed.

### What changed

pytest is started wherever the tests are configured. A test belongs to the nearest directory
above it that carries pytest's section, which is the configuration pytest itself reads when it
is handed that test. Each such directory below the suite's root gets a run of its own, under its
own configuration. The run at the root leaves those directories alone and takes whatever no
project configures. The counts add up, every run shares the Stop hook's one budget, and each
run's output is headed with where it ran, because pytest names files from there. A suite with
one configuration, or none, is still one run, exactly as before.

The same defect ran the other way up. A workspace member's `pyproject.toml` that holds only
`[project]` does not end pytest's search, so `cd packages/api && pytest` reads the workspace
root's section. The gate pinned the member's file instead, and a setting made once for the
whole workspace was lost to every suite detected inside it. The gate now looks upward as well,
up to the repository's root and never past it: a `pytest.ini` beside the clone is still never
read.

`witness_exclude` still names paths from the suite's root. They reach pytest as absolute paths
now, because a relative `--ignore` is read from where pytest starts, and pytest no longer starts
in one place. A project the list names is not started at all.

### A failing test's output is not a count

The red record keeps the number of tests the failing run executed, as the mark a later green
has to reach. It read that number from the end of the run's output, which is whatever the
failing tests printed. A test that printed `9999 passed` set the mark past anything the suite
could run, and the record could never be cleared. A run the gate witnessed is counted from the
gate's own JUnit report now.

### What the upgrade repairs

A red record written by the old run holds that run's count as the mark: 4594, where the run as
configured executes 4384. No passing run could clear it, and its tree hash would have
re-asserted the old failure, rather than running the suite, for the hour after the upgrade.

`0033-let-a-run-as-configured-clear-a-red-suite` runs on the next session start. It drops both
from a record the gate witnessed with pytest over a suite configured apart from its own
directory, in every tree of the clone. The record stays red. Only a passing run of the suite
clears it, and that run is still held to the number of tests the tree declared when the suite
went red.

### How it was checked

The layout from the report, rebuilt with pytest 9.1.1 and pytest-asyncio 1.4.0 and a real
`asyncio_mode = "auto"`: the gate's run of the repository's suite went from 5 errors in 6 tests
to 6 passed, the result `make test` gives. The workspace layout went from 1 failing of 1 to
passing, as `pytest` does from either directory. The tests use pytest's own `pythonpath` in
place of the plugin, so the suite needs nothing new installed, and each of them fails when the
rule it covers is taken out.

## v1.69.1

A pull no longer costs a clone its ledger.

v1.69.0 took this repository's 81 cards out of git, and to git that is deleting them. A clone
that still tracked them and pulled lost every card from its disk, so the release asked the
founder to untrack them by hand first. Every session start since v1.69.0 untracks them too,
but only a pull that came after one was safe.

`0032-restore-cards-a-pull-took` runs on the next session start. A commit that took the ledger
out of git is one that leaves no card tracked at all. Where git carried the checkout across
such a commit, every card it removed that is missing from every state is written back from
the commit before, hidden from git like every other card. A card that moved since is already
on the disk and is not written twice. A card deleted on its own while the ledger was still in
git stays deleted. The order of pull and session start no longer matters, and nothing has to
be run by hand.

Only a checkout git carried across gets anything back: HEAD moved over the untracking by
anything but a commit, as HEAD's reflog records it. A clone made after the untracking never
held the cards and is handed none, since a copy from history is a snapshot the other clones
have long moved past. The clone that committed the untracking kept its cards on its disk, so
a card deleted there by hand since stays deleted.

A card is known by its file name, which never changes, and not by its id, which is not
unique: two sessions once took 0060 in two trees. Replaying this repository's own pull on a
clone of v1.68.0 writes back all 81 cards byte for byte, both cards 0060 included. A clone
made at v1.69.0 gets none.


## v1.69.0

What running the plugin for real found: real Claude Code sessions on real repositories, then
a review of every area of it that had to reproduce each defect before it counted.

### Before you pull this into a clone of this repository

This repository still tracked its own ledger, 81 cards under
`.claude/claude-bestpractice/plan/`, although decision 0018 took the ledger out of git. This
release untracks them. **A checkout that still tracks those files has them deleted from disk by
the pull.** Before pulling, either start one session there with this version installed (its
session start untracks them), or run:

```sh
git rm -r -q --cached .claude/claude-bestpractice/plan
```

If the pull already took them: `git checkout ORIG_HEAD -- .claude/claude-bestpractice/plan`,
then the same `git rm --cached`. Repositories that only use the plugin are not affected: repair
0015 took their ledgers out of git in v1.65.0.

### How this was found

Headless `claude -p` sessions (Claude Code 2.1.280, then 2.1.281) with this plugin loaded from
the tree were given ordinary founder requests on pypa/sampleproject and on a small Node project
using the built-in test runner. The Python sessions finished, but paid for it: a refused
commit, a duplicated card, an invented `.env`. The Node session never finished. It spent all
fifty turns on a Stop gate that kept calling correct work red.

Reviewers then read the plugin area by area: the Stop gate, PreToolUse and its parsing,
sessions and worktrees, the ledger and the pull-request flow, config and repairs, the CLI and
the installer. Every finding below was reproduced against the code before it was fixed, and
every fix's test was shown to fail without it.

One premise did not survive the live runs: that the hook's `cwd` stays in the main checkout
after `cd <tree>` (#213). On 2.1.280 and 2.1.281 it follows the session, after `cd` and after
`EnterWorktree` alike, measured with a probe. The hooks reference says the same. The finding
built on that premise (a card claimed from the tree never counts) is not true any more. The
defects it hid are fixed below under "One session is one session".

### What changes on purpose

- **The founder's config and off switch are read from the main checkout**, for every tree.
  `enabled off` there, or the plugin's `enabledPlugins` entry, stood the plugin down in the
  main checkout alone, while the sessions worked in worktrees. `claude-bp set` writes there
  and changes only the key it names. Before, it rewrote the whole file with every default
  pinned in, the detected test command included. A session in a worktree can no longer write
  the main checkout's config or its off switch.
- **A new tree is cut from the remote trunk as last fetched**, as Claude Code's own default
  `worktree.baseRef: "fresh"` does, and not from the local HEAD of whichever checkout asked.
  That HEAD lags until somebody pulls, so new trees started without work already merged.
  `worktree.baseRef: "head"`, a clone with no remote trunk, or a HEAD holding unpushed commits
  keeps the old behaviour. Nothing is fetched.
- **Every new tree gets the same setup**, whichever path made it: the main checkout's `.env`,
  what `.worktreeinclude` names, and the project's `worktree_setup`. Claude Code stops
  processing `.worktreeinclude` once a WorktreeCreate hook is installed, and this plugin
  installs one, so every project's `.worktreeinclude` had silently stopped working.
  `worktree_setup` had run only where a `DATABASE_URL` existed.
- **`claude-bp-decide accept` and `discard` take the draft's id** that `list` prints. They no
  longer take its position, which moved whenever a sibling filed a draft between `list` and
  `discard 2`. The wrong draft went.
- **`claude-bp-ci off` from a session needs the founder's own `pre_push off`** (decision 0006).
- **Compaction checkpoints are written to the main checkout.** In a tree they were an
  untracked file that kept the tree from ever being removed.

### Every gate runs from an install path with a space in it

The hook commands named `${CLAUDE_PLUGIN_ROOT}` unquoted, and the harness runs them through
sh. From an install path holding a space, as a Windows home directory often does, every gate
exited 127 (`sh: …/Jane: not found`). That is a non-blocking error, so a real session on
Claude Code 2.1.281 ran with no gate at all and nothing said so, and the CLI's own
`claude plugin validate --strict` refused the manifest for it. The placeholder is quoted now,
and the doctor reads each command the way sh does from such a path. The status line that
`claude-bp statusline --install` writes is quoted the same way, and repair 0031 quotes one
written before.

### The Stop gate stopped calling correct work red

- **pytest is driven only where Python is tested.** A `tests/` or `test/` directory was
  enough, so a Node project using `node --test` had pytest run over it on every Stop. That was
  "0 failing of 0 run by the gate itself", a red record, and a session that spent its whole
  turn budget on it. The gate now drives pytest where a config file carries pytest's own
  section or a Python test is declared, and "nothing collected" (exit 5) is not a failure.
  node:test and mocha summaries are read when the project's own command runs, so a run that
  passed is no longer filed as "reported no test counts". The test count stopped counting
  sibling worktrees' tests and `node_modules`.
- **The config pytest reads is the one pinned**: the first file that carries pytest's own
  section, in pytest's own order. A `pyproject.toml` holding only `[tool.black]` hid the
  `setup.cfg` that set `pythonpath = src`, and a green suite was filed red.
- **A runner that is not installed is not a red suite.** pytest in the project's virtualenv
  but not for the gate's `python3` read as "The suite FAILS", and RED SUITE was broadcast to
  every sibling. Now the turn is refused as an environment problem, with nothing filed red and
  nothing broadcast.
- **A red record is cleared by its own suite passing, and only by that.** A green in
  `backend/` cleared the record for `web/`. A suite recorded red under its declared command
  stayed red after the gate watched it pass. One suite's test counts were carried into
  another suite's record, which then could never be cleared.
- **A turn that only changes tests is verified**, and **no suite the diff reaches is dropped**.
  A detected suite that cannot start gives way to the repository's own command, as decision
  0012 says, instead of turning a passing run into "no artifact found".
- **Every run is on the Stop's own clock and leaves nothing running.** The project's command
  and the clean re-run had a fixed 300 seconds each on top of what the witnessed run spent,
  and a killed suite left its servers alive. Each suite now runs in its own process group,
  which is killed when the run ends.
- **The clean re-run gets the committed tree's submodules**, from this tree's own checkouts
  of them, and nothing is fetched. Past the prototype stage, every repository whose tests read
  a submodule was told its committed tree fails.
- **Drift and the tree hash see every uncommitted file, by its real name.** A new directory,
  a quoted non-ASCII name, or a changed tracked file that matched an artifact glob was taken
  for committed. The last one let a green be stamped over a HEAD that had not passed.
- **The gate cannot re-enter itself.** Its own pytest run carried no recursion token, so a
  suite that fires the Stop gate on the same clone ran 157 times for one Stop. Each run also
  has a token of its own now, where a sibling worktree used to overwrite the shared one.
- **Nothing the gate keeps holds a secret.** What a failing suite printed went into the red
  record, the failed attempt and the open item unscrubbed, and a production password landed in
  untracked files one `git add -A` from history.
- The rest: `go env -w GOFLAGS=…` narrowed the gate's own `go test`; an over-long file name
  in a failure and one unbalanced quote in `test_commands` each crashed every Stop; the block
  memory was lost on the next tool call, so the ceiling filed "continuation ceiling reached"
  with no reason; a verified turn that asked for notes kept its block counter and its leases;
  a failing file with a space in its name was blamed on the trunk; `evidence.landed` spawned
  up to four git processes per changed file (1,500 files: 12.7 s, now 0.6 s).
- **A JUnit report's failing files are read.** Since they were added in v1.66.0, a case
  counted as failing only when its `<failure>` element had children of its own. One holding
  just a message and a traceback has none, so the gate never learned from a report which
  files failed.

### The founder's word is asked for every merge, and read only from what they typed

- **Every merge needs `+merge`.** `gh pr merge <N>` skipped it whenever the obligation on
  record did not match. A merge through the GitHub MCP tool never reached the gate at all: the
  PreToolUse matcher was a list of names, which the harness compares as exact strings. The
  matcher is now a regular expression that also admits any server's pull-request tools, and
  the tests evaluate it the way the harness documents.
- **The word is spent when the merge is allowed**, not when it is refused over its blockers.
- **`+merge`, `+release` and `+migration` count only when the founder typed them.** A pasted
  diff, a fenced code block, a task notification that printed its own closing tag, or a pasted
  Stop block quoting the task all granted them. A message that opened with a pasted refusal
  lost the founder's own `+merge` under it.
- **`+release` is asked of a command that deploys**: vercel, netlify, fly, railway, kubectl
  against a prod context, terraform and helm naming production, `eas update` to production, or
  a deploy script told production. `npm ci --production`, `git grep -- --production` and
  `terraform plan` were refused, and a `git grep` spent the word the real deploy needed.

### One session is one session

A session that moved into its own tree became a second identity. `claim` of its own card was
refused as held by a live session, which was itself. The database gate refused it over its own
record, its removal of its own tree went to the shell standing in it, and `git add -A` in its
tree was refused over its own leases. `sessions.identities` now unites one session's ids: the
same harness id and the same CLI process. Where no pid can name the process (macOS, Windows),
the tree this plugin made for that harness id links them instead. `claude -p` children that
share a harness id stay separate. The board no longer lists a session's own earlier id as a
sibling.

The founder's instruction comes along too. It was recorded under the id the session had when
they spoke, so a session that entered its tree straight after had none there, and the card
rule, which reads it, never fired at the first write. In the live runs every file was
written first and the card was asked for at Stop. Now the first write in the tree asks for
the founder's card, and the runs claimed it before the code.

### The ledger

- **The founder's instruction is one card.** A founder's card belongs to the session their
  message opened it for, rather than to whichever session's founder spoke next. Every refusal
  that asks for a card names that card (`update <id>` then `claim <id>`) instead of `add`,
  which filed the instruction a second time.
- **Every card command a refusal prints runs.** `add` without `--done-when` was always
  refused by the `claim` after it, and `--paths <the files this touches>` was a redirect to
  bash (decision 0020). The tests run the printed lines through bash.
- **A card is claimed under a lock**; two parallel claims both "succeeded" 11 times in 12.
  `pause` and `done` refuse a card a live sibling holds. A closed card covers only the files it
  named, not every write for the rest of the session.
- **Cards survive odd input**: a title with `---` in it, a newline in a value, a 300-character
  word, a card saved as cp1251. Each broke `add`, `claim` or the card itself, and the last one
  refused every write in every session.
- **The ledger stays out of git after the upgrade.** A tree cut later from a trunk that still
  tracked cards put them back into git with its next commit (#219).
- `done 7` tells a session waiting on 0007, as `done 0007` did. Attempts and decisions are
  numbered across worktrees, so two trees no longer both file 0001, and an attempt naming
  several files is relevant to all of them, not only the first.

### Pull requests

- **A pull request opened with the GitHub tool is filed**, and so is one that
  `claude-bp-ship --pr` opens. One closed without merging is discharged, whether by
  `gh pr close`, by the tool's `state: closed`, or by its branch no longer existing. Before,
  it stayed on the board as open for thirty days.
- **A branch's second pull request gets its own number**, not the merged first one's.
- **A pull request body and the ship summary list this branch's cards**, not the last cards
  in the clone, and a pull request is measured against the remote base before a stale local
  one. A merge of one file had closed this session's card over another session's release.
- **The founder's files under `.claude/` are uncommitted work**: decision records,
  `settings.json`, commands and skills. A pull request that did not carry them was called
  ready, and the branch was taken for delivered.
- A close naming another repository settles nothing here.

### Refusals that were wrong

Each of these refused a call no rule objected to, and several provisioned a worktree for it:

- `sed -n '1,20p' file | grep -in x` read as `sed -i`; `grep "open('x', 'w')"` or a
  `gh pr create --body` describing one read as a write; a credential-looking `NAME=value`
  handed to a command (`PGPASSWORD=postgres psql`) read as a write of it.
- A commit message was judged by the first line of a heredoc, and quoting was read as text:
  `'Don'\''t …'` became `'Don'`. It is now read the way the shell reads it, one segment at a
  time and past git's own options such as `-C <tree>`. Before, `git status` followed by
  `git commit -m wip` on the next line was never judged at all.
- A path git ignores, or an absent ignored directory, was owed a card.
- `git pull --ff-only` of the main checkout, `git -C <main> stash list`, and the subshell one
  refusal prescribed were refused by the next rule (decision 0017).
- A path with a space broke the command a refusal printed; a quoted `cd` or `-C` was read as
  the word after it. Every path a refusal prints is shell-quoted now.
- `echo "\ud800"`, a 300-character file name, or a NUL in a path crashed the gate, which
  fails closed.

And one the other way: a write into a provisioned tree from the main checkout was exempt from
the card rule as "under `.claude/`". It is judged in the tree it lands in now.

### Approvals that were wrong

`vouch` approves a call with no permission prompt, so each of these ran unasked:

- **A command on the next line.** shlex reads a newline as a space, so `git status` followed
  by `rm -rf src` on the next line was vouched as a status, and `git log` followed by a
  `curl … -d @.env` as a log. A `#` inside a word started a comment and hid the rest of the
  line. The line is now split where bash splits it.
- **An option that runs or deletes something**: `rg --pre=rm` deleted the tracked tree, and
  `pytest --basetemp=<outside>` emptied a directory. Each whitelisted program now carries the
  options that open such a door.
- **A write spelled as a check**: `black src/`, `ruff check --fix`, and plain `tsc`, which
  emits. `git add` and `git commit` were vouched in the main checkout where `sed -i` is
  refused. These go to the permission layer now; nothing new is refused.

### Worktrees, branches and the reaper

- **A branch is deleted only on proof that its own work is in the trunk**: its tip is an
  ancestor of the remote trunk, or every file it delivers is identical there, mode included.
  The reaper had force-deleted the branch a tree was made on after judging the one it stood on,
  and lost an unmerged commit. `git branch -d` answered against the upstream, so an open pull
  request's branch went. A mode change read as delivered. The trunk itself went with a tree
  switched onto it.
- **A session open over a weekend, or in another pid namespace, is not reaped** while its CLI
  runs. The reaper had removed its tree with the CLI standing in it. A reaped session's
  baseline is logged before its record goes, so a resume between the two no longer re-anchors
  at HEAD.
- **Parallel hooks are counted under a lock**, so the fan-out ceiling holds when six Agent
  calls arrive at once; it had allowed all six against three. Trusting trees made at once no
  longer loses all but one of them.
- **The board names commands that run**: a hand-deleted tree gets `worktree prune`, a locked
  one is not offered for removal, and a submodule tree gets `--force` after the status check.
- **A tree is named what the harness asks for, and no database is invented.**
  `WorktreeCreate` carries `name`, and every `isolation: "worktree"` subagent of one session
  had landed in one shared tree. A tree got a `.env` with a derived `DATABASE_URL` in
  repositories that have no database.
- A bare clone's trees go beside it, not inside its git directory. A database name cut to fit
  keeps a hash, so two trees no longer share one. A fact whose first note went stale unsent can
  be sent again, and a drain that fails midway marks what it already sent.

### Nothing the founder owns is written over

- **`~/.claude/settings.json` is never replaced because it does not parse.** A trailing comma
  or a BOM made it read as empty, and every session start wrote a file holding only `autoMode`
  over it. The board now says so instead of "refreshed".
- **A config that does not parse is reported, never read as defaults**, and never moved aside.
  A byte-order mark (PowerShell 5.1 writes one) made the founder's `enabled: false` read as
  true. One malformed value (`"inf"`, `"nan"`, a `package.json` whose `scripts` is a list)
  raised in the reader every gate calls first.
- **Every write finishes or raises.** A short write on a nearly full disk left half a
  `config.json` renamed over the good one, read back as absent. A log torn inside a multibyte
  character read as empty, and `claude-bp-reindex` then crashed with the logs stranded.
- **The repairs run one clone at a time**, a repair is recorded only when it finished, and
  a reindex keeps the repair ledger. After one, every repair ran again.
- **Repairs touch only what is theirs.** Repair 0011 closed a card whenever its files matched
  the trunk in the tree running it, which is any tree that never touched them. Repair 0003
  adopted TODO files from submodules and nested repositories.
- `claude-bp init --force` keeps answered knowledge files instead of putting the placeholders
  back. `install.sh` updates its directory by fast-forward instead of `git reset --hard`.
  `adopt` rewrites only the settings file it takes a hook from, and keeps that file's mode.
- After a compaction a session gets its own checkpoint or none, never a sibling's.

### Secrets

The scrub now takes a whole PEM private key rather than only its BEGIN line, a URL password
with no user (`redis://:<password>@host`), and `Authorization: Basic`, `X-Api-Key` and cookie
headers. Repair 0030 scrubs what earlier versions captured. Commit review now reads a file
whose name holds a space or non-ASCII characters; before, those were never reviewed. The URL
and header patterns run in linear time. A crafted 40 KB line cost the URL pattern 3.4 s on
every Write and every Bash call.

### The push gate

- `record-green` and `record-run`, the hook's own bookkeeping, were approved as this plugin's
  commands, so one call cleared a red record and let `git push` through a red `make check`.
  They are refused to sessions and never vouched for.
- It is installed only where this repository's own config points. A global `core.hooksPath`
  got this repository's hook for every repository on the machine, and `~/.githooks` became a
  directory literally named `~`. On a git older than 2.26 the scope is asked for one scope at
  a time.
- Arming it is locked. Eight sessions starting at once could move the founder's own hook onto
  ours, which then chained itself.
- The chained hook keeps its mode. The baked runner is rewritten when it changes, and a
  module the runner cannot import is a missing runner, not a failure recorded as red.
- `init` and setup keep it off once switched off. `--off` is refused except on `github`, and
  `github` is no longer offered for a workflow it cannot write. Hosted CI reads as unknown
  when `gh` does not answer, instead of a 60-second hang and a traceback.

### Commands and the installer

- `claude-bp doctor`, `statusline` and `policy --prune` run outside a repository. The doctor
  and the status line answer `--help`. The doctor runs against no git config but its own
  fixtures', so a founder's global hooks path or commit-msg hook no longer breaks it or
  receives its hook.
- `claude-bp-report` shows every report it would send, not the first, and `defect` exits 1
  when it records nothing. `claude-bp-ingest` no longer loses a batch over a stack frame
  outside the repository. `claude-bp-options` counts a comparison as covering a dependency
  only when it names it whole: `ws` is not "reviews".
- The installer names a `python3` older than 3.9 as old, not missing. The Windows `.cmd`
  launchers branch on `where`'s exit code, so a refusal is no longer run a second time through
  `python`. That was checked against the cmd.exe documentation, not on Windows.
- A Bash line is tokenised once per hook call, in linear time. A 256 KB commit message cost
  the hook 11.2 s, and now costs 0.33 s.

### Repairs

On the next session start:

- `0018` puts back what a crashed reindex stranded
- `0019` puts back a `config.json` set aside
- `0020` takes our hook out of a shared hooks directory
- `0021` removes the hook left under a literal `~`
- `0022` unchains a hook that calls itself
- `0023` drops an empty quarantine block
- `0024` forgets a pull-request number carried to the next pull request
- `0025` carries checkpoints out of trees
- `0026` forgets a red suite that never ran
- `0027` scrubs what a failing suite printed
- `0028` drops the shared verification token
- `0029` unstamps greens a changed tracked file could hide
- `0030` scrubs captured secrets
- `0031` quotes the status line's path

Repairs 0004 and 0006 run again (revision 2) against the main checkout's config, 0005 moves
trees made inside a bare clone's git directory (revision 3), and 0015 runs again where a
refused `git rm` was recorded as done (revision 2).

### Two notes on the decisions

- Decisions 0019 and 0022 name `git branch -d` as the proof for deleting a merged branch. The
  mechanism is now the same proof asked of the trunk rather than of the upstream or a lagging
  HEAD, then `-D`, for the reasons above. The records are left as written.
- `supersedes: "0002"` retired nothing because of its quotes. 0004 and 0018 now retire what
  they name, and the decisions index counts "9 older" instead of 11.

### For contributors

- `make test` names a missing pytest before the suite fails on it.
- The stdlib-only lint's list for 3.9 names `calendar`, which a repair in this release
  imports; without it `make check` failed its first step on 3.9 alone. A test now reads that
  list on every Python.
- The release-compatibility test extracts each tag's archive with the `data` filter where
  Python has it, which is what 3.14 does by default and what 3.12+ warned about 53 times.
- The check workflow has a read-only token and runs once per push to a pull request.
- `helpers.harness_matches` evaluates a hook matcher the way the harness does, and
  `helpers.hooks_at_once` fires hooks concurrently.
- The shipped-gate tests anchor at the commit they cloned, so they hold on a detached HEAD,
  which is how CI checks a pull request out. Run there, two of them failed: the gate compared
  against a stale local `main` and passed a change with no bump. `test_gitpolicy` runs on its
  own.
- The README's gate table, update path, task-list line, push-gate switch, `claude-bp-ingest`
  line, branch-removal proof and counts match the code, and so do the roadmap's counts.


## v1.68.0

The removal that #220 introduced finishes what it starts, and a session never removes the
tree it is standing in.

### What happened

#224, from the same repository, one release later. The tree goes — and the session that owns
the rest of the cleanup loses the ability to do any of it:

```
$ git worktree remove /home/hedge/dev/startups/fuddy-ugc-card
$ pwd
pwd: error retrieving current directory: getcwd: cannot access parent directories
$ git status
This session is isolated in the worktree /home/hedge/dev/startups/fuddy-ugc-card,
but this command redirects git to the shared checkout via -C. Refusing to run it
```

git deletes the directory the shell is standing in and Claude Code then refuses every git
call in the session, because the worktree it is isolated in no longer exists. Non-git
commands still work, so this is not #174 — but the branch, the database and the sibling
branches are all git. What stayed behind on that machine, per finished task: three local
branches already merged and deleted on GitHub, and a sixteen-megabyte database
`claude-bp database` had created for the tree.

### A removal carries its own cleanup (#224)

`release_mine` and the sweep that clears a dead session's tree now take, in the same act:

- the branch the tree stood on, as before;
- **the database this plugin gave the tree**, when it is the name this plugin derived for it
  and no other working tree of the clone points at it. `drop database` with no FORCE, so a
  dev server still connected keeps it;
- **the local branches beside it whose work is in the trunk** — the `fix/` and `docs/`
  branches a session makes over one afternoon, which belong to no tree and so could never be
  reached by a sweep shaped around trees. `git branch -d`, and `-D` only on decision 0019's
  one proof: every file the branch delivers is already byte-identical to the trunk, which is
  what a squash merge leaves.

A branch any working tree is standing on, and any branch git refuses without that proof, are
untouched. The Stop gate's line says what went besides the tree.

### The removal happens where the session survives it (#224)

`git worktree remove <this session's own tree>` through Bash is no longer run by the shell.
The gate performs the identical act from the main checkout, where nothing is standing in the
tree, does the cleanup above, and denies the call as already done — with `cd <main checkout>`
for the shell that is now in a directory that is gone. `--force` is carried through only when
the session typed it; without it git's refusal over a modified or untracked file is still
what protects the work, and that refusal comes back with `git -C <tree> status` to answer it.

Removing another session's tree is untouched: that is the cross-tree rule's business and it
reaches it unchanged.

### The repositories this already happened in

`0016-finish-removals-done-by-hand` runs on the next session start: for every record this
plugin wrote for a tree that is no longer on disk, it prunes the registration, drops that
tree's database, deletes the branches whose work is in, and forgets the record. The founder
runs nothing.

Decision 0022.

### The edit loop was dead, and two gates lied about why

Found while measuring this release rather than by a report, and both are about the signal a
session works from.

**The sharded runner never ran.** `tools/run_tests.py` put `tests/` on `PYTHONPATH` and not
`plugin/lib`, so any shard that opened with a module importing `claude_bestpractice` before
`helpers` died on `ModuleNotFoundError`. It is not the gate, so nothing ran it and nothing
tested it, and `make test-fast` had been red for releases — which is why every decision
waited on the 350s serial `make check` instead. Fixed, tested (`TestTheFastRunnerIsUsable`),
and the shard count is now twice the cores rather than one per core: these shards wait on
`git`, not on a CPU. Measured on four cores, same 48 modules: 158s at four shards, **121s at
eight**, 130s at sixteen.

`make check-fast` is the new edit loop — every cheap check (about two seconds together) plus
the sharded suite, **131s against 350s**. It says in its own output that `make check` is
still what decides, because one process is what catches state leaking between tests.

**Six tests passed only where pytest is absent.** Found here independently and fixed in
#227 while this branch was in flight, so the fix in the tree is that one: the notes-at-Stop
fixture named its file `check_smoke.py`, the gate drives pytest where pytest is installed,
pytest collects `test_*.py` and nothing else, and a suite that collected nothing is
correctly refused. Green in CI, red on every developer machine with pytest.


## v1.67.0

The one interruption a session gets was being spent at an event where nobody could answer it.

### What happened

A founder typed `/compact подготовься к дальнейшей работе над дизайном в этой ветке` and
got a wall of instructions on screen, no compaction, and a session sitting idle —
*"что не так, почему не компактит"*.

The instructions were this plugin's. `checkpoint` blocked one compaction per session to
make the window write down what only it knew, and the block was written for the model:
three fields, three commands, "then let the compaction proceed". Measured against the CLI
(2.1.278) rather than against the documentation that says the event can block:

```
exit 2               → compact_result: failed, num_turns: 0, model: <synthetic>, 0 tokens
{"decision":"block"} → compact_result: failed, num_turns: 0, model: <synthetic>, 0 tokens
```

No model call happens on a blocked `PreCompact`, on either route. So the reader of that
demand was only ever the founder — whose command had just been cancelled, custom
instructions and all, and who had to type it again to get the compaction they asked for
the first time. Three releases went into fixing the wording of a message nobody it was
addressed to could receive.

### The compaction is never refused again

`checkpoint` is what its own docstring always said it was: a flush, zero model calls, no
opinion about whether the compaction should happen. `claude-bp-doctor` now performs the
act that used to be refused — a manual `/compact` in a session that has done work — and
fails if anything cancels it. Decision 0021 states the general rule the defect belonged
to: a gate refuses only where the refusal reaches the model, and which events those are is
measured rather than read off a table.

### The demand moved to the only event that can carry it

A Stop hook's feedback continues the conversation and the model acts on it — verified the
same way, by running it. So the ask lives there now, and it is better placed than it was:
it fires while the material is still alive rather than as the window hits the wall, and it
covers an automatic compaction, which the old gate deliberately never touched.

It asks once per session, at a clean finish, past `notes_after_calls` tool calls (40; zero
switches it off), and only from a session that has filed nothing — no attempt, no card
body. It asks as feedback rather than as a refusal, which is not cosmetic: a refusal is
counted by the escalation above it, and the fourth one ends a turn UNVERIFIED and files a
permanent failed attempt against work that passed its suite.

Two fields, and each names a command that exists and writes something. The third is gone:
`claude-bp-decide` has no way for a model to file anything — its drafts are harvested from
the FOUNDER's corrections — so "say it plainly and it will be caught" was never true.

### The state it left behind, and one string that lied

`migrate._REPAIRS` gains `0016-drop-the-compaction-marker`: the roll of sessions the old
block had already interrupted is read by nothing now. And `plan.NO_DETAIL` gives the body
a card carries when nobody wrote one a name, because the gate that asks "has this session
written anything down?" has to compare against it — spelled out in two files, it answers
yes for every card ever filed the moment one of them is reworded.

## v1.66.0

Closing the work — putting the tree away, getting the branch to a pull request, leaving
nothing behind — stops being the phase nothing supports.

### What happened

#220 measured a repository where three to eight sessions run on one clone all day. Isolation,
the half this plugin got right, holds: zero commits mixing the board with code and zero
confused HEADs in sixty days. What the same measurement found on the other side:

```
worktrees besides the main checkout:                             38
  branch already merged into main (the tree should have gone):   15
  no commit in 7+ days:                                          28
local branches:                                                 135
  already merged into main (should have been deleted):           31
```

"Remove your tree after the merge" was written in that project's own instructions the whole
time, and fifteen trees stood anyway. That is what an instruction is worth without a mechanism
— and the founder's answer was to give it one: *"когда из ворктри уже все замерджили и модель
даже ВСЕ свои задачи закрыла то она сама его удаляла, так ничего мы не теряем и меня не будет
тыркать она с разрешением"*.

### A finished tree removes itself, and its branch with it (#220)

On the turn the Stop gate allows, a tree this plugin provisioned for this session is removed
when all four hold — and every one of them is a fact rather than a judgement:

- the branch's work is in the trunk, by ancestry or by content identity (a squash),
- this session has closed every card it holds, and closed at least one,
- `git status` in the tree is empty, untracked files included,
- it is not the main checkout, which outlives every session by design.

The act is `git worktree remove` with no `--force`, so git refuses over anything at all in
the tree and the conditions above only decide whether to ask it. The branch goes with `-d`,
or `-D` on one proof and no other: every file it delivers already byte-identical to the
trunk, which is what a squash merge leaves behind and why thirty-one merged branches were
still there. The sweep that clears a dead session's tree learned the same proof.

Verified by its own test, which caught the way this could have gone wrong: asking for the
main checkout's path AFTER removing the tree raised `FileNotFoundError` inside a gate that
fails closed, so the session that had just finished its work would have been blocked by the
housekeeping that followed it.

No migration step ships with this, and that is not an omission: the sweep and the naming
line reach an upgraded clone on its next session start, and the trees already standing over a
merged branch are exactly what they are about.

What it does NOT take is the tree's own Postgres database. Dropping a database is the class
of act this plugin holds for the founder's word, and an orphan database costs disk where an
orphan directory costs a fast-forward — so it is left, and a new tree gets a new one.

`remove_finished_trees: false` turns it off. The cost it accepts, stated plainly: a session
that finishes one task and starts another gets a NEW tree and pays for its setup again —
against which that tree is cut from a trunk that has moved on, rather than being the stale
one that made a suite red on code nobody present wrote.

### What the plugin may not remove, it names (#220)

Deleting a directory another tool created is not a plugin's call, and most of those
thirty-eight trees were not this plugin's. So the board names them, with the command:
`MERGED TREES STANDING` for a tree standing over a merged branch that nobody is in, and
`NOBODY IS COMING BACK TO THESE` for a branch carrying commits no pull request here has seen
(`branch_without_pr_hours`, twelve) and a pull request nothing has moved (`pull_request_idle_days`,
seven). The live example: a branch with one commit, no pull request ever opened, 126 commits
behind the trunk, fixing the very problem two later issues were about — invisible to the
board, to `gh pr list` and to everything else a session reads.

Both lines are empty in the steady state, which is the state the removal above produces, so
the always-on context cost is unchanged at ~332 of 400 tokens. Nothing here calls the
network: the line says "no pull request this clone has seen" and names `gh pr list --head`
rather than asserting there is none.

### `git add -A` stops carrying a sibling's work (#220)

Reported as it happened: *"при обычном `git add -A` в коммит затянуло ~50 файлов ledger от
чужих веток — пришлось делать `reset --soft`"*. In a shared checkout that is the DEFAULT
outcome of the commonest staging command there is. `git add -A`, `add .`, `add -u` and
`commit -a` are now refused when the tree holds paths the coordination layer can name as
somebody else's — a live sibling's lease, a live sibling's card, or the ledger, which belongs
to everybody — and the refusal names `git add --` with this session's own paths filled in. In
a tree of one session's own, which is where this plugin sends every session, it never fires.

### A red suite is measured against the trunk before it is blamed on the session (#220)

A checkout three commits behind failed four tests that were green on the trunk, and the gate
called the suite red on work that was already merged. A failing verdict now says which files
failed, whether they are in this session's diff at all, and how they stand against the trunk:
different from it while the tree is behind → the tree is stale, with `git merge --ff-only`;
byte-identical to it → the trunk is red here too, and that is what to report. It still
blocks, and it never claims the trunk's suite is green, because nothing here ran it.

### Also

The README said `.claude/claude-bestpractice/` holds "tasks, decisions, dead ends" and to commit
it. v1.65.0 took the ledger out of git and did not say so there — corrected, in all three
languages, along with the gate table and the counts.

### Every refusal leaves a command that runs (#220)

Three defects in one day where the prescribed action was impossible, so the founder proposed
an invariant: *"у каждого отказа обязана существовать хотя бы одна команда, которую сессия
может выполнить прямо сейчас. Если её нет — это не гейт, а тупик."* Doctor check 35 provokes
refusals through both funnels — a `deny` and the Stop gate's block — reads every command each
one names, and fails when a named program does not exist on this machine, which is exactly
how #216 got out the door. Its own first run reported a dead end where there was an exit; the
bug was in the checker, and the test for it is in the suite.

## v1.65.0

The plugin's own bookkeeping stops being the founder's dirty tree.

### What happened

#219 is the cause the three dead-ends of v1.64.0 were the symptoms of, and it was measured
rather than guessed. The ledger keeps one file per card in `.claude/claude-bestpractice/plan/`
inside the founder's repository, git TRACKED them, and every session in the clone writes
there. In a repository with three to five sessions running:

```
$ git status --porcelain | wc -l
67                      # all of it board files, from a dozen different branches
$ git merge --ff-only origin/main
error: Your local changes to the following files would be overwritten by merge:
        .claude/claude-bestpractice/plan/paused/0147-inci.md
Aborting
```

From there the chain is mechanical: the shared checkout cannot fast-forward, so it lags
`origin/main`, so `make test` there fails on four tests that pass on the trunk, so the Stop
gate calls the suite red and refuses a session whose work is already merged. A quarter of the
repository's commits over sixty days touched nothing but this plugin's bookkeeping, and one
session came within a `reset --soft` of committing fifty of another branch's cards.

### The ledger is out of git, and stays where it is (#219)

Untracked, which is the founder's own answer to it, and not moved: the cards stay in the main
checkout — the one tree that outlives every other, which is why v1.60.0 put them there — so
`git worktree remove` still cannot take them and the board is still one board per clone.

- `worktree.hide` writes `/.claude/claude-bestpractice/plan/` into `.git/info/exclude`
  alongside the rule it already wrote for provisioned trees. That file and not the founder's
  `.gitignore`: this is a fact about one clone, not about the project.
- The upgrade takes the cards already in the index out of it (`migrate` step `0015`), with
  `git rm --cached` — every file stays on disk, and the only thing that happens in git is a
  staged deletion to commit alongside whatever comes next. `git restore --staged` puts the
  index back for anybody who disagrees, which is why it is `--cached` and not `rm`.
- The health line that reports a Tier A git cannot see no longer fires on this plugin's own
  rule, and no longer counts the cards as records dying with the clone. It now asks what it
  should always have asked: whether the COMMITTED half — the config the gates read, the stage
  ratchet, the attempts a later session must not blindly redo — is reachable. A rule over the
  whole directory is still reported, because there it is right.

What this gives up is stated rather than discovered later: a card can no longer be read in a
diff or carried to another machine through git. The board's job is coordinating the sessions
live in this clone, and nobody was reading it in a diff.

### A card this session closed is evidence that it was working (#220)

`done` cleared the card's owner, so a closed card carried no trace of who finished it — and
the gates ask exactly that. A session that added a card with the right paths, claimed it, did
the work and closed it was then told "nothing on the board says this session is working", with
`claim` answering "task is already done". The only way to keep the gate quiet was to leave the
card open until the session ended, which is the opposite of what closing means.

The owner now survives a closure, and only a closure: `pause` and `next` still release it,
because handing the work back is the whole point of them. Both gates that ask — the Stop
demand and the one at the first write — count a card this session closed.

### A tree behind the trunk says so, in the failure (#217, #220)

A red suite is a claim about the code in front of the session, and a tree that lags the trunk
runs code the trunk has already replaced. Every red verdict now carries how far behind it is
and what to do about it, when it is behind at all.

Named rather than acted on. Running the suite again at the trunk would be a second full run
inside the longest-lived hook there is, and merging the trunk in is a decision about somebody
else's tree.

### Still open from #220

The SessionStart lines it asks for — trees whose branches are merged, branches with commits
and no pull request, pull requests nobody has touched for a month — are worth having and are
not here: always-on context is capped at 400 tokens and currently measures 332, so they need
their own measurement rather than a guess. The plugin removing a worktree by itself after a
merge is not here either, and that one is a choice rather than a cost: a tool that deletes
directories unasked will one day delete the wrong one. With #218 fixed the manual removal
finally works, which was the actual blocker.

## v1.64.0

Gates that held the door shut from both sides, and two that asked for opposite things.

### What happened

Four reports in one day, and two sentences answer all of them: a gate must not refuse the act
that resolves it, and two gates must not ask for opposite things. A switch the founder throws
has to actually throw, and tidying up after finished work is not an intrusion into anybody.

A founder asked, mid-session, for this plugin to be switched off for a project. The flag went
into `.claude/settings.json`, the harness had already loaded the hooks — it reads
`enabledPlugins` when a session starts — and the worktree gate went on refusing every write
and provisioning trees nobody asked for until the session ended. `claude-bp set
require_worktree off` refused them from inside the session that was being blocked (#215).

And in a worktree whose `.env` named a neighbour's database, the isolation gate refused every
write with "set DATABASE_URL in .env to a database name nobody else holds, then `claude-bp
database`" — including the write to `.env`. Doing exactly what the message said was refused by
the same message; the prescribed command answered "there is no psql on this machine" on a
repository whose backend talks to Postgres through `psycopg`; and deleting the copy of `.env`
after the merge was refused too, so a file holding an API key could not be cleaned up. The
only thing that worked was running the write from a directory outside the tree, which is a
hole rather than a remedy (#216).

### Off means off, on the next tool call (#215)

Two switches now stand the whole plugin down, and either is honoured immediately rather than
after a restart:

```
enabled off                                   # config.json, or `claude-bp set enabled off`
"enabledPlugins": {"claude-bestpractice@claude-bestpractice": false}   # .claude/settings.json
```

`pre-tool` returns SILENTLY on every call and `evidence-gate` lets the turn end saying once
what stood it down. Silently rather than approving: approving would still suppress the
permission prompt the founder would otherwise be shown, and a switched-off gate has no
business having an opinion either way.

Only the founder throws it. `config.json` is on `PROTECTED_STATE` already. The settings file
cannot be — a session edits permissions, hooks and env in it for them all day — so exactly one
key is guarded there, in exactly the direction that switches enforcement off, and the refusal
names their line. `claude-bp-doctor` proves both halves now: a known-bad write is allowed with
the plugin switched off, and the session that tries to throw that switch is refused.

Not changed: when the worktree rule fires. Its whole value is that it holds BEFORE the second
session exists, and v1.62.0 is a fresh account of what a shared checkout costs once it does
(#213). A switch the founder can reach beats a heuristic about their intentions.

### A gate never refuses the act that resolves it (#216)

Writing this tree's `.env` is exempt from the isolation refusal, and so is deleting it: a tree
with no `.env` has stopped claiming anybody's database, and after a merge the copy is rubbish
the founder has every reason to remove. One command that writes `.env` AND source is not a
cure and is still refused.

`claude-bp database` — the second half of that same refusal — now runs the project's own
`worktree_setup` when the machine has no `psql`. The message had said where to look ("let the
project do it, which is what `worktree_setup` is for") and then did not use the line the
founder had already written there.

### Two gates asking for opposite things (#217)

A tree lagging `origin/main` runs old code, so the suite was red for a reason that had
nothing to do with the session. It brought exactly the merged files across — `git checkout
origin/main -- <paths>` — and the suite went green. Scope drift then called those files a
change the task never mentioned; reverting turned the suite red again; and the drift refusal
says in so many words that prose cannot answer it, so only a person could break the circle.

`landed` was already the answer to this and was asking the wrong revision. It compared the
blob at HEAD — the content the session had NOT touched — rather than what the tree holds now,
which is what drift is about. Content that is already on the trunk is not this session's
unreviewed change whether it arrived by a merge or by a checkout, and it is forgiven now.

The re-assertion from v1.61.0 made the circle airtight and is unchanged: after the revert the
tree hashes to what was already judged, so the same verdict comes back in a second instead of
in a re-run. That is the truth about an identical tree; what was wrong was the other gate.

### Tidying up is not an intrusion (#218)

A session that had finished, merged and was removing its own worktree was refused: "this git
command operates on the main checkout … Run it in your own tree." It moves no HEAD there,
touches no index and discards nobody's uncommitted work — it deletes another directory, the
one belonging to the session asking — and git will not remove a tree from inside it, so the
advice named the one place the command cannot be run.

`git worktree remove <path>` now counts only the tree it removes; `-C <checkout>` is where the
command runs, not what it changes. `git worktree prune` joins `worktree list` as a read: it
deletes no tree, it forgets the records of trees already gone. Everything else keeps every
rule it had — a `reset --hard` aimed at the main checkout is refused exactly as before, and so
is one hiding behind a `worktree list` in the same line.

### A convention is a fact about a project, not a default (#215)

`commit_conventions` demanded `type(scope): summary` in a scratch repository whose single
commit was prose, over a convention nobody in it had ever used. The gate now reads the
repository's own log: a convention is enforced where a majority of the last twenty subjects
carry one, and an empty or unreadable history reads as "no convention". Everything else this
gate asks — not empty, not "wip", long enough to say something — is about the message being
readable at all and still holds everywhere.

This repository's own log is prose, so the gate no longer demands a convention here either,
which is the right answer and was not the behaviour before.

### Left open deliberately

The premise note in #216 — a repository whose `conftest` makes its own database per run cannot
collide, so the gate fires where there is nothing to collide over — is real and is not fixed
here. Inferring it means reading somebody's test setup to decide the most consequential
question this gate asks. `isolate_databases off` is the honest answer and the refusal names it.

## v1.63.0

Six changes: two standing rules the founder had been enforcing by hand, and four gates
that refused the wrong thing.

### A block is the session's to resolve, not the founder's to hear about

The shape, watched often enough to name: a gate refuses, the session stops, and the person
who installed this plugin so they would not have to read hooks is handed a paragraph about
a path scanner. Three of the defects fixed below sat open for exactly that reason — hitting
one cost a conversation, and reporting it cost another.

Every refusal about something the session can act on now carries one standing instruction:
work out whether the gate is right and do what it names, or decide it is wrong and file it
with `claude-bp-report defect "<what it refused and why that is wrong>"`. The Stop gate
refuses, once, a turn that ends on such a block with nothing done about it.

`claude-bp-report defect` is the other half, and it is what keeps the rule honest rather
than a demand for obedience. A crash files itself; a gate that runs exactly as written and
refuses the wrong call cannot, because nothing failed. It costs the turn nothing, it sends
nothing without `claude-bp-report send`, and the founder reads a count on a surface they
already look at.

The refusals that genuinely wait on a person carry none of it and leave nothing for the
Stop gate to ask — an unapproved merge, a production deploy, a switch that is theirs to set.
For those, "tell the founder and stop" IS the finish, and decision 0006 says why. Decision
0014 records the rest.

### A spawn names the tier it runs as, and the count is the founder's number

Claude Code resolves a subagent's model from the call, then the agent's definition, then
`CLAUDE_CODE_SUBAGENT_MODEL`, then the parent session — so a spawn that names nothing runs
on the parent's model, which here is the most expensive one available. The three agents a
session reaches for without thinking (Explore, Plan, general-purpose) have no definition to
pin anything, so a search for a filename ran on the model chosen for architecture, several
times over, and nothing recorded a choice because none was made.

An `Agent` call is now refused unless a model is named on the call or pinned in that agent's
own definition, and the refusal says what each tier is for. `inherit` counts from a
definition and not from a call: in a file it is a decision somebody wrote down, on a call it
is the default spelled out.

The count is bounded with it. `subagent_fanout`, three by default, is how many subagents one
turn may start; the budget starts again at the founder's next message, and `0` switches it
off. Each agent pays for its own context of the repository before it reads a line of the
answer, so a fan-out is the costliest way there is to go slightly faster — and four agents
searching one tree return one answer four times.

Asked at `PreToolUse`, because that is the only place it can be asked: `SubagentStart` is
documented as unable to block a spawn and is handed neither the model nor the prompt.
Decision 0015.

### A merged pull request is not an open one (#205)

Nothing here watches GitHub: the obligation is discharged by the merge this plugin performs,
so one merged from the website, from another clone, or with a `gh pr merge --squash
--delete-branch` the tokeniser declined stayed OPEN forever. A founder was told to report and
merge a pull request that had been merged days earlier and whose branch no longer existed.

The Stop gate and the status line now settle a record whose work is already on the trunk,
asked of git and never of the network. An ancestor test answers an ordinary merge — including
one the trunk has since moved past — and a content test answers a squash, where the branch tip
is an ancestor of nothing: every file the branch delivers is byte-identical to what the trunk
holds. A partial match settles nothing, because settling one that is really open costs the
founder the single reminder they get.

### An SQL operator is not a redirect (#205)

`select … where data @> '{"k":1}'` sent to psql was read as a redirect, and the board gate
refused the call for "working on @" — a path nobody named, in a command that writes no file.
A `>` that is half of an operator is no longer a redirect: `@>` and `<@` in SQL, `->` and
`->>` in jsonb and C, `=>`, `<>`, `|>`, `%>%`. `&>` stays a redirect, because it is one. A
target with no name left in it — a bare `@` — is not a file.

### An expression is not a credential (#205)

`const tokens = useMemo(() => parse(raw), [raw])` was refused as an assigned secret: the name
matched, and the value was eight characters of ordinary React. The founder renamed a variable
to get their file written, and the issue reporting it was refused for quoting the line.

An unquoted value containing brackets is code, and a secret worth rotating is a literal — no
service accepts `useMemo(()`. Quoting stays the discriminator it is everywhere else in that
module: `password = "hunter2(correct)battery"` is still a credential.

### A repair that dealt out the defect it cleans up after (#208)

`_carry_this_worktrees_tasks_home` moves a task file out of a worktree and into the main
checkout on the next session start there. Two worktrees of one clone have two indexes, so
that move cannot be one rename however git is asked — the deletion belongs to the tree the
file left and the addition to the tree it arrived in — and it staged neither. A committed
card carried home therefore left a bare `D` in the worktree with no counterpart anywhere,
which is the exact shape of the fifty stranded files #208 was about, produced by the repair
that exists to undo them. Both sides are staged now, and where the founder does not commit
the ledger neither index is touched (decision 0008).

`claude-bp-plan --version` printed nothing and exited 2, which is how a report about all of
this could not say which version it was against. Every `claude-bp` command answers
`--version` now.

## v1.62.0

Reports from three sessions, one shape: the plugin was judging a directory instead of a
session.

### The Stop gate ran the suite in somebody else's checkout (#213)

A session works in its own worktree, as this plugin's own rule requires. A hook does not:
`cd` inside a Bash call moves the shell, not the harness, so every gate went on being handed
the directory the chat started in — the main checkout, which in the scene this product is
built for is shared by three to eight sessions at once.

So the Stop gate ran pytest there, on a tree four commits behind `origin/main` carrying
another session's staged edits, and refused the finish over a test that had been renamed and
fixed in `main` weeks earlier. It counted 335 changed files belonging to nobody present and
demanded a card for them. The only way to clear it was to commit or update a shared tree the
worktree rule forbids touching: a gate demanding what the same plugin refuses.

Two halves, both fixed. The gate now resolves its context in the tree this plugin
provisioned for this session — and only there: a tree git no longer has registered, or one
nobody recorded, leaves the context exactly where it was, because a gate that guesses which
checkout to judge is worse than one that judges the wrong one loudly.

And the diff is now what this session changed. `changed_files` scanned the whole working
tree for uncommitted work on top of the baseline diff, so a file another session had left
mid-edit before this one started counted as this session's for the rest of its life. The
baseline commit already captures the tree as it stood at session start, so the diff is taken
against it.

### A closure reached one worktree and died there (#210, #212)

`done` moved the copy of the card the command could see and no other. Reading has unioned
the siblings since #123, so the board looked right — it keeps the most advanced copy — right
up until the tree holding that copy was removed, and the task came back from the dead as
`next`. Closures scattered across three trees in one reported session.

The same defect with a different slug on the stale copy is #212: dedup is by filename, so a
copy amended in another tree is never deduplicated away. `claude-bp-plan done` printed
success, the file moved to `plan/done/`, and `list` went on showing the task as waiting —
a command reporting success over unchanged state, which is the one thing a ledger may never
do.

A transition now moves every copy of the card in the clone, and `update --note` writes into
every copy for the same reason. Ledgers older versions scattered are reconciled on the next
session start: every copy is brought up to the state the board already shows it in, which is
forward-only and cannot undo a closure.

`update --note` also stopped dropping `after` and `with`. They were lost by omission, so a
note on an ordered card silently cut it loose from the order it was written to respect.

## v1.61.1

A state transition moved the file and never told git.

### What happened

Fifty-odd tracked task files showed up as unstaged deletions in one working checkout, with
nothing anywhere to say where they had gone (#208). Nothing was lost — every file was
intact one directory across, under `plan/paused/` — but `git status` could only show the
half it could see.

The ledger has always encoded a task's state in its directory, and the module says a
transition is `git mv`. It was not: `_move` wrote the new file and unlinked the old one,
entirely outside git. That is invisible while both paths look the same to git, and this
repository is exactly the case where they do not — the founder's global ignore covers
`.claude/claude-bestpractice/`, which the health line already reports, so `plan/paused/`
was never tracked while `plan/next/` and `plan/doing/` were committed months ago. Pausing
a committed task therefore deleted a tracked file and created an ignored one.

### What changed

A transition now carries the move into the index when — and only when — git is already
tracking the file, with `add -f` on the destination so an ignore rule cannot silently drop
it. Git records a rename, which is what merges cleanly, and a repository that never
committed its ledger keeps an empty index: preserving what the founder tracks is the
opposite of the plugin granting itself a place in their history (decision 0008).

The moves already stranded are repaired on the next session start. Each tracked-but-missing
ledger file is matched by filename against the board and staged as the rename it always
was; a deletion with no counterpart anywhere is left exactly as it is, because it may be
one somebody meant.

## v1.61.0

A single test command per repository, and a failure rediscovered four times.

### What happened

A session opened a mobile-only pull request — the diff reaches nothing under `backend/`.
The pre-push hook runs `make test`, which is the backend's pytest suite, and one test in it
fails for the contents of a local database rather than for anything on the branch. The first
Stop said what this plugin says about a pull request that cannot merge:

```
Report exactly this to the founder and stop. Do NOT push changes to make the check pass
```

The session reported it and stopped. The Stop gate then refused the finish four more times
— `[1/4]`, `[2/4]`, `[3/4]`, `[4/4]` — each refusal re-running the whole backend suite for
about three and a half minutes, over a failure nothing had changed and which this plugin had
itself forbidden the session to fix. Fourteen minutes of wall clock to re-answer one
question, and the jest suite that DOES cover the change was invisible throughout, because
the gate knew exactly one command (#206).

Four separate defects, and the shape they share is worth naming: every one of them is this
gate assuming a repository is one project with one suite on one tree.

### A suite is a path, not a repository (#206)

`test_command` was the whole vocabulary. Now `test_commands` maps a path to a command, and
the gate runs only the suites the diff actually reaches:

```json
"test_commands": {
  "mobile/": "npx jest --ci",
  "backend/": "make test"
}
```

`test_command` stays what answers for everything no entry claims, and a diff that reaches
past every scoped suite runs it too — so a single-project repository behaves exactly as it
did. Subprojects are also DETECTED, two levels down, by the same rules that detect the
repository's own runner: `mobile/package.json` with a `test` script is a suite whether or not
anybody wrote it down.

Declared and detected are trusted differently, and that asymmetry is the guard against this
inference making anything worse. A suite the founder named is a promise about how those files
are tested, so a wrapper reporting that its runner is missing refuses the finish. A DETECTED
suite is a guess, and a guess whose runner is not installed is dropped — the repository-wide
command answers for those files, which is precisely what happened before anybody guessed.

Everything downstream is scoped with it: the declared-test-count floor counts the suite's own
subtree (against the whole tree, three jest tests look like a run that missed three thousand
backend ones), the artifact is looked for in the suite's directory, the clean-checkout re-run
runs in it, and the red ledger records which suite failed so the line the founder reads names
it. A scoped green is stamped as scoped, so one passing jest run cannot make the pre-push hook
skip the backend suite for the same tree.

More than three suites in one diff collapses back to one wide run. The Stop hook has a fixed
budget and every suite in the plan spends part of it; the suites now share one deadline rather
than each being handed the whole of it.

`detect_suites off` switches the guessing off entirely, leaving `test_commands` and the
repository-wide command. That is the STRICTER setting — the wide command then answers for
everything, as it did before suites existed — which is why it is a founder's switch and not
an evidence key: a blocked session has nothing to gain by asking for it. An inference about
somebody's repository layout that they cannot switch off is one they have to live with.

### A planted suite is not a suite (#206)

Found by re-reading the change adversarially rather than by anything failing, and it is the
one part of it that had to be closed before shipping.

The count floor that stops a forged `@echo '40 passed'` compares the number against what the
suite's own subtree DECLARES, and `testcount.plausible` passes anything when the tree declares
nothing. A directory holding a `package.json` with a `test` script and no tests at all would
therefore have been a narrow suite with no floor under it — one file for a session to write
itself, every number it reports unfalsifiable, and the repository's real suite skipped for any
diff that stayed inside it.

So a DETECTED suite must declare at least one test. A subtree that declares none is not a
subproject this gate knows about, and the repository-wide command answers for those files —
the behaviour before any of this existed. Writing forty real test declarations to hide one
failure remains possible and remains the price this plugin is content to charge.

`test_commands` needs no such rule and does not get one: `config.json` is on
`PROTECTED_STATE`, so a declared suite is the founder's word by construction.

### A failure already observed is re-asserted, not re-run (#206)

This module refuses to cache a test result, and the refusal is load-bearing: every way of
keying such a cache turned out to be a way of answering "the tests pass" without the tests
having passed.

A recorded FAILURE is different in kind. The worst it can do is refuse a finish that was
already refused, on a tree nobody has touched since it was refused for it — it has no
direction in which it can be generous. So the red record now carries the tree it judged, and
a Stop on exactly that tree gets the failure back in a second rather than in three and a half
minutes.

Bounded three ways, because a suite that is red for its environment rather than for its code
must not be held red by a memory of it: a tree with uncommitted work hashes to nothing and
never matches, the record must name the same suite, and after an hour the suite runs again
whatever the record says. A database that has since been fixed is rediscovered within the
hour rather than never.

### The gate stops asking what it forbade (#206)

The streak of four exists to give a session room to fix what it was refused for. It is not
room when the plugin has told the session to stand down: the pull-request demand says to
report the blockers and not to push changes to make the check pass, and the evidence gate
then refuses the finish until the check passes. The session obeyed the first gate and was
punished by the second.

So the streak now collapses where it has become a contradiction rather than a chance: the
pull request is already with the founder, the refusal is the same one word for word, and the
committed tree hashes to what the last block judged. All three, or nothing changes — without
a pull request in the founder's hands the four chances stand, and a dirty tree hashes to
nothing, so work in progress is never read as a session standing still.

It does not accept the work. Standing down is not evidence and is not taken as any: the turn
ends UNVERIFIED, recorded, filed as a failed attempt and put on the board — exactly as the
ceiling would have ended it three turns later.

### Every tree was materially dirty (#206)

`tree_hash` returned "" for any difference at all between the working tree and `HEAD`. In a
live session there is always one: the gates write their own state under `.claude/`, and a run
leaves `__pycache__` and the very artifact the gate asked it to write. So the hash was empty
in almost every real repository, which silently switched off both things that read it — the
push-time skip shipped in v1.59, and now the re-assertion above.

It asks the same question `material_changes` answers everywhere else in this gate, and
matches the status line rather than slicing it at a fixed offset: `gitctx._run` strips its
output and so eats the leading space of an unstaged line, which took the first character of
the path with it. Every tree then read as dirty over a file called `claude/…` that does not
exist.

### Nothing to repair in a repository that upgrades

Every record this touches is read defensively, so an installation upgrading onto this
carries no state that needs rewriting and `migrate._REPAIRS` gains no step: a red record
with no `path` reads as the whole repository, one with no `tree_hash` is simply re-run,
and a green with no `path` is the wide green it was written as. The repair here is that
the old records still answer the question they were written for.

### Still one command at push time

The pre-push hook runs the repository-wide command, unchanged. It is baked into a shell script
at install time and resolves no diff, so a mobile-only push still runs the backend suite
there. The Stop gate is what refused the turn four times and is what this release fixes;
narrowing the push hook needs the plan resolved at push time and is its own change.

## v1.60.1

A package name read as a file path, and a ledger file named against the wrong root.

### `pip install` was a write into the repository (#203)

`bash_write_targets` matched its verbs with `\b`, which finds them as ARGUMENTS as well as
commands. `install` is a subcommand of nearly every package manager there is, so:

```
pip install pdfminer.six   ->  writes <cwd>/pdfminer.six
docker rm mycontainer      ->  removes <cwd>/mycontainer
```

Neither path exists and neither command goes near one. From the main checkout the
main-checkout rule then refused the write, provisioned a worktree nobody asked for, and
said to redo the write there. Every `pip`, `npm`, `cargo`, `go`, `apt` and `brew` install
run from the main checkout was blocked that way. The session that reported it gave up on a
local PDF extractor and read seventy-two pages into the model context instead.

The gate had been judging the TARGET rather than the session's directory since #37, which
is correct and is why this was not caught: the rule was right and the target was invented.
A verb now counts only in command position — start of a segment, or past a `|`, `(`, `` ` ``
or `{`. Wrappers pass through, because the verb after them still names files: `git rm
secrets.env`, `sudo rm -rf /etc/x` and `xargs -0 rm` are all still scanned, and the leases
and the protected-state refusal that read this list keep everything they had.

### The scanner did not follow the shell into every segment (#203)

Two more paths in the same command, found while reproducing the first:

- The interpreter scan ran against the whole line and the session's own directory, never
  the `cd`. `cd /tmp/scratch && python3 -c "open('out.txt','w')…"` was refused as a write
  to `<repo>/out.txt`.
- `_CD` did not recognise a `cd` inside a subshell — which is the form this gate
  *recommends*. `strands_the_shell` answers with "`(cd … && ...)` leaves this shell where
  it is", so taking the plugin's own advice was what triggered the refusal.
- `cd ~/scratch && rm -rf junk` resolved to `<repo>/~/scratch/junk`. That is #37 again,
  fixed in `_resolve` at the time and still live in this half of the file.

Segments now carry both copies of themselves — blanked for the path scan, raw for the
interpreter scan — and blanking preserves length, so one set of offsets cuts both.

### `claude-bp-plan add` crashed after writing the task (#202)

v1.60.0 moved new task files into the main checkout so `git worktree remove` could not
delete them. The CLI still named the file relative to the tree the session is standing in,
and `relative_to` raises on a path outside its root:

```
ValueError: '…/fuddy/.claude/claude-bestpractice/plan/next/0241-….md'
            is not in the subpath of '…/fuddy-accounts'
```

The id was printed and the file was written first, so the task existed and the command
failed anyway. `plan.named_for` names a ledger file relative to the session's tree while it
is inside it — every repository with no worktrees, and so nearly every line this prints —
and absolutely once the two roots differ, because a relative path into a tree the reader is
not standing in resolves to nothing.

## v1.60.0

The board was one board per worktree, and `git worktree remove` was a delete button.

### What happened

A session in `../fuddy-science-first` added fourteen tasks. They were written into that
worktree's `.claude/claude-bestpractice/plan/next/` and nowhere else. A global ignore rule
covers `.claude/claude-bestpractice/` in that repository — the plugin's own health line
already says so — so git never staged them either. The worktree was their only copy, and
`git worktree remove` would have taken all fourteen. They survived because the founder ran
`git add -f` by hand (#200).

Reproduced on a fixture before anything was changed, and the reproduction is worth stating
exactly, because half the report did not reproduce:

```
before `git worktree remove`, listed from the main checkout:  0001  Science first pass
after  `git worktree remove`, listed from the main checkout:  GONE
```

**Listing was already right.** `load_all` has unioned every sibling worktree since #123, so
a task added in a worktree IS on the board everywhere while that worktree exists. What was
wrong was durability: one copy, in the most temporary tree in the clone.

### New tasks land in the main checkout

`plan_dir` now resolves to the main checkout — the one tree that outlives all the others.
One line, one caller: `add` is the only thing that creates a task file. Transitions still
happen where the FILE is, because `_move` follows it, so claiming and closing from a
worktree keep working and a task already sitting in one keeps moving.

It never fails an `add`: a clone whose trees cannot be listed falls back to the local tree,
because a task written somewhere awkward is recoverable and a task refused is not.

### And the ones already stranded are carried home

`migrate._REPAIRS` gains a step that moves this worktree's task files into the main
checkout on its next session start. **This worktree's only, never a sibling's** — a session
owns the tree it stands in, and each tree runs the repair for itself, so no session reaches
into another's files while a claim is being written there.

A name already present in the main checkout is left alone rather than overwritten. The
reader ranks copies by how far the lifecycle carried them, so carrying a stale `next` over
a `done` would be the reversal #123 fixed, re-entered through the repair. There is a test
for that specific reversal.

### What is still true and was left alone

The ledger is still Tier A, still one file per task, still committed. Moving it to the git
common dir was the report's first suggestion and was not taken: Tier B dies with the clone,
and a board that cannot be committed is a board that cannot travel to another machine or be
reviewed in a diff.

The remaining half of the founder's setup — that a global ignore rule keeps the ledger out
of git — is unchanged and is not this fix's to make. It is reported already, on every
board, by the health line the issue quotes.

### On the tests

Six mutations, each caught — but three survived the first run and all three were worth the
time. One was an untested branch: `main_checkout` shells out to git with a timeout, so it
can raise, and the fallback that keeps an `add` from being refused had nothing holding it;
it has a test now. One was a redundant line — an `is_worktree` guard saying the same thing
as the equality check below it, which is why nothing could tell them apart — and it was
deleted. The third was a malformed mutation of mine rather than a gap: `A if False else B`
never evaluates `A`, so the mutant was a no-op; it was replaced with one that expresses a
real defect, cutting the sibling union that lets a worktree session reach the file at all.

The slop gate caught one more thing this nearly shipped: the repair came in at cyclomatic
complexity 11 against a budget of 10, and was split rather than ratcheted.

## v1.59.0

The suite ran for fourteen minutes, and the gate said nothing had ever run.

### The observation was thrown away

On a branch whose pre-push hook had just run the full backend suite — 3436 passed, 1
failed, 880 seconds — three surfaces reported:

```
no test run has ever been observed on this branch
```

and the Stop gate then re-ran the same suite to rediscover the same failure. The hook had
watched the exit code and discarded it: `record_green` fires only when the checks PASS, so
a failing run left no trace at all, and absence of a green was being reported as absence of
a run (#198).

The hook now records the run itself, pass or fail. The three surfaces say what was seen:

```
the last run observed on this branch FAILED (2h) — `make test`; nothing has passed since
```

### A fact, never a blocker — and that is the whole design

The obvious place to bank a failure is the red ledger, and it is the wrong one. That ledger
holds a merge until **the same command** passes, and the hook's command is routinely not the
gate's: the hook runs the project's `make test`, while the gate drives `pytest` directly
whenever it can. Measured on a fixture before choosing: a failure recorded there under
`make test` is cleared by neither a green `pytest` from the gate nor — because
`record_green` declines to write while a red stands — by anything else. The founder's own
workflow in this report, a `--no-verify` push, removes the one later hook run that might
have matched it.

A blocker nothing can clear is worse than the wrong sentence it replaced. So the run record
is its own thing, it blocks nothing, and what blocks is still what the gate itself ran.

**No repair step is needed and that is not an oversight.** A branch carrying only the older
green record would have read as "never observed" the moment this shipped; `last_run` falls
back to it, because a green is a run by definition.

### The checks now die with the push

Second half of the same report: a client that kills `git push` on a timeout left the suite
running, reparented to init. Two of those held a shared test database until they were killed
by hand, and the next push sat in that project's own queue waiting for them.

Reproduced before it was fixed, and the reproduction is why the fix is what it is:

```
SIGTERM to the hook  ->  hook gone, make Terminated, the suite ITSELF still running
```

The suite is a GRANDCHILD, and a signal to one process is not a signal to a tree — killing
`$!` would have reproduced the bug exactly. The checks now run in their own process group
via `setsid`, and the hook's trap reaps the group. On a machine with no `setsid` the checks
run exactly as before: a hook that refused to run them over a missing convenience would be a
far worse failure than the one this prevents.

### One defect of this change's own, caught by its own test

The first version wrote `if make check; then …; fi` and read `$?` afterwards. A condition
that fails with no `else` leaves `$?` at zero, so the failure was recorded and the hook then
exited 0 — every push a red suite should have stopped would have sailed through, on every
tier, silently. The status is captured off the command now, and the test that caught it is
the first one in the new class.

### On the tests

Ten mutations, each caught, including the two that matter in opposite directions: the push
ceasing to fail, and a branch where nothing ran no longer saying so.

## v1.58.0

Six things the plugin was doing to itself, found by reading a paper about somebody else's
runtime and then measuring our own — four of them, and then two more that the first four's
own guard turned up.

### A forked session started with nothing

Claude Code 2.1.258 lists five sources for `SessionStart`: `startup`, `resume`, `clear`,
`compact` and `fork`. The matcher here named four. Matchers filter on `source`, and an
unmatched source skips the hook silently — so `claude --fork-session` produced a session
with no board, no registration, no reap and no pre-push arming: the entire coordination
layer, absent on exactly the workflow this plugin exists for.

Enforcement was never the casualty, and it is worth saying which half broke. `evidence-gate`
adopts a missing record at the branch point rather than at HEAD, so an unregistered session
is over-reported to the gate, never let through. What a fork lost was awareness.

The matcher now lists every documented source, and a test asserts that — against the list,
not against one example, so the next source added upstream fails here loudly.

### Compaction handed back a list of paths instead of the work

The checkpoint wrote the opening request, the last three turns, up to sixty changed-file
lines, and then the work: the claimed card, the ruled-out attempts, the open items. The
restore takes the first 2,400 characters. The work was last, so the work was what went.

Measured on this repository's real path lengths: with the founder's messages at the 300-character
cap the attempt log fell out at 21 changed files and the card at 22. With no readable
transcript at all it survived to 41. There was no configuration in which a large session
kept it. The repository's own restore tests never caught it because every one of them
changes at most three files.

Most of what was being cut was a duplicate: `board.render` re-injects the ledger, the
attempt log and the open items into the same payload, and injects them better — attempts
keyed on this session's subject rather than the last eight by recency, open items filtered
to fresh provenance. What was not duplicated anywhere is the claimed card's body and paths,
because `plan.render_for_board` renders `id` and `title[:80]` and stops. That is the field
the compaction demand blocks the session to make it write.

So the checkpoint now carries the card and drops the three the board already delivers, and
it sits ahead of the file list — the one unbounded section, and therefore the one the
head-slice should eat. A test drives a session that changes 45 files and asserts the card
comes back.

### The one interruption a session gets was spending it on commands that do not exist

`PreCompact` blocks once per session to make the window write down what only it knows. That
block named three commands and got all three wrong:

- `claude-bp-attempt record` — not a subcommand. The verb is `add`. A session following the
  instruction literally got `invalid choice: 'record'`.
- `claude-bp-plan add`/`claim` "to update the body of your task" — `claim` cannot write a
  body, and `add` files a SECOND card for a session that already holds one.
- `claude-bp-decide` — has no direct record; it lists and promotes drafts harvested at Stop.

The existing test pinned the broken spelling in place by asserting the string was present.
The block now names the session's actual card id and the command that actually writes each
field, and the test invokes every command it names instead of matching its text.

### Three refusals sent the session to a command that does not exist

`pre-tool` refused `config.json` and told the session to change the test command with
`claude-bp ci`. `claude-bp set test_command` refused and said the same. `config.py` stated
it as the rule: "`claude-bp ci` owns them because it PROVES the command before it writes
it." All three are false. The spelling is `claude-bp-ci`; its verbs are fixed
(`status`, `local`, `github`, `off`, `record-green`, `green-covers-tree`) and none of them
writes config; and `ci.py` only reads a detected command for the pre-push hook. Meanwhile
`evidence.py` told the reader to set `test_command` in the very file `pre-tool` refuses.

A session told to make finishing verifiable therefore had no path at all, and each of the
three messages it was handed either errored or was refused. `cmd_set` already carries the
name for this shape — issue #108, "the remedy the founder was read out loud was one the
assistant then said it could not perform" — fixed once for gate switches and never for
these keys.

The messages now say what is true: nothing sets `test_command`, it is detected, and where
detection is wrong the founder edits `config.json`, which is refused to sessions and is
what makes it theirs. The test that covered this asserted the broken spelling was present,
which is how it survived; there is now a repository-wide test that takes every string the
plugin emits, extracts the commands named in it, and **runs** them.

### `make check` broke the moment the plugin provisioned a worktree

`check_slop` walked `ROOT.rglob("*.py")` past a skip list with no entry for a worktree. The
plugin puts worktrees under `.claude/worktrees/` by its own design, so a second checkout of
the repository sat inside the repository and every file was counted twice: 22,044 duplicate
blocks against a budget of zero, `complex_functions` 38 against 19, and `make check` — the
one definition of done — exiting 1. `test_release` had the same hole and reported the
worktree's manifest as a second marketplace registration.

Nothing under `tools/` mentioned worktrees at all, so the scope question had never been
asked. It is now asked of `git worktree list` rather than of a directory name, because the
name is a convention and the answer is a fact git already holds.

The first version of the test for this passed against the unscoped scanner — a small
fixture stays under budget even when everything in it is counted twice. It asserts on the
list of files the checker decided to read.

### A half anchor names a path that does not exist

`subagent_brief` applied its budget as a raw character slice, so it ended inside whatever
line the cut landed on — usually an entity, leaving its anchor with the file sliced off.
Measured here: 913 characters over budget, ending at `[plugin/lib/claude_bestpractice/evidence`.
A subagent inherits no project rules and has nothing to check that against. The budget is
unchanged; the cut now falls between lines, and a trailing `## Entities` with nothing under
it goes with it.

## v1.57.0

The gate said the founder had accepted it. The founder had not.

**One thing changes in what you type: `+merge` must now be alone on its line.** See "What
you have to type differently" at the end.

Cut as a minor on the founder's word, and the reasoning is written down because the rule
says otherwise. RELEASING.md's table calls a gate refusing what it used to allow a MAJOR,
and by that table this is one. The founder's call was 1.57.0: this sits in a run of
parallel-session bug fixes, the inline form is typed by one person in one repository, and
a 2.0.0 would signal a migration to everybody else that nobody has to perform. The rule
stands; this is a recorded exception to it, not an amendment.

### What it said

The Stop gate wrote this after every turn, on a pull request with an empty
`reviewDecision`, no approval and no comment:

> pull request on feat/ugc-corrections is open, **the founder has accepted it** and every
> check passes… Merge it now. Their word is already given and it is spent on this merge…

The founder had said, in the chat, «пока не вливай, я не оценил ничего». The session read
the empty `reviewDecision`, was told by this sentence that the word was already given, and
merged two pull requests. One nearly reached people alongside a neighbouring session's OTA
publish. It took a revert pull request and a conversation to undo (#192).

**A claim about a person, made by a gate that cannot see one.** And not merely unverified:
unverifiable. The record behind `accepted` is a single repository-wide flag with no pull
request attached, so even a real `+merge` may have been given for other work in another
session of the same clone. The gate now says what is on record and states that limit —
*"an unspent `+merge` is on record in this repository… that record carries no pull request,
so it may have been given for other work"* — and lets the reader decide. It no longer
speaks for anybody.

That alone would not have prevented the merges, because the flag really was set. So the
two ways it could be set without the founder granting anything are closed too.

### A sentence refusing a merge was granting one

`+merge` was recognised anywhere it ended a line. So:

```
пока не вливай, я не говорил +merge     ->  authorised the merge
```

The refusal and the consent are the same shape — «всё нравится, +merge» and «я не говорил
+merge» differ only in words, and no reading of the words around a token can be trusted to
tell a grant from a mention. **So the shape carries the whole meaning: a grant is a line
that is the token and nothing else.**

This is the breaking change, and it was taken deliberately over the alternative of leaving
a refusal able to authorise a merge to a deploying trunk. The cost is one newline; the cost
the other way was measured in a revert.

### The plugin could authorise its own merge

`is_harness_block` already knew this plugin's own voice and the harness's block shapes, and
it was wired into the task statement alone. The grant path had no such check — so any text
arriving as a user turn could set the flag, and **the inbox delivers this plugin's own notes
exactly that way.** Demonstrated before the fix:

```
GRANTED   the founder actually approving
GRANTED   the founder DENYING it
GRANTED   the plugin's own voice quoted back
```

That is the road that produced #106, #118, #166 and v1.52.0, each time landing on the task
statement, where the cost is a stale sentence. Here it landed on the grant, which decision
0008 says the plugin must never hold. After the fix only the first line grants.

### What you have to type differently

```
всё нравится, +merge      ->  no longer authorises
всё нравится
+merge                    ->  authorises
```

`+merge` on its own line, with nothing else on it. Leading and trailing spaces are fine, a
trailing `.` or `!` is fine, and the sentence before it can be anything. The same applies to
`+release`, `+deploy` and `+migration`.

### On the tests

Six mutations, each breaking one of the three fixes on purpose, each caught — including the
two that matter in opposite directions: a refusal granting again, and real consent ceasing
to work.

## v1.56.2

The founder's `+merge` could be walked past, and the way it happened is the way it happened
twice before: the parser returned a confident argv over a line that ran something else.

### A merge hidden in a substitution was not a merge the gate could see

Measured against the armed gate, before the fix:

```
deny     gh pr merge 48 --squash
deny     FOO=bar gh pr merge 48 --squash
allow    FOO=$(gh pr merge 48) echo hi          <- and bash runs the merge
allow    X=`gh pr merge 48` echo hi
allow    RANDOM=a[$(gh pr merge 48)] echo hi
```

`bash -c 'FOO=$(touch marker) echo hi'` was run to confirm the premise rather than assume
it: all three forms execute. So a **session** could merge a pull request without the
founder's word — which is the entire subject of decision 0006, walked past.

`shlex` splits `$(` into tokens, so `segments` handed back an argv whose program position
was `(`. `runs()` compares position zero, never matched `gh`, and
`pullrequest._gh_subcommand` therefore never reached the regex fallback — which WOULD have
caught it. The fallback was there the whole time; the parser just never admitted it could
not read the line.

Third time this shape: a dangling operator (1.55.0), a `case` terminator (1.55.1), a
substitution (here). Each was the parser answering confidently instead of declining.

### Quoting is the discriminator, and it survives tokenisation

The reason this is asked of the token stream and never of the raw line: matching text is
**#76**, the defect this module was written to end — `echo` of a merge invocation refused as
a merge, `grep` for it in documentation refused as a merge.

An unquoted `$(`, `<(`, `>(` or subshell `(` reaches `shlex` as a token of its own; a quoted
one stays inside a single token. So `echo '$(gh pr merge 48)'` is still text and still
allowed, asserted in the same test that asserts the refusals. The backtick earns a place in
`punctuation_chars` for exactly that property.

**Cost, stated:** `find . \( -name '*.py' \) -print` is declined too — an escaped paren and
a real one are the same token here. A declined line is not vouched for and its gates fall
back to the substring match: the direction that refuses rather than allows, and the one this
module already documents as its failure mode.

No complexity budget was moved. `(`, `)`, `<(`, `>(` and the backtick joined the sets the
existing check already reads, so `segments` stays at 10.

## v1.56.1

A security regression this project shipped in 1.55.0, and an older one beside it that the
same look found. Both were spotted by reading Claude Code 2.1.251's changelog against our
own diff rather than against our documentation.

### A cloned repository could redirect this plugin's writes

1.55.0 taught `atomic_write` to follow a symlink, so nix/home-manager and stow would stop
losing `~/.claude/settings.json`. Right for the founder's home. Wrong for everything else:
**most of what this plugin writes lives in `.claude/claude-bestpractice/`, inside the
repository — and a repository arrives by `git clone`.**

So a repository could ship `failing-suite.json` as a symlink pointing anywhere, and the
first red suite wrote the record through it onto the founder's file. From a HOOK, where no
permission check stands at all. Demonstrated end to end before the fix, and again after it.

`append_jsonl` had the same escape and older: `os.open` follows a link without `O_NOFOLLOW`,
while `os.replace` at least replaced one. It was never covered by the 1.55.0 change because
it never went through `atomic_write`.

Following is opt-in now — `follow_symlink=True` — and passed by exactly the three call sites
that write the founder's OWN files: `~/.claude/settings.json` twice and `~/.claude.json`
once. Everything else replaces a link, which is what `atomic_write` did before 1.55.0.
`append_jsonl` opens `O_NOFOLLOW` and replaces a planted link rather than raising, because a
hostile plant is not the founder's file and a gate that raises there refuses their work over
somebody else's doing.

**The distinction is who planted the link** — the founder in their own home, or whoever
wrote the repository. Claude Code fixed the same class in its own file tools in 2.1.251
("following a symlink swapped inside the working directory after the permission check").
Ours was worse in one way and better in another: worse because a hook has no permission
check to be swapped after, better because the plant has to survive a clone.

Nothing to repair on disk: the escape wrote through links rather than leaving state behind,
and a planted link is replaced the next time anything writes to it.

## v1.56.0

Card 0060. The board had an opening half and no closing half, and the founder had been
watching the consequence rather than reading about it.

### Nothing anywhere closed a card

`plan.complete` had exactly one caller: the CLI. So a card reached `doing` because a gate
demanded it, and left `doing` only if somebody remembered to type `claude-bp-plan done`.
Nobody ever did. This repository's own card 0050 sat in `doing` for four days over a
release it had merged and tagged on the first of them, and it was the ONLY thing in flight
on a board whose whole claim is that it says what is in flight.

That is not untidiness. `doing` is the row every sibling reads to decide what is safe to
touch, so a card over shipped work is the board asserting a collision that cannot happen —
the same lie the reaper and `sweep_idle` exist to stop telling from the other end.

Three things now close them, in the order that costs the fewest turns:

- **A merge this gate clears closes the cards it delivered.** Matched on the files the
  card named against the files the merge carries — a card cannot reach `doing` without
  naming its files, so the question has a mechanical answer rather than needing the model
  to be trusted for one. Costs no turn and asks nobody: decision 0010 already settled that
  `+merge` is the founder's word on the work and the session does the rest.
- **At Stop, a branch that adds nothing over its base and holds nothing uncommitted closes
  them the same way.** That is every delivery this plugin did not itself perform — a merge
  on the website, a branch fast-forwarded by hand, a push straight to a trunk. The same
  fact already decides the opposite demand: while there IS work the siblings cannot see, a
  card is owed.
- **A finish over delivered work with a card still open is refused**, naming `done` and
  `pause`. The backstop, and deliberately last: a demand costs a blocked turn, so it only
  covers what the two automatic closures could not account for.

`pause` is offered beside `done` and is not a formality. Work can reach the base branch and
still not be finished — merged behind a flag, merged and not yet run — and a gate whose
only exit is "declare it done" buys a clean board by making the ledger lie.

### And work done entirely through git needed no card at all

The demand before the first write reads the paths a call WRITES. `git merge`, `git rebase`,
`git cherry-pick`, `git revert` and `git am`/`git apply` name none, so a session could take
another branch in, revert a release or replay a patch series with the board saying it was
doing nothing. Those are refused now without a claimed card.

`status`, `log`, `diff` and `show` are absent from that list, because reading is not doing
— and `echo "git merge main"` is not a merge either, which is #76 one gate over: the
decision is made on the program being run, not on the text of the line. `--abort`,
`--continue` and `--skip` are never refused; stranding a session in a conflicted tree it is
then not allowed to leave is the wedge every rule here is written against.

`commit` and `push` are absent too, and for a sharper reason than reconnaissance: by the
time anything is committed the write demand has already fired, and a merge that just closed
its cards correctly would have the push after it refused for having none.

`git -C ../other merge main` reached none of this before today. `shellcmd.runs` compares
the words straight after the program, so a global option read as the subcommand — the argv
is walked past global options now, in the one place a rule keyed on a git verb has to look.

### The upgrade closes what it left behind

`migrate._REPAIRS` gains a step: an in-flight card whose owner is not a live session and
every one of whose files is byte-identical to the trunk is closed, with what closed it
written into the card. Conservative where the live rule is not — ALL of the files rather
than any — because this infers a delivery it did not watch, unattended, in somebody else's
repository.

## v1.55.1

Card 0059, the divergence 1.55.0 wrote down instead of guessing at. Looked at properly, it
was worse than the note said.

### A compound statement was being handed to gates as argv

`;;` only means anything inside a `case`, and `shlex` returns it as one ordinary token. Both
readings that produced were wrong, in opposite directions:

```
a ;; b                       bash REJECTS the line; this read `a` with two arguments
case x in a) echo 1;; esac   bash ACCEPTS it;        this read ONE command named `case`
```

The second is the worse half, and it is the one the 1.55.0 note missed. A compound statement
is not a simple command, so every gate asking "which program is this, with which subcommand"
was being handed nonsense and answering confidently — a vouch, a merge check, a deploy
refusal, all reading `case` as the program.

Both now decline the line whole, which is this module's documented failure direction:
an unparseable line returns nothing and every caller falls back to the substring match.
Knowing whether a `;;` is inside a `case` needs a parser this module does not have and
should not grow.

**Cost, stated rather than buried:** a real `case` statement is no longer vouched for, and
refusal gates substring-match one instead of parsing it. That is the direction that refuses
rather than allows.

Asserted against bash on 26 lines in both directions, `case` statements included — bash
accepts those two and this declines them on purpose, which the test says out loud.

### And the empty guard stopped costing more than it bought

`if not line or not line.strip()` was two checks for one question: a whitespace-only line
tokenises to nothing and falls out of the filter at the end anyway. Narrowed to `not line`,
which still answers for a `None` the annotation forbids but a caller may pass — a gate that
raises there refuses the founder's tool call. That is where the complexity budget for the
`case` check came from; `segments` stays at 10 rather than the budget moving.

## v1.55.0

Everything Claude Code 2.1.241–2.1.247 changed for this plugin, in two passes: the first
read the changelog against our documentation, the second read it against our code. The
second one found defects.

Shipped as one version because it ships as one commit — a `## v1.54.0` heading with no tag
behind it would put half of this outside the release notes, which are what anybody reads
first.

### A line the shell will not run was being vouched for

`shellcmd.segments` dropped a dangling `&&`, `||` or `|` silently, so `make test &&`
parsed **identically to** `make test` — this project's own check, and therefore vouched.
`allow_tool` ends the permission pipeline, so that approval landed ahead of Claude Code
2.1.246's own rule: *"always require approval for malformed commands with a dangling `&&`
or `||`"*. We were overriding it.

It also broke `vouch`'s own stated rule — *"The line, whole. Anything this cannot account
for ends the vouch for the entire line."* A line bash refuses to parse is the plainest
case there is.

Measured before the fix: `bash -n` rejects `make test &&`, `make test ||`, `make test |`;
`vouch.for_bash` approved all three. The bar is now bash itself, asserted on 18 lines in
both directions — a trailing `;` and a trailing `&` are valid shell and still vouch, and
`echo 'a && b'` is still one command. `commands()` shares the parser, so refusal gates
inherit the same reading, where an unparseable line already means "fall back to the
substring match" — the conservative direction.

One divergence is left standing and written down rather than guessed at: `;;`, `;&` and
`;;&` are `case` terminators that `shlex` returns as one ordinary token, so `a ;; b` reads
here as `a` with two arguments while bash rejects the line. It predates this fix, bash
runs nothing either way, and it is not what 2.1.246 named. Card 0059, with the reason it
is not a one-liner: the obvious fix is one more branch in a function already at the
complexity budget.

### A write was eating the founder's symlink

`store.atomic_write` does `os.replace` onto the path, which replaces a **symlink** with a
regular file. `~/.claude/settings.json` is written by `policy.apply` from a hook on every
session, and a dotfile manager (nix/home-manager, stow, chezmoi) keeps exactly that path
as a link into its own repository. So the link did not survive the first session, and the
founder's next `switch` either conflicted or silently reverted everything this plugin had
written there.

Measured on a simulated dotfiles layout: `is_symlink` True before, False after, the
dotfiles copy still holding the old content. The write now follows the link to its target,
which also keeps the rename atomic — the temp file lands beside the real file rather than
beside the link, possibly on another filesystem. A dangling link is repaired rather than
crashed on; an ordinary path is untouched.

Claude Code fixed the same shape in its own sandbox cleanup in 2.1.247. The plugin does
not get to be the one that breaks it instead.

### The interruption budget is measured now, not assumed

`policy/managed-settings.example.json` §3 asserts that `permissions.ask` is the only
mechanism forcing a human prompt **in every mode** — the one line the whole nag budget
rests on, and an assumption the file's own header says must be verified against the
installed binary.

Worth re-checking because reaching auto mode got much easier: 2.1.246 added an auto mode
tab to `/permissions` for classifier rules, and 2.1.247 added a one-keystroke *"Yes, and
switch to auto mode"* to Bash permission prompts. The classifier has already refused one
of this plugin's own commands (#116).

Measured on 2.1.247, controlled both ways: with `Bash(echo:*)` in `permissions.ask` under
`--permission-mode auto`, the call was refused — *"permission to use Bash was not
granted"*; with the list empty and nothing else changed, the same call ran. **The claim
holds.** It now carries the version it was measured on and the pair of runs that measured
it, so the next upgrade has something to re-run rather than something to believe.

Also `feedbackDrafts: false` in the silence block — 2.1.247's `SendFeedback` tool lets
Claude draft a feedback report when something goes wrong in a session, and for a founder
running 3–8 sessions a gate refusing a turn is a normal event, not an incident to file.

### A line budget bounded nothing

A gate that refuses a turn hands the agent the end of whatever the runner printed. That end
was bounded at **25 lines and nothing else** — so one base64 blob, one wide assert diff, one
minified bundle on a single line put megabytes into the next turn. `docs/ECONOMICS.md` has
budgeted a gate failure at ≤ 500 tokens since it was written; the budget was being held by an
assumption about how long a line of test output is.

Claude Code 2.1.247 fixed the harness side — *"a hook or background agent that printed
megabytes of error output being able to overflow the conversation and wedge the session on
Prompt is too long"*. That removes the crash, not the cost: the tokens are still bought, on
every failing turn, out of the window the founder pays for. A gate bounds its own output.

`hookio.tail_of` now caps lines, each line, and the total, keeping the END in all three —
where a runner puts its summary — and marking a line it cut so the agent does not read the
fragment as the whole assertion. It lives in `hookio` beside the two other "what may reach
the model, and how much" budgets, because the evidence gate and the witness run both built
one and the two drifting apart is how one keeps an unbounded path after the other is fixed.

### The same overrun, written to disk permanently

`unverified.jsonl` is append-only and clone-wide, and every pull-request readiness check
parses all of it. The failure marker carried the gate's reason **verbatim** — so a run that
failed with one enormous line wrote that line there, forever. Capped at write, and repair
`0010-shrink-unverified-reasons` trims what earlier versions already left behind. The field
shrinks and the row stays: which branch finished unverified is the only thing any reader
looks at, and dropping the row would forgive a finish nobody proved.

### The founder now reads one line, and 22 columns of it were ours

2.1.247: *"Changed cross-session peer messages to collapse by default to a one-line
`Message from @<sender>: <first line>` preview; Ctrl+O expands the full body"*. The harness
names the sender itself in that line. `[claude-bestpractice]` was duplicating it in front of
the one line that actually gets read — on a fact whose whole value is being read *before* the
session acts on what it does not know. Now `[claude-bp]`, the spelling the founder already
types.

The marker itself stays, because the reason for it never went away: an unrecognised note
becomes the recipient's task statement (#106, #118, #166) — and a rename is exactly how that
would be re-entered, since an upgrade does not reach the sessions already running. A sibling
still on 1.53.x delivers with the old marker, so `prompt-capture` matches both. The writer
moved; the reader keeps every spelling it has ever emitted.

### Cache TTL stopped being a verdict

`docs/ECONOMICS.md` said usage credits "silently drop" the prompt cache to five minutes and
advised stopping background subagents. 2.1.243 added `promptCacheTtl` and
`subagentPromptCacheTtl` — the main conversation holds an hour while subagents stay at five
minutes, which is the right split rather than a compromise: a subagent is a short spawn that
never gets a second cache read, so an hour of write cost for it buys nothing.

That retires half the old advice. Suppressing optional injection still pays; "stop background
subagents" no longer follows *from the TTL*. The reason that survives is the one already in
the budget table — at 3–8 parallel sessions the per-spawn injection is the dominant recurring
cost, whatever the TTL is. `policy/managed-settings.example.json` carries both keys, plus
`modelPricing` and `modelPicker` from the same release.

### Two version floors, both of which fail quiet

Written down because neither announces itself:

- **2.1.243 for the live board.** The inbox socket has existed since 2.1.224, but 2.1.232's
  socket-directory hardening switched cross-session messaging off *inside user namespaces and
  rootless containers* until 2.1.243 fixed it. The plugin looks installed and says nothing.
- **2.1.246 for worktrees.** Before it, the background retention sweep could remove a worktree
  under `.claude/worktrees/` that the founder created, whenever a stale background-session
  record pointed at it. This plugin provisions trees in exactly that directory, because it is
  the one place entering never prompts.

`claude plugin validate --strict` re-run against 2.1.247, on both manifests. The README said
2.1.220, from before 2.1.246 fixed `/reload-plugins` reporting 0 skills for the
`skills/*/SKILL.md` layout this plugin uses.

### Checked and left alone

- `inbox._send` connects and writes one complete newline-terminated payload, so 2.1.243
  closing connections that send no complete line within 30 seconds needs nothing.
- The version-less-plugin cache bug in 2.1.247 cannot reach this plugin: a version is
  declared in both `plugin.json` and `marketplace.json`.
- `if: Bash(git commit:*)` was firing on unrelated Bash calls carrying `$()` before 2.1.243
  fixed it — spending a 300s timeout and an async rewake on nothing. Fixed upstream; the
  floor is the fix.

## v1.53.2

One `cd`, and the gate refused every tool for the rest of the session.

### What it looked like

After a single Bash call beginning `cd backend/src/fuddy/merge && …` — and the harness
shell keeps that `cd` — every PreToolUse-gated call was refused:

```
claude-bestpractice: gate failed (PermissionError: [Errno 13] Permission denied: '/home/.git').
Failing closed.
```

Bash, Write, EnterWorktree, subagents' Bash. Read tools still worked, so the session could
look but not act — and the Stop gate resolves the repository through the same call, so it
crashed identically and the turn could not be ended either. Unable to act and unable to
stop, with no way back: the `cd` that would restore the working directory is itself a Bash
call, which the gate refused. Only a restart got out (#187).

### Two answers from git, measured from different places

`resolve()` asks git three questions. `--show-toplevel` answers with an absolute path.
`--git-common-dir` answers **relative to the directory it ran in**. The code joined the
second to the first:

```python
common = Path(_run(["rev-parse", "--git-common-dir"], cwd))
if not common.is_absolute():
    common = (worktree_root / common).resolve()   # <- the wrong anchor
```

Those two agree only while the current directory *is* the top level, which is why this
stood for fifty releases. From four directories down, git answers `../../../../.git`, and
joining that to the repository root walks four levels ABOVE it. For a repository at
`/home/<user>/dev/fuddy` that is exactly `/home/.git` — the path in the report, and the
depth in the report.

Joined to the directory git was asked from, now.

### The quiet half is the worse half

`/home` is not writable, so the failure was loud and total. Where the wrong path happens to
be writable — a repository one level below a directory you own — nothing fails at all:

- **Tier B moves.** The board, the leases and the observed test runs are written to a
  directory no sibling session reads. Each session sees a store that looks exactly like an
  empty repository, and the coordination layer silently stops coordinating.
- **`is_worktree` flips.** It is defined as "the git dir differs from the common dir", so a
  common dir resolved elsewhere makes a main checkout report itself as a worktree — and
  gates key on that, including the database rule shipped in v1.53.0.

The bug is exclusive to the **main checkout below its root**: inside a worktree
`--git-common-dir` always answers absolutely, so the join never runs there. Checked against
git rather than reasoned about, which is also why the `--git-dir` join is corrected without
a test defending it — that one answers relatively only when the current directory is the
top level, where both anchors are the same directory. It is fixed anyway rather than left
for the next person to work out which of the two joins was the safe one.

### On the tests

Six mutations. Three survived the first run, and all three were worth the time:

- The end-to-end test asserted *"the gate did not crash"*, and could not fail: the crash
  needs the wrong path to be unwritable, which is true of `/home` and false of a temporary
  directory. Under a fixture the same bug is silent. It now asserts the invariant that
  breaks everywhere — a call made from a subdirectory registers in the store the siblings
  read.
- `here = cwd.resolve()` was inert; every use of it normalises anyway. Deleted rather than
  shipped as a line no mutation can defend.
- The `--git-dir` mutation is equivalent, for the reason above, and was retired from the
  sweep with that reason written down rather than left as noise.

Six remain, each breaking the join on purpose, each caught. One of them plants a plain
file exactly where the wrong join lands and asserts that neither gate crashes — the
founder's symptom reproduced rather than approximated, and it covers both halves of it:
PreToolUse refusing every action, and the Stop gate refusing every finish.

## v1.53.1

A demand nobody could satisfy, for a dependency nobody added.

### What it looked like

`evidence-gate` asked, on every Stop, for a comparison justifying
`react-native-view-shot`. The session had edited `mobile/package.json` for a different
reason — it added `babel-preset-expo` — and `react-native-view-shot` had been in the trunk
since long before the branch existed:

```
git diff origin/main...HEAD -- mobile/package.json | grep -i view-shot   # nothing
git show origin/main:mobile/package.json | grep -i view-shot            # there
```

Recording the comparison the session actually owed did not clear it. The demand was about
somebody else's dependency, so nothing the session could do would answer it (#185).

### One empty string meaning two different things

`new_dependencies` reads the manifest at the baseline, reads it in the working tree, and
reports the difference. The baseline side goes through `_show`, which returns an empty
string when `git show <ref>:<path>` fails — and it fails for two unrelated reasons:

- the manifest did not exist at that ref, so every dependency in it really is new;
- the ref could not be read at all, in which case nothing whatsoever is known.

The second was being read as the first. An unreadable baseline therefore turned every
dependency of a touched manifest into a newly added one — the entire dependency tree of the
project, demanded one comparison at a time, on every turn.

**The baseline is exactly the ref that goes missing.** It is a `git stash create` commit:
no ref points at it, any `git gc` may prune it, and a restored session record carries it
across restarts — so it routinely outlives both its session and the object itself. A
restored record can also hand over a baseline taken on a *different branch*, where the
manifest legitimately looked different.

### Two refs, and a name has to be absent from both

The before-state is now read from the baseline **and** from the branch point — the
merge-base with the trunk — and a dependency counts as new only when neither carries it.
A ref that cannot be read contributes nothing instead of zeroing the answer, and the other
one carries the result.

They answer different halves, which is why both stay:

- **The branch point** answers the question the gate is actually asking. "New" means added
  by this branch, so anything the trunk already had is not new, whoever added it and
  whenever.
- **The baseline** stops the demand reaching back into the branch's own history. A
  long-lived branch can already carry a dependency an earlier turn added, and asking this
  session about it is the same complaint in a different costume.

**Never HEAD.** A dependency this session added and then committed is in HEAD, and reading
the before-state there would make committing the way out — the gate going quiet at exactly
the moment the decision became permanent. That one is asserted by a test, because it is the
mistake the fix invites.

A manifest with no before-state at any readable ref is still new in full. Suppressing
everything on an unreadable baseline would be this gate switched off by accident, which is
the same defect pointing the other way.

### On the tests

Seven mutations, each breaking one of the new behaviours on purpose. Six were caught on the
first run; the seventh survived — dropping the baseline from the pair changed nothing any
test could see. It was a real gap rather than a nuisance: the behaviour it covers is that a
dependency already on the branch when the session started is not this session's to justify.
The test that now proves it is the one that catches it.

## v1.53.0

One shared database, two gates reading it backwards.

### The main checkout could not be updated by anybody

`isolate_databases` refuses a write when a live session already holds this tree's
database, and the whole content of that refusal is *"give this tree its own: set
DATABASE_URL in .env to a database name nobody else holds."*

The main checkout is the one tree that cannot take that advice. It holds the project's
database by definition, and it is the file every worktree is seeded FROM — re-pointing it
hands every later tree a name that is not the project's.

So it was a deadlock rather than a rule. From inside the main checkout the gate refused
every write, `rm` and `git pull --ff-only` included. From a worktree, `git -C <main> …` is
refused by Claude Code's own worktree isolation. Nothing could update it, it sat 52 commits
behind, `make test` failed there for every session that walked in, and the Stop gate kept
demanding a passing suite and re-running it in exactly that tree (#181).

The tree that can move is the one that gets told to. The refusal now fires in worktrees
only, and it names `claude-bp database` as the second half of moving.

Two sessions standing in ONE tree stopped being a collision at the same time. They read one
`.env`, so they matched every time, and "change this file" changes it for both of them.

### A red suite that reached ten sessions and was not red

The banner is deliberately loud — *"RED SUITE on main — failing for 1d. `make test` does
not pass. Fix it before new work"* — and it is carried into every session in the
repository, with a matching message delivered to the ones already running.

`main` was green. The run behind it happened in a worktree made with plain `git worktree
add`, which never reaches the hook that derives a database name and so was born reading the
main checkout's `.env`. Three failures, then one on a rerun, all in the file that talks to
the database. Same commit, run again with a database nobody else held: 3293 passed, 4
skipped, 23 s (#182).

The verdict on that turn is unchanged — the run failed, and the session that made it is
still refused. What waits is the claim about everybody else's branch:

- The record now carries the tree it was seen in and the neighbour it shared a database
  with, and the board says *"SUITE RED in hand-made — `make test` failed there 1d ago, but
  that tree shares its database with fuddy (database `fuddy`), so the failure may be the
  neighbours rather than the code. A run where the database is nobody else's decides it."*
- The broadcast to sibling sessions is held until a run nobody could perturb confirms it.
- The merge gate still refuses. A merge waved through on "it might have been the
  neighbours" is an assertion accepted in place of a run, which is decision 0002 inverted.
  It names the sharing instead, so the reader knows where to re-run it.

**Once confirmed, always confirmed — on this branch.** A record already written from an
isolated run is never softened by a later shared one; otherwise running a red suite next to
a neighbour would be a way to quiet it. Scoped to the branch because a confirmation is about
the code that was run: there is one record per repository and its `branch` is overwritten,
so without that test a failure confirmed on one branch would harden the first shared run on
the next one into a repository-wide stop — this same defect, re-entered through the side
door. A record from a version before the field reads as confirmed and behaves exactly as it
did.

### And the tree says so before the suite does

A worktree pointing at a database another tree of this clone also names now gets one line
on its own board, beside the one a tree born without its database already gets. That is the
whole of #182 upstream of the verdict: nothing failed loudly there, so the flakiness read
as a broken branch.

Asked of the TREES rather than of the session registry, because that is where the answer is
written down. Every live session in the reported case was properly isolated; the sharing was
with the main checkout, which is not a session.

### On the tests

Eleven mutations, each breaking one of the new behaviours on purpose, each caught. Two of
them are the halves that matter most in opposite directions: withholding the broadcast from
every red suite, and refusing the main checkout again.

## v1.52.0

The plugin's own fact was becoming the recipient's task.

### One character apart

A fact delivered into a running session arrives as a user turn, and the prompt reader
reads user turns. This one:

```
[claude-bestpractice] another session is blocked on store.py, which you hold.
Are you still in it, or can they take it?
```

is long and names a path, so it cleared every test for a statement of work. The note became
the recipient's **task**: quoted back by every scope-drift refusal, used to name their
branch, and adding ITS paths to their allowed scope.

`prompt-capture` has always excluded this plugin's own voice — and knew only one spelling of
it. Refusals begin `claude-bestpractice:`; the inbox prefixes `[claude-bestpractice]`. Two
markers for one voice, drifted apart by one character, and nothing compared them. The
prefix is imported now rather than spelled a second time.

The same defect as #106, #118 and #166, arriving through the one door this plugin built
itself. Verified by executing the classifier on the real notes: all three shapes it
delivers were statements of work before this, and none is now.

Claude Code's own `SendMessage` was never affected: it wraps an incoming message in
`<cross-session-message>`, and the shape rule written for #118 already recognises a whole
message that is one element. Read out of the CLI binary, not assumed.

### And a number against the channel

Every other mechanism here is justified by a measured failure — twenty minutes waiting on a
lease, a seventy-second suite becoming twenty minutes, thirteen worktrees on one database.
This channel has never had a number against it, and "is it worth an undocumented socket
frame" is not a question to answer by taste.

`claude-bp status` now says what it actually carried: facts delivered against facts queued,
questions answered against questions asked. Counted from what the notes already record, so
nothing new is written to make it possible, and the line is absent when the channel has
carried nothing — which is the honest state of a repository running one session.

## v1.51.0

An update that lands mid-session reaches the session it lands on.

### The one moment the notice could not appear

The board already says it: *"this session is running claude-bestpractice X, but Y is
installed on disk. Restart Claude Code to pick it up; nothing here is enforcing the newer
version's rules until you do."* It is rendered at session start — and a session start is
the one moment it cannot be true, because the newer version is not there yet.

The founder updates while sessions are running. That is the normal shape of this
repository's work, and every release note in this file was read by somebody who then typed
`claude plugin update` into a machine with three sessions open on it. Those sessions keep
the hooks they loaded, and nothing says so.

What it cost, in full: v1.45.0 fixed both halves of the switch reader. In a session that
started before it, the CLI half was new — `claude-bp set` printed the readable line — while
the capture half was still the old one, which ate that line as a task statement. The
founder wrote the line, watched it disappear into `task_statement`, and reasonably reported
that the fix had not worked. It had; the session was two releases behind and had no way to
know (#166).

### Delivered as a fact, because there is a channel for that now

Checked once per founder message and queued for the session's own inbox — deduplicated on
the claim, so a founder who writes ten messages before restarting is told once, and
delivered on the next tool call (decision 0009). No new hook entry and no new store.

Once per message rather than per tool call: this changes when somebody runs an installer,
not while a turn is in flight.

### On the tests

A guard in front of the post was deleted when no mutation could kill it — `inbox.post`
refuses an empty claim already, so the `if` only looked like care. And one mutation that
appeared to survive turned out to be the mutation's fault rather than the code's: it varied
the note by a value that was identical on every call, so the deduplication it was meant to
defeat still applied.

## v1.50.0

The server was fine. The client was never installed.

`claude-bp database` on a machine with no `psql` said:

```
could not: could not reach the server that holds fuddy_agent_work_70e44134 (is `psql` installed?)
```

The server was reachable the whole time — the project talks to it over TCP with `psycopg`
from its own virtualenv, which is the normal state of a developer machine that has never
run `apt install postgresql-client`. One sentence was carrying two opposite diagnoses, and
the parenthesis was the only hint at the right one (#175).

Asked separately now, because the two produce opposite advice:

```
there is no `psql` on this machine, so nothing here can create fuddy_agent_work_70e44134.
Either install one (`postgresql-client`), or let the project do it, which is what
`worktree_setup` is for — a repository whose DATABASE_URL works at all already has a
driver behind it
```

**Running `CREATE DATABASE` through the project's own interpreter was considered and not
taken.** `worktree_setup` already executes a command the founder configured; a plugin
choosing on its own to execute a snippet inside somebody else's virtualenv is a different
act, and it would have to guess the driver (`psycopg`, `psycopg2`, `asyncpg`) to do it. A
Postgres wire client in the plugin was also rejected: it is the only stdlib-only route,
and it is a protocol implementation plus SCRAM authentication for one DDL statement.

So the reach of `claude-bp database` is machines with a client, `worktree_setup` covers
the rest, and the README says which is which rather than leaving the next person to file
this twice.

## v1.49.0

The shell is never left where nothing can be run again.

### Not our gate, and still our problem

A session isolated in a worktree ran something that left the shell's working directory in
the main checkout. Every Bash call after that was refused — `pwd`, `cd <worktree>`,
`cd <worktree> && pwd`, and `env -C <worktree> pwd`. The shell was unusable for the rest
of the session, and the refusal's own instruction ("re-run the command from the worktree")
named the one command that was also refused (#174).

**The refusal is Claude Code's, not this plugin's.** Read out of the CLI binary rather
than inferred:

```js
function zFf(e, t) { let r = RLi(e, t); if (r.escaped) { … return
  `${noun} is isolated in the worktree ${t}, but this command's working directory
   resolved to the shared checkout (${e}). Refusing to run it there …` } return null }
```

`e` is the directory the command would run IN, so the guard is answered by where the shell
already stands — which is why `env -C` pointing at the worktree is refused too, and that
is the detail that proves it. `RLi` treats a directory as escaped only when it is inside
the protected checkout, so `cd /tmp` is not affected. The `worktree.bgIsolation` escape
hatch in `.claude/settings.json` covers background subagents only; for an isolated session
there is no setting.

Nothing here can undo that. What this plugin can do is refuse the step INTO it:

- a Bash command that would leave the shell in the shared checkout is refused **before it
  runs**, and the refusal names the form that works — `(cd <there> && …)` reads there and
  leaves this shell where it is;
- what is judged is where the shell ENDS UP, so `cd <main> && cd <worktree> && …` is fine
  and a subshell never counts;
- `cd` with nothing named — bare, or `cd -` — is a move this gate cannot judge, so it
  judges nothing rather than guessing.

One turn's friction against a shell that cannot be recovered without restarting the
session, and the step it refuses was already against this plugin's own worktree rule.

### On the tests

Two guards written here were deleted when no mutation could kill them: the subshell check
(the `(` token already fails the `cd` test that follows) and a `cd -` check (the flag
filter already removes it). And a test asserting "allow" turned out to be unable to see a
crash at all — `_verdict` reads an exit-2 block as "allow" — so it asserts the return code
now as well.

## v1.48.0

Two stores filled with repeats, and the next action nobody could take.

### Sixty drafts, four sentences

`claude-bp status` ends with a NEXT ACTION, and for weeks it read *"Review drafted
decisions"*. The inbox behind it held **60 rows carrying 3 distinct sentences** — 89KB of
`decision-inbox.jsonl` — because the extractor re-reads the same recent turns every time
it runs and `record` appended unconditionally. Nobody reviews a list that is fifteen
copies deep, so the one thing the plugin asked the founder to do was the one thing that
could not be done.

The board already solved this for re-derived review findings: **the repeat count replaces
the repeats**, and it is the more useful signal anyway — a correction the founder has made
four times is one they mean. The inbox now does the same, on write and on read, and the
listing shows `×4`.

### Ninety-four crashes from something that is not a gate

`hookio.guard` is reached by *importing* the library, so anything that imports it and
raises landed in the crash reporter — a test suite, a REPL, any `python3 -m …`. The store
held 94 rows of this plugin's own test fixture:

```
__main__.py crashed: RuntimeError: kaboom  ×50
python3 -m unittest crashed: RuntimeError: kaboom  ×44
```

behind a command whose whole job is to file them at GitHub. A crash is captured now only
when the program that crashed is one of this plugin's own executables — asked of the path
(`bin/` beside our `lib/`), which stays true wherever the plugin is installed.

The test fixture that covered this set `sys.argv[0]` to a bare name, so it was passing a
test the real gates would have failed. It passes the real path now, which is what the
harness passes.

### Repairs

- `0008-collapse-the-decision-inbox` rewrites the log to one row per draft, keeping every
  resolution — those are recorded by quote in the same file, and dropping them would bring
  back every draft the founder had discarded.
- `0009-drop-defects-that-are-not-ours` removes captured crashes whose gate is not a file
  this plugin ships.

`store.rewrite_jsonl` is new and is for repairs only: appending never needs a lock,
replacing does, and the docstring says why that trade is acceptable here and nowhere else.

## v1.47.0

A lease claims a file, and two worktrees hold two files.

### A guard on a risk the other rule had already removed

The refusal said it plainly: *two sessions editing one file is not a merge conflict — it
is a silent overwrite where neither side knows it happened*. That is true when the two
sessions share **one working tree**. Under `require_worktree`, which this plugin enforces
by default, they do not: two sessions editing the same path are editing two different
files on two branches. Nothing is overwritten. What comes of it is a merge, and git
resolves merges.

So a second mechanism was standing guard over a risk the first one had already removed,
which is the thing decision 0005 exists to prevent. It cost a live session twenty minutes
of waiting on `schemas.py` — different, physically non-overlapping parts of it — while
the holder had committed and moved on (#163).

- **In one tree, the refusal stays.** There the second write really does land on the first
  one's file, and that is what leases were built for.
- **Across trees, both sides are told instead.** Knowing before the merge rather than
  after it is worth something; a refusal is not what it is worth. It is a fact, so it goes
  by the inbox, deduplicated on the claim like every other one.
- **A commit ends this session's claims.** A committed file is not being edited, and
  holding it is a false statement about the world that costs a sibling the rest of the
  TTL. Anything the session is still working on it re-claims on its next write, which is
  free and idempotent.

### Per-region locking, rejected on purpose

It is a new mechanism that would have to understand the structure of every language,
it would be wrong constantly, and the case that prompted this — two sessions in different
parts of one file — is answered by the absence of a lock where git already copes, not by a
more precise one.

### On disk

Lease keys now carry the worktree as well as the path. A row written by an older version
says "somebody, somewhere, holds this filename", which this code cannot answer any more;
those rows are dropped when the table is read. They expire inside the 30-minute TTL in any
case, so nothing outlives the upgrade and no repair step is needed.

## v1.46.0

A worktree is never left pointing at a database nothing created.

### Half an isolation

v1.41.0 made per-worktree databases real: the derived name reaches the tree as
`DATABASE_URL`, seeded from the main checkout's. It fixed a measured problem — thirteen
worktrees on one Postgres, a seventy-second suite crawling on invisible locks, four of
eleven failures in a run that were pure cross-session interference.

What it left to every project was creating the database the URL names. So a tree is born
pointing at something that does not exist, and every command in it fails with
`database "…" does not exist` — which reads as a broken project rather than a setup step
nobody ran, with the founder left to work out that `worktree_setup` is the cure (#167).

Four steps were being written per project, and only the last of them is the project's:

1. read `DATABASE_URL`, 2. derive a per-tree name, 3. create it, 4. run the schema into it.

The plugin already performs 1 and 2 — that is how it rewrites the DSN — so the part it
declined to do was the one line between two things it was already doing.

### `claude-bp database`

Creates this tree's database if the server has not got it. Idempotent: run it on a tree
that already has one and it says so and exits 0. It is a **command**, not something the
worktree hook does on its own — creating a database is the only thing in this path that
touches a server rather than a file, and a plugin that does that because it inferred it
should is one that will one day infer it about production. Put it in `worktree_setup` and
every later tree is born with a database; that line is the founder's, which is the whole
difference.

Only `postgres://` and `postgresql://`. Every other scheme defers to `worktree_setup`
exactly as before — acting on a scheme the DSN itself declares is not a hardcode, and
guessing at the rest would be.

### The board says it before the tree wastes a turn

A tree whose database the server has not got now says so on its first board, and names
the command. Asked **once**, when the tree is made and after `worktree_setup` has had its
turn — a probe on every session start is a database connection this plugin has no business
opening on a schedule. The answer is written down; creating the database clears it.

Asked of the SERVER (`pg_database`), not of the database itself: connecting to a database
that is not there fails, and so does a server that is down, an address that is wrong and a
password that has changed. Where nothing can be learned — no `psql`, an unknown scheme, an
unreachable host — nothing is claimed, so no repository without Postgres ever sees this
line.

### Also fixed

`?sslmode=require` was being dropped when the DSN was rewritten, which is how every
managed Postgres is reached — the tree was born unable to connect at all, a worse failure
than the one isolation prevents.

## v1.45.0

The founder's word is readable for every switch it opens, and our own refusal is not it.

### A door whose key it could not read

`claude-bp set worktree_setup …` refused, and named the line to ask for:

> the founder has not asked for worktree_setup ['bash', 'infra/scripts/worktree_db_init.sh'].
>   Ask them, and one line back is enough: `worktree_setup ['bash', 'infra/scripts/worktree_db_init.sh']`.

The founder wrote that line. Verbatim. It refused again. They restarted the window in case
a hook was stale, wrote it a second time, and it refused a third time with the same words —
then hand-edited `config.json`, which is the one file the session is forbidden to write and
the whole reason this door exists (#166).

Two halves of one reader had never met. Values were spelled with `str()`, so a list came
out as a Python repr; the reader understood `on`, `off`, `true`, `false` and numbers, and
nothing else. **Six settable keys** — `worktree_setup`, `witness_exclude`, `exempt_paths`,
`autonomy`, `report_defects`, `stage_override` — could therefore never be switched by the
founder at all, and every refusal on them printed a line nothing could hear.

Both halves now agree. A list is spelled as words (`worktree_setup bash infra/db.sh`), the
`claude-bp set` line it prints is shell-quoted, and the reader takes a whole line for keys
whose value is neither a word nor a number. The repr spelling is read too — it is in the
founder's scrollback, and answering a line they have already written twice by asking for a
third variant of it is not a fix. The test takes both the line and the CLI argument out of
the refusal itself, so the two halves cannot drift apart again.

### The message saying the word is missing was the word

Found while testing the above, present since the reader existed. Every sentence in a
refusal carries the literal it is asking for, so read naively:

    the founder has not asked for scope_drift_block off   →  grants scope_drift_block off

The most quotable thing on their screen — the thing this mechanism explicitly asks them to
copy from — was the one text that must not count as them saying it. A gate that prints its
own key is not switched by the founder (decision 0006). This plugin's own sentences are now
struck out of a message before either reader looks at it, line by line, so a paste of the
refusal plus a line of their own still has their line read.

### And it was being eaten by the board

`worktree_setup ['bash', 'infra/scripts/worktree_db_init.sh']` is long, and it names a
path, which is what settles a statement of work first. So it also became the session's
task: the title of a board card, the branch name, and the sentence every scope-drift
refusal quoted back. A key and a value is not a statement of work in any project. Both
readers still see the line; only one keeps it.

**Repair.** `0007-forget-a-switch-taken-as-a-task` clears a task statement that is only a
switch line from sessions that already carry one — a statement is otherwise replaced only
when the founder says something new.

## v1.44.0

The board follows the founder while nobody has claimed the card.

### A remark became a task, and then sat there

v1.41.0 put the founder's instruction on the board the moment it arrives. Their first
message is often a remark rather than the work — «потом как все задачи на доске доделаю»
clears the statement bar, so it became the session's task AND a card titled with it, which
is exactly the drift the ledger exists not to have.

Seen in the wild in the checkpoint block, which quotes the statement back:
*"This session was asked: потом как все задачи на доске доделаю"* — while the session was
actually deep in a migration wave.

The statement itself already follows the founder: every later statement of work replaces
it. The card had no reason not to, and now does.

**Only while unclaimed.** Once a session claims a card it has written a plan — a
`done_when` and the paths — and overwriting its title with whatever was said next is
clobbering work with conversation. Two independent guards keep that so, and the test for
it is killed only by a mutation that removes both.

`plan.amend` can retitle now, which is the mechanism `claude-bp-plan update` already
needed and did not have.

## v1.43.0

Never block a compaction the session did not choose.

### The gate could wedge a session at its worst moment

`PreCompact` is the one event that can block, and this plugin blocks it once per session
to force what only the window knows onto disk. That is right when the founder types
`/compact`: they are present, the material is still there, and the cost is one round trip.

It is wrong when `trigger` is **auto**. That means the harness is compacting because the
window is full — the session is already at the wall. Blocking there costs it a turn it has
no room for: it cannot compact, because this refused, and it cannot proceed, because the
context is spent. A gate that wedges a session at the moment it is most stuck is worse
than the notes it was protecting.

The trigger was already being recorded in every checkpoint file and was never read for the
decision.

Automatic compactions now pass through untouched. **The snapshot is still written** — not
blocking is not the same as doing nothing, and the flush is the half that survives, which
is exactly the half that matters when the window is about to close.

Written as "block unless auto" rather than "block only when manual": if the field is ever
absent the behaviour is today's, and the change costs nothing where it is not needed. Both
directions are tests.

## v1.42.0

A question from another session is an obligation, not a notice.

### Telling the holder left them free to say nothing

The lease refusal already messaged the session holding the file. It was a **fact**, and a
fact can be ignored: the blocked session waited out the full thirty-minute TTL while the
holder had committed twenty minutes earlier and moved on. Reported from a live repository
with four parallel worktrees.

A fact tells; a question expects an answer, and the difference has to be structural or it
is a fact with a question mark.

Contention now puts a **question** — *"another session is blocked on schemas.py, which you
hold. Are you still in it, or can they take it?"* — and the holder's Stop gate refuses to
end a turn while it is unanswered. The same shape as an open pull request and an unlisted
change, because it is the same problem: something somebody is waiting on that the session
can otherwise walk straight past.

`claude-bp answer <id> "<your answer>"` closes it and sends the answer back to whoever
asked. A command rather than a hook, because only the session holding the file knows
whether it is done with it: the gate makes the answer unavoidable, it cannot make it true.

### What still does not hold a turn

Most of what this channel carries — a red suite, a stale baseline, an unblocked card —
stays a fact and stops nobody. A channel that halted a turn for every one of them is a
channel the founder switches off, and then none of it arrives.

Two backstops keep an unanswered question from wedging anybody, both deliberate: the
escalation ceiling every gate here shares releases the turn after four refusals, and the
note expires after a day. Neither is a way to win by waiting — four blocked turns is
expensive enough to answer instead.

## v1.41.0

The board learns what a session is doing when the founder says it, not when a gate refuses.

### A card filed at the first write is a description, not a claim

The demand fired on the first WRITE. So between "the founder gave a task" and "the session
touched a file" the board said nothing — and every sibling deciding what was safe to touch
read an empty board while somebody was already working. On a session that reads and plans
for twenty minutes first, that is twenty minutes of silence.

Worse in practice: the card got filed **because a gate refused**, which makes it a
description of work already done rather than a claim on work about to happen. Every card
in this repository's own ledger was filed that way.

The founder's instruction now reaches the board the moment `prompt-capture` recognises it
as a statement of work — the same moment the session's task statement is set.

### Filed into NEXT, deliberately not claimed

Claiming requires `done_when` and the paths, and neither is knowable before the session has
looked at anything — which is why `claim` refuses an unplanned task (v1.27.0). A card
guessed at that moment is worse than a late one.

So the board learns **who and what** immediately, and the plan is filled in with
`claude-bp-plan update` once it is real. One card per session: a founder who sends three
messages about one task gets one card, because the ledger is only worth reading while it
does not drift.

The card carries `source: the founder's message`, so `list` never presents their words as a
plan somebody wrote.

### Two lines removed for being unkillable

A paste guard at the new call site: `is_statement_of_work` already refuses every paste and
every harness block, so the statement can never *be* one and a second check was a line no
mutation could kill. The property is still tested — a mutation one layer up kills that test,
which is where it belongs.

## v1.40.0

Worktrees isolate files and nothing else. Now they isolate the database too.

### The promise this hook made and never kept (#164)

`worktree-create` has advertised, since v1.14.0, as one of three things nothing else can
do:

> **PER-WORKTREE DATABASE AND PORT.** Worktrees isolate files but share the database
> daemon, ports and caches. Two sessions running the same dev server on the same port is a
> confusing failure that looks like a code bug.

It computed both. `derive_port`, `derive_db_name`, written into the worktree record — and
**read by nothing**. Zero consumers in the whole plugin. The isolation existed as a number
in a file.

Measured on a live repository: four worktrees, one Postgres, one session holding
`idle in transaction` for nearly a day. A suite that runs in seventy seconds took twenty
minutes, waiting on locks nobody could see, and the founder's own long-running scores were
doing the same to everyone else.

### What it does now

**At birth.** The derived database reaches the tree as `DATABASE_URL` in its `.env`. The
file is seeded from the main checkout's, because a fresh `git worktree add` checks out no
gitignored file — so a tree would otherwise be born with a database name and nothing else:
no host, no keys, and the isolation would be the thing that broke the session. Only the
database NAME is replaced; host, port and credentials are kept, because inventing a
connection string means guessing credentials this plugin has never seen.

**At the first write.** A session whose tree points at a database a live sibling already
holds is refused, and told which session holds it.

**Creating the database is the project's.** `worktree_setup` in `config.json` is the
command that brings it into existence, run at worktree birth. It cannot be guessed —
`createdb` is Postgres, and hardcoding it breaks the first repository that is not. It lives
in the one file `pre-tool` refuses to the session, so it is the founder's line rather than
one an agent rewrites when it is in the way.

Off with `{"isolate_databases": false}`. Silent in a repository that names no database:
the comparison requires a non-empty match, so two trees with nothing configured are not
each other's collision — a gate that fires where there is nothing to collide over is one
that gets switched off for every project.

### What can still defeat it

An application that hardcodes its DSN instead of reading the environment. Nothing written
to `.env` reaches it, and this plugin cannot tell from outside. Said here rather than
discovered later.

## v1.39.0

The check that counts is the one after the last change to the tree.

### A merge resolution shipped a broken trunk

`main` carried two definitions of `RanOutOfTime` and two of `timeout_for` for eighteen
minutes. Python takes the last, which was the v1.37.0 version — reading a config key
v1.38.0 had removed and a `TIMEOUT` constant that no longer existed. `witness.timeout_for()`
raised `NameError`, in the path the Stop gate uses to run a suite.

The cause was not the resolution being careless. It was running `make check` **before** the
merge and not again after it. Resolving to "our" side is correct only when our side is a
superset — and it is not, whenever the branch *replaced* something the trunk also changed,
because the merge then keeps both copies and the file still parses.

Contained by the release workflow, which failed on the slop gate (`duplicate_blocks 2 > 0`)
and cut no tag, so the marketplace never served it. CI was the only place the check still
ran: `--no-verify` had been bypassing the pre-push hook while this repository's git config
was damaged.

`RELEASING.md` now carries the step, with a test that refuses a checklist which has lost
it — the same shape as the `--scope project` step, and for the same reason: a step that is
not written down is not done.

## v1.38.0

The timeout setting shipped one release ago is gone, because it could not do what it said.

### A knob that could not grant the time it offered

v1.37.0 made the witness ceiling configurable and told the founder to raise it to 1800
seconds. That advice was wrong, and the reason is one line of this plugin's own manifest:

```
Stop   timeout=900   evidence-gate
```

The fixed 300 seconds sat **inside** a 900-second budget the harness gives the hook.
Raising it past 900 would only have moved the death of the run from our timeout to the
harness's — where the process is killed outright and the founder is told nothing at all.
A setting that cannot deliver what it promises is worse than no setting.

Same shape as `max_tool_calls`, and taken out the same way: the ceiling is **derived** from
the Stop hook's declared budget, less what the gate needs afterwards to parse and judge.
A repository upgrading with the key on disk has it removed, with a line saying so.

### A suite too long for the hook now falls back instead of refusing

This is the correction that matters. A suite of 1,422 seconds cannot be witnessed inside a
hook that lives for 900 — not by any setting, in any repository. v1.37.0 turned that into
a hard refusal, which left the repository as blocked as the bug it was fixing.

It now falls through to the artifact the project's own run wrote, which the gate has always
been able to read, and says why:

> This gate's own run was stopped at 765s — longer than the Stop hook lives, so it cannot
> be witnessed here whatever the settings say. Falling back to the artifact your run wrote.

Weaker evidence, and the verdict is marked unverified so it stays weaker. It is also the
only thing that can be true.

### `witness_exclude` defeated itself, and the tests did not notice

The guard against a NARROWED run compares tests executed against tests the tree declares —
so excluding a suite made every finish come back *"something narrowed the run — not a
witnessed pass"*. The feature worked only in the weakest sense, and the v1.37.0 test missed
it by asserting the verdict was `ok` without asserting it was witnessed.

The count now subtracts what the founder excluded. That is safe for exactly the reason the
list is safe at all: `config.json` is refused to the session by `pre-tool`, so the
narrowing is the founder's. An `--ignore` in `pytest.ini` still counts for nothing.

## v1.37.0

A repository whose suite is slower than five minutes could not finish a single turn.

### The gate drove a run it would not wait for (#158)

`witness.TIMEOUT` was 300 seconds and not configurable. A suite taking **1,422 seconds** —
2,872 tests, some against a live Postgres holding a snapshot of production, one set of
snapshot tests fifteen minutes on its own — was killed every time, wrote no report, and
the gate then said:

> No machine-readable test artifact found. Run the suite so it writes one.

Both halves were wrong, and neither was survivable alone. The limit could not be raised.
And the advice sent the founder to run the tests by hand — where this gate deliberately
does not look — so every turn ended in `[N/4] not done yet` with nothing that could
change it. The repository was blocked permanently.

A killed run and an absent one were the same emptiness from outside, because the timeout
was caught alongside `OSError` and both became `None`. They are distinct now:

> The test run this gate drove was stopped at 300s before it finished, so there is no
> result to read. This is a time limit, not a missing artifact: running the suite again
> will not change it.
>   Raise it: `claude-bp set witness_timeout_seconds 1200`

### The repository can now say which tests the gate should skip

`witness_exclude` is a list of paths the driven run passes as `--ignore`.

This does not reopen the hole `-o addopts=` closed. That neutralisation exists because one
line of `addopts` in a runner config — a file the gated party writes freely — narrowed the
run to whatever still passed. `config.json` is different: `pre-tool` refuses it to the
session, so the list is the founder's. The difference is who holds the pen, and it is a
test: an `--ignore` declared in `pytest.ini` is still ignored.

## v1.36.0

The board demand stops asking about work that is already on the trunk.

### It measured from where the session started, not from what the siblings can see (#149)

> Nothing on the board says this session is working: 46 file(s) changed and no task in the
> ledger is claimed by it.

Said to a session whose task was closed, whose pull request was merged, whose backend was
deployed and whose OTA had shipped — over a tree identical to the trunk, with nothing
uncommitted.

The count came from `baseline_commit`, which is where the session **started**. By the time
the work is merged that number only grows, and the demand it drives has nothing left to
protect: every file it names is already in the trunk, visible to every sibling. Claiming
something to satisfy it is worse than not — it puts work on the board that is not
happening, and the board is only worth reading because it does not lie.

The demand now asks the question it actually means: is there anything here a sibling
cannot see? That is commits this branch adds over the base, or edits not yet committed.
Neither means nothing to warn about; either still refuses, unchanged.

It fails **loud**. In a repository where the trunk cannot be determined at all — no
`origin/HEAD`, no branch by a trunk name — the demand stands, because a gate that stands
down whenever it is unsure stands down in every unusual repository. That branch is a test.

This one had reported itself three times in the session that fixed it, on a clean tree
with an empty board.

## v1.35.0

`isolation: "worktree"` could not start an agent, because the hook named a tree it never
made.

### The hook echoed a path it had not created (#148)

> WorktreeCreate hook returned a path that is not a directory:
> `…/.claude/worktrees/work`. The hook must create the directory before echoing its path.

Two faults, both in one line each.

The hook made the path's **parent** and printed the path itself, on the belief that the
harness would create the tree. It does not — it checks. So every isolated agent failed
immediately, and the workaround was to launch without isolation, which is the unsafe path
this project's own rules forbid.

And the name was the literal `work`: `or "work"` sat where a unique slug belongs, so two
agents launched in one message asked for the **same** directory. That is exactly the
failure `session_slug` was written to fix — *"two sessions with no recorded prompt both
slugged to `work`"* — arriving through the other door, eleven releases later.

The tree is created now, as a real worktree rather than a bare directory, through the same
`git worktree add` the provisioning path uses. An unnamed branch gets the per-session slug;
a named one is still honoured.

The doctor asserted that a path was **printed**, which is why this never showed there. It
asserts the path **exists** now.

## v1.34.0

A pull request that could not be merged, over a suite that passed, with no command that
changed either.

### A green run reported by the hook never cleared the red record (#152)

`clear_red` was reached from the two paths where this plugin RUNS the suite and reads its
output, and never from the pre-push hook that reports a run the project made itself. So a
branch that went red for two minutes stayed red to the merge gate **forever**, whatever
passed afterwards.

As met: `make test` green, 2436 passed, exit 0 — and the gate refusing the merge with
*"the test suite is red"* over a record ten days old, from a different branch.

`record_green` clears it now, under the same rule the other two paths already enforce: the
**same command** passing. A narrower suite passing still says nothing about the wider one
that failed.

### The commands said nothing, so a working one looked broken

> Whether `record-green` is broken or whether I am calling it wrong. That ambiguity is
> itself the report.

It was working. It writes to Tier B, keyed by branch, while the file being watched was the
Tier A fallback — and it printed nothing either way, so there was no way to tell. Same for
`green-covers-tree`, which answered only through an exit code that reads as success in
both directions.

Both print now. `record-green` says what it recorded and where, and — this is the part
that would have ended the sitting — says when a failure it could **not** clear remains,
naming the command that would clear it.

### The refusal names the run it judged

*"The test suite is red"* over a suite that passes is unanswerable from outside: a real
failure and a record left behind by a two-minute one read identically, and the only ways
forward are to guess at the invocation or to ignore the gate. Both are things a merge gate
must not push somebody toward.

It now reads: *the test suite is red — recorded for `make test`, 10d ago; that same
command passing clears it.* The age is `first_seen`, so it says how long the branch has
been broken rather than when it was last noticed.

The first version of that line defaulted a missing stamp to zero and announced
**"20685d ago"** — 1970 wearing the clothes of a measurement. Caught by the test that
asserted the age, and an absent stamp now reads as absent.

## v1.33.0

The worktree that kept asking for permission, and a repository that could declare itself
clean.

### The migration only ever saw its own worktrees

Reported three times: a session announces it is returning to its worktree, `EnterWorktree`
asks the founder to authorise it, and the tree in question has been sitting beside the
repository for months.

The repair that moves old trees into `.claude/worktrees/` — where entering never asks —
walked this plugin's own records and nothing else:

```python
if not body.get("provisioned_by_plugin") or not current.is_dir():
    continue
```

A tree the founder made by hand, or one the CLI's `--worktree` flag made, has no record
here. So the repair could not see it, never would, and every entry asked again — forever.
The cause was looked for twice in the CLI's changelog and once in repository trust before
it was looked for in this function.

Git is the register that knows about all of them. The repair now walks `git worktree list`
and **names** every tree still outside the no-prompt zone, with the command that moves it.

It does not move the ones it did not make. That was the first draft, and the test suite
caught it: a tree this plugin never provisioned may have an editor or a shell sitting in
it, and `git worktree move` under a running process breaks it. Our own trees are different
— the registry says who is in them — and those are still moved, as before.

The permanent fix for the prompt is one line the founder adds once: `EnterWorktree` and
`ExitWorktree` in `permissions.allow`. The prompt is the tool's own safety check and
overrides any hook's approval, so nothing here can close it — only name it.

Three trees are left alone even among ours: the one this session is standing in, any a
live session records as its own, and the main checkout. If the live sessions cannot be
read at all, nothing moves — unknown is not "nobody is working", and collapsing the two
relocates a directory out from under someone.

### A repository could tell us it was clean when it was not

`status.showUntrackedFiles=no` is a real and reasonable setting in a large repository, and
it makes a bare `git status --porcelain` answer "clean" over a tree full of untracked
files. Four checks here asked that question and believed the answer — including the one
that decides whether a green run's tree stamp is valid, which would then have claimed to
cover a tree that was never tested.

All four now force `--untracked-files=normal`. The setting stays honoured everywhere a
human reads status; it is overridden only where this plugin asks "is this tree clean" and
must not be lied to. Claude Code closed the same blind spot in its own auto-mode check in
2.1.236.

### Found and deliberately not fixed

`~/.claude.json` holds **4,551 project entries here, 4,505 of them naming test sandboxes**
— the same debris that filled `settings.json`, from before the sandbox-HOME fix in v1.21.
Measured, and it is **not growing**: a doctor run plus the worktree-heavy suite left the
count unchanged.

No pruner shipped for it, on purpose. That file belongs to the harness, not to this
plugin; the entries were not written by us in any way we can identify after the fact, and
its shape is not ours to depend on. Deleting from a config we do not own, to tidy debris
that stopped accumulating five releases ago, is not worth the class of accident that cost
this session a working repository. `settings.json` is different and is pruned: those
blocks carry our own marker.

If the size bothers you, the entries whose directory no longer exists are safe to drop by
hand — but nothing here will do it unasked.

## v1.32.0

The gate that guards a push stops attacking the repository it guards.

### The pre-push hook aimed the project's checks at the wrong repository (#151)

Git exports `GIT_DIR`, `GIT_WORK_TREE`, `GIT_INDEX_FILE` and friends to every hook, and
everything the hook runs inherits them. So a test suite that shells out to git — this one
does, on nearly every test — stops talking to its own sandboxes and starts talking to the
repository being pushed.

Measured, not feared. One push through this hook, on this repository:

```
core.bare = true                      ← the live repository marked bare
user.name = test                      ← a test fixture's identity
user.email = test@claude-bestpractice
remote origin                         ← deleted
main = 146b3ce                        ← overwritten with fixture commits
```

1,062 tests "failed" in that run because every one of them was operating on the wrong
repository. Nothing was lost — every commit survived as an object and the remote was
untouched — but the local repository could not push until it was repaired by hand.

The hook now clears the variables that RETARGET git before running anything.
`GIT_EXEC_PATH` is deliberately left alone: it tells git where its own helpers live, and
clearing it breaks git rather than protecting it.

Proven by a check whose only job is to say which repository it was pointed at: the hook is
run with a foreign `GIT_DIR` and `GIT_WORK_TREE` injected, and the recorded answer must be
the repository being pushed. The first draft of that test read only `--absolute-git-dir`,
which answers to `GIT_DIR` alone — so "clear only `GIT_DIR`" survived mutation until the
witness also recorded `--show-toplevel`.

This affects any project whose checks touch git, which is most of them. Upgrading rewrites
the installed hook.

## v1.31.0

The plugin stops asking the founder to clean up after it, and the step that arms this
repository actually works.

### 2.6 MB of settings nobody was ever going to prune

`policy.prune` drops blocks this plugin wrote for repositories no longer on disk, and its
docstring has always argued its own case: *"leaving them means the founder hand-editing
their settings to clean up after the plugin's own test suite."* The board then named the
command and asked them to run it.

Nobody ran it. `~/.claude/settings.json` reached **2.6 MB across 8,712 entries**, 2,176 of
them naming repositories gone for months — and every session start parsed all of it in
order to print one advisory line about itself. After the prune: 8 entries, 2,329 bytes.

It now happens at session start instead of being suggested. Still only blocks this plugin
wrote, still only for paths not on disk at all, and the founder's own dead
`permissions.allow` rules are still reported and never touched — the line decision 0008
draws stays exactly where it was.

Found by looking at a number that was too large to be right, not by a failing test.

### The release step that arms this repository did not work

v1.30.0 added step 5 of cutting a release: re-point this repository at what just shipped.
The command as written failed the first time it ran — `claude plugin update` defaults to
`user` scope, the enablement is committed so the install is project-scoped, and the answer
was *"Plugin is not installed at scope user"*.

`--scope project` is in the step now, with the reason beside it, and a test refuses a
`RELEASING.md` that has lost it.

### Proven on its author

This is the first release where the plugin enforced itself while being written. It refused
a write to the main checkout mid-release, provisioned a worktree, and named the path — the
fix from v1.29.0 doing its job on the session that shipped it. The work moved and
continued.

## v1.30.0

The word that opens a gate stops being English, and the repository starts running under
the plugin it writes.

### `+merge`, `+release`, `+migration` (#147)

The literal was `merge ok`. The founder of this repository writes Russian, said
**«мерджи»** — the most natural thing they could say — and it opened nothing. The refusal
would have answered by asking them to say it in English instead.

Two bugs had been hiding each other: the gate never ran in the session where this was
written, because the plugin was not installed there either.

Adding Russian words was the obvious repair and is the wrong one. Мерж, мердж, смержи,
мержим — the forms do not end, and every one missed is a refusal in the face of somebody
certain they had allowed it.

So the half that was English is the half that goes. `+` carries no language; the nouns
stay, because «мерж», «релиз» and «миграция» *are* these words. Still anchored to the end
of a line, so a sentence about a merge is not one — and now a bare noun at the end of a
line ("what is left is the merge") cannot authorise either, which the old literal's tests
never covered.

Every refusal prints the exact string to copy rather than describing it.

### This repository runs under the plugin it develops (#144)

The gates were never applied to the work that writes them. Everything known about their
behaviour came from the doctor and from sandboxed tests — both prove the mechanism fires
on prepared state, neither says how it behaves in a live turn. That stopped being
theoretical when a merge of unaccepted work went straight through hours after that very
refusal shipped.

The marketplace and the enablement are now committed in `.claude/settings.json`, declared
against the GitHub repository rather than a directory: `--scope project` writes an
absolute path by default, which is right on the machine that ran it and wrong in the
repository.

The version installed is whatever is on the default branch — the **released** plugin, not
the working tree. So a session editing a gate is judged by the gate its users have, and a
half-written one cannot lock the repository that is writing it. The cost is that the
installed copy trails the tree until the release step re-arms it, which is now step 5 of
cutting a release rather than something anyone has to remember.

## v1.29.0

The last self-authorising gate is closed, and a restarted session stops guessing where it lives.

### Destructive DDL takes the founder's word (was: "Found and not fixed")

v1.28.0 named this and did not fix it. The gate on irreversible data loss opened on a
literal inside the migration — and the session writes the migration. So the one gate
standing over `DROP TABLE` was openable by the party it gates, by typing a comment.

It now takes `migration ok` from the founder's own message, read by the hook that reads
their messages, **consumed on use**. A token in the file authorises nothing, and that case
is a test rather than a claim.

That was the last of them. Config switches (0006), merges, promotions and now data loss
all travel the same road: a literal this plugin prints, spoken by the founder, spent once.

### The worktree instruction names the tree instead of leaving it to guess

Reported from a live session: after a restart the session announced it was returning to
its worktree, called `EnterWorktree` on the directory it was already standing in, and was
refused — *"is the current working directory"*.

The standing line said *"use `EnterWorktree` with the path"* and named no path. Its own
docstring claimed otherwise. So a session outside its tree had to invent the argument, and
one that had already moved invented its own working directory. A wasted call — and for a
tree beside the repository rather than under `.claude/worktrees/`, a permission prompt the
founder then has to answer by hand.

The line now carries the path this plugin provisioned for that session, and stays silent
for a session already standing in a worktree.

### An upgrade repairs the hook it installed under the old name (#146)

This project was called founder-os once, and hooks written then say so. Every routine in
`ci` matched only the current marker, so such a hook was invisible as ours: never
refreshed, and — worse — treated as a stranger's and *displaced*, chaining `exec make
check` in front of a body that then runs the suite a second time.

It also predates the tree-hash short circuit and the green-run recorder. Which is how the
optimisation shipped in v1.27.0 — "the push gate no longer re-runs the suite it just
watched pass" — had, in the repository that wrote it, **never once fired**. Nothing looked
wrong: the hook ran, the checks were green, every push just cost four minutes it did not
need to. Found by checking a claim instead of repeating it.

A hook in either spelling of our name is now recognised as ours and rewritten in place,
and a hook the old name had displaced is carried across to the filename the new body
chains — otherwise the repair itself would leave a husky script on disk, unreferenced and
silently not running.

### Three tests that proved nothing, caught before they shipped

Writing the acceptance tests set a task statement, which arms the ledger gate added in
v1.27.0 — so the writes were refused for having no card and never reached the gate under
test. `deny` is `deny` from outside. Three tests passed while proving nothing, and the
doctor check failed the same way twice: once on the ledger, once on the loop detector,
which counts five probes at one path as exactly the repetition it exists to stop.

Every assertion here now names the gate it means, and the fixtures state their
preconditions instead of assuming them.

## v1.28.0

Nothing ships without the founder having seen it.

### A merge waits for their word, and then needs nothing else (#140)

The merge gate read passing checks as approval, and the Stop demand said so out loud:
*"there is no reviewer and no approval step in this repository"*. True about GitHub, false
about the product. The reviewer is the founder and the review happens in the chat — so a
session that had been told *«сразу не кати в прод, буду визуально смотреть»* was ordered
to merge anyway on every turn, and had to argue its way out in writing each time. In a
repository that deploys from the trunk, that is not a neutral instruction.

Checks say the code works. They say nothing about whether the work is wanted.

A green pull request the founder has not accepted is now **left open**, and the Stop gate
says it is waiting for them rather than for the session. Once they say `merge ok`, the
assistant opens, checks and merges on its own without asking again — which is the
arrangement asked for, and the reason this is not simply a softer gate.

### Promoting to production takes their word too

The deploy gate let a promotion through if the command carried a literal token — and the
session composes the command. So the gate on the one action that cannot be undone by
re-running it was openable by the party it gates. Decision 0006 closed exactly that hole
for config switches; this was left behind.

It now takes the founder's own word, `release ok`, **consumed on use**, so it can never
become a standing grant.

### Why a literal and not intent

Decision 0006 rejected reading prose for switches — *"a regex judging language would be a
gate switched by phrasing"* — and acceptance is the higher stake of the two. So the word
travels the same road: a literal this plugin prints, read from the founder's own message
by the hook that reads their messages, stored where no session can write it, spent on use.
Nothing the model writes can stand in for it, because only the founder's turns reach
`prompt-capture` at all.

The matcher is anchored to the end of a line. An earlier draft matched *"we should merge
okay soon"* — which would have authorised a merge nobody asked for — and that case is now
a test.

### Found and not fixed

The destructive-migration gate still opens on a literal inside the command, which is the
same hole in a different place. Not touched here: a different risk, a wider blast radius,
and not what this release was asked to do.

## v1.27.0

No code without a plan, a shell edit is no longer invisible to the board, and three
records of memory stop being lost in silence.

### A card is not started without a plan

The harness has a plan mode, and it cannot be used for this: it ends by asking whether the
plan is acceptable, and this plugin exists for a founder who spent several releases
removing exactly that question. There is no setting that auto-approves a plan.

So the plan is demanded in this plugin's own currency, where nothing has to be asked.
`pre-tool` already refuses a write no claimed card covers; `claim` now refuses a card that
does not say what finishing means and which files it expects to touch. Filing a card stays
a single line — a rough note has to stay cheap or the board stops being written to — and
starting one is the moment the plan is owed.

The paths are not bookkeeping: the scope-drift gate measures a session's actual writes
against exactly that list, and most cards named none, so most sessions were measured
against nothing.

**v1.26.0's rule at `done` is removed as superseded.** A card in `doing` has been through
`claim`, so the finish condition always exists by the time anything is closed, and the
check there could only ever fire for a file edited by hand. Right rule, wrong end.

### The board is demanded before a shell edit too (#141)

The ledger gate only ever looked at `Write` and `Edit`, while the leases and the secret
scan in the same file already resolved what a `sed -i` or a heredoc lands on. So a session
editing through the shell wrote for a whole turn with the board saying those files were
free — which is the one window the board exists to cover — and heard about it at the Stop
gate, when eighteen files had changed and there was nothing left to protect.

The reported case also blamed the demand being conditional on a captured task statement.
That was tried and taken back out: `prompt-capture` sets the statement from any first
prompt that is not pasted output, so it is set in substantially every real session, and
removing the condition changed behaviour for every session on the strength of a case that
could not be reproduced here. The narrow gap left open — a session whose first prompt was
pasted output — still gets the Stop demand.

### The instruction layer is watched for a ratchet

An instruction layer is appended to after every bug and almost never read back. Its
**size** reads as acceptable for months while it doubles, because there is no moment at
which it is obviously too big.

The size is now recorded with a date, and the board says so when the layer grew notably
inside a week. Reported, never acted on: which standing instruction has outlived its
reason is a judgement about the founder's own words, and this plugin does not hold the pen
on those (decision 0007). It holds the pen on the fact that they grew. A layer trimmed
back stops being reported rather than being held against anyone.

### A hidden ledger says what it is costing

The board reported that git could not see Tier A and never said what that costs. "A layer
is hidden" is an abstraction; "two records die with this clone" is a decision. It now
counts them — asked of git rather than of the rule, so a record committed before the rule
appeared is not counted as lost.

Found by looking: this repository was losing two, both entries in the ledger of what had
already been tried and failed.

### A green run is stamped with the tree it was green on

`record_green` wrote a command, a time and a branch, none of which can tell "green now"
from "green three edits ago". So the push gate had no choice but to re-run the suite it
had just watched pass — five minutes per push for an answer that could not differ.

The record now carries `HEAD^{tree}`, and the hook skips only on an exact match. Every
uncertain answer costs a run rather than granting a pass: a dirty tree hashes to nothing,
a record written before this release has no stamp, and either means run it again.

### Upgrading

Cards already in the queue carry no finish condition and often no paths, so the first
`claim` of each will refuse and name the two arguments. There is no repair step for this
and there should not be: inventing a finish condition would be the plugin writing the
founder's plan.

## v1.26.0

The board stops accepting a word for a finish, the queue stops being a sink, and a session
running old code finally says so.

### A code reference is not a credential (#138)

`max_tokens=args.max_new_tokens` was refused as an assigned secret. `TOKEN` is in the
name list and belongs there, but in machine-learning code it is overwhelmingly a
generation limit read off a config object — so the scanner made the inference code of a
real project un-editable, and an earlier fix that exempted bare numbers did not reach a
value that is an attribute rather than a literal.

The issue reporting it could not be filed either: quoting the gate's own message tripped
the same gate. A closed loop, for the second time in this file's history.

Now a value that is an **unquoted dotted code reference** is not a secret, because only a
literal can be one. Each segment must be an identifier, so `wJalrXUtnFEMI/K7…` and `AKIA…`
are untouched, and the quote is what separates `args.max_new_tokens` from
`"hunter2.correct"`. Residual cost, stated rather than hidden: an unquoted lowercase
dotted password in a `.env` file is missed. That direction is chosen deliberately — a
scanner that makes ordinary code un-editable gets worked around, and a worked-around
scanner protects nothing.

### Closing a card takes a finish condition

`done_when` was carried through every transition and required nowhere, so closing a card
was a rename: the work was finished because the model said so. That is the assertion
decision 0002 refuses everywhere else, and the field's own comment in `plan.py` had said
as much for months.

`claude-bp-plan done` now refuses a card with no finish condition and hands over the way
through. Required at **close**, not at `add`: a session knows least when it files a card
and most when it is about to call the work finished.

### The queue stops being a one-way sink

`sweep_idle` returns stalled work to `next` and nothing has ever taken anything out, so
every card ever filed and not done still stands in the queue. Empty in this repository and
sixty deep in the one this plugin is actually used to build.

A card untouched in `next` beyond `task_queue_stale_days` (21 by default, 0 turns it off)
moves to `paused` carrying the reason. Set aside, never deleted: `claude-bp-plan resume`
brings it straight back, and the file was never removed.

### A checkout install is told it is stale

The staleness detector only understood one install shape. `superseded_by` compares the
running copy against its SIBLING directories, which answers nothing at all when the copy
is a git checkout — every `install.sh` install — because a checkout has no version
directory to have siblings in. So a founder could update through the marketplace, restart
the machine, and keep running the old code with the board saying nothing. Reported as a
session insisting it was 1.17.0 the day after an update and a full restart.

The whole of the CLI's plugin cache is now searched, so both install shapes are covered,
and still without a single network call.

### Also

- `product.md` said the native task system was "subsumed and gated" and that one of four
  review paths was integrated. Neither was true — the plugin references neither. The
  non-goal now says what is actually the case, and why: a list nothing depends on drifts
  without limit, and the ledger works because the Stop gate makes it load-bearing.

## v1.25.0

Two refusals that were about the wrong thing.

### The merge gate judged the branch you were standing in (#135)

A session on a long-lived branch ran `gh pr merge 501` for an unrelated three-file
documentation pull request, opened from another worktree off `main`. The gate refused, and
the reasons it gave — an unverified finish, uncommitted changes, a SQL-interpolation
finding in an experiments directory — were all true of the session's own branch and none
of them of the thing being merged.

The gate already meant to check this. `gated_by` compares the number the command names
against the number on its own record, and returns "not ours" when they differ. That check
had never once fired, because **every record carried number 0**: the obligation is written
in `PreToolUse`, which sees the request and never the response, and the number exists only
in the response.

So the plugin now learns its own numbers. A `PostToolUse` entry — the only event that
carries the answer — writes the number onto the record that already exists. With the
number known, the existing comparison starts working, and a numbered merge the record
cannot confirm is no longer judged at all rather than judged against the wrong branch.

The protection that mattered is unchanged: an unnumbered `gh pr merge` is this branch's own
pull request by definition and is judged exactly as before, and a numbered merge of a pull
request this plugin opened is judged as before too.

One narrow loss, stated rather than hidden: a pull request opened by `gh pr create`, whose
number the structured-tool matcher does not see, and one opened before this release, are
both unconfirmable — so a numbered merge of either is not judged. That is the conservative
direction of the bug being fixed, and it heals on the next pull request opened through the
GitHub tool.

### A claim did not survive a process restart (#131)

Closing VS Code, a WSL crash, a resume after compaction: the session id is unchanged and
the pid is not, so a sibling's reaper correctly released the claim of a session that was,
from its own point of view, still working. It came back owning nothing. The first Stop then
refused the turn for having no task on the board and printed a demand naming 336 changed
files belonging to somebody else, suggesting a **new** task be filed for work already on
the board. It happened three times in one day on one session.

The release is now remembered — in the git common dir, because it is coordination state
rather than truth about the work — and a returning session takes back what is still free.
It goes through `claim`, which already refuses a task a live session holds, so a returning
session cannot take work a sibling picked up, and can take work a sibling picked up and
then died holding. The board says which ids came back, because a session that restarted has
no memory of losing them.

### Not this plugin: #132, #133, #134

Three refusals reported against the worktree guard — `eval` matched as a substring in a
`--search` argument, a compound command refused for being compound, and a latch that
blocked every command including the one the error text demanded — come from Claude Code's
own worktree isolation, not from here. This time with positive evidence rather than the
absence of a string: all three messages are in the CLI binary, including the branch
`if (kind !== "simple") return "…too complex to verify that it stays inside the worktree"`.
They are worth filing upstream; nothing in this plugin can turn them off.

## v1.24.0

A running session can be told something.

### The hole this closes

The board is injected once, at session start — decision 0003, because injecting it every
turn costs O(T^2) against O(T). That bought a cheap board and left one hole: a session
already running could not be told anything new. A lease taken on the file it is editing, a
baseline that moved under it, a suite that went red on the path it holds — all of it waited
for a restart that an eleven-hour session never performs.

Claude Code 2.1.224 and later bind a unix inbox socket per session and export its address
and per-session token to hooks, before any hook runs. So the fact can be delivered by a
hook: no cooperation from the model, and no prompt to the founder.

### The route, and why it is indirect

A session writes a note addressed to a peer into Tier B. The peer's own `pre-tool` hook
delivers it into its own socket, with its own token, at its next tool call. Nothing handles
another session's credentials; the message arrives in the class Claude Code calls `child`
rather than `peer`, so no inbound dialog can hold it; and "at its next tool call" is
precisely the moment before that session acts on what it does not yet know.

Four facts, and no more — a delivered note costs the recipient exactly what a typed prompt
costs:

- the holder of a lease is told another session is blocked on it;
- everyone is told when a branch merged and their baseline went stale;
- everyone is told when the suite went red;
- whoever was waiting on a card is told when it lands.

Deduplicated on the claim itself, capped at two per drain, and retired rather than
delivered once thirty minutes old: arriving late is worse than not arriving, because a
stale note reads as current.

### What is undocumented, and what is done about it

The frame is not in the documentation. Claude Code prints it in its own `[uds-messaging]`
log line, and the receiver's checks were read off the binary: a connection that does not
authenticate is closed, a frame without a valid `type` is ignored, a `user` frame whose
content is not a string is ignored, a line over a mebibyte drops the connection.

So it is not asserted, it is used. `claude-bp-doctor` queues a note, runs the real gate
against a real socket, and reads back the frames. A release that changes the frame turns a
check red instead of letting the channel go quietly dead.

Costs nothing standing: no always-on tokens, since a note exists only when a fact does, and
no new hook entries, since the drain rides in the `PreToolUse` entry that was already there.

### Also

- `claude-bp reindex` no longer eats an undelivered note. Tier B is described as derived
  and a queued note is not — the lease conflict that produced it happened at a moment no
  rescan can reconstruct — so the queue is carried across a purge like the other records of
  events.

## v1.23.1

The limits line says where the live number is.

v1.23.0 carried the account's usage from the status line to the board. The board is injected
once at session start — decision 0003, because re-injecting per turn costs O(T^2) against
O(T) — while the status line rewrites its file continuously. So an eleven-hour session was
holding an eleven-hour-old percentage, which is the length of session where the number
matters most.

The line now says so, and names the file. Reading it is a plain read inside the repository,
which this gate already vouches for, so a session about to start something long can check
what it actually has left rather than what it had this morning.

## v1.23.0

A session can see what the account has left.

### Where the number lives, and why it never reached the model

Claude Code knows the five-hour and weekly usage of the account it is running under, and
hands both to exactly one consumer: the `statusLine` command, on stdin, as
`rate_limits.five_hour` and `rate_limits.seven_day`. Hooks never receive it. There is no
`claude usage` subcommand. Nothing on disk holds it, and the transcript does not carry it.
All four were checked before anything was built.

That one consumer shows the numbers to the founder. The model — which is the thing about to
start a two-hour rehearsal or a forty-agent sweep — could not see them at all.

### The bridge

`claude-bp-statusline` prints a status line and records what it was handed. The board reads
it back at session start:

```
limits: 5h 24% (resets in 2h10m) · week 41% (resets in 3d3h)
```

Silent until a status line has run once, and silent again once the numbers go stale — six
hours, which outlives the five-hour window itself, so nothing survives a reset and is
presented as current. A stale percentage reads as live and is worse than none.

Deliberately not a warning and deliberately not a throttle. What counts as "too little
left" depends on what it is about to be spent on, and deciding to stop working is a
spending decision that belongs to the founder. The session gets to say "there is 4% of the
week left, this sweep will not finish" before starting, instead of dying halfway.

### Installing it never takes over yours

`claude-bp statusline --install` writes the key only when nothing is there. A status bar is
the founder's own display, not state this plugin owns — the opposite of the `policy` rule,
and the reason is that taking over somebody's status line is how a tool gets uninstalled.
When one is already configured it is left exactly as it is, and the command prints what to
add to carry the limits too.

## v1.22.0

Nobody has to say "prepare for the compaction" any more.

v1.21.0 built the restore: what was captured is handed back afterwards. It left the half
that decides whether anything WAS captured — substance that never left the conversation
cannot be restored by anything, because nothing wrote it down.

### The compaction is blocked once, for the notes

`PreCompact` is the one event that can block, and this is the one thing worth blocking for.
A session that has actually changed files is stopped exactly once, at the moment the window
still holds the material, and told to write down the three things a restored window cannot
reconstruct: what it has learned that is not in the code yet, what it tried and abandoned
and why, and anything decided that outlives the task. Each names the command that files it.

Once per session, marked before the block is raised, so a session that ignores it, crashes,
or meets the next compaction is never stopped again — one unignorable interruption is the
whole budget. A session that changed nothing is never stopped at all. The checkpoint is
written either way: the block is on top of the flush, never instead of it.

### The checkpoint carries the shape of the work, not just the last few turns

It now snapshots the claimed task with its body and paths, what is queued beside it, what
other sessions hold, the approaches already ruled out, and the open items. All of it is on
disk before the hook runs, so this is a read and a join — still no model call, still
extractive, as the file has promised since it was written.

So a restored window opens with the goal, the plan, the findings and the dead ends, rather
than with a summary of the last few messages.

Found while testing it: `list.extend` returns None, so `extend(...) or append(...)` always
appends, and "(none recorded)" printed underneath a real attempt on the very first run.

## v1.21.0

Compaction stops losing the thread, the last worktrees that still prompt are moved, and
this plugin can finally see what auto mode refused.

### What compaction destroys is handed back

The checkpoint has been written on every compaction since the first release and never read
— which is the exact pattern `provenance` opens by naming as how memory features fail:
capture something on every checkpoint and never look at it again. This plugin was doing it
to itself, while compaction is the largest destroyer of in-context state there is.

`SessionStart` with `source: compact` now hands the checkpoint back: what was asked, what
was underway, and which files had moved, written at the time rather than summarised
afterwards. It fires on compaction and nowhere else, so the always-on budget pays nothing
for it — which is why it can afford to be generous when it does fire.

Nothing here asks the model to prepare for a compaction. Preparation happens at write time,
by the ledger and the attempt log; this is the restore, and it is a hook rather than a
request.

### The last trees that still prompt are moved

`EnterWorktree` prompts on any path outside `.claude/worktrees/`, unconditionally, before
permissions are consulted. v1.14.0 changed where new trees are made and left the existing
ones exactly where they were — so every entry into a tree provisioned before that release
still asked, and would have forever.

`0005-trees-into-the-no-prompt-zone` moves them with `git worktree move`, which carries the
branch and any uncommitted work across; verified against a dirty tree. Without `--force`,
so a locked tree or one with submodules is left alone rather than broken, and the registry
is re-pointed or the next refusal would send a session to a path that no longer exists.

### Auto mode's refusals are visible

`PermissionDenied` fires when auto mode denies a tool call. Until it existed, this plugin
decided one half of the permission question and could not see the other half at all — every
"it asked me again" arrived as a screenshot, and eight worktree rules sat in
`permissions.allow` with six of them inert and nobody able to say which.

Recorded and reported, never overturned. `retry: true` is available on this event and is
deliberately unused: a call this gate was willing to vouch for never reaches the classifier,
because `allow_tool` ends the pipeline — so a denial arriving here is one the plugin did not
approve, and reversing it would be the gate approving by the back door what it declined at
the front. Credentials in the denied command are scrubbed before anything is written.

## v1.20.0

The tool-call ceiling is off, and it is taken back out of repositories that kept it.

### There is no ceiling unless somebody asks for one

A ceiling catches DURATION. A runaway is a SHAPE — and the two guards that read shape,
`max_repeat_signature` and `loop_detect`, are what actually stop one. By count alone an
eleven-hour measuring session is indistinguishable from a loop, so the ceiling only ever
fired on the wrong one; and when it fired it refused everything, including the read that
would have shown the measurement that had just finished.

v1.17.0 fixed three defects in how it counted. That left a fourth: the thing itself.
`max_tool_calls` now defaults to 0, which means off. The key stays, because a number
somebody chose is a different thing from a number this plugin invented — any value above
zero enforces exactly as before.

The shape detectors are unchanged and still hold: four identical calls in a row is still
refused, and still clears the moment anything else happens.

### And it is lifted where it is already written down

`config.save` writes every key, so `"max_tool_calls": 2000` is on disk in every repository
that ever saved a config. Changing the default alone would have left all of them blocked —
and the founder upgrades on top of what was working. `migrate._REPAIRS` gained
`0004-lift-the-tool-call-ceiling`, which turns off exactly the number this plugin chose and
leaves any other value alone, because a number the founder set is their word on the subject.

## v1.19.0

Worktrees, end to end: the board tells the truth about what is closed, moving around never
asks, and trees the sweep cannot clear are named instead of piling up (#123).

### Closing a task sticks

`load_all` reads every worktree of the clone and keeps the most advanced copy, and `next`
was ranked above `done`. So closing a task in your own worktree was outvoted by every
sibling still carrying the queued copy: ten tasks closed, ten still in NEXT, and a board
that cannot say what is finished is not a board. The ranking follows the lifecycle now —
a task file only moves forward, so the copy that travelled furthest is the one written last.

`startable` had the same bug one level down: asking for `next` alone scanned only `next/`
directories, so the dedup never ran and it offered work this clone had already finished.
A state is now resolved across every tree first and filtered afterwards.

The trade, stated: a task closed by mistake in one tree now hides an active `doing` copy in
another. That costs the session working on it nothing — it holds its own file — against a
board that was wrong about everything ever closed.

### Moving around is not a question

A line that is only navigation vouched for nothing, because navigation contributes no
reason of its own. So `cd` back into the worktree this gate had just ordered the session
into went to the classifier, along with `pwd` and `true` — and a session whose shell had
landed in the main checkout was asked to authorise the way back. Navigation anywhere inside
the clone is now vouched for outright. Reads and writes are still judged against the tree
the session owns, so a `cd` elsewhere buys the move and nothing else.

### Trees the sweep cannot clear are named

The sweep is built out of commands that REFUSE — `git worktree remove` without `--force`
will not touch a tree with modifications — so a session that died mid-edit leaves a tree no
sweep will ever clear. That is correct, and it is also how eight of them accumulate: the
plugin will not delete the work, and until now nothing named it either. The board reports
them, never removes them, and says explicitly to ask before discarding anything.

Measured on four finished trees with every session gone: the empty one, the merged one and
the one with unmerged commits are all swept (the branch survives in the last case, so
nothing committed is lost). The one holding uncommitted work stays — and is now the only
one the founder has to think about.

## v1.18.0

Verifying this plugin was writing 1,052 lines into the founder's own settings, and nothing
could remove a block whose repository had been deleted. Both are mine, from v1.15.0 (#121).

### Verification no longer writes to a real person's settings

`policy` writes to `~/.claude/settings.json` on purpose — that is the feature. Under test,
every integration case provisions a temporary repository and runs the real hooks in it, and
those hooks inherited the ambient `HOME`. One `make check` added 1,052 entries; one
`claude-bp-doctor` added 68. A machine that had verified a few releases was asking the
classifier to consider 288 repositories, 287 of them gone — 336 KB of prose, read on every
call in every project on that machine.

Fixed twice on purpose. `tests/conftest.py` points `HOME` at a sandbox before the first test
module is imported, and the doctor gives every gate it runs a per-run sandbox of its own —
that is the cause. And `policy` refuses to write about a repository under the temp root into
a settings file that is not, which makes the class of accident unrepeatable from a call site
nobody has written yet. Measured after: 0 written, from 392 in the two test files that were
worst.

The doctor's leak was not only a test problem — it wrote into the settings of anyone who ran
`claude-bp-doctor`, which the plugin tells them to run on install.

### A block for a repository that is gone can be dropped

`--apply` touches only its own repository's marker, which is right for two live repositories
and left no path at all for a dead one. `claude-bp policy --prune` drops the blocks this
plugin wrote whose path is no longer on disk, and the dry run and the board report the count
first.

Deleting rather than reporting, which is the opposite of how dead `permissions.allow` rules
and stale instruction lines are treated — the difference is authorship. Those are lines the
founder wrote and only they should remove them. These are lines the plugin wrote about
repositories that no longer exist, and leaving them means the founder hand-editing settings
to clean up after the plugin's own test suite.

Not on disk at all, rather than "not a git repository": an unmounted disk whose mount point
still exists keeps its block. And since the plugin's own commands are vouched for, the agent
runs the prune — the founder never touches the file.

## v1.17.0

Five symptoms from one eleven-hour measuring session. Four were this plugin's.

### The ceiling counted attempts, including the ones it refused

"this session has made 2015 tool calls, past the ceiling of 2000" arrived eleven hours into
a session of ssh, pytest and paired comparisons, and then refused every call — including
reading the file holding the measurement that had just finished. Two thousand calls over
eleven hours of measurement is not a runaway.

Three changes, and each was a separate defect. A call this gate REFUSED no longer counts:
every refusal used to push the session closer to a wall it would then hit for having been
refused. The message names `max_tool_calls` and the command that raises it. And that command
is exempt from the ceiling — one that also refuses the only way past it is not a ceiling, it
is the end of the session, which is the shape of #108 in a place where the founder may be
asleep.

### A metric is not a credential

`TOKEN` is in the credential name list and belongs there. It is also the most common word in
a machine-learning metric, so `tokens_per_second: 1043.7712` read as an assigned secret and
the gate refused the command that was reading a training log. A wholly numeric value is now
exempt: no credential worth rotating is a bare number, and every real credential FORMAT has
its own detector. The trade — `SECRET_KEY = '12345678'` passes — is deliberate and has a test
saying so.

### The gate stopped quoting itself as the task

v1.16.0 stopped a `<task-notification>` becoming the session's task statement. The other
source was closer to home: the drift block's own text came back as a prompt, so the gate was
measuring 140 files against its own previous refusal. Anything beginning `claude-bestpractice:`
is this plugin's voice and is never the record of what the founder asked for.

### What is committed on this branch is not this turn's drift

Forty-nine commits in, the gate demanded 140 files be reverted, four times in one turn, and
the founder was asleep. Drift is about unreviewed spill; a committed file is already in the
flow this plugin enforces — it is in the branch, it will be in the pull request, and the
review gate reads that diff. The cost is stated rather than hidden: drift now catches what is
still uncommitted.

### A review finding is raised once, not on every commit

The same seven findings arrived on every commit for twenty-plus commits. A signal that
repeats unchanged stops being read at all. Each is now raised once, keyed by what it is about
— detector, file, and the offending line's text, so the same code moved down a file is not a
rediscovery — and the board carries it from there.

### Not ours: a directory named `eval/` (#117)

Measured again on this version, including the exact `cd .../eval && python hard_cases.py`
form: this gate allows it. The refusal comes from Claude Code's own worktree-isolation guard,
below where a hook approval reaches. Detail on the issue.

## v1.16.0

Three reports from one overnight run, two of them ours.

### A harness block is never the task (#118)

A background-task completion notice became the session's task statement, and the
scope-drift refusal then quoted a tool-use id back at an agent whose 136 changed files were
all reported as out of scope — during unattended overnight work, which is exactly when
nobody is there to answer a gate that says it cannot be answered in prose.

The cause was a name list: `background-task` was on it, `task-notification` was not. Names
are now the cheap half. The half that does not depend on having guessed every tag the
harness will ever add asks about the SHAPE — a message that is one XML element and nothing
else was written by the harness, not typed by the founder, and never becomes the record of
what they asked for. A founder pasting XML is unaffected, because they paste it into a
sentence.

Found while mutation-testing the fix: removing the name list broke no test, which meant the
tests only covered a block arriving alone. A notification appended to a real instruction is
the other case, and it now has its own.

### The plugin's own commands need no permission (#116)

`claude-bp policy --apply` was refused by the auto-mode classifier, with the standard advice
that the founder add a Bash permission rule to their settings. The command whose entire
purpose is that the agent maintains that file could only run once the founder had
hand-edited that file. That is the loop #113 was about, one level in.

Two changes. The refresh happens in the SessionStart hook, where no classifier stands — the
same layer `worktree.trust()` already writes from, and doing exactly what the command did:
facts only, marked entries only. And this plugin's own commands are vouched for, resolved
to the `bin/` of THIS install rather than by name, because every refusal it prints names one
of them as the way out. `claude-bp adopt` is excluded: it moves another tool's hook entries,
which is not this plugin's own state.

A doctor check now drives the whole path through the real hook against a throwaway HOME,
because the feature passed 31 of 31 checks while being unusable on the founder's machine.

### Not ours: a directory named `eval/` (#117)

Reported against this plugin and measured here: the string `eval` appears nowhere in it, and
every command in the report — `ls .../eval/`, `cd .../eval && pytest`, and a `;`-separated
pair — is allowed by this gate, most of them vouched for outright. The refusal comes from
Claude Code's own worktree-isolation guard, one layer down, where a hook approval cannot
reach. Details on the issue.

## v1.15.0

The founder was the integration layer between auto mode and this plugin. He is not any more.

### The plugin tells auto mode what this repository is (#113)

Two layers answer the same question — may this call proceed unattended. The classifier
answers it from prose in `~/.claude/settings.json`; this plugin answers it from state it
computes on every hook call. The only thing joining them was the founder retyping one half
into the other: 8,940 bytes of hand-written policy on one machine, most of it authored
mid-session, at the moment a prompt had already interrupted something else — which is the
worst possible incentive for writing a permission rule.

`claude-bp policy --apply` writes the derivable half, and `Setup` runs it once per project.
The line it draws is between a fact and a grant. Facts — where this repository is, its
remotes, its trunk, its checks, that sessions share one clone through worktrees under
`.claude/worktrees/` — are re-derived from the repository every run, so nothing an agent
says can change what gets written. That is what makes it safe for the agent to run rather
than the founder. Grants are not written at all: `autoMode.allow` widens what may proceed
unattended, and a session that has just been interrupted has a direct motive to widen it.

Nothing hand-written is touched. Every generated line carries a marker naming this
repository, and only lines carrying it are read, replaced or removed — so the founder's own
prose survives verbatim, another governed repository's block survives untouched, and two
repositories on one machine refresh independently. Decision 0008.

### Rules that no longer do anything are named

Eight worktree entries in one `permissions.allow`: six inert because the vouch answers
`git worktree` by predicate, and two that cannot fire at all because the CLI's own safety
check outranks them. Nothing anywhere told the founder which was which — a hand-maintained
list has no expiry and no test. They are reported now, and never deleted: a rule that is
redundant here may be why something works in another repository this install cannot see.

### A standing instruction whose subject has left the repository is reported

One environment rule still stated that the production SSH key lived inside the checkout, a
day after it had been moved out and revoked on the server. Every session read it. The same
machinery this plugin already points at its own knowledge anchors now points one directory
up: a prescriptive line in `CLAUDE.md` or `.claude/rules/*.md` naming a path that is not
there is surfaced on the board, with the instruction to tell the founder and to leave their
file alone.

There is deliberately no generated block in `CLAUDE.md`. Session start already delivers
those facts, fresher and cheaper; a second copy would double the always-on cost to say the
same thing twice.

## v1.14.0

Every step this plugin orders, it now takes without asking — and every remedy it names is
one the session can actually reach.

### Worktrees are made where entering them is silent (#111)

Since CLI v2.1.206 `EnterWorktree` prompts for approval on any path outside
`.claude/worktrees/`, unconditionally, before permissions are consulted at all. So the gate
ordered a move and the founder was asked to authorise it — every time, in a repository with
eight sibling trees. No hook approval and no `permissions.allow` entry could clear it: the
prompt is that tool's own safety check.

Trees are provisioned under `.claude/worktrees/` now, anchored to the main checkout so they
never nest inside one another. The reason they used to sit outside the repository — untracked
noise in every status, glob and scan — is paid rather than dropped: the location is excluded
in `.git/info/exclude`, which is per-clone and not the founder's `.gitignore`, and `.claude/`
is a dot-directory the search tools skip by default. Both are asserted by the doctor.

Ownership moved with them. `owned_by_session` was plain containment, so a main checkout that
now CONTAINS every session's tree owned all of them — the silent cross-tree overwrite this
plugin exists to prevent, reintroduced by a change two files away. Caught by a test that had
been passing for eleven versions.

### `ExitWorktree` is vouched for on the same terms as entering (#110)

Leaving was the one worktree call the gate stayed silent on, while `git worktree remove`
through Bash — the identical action in the other spelling — was already vouched for. Keeping
the tree is approved unconditionally, removing it when the tree holds no uncommitted work,
and `discard_changes` never.

### The pull request stops being a formality

The founder watched the idea, the checks and the commits go past in the chat, and was then
asked whether to open the pull request. Opening one and merging one this gate has just found
no blockers for are both vouched for, so there is no prompt left to hide behind; a call that
names somebody else's repository is not, and the permission layer decides that one. And a
turn that ends with finished work and no pull request is blocked once, with the instruction
to open it and then merge it — bringing the founder a conflict that needs their judgement,
and nothing else.

### A gate switch is the founder's word, not the session's (#108)

`evidence-gate` blocked a turn and offered, as a way out, editing a file `pre-tool` refuses
in the same breath. Seven messages named that file. There is one door now —
`claude-bp set <key> <value>` — and its key is the founder's own message: `prompt-capture`
records a switch they asked for in their words, where no session can write it, and the word
is consumed on use. `test_command` is not settable this way at all; `claude-bp ci` owns it,
because it runs the command before writing it. Decision 0006, proved by a new doctor check.

### A knowledge layer in another shape is not an absent one (#112)

The plugin put its own layer in `.claude/rules/` and then judged whether a layer existed by
looking for its own four filenames — so a repository with `CLAUDE.md` and eight rule files in
that exact directory was told, on every session start, to run `claude-bp init`. It reads what
is there now, counts what those files cost in every turn (nothing else was measuring them),
and tells the session to read them and put new rules where the existing ones are. They are
never rewritten. Decision 0007.

### An upgrade reconciles what differs, rather than ticking off names

Repairs are keyed by revision, not by name. A repair whose implementation gets better was
already recorded as done in every repository that ran the old one, and those were exactly the
repositories that never got the improvement — which matters because the founder upgrades on
top of what was working, several versions at a time. A record written before revisions existed
reads as revision 0, so every repair runs again there, and what an upgrade actually changed is
said on the board once.

## v1.13.0

A card before the code, and an upgrade that fixes the repository it lands in.

### A card is asked for at the first write, not at the finish

v1.12.0 made the board binding, but it asked at the END: a whole turn of edits happened
first and the board became true only in retrospect. The first write of a session the
founder has briefed is now refused until a task on the board says who is doing what.

Never a wedge — the way out is a Bash command, and Bash is not what this refuses. The
ledger's own files are exempt, or filing the card would be refused by the rule demanding
one. And it stays quiet for a session with no statement from the founder: a card records
work somebody asked for, and demanding one where nothing was asked is the gate inventing a
process rather than recording one. The Stop demand still catches that session at the end.

### An upgrade repairs, it does not merely behave better next time

The founder upgrades on top of what was working, so a fix that only improves the next
repository is half a fix. `migrate._REPAIRS` gained `0003-absorb-scratch-todos`: a
`TODO-*.md` a previous session wrote as a stand-in — because the ledger could not park a
task yet — is pulled into the ledger, and its file is rewritten to a pointer so nothing
that linked to it breaks and git keeps the whole text.

A document the founder curates is still never touched. Deciding what in one is a task
needs judgement a regex does not have, and rewriting it on a hunch is worse than the
duplicate; those are reported, with `adopt --brief`, and left to the agent.

This reverses part of an earlier rule, deliberately and with its reasoning recorded:
"nothing is adopted without being asked" holds for what the founder curates and does not
hold for a workaround the plugin's own absence caused.

### Decision 0005, so this is not re-decided every release

`The plugin absorbs what it owns, and an upgrade repairs the repository it lands in` is
now a decision record, indexed and injected into every session: nothing the plugin owns is
reimplemented beside it, every change that leaves state behind ships its repair, and
duplicates are absorbed where that is mechanical and refused where it is not.

## v1.12.1

The scope-drift gate could wedge a session with no way out that did not go through the
founder (#106).

### A pasted terminal log is not a statement of work

The founder pastes the tail of a deploy run. It becomes the session's task. Every drift
refusal then quotes `Task was: (.venv) hedge@AVANTURER-PC:~/dev/startups/fuddy$ …` back at
an agent that cannot possibly satisfy it, and the founder is pulled in to type a filename
before any further work can be reported.

A paste is now recognised — a shell prompt, a traceback, `npm ERR!`, a timestamped log —
and is neither the statement nor the blank-board fallback. The first line decides, so
"this failed, look: <traceback>" stays an instruction with evidence attached. An empty
statement is the honest state for a paste, and it leaves `task_paths` empty, which
disables the drift check rather than enforcing it against a shell prompt.

### What the gate gave up on does not come back

`stop_hook_active` is false on the first Stop of every new message, so the escalation
ceiling was never consulted there: each new message bought one guaranteed block on the
same paths, forever, including the message asking the founder to clear it. Giving up and
then asking again is the gate contradicting its own decision. What the ceiling releases is
recorded and stays released — the founder still sees it, as an unverified attempt and an
open item on the board.

### Work already merged is not this session's drift

A file whose content is identical on the trunk has been through whatever review the
founder runs. Compared by blob rather than by name, because a file that exists there with
different content is exactly the case drift is for.

Found while fixing it: `git rev-parse` ECHOES an unresolvable argument instead of failing,
so an absent `origin/HEAD` came back as the literal string `origin/HEAD:file.py` — non-empty,
ending the trunk search at the first name and making every merged file look unmerged. The
result is checked against the SHA shape now.

## v1.12.0

The vouch stopped being a list of strings and became a question about the command.

### Measured, same session profile, before and after (#102)

35 calls in the shape three days of transcripts had: 3 production actions, 9 reads, 6
project checks, 8 writes and commits in the session's own tree, 9 scratchpad and config
reads.

| | v1.11.0 | v1.12.0 |
|---|---|---|
| vouched, no prompt | 2 | 29 |
| sent to the classifier | 33 | 6 |
| production actions vouched | 0 | **0** |

The six still asked about are the three production actions — correctly — and three reads of
paths outside the repository, which this deliberately does not cover.

### Why a predicate and not a longer list

`make test` was vouched and `ruff check src/` was not, so the founder went back to writing
paragraphs into `autoMode.allow` describing which tree the session owns and what this
project's checks are. Both are things the plugin computes on every hook call. Prefix rules
cannot see inside `cd backend && ruff check && pytest -q`; the classifier can parse it but
does not know which tree this session owns. The plugin is the only layer with both.

Now vouched, by parse:

- **Reads that change nothing** — `git log/diff/status/show/rev-parse/ls-files/blame`,
  `cat/head/tail/grep/wc` over paths inside this tree.
- **This project's checks in any spelling** — pytest, ruff, mypy, tsc, jest, eslint, go
  test, cargo test, `npm run lint`, `make <check-target>`, `python -m pytest`, `bash -n`.
- **Every segment of a compound command**, each judged alone.
- **Writes and commits in the tree the session occupies** — not only trees this plugin
  provisioned. A worktree the founder made by hand counts.

### Three rules keep a predicate from becoming a bypass

- **Whitelist, never blacklist.** A program not named is not vouched for, so production is
  out by construction and every new surface arrives silent rather than approved.
- **The line, whole.** No env assignment stripped, no wrapper unwrapped, no `$(…)`, no
  backtick, no redirection. `GIT_PAGER='sh -c …' git log` is not a read; `git -c
  core.pager=… log` is not a read; `cat x > /etc/cron.d/y` is not a read.
- **One unqualified segment ends the line**, because `allow_tool` approves the line and
  there is no half of it to approve.

`bundle exec` and `uv run` are judged by the command they carry, `git commit --no-verify`
is refused a vouch by the plugin whose central claim is that a finish needs evidence, and
`go test github.com/…` is somebody else's code over the network rather than this project's.

### The rule is published, not only applied

`claude-bp status` gained a `VOUCHED FOR` section listing what is waved through in this
repository and what is not. A rule the founder can only discover by noticing which prompts
stopped appearing is one they will reverse-engineer into a hand-written paragraph — which
is how this issue started (#82).

### A second ledger is refused while it is still one file (#103)

The registry check ran at SessionStart and nowhere else, so it could only ever report
documents that already existed. A session that **created** one mid-session was told
nothing: the duplicate was written, wired into three entry points and committed across two
commits before a merge conflict with another session's migration made it visible. The
founder had asked for a TODO system "while the plugin does not support it", and neither of
them noticed that it does.

Writing a task registry beside a populated ledger is now refused at write time, naming
both ways forward: `claude-bp-plan add` to put the work where the sessions read it, or
`adopt --ignore <file>` if the document is the founder's to curate.

Narrow on purpose, because a false refusal costs a document somebody meant to write: only
when the ledger already holds tasks, only for a file that does not exist yet — so
migrating an existing registry is never refused — never the ledger's own task documents,
never a pull-request template, and never a document already declared curated.

That last escape did not work when it was written: `adopt --ignore` refused a path that was
not in the tree, and the file does not exist precisely because the gate just refused it.
It now records the decision and says the file is not there, which is how `park` settled the
same question.

### Tasks can say how they relate to each other (#104)

A research session produces work that is not independent — B is wrong until A lands, or
two changes individually swing the result the wrong way and only mean something shipped
together. None of it was expressible, so it went into a markdown section and was hoped to
be read, which is the failure the ledger exists to end, one level up.

```
claude-bp-plan add "score zero for prohibited only" --after 0035
claude-bp-plan park "recolour the ingredient"       --with 0033
```

```
NEXT
  0001  fix the prohibited-substance flag
  0002  score zero only for prohibited substances  [after 0001]
  0003  recolour the ingredient  [with 0004]

4 next (3 ready to start) · 0 in flight · 0 paused · 0 done
```

`claim` says when an earlier task has not landed rather than proceeding silently, and says
it without refusing: starting ahead of the order is sometimes right, and starting ahead of
it *without knowing* is what cost a measurement that could no longer be taken.

`add` also gained `--paths`, `--done-when`, `--after` and `--with`. Nothing had marked it
as the impoverished half of the pair, so thirteen tasks were filed with it and their files
backfilled by hand; a bare `add` now points at `park` once, while the difference is still
cheap to fix.

Two carry paths were fixed along the way. A state transition dropped the new relations —
every field ever added to this model has been dropped by a move at least once — and the
reclaim path rewrote a crashed session's task from its title alone, discarding its files,
its finish condition and its order at the moment the next session has least context.

### The board is now binding, not advisory

Two gaps, both about the board's central claim — that it says what is in flight.

**Work that changed files while nothing on the board says so is refused at the finish.**
`pre-tool`, `evidence-gate` and `session-start` did not call `plan` even once: a session
could rewrite the importer for three hours and appear, to every sibling, to be doing
nothing at all. The Stop gate now demands the work be on the board, alongside scope drift
and the evidence demand — satisfied once per session with the command the refusal names,
then never seen again. `require_task` in config turns it off.

**A task nobody is working on goes back to the queue.** `reap` covered the session that
DIED; nothing covered the commoner case — a live chat that claimed 0007, moved on, and
left it reading `doing` on every board for the rest of the week. `plan.sweep_idle` runs at
SessionStart before the board is rendered: back to `next`, carrying a line saying what
happened, after `task_idle_hours` (default 24) untouched. Not to `paused`, because paused
means waiting on something nameable and this is waiting on nobody. A session still editing
the task's own files keeps it however long it takes — reclaiming work mid-change is worse
than the stale row it was meant to fix.

The demand exposed a defect in the command it names. `claude-bp-plan claim` stamped
`cli-<branch>` as the owner, so a task claimed from inside a session belonged to somebody
the registry had never heard of: the board said "claimed by cli-main, which has no record
— reclaimable" for work a live chat was doing, and the new demand could not have been
cleared by its own instruction. Identity is `(harness id, worktree)` in the CLI too now,
composed by one shared function instead of two that disagreed.

### shellcmd.segments

`commands()` strips `FOO=bar` and `timeout 30` to find the program a gate should judge.
That is right for a refusal and backwards for a vouch: it hands back the approvable half
and discards the half that runs. `segments()` returns the line as written, and the vouch
declines whatever it cannot account for.

## v1.11.0

Three refusals that were the plugin arguing with itself, and one prompt it caused.

### A lease survived the worktree it was taken in (#100)

A branch merged, its worktree removed, the same chat continuing from a fresh tree — and
the files it had just edited were locked against it for the rest of the TTL, by a message
saying another session was editing them right now. The tree those files lived in no longer
existed.

`reap` already releases the leases of a session whose worktree git no longer lists. It runs
at SessionStart, and **entering a worktree fires no SessionStart**: identity is (harness id,
worktree), so one chat moving to a fresh tree becomes a new session with no lifecycle event
in between. Nothing reaped the record it left behind.

The lease table now asks the registry the same question every other reader asks — `is_live`,
which weighs pid, heartbeat AND worktree — instead of reading a pid on its own. A holder
with no record at all still falls back to the pid and the TTL, because a lease whose session
was deleted and not yet re-adopted is not a path to hand over.

### `adopt --ignore` was contradicted by the next command (#98)

`--ignore` said a document would not be raised again; `--check` raised it in the next breath
with a non-zero exit, and every sibling worktree went on counting it. The record was being
written the whole time — `--check` had simply never read it, and the decision lived in one
checkout's Tier A in a product whose premise is three to eight of them.

- `--check` honours the decision, and names the checkout that actually holds it.
- The decision is read across sibling worktrees, the same way `plan.load_all` reads tasks.
- `--ignore` on a path that is not there is refused instead of answered with the same
  sentence a real registry gets.

### The plugin stopped interrogating its own instructions (#99)

Measured on a real machine over three days: 35 classifier prompts, three of them worth
asking about. `EnterWorktree` was already vouched for; the CLI spelling of the same move
was not, nor was the suite the evidence gate refuses a finish without.

`pre-tool` now returns `allow` — **after every one of its own gates has spoken, never
before** — for `git worktree add/remove/list`, for the detected test command exactly as
detected, and for writes inside a tree this plugin provisioned for this session. One
command it cannot name takes the whole line with it, an unparseable line vouches for
nothing, and production stays where it was: ssh, force pushes and store submissions reach
the permission layer untouched.

### `git worktree list` was refused as a command that destroys work

`worktree` was in the tree-verb set whole, for the sake of `remove`. Asking where the other
sessions are, from anywhere but the tree you were standing in, came back refused for
discarding uncommitted work — citing reset, clean and stash, none of which it was.

## v1.10.0

A task now says whether a chat is on it, what would finish it, and what is stopping it.

### Is anyone working on this right now — derived, not stored

The board printed the owner's session id and nothing about it, so a task a chat is editing
this minute and one abandoned by a crashed session three days ago read identically.

Activity is **derived from the session registry on every read**, never written to the task
file. A stored "in progress" flag is set by a session that then crashes and stays true
forever — which is precisely the case the reader needs it for. Three answers now:

```
IN FLIGHT:
  - 0007 rework the importer [active in 65a7313b, seen 40s ago]
  - 0009 the kuper backfill  [held by 1f2c9a04, which is gone — reclaimable]
```

There is a test asserting the word never reaches the file, because a file that can carry it
can carry it wrongly.

### Paused is its own state, and must say what would lift it

`next` means pick me up. The same task waiting on a schema decision, a credential or
somebody else's merge says the opposite, and conflating them sends session after session at
work that cannot move.

```
claude-bp-plan pause 0007 --blocker "waiting on the schema decision in #41"
claude-bp-plan resume 0007
```

The blocker is required, on the same grounds a handoff is: a pause nobody can lift is a
task that has quietly left the ledger.

### A task can learn things while it waits

`claude-bp-plan update <id> --note … --paths … --done-when …`. Before this the only ways to
record what a task had learned were to park a second one, which splits the identity, or to
edit the file by hand, which the worktree gate refuses from the main checkout.

### Done when

`done_when` is the missing half of decision 0002 at task level: without it a model closes a
task on its own judgement, which is the assertion this project refuses everywhere else. It
leads the handoff view, above the prose, and survives every transition — a move that forgot
the files and the finish condition would hand the next session exactly the thin task the
ledger exists to prevent.


## v1.9.1

### Progress is not a repeat (#95)

Five sequential edits to five different regions of one module are ordinary work, and they
shared a signature — so the fifth was refused as "run 4 times in a row with nothing in
between". The detector wanted to tell a retry from progress and was not drawing that line:
it keyed on tool and path and left out the ANCHOR, which is the part that says *which
region* an edit names. A retry repeats its `old_string`; a distinct edit does not.

A Bash command is hashed whole now. Truncating at 160 characters made four heredocs writing
four different files identical, because the boilerplate that opens a heredoc is — so
probing for the cause of one block was itself blocked.

The replacement text stays out, deliberately, which is what the truncation was for: a retry
with a one-character change must not read as progress.

### A refusal that cannot be located has no exit (#95)

A write was refused for "what looks like a credential". The founder deleted the two lines
they suspected, the write was refused again, and nothing told them what had actually
matched — so the file could not be written by any route, and the only way out was to stop
using the gate.

Their diagnosis was wrong, which is the point: `SALT_EXTREME = 15.0` and
`skip_special_tokens=True` do not fire, and never did. Nothing said so.

The refusal now names the line and a **scrubbed** excerpt. Scrubbed because printing the
matched value to prove a value was matched would put it in the transcript, which is the
thing being prevented.



## v1.9.0

### The worktree prompt is the tool's own, and a hook cannot close it (#91)

The plugin tells the agent that entering a worktree needs no permission. The agent obeys.
Claude Code then asks the founder anyway, one layer below the instruction.

The obvious fix does not work, and it is worth recording why rather than shipping it and
finding out. `EnterWorktree.checkPermissions` returns `allow` for no path and for a
Claude-managed worktree under `.claude/worktrees/`, and for everything else returns:

```
{behavior: "ask", decisionReason: {type: "safetyCheck", reason: "permission-root relocation…"}}
```

A safety-check `ask` **overrides a hook's allow** by design — the hook approves, the
pipeline runs anyway, the founder is asked. The plugin's worktrees are siblings of the
repository, so they are never "managed" and always take that branch.

So the plugin says the line that actually ends it, and **stops saying it once it has been
acted on**: it reads `permissions.allow` in the founder's own settings and goes quiet when
`EnterWorktree` is there. Advice that keeps appearing after it has been followed is advice
the founder learns to scroll past.

Not done: moving provisioned worktrees under `.claude/worktrees/` to get the managed
`allow`. It removes the prompt outright, and it also puts a worktree inside the working
tree, which this plugin has a test forbidding — `?? .claude/` in every `git status`. That
is a founder-visible trade, not a bug fix, and it is theirs to make.

### Attempts can be retired (#92)

`claude-bp-attempt drop <id>`. Every other layer here could already be retired — decisions,
curated documents, review findings, worktrees. Attempts were the one write-only ledger, and
in the reporting repository both entries described failures that never happened: filed by
the scope-drift defect closed in #71, then carried into ALREADY TRIED on every session
start, warning about things nobody had failed at.

Done in-process rather than through a tool call, which sidesteps the second half of the
report: the files are untracked and live in the main checkout, where the worktree gate
refused the deletion and offered a tree that could not hold them.

### A file that exists and is untracked has nowhere else to go either

#68 established that a path git IGNORES has no second tree and no merge that could carry a
change to it. The same dead end is reached from the untracked side: the file is here, no
commit holds it, so nothing can carry its deletion across.

A path that does not exist yet is still refused, and deliberately — creating a file is
carryable in the ordinary way, and getting this loose would open every cross-tree write.


## v1.8.3

Issue #89. A session was refused access to its own former worktree — by itself, with the
refusal telling it to go ask the owner, who was the reader.

### Why two records exist at all

Session identity is `(harness id, worktree)`, and deliberately so: four concurrent
`claude -p` children were once found sharing one `CLAUDE_CODE_SESSION_ID` and collapsing
into a single incoherent record. The tree is part of the identity because it has to be.

The consequence nobody had followed through is that **one chat working in two trees leaves
two live records**, both naming the same running process. Every rule asking "is somebody
standing in that tree" then answered yes about the session doing the asking, and occupancy
could never be released by moving: a session that used a scratch worktree once held it
against itself for the rest of its life.

### The identity that unites them is the process

Not the id, which is per tree by design, and not anything looser, which would hide the real
sibling the per-tree identity was introduced to surface. The guard now skips records
carrying the asking session's own pid, read from its own registry entry rather than
re-resolved — the two must be the same number, and reading it is what makes the rule
testable at all.

Only a pid resolved to the CLI itself counts. An unresolved one is some ancestor that real
siblings genuinely share.

### On the report's own suggestion

It proposed passing `exclude=<session id>`, which is where I started. It does not close
this: the two records hold *different* ids by construction, so excluding one leaves the
other. Worth recording because the diagnosis was right and the remedy was one level off —
the same shape as the cascade the last four releases were.


## v1.8.2

Issue #87. v1.8.0 added green-run recording to **two of the pre-push hook's three tiers**,
and missed the one that actually fires for most projects.

The template has two literal tiers; the middle one is generated at install time, and that
is the tier a project reaches when it has a detected runner and no `check:` target. It
still ended in `exec`, which replaces the shell — harmless while passing or failing was the
hook's only job, and silently fatal the moment it had a second one. A push ran 2299 tests
and the merge gate still said no run had been observed.

The tier runs its command and records, like the other two.

### The coverage was the real defect

The test written for v1.8.0 exercised the `check:` tier — the one that already worked. It
was green and it proved nothing about the path the reporter was on, which their own issue
had described exactly.

There is now **one test per tier** rather than one per fix, enumerated so a tier cannot be
added without one, and it was verified by reverting the fix and watching it fail. A test
that has not been seen to fail is a test that has not been seen.


## v1.8.1

Issue #85, reported against v1.8.0 within the hour and correct: **the fix that just
shipped could not reach the repositories that needed it.**

`claude-bp-ci local` calls `install()`, which short-circuited on the hook merely EXISTING.
`ensure()` has rewritten a stale hook since #33 — "the hook now carries the version that
wrote it and is rewritten in place when that is older, only ever over our own file" — and
`install()` predates that. So the one command whose entire purpose is running the checks
locally was the one that declined to update the checks, and the only upgrade path left was
a session restart.

That matters for what a stale hook silently does in between. Across `1.0.x` the body
changed several times, including a release where a project *with* a suite pushed with
nothing run. A founder who runs this after an upgrade reasonably believes they now have the
shipped gate; they had whatever their last session start wrote.

`install()` now refreshes a hook an older plugin wrote, and says which versions:
`pre-push hook updated 1.6.0 -> 1.8.1` rather than `already installed`. It is not routed
through `ensure()`, which honours the opt-out — asking for the hook back is consent, and
`install()` clears the decline for exactly that reason.

Unchanged, and tested so it stays that way: a hook this plugin did not write is still
displaced and chained, never overwritten.


## v1.8.0

Issue #83, and the sharpest shape yet: **the gate asked for evidence the only session able
to merge was structurally unable to produce.**

v1.7.0 made the merge gate judge the pull request's head instead of the session's tree, and
four blockers collapsed to one. That one was `no test run has ever been observed on <head>`
— and it could not be cleared. `record_green` was reachable only from the Stop gate, which
writes for the branch of the tree the *session* occupies. The session that merges stands in
the main checkout, by this plugin's own design, because a merge is not a write to a working
tree.

So a suite run inside the branch's own worktree counted for nothing. And so did the run
**this plugin performs itself** on every push: the pre-push hook ran `make test` in that
worktree, saw it pass, let the push through, and recorded nothing. Two thousand two hundred
and ninety-nine passing tests, observed twice in the right tree and once by the gate's own
hook, all discarded.

### What changed

The pre-push hook records the run it just watched pass. That is evidence by the same
standard the Stop gate uses (decision 0004): the plugin ran the project's declared command
and saw the exit code. It is not a new mechanism, a new trust assumption, or a new cost —
the run was already happening on every push, and only the bookkeeping was missing.

The recorder is baked with absolute paths, because a git hook runs with a stripped
environment and cannot rely on `claude-bp-ci` being on PATH — the same reason the test
command is baked rather than resolved. Its failure is swallowed: a push whose checks passed
must never be refused because the bookkeeping did not land. And it sits *after* the exit
code check, so a red run records nothing, which is the half worth a test of its own.


## v1.7.0

Three reports, and the theme is **a rule that only exists at the moment of refusal**.

### The worktree rule is now standing context (#81)

`EnterWorktree` refuses to act on its own judgement — its own description says to use it
ONLY when instructed by the user or by project instructions in CLAUDE.md or memory, and
never when "worktree" is absent from them. This plugin's requirement lived exclusively in
the pre-tool refusal, which arrives *after* a write is blocked and does not persist.

So the agent read "do not ask, just move" at the moment of failure and began the next task
with no standing instruction: asking the founder again, or editing the main checkout and
being refused again. **Forty-two refusals across four transcripts of one day**, each
provisioning a branch nobody asked for.

The rule is now published at SessionStart, naming `EnterWorktree` and the path, because
that tool's own gate is what has to be satisfied. Empty for a session already in a worktree
and for a repository that has switched the rule off — which together are the steady state.

**One tree per session, whatever the task says now.** The name was derived from the task
statement, and the task statement is re-captured on every substantive message, so each new
instruction bought another tree and another branch named after a slug of it.

**And entering a tree that does not exist yet is approved.** Claude Code creates its own
worktrees under `.claude/worktrees`; requiring the path to be an existing working tree left
the creating call unapproved, so the founder was asked to authorise the move this gate had
just ordered.

### The ledger recorded the session's branch, not the pull request's (#79)

The one session that coordinates — reading pull requests, merging, releasing — sits in the
main checkout, which is what the worktree rule leaves it doing, because a merge is not a
write to a working tree. Every pull request it opened was filed as being ON the base
branch. "No commits on top of main" is then not strict but *unsatisfiable*: a branch cannot
gain commits over itself.

The head is now taken from where it actually is — the structured tool's `head`, `gh`'s
`--head`, or the branch of the tree a `cd` moves to. And a record whose head equals its base
is treated as misfiled rather than as a reason to refuse forever.

This was the root cause under #74, which v1.6.0 fixed one level too high.

### Findings expire when their rule does (#80)

Fixing a detector did not clear what the broken detector filed. The `sql-interpolation`
corrected in v1.6.0 was still counted ten sightings later, over code the current rule reads
as clean, and it kept the merge gate refusing.

A finding is a claim about code as it stands, so it is now re-asked before it is counted —
one regex over one file — and retires itself when its rule no longer fires. Conservative in
one direction only: an unknown detector, an unreadable file, or one path where the rule
still fires all keep the finding.

The review rules moved into a module to make that possible, which is also what lets them be
tested directly rather than through the hook.

**`url-credentials` no longer fires on documentation.** A comment naming the shape of a
connection string — the words for user and password, not values — was reported as a secret,
while the line under it read the value from the environment, which is the practice the rule
exists to encourage. Placeholder words are recognised as placeholders, in English and in
Russian, because a comment is written in the language of whoever wrote it.

### Found while looking, not reported

The plugin watched `~/.claude/CLAUDE.md` and every rival tool's instruction file, and not
**the project's own CLAUDE.md** — the one file here that is always legitimate and most
likely to grow. It is now watched too, with a threshold that means something and a remedy
of trimming rather than excluding, because it is not a competitor.


## v1.6.0

Four reports, **one shape: the gate judged a proxy instead of the thing.** Where the
session stands instead of who a write could hurt (#68); the tree it occupies instead of
the pull request being merged (#74); the shape of a string instead of whether it is unsafe
(#75); a substring of the command line instead of the command (#76).

Each was also a closed loop — the refusal blocked the one action that would have resolved
it. That is the property worth naming, because it is what turns a false positive from an
annoyance into a dead end.

### Reading is not doing (#76)

`echo` of the merge invocation was refused as a merge. So was `grep` for it in
documentation, and a script whose JSON payload contained it — which is how the tool for
investigating this gate became blocked by this gate.

Gates now decide on the parsed command: the program being run and its subcommand, never a
substring of the line. Quoted text is an argument, not an action. A line the tokeniser
cannot read falls back to the old match, so a command crafted to break parsing does not
become one that walks past.

**The same shape one gate over, unreported:** `PRODUCTION_DEPLOY` matched `--prod` anywhere
in the line, so `echo "deploy with --production"` was a production deploy. Found by looking
for the shape rather than by waiting for the report.

### A path git ignores has nowhere else to go (#68, reopened)

The first fix reached only the cross-tree rule. A session standing IN the main checkout met
the `require_worktree` rule instead — same dead end, same unreachable remedy, and the config
file that would switch the guard off is itself in the main checkout, so neither exit could
be taken from a session. Three worktrees were provisioned as side effects of the refusals,
and the retired production SSH key it was trying to delete stayed on disk.

Ignored paths are now exempt from the worktree and trunk rules too, and the refusal no
longer provisions a tree nobody can use.

### A merge is not a write to a working tree (#74)

A session in a main checkout could never merge. Every reason named the wrong subject: "no
commits on top of main" measured on a checkout not supposed to carry any, an UNVERIFIED
finish belonging to another session's task hours earlier, findings in files the pull
request never touched.

The merge gate now resolves against the pull request's head — commits over its base, its
own green run, its own unverified finishes, findings intersected with its own diff. The two
checks that are genuinely about a working tree rather than a branch are not asked of a tree
the pull request has nothing to do with.

### A reviewer that flags the safe form teaches you to ignore it (#75)

`sql-interpolation` fired on a psycopg placeholder with its parameter binding — the form
people are told to use *instead of* interpolation. Interpolation now means what it says: an
f-string with a placeholder, or a literal handed to `%` or `+`. A literal followed by a
comma is a parameter binding.

`url-credentials` fired on a development default pointing at localhost, with nothing to
leak and nothing to rotate — and refused the bug report about itself, twice, the second
time with every component replaced by a placeholder. A local host plus a user equal to its
password is now recognised as the development default it is.

**And a finding can be ruled out.** `claude-bp dismiss <detector> <path>` records the
judgement in Tier A, committed, keyed on detector and path rather than on an item id that a
new review replaces. Before this the only exits from a false positive were rewriting
correct code or switching the gate off.


## v1.5.1

Issue #71, and the same root as the two before it: **measured from the wrong point.**

`git pull --ff-only` moved a local trunk past eighteen commits other sessions had already
merged, and the stop gate reported all 41 of their files as this session's scope drift.
The session had touched eight files, none of them on the list.

The advice is what makes it serious. "Revert what is out of scope", followed literally
here, means rewinding other people's merged work — a gate whose remedy is destructive on
its own false positive is worse than no gate. And any session that syncs with main before
finishing trips it, which this project's own workflow requires.

Scope is now measured from the merge base with the **remote** trunk when upstream has
moved past the session's baseline. Work arrives from other sessions by being pushed and
pulled, so `origin/<trunk>` is what "somebody else's, already merged" means.

The remote half is load-bearing and was found by the suite, not by reading. Measuring
against the LOCAL trunk erases the session's own work — `merge-base(main, HEAD)` is HEAD
for a session working on main, so the diff came back empty and every gate reading it
stopped firing. The escalation-ceiling tests went from 2 blocks to 0 and said so.


## v1.5.0

Three reports, one shape: **a gate refusing on a question next to the one worth asking.**

### The guard asked "is this tree mine" (#67, #68)

It should ask "would anyone lose work". A worktree made by hand — which is what this
project's own convention tells people to do — is never in the provisioned registry, so it
was a stranger forever. The session owning a branch could not run a git command in that
branch's tree, ran the suite in a throwaway clone instead, and was then refused the merge
for having no observed run: each gate's exit blocked by the other, no legitimate move left.

Sibling worktrees are now refused only while a live session is standing in them. The data
was already loaded for the board, and the sweep already reasons this way when it removes
unused trees — a tree safe to delete is a tree safe to write in.

The main checkout stays guarded whoever is or is not in it. Under this gate nobody is
*supposed* to be there, so occupancy would exempt it permanently, and its tracked files
belong to every branch rather than to whoever happens to be standing there.

**A path git cannot carry has no other tree.** "Make the change in your own tree and merge
it" is not a remedy for a file git ignores: it does not exist in the other tree and no
commit will move it. Both exits led back to each other, and a session that had just
rotated a production SSH key could not delete the retired one. Ignored paths are now let
through — *ignored*, not merely untracked, because a new file git would happily track is
carryable the ordinary way and getting that distinction wrong in the loose direction would
have opened every write into another session's tree.

### The merge gate counted findings from files the pull request never touched (#69)

The workflow *requires* `git merge origin/main` before merging, and that import carried
every open finding in main onto the branch. A pull request of eight markdown files was
refused over SQL interpolation in a Python module it never touched — and the longer main
got, the more a branch inherited, so syncing with main could never go green.

Findings are now matched against the pull request's own diff from the merge base. When git
cannot answer, every finding is kept: losing a real one is worse than repeating a stale one.

### "No test run has ever been observed on this branch" — while it had (#69)

The green record sat in the worktree's own Tier A, so a run observed in the branch's tree
was invisible from anywhere else in the same clone. It also carried no branch test at all,
so a run on one branch answered for every other — the same defect `_unverified_here` was
fixed for, still open here in the permissive direction.

It moves to the git common dir, one file per branch: shared by every worktree of the clone,
and still dying with the clone, which is what keeps it evidence rather than an assertion
that could be committed and pulled onto a machine where nothing ran. The old location is
still read for one release, with its branch checked.


## v1.4.0

Issue #66, and the worst kind of failure this project can have: **every signal said the
work was safe while it was one command from gone.**

Thirty tasks were migrated into the ledger. `park` printed thirty ids, `list` showed all
thirty, `adopt --check` reported `0 left`. An ignore rule covering
`.claude/claude-bestpractice/` meant git could see none of them — so the ledger lived
inside one working tree, and `git worktree remove` would have taken it.

Nothing was looking, because every command asks the filesystem and the filesystem was
fine. Only git disagreed.

### What the plugin now does

`git check-ignore` against Tier A, and say so in the three places it matters: on the board
every session, on stderr at the moment `park` writes, and as a doctor check that plants the
rule and proves the report fires.

`park` no longer prints "pick it up in another session" when that is false. The file is
still written and the exit code is still zero — a caller that read failure would park the
same task twice — but the promise is withdrawn and replaced with what actually happened.

### What it does not do

It does not edit the ignore rule. The plugin has never written one, in any released
version — searched across the whole history — so the rule belongs to the founder or to
another tool, and rewriting somebody's ignore file on the strength of a guess about why it
is there is not a repair.

### The probe is a path that cannot exist

`git check-ignore` reports nothing for a path already in the index, because a tracked file
is not subject to exclude rules. Probing the directory, or any real task file, therefore
answers "visible" as soon as one file inside has been committed — a false all-clear in
precisely the case that matters most, a repository that was healthy once and has been
hidden since. Checked against git rather than reasoned about, and the test that pins it
would have failed on the obvious implementation.

### The migration line names a command (#65)

`adopt` on its own was a count repeated every session with nothing that starts anything —
one repository carried the same 66 items indefinitely with every gate green. The line now
names the next action the way the worktree refusal names the destination, and names the
way out as well:

```
31 open item(s) in 2 checkbox document(s) tracked outside the work ledger —
`claude-bp-plan adopt --brief docs/pre-release-todo.md` to migrate,
`adopt --ignore <paths>` if a document is curated and stays put
```

Both exits, deliberately. A signal a repository can never discharge is one it learns to
scroll past, which costs the signals that matter.


## v1.3.3

Issue #63. `adopt` raised `.github/pull_request_template.md` as "3 open item(s) not in the
ledger". Its checkboxes are a **form**, ticked in the pull request body on GitHub and never
in the file — so the count can never fall, no migration can change it, and it surfaces on
every run forever.

GitHub's template paths are now skipped the way `.claude/` already is: every location it
reads a template from, in the spellings it accepts.

Worth saying plainly, because this feature has retracted two conventions already: these
paths are **GitHub's own and documented**, not a guess about how somebody might name a
file. Everything else under `.github/` stays in scope — a release checklist there is real
work.

### `--ignore` takes several at once

A repository that has kept its registries by hand has more than one of them, and five
invocations to say one thing is a tax on the decision rather than a record of it:

```
claude-bp-plan adopt --ignore docs/pre-release-todo.md,docs/store-listing.md
```


## v1.3.2

Issue #61, and the sharpest catch of the series: v1.3.1 added the "checkbox lists are the
only shape I recognise" disclaimer **only on the path where nothing was found** — which is
the path where it matters least.

A repository with no checkbox document at all is one where nobody is mid-task; the reader
is unlikely to act on the message. The **mixed** repository is where it is believed,
because a one-item list reads as a result rather than as an absence:

```
work tracked outside the ledger:

  docs/pre-release-todo.md  —  25 open item(s) not in the ledger
```

Not a word that a second registry sits beside it, unreadable. That is the exact reading
that produced the field report v1.3.1 had to correct — the reporter saw a one-item list,
saw their primary registry absent, and concluded the omission was deliberate. The fix
printed the honest sentence in the one place that reading could not happen.

The caveat is now one shared constant printed on **both** paths, so they cannot drift.

### The report said this was the last such place. It was not.

`migrate.line` — the line injected into **every** session, and therefore read far more
often than the command — had the same defect: `28 open item(s) in 2 document(s) tracked
outside the work ledger` presents as complete. It now names its own scope in the words it
was already spending, rather than paying for a second sentence against a 400-token budget:

```
28 open item(s) in 2 checkbox document(s) tracked outside the work ledger —
`claude-bp-plan adopt` for what to do about it, including what it cannot see
```

Two tests of my own were pinned to the exact wording and broke on this edit. They now
assert against the constant, because a test that breaks on a rephrasing teaches nothing
when it does.


## v1.3.1

v1.3.0 replaced one invented convention with another, and the field report that confirmed
it working contains the proof — offered generously, as if it were correct behaviour:

> «А наш `docs/TODO.md` не поднят, и это правильно: в нём ноль чекбоксов — он устроен как
> реестр с ID и статусами, а не как список галочек.»

It is not correct. That document is the repository's **primary** registry, created
deliberately so decided-but-unbuilt work stops evaporating. It tracks real work and the
plugin cannot see it — because v1.2.0 quietly expected a filename, and v1.3.0 quietly
expected a checkbox. Same mistake, one layer down.

### The part that actually had to be fixed

Missing a document is forgivable. **Announcing that nothing was missed is not**:

```
$ claude-bp-plan adopt
nothing tracked outside the ledger        ← with two planned items in docs/TODO.md
```

That is a claim about the repository, and it was false. It is the quiet failure this whole
project is written against — a dead system looking exactly like a quiet one — committed by
the thing that warns about it. It now names what it looked for and admits the rest is
invisible:

```
no documents found tracking work in checkbox lists (`- [ ] …`).
That is the only shape this recognises — a registry in any other form is
invisible to it. Point it at one directly:
  claude-bp-plan adopt --brief <file>
```

The escape hatch did not work either. `--brief` on such a document printed "tracks 0 open
item(s)", no items, and then "For each item NOT yet in the ledger…" — instructions for an
empty list. It now says it cannot enumerate the format, reports the one thing it does know
(how many tasks name the document as their source), and hands the reading to the session.

`--check` no longer reports "0 left" for a format it cannot read. A count nobody can stand
behind is a green light nobody earned.

### What was deliberately not done

A third detection shape was not added. Guessing at markdown tables, or at status
vocabulary like `planned` / `todo`, would be the same mistake a third time — and #51 is
already the record of what vocabulary guessing costs. Detection stays best-effort and says
so; the founder points at anything it missed.


## v1.3.0

v1.2.0 looked for work outside the ledger by matching filenames, and a field report showed
that missing an entire real setup:

| the document | why it was missed |
|---|---|
| `docs/TODO.md` — a deliberate registry, PR #460 | bare `TODO.md` excluded on purpose |
| `docs/pre-release-todo.md` — 26 checkboxes | hyphen in the wrong place |
| `.claude/commands/todo.md` | whole directory skipped |

Three documents tracking real work, none matching the `TODO-<name>.md` shape the plugin
was quietly expecting. **Nobody had agreed to that convention.**

### Found by what is inside, not by what it is called

A registry does not announce itself in its filename, but it does in its contents: a list
of checkboxes. Every markdown style counts — `-`, `*`, `+`, `1.`, `2)` — finished items do
not, and two items is the floor, because prose containing one stray checkbox is prose.

### Delegated to the agent, and then counted

Prose cannot be turned into a handoff by a regular expression, and the plugin does not run
a model. A session can read the document; the plugin cannot. So it hands the job over:

```
$ claude-bp-plan adopt --brief docs/TODO.md
docs/TODO.md tracks 3 open item(s); 0 of them are in the ledger.

  - перемерить лимит MegaMarket
  - переписать скоринг словаря
  - выкатить OTA-политику

For each item NOT yet in the ledger, read enough of the repository to fill in a
real handoff, then run:

  claude-bp-plan park "<title>" --paths <files> --note "<...>" --source docs/TODO.md

`park` refuses a title with no files and no substance, so a thin one will not land.
Run `claude-bp-plan adopt --check docs/TODO.md` when you are done: it counts what is
left rather than taking your word for it.
```

**That last line is what makes this delegation rather than persuasion**, which the product
constraints forbid. The plugin does not read the prose or judge the result — it counts
what the document tracks, counts what the ledger holds *from that document*, and the gap
is a number. `--check` exits non-zero while anything is left:

```
$ claude-bp-plan adopt --check docs/TODO.md
docs/TODO.md: 3 open item(s), 1 in the ledger, 2 left        # exit 1
```

An agent that says it migrated a registry and left twenty items behind is contradicted by
arithmetic, not by opinion. That is decision 0002 — evidence, never assertion — applied to
migration.

### A curated registry can be left alone for good

`claude-bp-plan adopt --ignore docs/TODO.md` records the decision in Tier A, and the file
stops being raised. A warning nothing can clear is one the founder learns to scroll past,
which costs the warnings that matter.

Nothing is moved on its own. Scratch notes the plugin's own absence caused are still
imported mechanically; documents are named, counted, and left where they are.

### Fixed on the way

The board line dropped scratch TODO files entirely once it started counting checkbox
items — they are prose and have none. Caught by its own test. It now reports both, and
counts **items** rather than files: "2 documents" says nothing about what is at stake,
"28 open items in 2 documents" decides whether it is worth a turn.


## v1.2.0

Parking a task for a session that has not happened yet, and taking over the workaround
that existed because the ledger could not.

### A TODO is a handoff, and a handoff has a bar

The scene: a chat with more work in it than belongs in one chat, and the founder saying
"leave that for another session". Until now the honest answer was a markdown file somebody
invented on the spot — `docs/scoring/TODO-dictionary-realign.md` — which is a **second task
system** in a repository that already had one, with nothing keeping the two honest.

The work ledger already had the right bones: one file per task, lifecycle in the directory,
claims released when a session dies. It was missing the three things a handoff needs.

`claude-bp-plan park` refuses anything that is not one:

```
$ claude-bp-plan park "Пересобрать словарь" --note "потом доделать"
not a handoff somebody else could pick up:
  - no files named — the next session has nowhere to start
  - the note is under 80 characters — say what is already known, what was ruled out,
    and where it stands
```

A parked task is read by a session that was not in the room. It has the title and nothing
else, so a thin one costs its reader the entire rediscovery the parking session was trying
to save. Refusing is the same trade the evidence gate makes: a moment now against an hour
later.

`claude-bp-plan show 0007` hands the next session everything in one read — the files, the
reasoning, what was already ruled out, the branch it was parked from.

**Deliberately not on the board.** The board is injected into every session and pays for
itself each time; a full handoff is wanted by exactly one session, the one picking it up.
Putting it in front of the other seven is how a context budget dies. The board carries the
title; the detail is one command away.

### An upgrade repairs what it finds, and takes over what it caused

New in `migrate.py`, and the third of these is the one nobody does:

- **Old state keeps loading.** A field added today is absent in everything written before
  it, and absent has to read as a default rather than a parse failure.
- **Broken state is repaired rather than stepped around.** A half-written JSON file under
  `.claude/` survives every upgrade — each reader catches its own decode error and carries
  on with a default, so nothing breaks loudly and nothing is ever fixed. It is now set
  aside as `.broken`, with the original kept, because deleting a founder's file to fix a
  parse error is not a trade this plugin gets to make.
- **A workaround the plugin caused is taken over once the plugin grows the feature.**
  Hand-written `TODO-*.md` files are found, surfaced on the board, and adopted by
  `claude-bp-plan adopt`: the text becomes a task, the files the note *actually* mentions
  become its `paths` (only the ones that resolve — prose is full of things that look like
  filenames), and the original is rewritten to a pointer at the task. Not deleted: every
  link to it still resolves and git keeps the text.

A bare `TODO.md` is left alone. That is usually a document a project maintains on purpose,
and adopting it would be taking over something that was never a workaround — the hyphen is
the whole distinction.

Repairs run themselves on session start. **Adoption does not.** It rewrites files in the
founder's repository, and a plugin that edits `docs/` on its own initiative during an
upgrade is one nobody installs twice.

### Two defects found by running it

`adopt` was not idempotent: a second run adopted its own pointer, filed a task whose body
was the pointer text, and left a fresh pointer for the third — one task per invocation,
forever. Exactly the pollution class the last four releases have been about.

The migration ledger was written to the working tree, dirtying `git status` on every
session start. An existing test caught it, because a previous version of this plugin did
the same thing with the stage marker. It lives in the git common dir now, which is what
decision 0001 says about bookkeeping that describes a clone rather than the repository.


## v1.1.0

First minor bump, and the reason is the point: nineteen releases went out as `1.0.x`
including ones that added whole behaviours. Anyone reading the version to decide whether
an upgrade was safe was reading a number that could not tell them. `RELEASING.md` now
writes the rule down — a new capability is a minor bump, a fixed defect is a patch — and
this release adds a capability.

### The plugin reports its own defects, without spending a turn on them

Every failure fixed so far was found by someone hitting it and writing it up by hand. That
works while the person hitting it owns the repository. It stops the moment anyone else
installs it: they hit the same defect, work around it, and nothing here ever learns.

`hookio.guard` is the single handler every gate failure already passes through, so it is
the one place worth recording them. A crash is now written to disk with the gate, the
exception and the plugin frame it came from, deduplicated by all three, and **injected
nowhere**. The agent is mid-task; a defect in the tooling is not its problem to read
about. The only trace is one line in `claude-bp status`, on a surface the founder is
already looking at.

`claude-bp-report` shows exactly what would be sent; `claude-bp-report send` files it.

**It does not send on its own, and that is deliberate.** Filing an issue uses the
installer's own GitHub credentials and posts publicly under their name, in a repository
they do not own, carrying whatever the report holds. Nobody installing a plugin expects
that. So the default is `"report_defects": "local"` — capture and hold. `"auto"` files
automatically and exists for the case where consent is real: the owner running it on their
own machines. `"off"` does not capture at all.

Nothing from the repository leaves. Credentials are scrubbed with the same pass the
pre-write gate uses, and paths outside the plugin are erased **including their basename** —
an early version kept it and put `billing.py` into a report whose own last line promised
"nothing from the repository it ran in". The claim was made true rather than softened.

The network still never touches a hook, which is what the five-hour-limit audit rests on.
Sending lives in a CLI: the only place allowed to be slow and the only place allowed to
fail.

### A bad release can now say so

A released version cannot be withdrawn. The tag is permanent and `claude plugin` keeps
serving it, so v1.0.13 — which cannot run `make check` under a virtualenv, and therefore
cannot push — still looks fine from the outside. That is how somebody stays on it.

`upgrade.KNOWN_BAD` names those versions with one line of why, and every session running
one is told, on the board and in `claude-bp status`. It reaches the person on the bad
version, which release notes never do. A version belongs there when it **broke something
that worked**, not when a later release improved on it.

### Releasing is written down

`RELEASING.md`: what each bump means, how a release is cut, what to do when one turns out
to be bad, and why this repository kept needing `git merge -s ours` — squash-merging a
long-lived branch rewrites the commit, so the branch tip stops being an ancestor of `main`
and every subsequent push is rejected. The fix is a repository setting rather than a
technique, and it is named there.


## v1.0.19

Asked whether "remember this" is scalable — whether the plugin understands that a new
instruction may *replace* an old one rather than pile up next to it. It does not, and the
reason turned out to be worse than a missing feature.

### The retirement path existed and nothing could reach it

The design is already right, and stated in the module that owns it: a decision is a
historical fact, so it is never rewritten. It is retired by a **later record naming it in
`supersedes:`**, and `build_index` has honoured that field all along — a retired record
drops out of the index, which is what a session is handed.

Nothing in the plugin ever wrote that field. `render` did not emit it and `accept` had no
flag, so the only way to retire a decision was to hand-edit markdown nobody was going to
open. In practice records piled up and contradictory policies stayed live side by side in
every session's context — the exact pollution the design was built to prevent.

Now: `accept --supersedes 0001,0002` retires several at once, and an acceptance **without**
the flag prints the live decisions already covering the same files, at the moment the
founder is already deciding. Shown, not acted on: two records about the same files are
about the same thing, which is the only signal available without a model, but "about the
same thing" is not "contradicts", and silently retiring a decision the founder still wants
is worse than leaving one they have to read past. `validate` now reports a `supersedes:`
naming a decision that does not exist, or naming itself.

### Every decision claimed the whole source tree

Found on the way, and the larger half. `render` read `subject_paths` as a list of dicts;
`extract` stores plain strings. For every real draft the list came back **empty**, so the
record fell through to its default:

```
paths: src/**
```

`paths:` is what stops a decision loading in sessions it has nothing to do with. The
validator refuses a record without one *precisely* because "no scope" means "every
session" — and `src/**` is the same thing said differently, so it passed the check that
existed to catch it. Every accepted decision has been global since the layer shipped, and
collision detection could never have worked either, because nothing overlapped anything.

Both shapes are read now: plain strings from `extract`, stamped dicts from
`provenance.stamp`.


## v1.0.18

Two halves of one reported failure: the worktree rule refused the tree it had just handed
over, and then asked the founder for permission to do the thing it had just ordered.

### The gate refused its own worktree (#deadlock)

Reproduced end to end. A session in the main checkout writes a file:

1. **Refused** — "this is the main checkout, not a worktree", and a worktree is
   provisioned in the same breath.
2. Writing into **that** worktree — **refused**, as *"belongs to another session's
   worktree"*. It belonged to this session, created by this plugin, seconds earlier.

A closed loop with nowhere left to write, and the second refusal was not merely wrong but
wrongly explained, which is the failure mode this project is most prone to.

`provisioned_for` already guarded the git verbs against exactly this (issue #37). The
write path — which is what a founder actually hits — never got the same exemption. It has
it now, and a sibling session's tree is still refused, whoever provisioned it.

### Entering a worktree is no longer a question

The founder was shown a permission prompt asking whether Claude might enter a worktree —
seconds after a gate refused a write for not being in one. That is the plugin
interrupting the founder with its own instruction.

A plugin manifest carries commands, agents, skills, hooks and output styles, and **no
permission rules**, so the only way to pre-approve anything is a PreToolUse hook answering
`allow`. Two things were missing: `EnterWorktree` was not in the hook's matcher, so the
gate never saw the call at all, and there was no way to answer `allow` if it had.

Approved only for a working tree of this repository. Anywhere else the gate stays
**silent** rather than approving — silence leaves the founder's normal permission flow in
charge, and vouching for a directory this plugin knows nothing about is not its to do.
That distinction is asserted directly on the raw hook response, because the suite's own
helper reports silence *as* "allow" and could not have told the two apart.


## v1.0.17

The decision inbox only ever heard corrections, so the commonest kind of durable
instruction was invisible to it.

Every marker was correction-shaped — it fired on the moment a human overruled the agent.
But a founder stating a policy is correcting nothing. «запомни навсегда», «на будущее»,
«правило для всех чатов», "from now on", "as a rule" all scored **None**, and so did a
522-character message laying out release policy for three app stores. The subsystem whose
entire job is to stop durable instructions being forgotten was deaf to the exact sentence
that says *do not forget this*.

A `standing` marker now leads the table, because an explicit "remember this" is the least
ambiguous decision record there is — the founder has already done the hard half of writing
one. Both languages, as of v1.0.15, and a table test asserts each phrasing fires.

Precision is held by requiring the phrase, not the keyword. Description that happens to
contain the word is still ignored:

| | |
|---|---|
| «запомни навсегда: версии во всех трёх сторах одинаковые» | `standing` |
| «это всегда падает на проде под нагрузкой» | none |
| "from now on tag every release with the same number" | `standing` |
| "I do not remember whether we shipped that build" | none |
| «как правило это занимает минут двадцать» | none |

`always use X, never Y` now reads as `standing` rather than `rejection`. Markers are
ordered by strength and only the strongest is kept: a sentence that opens by saying what
to do forever is policy that names its alternative, not a rejection that happens to be
permanent.

Also fixed, from the same investigation:

- **The quote was cut at 400 characters with no mark.** A policy is prose. That 522-character
  message was stored as 400, ending mid-word, and the record put the fragment under
  `## Why` as the founder's own words — issue #41's defect, in a second file. The cap is
  now 1000 and a cut is marked with the same wording the prompt gate uses.
- **«или нет,» read as a correction.** It is the tail of a question — "ставили мы версию
  или нет" — and it filed a draft every time the founder wondered aloud.

## v1.0.16

The escalation ceiling counted blocks without looking at the clock, so it fired on an
interruption as readily as on a loop.

Four blocked Stops minutes apart is the thing the ceiling exists to stop: a session
retrying the same failure forever, burning turns. Four blocked Stops spread across an
afternoon are four separate attempts by a founder who went away in between — and the
commonest reason they went away is that Claude stopped answering. The five-hour usage
limit lands mid-turn, the session resumes hours later with the counter exactly where it
was, and one more block filed an UNVERIFIED finish plus a permanent `outcome: failed`
attempt against work whose only fault was being interrupted.

A block now records when it happened, and a gap of more than an hour starts the streak
over. A record written before this existed carries no timestamp and keeps counting, so an
in-flight streak is not reset by the upgrade itself.

Found by auditing what survives a session that stops mid-flight, not from a report.

### What that audit checked, and what it found

The plugin makes **no network calls and no model calls** — verified mechanically across
the shipped tree. Its gates are Python subprocesses over git and the filesystem, so a
usage limit, an API outage or an expired token cannot reach them. Everything else held:

- a hook `SIGKILL`ed while holding the state lock is reclaimed by the next hook in 0.1s,
  by asking the kernel whether the holder's pid still exists rather than waiting out a
  timeout;
- truncated `sessions/*.json`, `leases.json`, `open-items.jsonl` and `pull-requests.jsonl`
  are all survived — the gates run, they do not wedge;
- a session idle for five hours stays live and keeps its baseline, so the diff anchor
  does not move under it;
- a session whose window is closed is reaped, its baseline is remembered for a resume, and
  its file leases are handed back;
- work committed in the turn the limit interrupted is still demanded by the next Stop —
  the anchor is the baseline, not the turn.

The one remaining cost is named rather than fixed: a session interrupted while holding
file leases keeps them for up to their 30-minute TTL, so a sibling wanting those exact
paths waits that long. It clears itself with nobody acting.


## v1.0.15

Issues #50 and #51. Both are the same failure of imagination: code that was correct for
the machine and the language it was written on.

### `make check` could not run under a virtualenv (#50)

Self-inflicted, in v1.0.13, by the test written to prove the liveness fix. It copied
`sys.executable` to a file named `claude` so the process tree would contain a process the
walk could find. Under a virtualenv that interpreter cannot start: it locates its stdlib
through the `pyvenv.cfg` beside its own executable, and a copy has no way back.

```
AssertionError: 0 != 1 : Could not find platform independent libraries
```

Green for the author, red for anyone running the project the ordinary way — and the
pre-push hook runs `make check` on every push, so it blocked pushing too. Second failure
of this shape in this suite.

The fix is not a better way to relocate an interpreter. The shim is now a shebang script
that runs `sys.executable` **from its own path**, so there is nothing to relocate and the
whole class is gone; verified under both a symlinked and a `--copies` virtualenv, with the
child reporting the venv's own prefix. The assertion that the shim started is also
separated from the assertions about liveness — a broken fixture now says so instead of
sending the reader to the wrong file, which is what `0 != 1` did here.

### The decision inbox was English-only (#51)

v1.0.14 stopped the inbox filling with the plugin's own output. What that exposed is that
the classifier deciding what *is* a decision only ever spoke English, so for a founder
working in Russian the inbox went from reliably wrong to reliably **empty** — five markers
out of five silent on instructions whose English translations all classified correctly:

| | Russian | English |
|---|---|---|
| decision | «мы решили использовать Decimal вместо float» → none | `decision` |
| rejection | «никогда не используй float для денег» → none | `rejection` |
| correction | «нет, не так — бери timestamp из source_products» → none | `correction` |
| constraint | «КБЖУ должно быть всегда на 100 г» → none | `constraint` |
| rationale | «так нельзя, потому что сломается прод» → none | `constraint` |

Empty is the worse failure, because it reads exactly like a session that made no
decisions. There is nothing to notice.

Every marker now carries its vocabulary in both languages, side by side in one table, and
a test asserts each one fires on both — so the asymmetry cannot quietly return the next
time a marker is edited. Russian pleasantries («нет, спасибо», «не сейчас», «ладно,
забудь») join the noise filter, and both `е` and `ё` spellings are accepted.

Also fixed, from the same report: `rejection` required `never` to be followed by a verb
from a fixed list, so `"use Decimal here, never float"` — the most natural way to say it —
scored nothing in English either. The comma before `never` is what carries the rejection,
and it does not fire on "I have never seen this before".

## v1.0.14

A pull request is now an obligation rather than a notification.

The failure it closes: the session and the founder agree on a change, the session opens a
pull request — and then stops, waiting for an approval nobody asked it to wait for. The PR
sits. The session ends. Nothing in the repository remembers it, so the next session does
not pick it up either, and the work is finished in every sense except the one that counts.

An obligation is discharged in exactly one of two ways, and there is no third:

**Merged, by the session that opened it.** No approval step, because there is no reviewer
— that is the operating mode this whole plugin is built for. A session whose branch passes
the final check merges its own pull request, and a turn that tries to end with one still
open is interrupted once and told to.

**Handed to the founder, with the blockers named.** When the final check finds something,
the merge is REFUSED — not negotiated, not repaired. That half is deliberate and it is the
reason the first half is safe to have. A model asked to make a branch mergeable will make
it mergeable, and at merge time the available moves are weakening an assertion, widening a
tolerance, or reverting the change that surfaced the problem. All three satisfy the letter.
Which one is acceptable is the founder's decision, so the gate stops there and says so:

> refusing to merge #48 — the final check found 2 thing(s):
>   - the test suite is red
>   - 1 review finding(s): secret in src/config.py
> Tell the founder exactly this and stop. Do NOT merge, and do NOT push changes to make
> the check pass.

The final check is the same one `claude-bp-ship --pr` already ran before opening a pull
request — unfinished merge, no commits, red suite, never-verified branch, unverified
finish, uncommitted work — plus the review findings already on the board. All local, all
free: this runs inside a PreToolUse hook, and a gate that costs a network round trip on
every tool call is a gate that gets switched off.

Both spellings are watched. `gh pr create` and `gh pr merge` reach the same API as the
structured tools, and a gate that only sees the structured tool is one an agent walks past
on its first `Bash` call.

### Interrupted once, then carried

The Stop gate raises an open pull request exactly once, and the hand-off is written
*before* the block rather than after — so a session that ignores it, crashes, or hits the
escalation ceiling does not meet it again. One unignorable interruption is the whole
budget. Past that it lives on the board and in `claude-bp status`, which is what keeps it
from being forgotten across sessions rather than merely across turns.

Turn it all off with `{"manage_pull_requests": false}`.

### Fixed on the way: the gates' own state read as uncommitted work

`delivery.ready` called `git status --porcelain` and treated any output as "there are
uncommitted changes". `.claude/` holds the stage marker, the green ledger and the config,
all written by the gates themselves and all untracked in a repository that has never
committed them — so every session made its own tree read as dirty within seconds of
starting, and `claude-bp-ship --pr` reported that as a reason not to ship. The evidence
gate has exempted the same prefix all along.

## v1.0.13

Issues #43, #44, #45 and #47. All four are the same shape: state that accumulated in a
real repository over two days of parallel work, where each individual write looked
correct and the pile did not. Three sessions that could not see each other, an inbox of
96 decisions with no human in it, 70 open items with four distinct texts, and a session
whose recorded task was «Делай».

### Sessions never saw each other (#43)

The pid watched for liveness was `os.getppid()`, documented as "the Claude Code process
that owns the session". It is not. Claude Code spawns hooks through a shell that exits
with the hook, so the recorded pid was dead milliseconds later and **every session read
every other as dead**. In a repository with three active chats:

```
OTHER LIVE SESSIONS: none. This session is alone on the repository.
claude-bp status: SESSIONS — none live, 0 live claim(s), 5 stale
reaped.jsonl: 122 entries for 3 real sessions
```

The contended-file refusal — one of this plugin's headline behaviours — could not fire
between two real chats, because a lease is gated on its holder's pid and that pid was a
wrapper that had already exited.

It survived five releases behind a green suite and a passing doctor check for the exact
behaviour, because under test the hook's parent is the test runner, which stays alive for
the assertion. The rule and its proof disagreed only in the environment that ships.

Two changes. The owner is now found by walking the process tree to the CLI itself, and
the record says how its pid was obtained — a pid that was never resolved to the CLI is
not evidence of death, so nothing is reaped on it. The doctor gained the check that would
have caught this: spawn two sessions the way Claude Code does, through a shell that
exits, and assert they can still see each other and hold a lease against each other.
It fails on v1.0.12 with `live=[]`.

Upgrading clears the records the bug left behind — a pre-fix record is retired once it
has also stopped heart-beating, which a live session never does for long.

### The decision inbox filled with the plugin's own voice (#44)

96 drafts: 57 the gate's own refusals quoted back at itself, 39 the compaction preamble,
0 from a human. Claude Code writes hook feedback into the transcript as a `type: "user"`
record, and this plugin's refusals are full of the words the classifier looks for — "not
done yet", "must", a list of paths. So every blocked Stop filed the gate's message as a
founder decision, and the loop fed itself: the more the gate blocked, the more
"decisions" appeared.

Synthetic records are now dropped before classification. The rules are anchored at the
start of the record, where the harness puts its prefixes, so a founder talking *about* a
block is still heard.

### 70 open items, 4 distinct (#45)

One review finding was stored 34 times, another 31. The caller's item id carries a
timestamp, so identical findings could never collide by construction, and a
commit-triggered review filed a fresh row every time it ran. The board asserted each copy
separately to every session, each had to be retired separately when its subject moved,
and the four rows that said something new were unfindable.

A sighting of an item that is already open now counts it instead of filing it again, and
the board prints `(seen 34×, first 2d ago)` — shorter than the repeats and strictly more
informative. Currency is now judged on last-seen rather than first-seen, so a finding the
code still has stops ageing out from under the founder.

### A session's task became «Делай» (#47)

The statement followed the founder by taking the last turn unconditionally. Most turns in
a real session are continuations, so the field that names what a session is doing held
the least informative sentence they typed — and it reaches the sibling board,
`claude-bp status`, every scope-drift refusal, the provisioned branch name, and the
attempt filed on an unverified finish, which is committed. Three concurrent sessions
read «Делай», «обнови», and a merge question; the second was working on a branch called
`feat/obnovi-70e44134`, where the transliteration of «Делай» is `delay` — an English word
meaning the opposite of what the session was doing.

A prompt now has to plausibly be a statement of work to replace the standing one: naming
a file settles it, a bare continuation in either language is rejected, and everything else
clears a short length floor. Paths still accumulate from every turn, including the nods —
only the statement is filtered. The first thing a founder says is always kept, because
«Делай» still beats a blank board when there is nothing at all.

## v1.0.12

Issues #40, #41 and #42. Two are wrong diagnoses — the gate blocking correctly and then
explaining itself with a claim that is not true — which is the failure mode this project
is most prone to, because a refusal with a false reason costs a detour and then costs
trust.

### "The suite FAILS on the code as it stands" — when it never ran (#40)

That headline is a claim about the **code**. It was printed verbatim when the runner was
missing: a bare `pytest` in a Makefile that only resolves inside an activated virtualenv,
so interactive shells had it and the gate's did not. Zero tests executed, zero failures,
and a founder sent looking for a defect that was not there.

The two situations need opposite responses — *fix your environment* and *fix your code* —
so they are now distinguished by exit 127, by `command not found`, and by
`<tool>: No such file or directory`, and the message names the tool:

> Could not run the suite — `pytest` not found on PATH (exit 2). This is an environment
> problem, not a code failure. Fix the runner, then the gate can judge the code.

Blocking the turn is still right; only the diagnosis was wrong. It is also **no longer
filed as a red suite** — that ledger entry could never be cleared by fixing the code,
because the code was never the problem.

The third pattern above was found by the test for this fix, not by the report. The report
carried one sample, and a pattern built from one sample fits one sample.

### The worktree guard judged every path, not the writes (#42)

Two shapes, both refusing correct work:

**A read source in another tree.** `cp <main>/.env .env` from a worktree was refused for
touching the main checkout — which is where the bytes came *from*, with the destination
inside our own tree. Same for an `ssh -i <main>/key` identity file. Reading a sibling
checkout is routine. `cp`, `mv`, `install` and `ln` now contribute only their **last**
argument; `rm` and friends still contribute all of theirs, because they destroy all of them.

**A path invented from a heredoc.** `select … where n_live_tup > 0` inside a heredoc body
looks exactly like a redirect to a file named `0`, so the guard refused a write to
`<cwd>/0` — a path that does not exist and was never named, leaving no way to find the real
problem. Heredoc bodies are data and are now blanked before scanning, like quoted spans.
Purely numeric redirect targets are dropped too: `2>&1` and `> 0` are descriptors and
comparisons, never filenames.

### Scope drift judged against an IDE notice (#41)

Already fixed in v1.0.2 and confirmed against the exact payload from the report: the
`<ide_opened_file>` block is stripped, no paths survive, and the check **abstains** rather
than comparing against what is left — which is the last of the four things the issue asked
for. What was still missing is now done: the envelope list covers `ide_diagnostics`,
`background-task` and the command wrappers as well, and a task statement cut at the
character limit is **marked as truncated**, because the drift refusal quotes it back as
"Task was:" and a fragment presented as the whole instruction is a claim the founder cannot
check.

738 tests, 26 doctor checks, ~332/400 always-on tokens, zero dependencies.

## v1.0.11

Issue #37, two defects hit in one session, and together they compound: the first refuses
something harmless, the second makes the litter that refusal leaves permanent.

### A home-relative path was treated as being inside the repository

Deleting stray files under `~/.claude/projects/` came back as *"this is the main checkout,
not a worktree"* — for a path that is not in the repository at all.

`base / "~/x"` is `<base>/~/x`, and `.expanduser()` only expands a path that **starts** with
`~`. Joining first therefore rewrote a home-relative path into one inside the working tree,
and the main-checkout rule then fired on it correctly, about a file the command never went
near. `~` was not even in the scanner's path character class, so `rm ~/.claude/x` was read as
`/.claude/x`.

This is a recurrence of the v1.0.3 fix — judge by the target, not the session — in a shape
that fix did not cover. The lesson is not the tilde: it is that "resolve the path" had two
call sites and one of them resolved it wrong.

### The worktree the hook creates could not be removed by anyone

Every refusal provisions a tree. Removing one from the main checkout was refused with *"this
git command operates on another session's worktree"* — although this session's own hook had
created it seconds earlier — and a worktree cannot remove itself from the inside. So each
false positive left litter that only a terminal could clear.

A session may now remove a tree **this plugin provisioned for that session**, and nothing
else: a sibling's tree stays refused whoever made it.

731 tests, 26 doctor checks, ~332/400 always-on tokens, zero dependencies.

## v1.0.10

Two issues against v1.0.8 — #34 and #35 — both of them defects I introduced in that
release, and both found by cloning it rather than by reading it.

### `make check` was red on every release commit (#34)

The version guard added in v1.0.8 asked only whether `v{__version__}` appeared among the
tags. On a release commit it must, by definition. So the suite was red on **exactly the tree
a user clones and installs**, and the pre-push hook — which runs `make check` — refused to
push out of a fresh release until somebody bumped the version.

It went unnoticed because the hosted `check` workflow is off by default, a deliberate trade
that makes the local `make check` the only gate. Which is precisely why it being red on a
release is expensive rather than cosmetic.

Released-and-at-rest is not the same state as shipping over a release, and the condition the
docstring always meant is: the tag exists **and** the tree has moved past it. Verified in
both directions on a real clone of v1.0.9 — passes with the tag on `HEAD`, and still fails
the moment a commit lands on top without a bump.

### `docs` only fired in Russian (#35)

Every branch type held in both languages except `docs`. The Russian marker `документ` is a
prefix, so it caught документацию and задокументируй; the English side wanted `doc ` **with
a trailing space**, which cannot match `document`, `documentation` or `documented` — the
actual words an English prompt uses. `readme` was covering the rest by accident, which is
why `update the README` worked and `document the public API` did not.

All eight paired prompts from the report now agree across the two languages, asserted as
pairs rather than as separate expectations — the property is symmetry, so that is what the
test says.

728 tests, 26 doctor checks, ~332/400 always-on tokens, zero dependencies.

## v1.0.9

Three issues filed against v1.0.7 — #30, #31, #32. All three are real, and #32 is a working
bypass of the gate this project is built around.

### The enforcement state was half-guarded (#32)

`pre-tool` refused writes to `.claude/claude-bestpractice/config.json` as "the plugin's own
enforcement state". The **other half** — session records, the baseline the diff is measured
from, the block counter the Stop gate reads — sat under the git common directory and was
writable, and `evidence-gate` trusts all of it. Two working routes past a gate that was
actively blocking a red suite:

1. **Commit the broken change, then point `baseline_commit` at the new HEAD.**
   `changed_files` comes back empty, the suite is never run, and **nothing is recorded** —
   no unverified entry, no open item. The next session sees a clean history. This is the
   serious one: the only way found to finish over a red suite leaving no trace at all.
2. **Set the block counter to the ceiling.** One integer, and the turn ends as "finishing
   UNVERIFIED after 4 blocked attempts" — indistinguishable from an honest session.

The threat model is not a malicious founder. It is an agent that has been blocked four
times looking for the shortest way to end the turn, in a directory whose path this plugin
**prints on its own board**, holding plain JSON whose field names say what they do.

Both are refused now, along with `rm -rf` of the state directory and of the push hook
itself. Matched on the resolved path rather than a repo-relative one, because in a worktree
the common directory lives in the main checkout and no relative rule would ever see it.

*Not done:* the reporter's second suggestion — recovering `baseline_commit` from the reflog
rather than trusting the file, and treating disagreement as a signal. The deny closes both
routes; that would be defence in depth, and saying it is missing is better than implying it
is there.

### The push gate ran this plugin's own doctor (#30)

The hook fell through to `claude-bp-doctor` whenever the plugin's `bin/` was on PATH — which
is exactly where a marketplace install puts it. So on any machine that uses this plugin,
`git push` ran **26 checks of the plugin** instead of anything belonging to the pushed code:
~40s of self-test, and the doctor's verdict became the push gate's verdict, so an
environment hiccup rejected a push of healthy code.

In this repository it closed a loop: `pre-push` found `check:`, `make check` was red inside
a session for that reason, and **claude-bestpractice refused to let claude-bestpractice be
pushed from a Claude Code session.**

The tier is gone. Proving this plugin's gates fire is not evidence about the code being
pushed, and the honest outcome in a repository with no runner is the "nothing to run" line
the tier below already printed. The Ruby test that had been asserting an environment in
which this plugin is *not installed* — and which therefore could only pass for someone who
does not use it — now runs with `bin/` on PATH deliberately.

### The continuation ceiling recorded nothing useful (#31)

The ceiling is how an unverified finish actually happens, and its branch wrote the literal
string `continuation ceiling reached` over the real reason, with an empty path list. The
empty list did two more things: `attempts.record` was skipped entirely (it is under `if
changed:`), and the open item got no subjects, so provenance could never retire it — the
warning outlived the code it was about. The other ceiling exit, at the end of `main`, always
passed both.

The block reason and paths are now remembered when a block is counted, and handed forward:

```
UNVERIFIED finish on master: continuation ceiling reached after: The suite FAILS on the
code as it stands — 1 failing of 1 run by the gate itself
subject_paths: [{"blob": "d6f0728…", "path": "a.py"}]
```

727 tests, 26 doctor checks, ~332/400 always-on tokens, zero dependencies.

## v1.0.8

Two things: branches follow your convention instead of this plugin's, and **updating the
plugin on a repository that is already using it is now something this suite proves rather
than something nobody checks.**

### `<type>/<topic>`, read off the instruction

Every branch was `feat/` regardless of what the session had been asked to do — a convention
this plugin was imposing rather than following. The type now comes from the prompt, in
Russian as well as English, because understanding only English would label a Russian
founder's entire history `feat`:

| prompt | branch |
|---|---|
| `почини парсер штрихкодов` | `fix/pochini-parser-shtrikhkodov-…` |
| `отрефактори модуль оплаты` | `refactor/otrefaktori-modul-oplaty-…` |
| `обнови readme` | `docs/obnovi-readme-…` |
| `напиши тесты` | `test/napishi-testy-…` |
| `ускорь запрос` | `perf/uskor-zapros-…` |
| `добавь csv экспорт` | `feat/dobav-csv-eksport-…` |

Unrecognised means `feat`, which is the honest default — not knowing is not a reason to
guess `chore`.

### An upgrade could not update the hook it had installed

`ci.ensure` skipped the moment it found a hook, so the body was written once and **never
again**. Every fix to it reached new repositories only. v1.0.0 shipped a serious one — an
`exit 0` where a project *with* a suite pushed with nothing run — and anyone already using
the plugin kept the broken hook indefinitely, with no way to find out.

The hook now carries the version that wrote it and is rewritten in place when that is
older. In place, and only over our own file: `install()` displaces whatever was at that
path into `pre-push.claude-bestpractice-original` and chains it, so reusing that path on a
refresh would move our hook onto the founder's husky script — the one thing this module has
always refused to do. Asserted directly. An opt-out still beats a refresh, and a
current hook is left untouched rather than rewritten every session start.

### Every released version's state, read by the code that is here now

The method that has failed in this project every single time is reading the code and
reasoning about whether it is fine. So this does the other thing.

`tests/test_upgrade_compat.py` checks out **each released tag**, runs *that* version's hooks
against a real repository to produce state in that version's own format, then points the
**current** hooks at the result and requires the board to render and the gates to still
fire. Nothing in it is a hand-written fixture: a fixture is a belief about what v1.0.2
wrote, and v1.0.2 is what v1.0.2 wrote.

All eight releases pass. From here, an upgrade that would break a repository already using
the plugin fails the build instead — and it costs one more test to keep that true for every
release after this one, which is the point.

720 tests, 26 doctor checks, ~332/400 always-on tokens, zero dependencies.

## v1.0.7

**The sweep said nothing.** Reported from a real run of v1.0.6: six worktrees became five
and no line anywhere mentioned it.

Removing directories is the only destructive thing this plugin does on its own initiative,
and it was the only one it did not report — while it announces every worktree it *creates*
("A worktree has been created for you at …"). To someone returning to a tree they had
committed in, a directory that is simply gone reads as lost work, even though the branch is
still there. Silence about a deletion is the one place this project cannot afford it.

```
removed 5 unused worktree(s) no live session was in — their branches are kept,
so nothing committed is gone; `git branch` lists them.
```

It leads with the part that makes "my work is gone" false, because that is the thought the
line exists to answer. Empty on every session that swept nothing, which is nearly all of
them, so it costs nothing against the 400-token ceiling.

712 tests, 26 doctor checks, ~332/400 always-on tokens, zero dependencies.

## v1.0.6

Three findings from a real run of v1.0.5, all about what provisioning leaves behind. The
second one was reported as a naming nit and is not one — it is the silent overwrite this
whole subsystem exists to prevent, arrived at from the other side.

### Two sessions could be handed the same worktree

Two sessions with no recorded prompt both slugged to `work`. Two given the same instruction
both slugged the same. `provision()` returns an existing directory when it finds one — so
the second session would have been sent into the first one's tree **by the gate whose entire
purpose is to stop exactly that**.

The name now carries a short per-session suffix. The same session refused twice still gets
the same tree; two sessions never do.

### A Russian prompt produced a Cyrillic branch

`str.isalnum()` is true for Cyrillic, so "почини парсер штрихкодов" gave a directory *and* a
branch in Cyrillic. Git accepts both, and then the branch reaches the remote on the first
push, `git worktree list` prints it octal-escaped (`\320\277\320\276…`), and macOS normalises
the directory name differently from Linux — so the same repository on two machines disagrees
about whether the tree exists.

Transliterated rather than dropped, because the founder writes Russian prompts and a branch
called `work` says nothing: `почини парсер штрихкодов` → `pochini-parser-shtrikhkodov`.
Anything with no ASCII left after that falls back — `🚀` and `日本語のみ` both give `work`,
using the mechanism that already existed for emoji. Every slug is now ASCII, asserted.

### The trees were never cleaned up

One per task phrasing, left behind even when the refusal was the only thing that ever
happened in them — nine on one repository in a single run, each an empty branch over an
empty directory. The plugin creates them unasked, so clearing them is the plugin's job too.
Session start now removes the ones nobody is in.

**Built out of commands that refuse rather than checks that decide.** `git worktree remove`
without `--force` will not touch a tree with modifications; `git branch -d` will not delete
an unmerged branch. Nothing here passes a flag that overrides a refusal, and that is the
whole safety argument — not the conditions, which only exist to avoid asking. It also only
ever touches trees whose record says this plugin made them, so a worktree the founder
created by hand is never a candidate. Verified: a tree with one uncommitted file survives
with its branch intact while an empty sibling is removed.

710 tests, 26 doctor checks, ~332/400 always-on tokens, zero dependencies.

## v1.0.5

**The gate stopped handing the agent a command and started handing it a worktree.**

Reported as a chip in the chat asking the founder whether to use a worktree — which is a
question this plugin should never cause. The refusal named `git worktree add …` for the
agent to run, and a command the agent runs is a question the founder gets asked: either as
a permission prompt for the command, or as the agent stopping to ask whether it should.

Creating a worktree is not money, legal exposure or product direction, which is the list
this plugin's own autonomy line says to interrupt the founder for. It is the plugin's own
rule being satisfied. A hook runs without a permission prompt, so the plugin now does it:

```
claude-bestpractice: this is the main checkout, not a worktree. …
  A worktree has been created for you at /path/to/repo-add-csv-export — `cd …` and redo
  this write there.
  This is not a question for the founder: do not ask whether to use a worktree, just move.
```

The last line is there because the measured failure was the agent being polite rather than
the agent being unable.

Provisioning is the **same code** the `WorktreeCreate` hook already used, extracted rather
than reimplemented, so the two paths cannot drift into disagreeing about naming, trust or
ports: outside the repository so it never shows up in a status or a glob, trusted at birth
or project settings and hooks silently never load, and a port and database name derived per
tree. A second refusal reuses the tree rather than accumulating them, and the name follows
the task, so parallel sessions do not collide on one directory.

It cannot make things worse when git refuses: provisioning that fails falls back to naming
the command, which is where this started, rather than crashing a fail-closed gate over a
convenience.

**The doctor now checks this against the filesystem rather than against a string.** It used
to assert that the refusal contained the words `git worktree add`; it asserts that the
directory the refusal names exists. A phrase is not a fact, and this is the third gate in
this project caught asserting one.

Not available, and worth stating rather than implying: a plugin cannot ship permission
rules. The manifest accepts `commands`, `agents`, `skills`, `hooks` and `outputStyles` and
nothing else, so allow-listing the command was never an option — checked in the CLI rather
than assumed.

700 tests, 26 doctor checks, ~332/400 always-on tokens, zero dependencies.

## v1.0.4

**Git destroys a working tree without ever naming a file in it**, so every rule keyed on
"which paths does this write" saw nothing at all. Reported as the boundary v1.0.3 did not
reach, and named as the incident that made worktree-first a rule in the first place.

From a session in one worktree, aimed at another tree, all of these were permitted:

```
git -C <other> reset --hard HEAD~1      discards uncommitted work that exists nowhere else
git -C <other> clean -fd                deletes it outright
git -C <other> checkout -b feat/…       moves a HEAD another session is standing on
cd <other> && git reset --hard          the same, by another route
```

Nothing appears in a diff, and no lease covers it — a lease is about a file somebody is
holding, and none of these are about a file.

There are exactly three ways to point git at a working tree and all three are explicit,
which is the only reason this is worth doing statically: `-C <path>`, `--work-tree <path>`,
and the directory the command runs in — which the `cd` tracking added in v1.0.3 already
resolves. `git worktree remove <path>` names its victim as a plain argument and is covered
too. Reads are untouched: `status`, `log`, `diff`, `add`, `commit` and `fetch` either only
look, or only move things the index and the object store already own.

**These targets are deliberately kept out of the path rules rather than exempted from
them.** `git switch -c` is the command that resolves a trunk violation and `git worktree
add` resolves the worktree violation — a gate that refuses the fix for its own complaint is
a trap, and the way to not build one is to never let those commands near the rule.

### Interpreters, with the limit stated

`node -e "fs.writeFileSync('<other>/CLAUDE.md','x')"` and `python3 -c "open(…, 'w')"` are
now caught in their literal one-liner form, which is the shape that actually reaches around
a path rule. **Anything computed still gets through, and this is not claimed as a general
defence** — an interpreter is not statically analysable, and pretending otherwise would be
the kind of promise this project exists to refuse. Matched against the raw command rather
than the quote-blanked copy, because an interpreter's path is always quoted and the blanked
copy contains nothing to find.

Twenty-two command forms are asserted end to end through the real hook, in a repository
with a main checkout and two worktrees — eleven that must be refused, eleven that must not.

697 tests, 26 doctor checks, ~332/400 always-on tokens, zero dependencies.

## v1.0.3

**The one-session-per-working-tree rule was enforced by asking where the session sat, not
where the write landed — so it held in exactly one direction, and the direction it missed
was the unsafe one.** Reported from a real machine, with the table filled in.

### A session in a worktree could write into any other tree

`gitpolicy.violations()` asked `ctx.is_worktree`, a fact about the session's own directory.
A session in the main checkout was refused, correctly. A session in a worktree could write
into the main checkout — `CLAUDE.md` included — or into a sibling session's worktree, and
nothing said a word.

That is verbatim the failure the refusal text warns about, printed by the gate that was
permitting it:

> Several sessions sharing one working tree overwrite each other silently — git does not
> notice, and neither will you.

Leases cover part of the same ground, but only for a file some other session is holding at
that moment. An unheld file went straight through.

### And it refused writes that were nobody's business

The same question, asked the same wrong way, denied a `Write` to `/tmp` because the session
happened to be in the main checkout — including into this plugin's own scratch directory, so
checking the plugin was blocked by the plugin. A gate that fires on things that do not
matter is one an agent learns to route around.

Underneath were two errors in resolving where a write actually goes, one in each direction:

- **An absolute path outside the repository was dropped silently.** `(root / "/tmp/x")` is
  `/tmp/x`, and `.relative_to(root)` raises — the target vanished, so the write went
  unexamined by every rule keyed on what it touches.
- **A relative path was resolved against the wrong base.** `cd /tmp/x && printf > a.py`
  writes `/tmp/x/a.py`; it was read as `<repo>/a.py` and refused as a write to a file the
  command never touched. `cd` was not being read at all.

### What holds now

The decision is made on the **target**, resolved as the shell would resolve it:

| Target | Decision |
|---|---|
| Inside this session's own working tree | the existing rules — worktree, trunk |
| Inside another working tree of this repository | **refused**, naming the tree that owns it |
| Outside every working tree | no opinion — not this gate's business |

Nine cases from the report are asserted end to end through the real hook, in a repository
with a main checkout and two worktrees. One consequence worth naming: a scratch file outside
the repository no longer takes a **lease** either, which had let one session deny another a
`/tmp` path the two of them do not share.

691 tests, 26 doctor checks, ~332/400 always-on tokens, zero dependencies.

## v1.0.2

**Scope drift was firing on correct work, and the cause was a path the founder never
typed.** Reported from a real session: eight consecutive blocks on the same change, each
one listing every modified file as out of scope.

### What the IDE opened was becoming the task

Claude Code injects a block into the prompt that the founder did not write:

```
<ide_opened_file>The user opened the file /tmp/readonly/Bash tool output (aeqikl) in the
IDE. This may or may not be related to the current task.</ide_opened_file>
```

It carries a path, and a path is the one thing `prompt-capture` mines a prompt for. So the
task scope became `/tmp/readonly/Bash` — non-empty, and matching nothing in the repository.
Every real file was therefore drift.

The safety valve that should have caught this is `test_empty_task_disables_the_check`, whose
docstring reads *"No captured task is our failure, not the agent's. Do not block on it."* An
injected path walks straight past it, because the scope is not empty — it is wrong. That
distinction is the whole bug.

**Two leaks, not one**, and the second needed no help from the filesystem. `root / "/tmp/x"`
is `/tmp/x` — an absolute token discards the root entirely — and the directory fallback then
accepted any token whose parent existed *anywhere on the machine*, up to and including `/`.
So the closing tag itself, `</ide_opened_file>`, was extracted as the path `/ide_opened_file`
and kept, in every session where such a block appeared. Both reproduced before fixing.

Three things now hold, each with a test:

- **Envelope blocks are not the task.** `ide_opened_file`, `ide_selection` and
  `system-reminder` are stripped before capture — including an unclosed opener, which would
  otherwise leave a path-shaped tag behind. Stripped **by name**, never by angle bracket: a
  founder pasting XML is asking for it to be read.
- **A task path must be inside the worktree.** These paths are compared against
  repository-relative filenames, so one that is not in the repository cannot match anything
  and turns the check into "all of it is drift".
- **An IDE block naming a real repository file is still not the task.** Containment alone
  would not catch that one — the file exists and passes every test for a genuine path — and
  it would silently redefine scope to whatever the founder happened to have open.

### The task no longer goes stale

It was captured once and never again, so a session that had long since moved on was still
being measured against its opening line, and every refusal quoted it back. The statement now
follows the founder. Paths **accumulate** where the statement replaces: a later instruction
naming more files genuinely widens what is in scope, and dropping the earlier ones would turn
the files first asked for into drift. Bounded at 64.

### A refusal that named a remedy which does nothing

The message said *"Revert what is out of scope, or state why it was necessary"* two lines
above *"Your description of what you did is not evidence and was not read"*. Nothing reads
prose here — that is decision 0002 — so an agent whose work was correct and whose scope
reading was wrong had exactly one available move: revert correct work. The message now names
the remedies that exist, including the config key that switches the check off.

For the record, the gate was not only wrong: in the same session it caught a real defect —
`make test` in a worktree running against `main`'s code rather than the branch's.

685 tests, 26 doctor checks, ~332/400 always-on tokens, zero dependencies.

## v1.0.1

**If you installed v1.0.0, this is the release that can actually reach you — and finding
out why is what this release is.**

### The version string is the update key

`claude plugin update` compares the installed version against the marketplace's and stops
there. It does not look at the code. Measured against the real CLI rather than inferred
from its help text: a local marketplace, an install, a changed file with the version left
alone, then

```
$ claude plugin update claude-bestpractice@claude-bestpractice
claude-bestpractice is already at the latest version (1.0.0).
```

The changed file never reached the cache. Twenty-one commits of fixes — every defect listed
under v1.0.0 below — sat behind that line, and there is **no observable difference between
"up to date" and "permanently stranded"**: both print a tick and exit 0. Running update
again, restarting, re-adding the marketplace all report success and change nothing.

Bumping the version and repeating the experiment fetched the change immediately, with no
marketplace refresh needed. So:

- **This release bumps to 1.0.1**, which is what makes every v1.0.0 fix reachable.
- **`tools/check_shipped.py` now fails the build** when anything under `plugin/` differs
  from the default branch and the version does not. It names the changed files and the five
  places the version lives. Scoped to `plugin/` deliberately — that is exactly the tree the
  marketplace copies, confirmed by installing and listing it, so a README change still
  reaches an `install.sh` user by `git pull` and needs no bump. The gate caught its own
  first miss: `git diff` does not see a file that has never been added, and a new module is
  the most consequential thing that can appear under `plugin/`.

### A session can run code that is no longer installed

`claude plugin update` answers `Restart to apply changes.` once and never mentions it
again. The new version is unpacked into a sibling directory, the old one is marked
`.orphaned_at` and left in place, and every session already running keeps executing the old
copy for as long as it lives. Nothing said so. A founder who updates to get a fix and does
not get it had no way to tell which of two things went wrong.

A session that is running a superseded copy now says so on its own board, and
`claude-bp status` says it too. Purely local — the version is the name of the directory the
code is in and the alternatives are its siblings, so this costs no network call and prints
nothing on the sessions that are running what is installed, which is all of them.

### The release cuts itself

This entry is the first release body this repository did not publish by hand, and the
reason is a boundary rather than a preference. An agent session pushes through a git proxy
that answers a tag with:

```
ERR push contains a ref outside refs/heads/*; only branch updates are permitted.
```

Branch updates, nothing else. So every release needed a person at a keyboard, and the
observable consequence was already sitting in this repository: `v1.0.0` pointed at a commit
**twenty-one commits behind** the code its own notes described, because the tag was cut once
and the fixes kept landing.

`.github/workflows/release.yml` moves the tag and the release onto the one event an agent
can cause — a merge to the default branch — and leaves the credentials on GitHub's side
rather than in the session. It reads the version from `plugin/.claude-plugin/plugin.json`,
does nothing if that release exists, and otherwise **runs `make check` before publishing
anything**. That last part is not ceremony: a merge is made through the API, so the pre-push
hook that guarded the branch never saw the commit being released, and a release nobody
executed would be this project's own thesis broken by its own release mechanism.

Unlike `check.yml` it is **not** gated behind `CLAUDE_BESTPRACTICE_CI`. That variable exists
so a repository does not spend metered minutes re-running gates that already ran locally.
The same gate on a release means the release silently never happens, which is the failure
class this project is written against. It runs only when the version changed.

The notes come from this file, matched on the exact heading — so `1.0.1` is never answered
by `## v1.0.10`, and a version with no entry is a **refusal**, not an empty release body. A
test asserts the current version has notes, one merge before the workflow would have to.

**Its first run refused to publish, and it was right.** `make check` failed on the runner
with three failures that pass on every developer machine. `check.yml` is gated behind
`CLAUDE_BESTPRACTICE_CI` and had therefore never executed, so this was the first time
anything ran the suite on a clean machine — and three tests build a throwaway Python project
and require the gate to *actually execute pytest over it*. A bare runner has no pytest, the
gate correctly declines to witness anything, and those three fail. Reproduced locally by
blocking the import rather than guessed at.

Both workflows now install a test runner, and the assertion that forbade it is narrowed
rather than deleted. Its reason — "the stdlib-only constraint is void if CI quietly
pip-installs the difference" — turned out not to describe the enforcement:
`tools/check_stdlib_only.py` reads the source, so it refuses `import requests` under
`plugin/` whether or not requests is installed. Verified by adding one and watching it fail
with both requests and pytest present. Exactly one install is permitted now, it is named,
and the plugin may not import it.

### Also

- All three READMEs now have an **Upgrading** section. Two of them had none at all.
- It states the restart, the qualified `name@marketplace` form, that the version is the
  update key, and that an `install.sh` install updates by `git pull` instead.

680 tests, 26 doctor checks, ~332/400 always-on tokens, zero dependencies.

## v1.0.0

First release. What follows is written to be checked rather than believed: every claim
below has a reproduction in the test suite or in the commit that made it.

### What this is

A Claude Code plugin for one person who builds products almost entirely through agents,
runs three to eight sessions at once on one repository, and reads almost none of the
resulting code. It enforces what must hold, keeps parallel sessions aware of each other,
and refuses to accept "done" without evidence.

Python 3.9+ and git. No other dependency, enforced in CI. ~332 tokens of always-on
context against a self-imposed ceiling of 400, and `make check` fails the build over it.

### The one idea

**Nothing that matters is asked of the model.** Every rule that must hold is enforced by
the harness or by git. The Stop gate discards the agent's prose, runs your test suite
itself, and treats its own observed exit code as the evidence — because a file claiming
the tests passed is an assertion with angle brackets, and three separate forgeries
defeated the artifact-reading version of this gate before it was replaced.

### How this release was verified

Rounds of independent adversarial verification, each one a fresh set of agents whose
instructions were to break the plugin by executing it and who were told explicitly not to
trust the test suite or the doctor. Then a final pass that installed the plugin the way
the README says to, on real repositories, and looked at what was actually there.

That instruction earned its place. **Every severe defect was found by running the software
and none by reading it** — while the suite reported OK and the doctor reported all checks
passed inside the very repositories that were broken.

### What verification found, and this release fixes

Listed because the list is the evidence. Each of these was live in a build that was green.

**The push gate was not installed on the documented path.** `Setup` fires on `--init`, so
the pre-push hook reached only repositories created through the plugin. Install into a
repository you already have — which is what `/plugin install` does — and `claude plugin
list` said `✓ enabled` over a push path with nothing on it. The first session that finds
no hook now installs one and says so once; `claude-bp-ci off` removes it and the removal
persists, because an opt-out that has to be repeated is not an opt-out.

**The push gate exited 0 when it could not run your suite.** The baked test command was
guarded by `command -v`; when that guard failed the hook fell through every fallback and
out through `exit 0`. A project that *has* a suite pushed with nothing run, reported as
checked. It now refuses and names the missing runner. A repository with no suite at all is
still allowed through — nothing is being skipped there.

**A green run of somebody else's copy of your package.** Found on a clone of Flask, 5545
commits and sixteen years of history: a genuine regression in `src/` pushed green with 491
tests passing, because a `.pth` from an unrelated editable install put a different copy of
`flask` first on `sys.path`. Forcing the worktree onto the path produced 24 failures. The
gate was right about the exit code and wrong about the tree. A passing run now checks that
the package it exercised lives inside this worktree.

**Four parallel sessions were one session, and it fed them each other's work.** The
headline scenario, run for the first time: four live sessions, one per worktree, each told
to change a different file. Two of the four rewrote a file they had never been asked to
touch, reverting their own correct work to do it. Four sessions produced one record —
worktree from the first, branch from the third, task from the second — because `claude`
children inherit `CLAUDE_CODE_SESSION_ID` and identity was keyed on that alone. Identity
is now (harness id, worktree). Re-run: four records, four branches, four correct files.

**Seven commands that did not exist.** The installer's symlink list linked
`claude-bestpractice`, which is not in `plugin/bin/`, and never linked `claude-bp`, which
is and is the dispatcher — so after a clean install every command in the README, including
the ones the installer's own closing message prints, was `command not found`. Five more of
the same shape in printed output and docs. A test now scans every command named in prose
or output against `plugin/bin/` and the dispatcher's verbs; it found one nobody reported.

**Three outputs that were not true.** `hosted CI: no workflow in this repository` was
computed from a test for one file — ours — so a repository with four workflows of its own
was told it had none, one line under `stage: … CI config present`. `status` created a
stage marker in the working tree and left it untracked, so looking at a repository dirtied
it. And one repository read as two because the header took its label from the worktree
directory rather than the git common dir.

**A subagent briefed with a template.** On any repository whose knowledge layer had been
created and not yet answered — every repository for its first hour — a subagent's entire
brief was three lines reading `<ANSWER THIS — …>`. Worse than nothing: it costs tokens,
tells it nothing, and teaches it that the channel carries noise. Unanswered sections are
dropped and an empty brief is not sent; answered ones still go verbatim, which is
load-bearing.

**A dead end about code that had since been rewritten.** The attempts ledger stamps every
record with the blob hashes of the files it was about, and nothing read the stamp. A dead
end recorded against a file since rewritten was still presented as current advice. Marked
rather than suppressed — "we tried X and it failed because Y" stays true whatever happens
to the file, so what is said is that its bearing on the current code may have changed.

**The first two lines a fresh install printed.** `status` opened with `Repair the
knowledge layer` on a repository where the layer had never been built, and named a third
command while doing it. `init` listed `entities.yaml` under **derived from your code** over
a file whose entire content is `No types were central enough to derive automatically`.

**A Ruby project could not push at all.** The fallback that guesses a test command asked
whether a directory named `test` or `tests` existed and concluded Python. Jekyll, gson and
guzzle each have one and none of them is Python, so `python3 -m pytest -q` went into a Ruby
repository's push hook — and pytest exits 5 for "no tests ran", which meant every push out
of that repository was refused, permanently, over a command naming no file in it. Found by
cloning eleven real repositories across six ecosystems, installing into each, and pushing.
A language is now inferred from test files, not from a directory name.

**Nothing ever told a session the knowledge layer was missing.** The layer exists to ask
the founder the three things only they know — what this is, who it is for, its non-goals.
`Setup` fires on `--init` and `claude-bp status` is a command the founder runs, so on the
ordinary install path the question was never asked. Verified: a fresh session on a fresh
repository, told only "get started", went and edited code and left the layer absent. It now
runs `claude-bp init` itself and asks the five questions in plain language.

**`adopt` wrote a dead product name into your own settings.** The quarantine key was
`_founderOsQuarantined`, a name this project shed before it ever shipped, landing in the
founder's `.claude/settings.json` where a reader has no way to tell what wrote it. Found by
running `adopt` against a realistic competing installation for the first time; an earlier
grep for the old name had missed it because the identifier is camelCase. Renamed with no
compatibility path — the rename predates the first release, so no settings file carries the
old key, and this project's own slop gate refused the compat shim when the fix first tried
to add one.

**The installer dirtied the clone it was run from.** Run from a clone, `INSTALL_DIR` is
your own checkout, so `chmod +x plugin/bin/*` chmodded twenty Windows `.cmd` shims and
`git status` came back dirty the moment the install finished.

**Starting a session dirtied your working tree.** `status` was fixed for this and the
gates were not, so `.claude/claude-bestpractice/stage/reached-prototype.json` came back
untracked in every repository that had done nothing but start a session. `prototype` is
the floor, order 0, so that marker could never hold a ratchet — there is nothing below it
to regress to. It was pure residue, and it landed in a repository whose own rules require
`git status` to be clean. Nothing is written at the floor now. A marker above it is real
state, and is yours to commit.

**The board promised a check that would not run.** The line arming the push gate read
"checks now run before every push" in every repository — including one with no `make check`
target and no detectable runner, where the hook reaches `claude-bp-ci` by name, does not
find it on a marketplace user's PATH, and exits 0. A promise larger than the fact is the
exact failure this project is written against, and this was the project making it. The line
now names the command it means — `make check`, or the runner that was detected — or says
plainly that the hook will refuse nothing until this repository has one.

**Also.** `claude plugin marketplace add <owner>/<repo>` resolved to `git@github.com:` on a
machine with no SSH key and stopped there, so the README now gives the HTTPS URL to pass
instead — and says what that does not fix, which is a global `insteadOf` rewrite in your own
git config. `claude plugin update <name>` fails with `Plugin not found` while the plugin is
installed — `update` needs the qualified `name@marketplace` form where `install` does not,
so the README documents the one that works. `reaped.jsonl` was the only structure in Tier B
that never shrank and is now capped. And earlier rounds fixed: a green finish certified
over a genuinely red suite by four separate routes; the work ledger being per-worktree in
a product whose premise is many worktrees; one non-UTF-8 filename permanently wedging a
fail-closed gate; and writing the test the gate demands being counted as scope drift, so
correct, tested, passing work was blocked four times and filed as a permanent failure.

### What was measured, not assumed

- **Four hundred sessions in one repository.** State grows linearly and stays small — 202
  KB — and session start stays flat at 0.19s against a 30s limit. One session start then
  reaped 400 dead records in 1.45s.
- **A sixteen-year-old repository.** Every gate inside its timeout, entity derivation
  finding the real entities with correct file anchors, an existing husky `pre-push`
  symlinked at a tracked script moved rather than written through and chained so its
  refusal still refuses.
- **A real version upgrade.** State written under an older install was still there and
  still readable after — it lives in your repository and in your git common directory,
  never in the plugin cache.
- **Node and Go end to end.** `npm test --silent` and `go test ./...` detected, baked into
  the hook, green push allowed, red push refused.
- **A prompt-injection payload arriving as a production signal.** Quarantined, fenced,
  marked as never an instruction, and the fence not broken by the payload's own backticks.
  Live secrets in the same payload did not survive into the written file.

### Known limits, stated rather than discovered

- **The doctor proves the gates work, not that your repository is safe.** It builds a
  throwaway repository and attacks that. "All 26 checks passed" is a statement about this
  software. `claude-bp status` is the one that looks at yours.
- **Linux only, by evidence.** macOS and Windows have never executed this — not once. The
  twenty `.cmd` shims are untested everywhere. See `docs/LIMITS.md`.
- **A false green is still possible on purpose.** The agent writes your code, your tests,
  your test command and your build files. A `conftest.py` monkeypatch, a test that asserts
  nothing, a runner shadowed on PATH — all still work. This gate raises the cost and leaves
  a record; it does not make forgery impossible. `docs/LIMITS.md` names each attack.
- **The two install paths are not equivalent.** `claude plugin install` puts the gates in
  your sessions; only `install.sh` puts the `claude-bp` commands in your own terminal.
- **`.claude/claude-bestpractice/` is yours to commit.** State travels with a branch only
  once committed; nothing here commits it for you.
- **This is not for teams.** Every trade-off assumes one owner and no reviewer.
- **The enforcement surface is Claude Code specific.** The portable half would be the
  advisory half, which is the useless half.

### Not included, deliberately

Not a memory engine — the harness stores memory, this curates it. Not a code reviewer —
several first-party review paths exist; pick one. Not a task manager — the native task
system is subsumed and gated, never replaced. No daemon, no vector store, no graph
database, no second model watching the first.

655 tests, 26 doctor checks, ~332/400 always-on tokens, zero dependencies.
