import { useLayoutEffect, useEffect, useState, useRef } from 'react'
import { Terminal, Monitor, Server, Check, ChevronDown, Search } from 'lucide-react'
import type { Host } from './api'

const Win = () => (
  <svg width="14" height="14" viewBox="0 0 16 16" fill="currentColor">
    <path d="M1 2.6 7 1.8v5.7H1zm7-1L15 .6v6.9H8zM1 8.5h6v5.8l-6-.8zm7 0h7v7l-7-1z" />
  </svg>
)
function hostIcon(host: Host) {
  return host.kind === 'windows' ? (
    <Win />
  ) : host.kind === 'local' ? (
    <Monitor size={15} />
  ) : host.kind === 'wsl' ? (
    <Terminal size={16} strokeWidth={2.2} />
  ) : (
    <Server size={15} />
  )
}

function address(h: Host) {
  if (h.kind === 'windows' || h.kind === 'local') return '本机'
  return h.target + (h.port ? ':' + h.port : '')
}

export function HostTabs({
  hosts,
  value,
  select,
}: {
  hosts: Host[]
  value: string
  select: (id: string) => void
}) {
  const root = useRef<HTMLDivElement>(null)
  const list = useRef<HTMLDivElement>(null)
  const picker = useRef<HTMLButtonElement>(null)
  const results = useRef<HTMLDivElement>(null)
  const [width, setWidth] = useState(0)
  const [open, setOpen] = useState(false)
  const [query, setQuery] = useState('')
  const [index, setIndex] = useState(0)
  const active = hosts.findIndex((h) => h.id === value)
  const filtered = hosts.filter((h) =>
    [h.name, h.kind, address(h)].join(' ').toLowerCase().includes(query.trim().toLowerCase()),
  )
  const selected = Math.min(index, filtered.length - 1)
  const [longest, setLongest] = useState(0)
  // Keep the labels when three environments fit without their icons.
  const more = hosts.length > 3 || (width > 0 && (longest + 15) * hosts.length > width)
  const compact = !more && (longest + 36) * hosts.length > width
  const slots = Math.min(hosts.length, more ? (width >= 294 ? 3 : 2) : 3)

  useLayoutEffect(() => {
    const bar = root.current!
    const resize = () => {
      const labels = list.current?.querySelectorAll('button span')
      if (!bar.clientWidth || !labels) return
      setWidth(bar.clientWidth - 6)
      setLongest(Math.max(0, ...Array.from(labels, (label) => label.scrollWidth)))
    }
    const observer = new ResizeObserver(resize)
    observer.observe(bar)
    resize()
    return () => observer.disconnect()
  }, [hosts, value])

  useLayoutEffect(() => {
    if (!more) setOpen(false)
    const rail = list.current!
    const item = rail.children[active] as HTMLElement | undefined
    if (!item || !rail.clientWidth) return
    const step = item.offsetWidth + 3
    const start = Math.min(Math.max(active - Math.floor((slots - 1) / 2), 0), hosts.length - slots)
    rail.scrollLeft = start * step
  }, [active, slots, width, more, hosts])

  useEffect(() => {
    const rail = list.current!
    function wheel(e: WheelEvent) {
      if (e.ctrlKey || Math.abs(e.deltaX) >= Math.abs(e.deltaY) || rail.scrollWidth <= rail.clientWidth)
        return
      e.preventDefault()
      const item = rail.firstElementChild as HTMLElement
      rail.scrollBy({ left: Math.sign(e.deltaY) * (item.offsetWidth + 3), behavior: 'smooth' })
    }
    rail.addEventListener('wheel', wheel, { passive: false })
    return () => rail.removeEventListener('wheel', wheel)
  }, [])

  useEffect(() => {
    if (!open) return
    const outside = (e: PointerEvent) => {
      if (!root.current?.contains(e.target as Node)) setOpen(false)
    }
    document.addEventListener('pointerdown', outside)
    return () => document.removeEventListener('pointerdown', outside)
  }, [open])
  useLayoutEffect(() => {
    results.current?.children[selected]?.scrollIntoView({ block: 'nearest' })
  }, [selected, open, query])

  function choose(id: string, focus = false) {
    setOpen(false)
    select(id)
    if (focus || value === id)
      requestAnimationFrame(() => {
        const tab = document.querySelector<HTMLElement>('.host-rail .selected')
        tab?.focus({ preventScroll: true })
        tab?.scrollIntoView({ block: 'nearest', inline: 'nearest' })
      })
  }

  return (
    <div
      className="host-switcher"
      ref={root}
      onBlur={(e) => {
        if (e.relatedTarget && !e.currentTarget.contains(e.relatedTarget)) setOpen(false)
      }}
      onKeyDown={(e) => {
        if (e.key === 'Escape' && open && !e.nativeEvent.isComposing) {
          e.preventDefault()
          e.stopPropagation()
          setOpen(false)
          picker.current?.focus()
        }
      }}
    >
      <div className="host-tabs tabs">
        <div
          className={compact ? 'host-rail compact' : 'host-rail'}
          ref={list}
          aria-label="切换环境"
          role="group"
          style={{ gridAutoColumns: `calc((100% - ${3 * (slots - 1)}px) / ${slots})` }}
          onKeyDown={(e) => {
            if (!['ArrowRight', 'ArrowLeft', 'Home', 'End'].includes(e.key)) return
            e.preventDefault()
            const i =
              e.key === 'Home'
                ? 0
                : e.key === 'End'
                  ? hosts.length - 1
                  : (active + hosts.length + (e.key === 'ArrowRight' ? 1 : -1)) % hosts.length
            choose(hosts[i].id, true)
          }}
        >
          {hosts.map((h) => (
            <button
              key={h.id}
              title={h.name + ' · ' + address(h)}
              className={value === h.id ? 'selected' : ''}
              aria-pressed={value === h.id}
              tabIndex={value === h.id ? 0 : -1}
              onClick={() => choose(h.id)}
            >
              {hostIcon(h)}
              <span>{h.name}</span>
            </button>
          ))}
        </div>
        {more && (
          <button
            ref={picker}
            className="host-more"
            title="全部环境"
            aria-label="全部环境"
            aria-expanded={open}
            onClick={() => {
              setQuery('')
              setIndex(active)
              setOpen(!open)
            }}
          >
            <ChevronDown size={15} />
          </button>
        )}
      </div>
      {open && (
        <div className="host-picker">
          <div className="search">
            <Search size={15} />
            <input
              autoFocus
              value={query}
              placeholder="搜索环境或 SSH 地址"
              aria-label="搜索环境或 SSH 地址"
              role="combobox"
              aria-controls="host-results"
              aria-expanded="true"
              aria-activedescendant={selected >= 0 ? 'host-choice-' + selected : undefined}
              onChange={(e) => {
                setQuery(e.target.value)
                setIndex(0)
              }}
              onKeyDown={(e) => {
                if (e.nativeEvent.isComposing || e.nativeEvent.keyCode === 229 || !filtered.length)
                  return
                if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
                  e.preventDefault()
                  setIndex(
                    (selected + (e.key === 'ArrowUp' ? -1 : 1) + filtered.length) % filtered.length,
                  )
                }
                if (e.key === 'Enter') {
                  e.preventDefault()
                  choose(filtered[selected].id, true)
                }
              }}
            />
            <span>{filtered.length}</span>
          </div>
          <div
            ref={results}
            id="host-results"
            className="host-results"
            role="listbox"
            aria-label="全部环境"
          >
            {filtered.map((h, i) => (
              <button
                key={h.id}
                id={'host-choice-' + i}
                role="option"
                aria-selected={h.id === value}
                className={i === selected ? 'highlighted' : ''}
                onMouseMove={() => setIndex(i)}
                onMouseDown={(e) => e.preventDefault()}
                tabIndex={-1}
                onClick={() => choose(h.id, true)}
              >
                {hostIcon(h)}
                <span>
                  {h.name}
                  <small>{address(h)}</small>
                </span>
                {value === h.id && <Check size={16} />}
              </button>
            ))}
          </div>
          {!filtered.length && <div className="center">没有匹配的环境</div>}
        </div>
      )}
    </div>
  )
}
