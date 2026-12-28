import { defaultUrlTransform } from 'react-markdown'

const drive = /^\/?[a-z]:(?:[\\/]|%5c)/i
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
