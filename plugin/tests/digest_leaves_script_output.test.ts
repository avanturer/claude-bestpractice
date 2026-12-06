// Card 0227: the digest leaves whole the output of a Bash call a REPL script made. The script reads
// that output as data, `.json()` and `.text()` included; a digest in its place broke a script's
// JSON parse in you_kassa on 04.12 and cut a probe's records here on 06.12. Claude Code 2.1.337 gives
// such a call a `tool_use_id` that starts with `repl_` (live probe 06.12; 8857 of 8857 script calls
// in the transcripts of 02-06.12), and every call the model makes itself one that starts with `toolu_`.
import { expect, test } from 'claude-code/testing'

type On = (event: string, ...rest: unknown[]) => unknown

const LONG = 'PASSED\n'.repeat(2_000)
const IN_A_SCRIPT = 'repl_6b1f0c2e-58a4-4d0e-9c47-2f1d3a8e7b90'

function inASession(on: On) {
  on('session.cwd', async () => ({ value: '/work/repo' }))
  on('session.id', async () => ({ value: 'session-1' }))
}

// The library, counting how often it is asked; it would answer with a digest.
function library(on: On): () => number {
  let asked = 0
  on('process.run', async () => {
    asked += 1
    return { value: { exitCode: 0, stdout: JSON.stringify({ stdout: '[digest] 10153 passed' }), stderr: '', isStdoutTruncated: false, isStderrTruncated: false } }
  })
  return () => asked
}

test('a long run a REPL script made comes back to the script whole, and the library is never asked', async ($, on) => {
  inASession(on as On)
  const asked = library(on as On)
  on('tool.call', { tool: 'Bash' }, async () => ({ result: { stdout: LONG, stderr: '', interrupted: false } }))
  const ran = await $.tool.call({ tool: 'Bash', command: 'pytest -v', tool_use_id: IN_A_SCRIPT } as never)
  const stdout = (ran as { result: { stdout: string } }).result.stdout
  expect(stdout.slice(0, 40)).toBe(LONG.slice(0, 40))
  expect(stdout.length).toBe(LONG.length)
  expect(asked()).toBe(0)
})

test('a script\'s run whose output Claude Code saved to a file keeps the file\'s path', async ($, on) => {
  inASession(on as On)
  const asked = library(on as On)
  const saved = '/home/u/.claude/projects/p/tool-results/b1.txt'
  on('tool.call', { tool: 'Bash' }, async () =>
    ({ result: { stdout: 'PASSED\n', stderr: '', interrupted: false, persistedOutputPath: saved, persistedOutputSize: 90_000 } }))
  const ran = await $.tool.call({ tool: 'Bash', command: 'pytest -v', tool_use_id: IN_A_SCRIPT } as never)
  expect((ran as { result: { persistedOutputPath?: string } }).result.persistedOutputPath).toBe(saved)
  expect(asked()).toBe(0)
})
