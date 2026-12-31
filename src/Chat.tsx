import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react'
import {
  ArrowUp,
  ArrowDown,
  ChevronDown,
  Folder,
  FolderPlus,
  GitBranch,
  LoaderCircle,
  Square,
  X,
  Check,
  CircleDashed,
  ClipboardList,
  Plus,
  RefreshCw,
  MessagesSquare,
  Monitor,
  Terminal,
  ChevronRight,
  Server,
  ShieldCheck,
  Puzzle,
  Plug,
  Unplug,
  Clock3,
  FileText,
  Target,
} from 'lucide-react'
import { PluginPicker } from './PluginPicker'
import { edgePrompt, isolatedPrompt, browserMode, pluginQuery, insertPlugin } from './plugins'
import { CommandMenu } from './CommandMenu'
import { effortLabel, reasoningKey, resolveEffort, changeModel, type ReasoningChoice } from './effort'
import { reconcilePending, type PendingMessage } from './pending'
import { GoalDialog, goalStatus } from './GoalDialog'
import { parseCommand, slashMenu, type Command } from './slash'
import { Approval, LinkContext, Streaming, Timeline } from './Messages'
import {
  api,
  changeConnection,
  type ConnectionAction,
  fileData,
  uploadFile,
  projectName,
  save,
  saved,
  useSaved,
  type Host,
  type Thread,
  type Page,
  type Row,
  type Live,
  type Prefs,
  type Permission,
  type Model,
} from './api'

type Attachment = { file: File; image: boolean; path?: string }

function AttachmentPreview({ item }: { item: Attachment }) {
  const [src, setSrc] = useState('')
  useEffect(() => {
    if (!item.image) return
    const url = URL.createObjectURL(item.file)
    setSrc(url)
    return () => URL.revokeObjectURL(url)
  }, [item])
  return item.image ? (
    src && <img src={src} alt={item.file.name} />
  ) : (
    <div className="file-preview" title={item.file.name}>
      <FileText size={18} />
      <span>{item.file.name}</span>
    </div>
  )
}

const permissions = [
  ['read-only', '只读', '仅查看文件，限制写入和联网'],
  ['workspace-write', '工作区写入', '可修改项目，超出范围时请求审批'],
  ['danger-full-access', '完全访问', '不限制文件和网络访问，命令无需审批'],
] as const

type Props = {
  host: Host
  thread?: Thread
  cwd: string
  home: string
  projects: string[]
  setCwd: (p: string) => void
  prefs: Prefs
  refresh: () => void
  select: (t: Thread) => void
  fork: () => void
  compact: () => void
  rename: () => void
  newChat: () => void
  newProject: () => void
  settings: () => void
  notify: (s: string) => void
}

export default function Chat({
  host,
  thread,
  cwd,
  home,
  projects,
  setCwd,
  prefs,
  refresh,
  select,
  fork,
  compact,
  rename,
  newChat,
  newProject,
  settings,
  notify,
}: Props) {
  const sid = thread?.id || '',
    scope = useMemo(() => ({ host: host.id, sid }), [host.id, sid])
  const [rows, setRows] = useState<Row[]>([]),
    [live, setLive] = useState<Live>({}),
    [running, setRunning] = useState(false)
  const [before, setBefore] = useState(0),
    [loading, setLoading] = useState(!!sid),
    [older, setOlder] = useState(false),
    [err, error] = useState('')
  const [busy, setBusy] = useState(false),
    [jump, setJump] = useState(false),
    [retry, setRetry] = useState(0)
  const [text, setText] = useState(() => saved('draft:' + host.id + sid, '')),
    [attachments, setAttachments] = useState<Attachment[]>([])
  const [uploading, setUploading] = useState('')
  const [models, setModels] = useState<Model[]>([])
  const [choice, setChoice] = useSaved<ReasoningChoice>(reasoningKey(host.id, sid), {})
  const model = choice.model || ''
  const effort = resolveEffort(choice, thread?.effort)
  function rememberNewThread(id: string) {
    save(reasoningKey(host.id, id), choice)
  }
  const [plan, setPlan] = useSaved('plan:' + host.id + sid, false)
  const [goalDialog, setGoalDialog] = useState<{ initial: string; fromMenu: boolean }>()
  const [highlight, setHighlight] = useState(0)
  const [pluginSearch, setPluginSearch] = useState<string>()
  const [popup, setPopup] = useState(''),
    [modelErr, setModelErr] = useState(''),
    [path, setPath] = useState(cwd)
  const [pending, setPending] = useState<PendingMessage[]>([])
  const [newPermission, setNewPermission] = useState<Permission>()
  const permission = sid ? live.permission : newPermission
  const permissionLabel =
    permissions.find(([id]) => id === permission)?.[1] ?? (permission === 'custom' ? '自定义' : '权限')
  const nextMessage = useRef(0)
  const box = useRef<HTMLDivElement>(null),
    scroll = useRef<HTMLDivElement>(null),
    input = useRef<HTMLTextAreaElement>(null),
    files = useRef<HTMLInputElement>(null)
  const sticky = useRef(true),
    keep = useRef(0),
    earlier = useRef<Row[]>([]),
    first = useRef(0),
    revision = useRef(''),
    lastBusy = useRef(false),
    lastConnected = useRef<boolean | undefined>(undefined),
    loaded = useRef<Row[]>([])
  const requestNow = useRef(() => {})
  const draft = 'draft:' + host.id + sid
  const alive = useRef(true)
  const toBottom = useCallback(() => {
    const el = scroll.current
    if (el) {
      sticky.current = true
      el.scrollTop = el.scrollHeight
    }
  }, [])
  useEffect(() => {
    alive.current = true
    return () => {
      alive.current = false
    }
  }, [])
  useEffect(() => {
    if (!sid) {
      setPath(cwd)
      setNewPermission(undefined)
    }
  }, [cwd, sid])
  useEffect(() => {
    const el = box.current
    if (!el) return
    const obs = new ResizeObserver(() => {
      if (sticky.current) toBottom()
    })
    obs.observe(el)
    return () => obs.disconnect()
  }, [toBottom])
  useLayoutEffect(() => {
    if (keep.current && scroll.current) {
      scroll.current.scrollTop = scroll.current.scrollHeight - keep.current
      keep.current = 0
    } else if (sticky.current) toBottom()
  }, [rows, pending, live.delta, toBottom])
  useLayoutEffect(() => {
    const e = input.current
    if (e) {
      e.style.height = '0px'
      e.style.height = Math.min(e.scrollHeight, 190) + 'px'
    }
  }, [text])
  useEffect(() => {
    if (!sid) return
    let disposed = false,
      timer: number,
      working = false,
      kick = false
    async function poll() {
      if (disposed) return
      clearTimeout(timer)
      if (working) {
        kick = true
        return
      }
      working = true
      let wait = document.hidden ? 8500 : 1600
      try {
        const page = await api<Page>('history', { ...scope, revision: revision.current })
        if (disposed) return
        setLive(page.live)
        if (page.live.turn || page.live.delta) wait = 380
        if (
          (lastBusy.current && !page.live.turn) ||
          (lastConnected.current !== undefined && lastConnected.current !== page.live.connected)
        )
          refresh()
        lastConnected.current = page.live.connected
        lastBusy.current = !!page.live.turn
        if (!page.same) {
          if (page.running) wait = 700
          if (revision.current && first.current !== page.before) {
            const boundary = loaded.current.findIndex((r) => r.key === page.rows[0]?.key)
            earlier.current = boundary >= 0 ? loaded.current.slice(0, boundary) : []
          }
          if (!earlier.current.length) setBefore(page.before)
          const previous = loaded.current
          setPending((items) => reconcilePending(items, previous, page.rows))
          loaded.current = earlier.current.concat(page.rows)
          setRows(loaded.current)
          first.current = page.before
          revision.current = page.revision
          setRunning(!!page.running)
        }
        error('')
      } catch (e: any) {
        if (!disposed) error(e.message)
        wait = 5000
      } finally {
        working = false
        if (!disposed) {
          setLoading(false)
          timer = window.setTimeout(poll, kick ? 50 : wait)
          kick = false
        }
      }
    }
    requestNow.current = poll
    void poll()
    const wake = () => {
      if (!document.hidden) void poll()
    }
    document.addEventListener('visibilitychange', wake)
    return () => {
      disposed = true
      clearTimeout(timer)
      document.removeEventListener('visibilitychange', wake)
    }
  }, [sid, retry])
  async function loadOlder() {
    setOlder(true)
    try {
      const data = await api<Page>('history', { ...scope, before })
      if (!alive.current) return
      if (scroll.current) keep.current = scroll.current.scrollHeight - scroll.current.scrollTop
      sticky.current = false
      earlier.current = data.rows.concat(earlier.current)
      loaded.current = data.rows.concat(loaded.current)
      setRows(loaded.current)
      setBefore(data.before)
    } catch (e: any) {
      notify(e.message)
    } finally {
      setOlder(false)
    }
  }
  function edit(s: string) {
    setText(s)
    save(draft, s)
  }
  const reply = useCallback(
    (s: string) => {
      edit(s)
      input.current?.focus()
    },
    [draft],
  )
  function attach(list: File[]) {
    if (busy) return
    setAttachments((prev) => {
      let remaining = 24 * 1024 * 1024 - prev.reduce((n, a) => n + (a.image ? a.file.size : 0), 0)
      return prev.concat(
        list.map((file) => {
          const image =
            /^image\/(png|jpeg|webp|gif)$/.test(file.type) &&
            file.size <= Math.min(remaining, 16 * 1024 * 1024)
          if (image) remaining -= file.size
          return { file, image }
        }),
      )
    })
  }
  const active = !!live.turn
  async function choosePermission(mode?: Permission) {
    if (busy || active || running) return
    setPopup('')
    if (
      mode === 'danger-full-access' &&
      !confirm(
        `允许此会话在 ${host.name} 上完全访问文件和网络，并无需审批执行命令？仅在信任项目及其内容时允许。`,
      )
    )
      return
    if (!sid) {
      setNewPermission(mode)
      return
    }
    if (!mode) return
    setBusy(true)
    try {
      await api('permissions', { ...scope, permission: mode })
      requestNow.current()
    } catch (e: any) {
      notify(e.message)
    } finally {
      setBusy(false)
    }
  }
  const commandState = {
    thread: !!sid,
    active,
    plan,
    windows: host.kind === 'windows',
    connected: live.connected,
    detachPending: live.detachPending,
    archived: thread?.archived,
  }
  const connection = async (op: ConnectionAction) => {
    if (busy || !sid) return
    setBusy(true)
    try {
      const message = await changeConnection(host.id, sid, op)
      if (message) notify(message)
    } catch (e: any) {
      notify(e.message)
    } finally {
      if (alive.current) {
        setBusy(false)
        requestNow.current()
        refresh()
      }
    }
  }
  const options = popup === 'slash' ? slashMenu(text, commandState) : []
  const selected = Math.min(highlight, options.length - 1)
  const send = async (body: string, planning: boolean) => {
    if (busy || (!body.trim() && !attachments.length)) return
    setBusy(true)
    setPopup('')
    const message = { id: ++nextMessage.current, text: body.trim(), attachments: attachments.length }
    try {
      const images: string[] = []
      const paths: string[] = []
      for (const item of attachments) {
        if (item.image) images.push(await fileData(item.file))
        else {
          const progress = (percent: number) =>
            setUploading(`正在传到 ${host.name} · ${item.file.name} · ${percent}%`)
          progress(0)
          item.path ??= await uploadFile(host.id, item.file, progress)
          paths.push(item.path)
        }
      }
      setUploading('')
      if (paths.length)
        message.text = [message.text, '附件路径：\n' + paths.join('\n')].filter(Boolean).join('\n\n')
      if (sid) setPending((items) => [...items, message])
      const result = await api(active ? 'steer' : newPermission ? 'sendWithPermissions' : 'send', {
        permission: newPermission,
        ...scope,
        text: paths.length ? message.text : body,
        browser: host.kind === 'windows' ? browserMode(body) : undefined,
        images,
        cwd,
        turn: live.turn,
        model,
        effort,
        mode: planning ? 'plan' : 'default',
      })
      if (result.new) rememberNewThread(result.new.id)
      save(draft, '')
      refresh()
      if (!alive.current) return
      setText('')
      setAttachments([])
      if (result.new) {
        save('plan:' + host.id + result.new.id, planning)
        setPlan(false)
        select(result.new)
        return
      }
      setPlan(planning)
      toBottom()
      requestNow.current()
    } catch (e: any) {
      setPending((items) => items.filter((item) => item.id !== message.id))
      notify(e.message)
    } finally {
      setUploading('')
      setBusy(false)
    }
  }
  const action = async (op: string, body: object = {}) => {
    try {
      await api(op, { ...scope, ...body })
      requestNow.current()
    } catch (e: any) {
      notify(e.message)
    }
  }
  const openPicker = async (picker: 'model' | 'effort') => {
    setPopup(popup === picker ? '' : picker)
    if (popup === picker || models.length || (picker === 'effort' && !model && !thread?.model)) return
    setModelErr('')
    try {
      setModels(await api('models', scope))
    } catch (e: any) {
      setModelErr(e.message)
    }
  }
  function runCommand(name: Command, argument = '') {
    if (busy) return
    if (!slashMenu('/' + name, commandState).some((c) => c.name === name)) {
      notify('当前会话状态下无法使用 /' + name)
      return
    }
    if (argument && !['goal', 'plan', 'browser', 'isolated'].includes(name)) {
      notify('/' + name + ' 需要单独使用')
      return
    }
    if (attachments.length && ['goal', 'new', 'settings', 'fork'].includes(name)) {
      notify('请先发送或移除已添加的附件')
      return
    }
    setPopup('')
    if (name === 'browser' || name === 'isolated') {
      const prompt = name === 'browser' ? edgePrompt : isolatedPrompt
      if (argument) void send(prompt + argument, plan)
      else {
        edit(prompt)
        input.current?.focus()
      }
      return
    }
    if (name === 'plugins') {
      edit('')
      setPluginSearch('')
      return
    }
    if (name === 'goal') {
      setGoalDialog({ initial: argument, fromMenu: true })
      return
    }
    if (name === 'plan' && argument) {
      void send(argument, true)
      return
    }
    edit('')
    switch (name) {
      case 'plan':
        setPlan(!plan)
        input.current?.focus()
        break
      case 'model':
      case 'effort':
        void openPicker(name)
        break
      case 'detach':
      case 'attach':
        void connection(name === 'detach' && live.detachPending ? 'cancelDetach' : name)
        break
      case 'stop':
        void action('interrupt', { turn: live.turn })
        break
      case 'new':
        newChat()
        break
      case 'fork':
        fork()
        break
      case 'compact':
        compact()
        break
      case 'rename':
        rename()
        break
      case 'settings':
        settings()
        break
    }
  }
  function submit() {
    const command = parseCommand(text)
    if (options[selected]) runCommand(options[selected].name)
    else if (command) runCommand(command.name, command.argument)
    else void send(text, plan)
  }
  const current = model || thread?.model || '默认模型'
  const efforts = models.find((m) => m.name === current)?.efforts || ['low', 'medium', 'high', 'xhigh']
  const questionCall = live.prompts?.find((p) => p.call)?.call
  const displayRows = useMemo(
    () =>
      questionCall ? rows.map((r) => (r.call === questionCall ? { ...r, questions: [] } : r)) : rows,
    [rows, questionCall],
  )
  const last = rows.findLast((r) => r.role === 'assistant')
  const usage = live.usage?.[1] ? Math.min(100, Math.round((100 * live.usage[0]) / live.usage[1])) : 0
  const HostIcon = host.kind === 'wsl' ? Terminal : host.kind === 'ssh' ? Server : Monitor
  return (
    <div className={'dialogue ' + (!sid ? 'welcome' : '')} onClick={() => setPopup('')}>
      {pluginSearch !== undefined && (
        <PluginPicker
          host={host}
          cwd={cwd}
          initial={pluginSearch}
          choose={(item) => {
            edit(insertPlugin(text, item))
            setPluginSearch(undefined)
            requestAnimationFrame(() => input.current?.focus())
          }}
          close={() => {
            setPluginSearch(undefined)
            requestAnimationFrame(() => input.current?.focus())
          }}
        />
      )}
      {goalDialog && (
        <GoalDialog
          {...scope}
          permission={newPermission}
          cwd={cwd}
          model={model}
          effort={effort}
          initial={goalDialog.initial}
          close={() => {
            setGoalDialog(undefined)
            requestAnimationFrame(() => input.current?.focus())
          }}
          done={(result) => {
            if (goalDialog.fromMenu) edit('')
            setGoalDialog(undefined)
            if (result.new) rememberNewThread(result.new.id)
            if (result.warning) notify(result.warning)
            refresh()
            if (!alive.current) return
            if (result.new) select(result.new)
            else {
              setLive((prev) => ({ ...prev, goal: result.goal }))
              requestNow.current()
            }
          }}
        />
      )}
      {sid ? (
        <div
          className="scroll"
          ref={scroll}
          onScroll={(e) => {
            const el = e.currentTarget
            sticky.current = el.scrollHeight - el.scrollTop - el.clientHeight < 90
            setJump(!sticky.current)
          }}
        >
          <div ref={box} className="transcript">
            {loading ? (
              <div className="center">
                <LoaderCircle className="spin" />
                读取会话
              </div>
            ) : before > 0 ? (
              <button className="chip more-history" disabled={older} onClick={loadOlder}>
                {older ? <LoaderCircle className="spin" size={14} /> : <ArrowUp size={14} />}
                加载更早的对话
              </button>
            ) : (
              !err && (
                <div className="startmark">
                  <MessagesSquare size={15} />
                  {rows[0]?.time ? new Date(rows[0].time).toLocaleDateString('zh-CN') : '会话开始'}
                </div>
              )
            )}
            <LinkContext.Provider value={{ host: host.id, cwd: thread?.cwd || cwd, home, notify }}>
              <Timeline
                scope={scope}
                rows={displayRows}
                showTools={prefs.showTools}
                reply={reply}
                fork={fork}
              />
              {pending.map((message) => (
                <article className="message user" key={message.id}>
                  <div className="bubble">{message.text || `[图片 × ${message.attachments}]`}</div>
                </article>
              ))}
              {live.delta && last?.text !== live.delta && <Streaming value={live.delta} />}
            </LinkContext.Provider>
            {live.plan?.length ? (
              <div className="plan">
                {live.plan.map((p, i) => (
                  <div key={i}>
                    {p.status === 'completed' ? <Check size={16} /> : <CircleDashed size={16} />}{' '}
                    {p.step}
                  </div>
                ))}
              </div>
            ) : null}
            {(running || active) && (
              <div className="working">
                <i />
                {live.prompts?.length
                  ? '等待你的确认'
                  : live.activity || (active ? '正在处理' : '正在跟随原客户端的进度')}
              </div>
            )}
            {(err || live.error) && (
              <div className="warning">
                {err || live.error}
                {err && (
                  <button className="chip" onClick={() => setRetry((v) => v + 1)}>
                    <RefreshCw size={14} />
                    重试
                  </button>
                )}
              </div>
            )}
          </div>
        </div>
      ) : (
        <div className="greeting">
          <img src="/mark.svg" width="44" />
          <h1>今天想做什么？</h1>
          <button
            className="project-choice"
            onClick={(e) => {
              e.stopPropagation()
              setPopup('path')
            }}
          >
            <Folder />
            {projectName(cwd)}
            <ChevronDown size={15} />
          </button>
        </div>
      )}
      <div className="bottom">
        {live.goal && !thread?.archived && (
          <button
            className="chip goal-summary"
            title={live.goal.objective}
            onClick={() => setGoalDialog({ initial: '', fromMenu: false })}
          >
            <Target size={15} />
            {goalStatus[live.goal.status]}
            <span>{live.goal.objective}</span>
            <ChevronRight size={15} />
          </button>
        )}
        {jump && sid && (
          <button className="icon jump" title="回到最新" onClick={toBottom}>
            <ArrowDown />
          </button>
        )}
        {live.prompts?.map((p) => (
          <Approval
            key={p.key}
            prompt={p}
            onAnswer={(choice, answers) => action('answer', { key: p.key, choice, answers })}
          />
        ))}
        {thread?.archived ? (
          <div className="archived">
            此会话已归档{' '}
            <button
              className="chip"
              onClick={async () => {
                await action('unarchive')
                refresh()
              }}
            >
              取消归档
            </button>
          </div>
        ) : (
          <div
            className="composer"
            onClick={(e) => e.stopPropagation()}
            onDragOver={(e) => e.preventDefault()}
            onDrop={(e) => {
              e.preventDefault()
              if ([...e.dataTransfer.items].some((item) => item.webkitGetAsEntry?.()?.isDirectory)) {
                notify('暂不支持文件夹，请先打包或单独添加文件')
                return
              }
              void attach([...e.dataTransfer.files])
            }}
          >
            {options.length > 0 && (
              <CommandMenu
                items={options}
                index={selected}
                highlight={setHighlight}
                choose={runCommand}
              />
            )}
            {popup === 'path' && (
              <div className="popup directory">
                <b>项目文件夹 · {host.name}</b>
                <form
                  onSubmit={(e) => {
                    e.preventDefault()
                    if (path) {
                      setCwd(path)
                      setPopup('')
                    }
                  }}
                >
                  <input
                    autoFocus
                    value={path}
                    onChange={(e) => setPath(e.target.value)}
                    placeholder="输入绝对路径"
                  />
                  <button className="primary">选择</button>
                </form>
                <button
                  className="pick blue"
                  onClick={() => {
                    setPopup('')
                    newProject()
                  }}
                >
                  <FolderPlus size={16} />
                  新建项目
                </button>
                {projects.map((p) => (
                  <button
                    key={p}
                    className="pick"
                    title={p}
                    onClick={() => {
                      setCwd(p)
                      setPopup('')
                    }}
                  >
                    <Folder size={16} />
                    <span>
                      {projectName(p)}
                      <small>{p}</small>
                    </span>
                  </button>
                ))}
              </div>
            )}
            {attachments.length > 0 && (
              <div className="attachments">
                {attachments.map((item, i) => (
                  <div key={i}>
                    <AttachmentPreview item={item} />
                    <button
                      className="icon"
                      disabled={busy}
                      title={'移除 ' + item.file.name}
                      onClick={() => setAttachments(attachments.filter((_, j) => j !== i))}
                    >
                      <X />
                    </button>
                  </div>
                ))}
                {attachments.some((item) => !item.image) && (
                  <small role="status">
                    {uploading || `发送时将文件副本保存到 ${host.name} 的临时目录`}
                  </small>
                )}
              </div>
            )}
            <textarea
              ref={input}
              rows={1}
              aria-label="消息"
              aria-autocomplete="list"
              aria-controls={options.length ? 'commands' : undefined}
              aria-activedescendant={options.length ? 'cmd-' + options[selected].name : undefined}
              value={text}
              disabled={busy}
              placeholder={
                active
                  ? '补充说明或调整方向…'
                  : plan
                    ? '描述要规划的任务…'
                    : sid
                      ? '发消息、拖入文件，输入 / 查看命令'
                      : '描述任务、添加附件，或输入 / 查看命令'
              }
              onFocus={() => setPopup('')}
              onBlur={() => setPopup((current) => (current === 'slash' ? '' : current))}
              onChange={(e) => {
                const value = e.target.value
                edit(value)
                setHighlight(0)
                setPopup(slashMenu(value, commandState).length ? 'slash' : '')
                if (
                  !(e.nativeEvent as InputEvent).isComposing &&
                  value.endsWith('@') &&
                  pluginQuery(value) === ''
                )
                  setPluginSearch('')
              }}
              onPaste={(e) => {
                if (e.clipboardData.files.length) {
                  e.preventDefault()
                  void attach([...e.clipboardData.files])
                }
              }}
              onKeyDown={(e) => {
                if (e.nativeEvent.isComposing || e.nativeEvent.keyCode === 229) return
                if (options.length && !e.shiftKey) {
                  if (e.key === 'ArrowUp' || e.key === 'ArrowDown') {
                    e.preventDefault()
                    setHighlight(
                      (selected + (e.key === 'ArrowDown' ? 1 : -1) + options.length) % options.length,
                    )
                    return
                  }
                  if (e.key === 'Escape') {
                    e.preventDefault()
                    setPopup('')
                    return
                  }
                  if (e.key === 'Enter' || e.key === 'Tab') {
                    e.preventDefault()
                    submit()
                    return
                  }
                }
                if (e.key === 'Enter' && !e.shiftKey && (prefs.enter || e.ctrlKey || e.metaKey)) {
                  e.preventDefault()
                  submit()
                }
              }}
            />
            <div className="controls">
              <input
                ref={files}
                type="file"
                multiple
                hidden
                onChange={(e) => {
                  void attach([...(e.target.files || [])])
                  e.target.value = ''
                }}
              />
              <button
                className="icon attach"
                title="添加文件或图片"
                disabled={busy}
                onClick={() => files.current?.click()}
              >
                <Plus />
              </button>
              <button
                className="icon"
                title="选择插件 (@)"
                disabled={busy}
                onClick={() => {
                  setPopup('')
                  setPluginSearch(pluginQuery(text) ?? '')
                }}
              >
                <Puzzle />
              </button>
              <button
                className={'mode ' + (plan ? 'chosen' : '')}
                title="计划模式"
                aria-pressed={plan}
                disabled={active}
                onClick={() => setPlan(!plan)}
              >
                <ClipboardList size={16} />
                <span>计划</span>
              </button>
              <div className="toolselect permission">
                <button
                  title={'会话权限 · ' + permissionLabel}
                  aria-label={'会话权限 · ' + permissionLabel}
                  aria-expanded={popup === 'permission'}
                  className={permission === 'danger-full-access' ? 'elevated' : ''}
                  disabled={busy}
                  onClick={() => setPopup(popup === 'permission' ? '' : 'permission')}
                >
                  <ShieldCheck size={16} />
                  <span>{permissionLabel}</span>
                  <ChevronDown size={14} />
                </button>
                {popup === 'permission' && (
                  <div className="popup">
                    <b>
                      {active || running
                        ? '任务执行中，结束后可切换权限'
                        : sid
                          ? '当前会话权限'
                          : '新会话权限'}
                    </b>
                    {!sid && (
                      <button onClick={() => choosePermission()}>
                        沿用 Codex 配置{!permission && <Check />}
                      </button>
                    )}
                    {sid && !permission && <small>沿用会话配置，连接后显示当前权限</small>}
                    {permissions.map(([mode, label, description]) => (
                      <button
                        key={mode}
                        disabled={active || running || busy || loading}
                        onClick={() => choosePermission(mode)}
                      >
                        <div>
                          {label}
                          <small>{description}</small>
                        </div>
                        {permission === mode && <Check />}
                      </button>
                    ))}
                  </div>
                )}
              </div>
              <div className="spacer" />
              <div className="toolselect">
                <button onClick={() => openPicker('model')} title="选择模型" disabled={active}>
                  <span>{current}</span>
                  <ChevronDown size={14} />
                </button>
                {popup === 'model' && (
                  <div className="popup">
                    <b>模型</b>
                    <button
                      onClick={() => {
                        setChoice(model ? {} : choice)
                        setPopup('')
                      }}
                    >
                      会话默认{!model && <Check size={14} />}
                    </button>
                    {modelErr ? (
                      <div className="warning">{modelErr}</div>
                    ) : !models.length ? (
                      <div className="center">
                        <LoaderCircle className="spin" size={15} />
                      </div>
                    ) : (
                      models.map((m) => (
                        <button
                          key={m.name}
                          onClick={() => {
                            setChoice(changeModel(m.name, effort, m.efforts))
                            setPopup('')
                          }}
                        >
                          {m.name}
                          {current === m.name && <Check size={15} />}
                        </button>
                      ))
                    )}
                  </div>
                )}
              </div>
              <div className="toolselect">
                <button title="Reasoning effort" onClick={() => openPicker('effort')} disabled={active}>
                  <span>{effortLabel(effort)}</span>
                  <ChevronDown size={14} />
                </button>
                {popup === 'effort' && (
                  <div className="popup effort">
                    <b>Reasoning effort</b>
                    {Array.from(new Set(['', ...efforts, effort])).map((v) => (
                      <button
                        key={v}
                        onClick={() => {
                          setChoice({ ...choice, effort: v })
                          setPopup('')
                        }}
                      >
                        {effortLabel(v)}
                        {effort === v && <Check size={14} />}
                      </button>
                    ))}
                  </div>
                )}
              </div>
              {active && (
                <button
                  className="send stop"
                  title="停止生成"
                  onClick={() => action('interrupt', { turn: live.turn })}
                >
                  <Square size={13} fill="currentColor" />
                </button>
              )}
              {(!active || text || attachments.length > 0) && (
                <button
                  className="send"
                  title={active ? '补充消息' : '发送'}
                  disabled={busy || (!text.trim() && !attachments.length)}
                  onMouseDown={(e) => e.preventDefault()}
                  onClick={submit}
                >
                  {busy ? <LoaderCircle className="spin" /> : <ArrowUp strokeWidth={2.6} />}
                </button>
              )}
            </div>
          </div>
        )}
        <div className="foot">
          <span title={host.target}>
            <HostIcon size={14} />
            {host.name}
          </span>
          <button
            title={cwd}
            disabled={!!sid}
            onClick={(e) => {
              e.stopPropagation()
              setPopup('path')
            }}
          >
            <Folder size={14} />
            {projectName(cwd)}
            {!sid && <ChevronDown size={12} />}
          </button>
          {thread?.branch && (
            <span className="branch">
              <GitBranch size={13} />
              {thread.branch}
            </span>
          )}
          <div className="spacer" />
          {usage > 0 && (
            <span title="上下文用量">
              <CircleDashed size={14} />
              {usage}%
            </span>
          )}
          {sid && !thread?.archived && !loading ? (
            <button
              className={'substatus connection' + (live.connected && !live.detachPending ? '' : ' blue')}
              title={
                live.detachPending
                  ? '已设置空闲后断开，点击取消'
                  : live.connected
                    ? live.shared
                      ? '已连接共享后台，断开后仍可跟随进度'
                      : '当前使用独立进程，运行中只能预约断开'
                    : '仅同步历史，点击连接此会话'
              }
              disabled={busy}
              onClick={() =>
                connection(live.detachPending ? 'cancelDetach' : live.connected ? 'detach' : 'attach')
              }
            >
              {live.detachPending ? (
                <>
                  <Clock3 size={14} />
                  取消自动断开
                </>
              ) : live.connected ? (
                <>
                  <Unplug size={14} />
                  断开会话
                </>
              ) : (
                <>
                  <Plug size={14} />
                  {live.detached
                    ? running
                      ? '跟随中 · 接手'
                      : '已断开 · 重连'
                    : running
                      ? '连接当前任务'
                      : '连接会话'}
                </>
              )}
            </button>
          ) : (
            <span className="substatus">
              {sid ? '自动同步' : prefs.enter ? 'Enter 发送' : 'Ctrl + Enter 发送'}
            </span>
          )}
        </div>
      </div>
      {!sid && (
        <div className="quick">
          {projects.slice(0, 3).map((p) => (
            <button key={p} className="chip" title={p} onClick={() => setCwd(p)}>
              <Folder size={15} />
              {projectName(p)}
            </button>
          ))}
        </div>
      )}
    </div>
  )
}
