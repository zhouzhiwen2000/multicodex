import { useLayoutEffect, useRef } from 'react'
import {
  ClipboardList,
  Target,
  Boxes,
  Puzzle,
  Globe,
  Plug,
  Unplug,
  Gauge,
  SquarePen,
  Pencil,
  GitFork,
  Minimize2,
  Square,
  Settings,
  CornerDownLeft,
} from 'lucide-react'
import type { Command } from './slash'

const icons = {
  plan: ClipboardList,
  goal: Target,
  plugins: Puzzle,
  browser: Globe,
  attach: Plug,
  detach: Unplug,
  isolated: Globe,
  model: Boxes,
  effort: Gauge,
  new: SquarePen,
  rename: Pencil,
  fork: GitFork,
  compact: Minimize2,
  stop: Square,
  settings: Settings,
}

export function CommandMenu({
  items,
  index,
  highlight,
  choose,
}: {
  items: { name: Command; label: string }[]
  index: number
  highlight: (value: number) => void
  choose: (name: Command) => void
}) {
  const list = useRef<HTMLDivElement>(null)
  useLayoutEffect(() => {
    const menu = list.current!
    const composer = menu.parentElement!
    function size() {
      const { top, bottom } = composer.getBoundingClientRect()
      const above = top - 22,
        below = innerHeight - bottom - 22
      const down = above < 205 && below > above
      menu.classList.toggle('below', down)
      menu.style.maxHeight = Math.max(56, Math.min(352, down ? below : above)) + 'px'
    }
    const observer = new ResizeObserver(size)
    observer.observe(composer)
    window.addEventListener('resize', size)
    size()
    return () => {
      observer.disconnect()
      window.removeEventListener('resize', size)
    }
  }, [])
  useLayoutEffect(() => {
    list.current?.children[index]?.scrollIntoView({ block: 'nearest' })
  }, [index, items.length])
  return (
    <div className="popup commands" role="listbox" aria-label="斜杠命令" id="commands" ref={list}>
      {items.map(({ name, label }, i) => {
        const Icon = icons[name]
        return (
          <button
            role="option"
            aria-selected={i === index}
            id={'cmd-' + name}
            key={name}
            tabIndex={-1}
            onMouseDown={(e) => e.preventDefault()}
            onMouseMove={() => highlight(i)}
            onClick={() => choose(name)}
          >
            <Icon />
            <strong>/{name}</strong>
            <span>{label}</span>
            {i === index && <CornerDownLeft />}
          </button>
        )
      })}
    </div>
  )
}
