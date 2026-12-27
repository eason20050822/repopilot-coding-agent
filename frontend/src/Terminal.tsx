import { useEffect, useRef, useState } from 'react'
import { Check, CircleAlert, RotateCcw, SquareTerminal } from 'lucide-react'
import type { TraceEvent } from './types'

function LogEntry({ line }: { line: string }) {
  const test = line.match(/^(.*)::([^ ]+)\s+(PASSED|FAILED|ERROR|SKIPPED)/)
  if (test) return <p className="rp-test" title={line}>
    <span className={test[3] === 'PASSED' ? 'rp-green' : test[3] === 'SKIPPED' ? 'rp-amber' : 'rp-red'}>
      {test[3] === 'PASSED' ? <Check size={13}/> : <CircleAlert size={13}/>}</span>
    <span>{test[2]}</span></p>
  const val = line.trim().replace(/^={3,}\s*|\s*={3,}$/g, '')
  if (!val || /^(collecting \.\.\.|test session starts|_+|short test summary info)/.test(val)) return null
  const cls = /failed|error|^E\s|^FAILED/.test(val) ? 'rp-red' : val.includes('passed') ? 'rp-green' : 'rp-dim'
  return <p className={cls}>{val}</p>
}

export default function Terminal({ events, attempt }: { events:TraceEvent[]; attempt:number }) {
  const [view, setView] = useState<'tests' | 'reflection' | 'raw'>('tests')
  const scroll = useRef<HTMLDivElement>(null)
  const groups = [...new Set(events.filter(e => e.kind === 'line').map(e => e.attempt))]
    .filter(i => i === 0 || i === attempt)
  const reflected = events.filter(e => e.node === 'SELF_HEAL_REFLECT' && e.kind === 'info')
  const baseline = events.find(e => e.node === 'REPRODUCE_BUG' && e.data.failed)
  const last = events.find(e => e.node === 'APPLY_AND_VERIFY' && e.attempt === attempt && e.data.failed)
  const [showInitial, setShowInitial] = useState(false)
  useEffect(() => {
    const panel = scroll.current
    if (panel && view === 'tests' && !showInitial) panel.scrollTop = panel.scrollHeight
  }, [events.length, view, attempt, showInitial, events])

  return <section className="rp-pane rp-terminal" aria-label="pytest 输出与反思">
    <div className="rp-pane-head"><SquareTerminal size={17}/><h2>验证终端</h2>
      <div className="rp-seg ml-auto" aria-label="终端内容">
        <button onClick={() => setView('tests')} aria-pressed={view === 'tests'}>测试</button>
        <button onClick={() => setView('reflection')} aria-pressed={view === 'reflection'}>反思 {reflected.length || ''}</button>
        <button onClick={() => setView('raw')} aria-pressed={view === 'raw'}>原文</button>
      </div>
    </div>
    <div className="rp-log" ref={scroll} tabIndex={0}>
      {view === 'reflection' && <>
        {!reflected.length && <p className="rp-hint">验证失败后会在这里记录反思。</p>}
        {reflected.map(e => <div key={e.seq} className="rp-reflect">
          <strong><RotateCcw size={14}/> 第 {e.attempt} 轮</strong>
          <p>{e.message}</p>
          {e.data.regressions?.map(r => <p key={r} className="rp-red">回归 · {r}</p>)}
          {e.data.evidence && <p className="rp-dim">检索线索 · {e.data.evidence}</p>}
        </div>)}
      </>}
      {view === 'raw' && <pre>{events.filter(e => e.kind === 'line' && (e.attempt === 0 || e.attempt === attempt)).map(e => e.message).join('\n')}</pre>}
      {view === 'tests' && <>
        {groups.length === 0 && <p className="rp-dim">等待 pytest 输出…</p>}
        {groups.map(i => <div key={i} className="rp-suite">
          <div className="rp-command"><span>❯</span> pytest -vv <small>{i === 0 ? '基线' : '第 ' + i + ' 轮'}</small></div>
          {i === 0 && baseline && <button className="rp-baseline" onClick={() => setShowInitial(b => !b)} aria-expanded={showInitial}>
            <span className={baseline.data.failed?.length ? 'rp-red' : ''}>{baseline.data.failed?.length} failed</span> · <span>{baseline.data.passed?.length} passed</span>
            <small>{showInitial ? '收起' : baseline.data.failed?.length ? '查看失败' : '查看基线'}</small></button>}
          {(i !== 0 || !baseline || showInitial) && events.filter(e => e.kind === 'line' && e.attempt === i)
            .map(e => <LogEntry line={e.message} key={e.seq} />)}
        </div>)}
        {events.filter(e => e.data.blocked && e.attempt === attempt).map(e => <p key={e.seq} className="rp-red">{e.message}</p>)}
      </>}
    </div>
    {last && <div className="rp-test-foot">{last.data.timed_out && <b className="rp-red">验证超时</b>}
      <span className="rp-green">{last.data.passed?.length} 通过</span>
      <span className={last.data.failed?.length ? 'rp-red' : ''}>{last.data.failed?.length} 失败</span>
      {!!last.data.skipped?.length && <span className="rp-amber">{last.data.skipped.length} 跳过</span>}
      <span className="ml-auto">{last.data.duration_ms} ms</span></div>}
  </section>
}
