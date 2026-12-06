// The hooks module of claude-bestpractice: the part of the plugin that runs inside Claude Code.
//
// It changes what the model reads, which no settings hook can: a long successful command result
// becomes a digest with the whole kept on disk (decision 0048), a listing of the agents a session
// can message says what each session on the repository is doing (decision 0050), a subagent runs
// no lower than the founder's floor (decision 0051) and an Explore or a general-purpose that names
// no model on Sonnet,
// and the founder sees the board beside the
// chat, a status line and a pane the model is never sent (decision 0076). A Poll of the session's
// own loop right after an empty one is refused once: what it waits for comes only once the turn
// ends (decision 0171).
// Which search a session uses is the founder's own rule's to say, not this module's (decision 0145).
// What any of that should be is asked of the plugin's Python library through
// `bin/claude-bp-mod`; whatever goes wrong here leaves the call as Claude Code made it.
import type { EngineInterface, Register, RenderElement, RenderNode, ToolCallResult } from 'claude-code'

// Below this a Bash result is not worth a process: `digest.MIN_CHARS` in the library.
const MIN_CHARS = 6_000
// How long one question to the library may take before the result goes on as it was.
const ASK_MS = 20_000
// How Python is started where `python3` is not a program, as `bin/*.cmd` start it on Windows.
const PYTHONS: readonly (readonly string[])[] = [['python3'], ['py', '-3'], ['python']]
// What a shell answers for a program it cannot find, on POSIX and on Windows.
const NOT_FOUND = new Set([127, 9009])

// The tiers a subagent can name, cheapest first, as `spend.MODEL_TIERS` in the library has them.
const TIERS = ['haiku', 'sonnet', 'opus', 'fable']
// The built-in agents that run on Sonnet when the call names no model, as Claude Code names them in
// `subagentType` and `provider`. Unnamed, Explore and Plan run on the parent's model, which
// `CLAUDE_CODE_SUBAGENT_MODEL` alone does not change (sub-agents docs); a general-purpose runs on
// that variable where it is set: under the founder's `opus` one from a Sonnet chat ran on Opus
// (card 0114). A model the call names outranks both (2.1.251+), so the one set here holds for
// either. Explore reads excerpts to
// locate code, and Sonnet finds what Opus finds; general-purpose runs errands, and what goes into a
// branch is written by the `implementer`, on Opus (decision 0153). A model the call names is kept;
// the founder's floor still applies. One the founder defined in .claude/agents comes as `provider`
// `project` or `user` (2.1.333), and its definition's model is not in the event: a model set
// here would replace it, so that one is left to Claude Code. The list is the library's, by profile
// (`on_sonnet` in `claude-bp-mod settings`): under lite a general-purpose runs on the founder's
// model (decision 0197). This one is what an answer without it gets: an older library, a failed ask.
const ON_SONNET = ['Explore', 'general-purpose']
const BUILT_IN = 'engine'
const UNNAMED_MODEL = 'sonnet'
// The pane the founder opens with `/sessions`, and how often the board is read again besides the
// end of every turn: a session that only waits still sees a sibling's pull request come in.
const BOARD_PANE = 'sessions'
const BOARD_EVERY_MS = 60_000

// What Poll answers when it delivered nothing, as Claude Code 2.1.334 words it, the second where
// the session's input has closed. Whenever something is held for the end of the turn (an agent's
// result, a message) Poll answers this at once, and every Poll after it in the turn does the same:
// 121 in a row were seen in one session, five in six seconds at 508k of context (decision 0171).
const NO_EVENTS = '(no pending events)'
const EMPTY_POLLS = new Set([NO_EVENTS,
  `${NO_EVENTS} No script or background task of this session is still due to report, and its input has closed, so no event can arrive.`])
const POLL_AGAIN = 'The last Poll delivered nothing and no script this session started in this turn is still running: agent results and held messages reach you only after the turn ends. End the turn; they start the next one.'
// The loops (`loopOf`) whose last call was a Poll that delivered nothing. Any other call of the
// loop, a new turn of it, or the one refusal takes it off, so a misfire costs one error result.
const emptyPolled = new Set<string>()
// The scripts each loop dispatched in this turn (REPL answered "(dispatched #N)") whose end has not
// been seen. While one runs, a Poll after an empty one goes through: in 82 of the 94 refusals of
// 02-06.12 a script was still running, and 77 of them ended in that turn (card 0226).
const scripts = new Map<string, Set<number>>()

type BashRecord = {
  stdout?: string
  stderr?: string
  interrupted?: boolean
  isImage?: boolean
  backgroundTaskId?: string
  persistedOutputPath?: string
  persistedOutputSize?: number
}

type Answer = Record<string, unknown>

let python: readonly string[] | null = null
// The pane's rows as the library last gave them; a reload starts them over.
let boardRows: readonly string[] = []

// What a render hook answers. `h` is typed for any tag and answers `RenderNode | null |
// undefined`; a Box always draws an element, and anything else falls to the hook's `catch`.
function element(node: RenderNode | null | undefined): RenderElement {
  if (node === null || node === undefined || typeof node === 'string') throw new Error('no element drawn')
  return node
}

async function ask($: EngineInterface, what: string, request: Answer): Promise<Answer> {
  const script = `${$.plugin.root}/bin/claude-bp-mod`
  const body = JSON.stringify({ cwd: await $.session.cwd(), session: await $.session.id(), ...request })
  for (const interpreter of python ? [python] : PYTHONS) {
    const ran = await $.process.run([...interpreter, script, what], { stdin: body, timeoutMs: ASK_MS })
      .catch(() => null)
    if (ran === null || NOT_FOUND.has(ran.exitCode)) continue
    python = interpreter
    return ran.exitCode === 0 ? parsed(ran.stdout) : { failed: true }
  }
  // Nothing answered: no Python found, or the one found was cut off at `ASK_MS`.
  return { failed: true }
}

function parsed(text: string): Answer {
  try {
    const value: unknown = JSON.parse(text)
    return typeof value === 'object' && value !== null ? (value as Answer) : {}
  } catch (error) {
    return { error: String(error) }
  }
}

function succeeded(ran: ToolCallResult): boolean {
  return 'result' in ran && ran.result !== undefined && !ran.isError
}

function tierOf(model: string): number {
  const named = model.toLowerCase()
  return TIERS.findIndex((tier) => named === tier || named.includes(`-${tier}`))
}

function loopOf(e: { agentId?: string }): string {
  return e.agentId ?? ''
}

// Takes off `loop`'s scripts every repl-eval event in `text` ends: status settled or lost, as
// Claude Code 2.1.337 writes it; "late" is output after the end. `nonces`, when given, are the
// only ones that mark a delivered event; any other event-shaped text is quoted inside a body.
function forgetEnded(loop: string, text: string, nonces?: ReadonlySet<string>): void {
  const running = scripts.get(loop)
  if (running === undefined) return
  for (const tag of text.matchAll(/<event\b([^>]*)>/g)) {
    const attrs = new Map([...(tag[1] ?? '').matchAll(/([\w-]+)="([^"]*)"/g)].map((a) => [a[1], a[2]]))
    if (nonces !== undefined && !nonces.has(attrs.get('nonce') ?? '')) continue
    if (attrs.get('kind') !== 'repl-eval' || !['settled', 'lost'].includes(attrs.get('status') ?? '')) continue
    running.delete(Number(attrs.get('eval')))
  }
}

// The nonces Poll's answer names on its first line for the events it delivered.
function noncesOf(text: string): Set<string> {
  const line = /authentic event nonces for this delivery: ([^<\n—]*)/.exec(text)?.[1] ?? ''
  return new Set(line.split(/[\s,]+/).filter((nonce) => nonce !== ''))
}

// Reads the board again and shows it: the status line under the prompt, and the pane's rows if it
// is open. An empty answer, which is what `enabled off` and a directory outside every repository
// give, clears the line. A read that failed leaves the board as it was: drawn, it said nothing was
// here. Each read is numbered, so an older answer that lands after a newer one is not drawn over it.
let boardAsked = 0
let boardDrawn = 0

async function showTheBoard($: EngineInterface): Promise<void> {
  const mine = ++boardAsked
  const board = await ask($, 'board', {})
  if (board.failed === true || 'error' in board || mine < boardDrawn) return
  boardDrawn = mine
  $.ui.status(typeof board.line === 'string' && board.line !== '' ? board.line : undefined)
  boardRows = Array.isArray(board.rows) ? board.rows.filter((row): row is string => typeof row === 'string') : []
  $.ui.invalidate('ui.render')
}

export const register: Register = (on) => {
  on('tool.call', { tool: 'Bash' }, async ($, e, next) => {
    // A REPL script's call (Claude Code 2.1.337 gives it a `repl_` id) reads its output as data,
    // `.json()` included: a digest in its place broke a parse (card 0227, decision 0116 revised).
    if ((e as { tool_use_id?: string }).tool_use_id?.startsWith('repl_')) return next(e)
    const ran = await next(e)
    if (!succeeded(ran)) return ran
    const out = (ran as { result: BashRecord }).result
    const printed = (out.stdout ?? '').length + (out.stderr ?? '').length
    if (out.interrupted || out.isImage || out.backgroundTaskId) return ran
    if (printed < MIN_CHARS && !out.persistedOutputPath) return ran
    const answer = await ask($, 'digest', {
      command: e.command, stdout: out.stdout ?? '', stderr: out.stderr ?? '',
      persisted: out.persistedOutputPath ?? '',
    })
    if (typeof answer.stdout !== 'string' || answer.stdout === '') return ran
    const digested: BashRecord = { ...out, stdout: answer.stdout, stderr: '' }
    delete digested.persistedOutputPath
    delete digested.persistedOutputSize
    return { result: digested }
  }).catch(async ($, e, next) => next(e))

  on('tool.call', { tool: 'Poll' }, async ($, e, next) => {
    const loop = loopOf(e)
    // A subagent's loop is never refused (card 0136). Its own agents' results reach it within its
    // turn, and the end of its turn hands it back to the session that started it: refused while
    // nine of its agents ran, one slept on their output files, and its parent was woken three
    // times more by the turns their results then started.
    if (loop !== '') return next(e)
    if (emptyPolled.delete(loop) && (scripts.get(loop)?.size ?? 0) === 0) return { deny: POLL_AGAIN }
    const ran = await next(e)
    // Core's `text` is what the model read: Poll's record carries it as `content`, beside counts.
    const text = ran.text ?? ''
    if (!ran.isError) forgetEnded(loop, text, noncesOf(text))
    if (!ran.isError && EMPTY_POLLS.has(text)) emptyPolled.add(loop)
    return ran
  }).catch(async ($, e, next) => next(e))

  // Any other call of the loop forgets its empty Poll. Code Mode's own tools, Poll and REPL, reach
  // only a hook whose matcher names them, so REPL is forgotten by its own hook below.
  on('tool.call', async ($, e, next) => {
    if (e.tool !== 'Poll' && (e.tool as string) !== 'REPL') emptyPolled.delete(loopOf(e))
    return next(e)
  }).catch(async ($, e, next) => next(e))
  // Claude Code 2.1.334's table of tool names leaves REPL out, though its docs name this matcher.
  on('tool.call', { tool: 'REPL' } as never, async ($, e, next) => {
    const loop = loopOf(e)
    emptyPolled.delete(loop)
    const ran = await next(e)
    const record = (ran as { result?: { asyncDispatched?: boolean, evalId?: number } }).result
    const dispatched = /^\(dispatched #(\d+)\)/.exec(ran.text ?? '')?.[1]
    const id = record?.asyncDispatched === true ? record.evalId : dispatched === undefined ? undefined : Number(dispatched)
    if (id !== undefined) scripts.set(loop, (scripts.get(loop) ?? new Set<number>()).add(id))
    return ran
  }).catch(async ($, e, next) => next(e))

  // Every script's end, mid-turn ones no Poll delivers included, reaches the session as a message
  // Claude Code queues (door "queue"). It names no agent, so it ends the main loop's scripts.
  on('session.append', async ($, e, next) => {
    const appended = e as { door?: string, message?: { content?: unknown } }
    const content = appended.message?.content
    const parts = typeof content === 'string' ? [content]
      : Array.isArray(content) ? content.map((part) => (part as { text?: unknown }).text) : []
    if (appended.door === 'queue') for (const text of parts) if (typeof text === 'string') forgetEnded('', text)
    return next(e)
  }).catch(async ($, e, next) => next(e))

  on('turn.start', async ($, e, next) => {
    emptyPolled.delete(loopOf(e))
    scripts.delete(loopOf(e))
    return next(e)
  }).catch(async ($, e, next) => next(e))

  on('tool.call', { tool: 'ListAgents' }, async ($, e, next) => {
    const ran = await next(e)
    if (!succeeded(ran)) return ran
    const listed = (ran as { result: { listing?: unknown } }).result
    if (typeof listed.listing !== 'string') return ran
    const answer = await ask($, 'roster', {})
    if (typeof answer.text !== 'string' || answer.text === '') return ran
    return { result: { ...listed, listing: `${listed.listing}\n\n${answer.text}` } }
  }).catch(async ($, e, next) => next(e))

  on('session.start', async ($, e, next) => {
    const started = await next(e)
    await $.command.register({ name: BOARD_PANE, description: 'What every session on this repository is doing' })
    $.clock.every(BOARD_EVERY_MS, () => showTheBoard($))
    void showTheBoard($)
    return started
  }).catch(async ($, e, next) => next(e))

  on('turn.complete', async ($, e, next) => {
    const completed = await next(e)
    // The main loop's end only: an agent's run is a turn of its own, and reading the board at
    // each was a process per agent, from the agent's own tree.
    if (loopOf(e) === '') void showTheBoard($)
    return completed
  }).catch(async ($, e, next) => next(e))

  on('command.run', { command: BOARD_PANE }, async ($) => {
    await showTheBoard($)
    const opened = await $.ui.open({ id: BOARD_PANE, title: 'Sessions' })
    return { text: opened.isPlaced ? 'The sessions pane is open.' : 'The sessions pane opens where there is room.' }
  }).catch(async ($, e, next) => (next.called ? next(e) : { text: 'The sessions pane could not be read.' }))

  on('ui.render', { component: 'Pane', requestId: BOARD_PANE }, async ($, e) => {
    const { Box, Text } = $.ui.resolve(e)
    const rows = boardRows.length > 0 ? boardRows : ['No other session, pull request or red suite here.']
    return element(h(Box, { flexDirection: 'column' }, ...rows.map((row) => h(Text, null, row))))
  }).catch(async ($, e, next) => next(e))

  on('agent.spawn', async ($, e, next) => {
    if (e.fork) return next(e)
    const settings = await ask($, 'settings', {})
    const floor = String(settings.subagent_min_model ?? '')
    const onSonnet = Array.isArray(settings.on_sonnet) ? settings.on_sonnet.map(String) : ON_SONNET
    const builtIn = onSonnet.includes(e.subagentType) && e.provider?.plugin === BUILT_IN
    const asked = e.model || (builtIn ? UNNAMED_MODEL : e.model)
    const named = asked ? tierOf(asked) : -1
    const model = named >= 0 && named < TIERS.indexOf(floor) ? floor : asked
    return next({ ...e, model })
  }).catch(async ($, e, next) => next(e))
}
