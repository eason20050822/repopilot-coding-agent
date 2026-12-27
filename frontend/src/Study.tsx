import { ChevronDown, FlaskConical, ExternalLink } from 'lucide-react'
import { remoteRepo } from './api'
import type { Diagnostics, Evaluation, Metrics } from './evaluation'
import type { CaseInfo, Version } from './types'
import './study.css'

export const groups = {
  blind: '冻结后盲测', local: '局部缺陷', combined: '组合行为',
  extension: '旧新增题', foundation: '首批题', development: '开发集', all: '全部',
}
export type Group = keyof typeof groups
export const groupKeys = Object.keys(groups) as Group[]
export const partition = (data: Evaluation): Record<Group, CaseInfo[]> => {
  const select = (keys: string[]) => data.cases.filter(c => keys.includes(c.id))
  const { foundation, extension, blind } = data.splits
  return {
    blind: select(blind),
    local: select(blind.filter((_, index) => index % 2 === 0)),
    combined: select(blind.filter((_, index) => index % 2 === 1)),
    extension: select(extension), foundation: select(foundation),
    development: select([...foundation, ...extension]), all: data.cases,
  }
}
export function groupNote(group: Group) {
  switch (group) {
    case 'blind': return '先冻结算法，再由三个隔离上下文出题。此组是 v3 泛化的主指标。'
    case 'local': return '新盲测的一半，按出题约定，缺陷集中在一个语义点。'
    case 'combined': return '新盲测的另一半，每题至少有两个相互影响的约束。'
    case 'extension': return '这批题在 v2 冻结后编写。v3 开发时已看过全部失败记录。'
    case 'foundation': return '早期开发与调试用题，只能衡量已见样本的表现。'
    case 'development': return '首批与旧新增题共同构成 v3 开发集。'
    case 'all': return '混合开发集与冻结后盲测，分数仅供汇总。'
  }
}

export function Headline({ data, group, version, cases, stats, extra }: {
  data: Evaluation; group: Group; version: Version; cases: CaseInfo[]; stats: Metrics; extra?: Diagnostics
}) {
  const ids = cases.map(c => c.id)
  const passed = (id: string, v: Version) => data.versions[v].runs[id]['RepoPilot-Full'].status === 'passed'
  const gained = ids.filter(id => passed(id, 'v3') && !passed(id, 'v2')).length
  const lost = ids.filter(id => passed(id, 'v2') && !passed(id, 'v3')).length
  const both = ids.filter(id => passed(id, 'v2') && passed(id, 'v3')).length
  const audit = ids.map(id => extra?.accepted[version][id]).filter(v => v !== undefined)
  const interval = group === 'blind' ? extra?.intervals[version] : undefined
  const passedAudit = audit.filter(a => a.failed === 0).length
  return <div className="rp-study-head" aria-live="polite" aria-label="完整流程成绩">
    <div>
      <span>{version} 完整流程 · Pass@3</span>
      <strong>{stats.solved} <small>/ {stats.total}</small> <em>{stats.pass3}%</em></strong>
      <p>{interval ? 'Wilson 95% 区间 ' + interval.join('% – ') + '%' : '首轮通过 ' + stats.solved_first + ' 题'}</p>
    </div>
    <div>
      <span>v2 → v3 · 同题比较</span>
      <strong>+{gained} <small>新增</small>　−{lost} <small>失去</small></strong>
      <p>共同通过 {both} 题，均未通过 {ids.length - gained - lost - both} 题</p>
    </div>
    <div>
      <span>曾破坏通过项</span>
      <strong>{stats.regressions} <small>/ {stats.total} 题</small></strong>
      <p>含回滚后修复的项目</p>
    </div>
    <div>
      <span>通过补充验收</span>
      <strong>{extra ? passedAudit : '—'} <small>/ {extra ? audit.length : '—'} 题</small></strong>
      <p>{!extra ? '等待独立检查数据' : !audit.length ? '本组无成功补丁可检验' :
        '仅复核成功补丁，共 ' + audit.reduce((n, r) => n + r.tests, 0) + ' 项检查'}</p>
    </div>
  </div>
}

export function Experiments({ extra }: { extra: Diagnostics }) {
  return <details className="rp-eval-locations rp-study" aria-label="消融与稳健性">
    <summary><FlaskConical size={16}/><strong>消融与稳健性</strong>
      <span>固定预算 · {extra.controls.length} 组组件对照 · {extra.variants.length} 组输入变体</span><ChevronDown size={15}/>
    </summary>
    <div className="rp-study-tables">
      <div>
        <h4>组件消融 · 通过题数</h4>
        <table><thead><tr><th>完整流程</th><th>首批 25</th><th>旧增 15</th><th>盲测 30</th><th>盲测回归</th></tr></thead>
          <tbody>{extra.controls.map(row => <tr key={row.title}>
            <th>{row.title}</th><td>{row.foundation}</td><td>{row.extension}</td><td>{row.blind}</td><td>{row.regressions}</td>
          </tr>)}</tbody></table>
        <p>移除静态摘要和换回 v2 候选逻辑都失去 #043、#056。移除行覆盖未改变最终通过数，但减少了曾回归的项目。差值不能相加。</p>
      </div>
      <div>
        <h4>输入变体 · 同一批 40 道开发题</h4>
        <table><thead><tr><th>变体</th><th>首轮</th><th>三轮内</th><th>曾回归</th></tr></thead>
          <tbody>{extra.variants.map(row => <tr key={row.title}>
            <th>{row.title}</th><td>{row.first}</td><td>{row.solved}</td><td>{row.regressions}</td>
          </tr>)}</tbody></table>
        <p>改名涉及文件、顶层类与函数、测试函数，保留局部变量和方法名。各行按题计数，不能增加盲测样本量。</p>
      </div>
    </div>
    <p>独立出题时仍有相近机制。按 {Object.keys(extra.families).length} 种机制等权，盲测通过率为
      v1 {extra.family_rates.v1}%、v2 {extra.family_rates.v2}%、v3 {extra.family_rates.v3}%。上方主指标仍按项目等权。</p>
    <div className="rp-study-links">
      <a href={remoteRepo + '/blob/v3-solver-freeze/docs/V3_PROTOCOL.md'} target="_blank" rel="noreferrer">冻结协议 <ExternalLink size={12}/></a>
      <a href={remoteRepo + '/tree/v3-blind-seal/backend/benchmark/blind_repos'} target="_blank" rel="noreferrer">封存题库 <ExternalLink size={12}/></a>
      <a href={remoteRepo + '/blob/main/docs/V3_REPORT.md'} target="_blank" rel="noreferrer">评测与逐题分析 <ExternalLink size={12}/></a>
    </div>
  </details>
}

export function CaseReview({ id, version, extra }: { id: string; version: Version; extra: Diagnostics }) {
  const review = extra.reviews[id]
  const result = extra.accepted[version][id]
  return <>
    {review && <details className="rp-study-review">
      <summary>逐题诊断 · v2 与 v3 的差异</summary>
      <p><b>关键约束</b>{review.invariant}</p>
      <p><b>v2</b>{review.v2}</p>
      <p><b>v3</b>{review.v3}</p>
      <p><b>额外验收</b>{review.check}</p>
    </details>}
    {result && <div className={result.failed ? 'rp-eval-failed' : 'rp-eval-success'}>
      补充验收通过 {result.tests - result.failed}/{result.tests} 项 · 修改前 {result.before} 项失败
    </div>}
  </>
}
