import { useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react'
import type { ReactNode } from 'react'
import {
  Bar, BarChart, CartesianGrid, Line, LineChart, Tooltip, XAxis, YAxis,
} from 'recharts'
import {
  ArrowRight, ChartColumn, Check, ChevronDown, CircleHelp, Download, FileCode2,
  ListChecks, LocateFixed, RotateCcw, Search, Table2, Terminal, X,
} from 'lucide-react'
import { resultsUrl, loadData } from './api'
import { ModelStudy, ModelExample } from './ModelStudy'
import { CandidateReview, PoolSummary, TransferStudy } from './ExtraStudy'
import { STRATEGIES, pairedDiagnostics } from './evaluation'
import { chineseIssues, IssueText } from './IssueText'
import type { Evaluation, Experiment, Metrics } from './evaluation'
import { CATEGORIES, parseVersion, VERSIONS, type Version } from './types'
import type { Diagnostics } from './evaluation'
import { CaseReview, Experiments, Headline, groupKeys, groupNote, groups, partition, type Group } from './Study'
import type { Attempt, CaseInfo, Report, Strategy } from './types'
import './EvalView.css'

type Props = { onSelect: (id: string, version: string) => void }
type Versions = [Version, Experiment][]
type Label = { target: string; why: string }
type Retrieval = { rankings: string[][]; edited: boolean }
export type Localization = {
  source_sha256: string
  labels: Record<string, Label>
  versions: Record<string, Record<string, Retrieval>>
}
type Matches = Record<string, Label & Retrieval>
const full: Strategy = 'RepoPilot-Full'
const names = ['单文件', '单轮 AST', '完整流程']
const colors = ['#8294b1', '#7dafff', '#51dec1']
const series = [
  ['pass1', 'Pass@1'], ['pass3', 'Pass@3'], ['regression_rate', '回归率'],
  ['syntax_rate', '补丁合法率'], ['token_saving', '上下文节省率'],
] as const
const compactLabels: Record<string, string> = { '补丁合法率': '合法率', '上下文节省率': '节省率' }
const percentage = (v: number) => Number(v.toFixed(2)) + '%'
const successful = (r: Report) => r.status === 'passed'
const regressed = (r: Report) => r.attempts.some(a => a.regressions.length > 0)
const params = () => new URLSearchParams(location.hash.split('?')[1])
const initialGroup = (data: Evaluation): Group => {
  const explicit = groupKeys.find(g => g === params().get('group'))
  const id = params().get('case') || ''
  return explicit ?? (data.splits.extension.includes(id) ? 'extension'
    : data.splits.foundation.includes(id) ? 'foundation' : 'blind')
}
const link = (group: Group, version: Version, id?: string) => {
  const next = '#/eval?group=' + group + '&version=' + version + (id ? '&case=' + id : '')
  if (location.hash !== next) history.replaceState(null, '', next)
}

// Keep the denominators in sync with backend/benchmark/metrics.py. A report
// without proposals is still one case, but contributes no patch to syntax_rate.
function summarize(reports: Report[]): Metrics {
  const total = reports.length
  const attempts = reports.flatMap(r => r.attempts)
  const count = (round: number) =>
    reports.filter(r => r.attempts.some(a => a.passed && a.number <= round)).length
  const solved = count(3)
  const first = count(1)
  const regressions = reports.filter(regressed).length
  const savings = reports.filter(r => r.full_tokens > 0).map(r => 1 - r.context_tokens / r.full_tokens)
  const rate = (n: number, d = total) => d ? Number((100 * n / d).toFixed(2)) : 0
  return {
    total, solved, solved_first: first, regressions, proposed: attempts.length,
    pass1: rate(first), pass3: rate(solved), regression_rate: rate(regressions),
    avg_attempts: Number((attempts.length / total).toFixed(3)),
    syntax_rate: rate(attempts.filter(a => a.syntax_ok).length, attempts.length),
    token_saving: rate(savings.reduce((sum, s) => sum + s, 0), savings.length),
  }
}

function subset(exp: Experiment, cases: CaseInfo[]): Experiment {
  const runs = Object.fromEntries(cases.map(({ id }) => [id, exp.runs[id]]))
  const metrics = {} as Experiment['metrics']
  for (const strategy of STRATEGIES) {
    metrics[strategy] = summarize(Object.values(runs).map(row => row[strategy]))
  }
  return { metrics, runs }
}

function ChartFrame({ children }: { children: (width: number) => ReactNode }) {
  // Render only after layout. Hidden workbench tabs can measure zero width.
  const ref = useRef<HTMLDivElement>(null)
  const [width, setWidth] = useState(0)
  useLayoutEffect(() => {
    const observer = new ResizeObserver(([entry]) => setWidth(Math.floor(entry.contentRect.width)))
    observer.observe(ref.current!)
    return () => observer.disconnect()
  }, [])
  return <div className="rp-eval-chart" ref={ref}>{width > 0 && children(width)}</div>
}

const axis = { axisLine: false, tickLine: false, tick: { fill: '#a2b2c9', fontSize: 11 } }
const tooltip = {
  isAnimationActive: false,
  contentStyle: { background: '#101924', border: '1px solid #39485e', borderRadius: 7, fontSize: 12 },
  formatter: (v: unknown) => percentage(Number(v)),
}
function Comparison({ experiment }: { experiment: Experiment }) {
  const [table, setTable] = useState(false)
  const rows = series.map(([key, label]) => ({
    label, ...Object.fromEntries(STRATEGIES.map(s => [s, experiment.metrics[s][key]])),
  }))
  return <section className="rp-eval-panel">
    <header>
      <h3><ChartColumn size={16} />策略对比</h3>
      <button className="rp-eval-icon" onClick={() => setTable(t => !t)} aria-pressed={table}>
        {table ? <ChartColumn size={15} /> : <Table2 size={15} />}{table ? '查看图表' : '精确数值'}
      </button>
    </header>
    {table ? <div className="rp-eval-table">
      <table>
        <thead><tr><th>指标</th>{STRATEGIES.map((s, i) => <th title={s} key={s}>{names[i]}</th>)}</tr></thead>
        <tbody>{series.map(([key, label]) => <tr key={key}>
          <th>{label}</th>{STRATEGIES.map(s => <td key={s}>{percentage(experiment.metrics[s][key])}</td>)}
        </tr>)}
        <tr><th>平均轮次</th>{STRATEGIES.map(s => <td key={s}>{experiment.metrics[s].avg_attempts}</td>)}</tr>
        <tr><th>补丁总数</th>{STRATEGIES.map(s => <td key={s}>{experiment.metrics[s].proposed}</td>)}</tr>
        </tbody>
      </table>
    </div> : <>
      <div className="rp-eval-key">{STRATEGIES.map((s, i) =>
        <span key={s} title={s}><i style={{ background: colors[i] }} />
          <span className="rp-eval-short">{names[i]}</span>
          <span className="rp-eval-long">{s}</span>
        </span>)}</div>
      <ChartFrame>{width => <BarChart width={width} height={188} data={rows}
        margin={{ left: 0, top: 9, right: 4, bottom: 0 }} barGap={width < 410 ? 2 : 4}
        barCategoryGap={width < 410 ? '12%' : '19%'} maxBarSize={30}>
        <CartesianGrid stroke="#263446" vertical={false} strokeDasharray="3 4" />
        <XAxis dataKey="label" {...axis} interval={0} tickMargin={9}
          tickFormatter={value => width < 450 ? compactLabels[value] ?? value : value}
          tick={{ fill: '#b0bfd3', fontSize: width < 380 ? 10 : 12 }} />
        <YAxis {...axis} width={38} domain={[0, 100]} tickFormatter={percentage} tickCount={5} />
        <Tooltip {...tooltip} cursor={{ fill: '#7dafff11' }} />
        {STRATEGIES.map((s, i) => <Bar dataKey={s} key={s} name={names[i]} fill={colors[i]}
          radius={[3, 3, 0, 0]} isAnimationActive={false} />)}
      </BarChart>}</ChartFrame>
    </>}
    <p className="rp-eval-note">回归率越低越好。节省率按生产代码上下文估算。</p>
  </section>
}

function Recovery({ versions, selected }: { versions: Versions; selected: string }) {
  const first = versions.find(([v]) => v === 'v2')![1].metrics[full]
  const latest = versions[versions.length - 1][1].metrics[full]
  const stats = versions.find(([v]) => v === selected)![1].metrics[full]
  const change = 100 * (latest.solved - first.solved) / stats.total
  const maxRate = Math.max(...versions.map(([, item]) => item.metrics[full].pass3))
  const ceiling = [12, 20, 40, 60, 80, 100].find(limit => limit >= maxRate) ?? 100
  const curve: Record<string, number | string>[] = [1, 2, 3].map(round => ({
    round: '第 ' + round + ' 轮',
    ...Object.fromEntries(versions.map(([v, exp]) => {
      const solved = Object.values(exp.runs).filter(run =>
        run[full].attempts.some(a => a.number <= round && a.passed))
      return [v, solved.length * 100 / exp.metrics[full].total]
    })),
  }))
  return <section className="rp-eval-panel">
    <header><h3><ListChecks size={17} />完整流程 · 累计通过率</h3>
      <span className="rp-eval-fraction">{stats.solved} / {stats.total} 题</span>
    </header>
    <div className="rp-eval-key">
      {versions.map(([v, exp], i) => <span key={v}>
        <i style={{ background: i === versions.length - 1 ? colors[2] : colors[i % 2] }} />
        {v} · {percentage(exp.metrics[full].pass3)}</span>)}
      {versions.length > 1 && <b className={change < 0 ? 'rp-eval-failed' : ''}>
        v2 → v3 {change > 0 ? '+' : ''}{Number(change.toFixed(2))} 个百分点</b>}
    </div>
    <div className="sr-only" role="group" aria-label="各轮累计通过率">
      {versions.map(([v]) => <p key={v}>{v} {curve.map(point => percentage(Number(point[v]))).join(' / ')}</p>)}
    </div>
    <ChartFrame>{width => <LineChart width={width} height={188} data={curve}
      margin={{ left: 0, top: 9, right: 32, bottom: 0 }}>
      <CartesianGrid stroke="#263446" vertical={false} strokeDasharray="3 4" />
      <XAxis {...axis} dataKey="round" interval={0} tickMargin={9} />
      <YAxis {...axis} domain={[0, ceiling]} width={38} tickFormatter={percentage}
        ticks={[0, 1, 2, 3, 4].map(n => n * ceiling / 4)} />
      <Tooltip {...tooltip} cursor={{ stroke: '#43526b' }} />
      {versions.map(([v], i) => <Line key={v} dataKey={v} type="linear"
        stroke={i === versions.length - 1 ? colors[2] : colors[i % 2]}
        strokeDasharray={v === selected ? undefined : '5 4'} strokeWidth={v === selected ? 2.6 : 1.8}
        dot={{ r: 4, fill: 'var(--well)', strokeWidth: 2 }} isAnimationActive={false} />)}
    </LineChart>}</ChartFrame>
    <p className="rp-eval-note">{selected} 首轮通过 {stats.solved_first} 题，重试后新增 {stats.solved - stats.solved_first} 题，平均 {stats.avg_attempts} 轮。</p>
  </section>
}

// Ignore a stale or incomplete sidecar instead of counting missing traces as misses.
function matchReferences(data: Evaluation, audit: Localization | undefined, version: string): Matches | undefined {
  if (!audit || audit.source_sha256 !== data.source_sha256) return
  const runs = audit.versions?.[version]
  const matches: Matches = {}
  for (const {id} of data.cases) {
    const label = audit.labels?.[id], run = runs?.[id]
    if (typeof label?.target !== 'string' || typeof label.why !== 'string' ||
      typeof run?.edited !== 'boolean' || !Array.isArray(run.rankings) ||
      !run.rankings.every(row => Array.isArray(row) && row.every(name => typeof name === 'string'))) return
    matches[id] = { ...label, rankings:run.rankings, edited:run.edited }
  }
  return matches
}

function LocationSummary({ matches, exp, version }: { matches: Matches; exp: Experiment; version: string }) {
  // The current experiment already includes exactly the cases in this partition.
  const ids = Object.keys(exp.runs)
  const rows = ids.map(id => matches[id])
  const top3 = rows.filter(r => r.rankings[0]?.slice(0, 3).includes(r.target)).length
  const counts = [
    ['首轮第 1 位', rows.filter(r => r.rankings[0]?.[0] === r.target).length],
    ['首轮前 3 位', top3],
    ['任一轮命中', rows.filter(r => r.rankings.some(list => list.includes(r.target))).length],
    ['曾生成修改候选', rows.filter(r => r.edited).length],
  ] as const
  const unresolved = ids.filter(id => matches[id].edited && !successful(exp.runs[id][full])).length
  return <details className="rp-eval-locations" aria-label="故障定位统计">
    <summary>
      <LocateFixed size={16} aria-hidden="true" />
      <strong>故障定位</strong>
      <span>{version} 完整流程 · 首轮前 3 位命中 <b>{top3}/{rows.length}</b> 题</span>
      <ChevronDown size={15} aria-hidden="true" />
    </summary>
    <dl>{counts.map(([term, count]) => <div key={term}>
      <dt>{term}</dt><dd>{count} / {rows.length}</dd>
    </div>)}</dl>
    <p>每题独立标注一处参考函数，按题计数。命中表示检索到了该函数，生成候选后仍需通过测试。
      本组有 {unresolved} 题曾尝试修改参考函数，最终仍未通过。</p>
  </details>
}

function LocationDetail({ match }: { match: Matches[string] }) {
  const {target, why, rankings, edited} = match
  return <details className="rp-eval-reference" aria-label="参考函数与检索排名">
    <summary>参考函数与检索排名 · {edited ? '已生成修改候选' : '未生成该函数的修改候选'}</summary>
    <code>{target}</code>
    <p>{why}</p>
    {rankings.map((names, i) => {
      const rank = names.indexOf(target) + 1
      return <div key={i}>
        <b>第 {i + 1} 次检索 · {rank ? '第 ' + rank + ' 位' : '未命中'}</b>
        <ol>{names.map((name, index) => <li key={index}
          className={name === target ? 'rp-eval-success' : ''}>{name}</li>)}</ol>
      </div>
    })}
  </details>
}

function AttemptDetail({ attempt }: { attempt: Attempt }) {
  const [tab, setTab] = useState(0)
  const lines = attempt.diff.split('\n').filter(line =>
    (line.startsWith('-') && !line.startsWith('--- ')) || (line.startsWith('+') && !line.startsWith('+++ ')))
  return <div className="rp-eval-attempt">
    <p><code>{attempt.target}</code><span>{attempt.rule}</span></p>
    {attempt.reflection && <div className="rp-eval-reflection">{attempt.reflection}</div>}
    <div className="rp-eval-logtabs">
      {['补丁', 'pytest', '回归 ' + attempt.regressions.length].map((label, i) =>
        <button key={i} aria-pressed={i === tab} onClick={() => setTab(i)}>
          {i === 0 ? <FileCode2 size={13} /> : i === 1 ? <Terminal size={14} /> : <RotateCcw size={12} />}
          {label}</button>)}
    </div>
    <pre tabIndex={0}>{tab === 0 ? (lines.length ? lines.map((line, i) =>
      <span key={i} className={line.startsWith('+') ? 'rp-eval-success' : 'rp-eval-failed'}>{line + '\n'}</span>) : attempt.diff)
      : tab === 1 ? attempt.detail || '无测试输出' : attempt.regressions.join('\n') || '未记录新增回归。'}</pre>
  </div>
}

function Inspector({ info, reports, version, strategy, onStrategy, onSelect, match, extra }: {
  info: CaseInfo; reports: Record<Strategy, Report>; version: Version; extra?: Diagnostics
  strategy: Strategy; onStrategy: (s: Strategy) => void
  match?: Matches[string]
} & Props) {
  const report = reports[strategy]
  const [step, setStep] = useState(report.attempts.length - 1)
  const attempt = report.attempts[step]
  return <aside className="rp-eval-inspector" aria-label="单题复盘">
    <header>
      <h3><span>#{info.id}</span>{info.title}</h3>
      <button className="rp-eval-link" onClick={() => onSelect(info.id, version)}>
        回放 {version} 完整流程 <ArrowRight size={14} /></button>
    </header>
    <details><summary>问题描述与基线 · {report.baseline_failed.length} 项失败</summary>
      <IssueText info={info}/><code>{report.baseline_failed.join('\n')}</code>
    </details>
    <div className="rp-eval-row">
      <div className="rp-eval-switch" role="group" aria-label="复盘策略">
        {STRATEGIES.map((s, i) => <button key={s} aria-pressed={strategy === s} title={s}
          onClick={() => onStrategy(s)}>{names[i]}</button>)}
      </div>
      <span className="rp-eval-fraction">{version} · {report.duration_ms} ms</span>
    </div>
    {strategy === full && extra && <CaseReview id={info.id} version={version} extra={extra} />}
    {strategy === full && extra?.pools && <CandidateReview id={info.id} pools={extra.pools}/>}
    {strategy === full && extra?.model && <ModelExample id={info.id} data={extra.model} harness={extra.harness} />}
    {strategy === full && match && <LocationDetail match={match} />}
    <p className={successful(report) ? 'rp-eval-success' : 'rp-eval-failed'}>{report.summary}</p>
    {report.attempts.length > 0 && <div className="rp-eval-steps" role="group" aria-label="补丁轮次">
      {report.attempts.map((a, i) =>
        <button key={a.number} onClick={() => setStep(i)} aria-pressed={step === i}>
          第 {a.number} 轮
          <span className={a.passed ? 'rp-eval-success' : 'rp-eval-failed'}>
            {a.passed ? '通过' : a.detail === 'pytest timeout' ? '超时回滚' : a.rolled_back ? '回滚' : '失败'}
          </span>
        </button>)}
    </div>}
    {attempt && <AttemptDetail attempt={attempt} />}
    <footer>上下文 {report.context_tokens} / {report.full_tokens} tokens · 估算</footer>
  </aside>
}

const filters: Record<string, (r: Report) => boolean> = {
  '全部结果': () => true,
  '未修复': r => !successful(r),
  '未产生补丁': r => !r.attempts.length,
  '曾验证超时': r => r.attempts.some(a => a.detail === 'pytest timeout'),
  '首次通过': r => successful(r) && r.attempts.length === 1,
  '重试通过': r => successful(r) && r.attempts.length > 1,
  '曾有回归': regressed,
}
const stages = ['改到参考函数仍失败', '命中但只改其他位置', '未检索到参考函数', '未产生补丁', '修复通过'] as const
function stageOf(report: Report, match: Matches[string]) {
  if (successful(report)) return '修复通过'
  if (!report.attempts.length) return '未产生补丁'
  if (match.edited) return '改到参考函数仍失败'
  return match.rankings.some(r => r.includes(match.target)) ? '命中但只改其他位置' : '未检索到参考函数'
}

function Cases({ cases, version, exp, onSelect, matches: references, extra, group, children }: {
  cases: CaseInfo[]; version: Version; exp: Experiment; matches?: Matches; extra?: Diagnostics; group: Group; children: ReactNode
} & Props) {
  const [category, setCategory] = useState('')
  const [filter, setFilter] = useState('全部结果')
  const [query, setQuery] = useState('')
  const [choice, setChoice] = useState(() => params().get('case') ?? '')
  const [strategy, setStrategy] = useState<Strategy>(full)
  const inspector = useRef<HTMLDivElement>(null)
  const reviewList = useRef<HTMLElement>(null)
  useEffect(() => {
    // A stage describes this particular version. Keep the selected case visible for comparison.
    setFilter(current => stages.some(s => s === current) ? '全部结果' : current)
  }, [version])
  const stageMap = useMemo(() => references && Object.fromEntries(cases.map(c =>
    [c.id, stageOf(exp.runs[c.id][full], references[c.id])])), [exp, cases, references])
  const menus = [...new Set([...Object.keys(filters), ...(stageMap ? stages : [])])]
  const showStage = (key: string) => {
    const first = cases.find(c => stageMap?.[c.id] === key || key === '全部结果')
    if (!first) return
    setCategory(''); setQuery(''); setFilter(key); setChoice(first.id); setStrategy(full)
    link(group, version, first.id)
    requestAnimationFrame(() => {
      reviewList.current?.focus({preventScroll:true})
      reviewList.current?.scrollIntoView({block:'start'})
      reviewList.current?.querySelector('.rp-eval-list')?.scrollTo(0,0)
    })
  }
  const matches = cases.filter(c =>
    (!category || c.category === category) &&
    (filters[filter]?.(exp.runs[c.id][full]) ?? stageMap?.[c.id] === filter) &&
    [('#' + c.id), c.title, c.issue, chineseIssues[c.id]].join(' ').toLowerCase().includes(query.toLowerCase().trim()))
  const current = matches.find(c => c.id === choice) ??
    matches.slice(0, 5).find(c => successful(exp.runs[c.id][full]) && exp.runs[c.id][full].attempts.length > 1) ?? matches[0]
  const initialCase = useRef(params().get('case'))
  useEffect(() => {
    if (!initialCase.current || initialCase.current !== current?.id || !inspector.current || !extra) return
    const container = inspector.current
    const frame = requestAnimationFrame(() => {
      const model = params().get('study') === 'v4' && extra.harness?.projects.runs[current.id]
      const section = container.querySelector<HTMLDetailsElement>(
        model ? '.rp-model-example' : '.rp-study-review:not(.rp-model-example)')
      if (section) section.open = true
      const button = container.parentElement?.querySelector<HTMLElement>('.rp-eval-case[aria-pressed="true"]')
      button?.scrollIntoView({block:'nearest'})
      const target = model && section ? section : container
      target.scrollIntoView({block:'start'})
      initialCase.current = null
    })
    return () => cancelAnimationFrame(frame)
  }, [current?.id, extra])
  const select = (id: string) => {
    setChoice(id)
    link(group, version, id)
    if (inspector.current?.parentElement?.clientWidth === inspector.current?.offsetWidth) {
      requestAnimationFrame(() => inspector.current?.scrollIntoView({ block: 'start' }))
    }
  }
  return <>
  {stageMap && <div className="rp-stage-filter" role="group" aria-label="按修复结果查看题目">
    <strong>按结果看题</strong>
    {stages.map((stage,i) => {
      const num = Object.values(stageMap).filter(s=>s===stage).length
      return num > 0 && <button key={stage} data-stage={i} aria-pressed={filter===stage}
        onClick={()=>showStage(stage)}>{stage}<b>{num}</b></button>
    })}
    <button onClick={()=>showStage('全部结果')}>全部 {cases.length} 题 <ArrowRight size={14}/></button>
  </div>}
  {children}
  <section className="rp-eval-cases" ref={reviewList} tabIndex={-1} aria-label="按题复盘列表">
    <header>
      <h3>逐题复盘 <span>{matches.length} / {cases.length}</span></h3>
      <div className="rp-eval-filters">
        <label className="rp-eval-find"><Search size={14} />
          <input aria-label="搜索评测题目" placeholder="题号、标题或关键词" value={query}
            onChange={e => setQuery(e.target.value)} type="search" />
        </label>
        <label><select aria-label="缺陷类别" value={category} onChange={e => setCategory(e.target.value)}>
          <option value="">全部类别</option>
          {Object.entries(CATEGORIES).map(([key, name]) => <option key={key} value={key}>{name}</option>)}
        </select><ChevronDown size={14} /></label>
        <label><select aria-label="完整流程结果" title="按完整流程筛选" value={filter}
          onChange={e => setFilter(e.target.value)}>
            {menus.map(key => <option key={key}>{key}</option>)}
        </select><ChevronDown size={14} /></label>
      </div>
    </header>
    {!current ? <div className="rp-eval-empty">没有匹配的题目。
      <button className="rp-eval-link" onClick={() => {
        setQuery(''); setCategory(''); setFilter('全部结果')
      }}>清空筛选</button>
    </div> : <div className="rp-eval-casegrid">
      <div className="rp-eval-list" role="group" aria-label="逐题对比">
        <div className="rp-eval-head">
          <span>题目</span><span>类别</span>
          {names.map((name, i) => <span key={i} title={STRATEGIES[i]}>{name}</span>)}
        </div>
        {matches.map(c => <button className="rp-eval-case" key={c.id}
          onClick={() => select(c.id)} aria-pressed={current.id === c.id}>
          <span><code>#{c.id}</code>{c.title}</span>
          <span>{CATEGORIES[c.category]}</span>
          {STRATEGIES.map(s => {
            const r = exp.runs[c.id][s]
            return successful(r) ?
              <span key={s} className="rp-eval-success" aria-label={s + ' 第 ' + r.attempts.length + ' 轮通过'}>
                <Check size={14} />{r.attempts.length}
              </span> :
              <span key={s} className="rp-eval-failed" aria-label={s + ' 未修复'}><X size={14} /></span>
          })}
        </button>)}
      </div>
      <div ref={inspector} className="rp-eval-detail">
        <Inspector key={current.id + version + strategy} info={current} version={version}
          reports={exp.runs[current.id]} strategy={strategy} onStrategy={setStrategy}
          onSelect={onSelect} match={references?.[current.id]} extra={extra} />
      </div>
    </div>}
    <p className="rp-eval-note">数字为首个通过轮次，× 表示未修复。结果筛选以完整流程为准。</p>
  </section>
  </>
}

function Dashboard({ data, audit, onSelect, extra }: {
  data: Evaluation; audit?: Localization; extra?: Diagnostics
} & Props) {
  const [group, setGroup] = useState<Group>(() => initialGroup(data))
  const [selected, setSelected] = useState<Version>(() => parseVersion(params().get('version')))
  const [route, setRoute] = useState(0)
  const dashboard = useRef<HTMLElement>(null)
  useEffect(() => {
    const target = params().get('study')
    if (!extra || params().has('case') || group !== 'blind' || !['v4','quixbugs'].includes(target ?? '')) return
    const frame = requestAnimationFrame(() => {
      const section = dashboard.current?.querySelector<HTMLDetailsElement>(
        target === 'v4' ? '.rp-model-study' : '.rp-transfer')
      if (section) {
        section.open = true
        section.scrollIntoView({block:'start'})
      }
    })
    return () => cancelAnimationFrame(frame)
  },[route, group, extra])
  useEffect(() => {
    const change = () => {
      if (location.hash.split('?')[0] !== '#/eval') return
      setGroup(initialGroup(data))
      setSelected(parseVersion(params().get('version')))
      setRoute(n => n + 1)
    }
    window.addEventListener('hashchange', change)
    return () => window.removeEventListener('hashchange', change)
  }, [data])
  const partitions = useMemo(() => partition(data), [data])
  const cases = partitions[group]
  const versions: Versions = useMemo(() => VERSIONS.map(v =>
    [v, group === 'all' ? data.versions[v] : subset(data.versions[v], cases)]), [data, group, cases])
  const [help, setHelp] = useState(false)
  const experiment = versions.find(([v]) => v === selected)![1]
  const matches = useMemo(() => matchReferences(data, audit, selected), [data, audit, selected])
  return <section className="rp-eval" ref={dashboard}>
    <header className="rp-eval-top">
      <div><h2>评测看板</h2>
        <p>{data.cases.length} 个自建 Python 工程 · 本地规则 · LangGraph · pytest {data.environment.pytest} · 非官方 SWE-bench</p>
      </div>
      <div className="rp-eval-actions">
        <div className="rp-eval-switch" role="group" aria-label="评测版本">
          {versions.map(([v]) =>
            <button key={v} aria-pressed={selected === v} onClick={() => { setSelected(v); link(group, v, params().get('case') ?? undefined) }}>{v}</button>)}
        </div>
        <button className="rp-eval-icon" aria-expanded={help} onClick={() => setHelp(h => !h)}>
          <CircleHelp size={15} />指标说明</button>
        <a className="rp-eval-icon" href={resultsUrl} download="repopilot-results.json">
          <Download size={15} />原始数据</a>
      </div>
    </header>
    <div className="rp-eval-partition">
      <div className="rp-eval-switch" role="group" aria-label="评测题组">
        {groupKeys.map(key => <button key={key} aria-pressed={key === group}
          disabled={!partitions[key].length} onClick={() => { if (group !== key) { link(key, selected); setGroup(key) } }}>
          {groups[key]}<span aria-hidden="true">{partitions[key].length}</span>
        </button>)}
      </div>
      <p aria-live="polite">{groupNote(group)}</p>
    </div>
    {help && <div className="rp-eval-help">
      <p>自建题库，分数仅描述这些夹具。三种策略在独立副本中运行基线与修复后测试。</p>
      <p>Pass@1 和 Pass@3 分别统计首轮及最多三轮内通过整套测试的题目占比。单文件与单轮 AST 均只试一次。</p>
      <p>回归率按曾破坏基线通过项的题目计，含已回滚的尝试。合法率按通过补丁应用及编译检查的补丁计。</p>
      <p>节省率比较最后一轮模型片段与全部生产代码的估算 token 数，未含重试累计用量。平均轮次包含 0 轮题目。</p>
      <p>{STRATEGIES.join(' · ')}</p>
      <p>补充验收只复核原测试已通过的补丁，不改变 Pass@3。小样本的 Wilson 区间仅供参考，三组出题者可能来自同一模型家族。</p>
      <p><code>{data.generated_at} · 冻结提交 {data.freeze_commit}</code></p>
      <p><code>求解器 SHA-256 {data.solver_sha256}</code></p>
      <p><code>盲测 SHA-256 {data.blind_sha256}</code></p>
      <code>题库 SHA-256 {data.source_sha256}</code>
    </div>}
    <Headline data={data} group={group} version={selected} cases={cases} stats={experiment.metrics[full]} extra={extra} />
    <div className="rp-eval-charts">
      <Comparison experiment={experiment} />
      <Recovery versions={versions} selected={selected} />
    </div>
    <Cases key={group + route} group={group} cases={cases} version={selected} exp={experiment}
      onSelect={onSelect} matches={matches} extra={extra}>
      {matches && <LocationSummary matches={matches} exp={experiment} version={selected} />}
      {extra?.pools && (group === 'extension' || group === 'blind') && <PoolSummary pool={extra.pools[group]}/>}
      {extra && <Experiments extra={extra}/>}
      {group === 'blind' && extra?.model && <ModelStudy data={extra.model} harness={extra.harness}/>}
      {group === 'blind' && extra?.transfer && <TransferStudy data={extra.transfer} cohort={extra.harness?.quixbugs}/>}
    </Cases>
  </section>
}

export default function EvalView({ onSelect }: Props) {
  const [data, setData] = useState<Evaluation>()
  const [audit, setAudit] = useState<Localization>()
  const [extra, setExtra] = useState<Diagnostics>()
  const [failed, setFailed] = useState(false)
  const [refresh, setRefresh] = useState(0)
  useEffect(() => {
    let ignore = false
    loadData<Evaluation>('results').then(value => { if (!ignore) setData(value) })
      .catch(() => { if (!ignore) setFailed(true) })
    loadData<Diagnostics>('diagnostics').then(value => { if (!ignore) setExtra(value) })
      .catch(() => { if (!ignore) setExtra(undefined) })
    loadData<Localization>('localization').then(value => { if (!ignore) setAudit(value) })
      .catch(() => { if (!ignore) setAudit(undefined) })
    return () => { ignore = true }
  }, [refresh])
  if (!data) return <div role="status" className="rp-eval-empty">
    {failed ? <>无法读取评测结果。<button className="rp-eval-link" onClick={() => {
      setFailed(false); setRefresh(n => n + 1)
    }}>重新加载</button></> : '正在载入评测数据…'}
  </div>
  const paired = pairedDiagnostics(extra, data)
  return <Dashboard data={data} onSelect={onSelect} audit={audit} extra={paired} />
}
