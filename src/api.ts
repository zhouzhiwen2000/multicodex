import { useState } from 'react'

export type Host = {
  id: string
  kind: 'windows' | 'local' | 'wsl' | 'ssh'
  name: string
  target: string
  port?: number
}
export type Thread = {
  id: string
  title: string
  cwd: string
  project: string
  updated: number
  archived?: boolean
  model?: string
  branch?: string
  effort?: string
  pinned?: boolean
  source?: string
}
export type Inventory = {
  items: Thread[]
  busy: string[]
  attached?: string[]
  detachPending?: string[]
  waiting: string[]
  home: string
  cli: boolean
}
export type Question = {
  id: string
  header?: string
  question: string
  options?: { label: string; description?: string }[]
  isSecret?: boolean
}
export type Prompt = {
  key: string
  method: string
  questions: Question[]
  info: Record<string, unknown>
  call?: string
  declineOnly?: boolean
}
export type Row = {
  key: string
  role: 'user' | 'assistant' | 'tool' | 'notice' | 'image' | 'state'
  text: string
  time?: string | number
  images: string[]
  detail?: string
  tool?: string
  status?: string
  phase?: string
  questions?: { title: string; options?: string[] }[]
  call?: string
  duration?: number
}
export type Goal = {
  objective: string
  status: 'active' | 'paused' | 'blocked' | 'usageLimited' | 'budgetLimited' | 'complete'
  tokenBudget: number | null
  tokensUsed: number
}
export type Permission = 'read-only' | 'workspace-write' | 'danger-full-access'
export type Live = {
  permission?: Permission | 'custom' | null
  goal?: Goal | null
  shared?: boolean
  connected?: boolean
  detached?: boolean
  detachPending?: boolean
  turn?: string
  prompts?: Prompt[]
  activity?: string
  delta?: string
  error?: string
  usage?: number[]
  plan?: { step: string; status: string }[]
}
export type Page = {
  rows: Row[]
  before: number
  revision: string
  same?: boolean
  live: Live
  running?: boolean
}
export type Model = { name: string; label: string; efforts: string[] }
export type Prefs = { theme: string; size: number; enter: boolean; showTools: boolean }

export const desktop = new URLSearchParams(location.search).has('desktop')

export const closeDesktop = () => api<boolean>('window', { action: 'close' }).catch(() => false)

export async function api<T = any>(op: string, body: object = {}): Promise<T> {
  let res: Response
  try {
    res = await fetch('/api', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', 'X-MultiCodex': '1' },
      body: JSON.stringify({ op, ...body }),
    })
  } catch {
    throw new Error('本机服务已断开，请重新启动 MultiCodex。')
  }
  const data = await res.json()
  if (!res.ok && data.error === '未知操作' && op === 'detach')
    throw new Error('当前后台暂不支持断开会话，请在任务结束后更新后台')
  if (!res.ok && data.error === '未知操作' && op === 'upload')
    throw new Error('当前后台不支持文件附件，请更新并重启 MultiCodex 后台服务')
  if (!res.ok && data.error === '未知操作' && (op === 'permissions' || op.endsWith('WithPermissions')))
    throw new Error('后台版本较旧，权限未生效。任务结束后请在设置中停止后台服务，再打开 MultiCodex。')
  if (!res.ok) throw new Error(data.error || '请求失败')
  return data.result
}

export type ConnectionAction = 'detach' | 'attach' | 'cancelDetach'

export async function changeConnection(host: string, sid: string, action: ConnectionAction) {
  const scope = { host, sid }
  if (action === 'attach') {
    await api('attach', scope)
    return '已连接会话'
  }
  const detach = (options: object) =>
    api<{ status: string; turn?: string }>('detach', { ...scope, ...options })
  let result = await detach({ cancel: action === 'cancelDetach' })
  if (result.status === 'confirmActive') {
    if (
      !confirm(
        '断开后任务将在 Codex 后台继续，当前窗口只跟随进度。后续提问和审批需重新连接或由同一后台的其他客户端处理。现在断开？',
      )
    )
      return
    result = await detach({ turn: result.turn })
  } else if (result.status === 'confirmIdle') {
    if (
      !confirm(
        '当前有待答请求，或此任务由旧版独立进程执行。要在这些事项结束后自动断开吗？期间可以取消。',
      )
    )
      return
    result = await detach({ whenIdle: true })
  }
  if (result.status === 'queued') return '已设置空闲后断开'
  if (result.status === 'cancelled') return '已取消自动断开'
  if (result.status === 'unsubscribed') return '已断开会话，历史记录已保留'
  if (result.status === 'notLoaded' || result.status === 'notSubscribed') return '此会话已断开'
  throw new Error('会话状态已变化，请确认后重试')
}

export function saved<T>(key: string, fallback: T): T {
  try {
    return JSON.parse(localStorage.getItem('multi:' + key) ?? 'null') ?? fallback
  } catch {
    return fallback
  }
}
export function save(key: string, value: unknown) {
  try {
    localStorage.setItem('multi:' + key, JSON.stringify(value))
  } catch {
    /* Storage disabled. */
  }
}
export function useSaved<T>(key: string, fallback: T): [T, (v: T) => void] {
  const [v, set] = useState<T>(() => saved(key, fallback))
  return [
    v,
    (value: T) => {
      set(value)
      save(key, value)
    },
  ]
}
export const timeLabel = (n: number) => {
  const then = new Date(n * 1000),
    now = new Date()
  const days = Math.floor(
    (+new Date(now.getFullYear(), now.getMonth(), now.getDate()) -
      +new Date(then.getFullYear(), then.getMonth(), then.getDate())) /
      86400000,
  )
  return days === 0
    ? then.toLocaleTimeString('zh-CN', { hour: '2-digit', minute: '2-digit', hour12: false })
    : days === 1
      ? '昨天'
      : then.getMonth() + 1 + '/' + then.getDate()
}
export const projectName = (cwd: string) => cwd.split(/[\\/]/).filter(Boolean).at(-1) || cwd || '无项目'
export function fileData(file: Blob) {
  return new Promise<string>((resolve, reject) => {
    const reader = new FileReader()
    reader.onload = () => resolve(String(reader.result))
    reader.onerror = () => reject(new Error('文件读取失败，请确认文件可用，暂不支持文件夹'))
    reader.readAsDataURL(file)
  })
}

export async function uploadFile(host: string, file: File, progress: (percent: number) => void) {
  const step = 768 * 1024
  let id: string | undefined
  try {
    for (let offset = 0; offset <= file.size; offset += step) {
      const chunk = (await fileData(file.slice(offset, offset + step))).split(',')[1]
      const result = await api<{ id?: string; path?: string }>('upload', {
        host,
        id,
        name: file.name,
        size: file.size,
        offset,
        chunk,
      })
      if (result.path) return result.path
      if (!result.id) break
      id = result.id
      progress(Math.floor(((offset + step) * 100) / file.size))
    }
    throw new Error('文件未完整上传')
  } catch (err) {
    if (id) await api('upload', { host, id, cancel: true }).catch(() => {})
    throw err
  }
}
