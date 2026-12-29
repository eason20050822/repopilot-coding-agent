import { readFileSync } from 'node:fs'
import { createHash } from 'node:crypto'
import { expect, test } from '@playwright/test'
import { modelArms, type Diagnostics, type Evaluation } from '../src/evaluation'

const read = <T>(name:string): T => JSON.parse(readFileSync(new URL('../public/data/v3/'+name+'.json',import.meta.url), 'utf8'))
const data = read<Evaluation>('results')
const extra = read<Diagnostics>('diagnostics')

test('v3 回放的候选排序与真实计划一致，并可键盘退出', async ({page}) => {
  await page.setViewportSize({ width:320, height:750 })
  await page.goto('/#/repair')
  await expect(page.locator('.rp-selector span')).toHaveText('#034')
  await expect(page.getByLabel('算法版本')).toHaveValue('v3')
  const plans = read<{events:{node:string;data:{candidates?:{rule:string;target:string;sites:number;score:number}[]}}[]}>('runs-v3/034')
    .events.filter(e=>e.node==='PLAN_PATCH' && e.data.candidates)
  for (const round of [2,1]) {
    await page.getByRole('button',{name:'第 '+round+' 轮补丁'}).click()
    await page.getByRole('button',{name:'候选排序'}).click()
    const panel = page.getByRole('dialog',{name:'第 '+round+' 轮 · 候选排序'})
    const candidates = plans[round-1].data.candidates!
    await expect(panel.getByRole('listitem')).toHaveCount(candidates.length)
    for (const [index,row] of candidates.entries()) {
      const item = panel.getByRole('listitem').nth(index)
      for (const keyword of [row.rule,row.target,row.score+' 分',row.sites+' 处编辑']) {
        await expect(item).toContainText(keyword)
      }
    }
    expect(await page.evaluate(()=>document.documentElement.scrollWidth)).toBeLessThanOrEqual(321)
    await page.keyboard.press('Escape')
    await expect(panel).toHaveCount(0)
  }
})

test('逐题核对全部 45 份复盘，深链保留题号、版本及题组', async ({page}) => {
  await page.goto('/#/eval?group=extension&version=v2&case=026')
  const single = page.getByLabel('单题复盘')
  const panel = single.locator('details').filter({hasText:'逐题诊断'})
  await expect(panel.getByText(extra.reviews['026'].invariant,{exact:false})).toBeVisible()
  await page.getByRole('button',{name:'v3',exact:true}).click()
  await expect(page).toHaveURL(/group=extension&version=v3&case=026$/)
  for (const [key,title] of [['extension','旧新增题'],['blind','冻结后盲测']] as const) {
    await page.getByRole('button',{name:title,exact:true}).click()
    for (const id of data.splits[key]) {
      const row = extra.reviews[id]
      await page.locator('.rp-eval-case').filter({hasText:'#'+id}).click()
      await expect(single.locator('h3')).toContainText('#'+id)
      await expect(panel.locator('p')).toHaveText(['关键约束'+row.invariant,'v2'+row.v2,'v3'+row.v3,'额外验收'+row.check])
      await expect(page).toHaveURL(new RegExp('group='+key+'&version=v3&case='+id+'$'))
    }
  }
  await page.reload()
  await expect(single.locator('h3')).toContainText('#070')
  await expect(panel.locator('p').first()).toBeInViewport()
})

test('在 320 像素展开主实验、组件对照与四种模型协议',async({page})=>{
  await page.setViewportSize({width:320,height:740})
  await page.goto('/#/eval')
  const study=page.getByLabel('消融与稳健性')
  const model=page.getByLabel('本机模型补充实验')
  const headline=page.getByLabel('完整流程成绩')
  await expect(headline).toContainText('3 / 30')
  await expect(headline).toContainText('27 / 30 题')
  await expect(headline).toContainText('Wilson 95%')
  for (const section of [study,model]) await section.locator('summary').click()
  for (const item of [...extra.controls,...extra.variants]) await expect(study).toContainText(item.title)
  await expect(model.getByRole('table')).toBeVisible()
  const records=extra.model!.arms
  const study4 = extra.harness!.projects
  const v4 = study4.metrics
  const funnel = model.getByRole('table',{name:'模型生成方式对比'})
  await expect(funnel.locator('tbody tr')).toHaveCount(4)
  await expect(funnel.locator('tbody tr').last().locator('td')).toHaveText([
    v4.applied+'/'+v4.proposed, v4.compiled+'/'+v4.proposed, v4.tested+'/'+v4.total,
    v4.solved+'/'+v4.total, v4.accepted+'/'+v4.total])
  await expect(model).toContainText('预检通过 '+v4.ready+' 次')
  await expect(model).toContainText(v4.prompt_tokens.toLocaleString('en-US'))
  await expect(model).toContainText(v4.completion_tokens.toLocaleString('en-US'))
  for(const mode of modelArms) {
    const arm=records[mode], m=arm.metrics
    await model.getByRole('button',{name:arm.title,exact:true}).click()
    const row=model.locator('tbody tr').filter({hasText:arm.title})
    await expect(row.locator('td')).toHaveText([m.applied+'/'+m.proposed, m.compiled+'/'+m.proposed,
      arm.projects_applied+'/'+m.total, m.solved+'/'+m.total, arm.verified+'/'+m.total])
    await expect(model).toContainText('回滚 '+m.rollbacks+' 次')
    await expect(model).toContainText(m.prompt_tokens.toLocaleString('en-US'))
    await expect(model).toContainText(m.completion_tokens.toLocaleString('en-US'))
  }
  const detail=page.locator('.rp-model-example')
  await detail.locator('summary').click()
  const id = await page.getByLabel('单题复盘').locator('h3 span').innerText()
  await expect(detail).toContainText(study4.runs[id.slice(1)].note)
  for (const mode of modelArms) {
    const arm=records[mode]
    await detail.getByRole('button',{name:arm.title,exact:true}).click()
    for(const step of arm.runs[id.slice(1)].attempts) await expect(detail).toContainText(step.hash.slice(0,16))
  }
  expect(await page.evaluate(()=>document.documentElement.scrollWidth)).toBeLessThanOrEqual(321)
  await page.getByRole('button',{name:'旧新增题',exact:true}).click()
  await expect(model).toHaveCount(0)
  await expect(detail).toHaveCount(0)
})

test('按修复结果直达每组旧题并保留主指标分母', async ({page})=>{
  await page.goto('/#/eval?group=extension&version=v2')
  const bar = page.getByLabel('按修复结果查看题目')
  const list = page.getByLabel('逐题对比')
  for(const [label,ids] of [
    ['改到参考函数仍失败',['026','027','028','035','037','038','039']],
    ['命中但只改其他位置',['029','031','034','036','040']],
    ['未产生补丁',['030','032']],
    ['修复通过',['033']],
  ] as const){
    const button = bar.getByRole('button',{name:new RegExp(label)})
    await expect(button.locator('b')).toHaveText(String(ids.length))
    await button.click()
    await expect(list.locator('code')).toHaveText(ids.map(id=>'#'+id))
    await expect(page.getByLabel('完整流程成绩')).toContainText('1 / 15')
    await expect(page.getByLabel('完整流程结果')).toHaveValue(label)
    await expect(page.getByLabel('按题复盘列表')).toBeInViewport()
  }
  await bar.getByRole('button',{name:/改到参考函数仍失败/}).click()
  await list.locator('button').filter({hasText:'#028'}).click()
  await page.getByRole('button',{name:'v3',exact:true}).click()
  await expect(bar).toContainText('修复通过15')
  await expect(page.getByLabel('单题复盘').locator('h3')).toContainText('#028')
  await expect(page.getByLabel('完整流程结果')).toHaveValue('全部结果')
  await bar.getByRole('button',{name:'全部 15 题'}).click()
  await expect(list.locator('code')).toHaveCount(15)
})

test('独立检查可区分正式提案、未试候选和原测试漏检', async ({page})=>{
  await page.setViewportSize({width:320,height:760})
  await page.goto('/#/eval?group=blind&version=v3&case=061')
  const pool = page.getByLabel('候选补丁复核')
  const example = page.getByLabel('本题补丁复核')
  await expect(pool).toContainText('242 份不同补丁')
  await pool.locator('summary').click()
  await expect(pool).toContainText('另测的 172 份里有 1 份通过原测试')
  await example.locator('summary').click()
  await expect(example).toContainText('仅事后验证')
  await expect(example).toContainText('补充验收通过 0/2 项')
  await expect(example).toContainText('第 1 轮排名 4')
  const options = page.getByLabel('选择复核补丁')
  for (const [i,c] of extra.pools!.blind.runs['061'].entries()) {
    await options.selectOption(String(i))
    await expect(example).toContainText(c.sha256.slice(0,16))
    for (const t of c.failed) await expect(example).toContainText(t)
    const diff = await example.locator('code').textContent()
    expect(createHash('sha256').update(diff!).digest('hex')).toBe(c.sha256)
  }
  expect(await page.evaluate(()=>document.documentElement.scrollWidth)).toBeLessThanOrEqual(321)
  await page.getByRole('button',{name:'旧新增题',exact:true}).click()
  await expect(pool).toContainText('86 份不同补丁')
  await expect(pool).toContainText('另测的 52 份里有 0 份通过原测试')
  await page.locator('.rp-eval-case').filter({hasText:'#030'}).click()
  await example.locator('summary').click()
  await expect(example).toContainText('未生成可验证的补丁')
  await expect(options).toHaveCount(0)
})

test('外部项目与盲测独立，移动端可辨认未通过补充检查的项目',async({page})=>{
  await page.setViewportSize({width:320,height:740})
  await page.goto('/#/eval')
  const panel = page.getByLabel('跨来源复核')
  await panel.locator('summary').click()
  const summary = panel.getByRole('table',{name:'公开样本对比'})
  await expect(summary.locator('tbody tr').nth(2).locator('td')).toHaveText(['47','9','10/22','9/10'])
  const study = extra.harness!.quixbugs
  const m = study.metrics
  await expect(summary.locator('tbody tr').nth(3).locator('td')).toHaveText([
    String(m.proposed),String(m.first),m.solved+'/'+m.total,m.solved ? m.accepted+'/'+m.solved : '未触发'])
  const details = panel.getByRole('table',{name:'外部逐项结果'})
  await panel.getByRole('button',{name:'查看全部 22 个项目'}).click()
  await expect(details.locator('tbody tr')).toHaveCount(22)
  await expect(details.locator('tr').filter({hasText:'wrap'})).toContainText('验收失败')
  for (const [name,r] of Object.entries(study.runs)) {
    await panel.getByLabel('v4 逐题复盘').selectOption(name)
    await expect(panel).toContainText(r.note)
    const cells=details.locator('tbody tr').filter({has:page.getByRole('rowheader',{name,exact:true})}).locator('td')
    await expect(cells.last()).toHaveText(r.passed ? r.accepted ? '通过':'验收失败':'失败')
  }
  await expect(page.getByLabel('完整流程成绩')).toContainText('3 / 30')
  expect(await page.evaluate(()=>document.documentElement.scrollWidth)).toBeLessThanOrEqual(321)
  await panel.getByRole('button',{name:'收起全部 22 个项目'}).click()
  await expect(details).toHaveCount(0)
  await page.getByRole('button',{name:'旧新增题',exact:true}).click()
  await expect(panel).toHaveCount(0)
})

test('事后记录汇总与逐份结果不一致时仅隐藏对应面板',async({page})=>{
  const value = structuredClone(extra)
  value.pools!.blind.runs['043'].pop()
  value.transfer!.arms.body.accepted++
  await page.route('**/data/v3/diagnostics.json',route=>route.fulfill({json:value}))
  await page.goto('/#/eval')
  await expect(page.getByLabel('本机模型补充实验')).toHaveCount(1)
  for (const label of ['候选补丁复核','本题补丁复核','跨来源复核']) await expect(page.getByLabel(label)).toHaveCount(0)
  await expect(page.getByLabel('完整流程成绩')).toContainText('3 / 30')
})

for(const error of ['stale','missing','malformed','partial','bad-model']) {
  test('补充数据损坏不会把缺失记录记成零分 · '+error,async({page})=>{
    const value=structuredClone(extra)
    if (error==='stale') value.solver_sha256='stale'
    if (error==='missing') delete value.reviews['056']
    if (error==='partial') delete value.accepted.v3['043']
    if (error==='bad-model') value.model!.arms.body.metrics.proposed++
    const errors:string[]=[]
    page.on('pageerror',e=>errors.push(e.message))
    await page.route('**/data/v3/diagnostics.json',route=>route.fulfill({
      body:error==='malformed' ? '{"x"' : JSON.stringify(value),contentType:'application/json',
    }))
    await page.goto('/#/eval')
    await expect(page.locator('.rp-eval-case')).toHaveCount(30)
    await expect(page.getByLabel('完整流程成绩')).toContainText('3 / 30')
    await expect(page.getByLabel('消融与稳健性')).toHaveCount(error==='bad-model'?1:0)
    await expect(page.getByLabel('本机模型补充实验')).toHaveCount(0)
    await page.getByRole('button',{name:'精确数值'}).click()
    await expect(page.locator('.rp-eval-table')).toContainText('补丁总数')
    expect(errors).toEqual([])
  })
}
