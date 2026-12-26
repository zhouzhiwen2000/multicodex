import type { Prompt } from './api'

export function questionAndAnswer(question: string, answer: string) {
  return `- ${question}\n- ${answer}`
}

export function submittedAnswers(prompt: Prompt, choice: string, values: Record<string, string>) {
  // Async replies already carry the original question alongside the answer in turn/steer.
  if (choice !== 'accept' || prompt.method !== 'item/tool/requestUserInput' || prompt.call) return values

  return Object.fromEntries(
    prompt.questions.map(({ id, question, isSecret }) => {
      const answer = values[id]
      // Keep secret inputs literal and let the server reject unanswered questions.
      return [id, !isSecret && answer?.trim() ? questionAndAnswer(question, answer) : answer]
    }),
  )
}
