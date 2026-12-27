import { useEffect, useLayoutEffect, useRef, useState } from 'react'
import { AlertCircle, Check, CheckCheck, ChevronDown, CircleCheck, CircleX, Copy, Download,
  FileDiff, History, Pause, Play, RotateCcw, ShieldCheck, SkipForward, Square, Workflow, X } from 'lucide-react'
import { download } from './api'
import { CATEGORIES, STEPS, VERSIONS, parseVersion } from './types'
import type { CaseInfo, Stage, TraceEvent, RunRow, Report, Version } from './types'
import type { Controller } from './useRun'
import type { Connection } from './Dialogs'
import { Dialog } from './Dialogs'
import DiffView from './DiffView'
import Explorer from './Explorer'
import Terminal from './Terminal'
import { IssueText } from './IssueText'
import './repair.css'

type Props = {
  run: Controller; current?: CaseInfo; connection: Connection
  openPicker: () => void; openHistory: () => void; openGraph: (id:string) => void
  custom?: { path: string; issue: string }
  changeVersion: (v: Version) => void; historyRow?: RunRow
}

function review(events:TraceEvent[], report:Report | undefined, index:number) {
  const round = events.filter(e => e.attempt === index)
  const verified = round.filter(e => e.data.rolled_back !== undefined).at(-1)?.data
  const entry = report?.attempts.find(a => a.number === index)
  const regressions = entry?.regressions ?? verified?.regressions ?? []
  const blocked = round.some(e => e.data.blocked) || verified?.syntax_ok === false
  const rollback = entry?.rolled_back ?? verified?.rolled_back
  const passed = entry?.passed ?? (verified?.syntax_ok === true && rollback === false)
  return { blocked, rollback, passed: passed && !blocked && !rollback, regressions }
}

function Flow({ events, active, select, report, stopped }: {
  events:TraceEvent[]; active?: Stage; select:(e:TraceEvent)=>void; report?:Report; stopped:boolean
}) {
  const failed = report?.status === 'failed' || report?.status === 'error'
  const halted = stopped || report?.status === 'cancelled' || report?.status === 'rejected'
  const last = events.filter(e => e.node !== 'FINAL_REPORT' && e.kind === 'enter').at(-1)
  return <div className="rp-flow" aria-label="LangGraph 修复流程">
    {STEPS.map(([node,label], index) => {
      const event = events.filter(e => e.node === node && e.kind === 'enter').at(-1)
      const focus = active === node
      const verification = event && node === 'APPLY_AND_VERIFY' && review(events, report, event.attempt)
      const blocked = verification && (verification.blocked || verification.rollback)
      const state = !event ? 'pending' : halted && (event === last || node === 'FINAL_REPORT') ? 'halted'
        : blocked || (failed && (node === 'FINAL_REPORT' || event === last && node !== 'SELF_HEAL_REFLECT')) ? 'failed'
        : focus && !report ? 'active' : 'complete'
      return <button key={node} data-state={state} disabled={!event} onClick={() => event && select(event)}
        title={node} aria-label={label + ' ' + node}>
        <span>{state === 'complete' ? <Check size={14} strokeWidth={2.5}/> :
          state === 'failed' || state === 'halted' ? <X size={13}/> : index+1}</span>
        <b>{label}</b>
      </button>
    })}
  </div>
}

export default function Repair({ run, current, connection, openPicker, openHistory, openGraph, custom, changeVersion, historyRow }: Props) {
  const { events, busy, phase, hitl, source } = run
  const report = events.at(-1)?.data.report
  const execution = events[0]?.data.execution
  const actual = report ?? execution
  const loaded = phase !== 'loading'
  const diffs = events.filter(e => !!e.data.diff)
  const [selected, setSelected] = useState<number>()
  const [node, setNode] = useState<TraceEvent>()
  const [copied, setCopied] = useState('')
  const [issueOpen, setIssueOpen] = useState(false)
  const [expanded, setExpanded] = useState(false)
  const [showRanking, setShowRanking] = useState(false)
  useEffect(() => { setNode(undefined); setSelected(undefined); setCopied('') }, [current, run.runId, run.version, busy])
  useEffect(() => { if (phase === 'waiting') setSelected(undefined) }, [phase])
  const diff = diffs.find(e => e.attempt === selected) ?? diffs.at(-1)
  const attempt = diff?.attempt ?? Math.max(1, events.at(-1)?.attempt ?? 1)
  const graph = events.find(e => e.data.graph)?.data.graph
  const target = diff?.data.target || events.filter(e => e.data.targets).at(-1)?.data.targets?.[0] || ''
  const inspect = review(events, report, attempt)
  const previous = events.find(e => e.node === 'SELF_HEAL_REFLECT' && e.kind === 'info' && e.attempt === attempt - 1)
  const localized = events.filter(e => e.attempt === attempt && e.data.full_tokens && (!diff || e.seq < diff.seq)).at(-1)
  const candidates = events.find(e => e.attempt === attempt && e.data.candidates)?.data.candidates
  useEffect(() => { setShowRanking(false) }, [current?.id, attempt, run.runId, run.version])
  const waiting = phase === 'waiting'
  const showHitl = source === 'history' && busy ? execution?.hitl ?? waiting : hitl
  const reviewGroup = useRef<HTMLDivElement>(null)
  const outcomeLabel = useRef<HTMLDivElement>(null)
  const keyboardRun = useRef(false)
  useLayoutEffect(() => {
    if (!keyboardRun.current) return
    // Never preselect a decision, or interrupt someone inspecting a diff.
    const currentFocus = document.activeElement
    const displaced = currentFocus === document.body || currentFocus?.matches(':disabled')
    if (waiting && displaced) reviewGroup.current?.focus()
    if (!busy) {
      if (displaced) outcomeLabel.current?.focus()
      keyboardRun.current = false
    }
  }, [waiting, busy])
  const demoPlaying = source === 'demo' && busy
  const final = report?.status === 'passed'
  const file = (inspect.passed && report?.export_diff) || diff?.data.diff || ''
  const stopped = phase === 'cancelled' || phase === 'rejected' || report?.status === 'rejected' || report?.status === 'cancelled'
  const idle = phase === 'ready' && !events.length
  const outcome = idle ? '待运行' : waiting ? '等待审批' : phase === 'paused' ? '暂停回放' : !loaded ? '加载中'
    : phase === 'rejected' ? '已拒绝' : phase === 'cancelled' ? '已停止' : busy ? '运行中'
    : final ? '修复通过' : report?.status === 'clean' ? '基线通过' : report?.status === 'rejected' ? '已拒绝'
    : report?.status === 'cancelled' ? '已取消' : '未通过'
  const className = idle ? 'rp-dim' : final || report?.status === 'clean' ? 'rp-green' : busy || stopped || !loaded ? 'rp-amber' : 'rp-red'
  const localHistory = !!historyRow && !historyRow.case_id
  const caption = historyRow?.title || custom?.path || current?.title || '选择项目'
  const toRun = () => run.start(connection.live ? {
    ...(custom || {case_id: current?.id}), hitl, version:actual?.version ?? run.version, engine:connection.remote ? 'remote' : 'local',
  } : undefined)
  const locked = busy || !loaded
  const detail = node && events.filter(e => e.node === node.node && e.attempt === node.attempt && e.kind === 'info')
  async function copy() {
    try {
      await navigator.clipboard.writeText(file)
      setCopied('已复制')
    } catch { setCopied('复制失败，可直接下载补丁') }
    setTimeout(() => setCopied(''), 1800)
  }
  return <div className="rp-repair">
    <section className="rp-commandbar" aria-label="任务设置">
      <div className="rp-casearea">
        <button className="rp-selector" onClick={locked ? undefined : openPicker} disabled={busy} aria-disabled={locked}>
          <span>{custom || localHistory ? 'LOCAL' : '#' + (current?.id ?? '…')}</span>
          <strong title={caption}>{caption}</strong><ChevronDown size={17} />
        </button>
        {current && !custom && !localHistory && <span className="rp-category">{CATEGORIES[current.category]}</span>}
        {!localHistory && <button className="rp-issue-toggle" aria-expanded={issueOpen} onClick={() => setIssueOpen(v => !v)}>问题描述</button>}
      </div>
      <div className="rp-actions">
        {connection.live && <button className="rp-icon" onClick={locked ? undefined : openHistory} title="任务历史" aria-label="任务历史" disabled={busy} aria-disabled={locked}><History size={18}/></button>}
        <button className="rp-switch" role="switch" aria-checked={showHitl} disabled={locked} onClick={() => run.setHitl(!hitl)}>
          <span/>人工审批
        </button>
        {!connection.live && <select className="rp-speed" value={run.speed} aria-label="回放速度"
          onChange={e => run.setSpeed(Number(e.target.value))}>{[0.5,1,2,4].map(v => <option key={v} value={v}>{v}×</option>)}</select>}
        {busy && <button className="rp-icon" title="停止" aria-label="停止" onClick={run.stop}><Square size={15}/></button>}
        {demoPlaying && !hitl && <button className="rp-icon" title="跳到结果" aria-label="跳到结果" onClick={run.finish}><SkipForward size={17}/></button>}
        {demoPlaying && !waiting ? <button className="rp-primary" onClick={run.pause}>
          {phase === 'paused' ? <Play size={15}/> : <Pause size={15}/>}
          {phase === 'paused' ? '继续回放' : '暂停回放'}</button> :
          <button className="rp-primary" disabled={locked || !current} onClick={e => {
            if (localHistory) return openPicker()
            keyboardRun.current = e.detail === 0
            toRun()
          }}>
            <Play size={15} fill="currentColor"/>{localHistory ? '重新选项目' : connection.live ? '运行修复' : '回放修复'}</button>}
      </div>
    </section>
    {issueOpen && !localHistory && <div className="rp-issue">
      {custom ? custom.issue : current && <IssueText info={current}/>}
    </div>}
    {run.error && <div role="alert" className="rp-alert"><AlertCircle size={16}/>{run.error}
      {!busy && <button onClick={run.restore}>重新加载回放</button>}</div>}
    <section className="rp-pipeline">
      <div className="rp-process"><Workflow size={16}/><strong>{actual?.runner === 'python' ? 'Python' : 'LangGraph'}</strong>
        <select className="rp-version" value={actual?.version ?? run.version} aria-label="算法版本"
          onChange={e => changeVersion(parseVersion(e.target.value))} disabled={locked || source === 'history'}>
          {VERSIONS.map(v => <option value={v} key={v}>{v}</option>)}
        </select>
        <div ref={outcomeLabel} className={'rp-outcome ' + className} role="status" tabIndex={-1}>
          {final ? <CircleCheck size={15}/> : <i/>}{outcome}</div>
        <span className="ml-auto">{source === 'demo' ? '记录回放' : source === 'history' ? '任务历史' : '实时运行'}</span>
        <code>{((report?.duration_ms ?? events.at(-1)?.elapsed_ms ?? 0)/1000).toFixed(2)} s</code>
      </div>
      <Flow events={events} active={events.at(-1)?.node} select={e => setNode(e.seq === node?.seq ? undefined : e)} report={report} stopped={stopped}/>
      {node && <div className="rp-node-info">
        <code>{node.node} · {node.elapsed_ms} ms</code>
        <span>{detail?.map(e => e.message).join(' · ') || report?.summary || '节点已进入'}</span>
        <button className="rp-icon" onClick={() => setNode(undefined)} aria-label="关闭节点详情"><X size={14}/></button>
      </div>}
    </section>
    <div className={'rp-workspace' + (expanded ? ' is-expanded' : '')}>
      <Explorer graph={graph} target={target} go={openGraph} caseId={custom || localHistory ? '' : current?.id ?? ''}/>
      <section className="rp-pane rp-editor">
        <div className="rp-pane-head">
          <FileDiff size={17}/><h2>补丁审查</h2>
          <div className="rp-rounds">{diffs.map(d => {
            const verified = review(events, report, d.attempt)
            return <button key={d.seq} aria-pressed={d.attempt === attempt} onClick={() => setSelected(d.attempt)}
              disabled={waiting && d.attempt !== diffs.at(-1)?.attempt} aria-label={'第 ' + d.attempt + ' 轮补丁'}>
              {verified.blocked ? <CircleX size={12} className="rp-red"/> :
                verified.rollback ? <RotateCcw size={12} className="rp-amber"/> :
                verified.passed ? <Check size={13} className="rp-green"/> : null}
              <span>第 {d.attempt} 轮</span></button>
          })}</div>
          <div className="ml-auto flex gap-1">
            <button className="rp-icon" onClick={copy} disabled={!file} title="复制补丁" aria-label="复制补丁">
              {copied ? <CheckCheck size={16}/> : <Copy size={15}/>}</button>
            <button className="rp-icon" disabled={!file} onClick={() => download(file,'repopilot-' + (custom || localHistory ? 'local' : current?.id) + '-r' + attempt + '.patch')}
              title="下载此轮补丁" aria-label="下载此轮补丁"><Download size={16}/></button>
          </div>
          {copied && <span role="status" className="rp-copy-state">{copied}</span>}
        </div>
        <DiffView diff={diff?.data.diff || ''}/>
        {diff && <aside className="rp-reason" aria-label="修复依据">
          <div><b>本轮思路</b><span title={diff.message}>{diff.message}</span>
            {!!candidates?.length && <button onClick={() => setShowRanking(true)}>候选排序</button>}</div>
          {previous && <div><b>上轮反馈</b><span title={previous.message}>{previous.message}</span>
            {!waiting && <button onClick={() => setSelected(attempt - 1)}>查看上轮</button>}</div>}
        </aside>}
        {waiting ? <div key="review" className="rp-approval" role="group" tabIndex={-1}
          ref={reviewGroup} aria-label={'第 ' + attempt + ' 轮补丁审批'}
          onClickCapture={e => { keyboardRun.current = e.detail === 0 }}>
          <span><ShieldCheck size={17}/>{source === 'demo' ? '继续回放此补丁？' : '允许在临时副本验证？'}</span>
          <button className="rp-secondary" onClick={() => run.respond(false)}>拒绝</button>
          <button className="rp-primary" onClick={() => run.respond(true)}>批准</button></div> :
          <div key="result" className="rp-editor-foot">
            {inspect.blocked ? <><CircleX className="rp-red" size={16}/>校验拦截 · {inspect.rollback ? '已回滚' : '未应用'}</> :
              inspect.rollback ? <><RotateCcw className="rp-amber" size={15}/>已回滚 · 新增 {inspect.regressions.length} 项回归</> :
              inspect.passed ? <><ShieldCheck size={16} className="rp-green"/>语法与测试通过</> :
              stopped || report ? '未应用补丁' : idle ? '临时副本运行' : '等待验证'}
            <button className="ml-auto" onClick={() => setExpanded(v => !v)}>{expanded ? '还原布局' : '展开补丁'}</button>
          </div>}
      </section>
      <Terminal events={events} attempt={attempt}/>
    </div>
    {showRanking && candidates && <Dialog title={'第 ' + attempt + ' 轮 · 候选排序'} close={() => setShowRanking(false)}>
      <div className="rp-dialog-content rp-candidates">
        <p>最多展示三个不同的补丁。排名结合问题描述、静态关系、覆盖与回归反馈。分数只用于本轮排序，不能当作成功概率。</p>
        <ol>{candidates.map((candidate, index) => <li key={index}>
          <strong>#{index + 1}　{candidate.rule}</strong>
          <span>{candidate.score} 分{index === 0 ? ' · 已选中' : ''}</span>
          <code>{candidate.target} · L{candidate.line}</code>
          <p>{candidate.reason}</p>
          <small>{candidate.sites} 处编辑　锚点行覆盖　失败 {candidate.failed_hits} 项 / 通过 {candidate.passed_hits} 项</small>
        </li>)}</ol>
        <p>覆盖数取自修改前的测试。只有选中并经批准的补丁才会进入验证，未试候选没有测试结论。</p>
      </div>
    </Dialog>}
    <footer className="rp-summary">
      <div><span>策略</span><code>{actual?.strategy ?? 'RepoPilot-Full'}</code></div>
      <div><span>推理引擎</span>{(actual?.engine ?? (connection.remote ? 'remote' : 'local')) === 'local' ? '本地规则' : '远程模型'}</div>
      <div><span>修复轮次</span><code>{diffs.length}</code></div>
      <div><span>上下文估算</span><code>{localized?.data.full_tokens ?? '–'} → {localized?.data.context_tokens ?? '–'} tokens</code></div>
      <div className="rp-statusnote">{report?.summary || '仅修改临时副本'}</div>
    </footer>
  </div>
}
