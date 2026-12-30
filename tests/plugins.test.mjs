import assert from 'node:assert/strict'
import test from 'node:test'
import {
  availablePlugins,
  edgePlugin,
  edgePrompt,
  isolatedPlugin,
  isolatedPrompt,
  browserMode,
  insertPlugin,
  matchPlugins,
  pluginQuery,
} from '../src/plugins.ts'
import { slashMenu, parseCommand } from '../src/slash.ts'

const official = {
  id: 'chrome@openai-bundled',
  name: 'chrome',
  label: 'Chrome',
  enabled: true,
  description: 'Chrome',
}
test('both Edge commands are visible only on Windows', () => {
  const state = { thread: true, active: false, plan: false }
  assert.deepEqual(slashMenu('/br', state), [])
  assert.equal(slashMenu('/br', { ...state, windows: true })[0].name, 'browser')
  assert.equal(slashMenu('/plu', state)[0].name, 'plugins')
  assert.equal(parseCommand('/browser page').argument, 'page')
  assert.deepEqual(availablePlugins([], true), [edgePlugin, isolatedPlugin])
  assert.deepEqual(slashMenu('/iso', state), [])
  assert.equal(slashMenu('/iso', { ...state, windows: true })[0].name, 'isolated')
  assert.deepEqual(availablePlugins([official], false), [official])
})
test('keep official mentions separate from the independent Edge entry', () => {
  const items = availablePlugins([official], true)
  const chrome = matchPlugins(items, 'CHROME')[0]
  assert.equal(chrome.id, official.id)
  assert.match(chrome.description, /官方桌面端/)
  assert.equal(insertPlugin('请 @Ch', chrome), '请 [@Chrome](plugin://chrome@openai-bundled) ')
  assert.equal(insertPlugin('@', matchPlugins(items, 'edge')[0]), edgePrompt)
  assert.equal(insertPlugin('请帮忙', edgePlugin), '请帮忙 ' + edgePrompt)
  assert.equal(browserMode(insertPlugin('test', chrome)), undefined)
  assert.equal(browserMode(edgePrompt + ' test'), 'extension')
  assert.equal(browserMode(isolatedPrompt + ' test'), 'isolated')
  assert.equal(insertPlugin(edgePrompt + ' keep', isolatedPlugin), isolatedPrompt + ' keep')
  assert.equal(insertPlugin(isolatedPrompt + ' keep', edgePlugin), edgePrompt + ' keep')
  assert.equal(pluginQuery('person@site.com'), undefined)
  assert.equal(pluginQuery('你好 @示例'), '示例')
})
