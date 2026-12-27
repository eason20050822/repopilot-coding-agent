import { Bot, ChevronDown, ExternalLink } from 'lucide-react'
import { useState } from 'react'
import { remoteRepo } from './api'
import { modelArms, type ModelArm, type ModelData, type ModelStep } from './evaluation'

const formats: Record<ModelArm, string> = {
  native:'原引擎直接请求 Unified Diff，每次输出都交给严格补丁校验器。',
  function:'只接受一个完整函数，校验签名和装饰器后再计算行号及差异。',
  body:'后续单独冻结。约束 JSON 输出，由程序恢复函数头与缩进。也改变了提示和输入排版。',
}
const reasons: Record<string, string> = {
  'Truncated hunk':'补丁块行数不足', 'Source context mismatch':'原文上下文不符',
  'Expected --- and +++ headers':'文件头无效', 'Invalid hunk sizes or empty change':'补丁块大小异常或无改动',
  'Patched file is too large or unchanged':'文件过大或无改动',
  'Supply exactly one function':'未返回唯一函数', 'Invalid Python':'Python 语法无效',
  'Unchanged function':'函数未变化', 'invalid':'函数体或目标不符合约定', 'unchanged':'无可执行变更',
  'syntax':'无法解析或编译', 'pytest':'原测试未通过', 'timeout':'测试超时', 'compile':'编译失败',
}

function Selector({ data, value, select }: { data: ModelData; value: ModelArm; select: (v: ModelArm) => void }) {
  return <div className="rp-eval-switch rp-model-switch" role="group" aria-label="模型输出方式">
    {modelArms.map(key => <button key={key} aria-pressed={key === value}
      onClick={() => select(key)}>{data.arms[key].title}</button>)}
  </div>
}

export function ModelStudy({ data }: { data: ModelData }) {
  const [mode,setMode] = useState<ModelArm>('body')
  const arm = data.arms[mode]
  const stats = arm.metrics
  const calls = modelArms.reduce((total,m) => total + data.arms[m].metrics.proposed, 0)
  return <details className="rp-eval-locations rp-model" aria-label="本机模型补充实验">
    <summary><Bot size={16}/><strong>本机模型补充实验</strong>
      <span>Qwen2.5-Coder 7B · {calls} 次推理 · 单独计分</span><ChevronDown size={15}/>
    </summary>
    <p>在主实验结果已知后，使用同一批 {stats.total} 题做探索。首轮用户证据相同，最多三次回答。格式错误也计一轮。此区数据不参与上方成绩。</p>
    <div className="rp-model-body">
      <div>
        <table aria-label="模型生成方式对比">
          <thead><tr><th>输出</th><th>回答</th><th>应用</th><th>回滚</th><th>通过题</th></tr></thead>
          <tbody>{modelArms.map(key => {
            const m = data.arms[key].metrics
            return <tr key={key} data-selected={key===mode}>
              <th>{data.arms[key].title}</th>
              <td>{m.proposed}</td><td>{m.applied}</td><td>{m.rollbacks}</td><td>{m.solved}/{m.total}</td>
            </tr>
          })}</tbody>
        </table>
        <p>应用和回滚按补丁计，包含重复提案。通过按原始测试全过的项目计。进入执行的项目少时，低回归率也可能来自大量格式拦截。</p>
      </div>
      <div>
        <Selector data={data} value={mode} select={setMode}/>
        <p>{formats[mode]}</p>
        <div className="rp-model-reasons" aria-live="polite">
          {Object.entries(arm.blocked).map(([name,count]) =>
            <span key={name}>{reasons[name] || name} <b>{count}</b></span>)}
        </div>
        <p>通过编译 {stats.compiled} 次，{arm.projects_applied} 题实际应用过补丁，{stats.regressions} 题曾回归。
          {stats.solved > 0 ? '额外验收通过 ' + arm.verified + '/' + stats.solved + '。' : '无成功补丁可追加验收。'}
          输入 {stats.prompt_tokens.toLocaleString('en-US')}、输出 {stats.completion_tokens.toLocaleString('en-US')} token。</p>
      </div>
    </div>
    <div className="rp-study-links">
      <a href={remoteRepo + '/blob/main/docs/LOCAL_MODEL_RESULTS.md'} target="_blank" rel="noreferrer">实验报告 <ExternalLink size={12}/></a>
      <a href={remoteRepo + '/blob/main/backend/benchmark/experiments/loopback.json'} target="_blank" rel="noreferrer">前两组记录 <ExternalLink size={12}/></a>
      <a href={remoteRepo + '/blob/main/backend/benchmark/experiments/structured.json'} target="_blank" rel="noreferrer">结构化记录 <ExternalLink size={12}/></a>
    </div>
  </details>
}

const status: Record<ModelStep['state'], string> = { blocked: '拦截', rolled_back: '回滚', passed: '通过' }

export function ModelExample({ data, id }: { data: ModelData; id: string }) {
  const [mode,setMode] = useState<ModelArm>('body')
  const row = data.arms[mode].runs[id]
  if (!row) return null
  return <details className="rp-study-review rp-model-example">
    <summary>本题模型对照 · 另计</summary>
    <Selector data={data} value={mode} select={setMode}/>
    {row.attempts.map((step,i) => <div key={i}>
      <p>第 {i+1} 轮 · {status[step.state]} {reasons[step.reason] || step.reason}
        {step.regressions > 0 && ' · 回归 ' + step.regressions + ' 项'}</p>
      {step.diff && <code>{step.diff}</code>}
      <small title={step.hash}>SHA-256 {step.hash.slice(0,16)}…</small>
    </div>)}
    {row.accepted !== null && <p>补充验收{row.accepted ? '通过' : '未通过'}</p>}
  </details>
}
