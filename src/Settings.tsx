import { useState } from 'react'
import {
  ArrowLeft,
  Sun,
  Moon,
  Monitor,
  Server,
  Trash2,
  Check,
  LoaderCircle,
  Power,
  Plus,
  Terminal,
  Settings2,
  Network,
} from 'lucide-react'
import { api, desktop, type Host, type Prefs } from './api'

export function Settings({
  hosts,
  prefs,
  change,
  back,
  update,
  notify,
}: {
  hosts: Host[]
  prefs: Prefs
  change: (p: Prefs) => void
  back: () => void
  update: () => void
  notify: (s: string) => void
}) {
  const [name, setName] = useState(''),
    [target, setTarget] = useState(''),
    [port, setPort] = useState(''),
    [busy, wait] = useState(''),
    [result, setResult] = useState(''),
    [off, setOff] = useState(false)
  async function submit(op: string) {
    wait(op)
    setResult('')
    try {
      const x = await api(op, { name, target, port })
      if (op === 'sshProbe') setResult('连接成功 · ' + x.count + ' 条会话')
      else {
        update()
        setName('')
        setTarget('')
        setPort('')
        setResult('已添加 ' + x.name)
      }
    } catch (e: any) {
      setResult(e.message)
    } finally {
      wait('')
    }
  }
  async function remove(h: Host) {
    if (!confirm('移除 ' + h.name + ' 的连接？远端文件和会话将保留。')) return
    try {
      await api('sshRemove', { host: h.id })
      update()
    } catch (e: any) {
      notify(e.message)
    }
  }
  if (off) return <div className="center full">本机服务已退出。可关闭这个窗口。</div>
  return (
    <div className="settings">
      <header>
        <button className="icon" title="返回会话" onClick={back}>
          <ArrowLeft />
        </button>
        设置
      </header>
      <div className="settings-scroll">
        <div>
          <h2>
            <Settings2 />
            界面与对话
          </h2>
          <section>
            <div className="setting">
              <span>外观</span>
              <div className="tabs">
                {[Sun, Moon, Monitor].map((Icon, i) => (
                  <button
                    key={i}
                    className={prefs.theme === ['light', 'dark', 'auto'][i] ? 'selected' : ''}
                    onClick={() => change({ ...prefs, theme: ['light', 'dark', 'auto'][i] })}
                  >
                    <Icon size={15} />
                    {['浅色', '深色', '系统'][i]}
                  </button>
                ))}
              </div>
            </div>
            <div className="setting">
              <span>对话字号</span>
              <select value={prefs.size} onChange={(e) => change({ ...prefs, size: +e.target.value })}>
                {[14, 15, 16, 17, 18, 20].map((n) => (
                  <option key={n} value={n}>
                    {n} px
                  </option>
                ))}
              </select>
            </div>
            <div className="setting">
              <span>发送快捷键</span>
              <select
                value={String(prefs.enter)}
                onChange={(e) => change({ ...prefs, enter: e.target.value === 'true' })}
              >
                <option value="true">Enter</option>
                <option value="false">Ctrl + Enter</option>
              </select>
            </div>
            <div className="setting">
              <span>显示工具步骤</span>
              <button
                role="switch"
                aria-checked={prefs.showTools}
                className={'switch ' + (prefs.showTools ? 'on' : '')}
                onClick={() => change({ ...prefs, showTools: !prefs.showTools })}
              >
                <i />
              </button>
            </div>
          </section>
          <h2>
            <Network />
            会话来源
          </h2>
          <section>
            {hosts.map((h) => (
              <div className="setting" key={h.id}>
                {h.kind === 'wsl' ? <Terminal /> : h.kind === 'ssh' ? <Server /> : <Monitor />}
                <span>
                  {h.name}
                  <small>
                    {h.kind === 'windows' || h.kind === 'local'
                      ? '本机 Codex'
                      : h.target + (h.port ? ':' + h.port : '')}
                  </small>
                </span>
                {h.kind === 'ssh' ? (
                  <button className="icon danger" title="移除连接" onClick={() => remove(h)}>
                    <Trash2 />
                  </button>
                ) : (
                  <span className="local">本地</span>
                )}
              </div>
            ))}
          </section>
          <h2>
            <Server />
            添加 SSH 主机
          </h2>
          <section className="ssh">
            <p>使用本机 OpenSSH 密钥和已信任的主机。远端需有 Python 3.9+ 和已登录的 Codex CLI。</p>
            <label>
              显示名称
              <input value={name} onChange={(e) => setName(e.target.value)} placeholder="例如 开发机" />
            </label>
            <div className="pair">
              <label>
                主机别名或 user@host
                <input
                  value={target}
                  onChange={(e) => setTarget(e.target.value)}
                  placeholder="例如 dev 或 ubuntu@192.168.1.50"
                />
              </label>
              <label>
                端口
                <input
                  type="number"
                  min="1"
                  max="65535"
                  placeholder="默认"
                  value={port}
                  onChange={(e) => setPort(e.target.value)}
                />
              </label>
            </div>
            {result && <p role="status">{result}</p>}
            <div className="actions">
              <button
                className="secondary"
                disabled={!target || !!busy}
                onClick={() => submit('sshProbe')}
              >
                {busy === 'sshProbe' ? <LoaderCircle className="spin" /> : <Check />}测试连接
              </button>
              <button className="primary" disabled={!target || !!busy} onClick={() => submit('sshAdd')}>
                {busy === 'sshAdd' ? <LoaderCircle className="spin" /> : <Plus />}添加主机
              </button>
            </div>
          </section>
          <div className="setting">
            <span>
              MultiCodex <small>{desktop ? '桌面版' : '本机服务 · ' + location.host}</small>
            </span>
            <button
              className="secondary"
              onClick={async () => {
                if (confirm(desktop ? '退出 MultiCodex？' : '退出本机服务？'))
                  try {
                    await api('shutdown')
                    setOff(true)
                  } catch (e: any) {
                    notify(e.message)
                  }
              }}
            >
              <Power />
              {desktop ? '退出应用' : '退出服务'}
            </button>
          </div>
        </div>
      </div>
    </div>
  )
}
