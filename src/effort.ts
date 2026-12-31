export function effortLabel(value?: string) {
  if (!value) return 'Auto'
  if (value === 'xhigh') return 'Extra High'
  return value[0].toUpperCase() + value.slice(1)
}

export type ReasoningChoice = { model?: string; effort?: string }

export function reasoningKey(host: string, sid: string) {
  return 'reasoning:' + JSON.stringify([host, sid])
}

// An explicit empty string means Auto, even if the index still has the previous turn.
export function resolveEffort(choice: ReasoningChoice, previous?: string) {
  return choice.effort ?? previous ?? ''
}

export function changeModel(model: string, effort: string, supported: string[]): ReasoningChoice {
  return { model, effort: supported.includes(effort) ? effort : '' }
}
