import assert from 'node:assert/strict'
import test from 'node:test'
import { effortLabel } from '../src/effort.ts'

test('show English labels for the reasoning levels returned by Codex', () => {
  const levels = ['none', 'minimal', 'low', 'medium', 'high', 'xhigh', 'max', 'ultra', 'persistent']
  assert.deepEqual(levels.map(effortLabel), [
    'None',
    'Minimal',
    'Low',
    'Medium',
    'High',
    'Extra High',
    'Max',
    'Ultra',
    'Persistent',
  ])
})

test('only an unset effort falls back to Auto', () => {
  assert.equal(effortLabel(), 'Auto')
  assert.equal(effortLabel(''), 'Auto')
  assert.equal(effortLabel('future'), 'Future')
})
