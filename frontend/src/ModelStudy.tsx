import { Bot, ChevronDown, ExternalLink } from 'lucide-react'
import { useId, useState } from 'react'
import { remoteRepo } from './api'
import { modelArms, type ModelArm, type ModelData, type ModelStep } from './evaluation'
import type { Harness } from './harness'
import './model-study.css'

type Mode = ModelArm | 'v4'
type Props = { data: ModelData; harness?: Harness }

const formats: Record<Mode, string> = {
  native:'原引擎直接请求 Unified Diff，每次输出都交给严格补丁校验器。',
  function:'只接受一个完整函数，校验签名和装饰器后再计算行号及差异。',
  body:'约束 JSON 输出，由程序恢复函数头与缩进。与前两组共享首轮检索证据。',
  v4:'按原文行号替换一至两段。预检语法、导入与作用域，回滚后优先反馈新回归和观测值。',
}
const short: Record<Mode, string> = { native:'Diff', function:'单函数', body:'函数体', v4:'v4' }
const reasons: Record<string, string> = {
  'Truncated hunk':'补丁块行数不足', 'Source context mismatch':'原文上下文不符',
  'Expected --- and +++ headers':'文件头无效', 'Invalid hunk sizes or empty change':'补丁块大小异常或无改动',
  'Patched file is too large or unchanged':'文件过大或无改动',
  'Supply exactly one function':'未返回唯一函数', 'Invalid Python':'Python 语法无效',
  'Unchanged function':'函数未变化', invalid:'多写同名定义', unchanged:'无可执行变更',
  syntax:'语法或缩进', pytest:'原测试仍失败', timeout:'测试超时', compile:'编译失败',
  range:'无效行号', undefined:'未定义名称', overlap:'区间重叠', shape:'格式异常', scope:'越界改动',
  wrapper:'函数签名冲突', policy:'静态限制', size:'超出长度', indent:'缩进', import:'导入',
  review:'审阅拒绝', application:'无法应用', snapshot:'原文不符', regression:'引入回归',
}
const title = (k: Mode, data: ModelData) => k === 'v4' ? 'v4 行级编辑' : data.arms[k].title
const modes = (h?: Harness): Mode[] => h ? [...modelArms, 'v4'] : [...modelArms]
const number = (v: number) => v.toLocaleString('en-US')

function Selector({ data, harness, value, select }: Props & { value: Mode; select: (v: Mode) => void }) {
  return <div className="rp-eval-switch rp-model-switch" role="group" aria-label="模型输出方式">
    {modes(harness).map(key => <button key={key} aria-pressed={key === value}
      onClick={() => select(key)}>{title(key, data)}</button>)}
  </div>
}

function Ratio({ value, total }: { value: number; total: number }) {
  const percent = (value * 100 / total).toFixed(1) + '%'
  return <td title={percent}>
    {value}<span>/{total}</span>
    <i aria-hidden="true"><i style={{ width:percent }}/></i>
  </td>
}

function compare({data,harness}: Props, key: Mode) {
  if (key === 'v4') {
    const { runs, metrics } = harness!.projects
    const blocked: Record<string, number> = {}
    for (const r of Object.values(runs)) {
      for (const a of r.attempts) if (!a.applied) blocked[a.reason] = (blocked[a.reason] || 0) + 1
    }
    return { ...metrics, blocked }
  }
  const arm = data.arms[key]
  return { ...arm.metrics, tested:arm.projects_applied, accepted:arm.verified, blocked:arm.blocked }
}

export function ModelStudy({ data, harness }: Props) {
  const [choice, setChoice] = useState<Mode>('v4')
  const mode = !harness && choice === 'v4' ? 'body' : choice
  const stats = compare({data,harness}, mode)
  const original = modelArms.reduce((n,k) => n + data.arms[k].metrics.proposed, 0)
  const latest = harness?.projects.metrics
  const history = harness?.history
  const example = harness && Object.keys(harness.projects.runs).find(id => harness.projects.runs[id].accepted)
    || (harness && Object.keys(harness.projects.runs).find(id =>
      harness.projects.runs[id].attempts.some(a => a.fixed && !a.regressions)))
  const calls = original + (latest?.proposed ?? 0)
  return <details className="rp-eval-locations rp-model rp-model-study" aria-label="本机模型补充实验">
    <summary><Bot size={16}/><strong>本机模型补充实验</strong>
      <span>Qwen2.5-Coder 7B · {calls} 次推理 · {latest
        ? 'v4 编译 ' + latest.compiled + '/' + latest.proposed + ' · 修通 ' + latest.solved + '/' + latest.total
        : '前三组记录'} · 单独计分</span><ChevronDown size={15}/>
    </summary>
    <p>同一份 Q4_K_M 权重，在已公布的 {stats.total} 道盲测题上复测。每题最多三次回答，首过即停。格式错误也计一轮，结果不并入主实验。</p>
    {!harness && <p>v4 记录缺失或未通过核对，暂仅展示前三组。</p>}
    <div className="rp-model-funnel">
      <div>
        <table aria-label="模型生成方式对比">
          <thead>
          <tr className="rp-funnel-groups">
            <th scope="col">7B · Q4</th>
            <th scope="colgroup" colSpan={2}>按回答计</th>
            <th scope="colgroup" colSpan={3}>按项目计</th>
          </tr>
          <tr>
            <th scope="col">输出方式</th>
            <th scope="col"><span className="rp-wide">有效输出</span><span className="rp-compact">应用</span></th>
            <th scope="col">编译<span className="rp-wide">通过</span></th>
            <th scope="col"><span className="rp-wide">进入</span>测试</th>
            <th scope="col"><span className="rp-wide">原测</span>修通</th>
            <th scope="col"><span className="rp-wide">含补验</span><span className="rp-compact">补验</span></th>
          </tr></thead>
          <tbody>{modes(harness).map(k => {
            const m = compare({data,harness}, k)
            return <tr key={k} data-selected={k === mode}>
              <th scope="row"><button onClick={() => setChoice(k)} aria-label={title(k,data)} aria-pressed={mode === k}>
                <span className="rp-wide">{title(k,data)}</span><span className="rp-compact">{short[k]}</span>
              </button></th>
              <Ratio value={m.applied} total={m.proposed}/>
              <Ratio value={m.compiled} total={m.proposed}/>
              <Ratio value={m.tested} total={m.total}/>
              <Ratio value={m.solved} total={m.total}/>
              <Ratio value={m.accepted} total={m.total}/>
            </tr>
          })}</tbody>
        </table>
        <p>有效指补丁确实应用。进入测试只统计运行过候选补丁的项目。末列要求同时通过原测试与补验，分母仍为全部项目。</p>
      </div>
      <section aria-label="协议明细" aria-live="polite">
        <h4>{title(mode,data)}<span>{stats.proposed} 次回答</span></h4>
        <p>{formats[mode]}</p>
        {mode === 'v4' && latest && <p>解码 {latest.decoded} 次，预检通过 {latest.ready} 次，其中 {latest.pairs} 次改两段。同题重复补丁 {latest.duplicate} 次。</p>}
        {mode === 'body' && history && <p>{history.top_three.nested_definition} 次 invalid 都多写了一层同名定义。可编译提案中有 {history.regression_proposals} 次引入回归。</p>}
        <div className="rp-model-reasons" aria-label="未应用原因">
          {Object.entries(stats.blocked).sort((a,b) => b[1]-a[1]).map(([name,count]) =>
            <span key={name}>{reasons[name] || name} <b>{count}</b></span>)}
        </div>
        <p>回滚 {stats.rollbacks} 次，{stats.regressions} 题曾回归。{stats.solved
          ? '胜出补丁中 ' + stats.accepted + '/' + stats.solved + ' 通过补验。' : '无胜出补丁可追加验收。'}</p>
        <p>输入 {number(stats.prompt_tokens)} · 输出 {number(stats.completion_tokens)} token</p>
      </section>
    </div>
    {harness && <p>前三组共 {original} 次推理，共享首轮检索证据。v4 改用带行号的小仓源码，同时改变反馈和输出，不能单独归因。点选协议查看明细，逐轮补丁见下方单题复盘。</p>}
    <div className="rp-study-links">
      {example && <a href={'#/eval?study=v4&case='+example}>查看 #{example} 逐轮补丁</a>}
      <a href={remoteRepo + '/blob/main/docs/LOCAL_MODEL_RESULTS.md'} target="_blank" rel="noreferrer">实验报告 <ExternalLink size={12}/></a>
      {harness && <>
        <a href={remoteRepo + '/blob/' + harness.protocol_commit + '/docs/V4_HARNESS_PROTOCOL.md'} target="_blank" rel="noreferrer">v4 冻结协议 <ExternalLink size={12}/></a>
        <a href={remoteRepo + '/blob/main/backend/benchmark/experiments/v4_harness.json'} target="_blank" rel="noreferrer">v4 完整回执 <ExternalLink size={12}/></a>
      </>}
      <a href={remoteRepo + '/blob/main/backend/benchmark/experiments/loopback.json'} target="_blank" rel="noreferrer">前两组记录 <ExternalLink size={12}/></a>
      <a href={remoteRepo + '/blob/main/backend/benchmark/experiments/structured.json'} target="_blank" rel="noreferrer">结构化记录 <ExternalLink size={12}/></a>
    </div>
  </details>
}

const status: Record<ModelStep['state'], string> = { blocked: '拦截', rolled_back: '回滚', passed: '通过' }

const actions: Record<string, string> = {
  outer_fence:'去 JSON 围栏', code_fence:'去代码围栏', split_lines:'拆分行',
  line_labels:'去行号', matching_def:'去同签名函数头', reindent:'对齐缩进', indent_one_child:'修复子句缩进',
}

function Receipt({ turn, ordinal, last }: {
  turn: Harness['projects']['runs'][string]['attempts'][number]
  ordinal: number
  last: boolean
}) {
  const [show,setShow] = useState(false)
  const id = useId()
  return <div className="rp-receipt">
    <button aria-expanded={show} aria-controls={id} onClick={() => setShow(!show)}>
      {show ? '收起' : '查看'}第 {ordinal} 轮原答与处理记录 <ChevronDown size={12}/>
    </button>
    <div id={id} hidden={!show}>
      <strong>模型原答</strong>
      <pre>{turn.answer || '空回答'}</pre>
      <p>清洗 · {turn.cleaning.length
        ? [...new Set(turn.cleaning)].map(key => actions[key] ?? key).join('、') : '未触发'}
        {turn.ready && ' · ' + turn.edits + ' 段替换'}</p>
      {turn.feedback && <>
        <strong>{last ? '失败摘要 · 未再请求' : '传入下一轮的反馈'}</strong>
        <pre>{turn.feedback}</pre>
      </>}
    </div>
  </div>
}

export function ModelExample({ data, harness, id }: Props & { id: string }) {
  const [choice, setChoice] = useState<Mode>('v4')
  const mode = !harness && choice === 'v4' ? 'body' : choice
  const row = mode === 'v4' ? harness?.projects.runs[id] : data.arms[mode].runs[id]
  if (!row) return null
  return <details className="rp-study-review rp-model-example">
    <summary>本题模型对照 · 另计</summary>
    <Selector data={data} harness={harness} value={mode} select={setChoice}/>
    {mode === 'v4' && <p>{harness?.projects.runs[id].note}</p>}
    {row.attempts.map((step,i) => <div key={i}>
      <p>第 {i+1} 轮 · {status[step.state]} {reasons[step.reason] || step.reason}
        {'fixed' in step && step.compiled && ' · 修复原失败项 ' + step.fixed}
        {step.regressions > 0 && ' · 回归 ' + step.regressions + ' 项'}
        {'duplicate' in step && step.duplicate && ' · 重复补丁'}</p>
      {step.diff && <code className="rp-audit-diff">{step.diff.split('\n').map((s,j,lines) =>
        <span key={j} data-sign={s.charAt(0)}>{s}{j < lines.length-1 ? '\n' : ''}</span>)}</code>}
      {step.hash && <small title={step.hash}>SHA-256 {step.hash.slice(0,16)}…</small>}
      {'usage' in step && <small>输入 {step.usage.prompt_tokens} · 输出 {step.usage.completion_tokens} token · {(step.elapsed/1000).toFixed(2)} 秒</small>}
      {'usage' in step && <Receipt turn={step} ordinal={i+1} last={i+1 === row.attempts.length}/>}
    </div>)}
    {row.accepted !== null && <p>补充验收{row.accepted ? '通过' : '未通过'}</p>}
  </details>
}
