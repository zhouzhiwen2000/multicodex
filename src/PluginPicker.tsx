import { useEffect, useRef, useState } from 'react'
import { Globe, Check, LoaderCircle, Puzzle, RefreshCw, X } from 'lucide-react'
import { api, type Host } from './api'
import { availablePlugins, edgePlugin, isolatedPlugin, matchPlugins, type Plugin } from './plugins'

type Props = {
  host: Host
  cwd: string
  initial: string
  choose: (item: Plugin) => void
  close: () => void
}

export function PluginPicker({ host, cwd, initial, choose, close }: Props) {
  const dialog = useRef<HTMLDialogElement>(null)
  const [query, search] = useState(initial)
  const [items, show] = useState<Plugin[]>([])
  const [error, fail] = useState('')
  const [loading, load] = useState(true)
  const [refresh, retry] = useState(0)
  const [index, select] = useState(0)
  useEffect(() => {
    const node = dialog.current!
    node.showModal()
    node.querySelector('input')?.focus()
    return () => node.close()
  }, [])
  useEffect(() => {
    let active = true
    load(true)
    fail('')
    select(0)
    api<Plugin[]>('plugins', { host: host.id, cwd })
      .then((list) => {
        if (active) show(list)
      })
      .catch((e) => {
        if (active) fail(e.message)
      })
      .finally(() => {
        if (active) load(false)
      })
    return () => {
      active = false
    }
  }, [host.id, cwd, refresh])
  const windows = host.kind === 'windows'
  const filtered = matchPlugins(availablePlugins(items, windows), query)
  const enabled = filtered.filter((p) => p.enabled)
  useEffect(() => {
    dialog.current?.querySelector('[aria-selected=true]')?.scrollIntoView({ block: 'nearest' })
  }, [index, query, loading])
  return (
    <dialog
      ref={dialog}
      className="goal-dialog plugins-dialog"
      aria-labelledby="plugins-title"
      onCancel={(e) => {
        e.preventDefault()
        close()
      }}
    >
      <header>
        <Puzzle size={18} />
        <h3 id="plugins-title">插件 · {host.name}</h3>
        <div className="spacer" />
        <button className="icon" title="刷新插件" disabled={loading} onClick={() => retry((n) => n + 1)}>
          <RefreshCw />
        </button>
        <button className="icon" title="关闭" onClick={close}>
          <X />
        </button>
      </header>
      <div className="plugin-search">
        <input
          aria-label="搜索插件"
          placeholder="搜索已安装的插件"
          value={query}
          onChange={(e) => {
            search(e.target.value)
            select(0)
          }}
          onKeyDown={(e) => {
            if (e.nativeEvent.isComposing || !enabled.length) return
            if (e.key === 'ArrowUp' || e.key === 'ArrowDown') {
              e.preventDefault()
              select((index + enabled.length + (e.key === 'ArrowDown' ? 1 : -1)) % enabled.length)
            }
            if (e.key === 'Enter' && enabled[index]) {
              e.preventDefault()
              choose(enabled[index])
            }
          }}
        />
      </div>
      {windows && filtered.includes(edgePlugin) && (
        <div className="extension-info">
          首次使用需在 Edge 安装{' '}
          <a
            target="_blank"
            rel="noopener noreferrer"
            href="https://chromewebstore.google.com/detail/playwright-extension/mmlmfjhmonkocbjadbfplnigmagldckm"
          >
            Playwright 扩展
          </a>
          。可在扩展中断开连接。
        </div>
      )}
      <div className="plugin-list" role="listbox" aria-label="已安装的插件">
        {loading && (
          <div className="center">
            <LoaderCircle size={16} className="spin" />
            正在读取插件
          </div>
        )}
        {error && (
          <div role="alert" className="warning">
            {error}
          </div>
        )}
        {!loading && !error && !filtered.length ? (
          <div className="center">{items.length ? '没有匹配的插件' : '当前环境未发现已安装的插件'}</div>
        ) : (
          filtered.map((p) => (
            <button
              key={p.id}
              role="option"
              aria-selected={p === enabled[index]}
              disabled={!p.enabled}
              title={p.id + '\n' + p.description}
              onClick={() => choose(p)}
            >
              {p.id === edgePlugin.id || p.id === isolatedPlugin.id ? (
                <Globe size={16} />
              ) : (
                <Puzzle size={16} />
              )}
              <span>
                <strong>{p.label}</strong>
                <small>{p.description}</small>
              </span>
              {!p.enabled ? <small>不可用</small> : p === enabled[index] ? <Check size={15} /> : null}
            </button>
          ))
        )}
      </div>
    </dialog>
  )
}
