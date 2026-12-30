const labels = {
  plan: '进入计划模式',
  goal: '设置或管理会话目标',
  plugins: '选择已安装的插件',
  browser: '连接当前 Edge · 选择标签页',
  isolated: '使用独立 Edge 窗口',
  model: '切换模型',
  effort: '调整推理强度',
  new: '在当前项目新建会话',
  rename: '重命名会话',
  fork: '从当前会话创建分支',
  compact: '压缩上下文',
  attach: '连接此会话',
  detach: '断开此会话',
  stop: '停止当前任务',
  settings: '打开设置',
}

export type Command = keyof typeof labels
const commands = Object.keys(labels) as Command[]

export function parseCommand(text: string) {
  const match = /^[\/／]([a-z]+)(?:\s+([\s\S]*))?$/i.exec(text.trimStart())
  const name = match?.[1].toLowerCase() as Command
  if (!commands.includes(name)) return
  return { name, argument: match?.[2]?.trim() ?? '' }
}

export function slashMenu(
  text: string,
  state: {
    thread: boolean
    active: boolean
    plan: boolean
    windows?: boolean
    connected?: boolean
    detachPending?: boolean
    archived?: boolean
  },
) {
  const token = /^[\/／]([a-z]*)$/i.exec(text.trimStart())
  if (!token) return []
  return commands
    .filter((name) => {
      if (!name.startsWith(token[1].toLowerCase())) return false
      switch (name) {
        case 'browser':
        case 'isolated':
          return !!state.windows
        case 'compact':
        case 'fork':
        case 'rename':
          return state.thread && !state.active
        case 'new':
          return state.thread
        case 'model':
        case 'effort':
        case 'plan':
          return !state.active
        case 'attach':
          return state.thread && !state.archived && !state.connected
        case 'detach':
          return state.thread && !state.archived && !!state.connected
        case 'stop':
          return state.active
        default:
          return true
      }
    })
    .map((name) => ({
      name,
      label:
        name === 'detach' && state.detachPending
          ? '取消自动断开'
          : name === 'plan' && state.plan
            ? '退出计划模式'
            : labels[name],
    }))
}
