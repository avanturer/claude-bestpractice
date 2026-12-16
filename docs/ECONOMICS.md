# Economics

Parallel sessions share an allowance. Count the main session and every agent to see what
one completed task used.

## Real City

**Savings over solo work remain unproven.** These two runs covered different work before
plugin 4.1.0. Neither had a matched solo run. The main session alone omits work it delegated.
On one earlier task in another project, [decision 0198](../.claude/decisions/0198-the-plugin-forces-its-orchestrator-output-style-on-every-pro.md)
recorded 4–6× as many tokens with agents as without them. That ratio applies to that task.

Local usage records checked 2026-12-15. Totals include cache reads on every request.

| Run (December 2026) | Main requests | Main tokens | Agent requests | Agent tokens | Total tokens | Of which cache reads |
|---|---:|---:|---:|---:|---:|---:|
| Codex 0.177.4, 13–14 | 3,858 | 797,262,399 | 8,452 | 712,296,374 | 1,509,558,773 | 1,488,338,816 |
| Claude Code 2.1.346, 12–13 | 435 | 99,311,702 | 6,301 | 1,244,025,942 | 1,343,337,644 | 1,299,245,964 |

The largest observed Codex thread ended at 10:51 UTC on 14 December. It had 183 agent
threads, 107 follow-up turns and six compactions. Beyond cache reads it used 18,508,730
uncached input and 2,711,227 output tokens. [`vbw spend --codex`](../README.md#measuring-codex-requests)
excludes 175 automatic guardian requests here (16,916,231 tokens). For Claude Code, sum
`context + out` over [`spend.turns`](../plugin/lib/vibecode_bestway/spend.py) for the main
and subagent files. Token volume alone cannot establish cost.

For a comparison, start the same task twice from the same commit with matching host,
plugin, model, effort and initial cache conditions. Request solo work explicitly in one
run. Require the same outcome and checks in both. Count each request through verification,
including retries, reviews and every agent. Report cache reads, fresh input, cache writes
where available and output separately. Flag incomplete logs and failed runs.

## 1. The prompt cache — the counterintuitive part

**Injecting a changing block does not break the cache.**

Measured on a live 41-turn session: fresh `input_tokens` was **2 on 39 of 41 turns**. That proves the
cache breakpoint is placed at the *end* of the conversation every turn, and that SessionStart and
UserPromptSubmit `additionalContext` are **appends, not prefix edits**. They invalidate nothing.

So do not contort the design to keep injected content byte-stable.

### The real cost is accumulation, and it is quadratic

A per-turn block is written into cache each turn and then re-read on every subsequent turn — O(T²) —
while a once-at-SessionStart block grows O(T).

For a 1,000-token block, in base-input-equivalents:

| Turns | Injected once | Injected every turn | Penalty |
|---|---|---|---|
| 10 | 2,900 | 24,500 | 8.4× |
| 41 | 6,000 | 164,000 | **27.3×** |
| 100 | 11,900 | 695,000 | **58.4×** |

**Per-turn injection is the single most expensive mistake available to this plugin**, and it gets
worse in exactly the long sessions this operating mode produces.

Shared context loads at SessionStart. [`prompt-capture`](../plugin/bin/prompt-capture)
records the task at UserPromptSubmit without injecting text on each turn.

### What enters the prompt

Claude Code includes the [Orchestrator style](../plugin/output-styles/orchestrator.md)
in the main session's system prompt. Codex gets its body plus host instructions from
[`session-start`](../plugin/bin/session-start). Descriptions, tool definitions and hook
messages also use context. To preserve cache reuse during a session, follow these practices.

- **No bare tool-name deny rules.** A bare name removes the tool from the system prompt and
  invalidates the whole cache mid-session. Always scope the rule.
  *(A bare-name deny is still the right choice in one case — permanently removing a tool the model
  should never see. Pay the invalidation once, at session start, never mid-session.)*
- **Keep MCP tool search enabled** so schemas stay out of the cached prefix and a server reconnect
  cannot nuke it.
- **Pin model and effort once at SessionStart and never change mid-session.** Both are part of the
  cache key; a switch means the next request reads the entire history uncached. Avoid plan-mode
  variants that make every toggle a full rebuild.
- Prefer clearing (free) or rewinding (hits an existing cache entry) over compaction. Never resume
  into a long pre-upgrade session — that is the single most expensive request available.
- **Ship a cache-health check as a first-class feature:** `cache_read / (cache_read +
  cache_write + input)` over the last ten turns, warning below 90 %. Measured baseline on a real
  session is 95.8 %. Shipped in 2.21.0 in `vbw spend`, not as a Stop hook: a warning in
  every turn is always-on context, and the spend report already reads every request.

### Funding mode is detectable for free

Subscription auth gets a **one-hour** cache TTL; drawing on usage credits drops it to **five
minutes**. The transcript exposes which: on the measured session `ephemeral_1h_input_tokens` was
231,807 against `ephemeral_5m_input_tokens` at 0. Five-minute writes appearing is still the
signal that the founder is spending cash and that the reprocessing frequency of every injected token has multiplied
by roughly an order of magnitude.

**Since Claude Code 2.1.243 that drop is a setting, not a verdict.** `promptCacheTtl` and
`subagentPromptCacheTtl` let API-key and cloud-provider users hold the main conversation at one hour
while subagents stay at five minutes — which is the right split rather than a compromise. The main
conversation is where the cached prefix is long-lived and re-read on every turn. A subagent is no
short spawn — implementers run 200+ turns — but its turns come close together, and a one-hour write
costs 60% more than a five-minute one. Measured on ror2_mods (December 2026, Windows settings without
`subagentPromptCacheTtl`, so subagents wrote 5m while the main session wrote 1h): 29 full rewrites
after idle gaps of five minutes or more cost $24, 9.6% of implementer spend; replayed with a one-hour
TTL for every subagent, the same work would have cost $22 more (+7%). So main 1h / subagents 5m is
right, and the cost to remove is the idle wait: an agent queued on a lock or on a long run. Set both
explicitly; the defaults follow the funding mode and change under you.

Each new agent gets its own brief and reads the files it needs. A five-minute cache
lifetime alone says little about the cost of an agent whose requests arrive seconds apart.

Two more knobs from the same release, both of which change what the numbers on screen mean:
`modelPricing` (managed) makes `/cost`, the status line and telemetry report an organisation's
contracted rates instead of list price — without it, every cost figure this plugin reads back is
list price and reads high. `modelPicker` curates `/model`, which is worth setting for the reason in
the cache rules above: the cheapest way to never pay a mid-session model switch is to not offer one.
Note also that Sonnet 5's $2/$10 per Mtok is now its standard list price rather than a promotion, so
it no longer carries an expiry to plan around.

## 2. The token budget

| Component | Cap | Note |
|---|---|---|
| Always-on knowledge layer | ≤ 10,400 bytes | Across up to four files, excluding rules scoped by path |
| Skill, agent and command descriptions | ≤ 400 tokens | About 3.06 tokens per word plus 15 per listed component |
| Orchestrator style | Report only | File length in characters divided by 3.55, including front matter |
| Per-skill description | ≤ 40 words | |
| `SKILL.md` body | ≤ 5,000 tokens | The per-skill re-injection cap after compaction. Most important instructions first — truncation keeps the start |
| Claude Code SessionStart | ≤ 1,700 tokens | [Busy start test](../tests/test_a_busy_start_fits_the_measured_budget.py) including a restore after compaction |
| UserPromptSubmit | 0 tokens injected | Task capture only |
| Per subagent spawn | ~1,600 tokens | Estimated brief including the card and, for agents that make or judge the work, the founder's words |
| Per gate failure | ≤ 500 tokens | Budgeted at ~5 failures/session ≈ 2,500 tokens |

[`make budget`](../tools/check_budget.py) reports the style estimate and checks knowledge,
descriptions, skills and hook count. The [Codex delivery test](../tests/test_the_main_session_runs_the_orchestrator_style.py)
checks the actual start payload against the hook limit. These estimates give no upper bound on a complete session.

### Why verbatim, not summarised

The one measured decomposition method that passed facts forward scored **41 % Worse** by collapsing
exactly the cross-cutting constraints that matter — non-goals and hard limits. Inject them verbatim.

### Context cost is now visible in the product

Claude Code shows per-plugin context cost at install, a "will install" inventory, and a "not used
recently" list framed around startup and context cost. `/usage` attributes recent usage to skills,
subagents, plugins and individual MCP servers as a percentage of total, and flags anything at 10 % or
more.

A plugin whose benefit is counterfactual — conflicts that did not happen — and whose cost is itemised
by name in the founder's own dashboard has an adverse-visibility problem that value alone does not
solve. The answer is to be small enough that it never appears in that list, and to instrument the
benefit (see §4).

For contrast: one popular framework's `CLAUDE.md` alone is 60,039 bytes ≈ 15,009 tokens loaded
unconditionally every session, shipping 163 skills, 23 commands and 22 agents with zero enforcement.
Another measured a session starting **32 % full (64 k / 200 k) before any user input**, with MCP tools
at 37.6 k (18.8 %) against custom agents at 374 tokens (0.2 %).

**MCP costs roughly 100× what agents cost.** That inverts the usual advice, and it is why the default
bundle ships **zero** MCP servers.

## 3. Rate limits and admission control

The five-hour and weekly windows are **per account and shared with Claude chat and other surfaces**,
so N parallel sessions burn them ~N times faster. At exhaustion Claude Code **blocks** until reset
with no automatic model fallback. A single large fan-out can exhaust the *weekly* allowance before
the five-hour window resets — the specific failure mode of this operating mode.

There is no queueing and no platform backpressure, so the plugin must own admission control.

**Hooks receive no rate-limit fields.** The only programmatic read is the status line, which carries
`rate_limits.{five_hour,seven_day}.{used_percentage,resets_at}`. The status line writes them to a
file that SessionStart reads.

| Weekly usage | Policy |
|---|---|
| < 70 % | Normal |
| ≥ 70 % | Block agent-team spawning; force subagents to the small model |
| ≥ 90 % | One loud warning naming the human-readable reset time |

### Hard fuses

- A wall-clock watchdog started at SessionStart that terminates the session and writes a reason file
  the agent reads at next start.
- A pre-tool counter denying past a per-session tool-call ceiling (`max_tool_calls`, off by default).
- **Hook recursion depth ≤ 2**, and a hard rule that **no plugin hook may ever invoke the agent.**
- Subagent spawn depth pinned to 1. Nesting silently defaulted to 3 in a recent release with a
  one-line changelog entry and no migration notice.

Documented burns from missing exactly these fuses: **$47,000 over 264 hours** from a two-agent
ping-pong, **$48,000 in 14 hours**, and **~$6,000 overnight** from a hook chain recursing without a
depth limit. Every postmortem names the same root cause: *no mechanism between the alert and the next
API call.*

**Enforce, never alert.**

### Scheduled work

Background and scheduled jobs run in a dedicated short-lived headless session, never inside a
long-lived interactive one, at intervals of tens of minutes minimum. A scheduled task fires and
re-sends its full context each time — registering one inside a long interactive session means
re-sending a 200 k context per interval.

## 4. Instrument the benefit

The value here is counterfactual, which means it is invisible unless measured. Telemetry already
emits tool-decision events (with decision and source) and permission-mode changes — precisely the two
signals needed to audit whether the founder is being nagged — plus cost, token, commit and PR
metrics, on any plan, with a local exporter. The prompt id appears in both the telemetry attributes
and the status-line payload, so the passive UI joins to telemetry on one key for free.

Do not build on the organisation analytics API: it requires an Admin API key, and the Admin API is
unavailable for individual accounts.

