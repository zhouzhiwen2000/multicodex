import { defaultUrlTransform } from 'react-markdown'

const drive = /^\/?[a-z]:(?:[\\/]|%5c)/i

export function sshPath(path: string, cwd: string, home: string) {
  if (!path || drive.test(path)) return path
  if (path === '~' || path.startsWith('~/')) {
    if (!home.startsWith('/')) return path
    path = home + path.slice(1)
  } else if (!path.startsWith('/')) {
    if (!cwd.startsWith('/')) return path
    path = cwd + '/' + path
  }
  const parts: string[] = []
  for (const part of path.split('/')) {
    if (part === '..') parts.pop()
    else if (part && part !== '.') parts.push(part)
  }
  return '/' + parts.join('/')
}
const sandbox = /^sandbox:(?=\/(?![\\/]))/i

export function messageUrl(url: string, key: string) {
  if (key === 'href' && (drive.test(url) || /^file:\/\/\//i.test(url) || sandbox.test(url))) return url
  return defaultUrlTransform(url)
}

export function fileTarget(href: string) {
  if (!href || href.startsWith('#')) return ''
  try {
    const path = decodeURIComponent(
      href
        .split(/[?#]/, 1)[0]
        .replace(sandbox, '')
        .replace(/^file:\/\/\//i, '/'),
    ).replace(/:\d+(?::\d+)?$/, '')
    if (/^[\\/]{2}|[\u0000-\u001f]/.test(path)) return ''
    if (!drive.test(path) && /^[a-z][\w+.-]*:/i.test(path)) return ''
    return path
  } catch {
    return ''
  }
}
