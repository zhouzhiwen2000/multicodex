import type { Row } from './api'

export type PendingMessage = { id: number; text: string; attachments: number }

// One newly recorded user row acknowledges at most one local message.
export function reconcilePending(pending: PendingMessage[], previous: Row[], incoming: Row[]) {
  if (!pending.length) return pending
  const known = new Set(previous.map((row) => row.key))
  const remaining = pending.slice()
  for (const row of incoming) {
    if (row.role !== 'user' || known.has(row.key)) continue
    known.add(row.key)
    const index = remaining.findIndex((message) => message.text === row.text.trim())
    if (index !== -1) remaining.splice(index, 1)
    if (!remaining.length) break
  }
  return remaining.length === pending.length ? pending : remaining
}
