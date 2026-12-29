import {
  createContext,
  memo,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from 'react'
import Markdown from 'react-markdown'
import gfm from 'remark-gfm'
import math from 'remark-math'
import katex from 'rehype-katex'
import highlight from 'rehype-highlight'
import {
  Check,
  Copy,
  Pencil,
  ChevronRight,
  Terminal,
  FileDiff,
  Wrench,
  X,
  ImageOff,
  SendHorizontal,
  MessageCircleQuestion,
  LoaderCircle,
  ShieldCheck,
  CornerDownRight,
  GitFork,
  CircleAlert,
} from 'lucide-react'
import { api, type Prompt, type Row } from './api'
import { questionAndAnswer, submittedAnswers } from './answers'
import { normalizeLatex } from './latex'
import { fileTarget, messageUrl, sshPath } from './links'
import 'katex/dist/katex.min.css'
import 'highlight.js/styles/github.css'

export function CopyButton({ text, get }: { text?: string; get?: () => string }) {
  const [ok, set] = useState(false)
  return (
    <button
      className="icon"
      title={ok ? '已复制' : '复制'}
      onClick={async () => {
        await navigator.clipboard.writeText(get?.() ?? text ?? '')
        set(true)
        setTimeout(() => set(false), 1400)
      }}
    >
      {ok ? <Check /> : <Copy />}
    </button>
  )
}
function Code({ children }: { children?: ReactNode }) {
  const pre = useRef<HTMLPreElement>(null)
  const [lang, set] = useState('')
  useEffect(
    () => set(pre.current?.firstElementChild?.className.match(/language-([\w+-]+)/)?.[1] || '代码'),
    [children],
  )
  return (
    <div className="codebox">
      <div>
        <span>{lang}</span>
        <CopyButton get={() => pre.current?.textContent || ''} />
      </div>
      <pre ref={pre}>{children}</pre>
    </div>
  )
}
export const LinkContext = createContext({
  host: '',
  cwd: '',
  home: '',
  notify: (_message: string) => {},
})

function MessageLink({ href = '', children }: { href?: string; children?: ReactNode }) {
  const { host, cwd, home, notify } = useContext(LinkContext)
  if (/^https?:\/\//i.test(href))
    return (
      <a href={href} target="_blank" rel="noreferrer">
        {children}
      </a>
    )
  const target = fileTarget(href)
  if (!target) return <code>{children}</code>
  type Bridge = {
    pywebview?: { api?: { reveal_path?: (path: string, host: string, cwd: string) => Promise<string> } }
  }
  const remote = host.startsWith('ssh:')
  const path = remote ? sshPath(target, cwd, home) : target
  const open = async () => {
    const reveal = (window as Window & Bridge).pywebview?.api?.reveal_path
    try {
      if (remote || !reveal) {
        await navigator.clipboard.writeText(path)
        notify(remote ? '已复制 SSH 远程路径' : '已复制文件路径')
        return
      }
      const error = await reveal(path, host, cwd)
      if (error) notify(error)
    } catch {
      notify('无法打开路径 · ' + path)
    }
  }
  if (remote)
    return (
      <>
        {children !== path && children !== target && children !== href && <>{children} </>}
        <button className="file-link" title="复制 SSH 远程路径" onClick={open}>
          <code>{path}</code>
        </button>
      </>
    )
  return (
    <button className="file-link" title={'在文件管理器中打开 · ' + path} onClick={open}>
      {children}
    </button>
  )
}

const Rich = memo(function Rich({ text }: { text: string }) {
  return (
    <div className="markdown">
      <Markdown
        urlTransform={messageUrl}
        remarkPlugins={[gfm, math]}
        rehypePlugins={[
          [katex, { strict: false, trust: false }],
          [highlight, { detect: false }],
        ]}
        components={{
          pre: Code,
          a: MessageLink,
          img: ({ alt, src }) =>
            typeof src === 'string' && src.startsWith('https://') ? (
              <a href={src} target="_blank" rel="noreferrer">
                {alt || '外部图片'} ↗
              </a>
            ) : (
              <span>{alt}</span>
            ),
          table: ({ children }) => (
            <div className="tablewrap">
              <table>{children}</table>
            </div>
          ),
        }}
      >
        {normalizeLatex(text)}
      </Markdown>
    </div>
  )
})

type Resource = { host: string; sid: string }
function Picture({ item, scope }: { item: string; scope: Resource }) {
  const [thumb, setThumb] = useState(''),
    [full, setFull] = useState(''),
    [saved, setSaved] = useState(false),
    [open, setOpen] = useState(false),
    [err, setErr] = useState('')
  const place = useRef<HTMLButtonElement>(null)
  const load = async (thumbnail: boolean) => {
    setErr('')
    try {
      const data = await api('detail', { ...scope, key: item, thumbnail })
      const src = 'data:' + data.mime + ';base64,' + data.data
      setSaved(!!data.saved)
      if (thumbnail) setThumb(src)
      else setFull(src)
    } catch (e: any) {
      setErr(e.message)
    }
  }
  useEffect(() => {
    const obs = new IntersectionObserver(
      (entries) => {
        if (entries.some((e) => e.isIntersecting)) {
          obs.disconnect()
          void load(true)
        }
      },
      { rootMargin: '240px' },
    )
    obs.observe(place.current!)
    return () => obs.disconnect()
  }, [item])
  useEffect(() => {
    if (open) {
      const key = (e: KeyboardEvent) => {
        if (e.key === 'Escape') setOpen(false)
      }
      window.addEventListener('keydown', key)
      return () => window.removeEventListener('keydown', key)
    }
  }, [open])
  return (
    <>
      <button
        className="photo"
        ref={place}
        title={err || (saved ? '查看会话副本' : '查看原图')}
        onClick={() => {
          setOpen(true)
          if (!full) void load(false)
        }}
      >
        {thumb ? (
          <img src={thumb} alt="会话图片" />
        ) : err ? (
          <ImageOff />
        ) : (
          <LoaderCircle className="spin" />
        )}
      </button>
      {open && (
        <div className="lightbox" role="dialog" onClick={() => setOpen(false)}>
          <button className="icon">
            <X />
          </button>
          {full || thumb ? (
            <img src={full || thumb} alt={saved ? '会话副本' : '原图'} />
          ) : !err ? (
            <LoaderCircle className="spin" />
          ) : null}
          {(saved || err) && <div className="image-caption">{err || '会话副本'}</div>}
        </div>
      )}
    </>
  )
}

function Tool({ r, scope }: { r: Row; scope: Resource }) {
  const [show, setShow] = useState(false),
    [body, setBody] = useState<string>()
  const Icon = r.tool === 'diff' ? FileDiff : r.tool === 'mcp' ? Wrench : Terminal
  return (
    <div className="tool">
      <button
        onClick={() => {
          if (!show && body == null)
            api('detail', { ...scope, key: r.detail })
              .then((d) => setBody(d.text || '无文本输出'))
              .catch((e) => setBody(e.message))
          setShow(!show)
        }}
      >
        <Icon size={15} />
        <span>{r.text}</span>
        {r.status === 'failed' ? (
          <CircleAlert size={14} color="#dc4949" />
        ) : (
          <ChevronRight size={14} className={show ? 'down' : ''} />
        )}
      </button>
      {show && (
        <div className="toolout">
          <CopyButton text={body} />
          <pre>
            {r.tool === 'diff'
              ? body?.split('\n').map((line, i) => (
                  <div
                    key={i}
                    className={line.startsWith('+') ? 'plus' : line.startsWith('-') ? 'minus' : ''}
                  >
                    {line || ' '}
                  </div>
                ))
              : (body ?? '读取中…')}
          </pre>
        </div>
      )}
      {r.images.length > 0 && (
        <div className="photos">
          {r.images.map((k) => (
            <Picture key={k} item={k} scope={scope} />
          ))}
        </div>
      )}
    </div>
  )
}

function Process({ rows, scope }: { rows: Row[]; scope: Resource }) {
  const [open, set] = useState(false)
  const files = rows.filter((r) => r.tool === 'diff').length
  const photos = rows.flatMap((r) => r.images)
  return (
    <div className="process">
      <button className="textbtn" onClick={() => set(!open)}>
        <ChevronRight className={open ? 'down' : ''} size={15} />
        {rows.length === 1 ? rows[0].text.slice(0, 80) : '执行了 ' + rows.length + ' 个步骤'}
        {files > 0 && rows.length > 1 ? ' · ' + files + ' 次文件变更' : ''}
      </button>
      {open ? (
        <div className="steps">
          {rows.map((r) =>
            r.role === 'tool' ? (
              <Tool key={r.key} r={r} scope={scope} />
            ) : (
              <div key={r.key} className="note">
                {r.text}
              </div>
            ),
          )}
        </div>
      ) : (
        photos.length > 0 && (
          <div className="photos">
            {photos.map((k) => (
              <Picture key={k} item={k} scope={scope} />
            ))}
          </div>
        )
      )}
    </div>
  )
}

export function Approval({
  prompt,
  onAnswer,
}: {
  prompt: Prompt
  onAnswer: (choice: string, values: Record<string, string>) => Promise<void>
}) {
  const [values, set] = useState<Record<string, string>>({}),
    [busy, setBusy] = useState(false)
  const ask = prompt.method === 'item/tool/requestUserInput'
  const plugin = prompt.method === 'mcpServer/elicitation/request'
  const respond = async (choice: string) => {
    setBusy(true)
    try {
      await onAnswer(choice, submittedAnswers(prompt, choice, values))
    } finally {
      setBusy(false)
    }
  }
  return (
    <div className="approval">
      <strong>
        {ask ? <MessageCircleQuestion /> : <ShieldCheck />}
        {ask
          ? 'Codex 需要你的回答'
          : plugin
            ? '插件请求确认'
            : prompt.method.includes('fileChange')
              ? '允许修改文件？'
              : prompt.method.includes('permissions')
                ? '允许本轮申请的权限？'
                : '允许运行此命令？'}
      </strong>
      {ask ? (
        prompt.questions.map((q) => (
          <div className="question" key={q.id}>
            <div>
              {q.header && <b>{q.header} · </b>}
              {q.question}
            </div>
            {q.options?.map((o) => (
              <button
                key={o.label}
                className={values[q.id] === o.label ? 'option chosen' : 'option'}
                onClick={() => set({ ...values, [q.id]: o.label })}
              >
                <span>{o.label}</span>
                <small>{o.description}</small>
              </button>
            ))}
            <input
              type={q.isSecret ? 'password' : 'text'}
              placeholder="输入你的回答"
              value={values[q.id] || ''}
              onChange={(e) => set({ ...values, [q.id]: e.target.value })}
            />
          </div>
        ))
      ) : (
        <pre>
          {Object.entries(prompt.info)
            .map(([k, v]) => k + '  ' + (typeof v === 'string' ? v : JSON.stringify(v, null, 2)))
            .join('\n') || '请先核对上方工具详情'}
        </pre>
      )}
      {prompt.declineOnly && (
        <p>此请求需要专用表单或身份验证，请在支持该插件的客户端完成。此处只能拒绝。</p>
      )}
      <div className="actions">
        <button
          className="secondary"
          disabled={busy}
          onClick={() => respond(ask ? 'cancel' : 'decline')}
        >
          {ask ? '跳过' : '拒绝'}
        </button>
        <button
          className="primary"
          disabled={
            busy || prompt.declineOnly || (ask && prompt.questions.some((q) => !values[q.id]?.trim()))
          }
          onClick={() => respond('accept')}
        >
          {ask ? (
            <>
              <SendHorizontal size={15} />
              提交回答
            </>
          ) : plugin ? (
            '确认'
          ) : (
            '允许本次'
          )}
        </button>
      </div>
    </div>
  )
}

function Historical({ r, reply }: { r: Row; reply: (text: string) => void }) {
  const [show, set] = useState(false)
  return (
    <div className="past">
      <button onClick={() => set(!show)}>
        <MessageCircleQuestion size={16} />
        <span>{r.questions![0].title}</span>
        <small>历史提问</small>
        <ChevronRight size={16} className={show ? 'down' : ''} />
      </button>
      {show &&
        r.questions?.map((q, i) => (
          <div className="pastbody" key={i}>
            {q.title}
            <div>
              {q.options?.map((o) => (
                <button className="chip" key={o} onClick={() => reply(questionAndAnswer(q.title, o))}>
                  {o}
                </button>
              ))}
              <button className="chip" onClick={() => reply(questionAndAnswer(q.title, ''))}>
                <CornerDownRight size={14} />
                引用回答
              </button>
            </div>
          </div>
        ))}
    </div>
  )
}

type TimelineProps = {
  rows: Row[]
  scope: Resource
  showTools: boolean
  reply: (s: string) => void
  fork: () => void
}
export const Timeline = memo(function Timeline({ rows, scope, showTools, reply, fork }: TimelineProps) {
  const blocks = useMemo(() => {
    const result: Row[][] = []
    for (const r of rows) {
      if (r.role === 'state' && !['turn_aborted', 'task_failed'].includes(r.text)) continue
      const step = ['tool', 'notice'].includes(r.role)
      if (step && !showTools && !r.images.length) continue
      const last = result.at(-1)
      if (last && step && ['tool', 'notice'].includes(last[0].role)) last.push(r)
      else result.push([r])
    }
    return result
  }, [rows, showTools])
  return (
    <>
      {blocks.map((group) => {
        const r = group[0]
        if (['tool', 'notice'].includes(r.role))
          return <Process key={r.key} rows={group} scope={scope} />
        if (r.role === 'state')
          return (
            <div className="note" key={r.key}>
              {r.text === 'turn_aborted' ? '本轮已中断' : '本轮执行失败'}
            </div>
          )
        const user = r.role === 'user'
        return (
          <article
            className={'message ' + (user ? 'user' : r.role === 'image' ? 'picture' : 'assistant')}
            key={r.key}
          >
            {r.images.length > 0 && (
              <div className="photos">
                {r.images.map((key) => (
                  <Picture key={key} item={key} scope={scope} />
                ))}
              </div>
            )}
            {r.role === 'image' ? (
              !r.images.length && (
                <span className="note">
                  <ImageOff size={14} /> {r.text} · 原图不可用
                </span>
              )
            ) : (
              <>
                {user ? <div className="bubble">{r.text}</div> : r.text && <Rich text={r.text} />}
                {!!r.questions?.length && <Historical r={r} reply={reply} />}
                <div className="message-actions">
                  <CopyButton text={r.text} />
                  {user ? (
                    <button className="icon" title="编辑并作为新消息发送" onClick={() => reply(r.text)}>
                      <Pencil />
                    </button>
                  ) : (
                    <button className="icon" title="从当前会话创建分支" onClick={fork}>
                      <GitFork />
                    </button>
                  )}
                  {r.time && (
                    <time>
                      {new Date(r.time).toLocaleString('zh-CN', {
                        month: 'numeric',
                        day: 'numeric',
                        hour: '2-digit',
                        minute: '2-digit',
                        hour12: false,
                      })}
                    </time>
                  )}
                </div>
              </>
            )}
          </article>
        )
      })}
    </>
  )
})
export function Streaming({ value }: { value: string }) {
  return (
    <article className="message assistant">
      <Rich text={value} />
    </article>
  )
}
