import { createRoot } from 'react-dom/client'
import { useState, useEffect, useCallback, useRef, type CSSProperties, type ReactNode } from 'react'
import {
  Search,
  Pin,
  PinOff,
  ChevronRight,
  Folder,
  FolderOpen,
  PanelLeft,
  SquarePen,
  Settings as Gear,
  Ellipsis,
  RefreshCw,
  Archive,
  ArchiveRestore,
  LoaderCircle,
  Plus,
  Copy,
  GitFork,
  Unplug,
  Plug,
  Clock3,
  Pencil,
  Minimize2,
  X,
  Check,
  MessageCircleQuestion,
  MessageSquare,
  FolderClosed,
  FolderPlus,
  CircleAlert,
} from 'lucide-react'
import {
  api,
  changeConnection,
  useSaved,
  save,
  saved,
  projectName,
  timeLabel,
  type Host,
  type Thread,
  type Inventory,
  type Prefs,
} from './api'
import { Settings } from './Settings'
import { ProjectDialog } from './ProjectDialog'
import { WindowControls } from './WindowControls'
import Chat from './Chat'
import './style.css'

import { HostTabs } from './HostTabs'

type Menu = { x: number; y: number; t: Thread }
const empty: Inventory = { items: [], busy: [], waiting: [], cli: true, home: '' }
function App() {
  const [hosts, setHosts] = useState<Host[]>([])
  const [hid, setHid] = useSaved('host', '')
  const [prefs, change] = useSaved<Prefs>('preferences', {
    theme: 'light',
    size: 15,
    enter: true,
    showTools: true,
  })
  const [settings, setSettings] = useState(false)
  const [panel, toggle] = useSaved('panel', true),
    [mobile, drawer] = useState(false)
  const [notice, notify] = useState('')
  const [fatal, fail] = useState('')
  const loadHosts = useCallback(async () => {
    try {
      const list = await api<Host[]>('hosts')
      setHosts(list)
      fail('')
    } catch (e: any) {
      fail(e.message)
    }
  }, [])
  useEffect(() => {
    void loadHosts()
  }, [loadHosts])
  useEffect(() => {
    if (!notice) return
    const timeout = setTimeout(() => notify(''), 4800)
    return () => clearTimeout(timeout)
  }, [notice])
  const host = hosts.find((h) => h.id === hid) || hosts[0]
  return (
    <main data-theme={prefs.theme} style={{ '--size': prefs.size + 'px' } as CSSProperties}>
      {fatal ? (
        <div className="center full">
          {fatal}
          <button className="chip" onClick={loadHosts}>
            重试
          </button>
        </div>
      ) : !host ? (
        <div className="center full">
          <LoaderCircle className="spin" />
        </div>
      ) : settings ? (
        <Settings
          hosts={hosts}
          update={loadHosts}
          prefs={prefs}
          change={change}
          back={() => setSettings(false)}
          notify={notify}
        />
      ) : (
        <Workspace
          key={host.id}
          {...{ host, hosts, setHid, prefs, panel, toggle, mobile, drawer, notify }}
          settings={() => {
            drawer(false)
            setSettings(true)
          }}
        />
      )}
      <WindowControls />
      {notice && (
        <div role="status" className="toast" onClick={() => notify('')}>
          {notice}
          <X size={15} />
        </div>
      )}
    </main>
  )
}

type Work = {
  host: Host
  hosts: Host[]
  setHid: (v: string) => void
  prefs: Prefs
  panel: boolean
  toggle: (v: boolean) => void
  mobile: boolean
  drawer: (v: boolean) => void
  notify: (s: string) => void
  settings: () => void
}
function Workspace({
  host,
  hosts,
  setHid,
  prefs,
  panel,
  toggle,
  mobile,
  drawer,
  notify,
  settings,
}: Work) {
  const key = host.id
  const [data, setData] = useState<Inventory>(empty),
    [loadError, setLoadError] = useState(''),
    [loading, setLoading] = useState(true)
  const [view, setView] = useSaved<'project' | 'session'>(key + '/view', 'session')
  const [pins, setPins] = useSaved<Record<string, boolean>>(key + '/pins', {})
  const [groups, setGroups] = useSaved<Record<string, boolean>>(key + '/groups', {})
  const [added, setAdded] = useSaved<string[]>(key + '/projects', [])
  const [projectDialog, setProjectDialog] = useState(false)
  const sessions = useRef<HTMLDivElement>(null)
  const [th, setTh] = useState<Thread>(),
    [cwd, setCwd] = useState('')
  const [setup, ready] = useState(false),
    [search, find] = useState(''),
    [arch, archive] = useState(false)
  const [menu, setMenu] = useState<Menu>(),
    [rename, setRename] = useState<Thread>()
  const [limit, setLimit] = useState<Record<string, number>>({})
  const seq = useRef(0),
    initial = useRef(true),
    searchBox = useRef<HTMLInputElement>(null)
  const refresh = useCallback(async () => {
    const current = ++seq.current
    try {
      const x = await api<Inventory>('list', { host: key })
      if (seq.current !== current) return
      setData(x)
      setLoadError('')
      if (initial.current) {
        initial.current = false
        const prior = saved<string | null>(key + '/open', null)
        const active =
          x.items.find((t) => t.id === prior && !t.archived) ??
          (prior === null ? x.items.find((t) => !t.archived) : undefined)
        setTh(active)
        setCwd(saved(key + '/cwd', '') || active?.cwd || x.items[0]?.cwd || x.home)
        ready(true)
      } else setTh((old) => old && (x.items.find((t) => t.id === old.id) ?? old))
    } catch (e: any) {
      setLoadError(e.message)
    } finally {
      if (current === seq.current) setLoading(false)
    }
  }, [key])
  useEffect(() => {
    void refresh()
    const tick = setInterval(() => {
      if (!document.hidden) void refresh()
    }, 15000)
    return () => {
      clearInterval(tick)
      seq.current++
    }
  }, [refresh])
  function choose(t?: Thread, path?: string) {
    setTh(t)
    save(key + '/open', t?.id || '')
    setMenu(undefined)
    drawer(false)
    if (!t) {
      archive(false)
      if (path) {
        setCwd(path)
        save(key + '/cwd', path)
      }
    }
  }
  const newChat = () => {
    choose(undefined, th?.cwd || cwd)
    queueMicrotask(() => document.querySelector('textarea')?.focus())
  }
  useEffect(() => {
    function shortcut(e: KeyboardEvent) {
      if (e.defaultPrevented || document.querySelector('dialog[open]')) return
      if (e.key === 'Escape') {
        setMenu(undefined)
        setRename(undefined)
        drawer(false)
        find('')
      }
      if (e.ctrlKey && e.key.toLowerCase() === 'k') {
        e.preventDefault()
        toggle(true)
        if (innerWidth <= 760) drawer(true)
        setTimeout(() => searchBox.current?.focus(), 60)
      }
      if (e.altKey && e.key.toLowerCase() === 'n') {
        e.preventDefault()
        newChat()
      }
    }
    window.addEventListener('keydown', shortcut)
    return () => window.removeEventListener('keydown', shortcut)
  })
  const pinned = (t: Thread) => pins[t.id] ?? !!t.pinned
  function pin(t: Thread) {
    setPins({ ...pins, [t.id]: !pinned(t) })
    setMenu(undefined)
  }
  function showMenu(t: Thread, x: number, y: number) {
    setMenu({
      t,
      x: Math.min(x, window.innerWidth - 212),
      y: Math.max(8, Math.min(y, window.innerHeight - 352)),
    })
  }
  const operate = async (t: Thread, op: string, options: object = {}) => {
    setMenu(undefined)
    if (op === 'compact' && !confirm('让 Codex 压缩当前会话的上下文？')) return
    if (op === 'archive' && !confirm('归档“' + t.title + '”？可从已归档列表恢复。')) return
    try {
      if (op === 'attach' || op === 'detach' || op === 'cancelDetach') {
        const message = await changeConnection(key, t.id, op)
        if (message) notify(message)
        void refresh()
        return
      }
      const result = await api(op, { host: key, sid: t.id, ...options })
      if (op === 'fork') choose(result)
      if (op === 'archive' && th?.id === t.id) choose()
      if (op === 'unarchive') {
        archive(false)
        choose({ ...t, archived: false })
      }
      if (op === 'compact') notify('已请求压缩上下文')
      setRename(undefined)
      void refresh()
    } catch (e: any) {
      notify(e.message)
    }
  }
  const projects = [
    ...new Set([...added, ...data.items.filter((t) => !t.archived && t.cwd).map((t) => t.cwd)]),
  ]
  const filtered = data.items.filter(
    (t) =>
      !!t.archived === arch &&
      (t.title + ' ' + t.cwd + ' ' + t.id).toLowerCase().includes(search.trim().toLowerCase()),
  )
  const regular = filtered.filter((t) => !pinned(t) || arch)
  const byProject = new Map<string, Thread[]>()
  if (!arch) {
    for (const path of added)
      if (path.toLowerCase().includes(search.trim().toLowerCase())) byProject.set(path, [])
  }
  for (const t of filtered) {
    if (!byProject.has(t.cwd)) byProject.set(t.cwd, [])
    byProject.get(t.cwd)!.push(t)
  }
  const link = (t: Thread) => (
    <div
      key={t.id}
      className={'session ' + (th?.id === t.id ? 'current' : '')}
      onContextMenu={(e) => {
        e.preventDefault()
        showMenu(t, e.clientX, e.clientY)
      }}
    >
      <button title={t.title + '\n' + t.cwd} className="session-body" onClick={() => choose(t)}>
        {data.waiting.includes(t.id) ? (
          <MessageCircleQuestion size={14} />
        ) : data.busy.includes(t.id) ? (
          <LoaderCircle className="spin" size={14} />
        ) : null}
        <span>{t.title}</span>
        <time>{timeLabel(t.updated)}</time>
      </button>
      <button
        className="icon reveal"
        title="会话操作"
        onClick={(e) => showMenu(t, e.clientX, e.clientY)}
      >
        <Ellipsis />
      </button>
    </div>
  )
  function section(label: string, items: Thread[], icon?: ReactNode) {
    if (!items.length) return null
    const max = limit[label] || 60
    return (
      <div className="thread-list" key={label}>
        <div className="group-label">
          {icon}
          {label}
        </div>
        {items.slice(0, max).map(link)}
        {items.length > max && (
          <button className="textbtn showmore" onClick={() => setLimit({ ...limit, [label]: max + 80 })}>
            显示更多
          </button>
        )}
      </div>
    )
  }
  const now = new Date().setHours(0, 0, 0, 0)
  const groupsByTime = ['今天', '昨天', '过去 7 天', '更早']
  const category = (t: Thread) => {
    const age = (now - t.updated * 1000) / 86400000
    return age <= 0 ? 0 : age <= 1 ? 1 : age <= 6 ? 2 : 3
  }
  const sidebar = () => {
    if (loading)
      return (
        <div className="center">
          <LoaderCircle className="spin" size={18} />
          正在读取 {host.name}
        </div>
      )
    if (loadError)
      return (
        <div className="warning">
          {loadError}
          <button className="chip" onClick={refresh}>
            重试
          </button>
        </div>
      )
    if (!filtered.length && (view === 'session' || !byProject.size))
      return (
        <div className="center">{search ? '没有匹配的会话' : arch ? '没有已归档会话' : '没有会话'}</div>
      )
    return (
      <>
        {!arch && section('已置顶', filtered.filter(pinned), <Pin size={13} />)}
        {view === 'session'
          ? groupsByTime.map((label, i) =>
              section(
                label,
                regular.filter((t) => category(t) === i),
              ),
            )
          : [...byProject]
              .sort((a, b) => Number(!!pins['dir:' + b[0]]) - Number(!!pins['dir:' + a[0]]))
              .map(([dir, items], i) => {
                const open = !!search || (groups[dir] ?? (i === 0 || th?.cwd === dir))
                const id = 'dir:' + dir
                return (
                  <div className="project" key={dir} data-project={dir}>
                    <div className="project-head">
                      <button title={dir} onClick={() => setGroups({ ...groups, [dir]: !open })}>
                        <ChevronRight size={14} className={open ? 'down' : ''} />
                        {open ? <FolderOpen size={16} /> : <Folder size={16} />}
                        <span>{projectName(dir)}</span>
                      </button>
                      <button
                        className={'icon ' + (pins[id] ? 'blue' : '')}
                        title={pins[id] ? '取消置顶项目' : '置顶项目'}
                        onClick={() => setPins({ ...pins, [id]: !pins[id] })}
                      >
                        <Pin size={14} />
                      </button>
                      <button
                        className="icon"
                        title="在项目中新建会话"
                        onClick={() => choose(undefined, dir)}
                      >
                        <Plus />
                      </button>
                      {!items.length && (
                        <button
                          className="icon"
                          title="从列表移除，不删除文件夹"
                          onClick={() => setAdded(added.filter((path) => path !== dir))}
                        >
                          <X />
                        </button>
                      )}
                    </div>
                    {open && (
                      <div className="nested">
                        {!items.length && (
                          <button className="textbtn showmore" onClick={() => choose(undefined, dir)}>
                            <SquarePen size={14} />
                            新建会话
                          </button>
                        )}
                        {items.slice(0, limit[id] || 6).map(link)}
                        {items.length > (limit[id] || 6) && (
                          <button
                            className="showmore textbtn"
                            onClick={() => setLimit({ ...limit, [id]: items.length })}
                          >
                            查看全部 {items.length} 条
                          </button>
                        )}
                      </div>
                    )}
                  </div>
                )
              })}
      </>
    )
  }
  const t = menu?.t
  const collapse = () => (innerWidth <= 760 ? drawer(!mobile) : toggle(!panel))
  return (
    <>
      {projectDialog && (
        <ProjectDialog
          host={host}
          home={data.home}
          current={th?.cwd || cwd}
          close={() => setProjectDialog(false)}
          done={(dir) => {
            setProjectDialog(false)
            setAdded([dir, ...added.filter((path) => path !== dir)])
            setGroups({ ...groups, [dir]: true })
            setView('project')
            find('')
            choose(undefined, dir)
            requestAnimationFrame(() => {
              const entries = sessions.current?.querySelectorAll<HTMLElement>('[data-project]')
              Array.from(entries ?? [])
                .find((entry) => entry.dataset.project === dir)
                ?.scrollIntoView({ block: 'nearest' })
              document.querySelector('textarea')?.focus()
            })
          }}
        />
      )}
      {mobile && <div className="scrim" onClick={() => drawer(false)} />}
      <aside className={(panel ? '' : 'hidden ') + (mobile ? 'mobile' : '')}>
        <div className="brand">
          <img src="/mark.svg" />
          MultiCodex
          <div className="spacer" />
          <button className="icon" onClick={collapse} title="折叠侧栏">
            <PanelLeft />
          </button>
        </div>
        <HostTabs hosts={hosts} value={key} select={setHid} />
        <div className="new-chat">
          <button className="primary" title="新建会话 (Alt+N)" onClick={newChat}>
            <SquarePen size={17} />
            新建会话
            <span className="spacer" />
            <kbd>Alt N</kbd>
          </button>
          <button
            className="secondary"
            title="新建项目"
            disabled={!setup}
            onClick={() => setProjectDialog(true)}
          >
            <FolderPlus />
            新建项目
          </button>
        </div>
        <div className="search">
          <Search size={17} />
          <input
            ref={searchBox}
            placeholder="搜索会话或项目"
            value={search}
            onChange={(e) => find(e.target.value)}
          />
          {search ? (
            <button className="icon" title="清空" onClick={() => find('')}>
              <X />
            </button>
          ) : (
            <kbd>Ctrl K</kbd>
          )}
        </div>
        <div className="filters">
          <button className={view === 'session' ? 'on' : ''} onClick={() => setView('session')}>
            <MessageSquare size={14} />
            会话
          </button>
          <button className={view === 'project' ? 'on' : ''} onClick={() => setView('project')}>
            <FolderClosed size={14} />
            项目
          </button>
          <div className="spacer" />
          <button
            className={'icon ' + (arch ? 'on' : '')}
            title={arch ? '查看活跃会话' : '已归档'}
            onClick={() => archive(!arch)}
          >
            <Archive />
          </button>
          <button
            className="icon"
            title="刷新会话"
            onClick={() => {
              setLoading(true)
              void refresh()
            }}
          >
            <RefreshCw />
          </button>
        </div>
        {arch && (
          <div className="archive-label">
            已归档{' '}
            <button className="icon" onClick={() => archive(false)}>
              <X />
            </button>
          </div>
        )}
        <div className="sessions" ref={sessions} onScroll={() => setMenu(undefined)}>
          {sidebar()}
        </div>
        <div className="side-foot">
          <button onClick={settings}>
            <Gear size={18} />
            设置
          </button>
          <span title={host.target}>
            <i className={'dot ' + (loadError || !data.cli ? 'bad' : loading ? 'muted' : '')} />
            {loadError
              ? '未连接'
              : !data.cli
                ? '未找到 CLI'
                : host.kind === 'wsl'
                  ? host.target
                  : host.name}
          </span>
        </div>
      </aside>
      <div className="main">
        <header>
          <button
            className={'icon unfold ' + (panel ? 'hide-desktop' : '')}
            title="展开侧栏"
            onClick={collapse}
          >
            <PanelLeft />
          </button>
          {th ? (
            <>
              <div className="crumb" title={th.cwd}>
                <Folder size={16} />
                <span>{th.project}</span>
                <ChevronRight size={14} />
              </div>
              <strong title={th.title}>{th.title}</strong>
            </>
          ) : (
            <strong>新建会话</strong>
          )}
          <div className="spacer" />
          {th && (
            <>
              <button
                className={'icon ' + (pinned(th) ? 'blue' : '')}
                title={pinned(th) ? '取消置顶' : '置顶会话'}
                onClick={() => pin(th)}
              >
                {pinned(th) ? <PinOff /> : <Pin />}
              </button>
              <button
                className="icon"
                title="更多操作"
                onClick={(e) => showMenu(th, e.clientX - 185, 52)}
              >
                <Ellipsis />
              </button>
            </>
          )}
          <button className="icon mobile-new" onClick={newChat} title="新建会话">
            <SquarePen />
          </button>
        </header>
        {setup ? (
          <Chat
            key={th?.id || 'new'}
            thread={th}
            host={host}
            cwd={th?.cwd || cwd}
            home={data.home}
            setCwd={(v) => {
              setCwd(v)
              save(key + '/cwd', v)
            }}
            projects={projects}
            prefs={prefs}
            refresh={refresh}
            select={choose}
            fork={() => th && operate(th, 'fork')}
            compact={() => th && operate(th, 'compact')}
            rename={() => setRename(th)}
            newChat={newChat}
            newProject={() => setProjectDialog(true)}
            settings={settings}
            notify={notify}
          />
        ) : (
          <div className="center full">
            {loadError ? (
              <>
                <CircleAlert />
                {loadError}
                <button className="chip" onClick={refresh}>
                  重试
                </button>
              </>
            ) : (
              <LoaderCircle className="spin" />
            )}
          </div>
        )}
      </div>
      {menu && t && (
        <>
          <div className="menu-cover" onClick={() => setMenu(undefined)} />
          <div className="popup menu" style={{ left: menu.x, top: menu.y }}>
            <button onClick={() => pin(t)}>
              {pinned(t) ? <PinOff /> : <Pin />}
              {pinned(t) ? '取消置顶' : '置顶会话'}
            </button>
            <button
              onClick={() => {
                setRename(t)
                setMenu(undefined)
              }}
            >
              <Pencil />
              重命名
            </button>
            <button
              onClick={() => {
                void navigator.clipboard.writeText(t.cwd)
                notify('已复制项目路径')
                setMenu(undefined)
              }}
            >
              <Copy />
              复制项目路径
            </button>
            <button
              onClick={async () => {
                setMenu(undefined)
                try {
                  await navigator.clipboard.writeText(t.id)
                  notify('已复制会话 ID')
                } catch {
                  notify('无法写入剪贴板')
                }
              }}
            >
              <Copy />
              复制会话 ID
            </button>
            {!t.archived && (
              <>
                {data.detachPending?.includes(t.id) ? (
                  <button onClick={() => operate(t, 'cancelDetach')}>
                    <Clock3 />
                    取消自动断开
                  </button>
                ) : data.attached?.includes(t.id) ? (
                  <button onClick={() => operate(t, 'detach')}>
                    <Unplug />
                    断开会话
                  </button>
                ) : (
                  <button onClick={() => operate(t, 'attach')}>
                    <Plug />
                    连接会话
                  </button>
                )}
                <button onClick={() => operate(t, 'fork')}>
                  <GitFork />
                  创建分支
                </button>
                <button onClick={() => operate(t, 'compact')}>
                  <Minimize2 />
                  压缩上下文
                </button>
              </>
            )}
            <button onClick={() => operate(t, t.archived ? 'unarchive' : 'archive')}>
              {t.archived ? <ArchiveRestore /> : <Archive />}
              {t.archived ? '取消归档' : '归档会话'}
            </button>
          </div>
        </>
      )}
      {rename && (
        <div className="modal">
          <form
            onSubmit={(e) => {
              e.preventDefault()
              void operate(rename, 'rename', { name: new FormData(e.currentTarget).get('name') })
            }}
          >
            <h3>重命名会话</h3>
            <input autoFocus required name="name" maxLength={160} defaultValue={rename.title} />
            <div className="actions">
              <button type="button" className="secondary" onClick={() => setRename(undefined)}>
                取消
              </button>
              <button className="primary">
                <Check size={16} />
                保存
              </button>
            </div>
          </form>
        </div>
      )}
    </>
  )
}
createRoot(document.getElementById('root')!).render(<App />)
