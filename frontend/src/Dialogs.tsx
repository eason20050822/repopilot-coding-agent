import { useEffect, useLayoutEffect, useRef, useState } from 'react'
import type { ReactNode } from 'react'
import { Check, ChevronRight, CircleDot, ExternalLink, HardDrive, MonitorPlay, Search, X } from 'lucide-react'
import { API, health, localOrigin, portable, remoteRepo } from './api'
import type { CaseInfo, Health, RunRow } from './types'
import { CATEGORIES } from './types'
import { chineseIssues } from './IssueText'

export function Dialog({ title, children, close }: { title: string; children: ReactNode; close: () => void }) {
  const ref = useRef<HTMLDialogElement>(null)
  useLayoutEffect(() => {
    const el = ref.current!
    const opener = document.activeElement
    el.showModal()
    // Close while the dialog is still mounted so focus can return to its opener.
    return () => {
      el.close()
      if (opener instanceof HTMLElement && opener.isConnected) opener.focus({preventScroll:true})
    }
  }, [])
  return <dialog ref={ref} aria-label={title} className="rp-dialog" onCancel={close}
    onClick={e => { if (e.target === ref.current) close() }}>
    <div>
      <header><h2>{title}</h2><button className="rp-icon" aria-label="关闭" onClick={close}><X size={18}/></button></header>
      {children}
    </div>
  </dialog>
}

export function Picker({ cases, active, select, live, custom }: {
  cases: CaseInfo[]; active: string; select: (id:string) => void; live: boolean
  custom: (path:string, issue:string) => void
}) {
  const [query, setQuery] = useState('')
  const [local, setLocal] = useState(false)
  const [path, setPath] = useState('')
  const [issue, setIssue] = useState('')
  const filtered = cases.filter(c =>
    [c.title, c.issue, chineseIssues[c.id], c.id, CATEGORIES[c.category]].join(' ').toLowerCase().includes(query.trim().toLowerCase()))
  return <div className="rp-dialog-content">
    {live && <div className="rp-seg">
      <button aria-pressed={!local} onClick={() => setLocal(false)}>内置项目</button>
      <button aria-pressed={local} onClick={() => setLocal(true)}>本地路径</button>
    </div>}
    {local ? <form className="rp-custom" onSubmit={e => { e.preventDefault(); custom(path.trim(),issue.trim()) }}>
      <p>仅选择你信任的项目。将完整目录写入后端 .env 的 REPOPILOT_TRUSTED_REPOS 并重启服务。测试在临时副本运行，无法隔离恶意代码。</p>
      <label>绝对路径<input required maxLength={512} value={path} onChange={e => setPath(e.target.value)} placeholder="D:\\code\\my-project" /></label>
      <label>预期行为与故障现象<textarea required maxLength={2000} value={issue} onChange={e => setIssue(e.target.value)} rows={4} placeholder="例如 calculate_fee 在临界订单金额上未应用免邮条件" /></label>
      <button className="rp-primary" disabled={!path.trim() || !issue.trim()}>选择此项目</button>
    </form> : <>
      <label className="rp-search"><Search size={16} /><input placeholder="搜索编号、问题或函数名" aria-label="搜索用例" value={query} onChange={e => setQuery(e.target.value)} /></label>
      <div className="rp-case-list">
        {filtered.map(c => <button key={c.id} onClick={() => select(c.id)} aria-pressed={c.id === active}>
          <span>#{c.id}</span><strong>{c.title}</strong><small>{CATEGORIES[c.category]}</small>
          {c.id === active ? <Check size={15}/> : <ChevronRight size={14}/>}
        </button>)}
        {!filtered.length && <p>没有符合条件的用例</p>}
      </div>
    </>}
  </div>
}

export type Connection = { live: boolean; remote: boolean; info?: Health }
export function SettingsPanel({ value, save }: { value: Connection; save: (v:Connection) => void }) {
  const [info, setInfo] = useState(value.info)
  const [message, setMessage] = useState('')
  const [pending, setPending] = useState(false)
  async function connect() {
    setPending(true)
    setMessage('')
    try { setInfo(await health()); setMessage('连接成功') }
    catch { setInfo(undefined); setMessage('无法连接，请确认本机已运行 start_local.ps1。') }
    finally { setPending(false) }
  }
  return <div className="rp-dialog-content">
    <button className="rp-option" aria-pressed={!value.live} onClick={() => save({ live: false, remote: false })}>
      <MonitorPlay size={19}/><span><strong>离线回放</strong><small>使用已录制的 LangGraph 轨迹，无需密钥。</small></span>
      {!value.live && <Check size={17}/>}
    </button>
    <div className="rp-connect">
      <h3><HardDrive size={16}/>本机 FastAPI</h3>
      {!localOrigin ? <>
        <p>{portable ? '单文件演示读取内嵌的实测记录。' : '公开演示仅加载静态记录。'}运行仓库中的 start_local.ps1 后，在本机工作台选择连接。</p>
        {!portable && location.hostname === 'eason20050822.github.io' &&
          <p><a className="rp-outlink" href="./RepoPilot.html" download="RepoPilot.html">保存离线演示</a></p>}
        <a className="rp-outlink" href={remoteRepo + '#quickstart'} target="_blank" rel="noreferrer">本地启动步骤 <ExternalLink size={13}/></a>
      </> : <>
        <p>服务地址 <code>{API}</code></p>
        <button className="rp-secondary" disabled={pending} onClick={connect}>{pending ? '连接中…' : '检测服务'}</button>
        <p role="status">{message}</p>
        {info && <>
          <button className="rp-option" aria-pressed={value.live && !value.remote} onClick={() => save({ live:true, remote:false, info })}>
            <CircleDot size={16}/><span><strong>本地规则引擎</strong><small>使用 AST 与本地 pytest。已授权 {info.trusted_count} 个本地路径。</small></span>
          </button>
          <button className="rp-option" disabled={!info.remote_configured} aria-pressed={value.live && value.remote}
            onClick={() => save({ live:true, remote:true, info })}>
            <CircleDot size={16}/><span><strong>远程模型 · {info.model}</strong><small>{info.remote_configured ?
              '会将问题、代码片段与失败反馈发往已配置端点。' : '请先在服务端 .env 配置模型和 API Key。'}</small></span>
          </button>
        </>}
      </>}
    </div>
  </div>
}

export function History({ pick }: { pick: (row: RunRow) => void }) {
  const [rows, setRows] = useState<RunRow[]>([])
  const [message, setMessage] = useState('正在读取本机记录…')
  useEffect(() => {
    fetch(API + '/api/runs').then(r => r.json()).then(rows => {
      setRows(rows)
      setMessage('暂无本机运行记录')
    }).catch(() => setMessage('无法连接本机服务'))
  }, [])
  return <div className="rp-dialog-content">
    <div className="rp-case-list rp-history">
      {rows.map(row => <button key={row.id} onClick={() => pick(row)}>
        <span>{row.status}</span><strong>{row.title}</strong>
        <small>{new Date(row.created_at).toLocaleString('zh-CN',{hour12:false})}</small>
        <ChevronRight size={14}/>
      </button>)}
      {!rows.length && <p>{message}</p>}
    </div>
  </div>
}
