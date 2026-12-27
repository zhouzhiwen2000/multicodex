export function effortLabel(value?: string) {
  if (!value) return 'Auto'
  if (value === 'xhigh') return 'Extra High'
  return value[0].toUpperCase() + value.slice(1)
}
