import assert from 'node:assert/strict'
import test from 'node:test'
import { parseCommand, slashMenu } from '../src/slash.ts'

const chat = { thread: true, active: false, plan: false }
const names = (s, overrides = {}) => slashMenu(s, { ...chat, ...overrides }).map((c) => c.name)

test('show available commands and filter prefixes including full-width slash', () => {
  assert.deepEqual(names('/').slice(0, 2), ['plan', 'goal'])
  assert.deepEqual(names('／GO'), ['goal'])
  assert.deepEqual(names(' /pl'), ['plan', 'plugins'])
  assert.equal(slashMenu('/plan', { ...chat, plan: true })[0].label, '退出计划模式')
  assert.ok(!names('/', { thread: false }).includes('rename'))
  assert.ok(names('/', { active: true }).includes('stop'))
  assert.ok(!names('/', { active: true }).includes('compact'))
})
test('preserve multiline arguments without displaying suggestions', () => {
  assert.deepEqual(names('/plan something'), [])
  assert.deepEqual(parseCommand('/plan  step 1\n step 2'), { name: 'plan', argument: 'step 1\n step 2' })
  assert.deepEqual(parseCommand('／goal  写测试'), { name: 'goal', argument: '写测试' })
})
test('leave paths, ordinary prose and unrelated commands alone', () => {
  for (const s of ['/home/me', '/goal/file', '/plan.md', 'hey /plan', './goal', '/unknown', '//new']) {
    assert.deepEqual(names(s), [])
    assert.equal(parseCommand(s), undefined)
  }
})

test('offer only the relevant connection command and allow cancellation', () => {
  assert.deepEqual(names('/att'), ['attach'])
  assert.deepEqual(names('/det'), [])
  assert.deepEqual(names('/det', { connected: true, active: true }), ['detach'])
  assert.deepEqual(names('/att', { connected: true }), [])
  assert.deepEqual(names('/att', { thread: false }), [])
  assert.deepEqual(names('/det', { connected: true, archived: true }), [])
  assert.equal(
    slashMenu('/det', { ...chat, connected: true, detachPending: true })[0].label,
    '取消自动断开',
  )
})
