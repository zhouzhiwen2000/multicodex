import assert from 'node:assert/strict'
import test from 'node:test'
import { createElement } from 'react'
import { renderToStaticMarkup } from 'react-dom/server'
import Markdown from 'react-markdown'
import { fileTarget, messageUrl } from '../src/links.ts'

function link(target) {
  let value
  renderToStaticMarkup(
    createElement(Markdown, {
      children: '[三平台安装包](' + target + ')',
      urlTransform: messageUrl,
      components: {
        a: ({ href }) => {
          value = fileTarget(href)
          return null
        },
      },
    }),
  )
  return value
}

test('file links survive Markdown parsing, URL encoding and line anchors', () => {
  for (const path of ['C:/build/output/releases/0.2.7', 'D:\\目录\\test.txt', '/mnt/c/file.txt'])
    assert.equal(link(path), path)
  assert.equal(link('file:///C:/My%20Files/notes.md#L15'), '/C:/My Files/notes.md')
  assert.equal(link('src/main.tsx:18:2'), 'src/main.tsx')
})

test('resolve sandbox downloads as absolute paths only in links', () => {
  assert.equal(link('sandbox:/mnt/data/测试%20报告%23A.pdf#page=2'), '/mnt/data/测试 报告#A.pdf')
  assert.equal(link('sandbox:/home/user/file.zip'), '/home/user/file.zip')
  assert.equal(messageUrl('sandbox:/mnt/data/test.png', 'src'), '')
  for (const url of [
    'sandbox://server/share',
    'sandbox:/%5Cserver/share',
    'sandbox:javascript:alert(1)',
    'sandbox:relative',
    'sandbox:/mnt/data/%00',
  ])
    assert.equal(link(url), '')
})

test('reject unsafe schemes and network shares, keep web links', () => {
  for (const url of ['javascript:alert(1)', 'file://server/share', '//server/share', 'data:text/html,x'])
    assert.equal(link(url), '')
  assert.equal(messageUrl('https://example.org/', 'href'), 'https://example.org/')
  assert.equal(messageUrl('C:/test.png', 'src'), '')
})
