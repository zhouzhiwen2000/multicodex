import { useEffect, useState } from 'react'
import { closeDesktop, desktop } from './api'

type Action = 'ready' | 'minimize' | 'toggle' | 'close'
type Bridge = { api?: { window_control?: (action: Action) => Promise<boolean | null> } }
const native = () => (window as Window & { pywebview?: Bridge }).pywebview?.api?.window_control

export function WindowControls() {
  const [maximized, setMaximized] = useState<boolean | null>(null)
  useEffect(() => {
    if (!desktop) return
    let alive = true
    const ready = async () => {
      try {
        const result = await native()?.('ready')
        if (alive && typeof result === 'boolean') setMaximized(result)
      } catch {
        // Older renderers keep their native frame.
      }
    }
    const state = (e: Event) => setMaximized((e as CustomEvent<boolean>).detail)
    window.addEventListener('caption-state', state)
    window.addEventListener('pywebviewready', ready)
    if (native()) void ready()
    return () => {
      alive = false
      window.removeEventListener('caption-state', state)
      window.removeEventListener('pywebviewready', ready)
    }
  }, [])
  if (maximized === null) return null
  const toggle = maximized ? '向下还原' : '最大化'
  return (
    <div className="window-controls" role="group" aria-label="窗口控制" data-maximized={maximized}>
      <button title="最小化" aria-label="最小化" onClick={() => native()?.('minimize')}>
        <svg viewBox="0 0 16 16">
          <path d="M3 8.5h10" />
        </svg>
      </button>
      <button title={toggle} aria-label={toggle} onClick={() => native()?.('toggle')}>
        <svg viewBox="0 0 16 16">
          {maximized ? (
            <>
              <path d="M5.5 5V4A1.5 1.5 0 0 1 7 2.5h5A1.5 1.5 0 0 1 13.5 4v5A1.5 1.5 0 0 1 12 10.5H11" />
              <rect x="2.5" y="5.5" width="8" height="8" rx="1.5" />
            </>
          ) : (
            <rect x="3" y="3" width="10" height="10" rx="1.8" />
          )}
        </svg>
      </button>
      <button
        className="window-close"
        title="关闭窗口"
        aria-label="关闭窗口"
        onClick={async () => {
          if (!(await closeDesktop())) void native()?.('close')
        }}
      >
        <svg viewBox="0 0 16 16">
          <path d="m3.5 3.5 9 9m0-9-9 9" />
        </svg>
      </button>
    </div>
  )
}
