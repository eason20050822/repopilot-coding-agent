import { ArrowLeftRight, ChevronDown, ExternalLink, ListFilter } from 'lucide-react'
import { useState } from 'react'
import { remoteRepo } from './api'
import { methods, type Candidate, type Pool, type Pools, type Transfer } from './evidence'
import type { Cohort } from './harness'

const outcome:Record<Candidate['status'],string> = {
  passed: '原测试通过', failed: '原测试失败', collection: '收集错误', timeout: '超时',
}
const name = {v2:'v2', v3:'v3', body:'结构化模型'}

export function PoolSummary({pool}:{pool:Pool}) {
  const other = Object.values(pool.runs).flat().filter(r=>!r.tried)
  const additional = other.filter(r=>r.status==='passed').length
  const validated = other.filter(r=>r.extra?.failed===0).length
  return <details className="rp-eval-locations rp-pool" aria-label="候选补丁复核">
    <summary><ListFilter size={16}/><strong>候选补丁复核</strong>
      <span>{pool.version} · {pool.total} 份不同补丁 · 额外验证 {other.length} 份，{validated} 份通过两组测试</span>
      <ChevronDown size={15}/>
    </summary>
    <dl>
      <div><dt>原流程试过</dt><dd>{pool.tried} / {pool.total}</dd></div>
      <div><dt>通过原测试</dt><dd>{pool.original} / {pool.total}</dd></div>
      <div><dt>也通过验收</dt><dd>{pool.accepted} / {pool.total}</dd></div>
      <div><dt>超时 / 收集错误</dt><dd>{pool.timeout} / {pool.collection}</dd></div>
    </dl>
    <p>固定 {pool.version} 正式流程检索过的代码，逐份验证其余候选。另测的 {other.length} 份里有 {additional} 份通过原测试，
      {validated} 份同时通过补充验收。{pool.version==='v2' ?
        '旧题只有 #033 的提交顺序修改成功。单靠重排这批候选无法提高成绩。' :
        '另测的 #061 候选把间距从长度中减掉，通过原测试，却没通过两项补充验收。'}
    </p>
    <p>{pool.version==='v3' && '每轮只统计前 64 个计划中可生成的补丁和正式试过的组合。'}
      这是评测结束后的检查，未改变三轮成绩。下方逐题复盘可查看每份补丁及其排名。</p>
    <div className="rp-study-links">
      <a href={remoteRepo+'/blob/main/backend/benchmark/experiments/'+pool.archive} target="_blank" rel="noreferrer">逐份测试记录 <ExternalLink size={12}/></a>
    </div>
  </details>
}

export function CandidateReview({pools,id}:{pools:Pools;id:string}) {
  const pool = pools.extension.runs[id] ? pools.extension : pools.blind
  const rows = pool.runs[id]
  const [index,setIndex] = useState(()=>Math.max(0,rows?.findIndex(r=>r.status==='passed') ?? 0))
  if (!rows) return null
  const choice = rows[index]
  return <details className="rp-candidate" aria-label="本题补丁复核">
    <summary>{pool.version} 候选复核 · {rows.length} 份补丁，额外验证 {rows.filter(r=>!r.tried).length} 份</summary>
    {choice ? <>
      <select aria-label="选择复核补丁" value={index} onChange={e=>setIndex(Number(e.target.value))}>
        {rows.map((r,i)=><option key={r.sha256} value={i}>
          {i+1} · {r.tried?'已试':'另测'} · {outcome[r.status]} · {r.rule}
        </option>)}
      </select>
      <div aria-live="polite">
        <p><b>{choice.target}</b> · {choice.rule}</p>
        <p>{choice.ranks.length ? choice.ranks.map(([t,k,score])=>'第 '+t+' 轮排名 '+k+'（'+score+' 分）').join(' / ') :
          '根据此前的有效进展合并，未列入单独候选的排序。'}</p>
        <p>{choice.tried ? '原流程试过' : '仅事后验证'} · {outcome[choice.status]} · 通过 {choice.passed} 项 · 原通过项缺失 {choice.regressions} 项</p>
        {choice.extra && <p className={choice.extra.failed?'rp-eval-failed':'rp-eval-success'}>
          补充验收通过 {choice.extra.tests-choice.extra.failed}/{choice.extra.tests} 项
        </p>}
        <code className="rp-audit-diff">{choice.diff.split('\n').map((line,i,lines)=>
          <span key={i} data-sign={line.charAt(0)}>{line}{i<lines.length-1?'\n':''}</span>)}</code>
        {choice.failed.length > 0 && <div className="rp-audit-failures">
          {choice.failed.map(test=><span key={test}>{test}</span>)}
        </div>}
        <small title={choice.sha256}>SHA-256 {choice.sha256.slice(0,16)}…</small>
      </div>
    </> : <p>该版本在这些检索结果上未生成可验证的补丁。</p>}
    <p>此处按内容去重，额外检查不计入正式成绩。</p>
  </details>
}

function TransferReview({cohort}:{cohort:Cohort}) {
  const ids = Object.keys(cohort.runs)
  const [id, setId] = useState(() => {
    const program = new URLSearchParams(location.hash.split('?')[1]).get('program')
    return program && ids.includes(program) ? program : ids.find(k => cohort.runs[k].accepted === false) ?? ids[0]
  })
  const run = cohort.runs[id]
  return <div className="rp-transfer-readout">
    <label>v4 逐题复盘
      <select value={id} onChange={e => {
        const program = e.target.value
        setId(program)
        const query = new URLSearchParams(location.hash.split('?')[1])
        if (query.get('study') === 'quixbugs') {
          query.set('program',program)
          history.replaceState(null,'','#/eval?'+query)
        }
      }}>
        {ids.map(k => <option key={k} value={k}>{k}</option>)}
      </select>
    </label>
    <p aria-live="polite">{run.attempts.length} 轮 · {run.passed ? run.accepted ? '补验通过' : '补验失败' : '原测试未通过'} · {run.note}</p>
  </div>
}

export function TransferStudy({data, cohort}:{data:Transfer; cohort?:Cohort}) {
  const [expanded,setExpanded] = useState(false)
  const metric = cohort?.metrics
  const active = data.counts.failed+data.counts.passed
  return <details className="rp-eval-locations rp-model rp-transfer" aria-label="跨来源复核">
    <summary><ArrowLeftRight size={16}/><strong>跨来源复核</strong>
      <span>QuixBugs · {data.arms.v3.total} 个公开程序{metric && ' · v4 修通 ' + metric.solved + '/' + metric.total} · 不计入盲测</span><ChevronDown size={15}/>
    </summary>
    <p>仅选取官方 JSON 表中每行都有列表或字符串输入的程序。每组基线执行 {active} 项，沿用上游默认跳过 {data.counts.skipped} 项。
      模型可能见过这些公开程序。此处均为该子集的独立结果。</p>
    <div className="rp-model-body">
      <div>
        <table aria-label="公开样本对比">
          <thead><tr><th>方法</th><th>提案</th><th>首轮</th><th>三轮内</th><th>追加验收</th></tr></thead>
          <tbody>{methods.map(k=>{
            const m = data.arms[k]
            return <tr key={k}><th>{name[k]}</th><td>{m.proposed}</td><td>{m.first}</td>
              <td>{m.solved}/{m.total}</td><td>{m.accepted}/{m.solved}</td></tr>
          })}
          {metric && <tr data-selected="true"><th>v4 行级</th><td>{metric.proposed}</td><td>{metric.first}</td>
            <td>{metric.solved}/{metric.total}</td><td>{metric.solved ? metric.accepted+'/'+metric.solved : '未触发'}</td></tr>}
          </tbody>
        </table>
      </div>
      <div>
        <p>v3 少通过一道二分查找。正确的循环边界补丁三轮分别排第 9、10、10 位。结构化模型通过的 wrap 仍可能在行首空格处循环，因此追加验收失败。</p>
        {metric && <p>v4 有 {metric.compiled} 次通过编译，{metric.tested} 个项目进入测试。追加验收一列只以胜出补丁为分母。按全部程序计，v4 同时通过原测与补验 {metric.accepted}/{metric.total}。</p>}
        <button className="rp-eval-link" aria-expanded={expanded} aria-controls="external-rows" onClick={()=>setExpanded(!expanded)}>
          {expanded?'收起':'查看'}全部 {Object.keys(data.runs).length} 个项目
        </button>
      </div>
    </div>
    {cohort && <TransferReview cohort={cohort} />}
    <div id="external-rows" hidden={!expanded}>
      <table aria-label="外部逐项结果">
        <thead><tr><th>项目</th><th>执行</th>{methods.map(k=><th key={k}>{k === 'body' ? '函数体' : name[k]}</th>)}{cohort && <th>v4</th>}</tr></thead>
        <tbody>{Object.entries(data.runs).map(([project,row])=>{
          const latest = cohort?.runs[project]
          return <tr key={project}>
          <th>{project}</th><td>{row.active}</td>
          {methods.map(k=><td key={k} data-state={row[k].passed ? row[k].accepted?'ok':'miss':undefined}>
            {row[k].passed ? row[k].accepted?'通过':'验收失败' : row[k].attempts?'失败':'无候选'}
          </td>)}
          {latest && <td data-state={latest.passed ? latest.accepted ? 'ok' : 'miss' : undefined}>
            {latest.passed ? latest.accepted ? '通过' : '验收失败' : '失败'}
          </td>}
        </tr>})}</tbody>
      </table>
    </div>
    <div className="rp-study-links">
      <a href={remoteRepo+'/blob/main/docs/TRANSFER_RESULTS.md'} target="_blank" rel="noreferrer">复核记录 <ExternalLink size={12}/></a>
      <a href={'https://github.com/jkoppel/QuixBugs/tree/'+data.commit} target="_blank" rel="noreferrer">上游项目 <ExternalLink size={12}/></a>
    </div>
  </details>
}
