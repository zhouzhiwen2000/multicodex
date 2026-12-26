import assert from 'node:assert/strict'
import test from 'node:test'
import { questionAndAnswer, submittedAnswers } from '../src/answers.ts'

const prompt = {
  method: 'item/tool/requestUserInput',
  questions: [
    { id: 'platform', question: '选择哪个平台？' },
    { id: 'notes', question: 'Any details?' },
  ],
}

test('submit each choice or typed reply with its own question, without editing the form', () => {
  const values = Object.freeze({ notes: 'First line\nSecond line', platform: 'Linux' })
  assert.deepEqual(submittedAnswers(prompt, 'accept', values), {
    platform: '- 选择哪个平台？\n- Linux',
    notes: '- Any details?\n- First line\nSecond line',
  })
  assert.equal(questionAndAnswer('Continue?', 'Yes'), '- Continue?\n- Yes')
})

test('do not duplicate structured replies or turn skips and approvals into answers', () => {
  const values = { platform: 'Linux' }
  assert.deepEqual(submittedAnswers({ ...prompt, call: 'async' }, 'accept', values), values)
  assert.deepEqual(submittedAnswers(prompt, 'cancel', values), values)
  assert.deepEqual(submittedAnswers({ method: 'item/fileChange/requestApproval' }, 'accept', {}), {})
})

test('leave literal secrets and incomplete answers untouched', () => {
  const questions = [{ id: 'key', question: 'Key?', isSecret: true }, ...prompt.questions]
  const values = { key: 'placeholder', platform: '  ', notes: '' }
  assert.deepEqual(submittedAnswers({ ...prompt, questions }, 'accept', values), values)
})
