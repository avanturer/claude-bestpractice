// Card 0221: the built-in agents put on Sonnet are the library's list, by profile (`on_sonnet` in
// `claude-bp-mod settings`); the module's own list is only for an answer without one. Both profiles
// list Explore and general-purpose; the answer below leaves general-purpose out to show whose list rules.
import { expect, test } from 'claude-code/testing'

type On = (event: string, ...rest: unknown[]) => unknown

function answering(settings: Record<string, unknown>) {
  return async () => ({ value: { exitCode: 0, stdout: JSON.stringify(settings), stderr: '',
    isStdoutTruncated: false, isStderrTruncated: false } })
}

function aBuiltIn(subagentType: string) {
  return { prompt: 'survey it', description: 'survey', subagentType, tool_use_id: 'toolu_test',
    provider: { plugin: 'engine', tier: 'core' as const }, parentModel: 'opus', background: false, fork: false }
}

function modelOf(on: On): () => string {
  let started = ''
  on('session.cwd', async () => ({ value: '/work/repo' }))
  on('session.id', async () => ({ value: 'session-1' }))
  on('agent.spawn', async ($inner: unknown, e: { model?: string }) => {
    started = e.model ?? ''
    return { model: started }
  })
  return () => started
}

test('a general-purpose agent the library\'s list leaves out runs on the founder\'s model, and Explore on Sonnet', async ($, on) => {
  on('process.run', answering({ enabled: true, subagent_min_model: '', on_sonnet: ['Explore'] }))
  const started = modelOf(on as On)
  await $.agent.spawn(aBuiltIn('general-purpose'))
  expect(started()).toBe('')
  await $.agent.spawn(aBuiltIn('Explore'))
  expect(started()).toBe('sonnet')
})
