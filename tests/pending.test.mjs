import assert from 'node:assert/strict'
import test from 'node:test'
import { reconcilePending } from '../src/pending.ts'

const user = (key, text) => ({ key, text, role: 'user' })
const first = { id: 1, text: '继续', attachments: 0 }
const second = { id: 2, text: '补充', attachments: 0 }

test('successive steering messages survive polling until each is recorded', () => {
  const old = [user('1', '继续')]
  const both = [first, second]
  assert.deepEqual(reconcilePending(both, old, [...old, { role: 'assistant', text: '补充' }]), both)
  const next = [...old, user('2', '继续')]
  const left = reconcilePending(both, old, next)
  assert.deepEqual(left, [second])
  assert.deepEqual(reconcilePending(left, next, [...next, user('3', '补充')]), [])
  assert.deepEqual(reconcilePending(both, old, [...old, user('3', '补充')]), [first])
})

test('identical messages require distinct acknowledgements even across repeated pages', () => {
  const pair = [first, { ...first, id: 2 }]
  const page = [user('1', '继续')]
  const left = reconcilePending(pair, [], page)
  assert.deepEqual(left, [pair[1]])
  assert.deepEqual(reconcilePending(left, page, page), left)
  assert.deepEqual(reconcilePending(pair, [], [...page, user('2', '继续')]), [])
})
