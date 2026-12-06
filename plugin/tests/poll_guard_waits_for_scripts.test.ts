// Card 0226: the empty-Poll guard refuses a Poll only when no script this turn dispatched is still
// running, and its refusal says so. Every shape below is what Claude Code 2.1.337 handed a hooks
// module in a live Code Mode session (probed 06.12): REPL's record for a script that runs on past
// the call, Poll's answer, and the queue message that carries a script's end (`session.append`,
// door "queue"). In 82 of the 94 refusals of 02-06.12 a script of the session was still running.
import { expect, test } from 'claude-code/testing'

type On = (event: string, ...rest: unknown[]) => unknown

const NO_EVENTS = '(no pending events)'

function inASession(on: On) {
  on('session.cwd', async () => ({ value: '/work/repo' }))
  on('session.id', async () => ({ value: 'session-1' }))
  on('turn.start', async ($: unknown, e: { turnId: string }) => ({ turnId: e.turnId }))
}

// REPL's record for a script that runs on past the call: its number in `evalId` and in the text.
function dispatching(on: On, ids: readonly number[]) {
  let at = 0
  on('tool.call', { tool: 'REPL' }, async () => {
    const id = ids[Math.min(at, ids.length - 1)] ?? 0
    at += 1
    const text = `(dispatched #${id})`
    return { result: { code: 'await sleep(5000)', result: text, stdout: '', stderr: '', evalId: id, asyncDispatched: true }, text }
  })
}

// The event that ends script `id`, as Claude Code writes it.
function ended(id: number, status = 'settled'): string {
  return `<event kind="repl-eval" at="2026-12-06T18:42:12.224Z" eval="${id}" ms="306" status="${status}"></event>`
}

// The queue message Claude Code appends when a script ends, mid-turn or between Polls.
function endQueued(id: number, status = 'settled') {
  return { message: { type: 'user', role: 'user', content: [{ type: 'text', text: ended(id, status) }] },
    door: 'queue', origin: { kind: 'engine' }, uuid: `queued-${id}` }
}

// Poll's answer when it delivered the end of script `id`, nonce line and all.
function pollDelivering(id: number): string {
  return '<system>authentic event nonces for this delivery: Zt2XdW8T</system>\n' +
    `<event nonce="Zt2XdW8T" kind="repl-eval" at="2026-12-06T18:44:54.016Z" eval="${id}" ms="385" status="settled">\n` +
    '<result>done</result>\n</event>'
}

function pollAnswer(text: string) {
  return { result: { content: text, eventCount: text.startsWith('<') ? 1 : 0, remainingWakeCount: 0 }, text }
}

// Poll answered as core answers it, each call the next text of `answers` (the last one repeats).
function polled(on: On, answers: readonly string[]): () => number {
  let calls = 0
  on('tool.call', { tool: 'Poll' }, async () => {
    const text = answers[Math.min(calls, answers.length - 1)] ?? ''
    calls += 1
    return pollAnswer(text)
  })
  return () => calls
}

function refused(answer: unknown): string | undefined {
  return (answer as { deny?: string }).deny
}

test('a Poll after an empty one reaches Claude Code while a script this turn dispatched still runs', async ($, on) => {
  inASession(on as On)
  dispatching(on as On, [12])
  const calls = polled(on as On, [NO_EVENTS])
  await $.tool.call({ tool: 'REPL', code: 'await sleep(5000)' } as never)
  expect(refused(await $.tool.call({ tool: 'Poll' }))).toBeUndefined()
  expect(refused(await $.tool.call({ tool: 'Poll' }))).toBeUndefined()
  expect(calls()).toBe(2)
})

test('every empty Poll goes through until the script ends, and once its end is queued the refusal comes back and names scripts', async ($, on) => {
  inASession(on as On)
  dispatching(on as On, [12])
  const calls = polled(on as On, [NO_EVENTS])
  await $.tool.call({ tool: 'REPL', code: 'await sleep(5000)' } as never)
  for (let poll = 0; poll < 3; poll += 1) expect(refused(await $.tool.call({ tool: 'Poll' }))).toBeUndefined()
  await $.session.append(endQueued(12) as never)
  expect(refused(await $.tool.call({ tool: 'Poll' }))).toMatch(/script/)
  expect(calls()).toBe(3)
})

test('a script whose end a Poll delivered is waited for no longer', async ($, on) => {
  inASession(on as On)
  dispatching(on as On, [12])
  const calls = polled(on as On, [pollDelivering(12), NO_EVENTS])
  await $.tool.call({ tool: 'REPL', code: 'await sleep(5000)' } as never)
  expect(refused(await $.tool.call({ tool: 'Poll' }))).toBeUndefined()
  expect(refused(await $.tool.call({ tool: 'Poll' }))).toBeUndefined()
  expect(refused(await $.tool.call({ tool: 'Poll' }))).toMatch(/script/)
  expect(calls()).toBe(2)
})

test('a script Claude Code reports lost is waited for no longer', async ($, on) => {
  inASession(on as On)
  dispatching(on as On, [12])
  polled(on as On, [NO_EVENTS])
  await $.tool.call({ tool: 'REPL', code: 'await sleep(5000)' } as never)
  await $.session.append(endQueued(12, 'lost') as never)
  await $.tool.call({ tool: 'Poll' })
  expect(refused(await $.tool.call({ tool: 'Poll' }))).toMatch(/script/)
})

test('of two scripts, the end of one keeps the Polls going, and the end of both brings the refusal back', async ($, on) => {
  inASession(on as On)
  dispatching(on as On, [3, 4])
  const calls = polled(on as On, [NO_EVENTS])
  await $.tool.call({ tool: 'REPL', code: 'await sleep(5000)' } as never)
  await $.tool.call({ tool: 'REPL', code: 'await sleep(9000)' } as never)
  await $.session.append(endQueued(3) as never)
  await $.tool.call({ tool: 'Poll' })
  expect(refused(await $.tool.call({ tool: 'Poll' }))).toBeUndefined()
  await $.session.append(endQueued(4) as never)
  expect(refused(await $.tool.call({ tool: 'Poll' }))).toMatch(/script/)
  expect(calls()).toBe(2)
})

test('a new turn forgets the scripts the turn before dispatched', async ($, on) => {
  inASession(on as On)
  dispatching(on as On, [12])
  const calls = polled(on as On, [NO_EVENTS])
  await $.tool.call({ tool: 'REPL', code: 'await sleep(5000)' } as never)
  await $.turn.start({ text: 'and now?', turnId: 'turn-2' })
  await $.tool.call({ tool: 'Poll' })
  expect(refused(await $.tool.call({ tool: 'Poll' }))).toMatch(/script/)
  expect(calls()).toBe(1)
})

test('a REPL call that answered with its result left no script running', async ($, on) => {
  inASession(on as On)
  ;(on as On)('tool.call', { tool: 'REPL' }, async () =>
    ({ result: { code: '1 + 1', result: '2', stdout: '', stderr: '', evalId: 7, asyncDispatched: false }, text: '2' }))
  const calls = polled(on as On, [NO_EVENTS])
  await $.tool.call({ tool: 'REPL', code: '1 + 1' } as never)
  await $.tool.call({ tool: 'Poll' })
  expect(refused(await $.tool.call({ tool: 'Poll' }))).toMatch(/script/)
  expect(calls()).toBe(1)
})
