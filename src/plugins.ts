export type Plugin = { id: string; name: string; label: string; description: string; enabled: boolean }

export const edgePrompt = '请使用独立 Edge 浏览器（MCP 工具 multicodex_browser）完成以下任务：'
export const edgePlugin: Plugin = {
  id: 'multicodex_browser',
  name: 'playwright',
  label: '独立浏览器 · Edge',
  description: 'Playwright MCP · 登录状态仅在当前会话保留',
  enabled: true,
}

export function pluginQuery(text: string) {
  return text.match(/(?:^|\s)@([\p{L}\p{N}_.-]*)$/u)?.[1]
}

export function insertPlugin(text: string, plugin: Plugin) {
  const before = text.replace(/(?:^|\s)@[\p{L}\p{N}_.-]*$/u, (token) =>
    token.startsWith('@') ? '' : token[0],
  )
  if (plugin.id === edgePlugin.id)
    return before + (before && !/\s$/.test(before) ? ' ' : '') + edgePrompt
  const label = plugin.label.replace(/[[\]\r\n]/g, '') || plugin.name
  return (
    before + (before && !/\s$/.test(before) ? ' ' : '') + '[@' + label + '](plugin://' + plugin.id + ') '
  )
}

export function availablePlugins(plugins: Plugin[], windows: boolean) {
  if (!windows) return plugins
  const official = new Set([
    'browser@openai-bundled',
    'chrome@openai-bundled',
    'unified-computer-use@openai-bundled',
  ])
  return [
    edgePlugin,
    ...plugins.map((p) =>
      official.has(p.id)
        ? {
            ...p,
            description: '官方插件 · 浏览器操作需要官方桌面端授权，独立会话可能不可用',
          }
        : p,
    ),
  ]
}

export function matchPlugins(plugins: Plugin[], query: string) {
  const q = query.trim().toLowerCase()
  return plugins.filter((p) =>
    [p.label, p.name, p.id, p.description].some((field) => field.toLowerCase().includes(q)),
  )
}
