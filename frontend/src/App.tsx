import { lazy, Suspense, useEffect, useState } from 'react'
import { Activity, BarChart3, Cable, ChevronDown, GitBranch, MonitorPlay, Network, Settings2, TerminalSquare } from 'lucide-react'
import { loadData, remoteRepo } from './api'
import { Dialog, History, Picker, SettingsPanel } from './Dialogs'
import type { Connection } from './Dialogs'
import { parseVersion, type CaseInfo, type RunRow, type Version } from './types'
import Repair from './Repair'
import { useRun } from './useRun'

const GraphView = lazy(() => import('./GraphView'))
const EvalView = lazy(() => import('./EvalView'))
const ToolsView = lazy(() => import('./ToolsView'))

const nav = [
  ['repair', '修复工作台', TerminalSquare],
  ['graph', '调用图谱', Network],
  ['eval', '评测看板', BarChart3],
  ['tools', 'MCP 工具', Cable],
] as const
type Page = (typeof nav)[number][0]
type Modal = 'picker' | 'settings' | 'history'
const pageFromHash = ():Page => nav.find(([id]) => id === location.hash.slice(2).split('?')[0])?.[0] ?? 'repair'
const initialId = new URLSearchParams(location.hash.split('?')[1]).get('case')

function App() {
  const [page, setPage] = useState<Page>(pageFromHash)
  const [cases, setCases] = useState<CaseInfo[]>([])
  const [caseId, setCaseId] = useState('')
  const [connection, setConnection] = useState<Connection>({ live: false, remote: false })
  const [error, setError] = useState('')
  const [modal, setModal] = useState<Modal>()
  const [custom, setCustom] = useState<{path:string;issue:string}>()
  const [inspectId, setInspectId] = useState('')
  const [record, setRecord] = useState<RunRow>()
  const [version, setVersion] = useState<Version>(() =>
    parseVersion(new URLSearchParams(location.hash.split('?')[1]).get('version')))
  const run = useRun(caseId, version, connection.live)
  const current = cases.find(c => c.id === (record?.case_id ?? caseId))
  const graph = run.events.find(e => e.data.graph)?.data.graph
  const target = run.events.filter(e => e.data.target).at(-1)?.data.target ?? ''
  const locked = run.busy || run.phase === 'loading'

  useEffect(() => {
    loadData<CaseInfo[]>('cases').then(list => {
      setCases(list)
      setCaseId(list.find(c => c.id === initialId)?.id ?? list.find(c => c.id === '034')?.id ?? list[0].id)
    }).catch(() => setError('无法加载题库，请检查站点资源。'))
  }, [])

  useEffect(() => {
    function change() {
      setPage(pageFromHash())
      setModal(undefined)
      if (locked || pageFromHash() !== 'repair' || connection.live) return
      const params = new URLSearchParams(location.hash.split('?')[1])
      const next = cases.find(c => c.id === params.get('case'))
      if (next) {
        setCaseId(next.id)
        setInspectId('')
        setVersion(parseVersion(params.get('version')))
      }
    }
    window.addEventListener('hashchange',change)
    return () => window.removeEventListener('hashchange',change)
  }, [cases, locked, connection.live])

  function select(id: string, replayVersion?: string) {
    if (locked) { setError('请先在修复工作台完成当前任务。'); return }
    setRecord(undefined)
    setInspectId('')
    setCustom(undefined)
    setModal(undefined)
    setError('')
    if (replayVersion) {
      setConnection({live:false, remote:false})
      setVersion(parseVersion(replayVersion))
    }
    if (caseId === id) run.restore()
    else setCaseId(id)
    location.hash = '/repair?case=' + id + '&version=' + (replayVersion || version)
  }

  function settings(value:Connection) {
    setConnection(value)
    if (value.remote) run.setHitl(true)
    setModal(undefined)
    if (!value.live) {
      setRecord(undefined)
      setCustom(undefined)
      run.restore()
    }
  }
  function pickRecord(row:RunRow) {
    setRecord(row)
    setCustom(undefined)
    setModal(undefined)
    setInspectId('')
    run.history(row.id)
  }
  function openSettings() {
    if (locked) setError('当前任务完成后可更改连接。')
    else setModal('settings')
  }
  const name = record?.title || custom?.path || current?.title || ''
  return <>
    <header className="rp-topbar"><div className="rp-container rp-top-inner">
      <a href="#/repair" className="rp-brand" aria-label="RepoPilot 工作台">
        <img src="./mark.svg" width={34} height={34} alt=""/><b>RepoPilot</b><span>Agent</span>
      </a>
      <nav>{nav.map(([key, label, Icon]) => <a href={'#/' + key} key={key} aria-current={page === key ? 'page' : undefined}>
        <Icon size={17} strokeWidth={1.8}/>{label}</a>)}</nav>
      <div className="rp-top-tools">
        <button className="rp-mode" onClick={openSettings} disabled={locked}>
          {connection.live ? <Activity size={15}/> : <MonitorPlay size={15}/>}
          {connection.live ? connection.remote ? '远程模型' : '本机运行' : '离线回放'}<ChevronDown size={13}/>
        </button>
        <button onClick={openSettings} className="rp-icon" title="连接设置" aria-label="连接设置" disabled={locked}><Settings2 size={18}/></button>
        <a href={remoteRepo} className="rp-icon" aria-label="GitHub 仓库" target="_blank" rel="noreferrer" title="GitHub 仓库"><GitBranch size={18}/></a>
      </div>
    </div></header>
    <main className="rp-container rp-main">
      {error && <button role="alert" className="rp-alert" onClick={() => setError('')}>{error} ×</button>}
      <Suspense fallback={<p className="rp-loading">载入视图…</p>}>
        {page === 'repair' && <Repair run={run} current={current} connection={connection}
          changeVersion={v => {
            if (record?.case_id) setCaseId(record.case_id)
            if (v === version) run.restore()
            setVersion(v)
            setRecord(undefined)
            setInspectId('')
            location.hash = '/repair?case=' + (record?.case_id ?? caseId) + '&version=' + v
          }}
          historyRow={run.source === 'history' ? record : undefined}
          openPicker={() => setModal('picker')} openHistory={() => setModal('history')}
          openGraph={id => { setInspectId(id); location.hash = '/graph' }}
          custom={custom}/>}
        {page === 'graph' && (graph ? <GraphView graph={graph} target={inspectId || target} title={name}/>
          : <p className="rp-loading">{connection.live && !run.busy ?
            '在修复工作台运行任务或打开历史记录后，即可查看对应图谱。' : '等待仓库索引…'}</p>)}
        {page === 'eval' && <EvalView onSelect={select}/>}
        {page === 'tools' && <ToolsView live={connection.live} onSettings={openSettings}/>}
      </Suspense>
    </main>
    {modal && <Dialog title={{picker:'选择修复项目',settings:'连接与模型',history:'本机任务历史'}[modal]} close={() => setModal(undefined)}>
      {modal === 'picker' && <Picker cases={cases} active={custom ? '' : current?.id ?? caseId}
        live={connection.live} select={select} custom={(path,issue) => {
          setCustom({path,issue}); setRecord(undefined); setInspectId(''); setModal(undefined); run.restore()
        }}/>}
      {modal === 'settings' && <SettingsPanel value={connection} save={settings}/>}
      {modal === 'history' && <History pick={pickRecord}/>}
    </Dialog>}
  </>
}
export default App
