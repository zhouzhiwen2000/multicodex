import { useEffect, useRef, useState } from 'react'
import { LoaderCircle, Target, X } from 'lucide-react'
import { api, type Goal, type Thread, type Permission } from './api'

export const goalStatus = {
  active: '进行中',
  paused: '已暂停',
  complete: '已完成',
  blocked: '遇到阻碍',
  budgetLimited: '已达预算',
  usageLimited: '用量受限',
}

type Result = { goal: Goal | null; new?: Thread; warning?: string }
type Props = {
  host: string
  sid: string
  cwd: string
  model: string
  effort: string
  permission?: Permission
  initial: string
  close: () => void
  done: (result: Result) => void
}

export function GoalDialog({ host, sid, cwd, model, effort, permission, initial, close, done }: Props) {
  const dialog = useRef<HTMLDialogElement>(null)
  const [goal, setGoal] = useState<Goal | null>(null)
  const [objective, edit] = useState(initial)
  const [budget, setBudget] = useState('')
  const [loading, load] = useState(!!sid)
  const [saving, save] = useState(false)
  const [error, fail] = useState('')
  const [attempt, retry] = useState(0)
  useEffect(() => {
    const node = dialog.current!
    node.showModal()
    return () => node.close()
  }, [])
  useEffect(() => {
    if (!sid) return
    let ignore = false
    load(true)
    fail('')
    api<Result>('goal', { host, sid, action: 'get' })
      .then(({ goal: g }) => {
        if (ignore) return
        setGoal(g)
        edit(initial || g?.objective || '')
        setBudget(g?.tokenBudget?.toString() || '')
        load(false)
      })
      .catch((e) => {
        if (!ignore) fail(e.message)
      })
    return () => {
      ignore = true
    }
  }, [sid, host, initial, attempt])
  useEffect(() => {
    if (!loading) dialog.current?.querySelector('textarea')?.focus()
  }, [loading])
  async function apply(action: 'start' | 'clear' | 'pause' | 'resume') {
    if (saving || loading) return
    if (action === 'clear' && !confirm('清除当前目标？已生成的消息将保留。')) return
    save(true)
    fail('')
    try {
      const result = await api<Result>(permission ? 'goalWithPermissions' : 'goal', {
        permission,
        host,
        sid,
        action,
        cwd,
        model,
        effort,
        objective: objective.trim(),
        tokenBudget: budget ? Number(budget) : null,
      })
      done(result)
    } catch (e: any) {
      fail(e.message)
      save(false)
    }
  }
  const unchanged =
    goal && objective.trim() === goal.objective && budget === (goal.tokenBudget?.toString() || '')
  const active = goal?.status === 'active'
  return (
    <dialog
      className="goal-dialog"
      ref={dialog}
      aria-labelledby="goal-title"
      onCancel={(e) => {
        e.preventDefault()
        if (!saving) close()
      }}
    >
      <header>
        <Target size={20} />
        <h3 id="goal-title">会话目标</h3>
        <div className="spacer" />
        <button className="icon" title="关闭" disabled={saving} onClick={close}>
          <X />
        </button>
      </header>
      {loading ? (
        error ? (
          <>
            <p className="warning">{error}</p>
            <button className="secondary" onClick={() => retry((v) => v + 1)}>
              重试
            </button>
          </>
        ) : (
          <div className="center">
            <LoaderCircle className="spin" />
          </div>
        )
      ) : (
        <form
          onSubmit={(e) => {
            e.preventDefault()
            void apply(unchanged ? 'resume' : 'start')
          }}
        >
          {goal && (
            <p>
              {goalStatus[goal.status]} · 已用 {goal.tokensUsed.toLocaleString()} tokens
            </p>
          )}
          <textarea
            rows={4}
            aria-label="目标内容"
            placeholder="希望 Codex 完成什么？"
            required
            disabled={saving}
            value={objective}
            onChange={(e) => edit(e.target.value)}
          />
          <label>
            Token 预算
            <input
              type="number"
              min={1}
              max={Number.MAX_SAFE_INTEGER}
              step={1}
              value={budget}
              disabled={saving}
              onChange={(e) => setBudget(e.target.value)}
              placeholder="不限制"
            />
          </label>
          <p>
            启动后 Codex
            会自动继续执行，直到完成目标、遇到阻碍或达到预算。暂停或清除目标不会中断正在生成的回复。
          </p>
          {error && (
            <div className="warning" role="alert">
              {error}
            </div>
          )}
          <div className="actions">
            {goal && (
              <button
                className="textbtn danger"
                type="button"
                disabled={saving}
                onClick={() => apply('clear')}
              >
                清除目标
              </button>
            )}
            <div className="spacer" />
            {active && (
              <button
                className="secondary"
                type="button"
                disabled={saving}
                onClick={() => apply('pause')}
              >
                暂停
              </button>
            )}
            <button
              className="primary"
              disabled={saving || !objective.trim() || !!(unchanged && active)}
            >
              {saving && <LoaderCircle className="spin" />}
              {!goal ? '启动目标' : unchanged ? (active ? '正在执行' : '继续执行') : '更新并启动'}
            </button>
          </div>
        </form>
      )}
    </dialog>
  )
}
