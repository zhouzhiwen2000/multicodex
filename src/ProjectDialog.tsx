import { useEffect, useRef, useState } from 'react'
import { ArrowUp, Folder, FolderOpen, FolderPlus, House, LoaderCircle, X } from 'lucide-react'
import { api, type Host } from './api'

type Props = {
  host: Host
  home: string
  current: string
  close: () => void
  done: (path: string) => void
}
type Listing = { path: string; parent: string; folders: string[] }

export function ProjectDialog({ host, home, current, close, done }: Props) {
  const dialog = useRef<HTMLDialogElement>(null)
  const [existing, setExisting] = useState(false)
  const [name, setName] = useState('')
  const [path, setPath] = useState(home || current)
  const [listing, setListing] = useState<Listing>()
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const join = (dir: string, child: string) =>
    dir.replace(/[\\/]+$/, '') + (host.kind === 'windows' ? '\\' : '/') + child

  useEffect(() => {
    const node = dialog.current!
    node.showModal()
    return () => node.close()
  }, [])

  async function submit(browse?: string) {
    if (busy) return
    setError('')
    setBusy(true)
    try {
      if (browse !== undefined) {
        const result = await api<Listing>('projectFolders', { host: host.id, path: browse })
        setPath(result.path)
        setListing(result)
      } else {
        done(
          await api<string>(existing ? 'openProject' : 'createProject', { host: host.id, path, name }),
        )
      }
    } catch (e: any) {
      setError(e.message === '未知操作' ? '请更新并重启 MultiCodex 后台服务' : e.message)
    } finally {
      setBusy(false)
    }
  }
  return (
    <dialog
      ref={dialog}
      className="goal-dialog project-dialog"
      aria-labelledby="project-title"
      onCancel={(e) => {
        e.preventDefault()
        if (!busy) close()
      }}
    >
      <header>
        <FolderPlus size={19} />
        <h3 id="project-title">新建项目</h3>
        <span title={host.target}>{host.name}</span>
        <div className="spacer" />
        <button className="icon" title="关闭" disabled={busy} onClick={close}>
          <X />
        </button>
      </header>
      <form
        onSubmit={(e) => {
          e.preventDefault()
          void submit()
        }}
      >
        <div className="filters">
          {['创建文件夹', '打开已有文件夹'].map((label, i) => (
            <button
              type="button"
              key={label}
              disabled={busy}
              aria-pressed={existing === !!i}
              className={existing === !!i ? 'on' : ''}
              onClick={() => {
                setExisting(!!i)
                setError('')
              }}
            >
              {label}
            </button>
          ))}
        </div>
        {!existing && (
          <label>
            项目名称
            <input
              autoFocus
              required
              placeholder="例如 my-project"
              value={name}
              disabled={busy}
              onChange={(e) => {
                setName(e.target.value)
                setError('')
              }}
            />
          </label>
        )}
        <label htmlFor="project-path">{existing ? '项目文件夹' : '存放位置'}</label>
        <div className="folder-path">
          <input
            id="project-path"
            required
            value={path}
            disabled={busy}
            placeholder="输入绝对路径"
            onChange={(e) => {
              setPath(e.target.value)
              setListing(undefined)
              setError('')
            }}
          />
          <button
            type="button"
            className="secondary"
            disabled={busy || !path}
            onClick={() => void submit(path)}
          >
            <FolderOpen /> 浏览
          </button>
        </div>
        {listing && (
          <div className="folder-list">
            <div>
              <button
                type="button"
                disabled={busy || path === listing.parent}
                onClick={() => void submit(listing.parent)}
              >
                <ArrowUp size={15} />
                上一级
              </button>
              <button type="button" disabled={busy || !home} onClick={() => void submit(home)}>
                <House size={15} />
                主目录
              </button>
              {current && (
                <button type="button" disabled={busy} onClick={() => void submit(current)}>
                  当前工作目录
                </button>
              )}
            </div>
            {listing.folders.map((dir) => (
              <button
                type="button"
                key={dir}
                disabled={busy}
                onClick={() => void submit(join(path, dir))}
              >
                <Folder size={15} />
                {dir}
              </button>
            ))}
            {!listing.folders.length && <p>没有可见的子文件夹</p>}
          </div>
        )}
        {!existing && name && path && <p className="project-preview">{join(path, name)}</p>}
        {error && (
          <div className="warning" role="alert">
            {error}
          </div>
        )}
        <div className="actions">
          <button className="secondary" type="button" disabled={busy} onClick={close}>
            取消
          </button>
          <button className="primary" disabled={busy || !path.trim() || (!existing && !name.trim())}>
            {busy && <LoaderCircle className="spin" />}
            {existing ? '打开项目' : '创建项目'}
          </button>
        </div>
      </form>
    </dialog>
  )
}
