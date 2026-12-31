import assert from 'node:assert/strict'
import test from 'node:test'
import { effortLabel, reasoningKey, resolveEffort, changeModel } from '../src/effort.ts'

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

test('stored effort overrides stale history and explicit Auto survives a reload', () => {
  assert.equal(resolveEffort({}, 'high'), 'high')
  assert.equal(resolveEffort({ effort: 'max' }, 'low'), 'max')
  assert.equal(resolveEffort({ effort: '' }, 'high'), '')
  assert.notEqual(reasoningKey('wsl', 'a'), reasoningKey('windows', 'a'))
  assert.notEqual(reasoningKey('wsl', ''), reasoningKey('wsl', 'a'))
})

test('switching models keeps only a supported effort', () => {
  assert.equal(changeModel('a', 'high', ['high']).effort, 'high')
  assert.equal(changeModel('b', 'max', ['low']).effort, '')
})
