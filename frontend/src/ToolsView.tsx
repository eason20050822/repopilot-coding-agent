import { useEffect, useRef, useState } from 'react'
import {
  Braces, Check, CheckCircle2, ChevronRight, CircleAlert, Copy, FileCode2, FileDiff,
  GitCompare, ListTree, LockKeyhole, Play, RefreshCw, ScanSearch, Settings2, ShieldBan,
  ShieldCheck, TestTube2, Wrench, type LucideIcon,
} from 'lucide-react'
import { API, loadData } from './api'
import './ToolsView.css'

type Props = { live: boolean; onSettings: () => void }
type Tool = {
  name: string
  description: string
  inputSchema: { properties: Record<string, unknown>; required?: string[] }
  outputSchema: unknown
  annotations?: { readOnlyHint?: boolean; destructiveHint?: boolean }
}
type Audit = {
  time: string; tool: string; message: string; status: 'ok' | 'blocked' | 'error'
  duration_ms: number; case_id: string
}
type Catalog = {
  case_id: string; tools: Tool[]; audit: Audit[]
  suggestions?: { revision?:number; read_code_slice?:object; search_symbol_refs?:object }
}
type Example = {
  request: { jsonrpc: string; id: number; method: string; params: { name: string; arguments: object } }
  result: unknown
}
type Archive = Catalog & { examples: Record<string, Example> }
type Pane = 'request' | 'response' | 'input' | 'output'

const labels: Record<string, [string, LucideIcon, string]> = {
  get_repo_map: ['仓库索引', ListTree, '获取 Python 文件、符号行号、模块依赖与调用关系。'],
  read_code_slice: ['代码片段', FileCode2, '从已索引的文件中读取连续代码。首行从 1 开始，最多读取 200 行。'],
  search_symbol_refs: ['符号引用', ScanSearch, '按符号 ID、限定名或短名查找静态引用，定位调用方。'],
  apply_unified_diff: ['应用补丁', FileDiff, '在临时副本中应用已审查的补丁，检查语法并重建索引。'],
  run_pytest_sandbox: ['沙箱测试', TestTube2, '将工作区复制到临时目录，执行 pytest。仅适用于可信 Python 代码。'],
  git_diff_summary: ['变更统计', GitCompare, '对比初始快照，按文件统计新增与删除的行数。'],
}
const readOnly = new Set(['get_repo_map', 'read_code_slice', 'search_symbol_refs', 'git_diff_summary'])
const panes: [Pane, string][] = [
  ['request', '请求'], ['response', '响应'], ['input', '输入 Schema'], ['output', '输出 Schema'],
]

function CopyJson({ value }: { value: unknown }) {
  const [copied, setCopied] = useState<'ok' | 'failed'>()
  const text = JSON.stringify(value, null, 2)
  useEffect(() => {
    if (!copied) return
    const timer = window.setTimeout(() => setCopied(undefined), 2000)
    return () => window.clearTimeout(timer)
  }, [copied])
  async function copy() {
    try { await navigator.clipboard.writeText(text); setCopied('ok') }
    catch { setCopied('failed') }
  }
  return <button type="button" className="tv-button tv-copy" onClick={copy} aria-label="复制 JSON">
    {copied === 'ok' ? <Check size={14} /> : <Copy size={14} />}
    {copied === 'ok' ? '已复制' : copied === 'failed' ? '请手动复制' : '复制'}
  </button>
}

function JsonBlock({ value }: { value: unknown }) {
  const text = JSON.stringify(value, null, 2)
  return <div className="tv-code">
    <pre tabIndex={0} aria-label="JSON 内容">{text.split('\n').map((line, i) => {
      const parts = /^(\s*)("[^"]+")(: )(.*)$/.exec(line)
      return <span key={i} className="tv-row">
        {parts ? <>{parts[1]}<b>{parts[2]}</b>{parts[3]}<i>{parts[4]}</i></> : line}{'\n'}
      </span>
    })}</pre>
  </div>
}

function Inspector({ tool, example, live, refresh, exampleId, suggestions }: {
  tool: Tool; example?: Example; live: boolean; refresh: () => void; exampleId: string
  suggestions: Catalog['suggestions']
}) {
  const allowed = live && readOnly.has(tool.name) && tool.annotations?.readOnlyHint === true
  const [pane, setPane] = useState<Pane>('request')
  const suggested = allowed && (tool.name === 'read_code_slice' || tool.name === 'search_symbol_refs')
    ? suggestions?.[tool.name] : example?.request.params.arguments
  const defaults = JSON.stringify(suggested ?? {}, null, 2)
  const [draft, setDraft] = useState(defaults)
  const [editing, setEditing] = useState(false)
  const [result, setResult] = useState<unknown>()
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const properties = Object.keys(tool.inputSchema.properties)
  const summary = labels[tool.name]?.[2] ?? tool.description
  const args = parseArguments(draft)
  const request = {
    jsonrpc: '2.0', id: example?.request.id ?? 1, method: 'tools/call',
    params: { name: tool.name, arguments: args },
  }
  const value = {
    request, response: allowed ? result : example?.result, input: tool.inputSchema, output: tool.outputSchema,
  }[pane]
  const showingExample = !allowed && (pane === 'response' || pane === 'request')

  async function run() {
    if (!allowed || !args || busy) return
    setBusy(true)
    setError('')
    try {
      const response = await fetch(API + '/mcp/', {
        method: 'POST', headers: { 'Content-Type': 'application/json', Accept: 'application/json, text/event-stream' },
        body: JSON.stringify(request), signal: AbortSignal.timeout(10000),
      })
      if (!response.ok) throw new Error('HTTP ' + response.status)
      const rpc = await response.json()
      setResult(rpc.result?.structuredContent ?? rpc.result ?? rpc.error)
      setPane('response')
      setEditing(false)
    } catch (e) {
      setError('请求未完成，请检查本机服务。' + (e instanceof Error ? e.message : ''))
    } finally {
      setBusy(false)
      refresh()
    }
  }

  return <section className="tv-panel tv-inspector" aria-label="工具详情">
    <div className="tv-detail">
      <div className="tv-name">
        <h2>{tool.name}</h2>
        <span className={tool.annotations?.readOnlyHint ? 'tv-green' : 'tv-amber'}>
          {tool.annotations?.readOnlyHint ? '只读' : tool.annotations?.destructiveHint ? '写入副本' : '运行代码'}
        </span>
      </div>
      <p title={tool.description}>{summary}</p>
      <div className="tv-fields">
        <Braces size={15} />
        {properties.length ? properties.map(name =>
          <button key={name} type="button" onClick={() => setPane('input')}>
            {name}{tool.inputSchema.required?.includes(name) && <em title="必填">*</em>}
          </button>) : '无需参数'}
      </div>
    </div>
    <div className="tv-tabs" role="group" aria-label="协议视图">
      {panes.map(([id, label]) =>
        <button key={id} type="button" aria-pressed={pane === id} onClick={() => setPane(id)}>{label}</button>)}
    </div>
    <div className="tv-caption">
      {pane === 'request' ? 'JSON-RPC 2.0' : pane === 'response' ? '工具返回值' : 'JSON Schema'}
      {showingExample && <span>示例 #{exampleId}</span>}
      {pane === 'response' && result !== undefined && <span className="tv-green">本机响应</span>}
      {allowed && pane === 'request' && properties.length > 0 &&
        <button className="tv-edit" type="button" disabled={busy} onClick={() => setEditing(v => !v)}>
          {editing ? '预览请求' : '编辑参数'}
        </button>}
      {!(editing && pane === 'request') && value !== undefined && <CopyJson key={pane} value={value} />}
    </div>
    {editing && pane === 'request' ? <div className="tv-editor">
      <label htmlFor="tv-args">params.arguments</label>
      <textarea id="tv-args" spellCheck={false} value={draft} disabled={busy}
        onChange={e => { setDraft(e.target.value); setResult(undefined); setError('') }} />
    </div> : value === undefined ? <p className="tv-empty">暂无响应记录</p>
      : <JsonBlock key={pane} value={value} />}
    {error && <div role="alert" className="tv-error">{error}</div>}
    <div className="tv-foot">
      {allowed ? <>
        <span>{args ? 'POST /mcp/' : '参数必须是 JSON 对象'}</span>
        <button type="button" className="tv-button tv-run" disabled={!args || busy} onClick={run}>
          <Play size={14} />{busy ? '请求中…' : '只读调用'}
        </button>
      </> : <><LockKeyhole size={14} />
        {live ? '检查台仅开放只读调用，此工具仅展示样例。' : '离线回放来自真实工具调用，不会执行代码。'}
      </>}
    </div>
  </section>
}

function parseArguments(text: string): Record<string, unknown> | null {
  try {
    const value = JSON.parse(text)
    return value && typeof value === 'object' && !Array.isArray(value) ? value : null
  } catch { return null }
}

function AuditLog({ audit, select }: { audit: Audit[]; select: (name: string) => void }) {
  const [blockedOnly, setBlockedOnly] = useState(false)
  const blocked = audit.filter(entry => entry.status === 'blocked')
  const rows = (blockedOnly ? blocked : audit).slice().reverse()
  return <section className="tv-panel tv-log" aria-label="沙箱审计">
    <h2 className="tv-heading"><ShieldCheck size={17} />沙箱审计</h2>
    <div className="tv-tabs" role="group" aria-label="审计筛选">
      <button type="button" aria-pressed={!blockedOnly} onClick={() => setBlockedOnly(false)}>
        全部 {audit.length}
      </button>
      <button type="button" aria-pressed={blockedOnly} onClick={() => setBlockedOnly(true)}>
        拦截 {blocked.length}
      </button>
    </div>
    <ol>
      {rows.length === 0 && <li className="tv-empty">{blockedOnly ? '暂无拦截记录' : '暂无调用记录'}</li>}
      {rows.map((entry, i) => {
        const [Icon, text] = entry.status === 'ok' ? [CheckCircle2, '通过'] as const
          : entry.status === 'blocked' ? [ShieldBan, '拦截'] as const : [CircleAlert, '异常'] as const
        return <li key={entry.time + i} className={'tv-' + entry.status}>
          <div><Icon size={14} />{text}
            <time dateTime={entry.time} title={entry.time}>{entry.time.slice(11, 19)} UTC</time>
            <span>{entry.duration_ms} ms</span>
          </div>
          {labels[entry.tool] ? <button type="button" onClick={() => select(entry.tool)}>
            {entry.tool}<ChevronRight size={13} />
          </button> : <code>{entry.tool}</code>}
          {entry.status !== 'ok' && <p>{entry.message}</p>}
        </li>
      })}
    </ol>
  </section>
}

function Registry({ live, onSettings }: Props) {
  const [archive, setArchive] = useState<Archive>()
  const [catalog, setCatalog] = useState<Catalog>()
  const [error, setError] = useState('')
  const [selected, setSelected] = useState('get_repo_map')
  const [loading, setLoading] = useState(true)
  const [revision, setRevision] = useState(0)
  const detail = useRef<HTMLDivElement>(null)
  function refresh() { setRevision(v => v + 1) }

  useEffect(() => {
    let cancelled = false
    setLoading(true)
    async function read() {
      try {
        const data = await loadData<Archive>('tools')
        const local = live ? await fetch(API + '/api/tools', { signal: AbortSignal.timeout(10000) }) : null
        if (local && !local.ok) throw new Error('Unable to read local tool registry')
        const current: Catalog = local ? await local.json() : data
        if (cancelled) return
        setArchive(data)
        setCatalog(current)
        setError('')
      } catch {
        if (!cancelled) setError(live ? '本机工具列表未能更新，请检查 API 连接。' : '未能读取回放数据，请重试。')
      } finally {
        if (!cancelled) setLoading(false)
      }
    }
    void read()
    return () => { cancelled = true }
  }, [live, revision])

  const tools = catalog?.tools ?? []
  const current = tools.find(t => t.name === selected) ?? tools[0]
  function reveal(name: string) {
    setSelected(name)
    detail.current?.scrollIntoView({ block: 'nearest' })
  }

  return <div className="tv-root">
    <header className="tv-top">
      <h1>MCP 工具检查台</h1>
      <span className="tv-mode">{live ? '本机服务' : '离线回放'}{catalog && ' · #' + catalog.case_id}</span>
      <div>
        {(live || error) && <button className="tv-button" type="button" onClick={refresh} disabled={loading}>
          <RefreshCw size={14} />刷新
        </button>}
        <button className="tv-button" type="button" onClick={onSettings}><Settings2 size={15} />API 设置</button>
      </div>
    </header>
    {error && <p className="tv-error" role="alert">{error}</p>}
    {loading && !catalog && <p className="tv-empty" role="status">正在读取工具定义…</p>}
    {archive && catalog && current && <div className="tv-grid">
      <section className="tv-panel tv-picker" aria-label="工具列表">
        <h2 className="tv-heading"><Wrench size={16} />已注册工具 <span>{tools.length}</span></h2>
        <div className="tv-list">
          {tools.map(tool => {
            const [label, Icon] = labels[tool.name] ?? [tool.name, Braces]
            return <button type="button" key={tool.name} aria-pressed={current.name === tool.name}
              onClick={() => setSelected(tool.name)}>
              <Icon size={17} />
              <span>{label}<code>{tool.name}</code></span>
            </button>
          })}
        </div>
        <select aria-label="选择 MCP 工具" value={current.name} onChange={e => setSelected(e.target.value)}>
          {tools.map(t => <option key={t.name} value={t.name}>{labels[t.name]?.[0]} · {t.name}</option>)}
        </select>
      </section>
      <div ref={detail} className="tv-middle">
        <Inspector key={catalog.case_id + ':' + current.name + ':' + (catalog.suggestions?.revision ?? '')}
          tool={current} live={live} refresh={refresh} suggestions={catalog.suggestions}
          example={archive.examples[current.name]} exampleId={archive.case_id} />
      </div>
      <AuditLog audit={catalog.audit} select={reveal} />
    </div>}
  </div>
}

export default function ToolsView(props: Props) {
  return <Registry {...props} key={props.live ? 'live' : 'demo'} />
}
