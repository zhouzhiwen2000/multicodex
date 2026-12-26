import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react'
import {
  ArrowUp,
  ArrowDown,
  ChevronDown,
  Folder,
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
} from 'lucide-react'
import { Approval, Streaming, Timeline } from './Messages'
import {
  api,
  fileData,
  projectName,
  save,
  saved,
  type Host,
  type Thread,
  type Page,
  type Row,
  type Live,
  type Prefs,
  type Model,
} from './api'

type Props = {
  host: Host
  thread?: Thread
  cwd: string
  projects: string[]
  setCwd: (p: string) => void
  prefs: Prefs
  refresh: () => void
  select: (t: Thread) => void
  fork: () => void
  notify: (s: string) => void
}

export default function Chat({
  host,
  thread,
  cwd,
  projects,
  setCwd,
  prefs,
  refresh,
  select,
  fork,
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
    [images, setImages] = useState<string[]>([])
  const [models, setModels] = useState<Model[]>([]),
    [model, setModel] = useState(''),
    [effort, setEffort] = useState(''),
    [plan, setPlan] = useState(false)
  const [popup, setPopup] = useState(''),
    [modelErr, setModelErr] = useState(''),
    [path, setPath] = useState(cwd)
  const [pending, setPending] = useState('')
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
    if (!sid) setPath(cwd)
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
  }, [rows, live.delta, toBottom])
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
        if (lastBusy.current && !page.live.turn) refresh()
        lastBusy.current = !!page.live.turn
        if (!page.same) {
          if (page.running) wait = 700
          if (revision.current && first.current !== page.before) {
            const boundary = loaded.current.findIndex((r) => r.key === page.rows[0]?.key)
            earlier.current = boundary >= 0 ? loaded.current.slice(0, boundary) : []
          }
          if (!earlier.current.length) setBefore(page.before)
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
  useEffect(() => {
    if (pending && rows.some((r) => r.role === 'user' && r.text === pending)) setPending('')
  }, [rows, pending])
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
  async function attach(list: File[]) {
    try {
      const items = await Promise.all(list.map(fileData))
      if (items.concat(images).join('').length > 32 * 1024 * 1024)
        throw new Error('本次附件总量过大，请分开上传')
      setImages((prev) => prev.concat(items))
    } catch (e: any) {
      notify(e.message)
    }
  }
  const active = !!live.turn
  const send = async () => {
    if (busy || (!text.trim() && !images.length)) return
    setBusy(true)
    setPopup('')
    try {
      const result = await api(active ? 'steer' : 'send', {
        ...scope,
        text,
        images,
        cwd,
        turn: live.turn,
        model,
        effort,
        mode: plan ? 'plan' : 'default',
      })
      save(draft, '')
      refresh()
      if (!alive.current) return
      setPending(text.trim())
      setText('')
      setImages([])
      if (result.new) {
        select(result.new)
        return
      }
      toBottom()
      requestNow.current()
    } catch (e: any) {
      notify(e.message)
    } finally {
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
  const getModels = async () => {
    setPopup(popup === 'model' ? '' : 'model')
    if (models.length) return
    setModelErr('')
    try {
      setModels(await api('models', scope))
    } catch (e: any) {
      setModelErr(e.message)
    }
  }
  const current = model || thread?.model || '默认模型'
  const efforts = models.find((m) => m.name === current)?.efforts || ['low', 'medium', 'high', 'xhigh']
  const effortName: Record<string, string> = {
    minimal: '最小',
    low: '低',
    medium: '中',
    high: '高',
    xhigh: '超高',
    ultra: '极高',
    none: '关闭',
  }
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
            <Timeline
              scope={scope}
              rows={displayRows}
              showTools={prefs.showTools}
              reply={reply}
              fork={fork}
            />
            {pending && (
              <article className="message user">
                <div className="bubble">{pending}</div>
              </article>
            )}
            {live.delta && last?.text !== live.delta && <Streaming value={live.delta} />}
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
              void attach([...e.dataTransfer.files])
            }}
          >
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
            {images.length > 0 && (
              <div className="attachments">
                {images.map((img, i) => (
                  <div key={i}>
                    <img src={img} />
                    <button
                      className="icon"
                      title="移除图片"
                      onClick={() => setImages(images.filter((_, j) => j !== i))}
                    >
                      <X />
                    </button>
                  </div>
                ))}
              </div>
            )}
            <textarea
              ref={input}
              rows={1}
              aria-label="消息"
              value={text}
              disabled={busy}
              placeholder={
                active ? '补充说明或调整方向…' : sid ? '发消息给 Codex…' : '描述任务，或粘贴图片…'
              }
              onFocus={() => setPopup('')}
              onChange={(e) => edit(e.target.value)}
              onPaste={(e) => {
                if (e.clipboardData.files.length) {
                  e.preventDefault()
                  void attach([...e.clipboardData.files])
                }
              }}
              onKeyDown={(e) => {
                if (
                  e.key === 'Enter' &&
                  !e.nativeEvent.isComposing &&
                  !e.shiftKey &&
                  (prefs.enter || e.ctrlKey || e.metaKey)
                ) {
                  e.preventDefault()
                  void send()
                }
              }}
            />
            <div className="controls">
              <input
                ref={files}
                type="file"
                accept="image/png,image/jpeg,image/webp,image/gif"
                multiple
                hidden
                onChange={(e) => {
                  void attach([...(e.target.files || [])])
                  e.target.value = ''
                }}
              />
              <button className="icon attach" title="添加图片" onClick={() => files.current?.click()}>
                <Plus />
              </button>
              <button
                className={'mode ' + (plan ? 'chosen' : '')}
                title="计划模式"
                onClick={() => setPlan(!plan)}
              >
                <ClipboardList size={16} />
                <span>计划</span>
              </button>
              <div className="spacer" />
              <div className="toolselect">
                <button onClick={getModels} title="选择模型" disabled={active}>
                  <span>{current}</span>
                  <ChevronDown size={14} />
                </button>
                {popup === 'model' && (
                  <div className="popup">
                    <b>模型</b>
                    <button
                      onClick={() => {
                        setModel('')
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
                            setModel(m.name)
                            setEffort('')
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
                <button
                  title="推理强度"
                  onClick={() => setPopup(popup === 'effort' ? '' : 'effort')}
                  disabled={active}
                >
                  {effortName[effort || thread?.effort || ''] || '自动'}
                  <ChevronDown size={14} />
                </button>
                {popup === 'effort' && (
                  <div className="popup effort">
                    <b>推理强度</b>
                    {['', ...efforts].map((v) => (
                      <button
                        key={v}
                        onClick={() => {
                          setEffort(v)
                          setPopup('')
                        }}
                      >
                        {v ? effortName[v] || v : '会话默认'}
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
              {(!active || text || images.length > 0) && (
                <button
                  className="send"
                  title={active ? '补充消息' : '发送'}
                  disabled={busy || (!text.trim() && !images.length)}
                  onClick={send}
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
          {running && !active && !live.connected && host.kind !== 'windows' ? (
            <button className="blue" onClick={() => action('attach')}>
              连接当前任务
              <ChevronRight size={14} />
            </button>
          ) : (
            <span className="substatus">
              {active
                ? '正在运行'
                : live.connected
                  ? '已连接'
                  : sid
                    ? '自动同步'
                    : prefs.enter
                      ? 'Enter 发送'
                      : 'Ctrl + Enter 发送'}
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
