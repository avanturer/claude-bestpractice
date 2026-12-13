// The hooks module, driven the way a session drives it, with the library and the tools stubbed:
// `claude plugin test plugin` runs these with no process, network or file system.
import { expect, mock, test } from 'claude-code/testing'

const LONG = 'PASSED\n'.repeat(2_000)

function library(answers: Record<string, unknown>) {
  return async ($: unknown, e: { argv: readonly string[] }) => {
    const asked = e.argv[e.argv.length - 1] ?? ''
    const answer = asked in answers ? answers[asked] : {}
    return { value: { exitCode: 0, stdout: JSON.stringify(answer), stderr: '', isStdoutTruncated: false, isStderrTruncated: false } }
  }
}

type On = (event: string, ...rest: unknown[]) => unknown

// `/sessions` as the founder types it: Claude Code 2.1.325 hands `command.run` where it came
// from and where its answer shows.
const SESSIONS_TYPED = {
  command: 'sessions', args: '', origin: { kind: 'composer' }, presentation: { isFullscreen: false, columns: 120 },
} as const

// An Agent call's spawn as Claude Code 2.1.325 makes it: a built-in agent, in the foreground.
function spawned(task: { prompt: string, description: string, subagentType: string, model?: string }) {
  return { ...task, tool_use_id: 'toolu_test', provider: { plugin: 'engine', tier: 'core' as const },
    parentModel: 'opus', background: false, fork: false }
}

function inASession(on: On) {
  on('session.cwd', async () => ({ value: '/work/repo' }))
  on('session.id', async () => ({ value: 'session-1' }))
}

// The count is asked unawaited, so an expansion never waits on a process: a test gives that
// work the turns of the event loop it takes, and no more.
async function settled(done: () => boolean) {
  for (let turn = 0; turn < 1_000 && !done(); turn += 1) await Promise.resolve()
}

// Decision 0203: no Bash result is rewritten. A long run, and one Claude Code saved to a file,
// reach the model as Claude Code made them, and no call costs a process.
test('a long run, or one Claude Code saved, comes back as it was and the library is never asked', async ($, on) => {
  inASession(on as On)
  let asked = 0
  on('process.run', async () => { asked += 1; return { value: { exitCode: 0, stdout: JSON.stringify({ stdout: '[digest]' }), stderr: '', isStdoutTruncated: false, isStderrTruncated: false } } })
  const saved = '/home/u/.claude/projects/p/tool-results/b1.txt'
  on('tool.call', { tool: 'Bash' }, async () =>
    ({ result: { stdout: LONG, stderr: '', interrupted: false, persistedOutputPath: saved, persistedOutputSize: 90_000 } }))
  const ran = await $.tool.call({ tool: 'Bash', command: 'pytest -v' })
  const result = (ran as { result: { stdout: string, persistedOutputPath?: string } }).result
  expect(result.stdout).toBe(LONG)
  expect(result.persistedOutputPath).toBe(saved)
  expect(asked).toBe(0)
})

test('a listing of agents says what each session is doing', async ($, on) => {
  inASession(on as On)
  on('process.run', library({ roster: { text: '  - fuddy-71: 0012 OTA banner (branch feat/ota)' } }))
  on('tool.call', { tool: 'ListAgents' }, async () => ({ result: { listing: 'fuddy-71\nfuddy-3f' } }))
  const ran = await $.tool.call({ tool: 'ListAgents' })
  expect((ran as { result: { listing: string } }).result.listing).toContain('fuddy-71: 0012 OTA banner')
})

test('a subagent named below the founder\'s floor runs on the floor', async ($, on) => {
  inASession(on as On)
  on('process.run', library({ settings: { enabled: true, subagent_min_model: 'sonnet' } }))
  let started = ''
  on('agent.spawn', async ($inner: unknown, e: { model?: string }) => {
    started = e.model ?? ''
    return { model: started }
  })
  await $.agent.spawn(spawned({ prompt: 'find the config', description: 'find', subagentType: 'Explore', model: 'haiku' }))
  expect(started).toBe('sonnet')
})

test('a subagent at or above the floor runs on what it named', async ($, on) => {
  inASession(on as On)
  on('process.run', library({ settings: { enabled: true, subagent_min_model: 'sonnet' } }))
  let started = ''
  on('agent.spawn', async ($inner: unknown, e: { model?: string }) => {
    started = e.model ?? ''
    return { model: started }
  })
  await $.agent.spawn(spawned({ prompt: 'design it', description: 'design', subagentType: 'Plan', model: 'opus' }))
  expect(started).toBe('opus')
})

// The model the spawn goes on with, as the next hook in line receives it; '' where it names none.
function spawnedOn(on: On): () => string {
  let started = ''
  on('agent.spawn', async ($inner: unknown, e: { model?: string }) => {
    started = e.model ?? ''
    return { model: started }
  })
  return () => started
}

test('an Explore that names no model runs on Sonnet, whatever model the session runs on', async ($, on) => {
  inASession(on as On)
  on('process.run', library({ settings: { enabled: true, subagent_min_model: 'haiku' } }))
  const started = spawnedOn(on as On)
  await $.agent.spawn({ ...spawned({ prompt: 'find the config', description: 'find', subagentType: 'Explore' }),
    parentModel: 'claude-fable-5' })
  expect(started()).toBe('sonnet')
})

test('an Explore the founder defined in their own settings runs on the model its definition names', async ($, on) => {
  inASession(on as On)
  on('process.run', library({ settings: { enabled: true, subagent_min_model: 'haiku' } }))
  const started = spawnedOn(on as On)
  // As Claude Code 2.1.333 hands a spawn of .claude/agents/Explore.md: its `model` is the call's
  // alone, so the definition's model is not in the event, and `provider` says whose agent it is.
  for (const provider of [{ plugin: 'project', tier: 'user' as const }, { plugin: 'user', tier: 'user' as const }]) {
    await $.agent.spawn({ ...spawned({ prompt: 'find the config', description: 'find', subagentType: 'Explore' }),
      provider })
    expect(started()).toBe('')
  }
})

test('an Explore the session named a model for runs on that model', async ($, on) => {
  inASession(on as On)
  on('process.run', library({ settings: { enabled: true, subagent_min_model: 'haiku' } }))
  const started = spawnedOn(on as On)
  await $.agent.spawn(spawned({ prompt: 'find the config', description: 'find', subagentType: 'Explore', model: 'opus' }))
  expect(started()).toBe('opus')
})

test('an Explore that names no model still runs no lower than the founder\'s floor', async ($, on) => {
  inASession(on as On)
  on('process.run', library({ settings: { enabled: true, subagent_min_model: 'opus' } }))
  const started = spawnedOn(on as On)
  await $.agent.spawn(spawned({ prompt: 'find the config', description: 'find', subagentType: 'Explore' }))
  expect(started()).toBe('opus')
})

test('a general-purpose agent that names no model runs on Sonnet, like an Explore', async ($, on) => {
  inASession(on as On)
  on('process.run', library({ settings: { enabled: true, subagent_min_model: 'haiku' } }))
  const started = spawnedOn(on as On)
  await $.agent.spawn({ ...spawned({ prompt: 'survey it', description: 'survey', subagentType: 'general-purpose' }),
    parentModel: 'claude-opus-5' })
  expect(started()).toBe('sonnet')
  await $.agent.spawn(spawned({ prompt: 'survey it', description: 'survey', subagentType: 'general-purpose', model: 'opus' }))
  expect(started()).toBe('opus')
})

test('a Plan or another plugin\'s agent that names no model is left to Claude Code', async ($, on) => {
  inASession(on as On)
  on('process.run', library({ settings: { enabled: true, subagent_min_model: 'sonnet' } }))
  const started = spawnedOn(on as On)
  for (const subagentType of ['Plan', 'someplugin:Explore', 'someplugin:general-purpose']) {
    await $.agent.spawn(spawned({ prompt: 'design it', description: 'design', subagentType }))
    expect(started()).toBe('')
  }
})

const SESSIONS_PANE = {
  plugin: 'vibecode-bestway',
  component: 'Pane',
  requestId: 'sessions',
  props: {
    title: 'Sessions',
    isFocused: false,
    bodyColumns: 80,
    placement: 'dock',
    scroll: { offset: 0, bodyRows: 20 },
    view: {},
  },
} as const

const BOARD = {
  line: 'vibecode-bestway · 2 other session(s) · #297 wait for your `+merge`',
  rows: ['ledger-export-3c: 0006 Add CSV export · feat/export', '#297 on feat/x: ready to merge'],
}

function statusLines(on: On): (string | undefined)[] {
  const shown: (string | undefined)[] = []
  on('ui.status', async ($: unknown, e: { text: string | undefined }) => {
    shown.push(e.text)
    return { value: undefined }
  })
  return shown
}

test('the founder sees the board as a status line, which the model is never sent', async ($, on) => {
  inASession(on as On)
  on('process.run', library({ board: BOARD }))
  on('ui.open', async () => ({ value: { isPlaced: true } }))
  const shown = statusLines(on as On)
  await $.command.run(SESSIONS_TYPED)
  expect(shown).toContain(BOARD.line)
})

test('the sessions pane draws a row for each session and pull request, in the terminal and VS Code', async ($, on) => {
  inASession(on as On)
  on('process.run', library({ board: BOARD }))
  on('ui.open', async () => ({ value: { isPlaced: true } }))
  statusLines(on as On)
  await $.command.run(SESSIONS_TYPED)
  for (const surface of ['terminal', 'vscode'] as const) {
    const ui = await $.ui.mount({ ...SESSIONS_PANE, surface })
    expect((await ui.find({ type: 'Text', text: /ledger-export-3c/ }))?.text).toBe(BOARD.rows[0])
    expect((await ui.find({ type: 'Text', text: /#297/ }))?.text).toBe(BOARD.rows[1])
    await ui.unmount()
  }
})

test('a board the library has nothing for clears the line, as enabled off does', async ($, on) => {
  inASession(on as On)
  on('process.run', library({ board: {} }))
  on('ui.open', async () => ({ value: { isPlaced: true } }))
  const shown = statusLines(on as On)
  await $.command.run(SESSIONS_TYPED)
  expect(shown).toEqual([undefined])
})

function ran(exitCode: number, stdout: string) {
  return { value: { exitCode, stdout, stderr: '', isStdoutTruncated: false, isStderrTruncated: false } }
}

function ended(agentId?: string) {
  return { answer: 'done', durationMs: 1, isAborted: false, turnId: agentId ?? 'main', reason: 'answer' as const,
    ...(agentId ? { agentId } : {}) }
}

test('an agent\'s turn ending reads no board, and the session\'s own turn ending does', async ($, on) => {
  inASession(on as On)
  const clock = mock.clock(on as never)
  const asked: string[] = []
  on('process.run', async ($$: unknown, e: { argv: readonly string[] }) => {
    asked.push(e.argv[e.argv.length - 1] ?? '')
    return ran(0, JSON.stringify(BOARD))
  })
  on('turn.complete', async () => ({ text: 'done' }))
  statusLines(on as On)
  await $.turn.complete(ended('a4d2c8f1e0b3a297'))
  await clock.advance(1)
  expect(asked.filter((what) => what === 'board')).toHaveLength(0)
  await $.turn.complete(ended())
  await clock.advance(1)
  expect(asked.filter((what) => what === 'board')).toHaveLength(1)
})

test('a board read that failed leaves the line as it was, rather than saying nothing is here', async ($, on) => {
  inASession(on as On)
  let exitCode = 0
  on('process.run', async () => ran(exitCode, JSON.stringify(BOARD)))
  on('ui.open', async () => ({ value: { isPlaced: true } }))
  const shown = statusLines(on as On)
  await $.command.run(SESSIONS_TYPED)
  exitCode = 1
  await $.command.run(SESSIONS_TYPED)
  expect(shown).toEqual([BOARD.line])
  const ui = await $.ui.mount({ ...SESSIONS_PANE, surface: 'terminal' })
  expect((await ui.find({ type: 'Text', text: /ledger-export-3c/ }))?.text).toBe(BOARD.rows[0])
  await ui.unmount()
})

test('a board read that timed out leaves the line as it was', async ($, on) => {
  inASession(on as On)
  let late = false
  on('process.run', async () => {
    if (late) throw new Error('still running after 20000 ms')
    return ran(0, JSON.stringify(BOARD))
  })
  on('ui.open', async () => ({ value: { isPlaced: true } }))
  const shown = statusLines(on as On)
  await $.command.run(SESSIONS_TYPED)
  late = true
  await $.command.run(SESSIONS_TYPED)
  expect(shown).toEqual([BOARD.line])
})

test('an older board answering after a newer one is not drawn over it', async ($, on) => {
  inASession(on as On)
  const clock = mock.clock(on as never)
  const NEWER = { line: 'vibecode-bestway · no other session', rows: [] }
  let reads = 0
  on('process.run', async () => {
    reads += 1
    if (reads === 1) {
      await clock.sleep(5_000)
      return ran(0, JSON.stringify(BOARD))
    }
    return ran(0, JSON.stringify(NEWER))
  })
  on('turn.complete', async () => ({ text: 'done' }))
  const shown = statusLines(on as On)
  await $.turn.complete(ended())
  await $.turn.complete(ended())
  await clock.advance(10_000)
  expect(shown).toEqual([NEWER.line])
})


// Poll as Claude Code 2.1.334 answers it when this call delivered nothing, and in the session whose
// input has closed: the two answers that say a Poll after it is empty too.
const NO_EVENTS = '(no pending events)'
const NO_EVENTS_CLOSED = `${NO_EVENTS} No script or background task of this session is still due to report, and its input has closed, so no event can arrive.`
const POLL_AGAIN = 'The last Poll delivered nothing and no script this session started in this turn is still running: agent results and held messages reach you only after the turn ends. End the turn; they start the next one.'

// Poll's answer as core gives it in 2.1.334: its record's `content` is the text the model reads,
// which core also hands on as `text`.
function pollAnswer(text: string) {
  return { result: { content: text, eventCount: text.startsWith('<event') ? 1 : 0, remainingWakeCount: 0 }, text }
}

// Poll answered as core answers it, each call the next text of `answers` (the last one repeats);
// the returned count is how many calls reached it.
function polled(on: On, answers: readonly string[]): () => number {
  let calls = 0
  on('tool.call', { tool: 'Poll' }, async () => {
    const text = answers[Math.min(calls, answers.length - 1)] ?? ''
    calls += 1
    return pollAnswer(text)
  })
  return () => calls
}

function answeredBy(on: On, answer: () => string): () => number {
  let calls = 0
  on('tool.call', { tool: 'Poll' }, async () => {
    calls += 1
    return pollAnswer(answer())
  })
  return () => calls
}

function refused(answer: unknown): string | undefined {
  return (answer as { deny?: string }).deny
}

test('a Poll right after an empty one is refused with the reason, and never reaches Claude Code', async ($, on) => {
  inASession(on as On)
  const calls = polled(on as On, [NO_EVENTS])
  expect(refused(await $.tool.call({ tool: 'Poll' }))).toBeUndefined()
  expect(refused(await $.tool.call({ tool: 'Poll' }))).toBe(POLL_AGAIN)
  expect(calls()).toBe(1)
})

test('the closed-input empty answer counts as empty too', async ($, on) => {
  inASession(on as On)
  const calls = polled(on as On, [NO_EVENTS_CLOSED])
  await $.tool.call({ tool: 'Poll' })
  expect(refused(await $.tool.call({ tool: 'Poll' }))).toBe(POLL_AGAIN)
  expect(calls()).toBe(1)
})

test('a Poll that delivered anything else, even the empty words with more, lets the next one through', async ($, on) => {
  inASession(on as On)
  let delivered = ''
  const calls = answeredBy(on as On, () => delivered)
  const others = [`${NO_EVENTS} `, `${NO_EVENTS}\n<event kind="repl-eval">done</event>`, '<event kind="repl-eval">done</event>', '']
  for (const other of others) {
    delivered = other
    await $.tool.call({ tool: 'Poll' })
    expect(refused(await $.tool.call({ tool: 'Poll' }))).toBeUndefined()
  }
  expect(calls()).toBe(2 * others.length)
})

test('the refusal comes once in a row: the Poll after it reaches Claude Code', async ($, on) => {
  inASession(on as On)
  const calls = polled(on as On, [NO_EVENTS])
  await $.tool.call({ tool: 'Poll' })
  expect(refused(await $.tool.call({ tool: 'Poll' }))).toBe(POLL_AGAIN)
  expect(refused(await $.tool.call({ tool: 'Poll' }))).toBeUndefined()
  expect(calls()).toBe(2)
  expect(refused(await $.tool.call({ tool: 'Poll' }))).toBe(POLL_AGAIN)
  expect(calls()).toBe(2)
})

test('any other tool call between two Polls lets the second through', async ($, on) => {
  inASession(on as On)
  const calls = polled(on as On, [NO_EVENTS])
  on('tool.call', { tool: 'Read' }, async () => ({ result: { file: 'README.md' } }))
  ;(on as On)('tool.call', { tool: 'REPL' }, async () => ({ result: '(dispatched #7)' }))
  await $.tool.call({ tool: 'Poll' })
  for (const between of [{ tool: 'Read', file_path: '/work/repo/README.md' }, { tool: 'REPL', code: '1 + 1' }]) {
    await $.tool.call(between as never)
    expect(refused(await $.tool.call({ tool: 'Poll' }))).toBeUndefined()
  }
  expect(calls()).toBe(3)
})

test('an empty Poll in one loop refuses nothing in another', async ($, on) => {
  inASession(on as On)
  const calls = polled(on as On, [NO_EVENTS])
  await $.tool.call({ tool: 'Poll' })
  expect(refused(await $.tool.call({ tool: 'Poll', agentId: 'a4d2c8f1e0b3a297' } as never))).toBeUndefined()
  expect(refused(await $.tool.call({ tool: 'Poll' }))).toBe(POLL_AGAIN)
  expect(calls()).toBe(2)
})

// A subagent's own agents' results reach it within its turn, and the end of its turn is its hand-back
// to the session that started it: in one chat a subagent whose nine agents still ran was refused
// three Polls, slept on their output files instead, and its parent was notified three times more.
test('a subagent\'s Poll is never refused: its agents\' results reach it before its turn ends', async ($, on) => {
  inASession(on as On)
  const calls = polled(on as On, [NO_EVENTS])
  const inAnAgent = { tool: 'Poll', agentId: 'a7683410a84d5497f' } as never
  await $.tool.call(inAnAgent)
  expect(refused(await $.tool.call(inAnAgent))).toBeUndefined()
  expect(refused(await $.tool.call(inAnAgent))).toBeUndefined()
  expect(refused(await $.tool.call({ tool: 'Poll' }))).toBeUndefined()
  expect(calls()).toBe(4)
})

test('a Poll that failed with the empty words is not remembered as empty', async ($, on) => {
  inASession(on as On)
  let calls = 0
  on('tool.call', { tool: 'Poll' }, async () => {
    calls += 1
    return calls === 1 ? { isError: true, result: NO_EVENTS, text: NO_EVENTS } : pollAnswer(NO_EVENTS)
  })
  await $.tool.call({ tool: 'Poll' })
  expect(refused(await $.tool.call({ tool: 'Poll' }))).toBeUndefined()
  expect(calls).toBe(2)
})

test('a new turn lets the first Poll in it through', async ($, on) => {
  inASession(on as On)
  const calls = polled(on as On, [NO_EVENTS])
  on('turn.start', async ($: unknown, e: { turnId: string }) => ({ turnId: e.turnId }))
  await $.tool.call({ tool: 'Poll' })
  await $.turn.start({ text: 'what is the status?', turnId: 'turn-2' })
  expect(refused(await $.tool.call({ tool: 'Poll' }))).toBeUndefined()
  expect(calls()).toBe(2)
})

test('a Poll that failed beneath goes on as it failed, and is not remembered as empty', async ($, on) => {
  inASession(on as On)
  let calls = 0
  on('tool.call', { tool: 'Poll' }, async () => {
    calls += 1
    if (calls === 1) throw new Error('the harness failed')
    return pollAnswer(NO_EVENTS)
  })
  const first = await $.tool.call({ tool: 'Poll' }).then((answer) => answer, (error: unknown) => ({ thrown: String(error) }))
  expect(first).toHaveProperty('thrown')
  expect(refused(await $.tool.call({ tool: 'Poll' }))).toBeUndefined()
  expect(calls).toBe(2)
})
