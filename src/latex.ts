// Markdown treats \( and \[ as escaped punctuation. Convert completed pairs
// to remark-math syntax, leaving code samples and incomplete streams alone.
const markers = /^ {0,3}(`{3,}|~{3,})[^\n]*|`+|\\[\\`$()[\]]|\$\$(?!\$)/gm

function findEnd(source: string, start: number, close: string) {
  const scan = new RegExp(markers)
  scan.lastIndex = start
  let match: RegExpExecArray | null
  while ((match = scan.exec(source))) {
    if (match[0] === close) return match.index
    // A paired backslash is a TeX line break, even in \\[4pt].
    if (!/^\\[\\`$]$/.test(match[0])) break
  }
  return -1
}

export function normalizeLatex(source: string) {
  if (!/\\[([]|\$\$/.test(source)) return source
  const scan = new RegExp(markers)
  let result = ''
  let start = 0
  let token: RegExpExecArray | null
  while ((token = scan.exec(source))) {
    const [open, fence] = token
    if (fence) {
      const end = new RegExp('^ {0,3}' + fence[0] + '{' + fence.length + ',}[ \\t]*\\r?$', 'gm')
      end.lastIndex = scan.lastIndex
      if (!end.test(source)) break
      scan.lastIndex = end.lastIndex
      continue
    }
    if (open.startsWith('`')) {
      const end = new RegExp('(?<!`)' + open + '(?!`)', 'g')
      end.lastIndex = scan.lastIndex
      if (end.test(source)) scan.lastIndex = end.lastIndex
      continue
    }
    if (open !== '\\(' && open !== '\\[' && open !== '$$') continue

    const inline = open === '\\('
    const close = inline ? '\\)' : open === '\\[' ? '\\]' : '$$'
    const to = findEnd(source, scan.lastIndex, close)
    if (to < 0) continue
    const body = source.slice(scan.lastIndex, to).trim()
    if (!body || (inline && /\n\s*\n/.test(body))) continue
    const after = to + close.length
    result += source.slice(start, token.index)
    if (inline) {
      // Adjacent $ delimiters otherwise merge into a single marker.
      if (result.endsWith('$')) result += '\u200b'
      const marker = body.includes('$') ? '$$' : '$'
      result += marker + body + marker
    } else {
      // Display fences must occupy their own lines, including for $$x$$.
      const line = source.slice(source.lastIndexOf('\n', token.index - 1) + 1, token.index)
      const prefix = /^[ \t>]*$/.test(line) ? line : ''
      if (line && !prefix) result += '\n'
      result += '$$\n' + body + '\n' + prefix + '$$'
      if (after < source.length && !/^[ \t]*\r?\n/.test(source.slice(after))) result += '\n'
    }
    scan.lastIndex = start = after
  }
  return result + source.slice(start)
}
