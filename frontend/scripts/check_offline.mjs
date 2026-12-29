/** Verify a standalone file in an offline browser, without a preview server. */
import assert from 'node:assert/strict'
import { readFile } from 'node:fs/promises'
import { pathToFileURL } from 'node:url'
import { chromium, firefox, webkit, expect } from '@playwright/test'

const engine = process.argv[2] ?? 'chromium'
const engines = { chromium, firefox, webkit }
assert(Object.hasOwn(engines, engine))
const url = pathToFileURL('standalone/RepoPilot.html').href
const browser = await engines[engine].launch({headless:true})
const problems = []
try {
  const page = await browser.newPage({offline:true,locale:'zh-CN',viewport:{width:390,height:844}})
  page.on('response', r => { if (r.status() >= 400) problems.push(r.url()) })
  page.on('request', r => {
    if (!r.url().startsWith(url) && !r.url().startsWith('blob:') && !r.url().startsWith('data:'))
      problems.push(r.url())
  })
  page.on('pageerror',e=>problems.push(e.message))
  page.on('console',m=>{if(m.type()==='error') problems.push(m.text())})
  const button = name => page.getByRole('button',{name,exact:true})
  await page.goto(url + '#/repair?case=021&version=v2')
  await expect(page.locator('.rp-outcome')).toHaveText('修复通过')
  await expect(page.locator('.rp-selector span')).toHaveText('#021')
  assert(await page.locator('.rp-brand img').evaluate(img=>img.naturalWidth>0))
  const records = await page.locator('script[type="application/json"]').evaluateAll(tags =>
    Object.fromEntries(tags.map(tag=>[tag.id.slice('rp-data-'.length),JSON.parse(tag.textContent)])))
  assert(records.licenses.includes('Licenses'))
  delete records.licenses
  assert.equal(Object.keys(records).length, 3 * records.cases.length + 5)
  for (const [name, value] of Object.entries(records)) {
    assert.deepEqual(value,JSON.parse(await readFile('public/data/'+(name === 'tools' ? '' : 'v3/')+name+'.json','utf8')),name)
  }
  await button('连接设置').click()
  await expect(page.getByRole('dialog')).toContainText('单文件演示')
  await expect(button('检测服务')).toHaveCount(0)
  await page.keyboard.press('Escape')
  await page.getByRole('switch').click()
  await page.getByLabel('回放速度').selectOption('4')
  await button('回放修复').click()
  for (const n of [1,2]) {
    await expect(page.getByRole('group',{name:'第 '+n+' 轮补丁审批'})).toBeVisible()
    await button('批准').click()
  }
  await expect(page.locator('.rp-outcome')).toHaveText('修复通过')
  async function download(control) {
    const saved = page.waitForEvent('download')
    await control.click()
    return readFile(await (await saved).path(),'utf8')
  }
  const patch = await download(button('下载此轮补丁'))
  assert.equal(patch,records['runs-v2/021'].events.at(-1).data.report.diff)
  await page.goto(url+'#/repair?case=034&version=v3')
  await button('候选排序').click()
  await expect(page.getByRole('dialog')).toContainText('已选中')
  await page.keyboard.press('Escape')
  await page.goto(url+'#/eval')
  await expect(page.locator('.rp-eval-case')).toHaveCount(records.results.splits.blind.length)
  await expect(page.getByLabel('完整流程成绩')).toContainText('Wilson')
  await expect(page.getByLabel('候选补丁复核')).toContainText('242 份不同补丁')
  const local = page.getByLabel('本机模型补充实验')
  const harness = records.diagnostics.harness
  assert(harness && Object.keys(harness.projects.runs).length === 30 && Object.keys(harness.quixbugs.runs).length === 22)
  await local.locator('summary').click()
  const funnel = local.getByRole('table',{name:'模型生成方式对比'}).locator('tbody tr')
  await expect(funnel).toHaveCount(4)
  const m = harness.projects.metrics
  await expect(funnel.last().locator('td')).toHaveText([m.applied+'/'+m.proposed, m.compiled+'/'+m.proposed,
    m.tested+'/'+m.total, m.solved+'/'+m.total, m.accepted+'/'+m.total])
  await local.getByRole('button',{name:'结构化函数体'}).click()
  await expect(local).toContainText(harness.history.top_three.nested_definition+' 次 invalid')
  await local.getByRole('button',{name:'v4 行级编辑'}).click()
  await expect(local).toContainText('预检通过 '+m.ready+' 次')
  await page.getByLabel('跨来源复核').locator('summary').click()
  await expect(page.getByRole('table',{name:'公开样本对比'})).toContainText('9/10')
  const program = Object.keys(harness.quixbugs.runs).at(-1)
  await page.getByLabel('v4 逐题复盘').selectOption(program)
  await expect(page.getByLabel('跨来源复核')).toContainText(harness.quixbugs.runs[program].note)
  await page.goto(url+'#/eval?group=blind&version=v3&case=061')
  await expect(page.getByLabel('单题复盘').locator('h3')).toContainText('#061')
  const comparison = page.locator('.rp-model-example')
  await comparison.locator('summary').click()
  await expect(comparison).toContainText(harness.projects.runs['061'].note)
  await page.getByLabel('本题补丁复核').locator('summary').click()
  await expect(page.getByLabel('本题补丁复核')).toContainText('补充验收通过 0/2 项')
  await button('旧新增题').click()
  await button('v2').click()
  await page.getByLabel('按修复结果查看题目').getByRole('button',{name:/改到参考函数/}).click()
  await expect(page.locator('.rp-eval-case')).toHaveCount(7)
  await button('全部').click()
  await expect(page.locator('.rp-eval-case')).toHaveCount(records.cases.length)
  const results = await download(page.locator('a[download="repopilot-results.json"]'))
  assert.deepEqual(JSON.parse(results),records.results)
  await page.goto(url+'#/graph')
  await expect(page.locator('.rpgraph-map')).toBeVisible()
  await page.goto(url+'#/tools')
  await expect(page.locator('.tv-code')).toBeVisible()
  await expect(page.locator('.tv-picker select option')).toHaveCount(6)
  await page.goto(url+'#/repair?case=026&version=v1')
  await expect(page.locator('.rp-selector span')).toHaveText('#026')
  await expect(page.getByLabel('算法版本')).toHaveValue('v1')
  await expect(page.locator('.rp-outcome')).toHaveText('未通过')
  assert.deepEqual(problems,[])
  console.log('PASS',engine,Object.keys(records).length,'records, all views, approvals, downloads and no external requests.')
} finally {
  await browser.close()
  if (problems.length) console.error(problems.slice(0,4))
}
