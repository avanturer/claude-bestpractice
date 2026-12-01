// The hooks module of claude-bestpractice: the part of the plugin that runs inside Claude Code.
//
// It changes what the model reads, which no settings hook can: a long successful command result
// becomes a digest with the whole kept on disk (decision 0048), a listing of the agents a session
// can message says what each session on the repository is doing (decision 0050), a subagent runs
// no lower than the founder's floor (decision 0051) and an Explore that names no model on Sonnet,
// and the founder sees the board beside the
// chat, a status line and a pane the model is never sent (decision 0076). Which search a session
// uses is the founder's own rule's to say, not this module's (decision 0145).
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
// The built-in searcher, as Claude Code names it in `subagentType` and `provider`, and the model
// it runs on when the call names none. Unnamed it runs on the session's own model, Opus under a
// Fable or Opus chat, and `CLAUDE_CODE_SUBAGENT_MODEL` does not move it: it reads excerpts to
// locate code, and Sonnet finds what Opus finds. A model the call names is kept; the founder's
// floor still applies. An Explore the founder defined in .claude/agents comes as `provider`
// `project` or `user` (2.1.333), and its definition's model is not in the event: a model set
// here would replace it, so that one is left to Claude Code.
const EXPLORE = 'Explore'
const BUILT_IN = 'engine'
const EXPLORE_MODEL = 'sonnet'
// The pane the founder opens with `/sessions`, and how often the board is read again besides the
// end of every turn: a session that only waits still sees a sibling's pull request come in.
const BOARD_PANE = 'sessions'
const BOARD_EVERY_MS = 60_000
// A skill's file or a command's: what a session reads to follow one without the Skill tool.
const SKILL_FILE = /(?:^|[\\/])SKILL\.md$|[\\/]\.claude[\\/]commands[\\/].+\.md$/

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

  // Each time a skill is read, counted where `claude-bp status` reports it: a skill nobody's
  // request reaches is always-on context bought for nothing (decision 0080), and every skill a
  // session can load is counted, not only this plugin's (#364).
  on('skill.prompt', async ($, e, next) => {
    const expanded = await next(e)
    void ask($, 'skill', { skill: e.skill, plugin: e.pluginName ?? '', source: e.source, path: e.path ?? '' })
    return expanded
  }).catch(async ($, e, next) => next(e))

  // A skill followed by reading its file, which no `skill.prompt` sees: a rule that says
  // "read .claude/skills/x/SKILL.md" sends sessions there, 17 times in a month for one.
  on('tool.call', { tool: 'Read' }, async ($, e, next) => {
    const ran = await next(e)
    if (succeeded(ran) && SKILL_FILE.test(e.file_path)) void ask($, 'skill-read', { path: e.file_path })
    return ran
  }).catch(async ($, e, next) => next(e))

  on('agent.spawn', async ($, e, next) => {
    if (e.fork) return next(e)
    const floor = String((await ask($, 'settings', {})).subagent_min_model ?? '')
    const searcher = e.subagentType === EXPLORE && e.provider?.plugin === BUILT_IN
    const asked = e.model || (searcher ? EXPLORE_MODEL : e.model)
    const named = asked ? tierOf(asked) : -1
    const model = named >= 0 && named < TIERS.indexOf(floor) ? floor : asked
    const map = await ask($, 'map', { task: `${e.description}\n${e.prompt}` })
    const prompt = typeof map.text === 'string' && map.text !== '' ? `${e.prompt}\n\n${map.text}` : e.prompt
    return next({ ...e, model, prompt })
  }).catch(async ($, e, next) => next(e))
}
