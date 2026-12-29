import { createHash } from 'node:crypto'
import { readFileSync } from 'node:fs'
import { expect, test } from '@playwright/test'
import type { Diagnostics } from '../src/evaluation'

const extra: Diagnostics = JSON.parse(readFileSync(
  new URL('../public/data/v3/diagnostics.json',import.meta.url), 'utf8'))

test('报告直达四协议漏斗、v4 单题和公开项目',async({page}) => {
  await page.goto('/#/eval?study=v4')
  await expect(page.getByRole('table',{name:'模型生成方式对比'})).toBeInViewport()
  const id = Object.keys(extra.harness!.projects.runs)[1]
  await page.goto('/#/eval?study=v4&case='+id)
  const panel = page.locator('.rp-model-example')
  await expect(panel.locator('summary')).toBeInViewport()
  await expect(panel.getByRole('button',{name:'v4 行级编辑'})).toBeVisible()
  await expect(panel).toContainText(extra.harness!.projects.runs[id].note)
  await page.goto('/#/eval?study=quixbugs&program=kth')
  const picker = page.getByLabel('v4 逐题复盘')
  await expect(picker).toBeInViewport()
  await expect(picker).toHaveValue('kth')
  await picker.selectOption('wrap')
  await expect(page).toHaveURL(/study=quixbugs&program=wrap$/)
  await page.reload()
  await expect(picker).toHaveValue('wrap')
})

test('30 个 v4 单题复盘与归档补丁逐份一致', async ({ page }) => {
  test.setTimeout(90_000)
  const rows = extra.harness!.projects.runs
  await page.goto('/#/eval')
  await expect(page.locator('.rp-eval-case')).toHaveCount(Object.keys(rows).length)
  for (const [id, row] of Object.entries(rows)) {
    await page.locator('.rp-eval-case').filter({hasText:'#'+id}).click()
    const panel = page.locator('.rp-model-example')
    await panel.locator('summary').click()
    await expect(panel.getByRole('button',{name:'v4 行级编辑'})).toHaveAttribute('aria-pressed','true')
    await expect(panel).toContainText(row.note)
    const diffs = await panel.locator('code').allTextContents()
    const hashes = row.attempts.filter(step => step.hash).map(step => step.hash)
    expect(diffs.map(d => createHash('sha256').update(d).digest('hex'))).toEqual(hashes)
    for (const [i,step] of row.attempts.entries()) {
      await expect(panel).toContainText('第 ' + (i + 1) + ' 轮')
      await expect(panel).toContainText('输出 ' + step.usage.completion_tokens + ' token')
    }
    const controls = panel.locator('.rp-receipt')
    await expect(controls).toHaveCount(row.attempts.length)
    const first = controls.first()
    await first.getByRole('button').click()
    await expect(first.locator('pre').first()).toBeVisible()
    expect(await first.locator('pre').first().textContent()).toEqual(row.attempts[0].answer || '空回答')
    if (row.attempts[0].feedback) {
      expect(await first.locator('pre').last().textContent()).toEqual(row.attempts[0].feedback)
    }
    if (row.passed) await expect(panel).toContainText(row.accepted ? '补充验收通过' : '补充验收未通过')
  }
})

for (const kind of ['missing','count','project','order','usage','public','weights','registration']) {
  test('v4 证据异常会单独降级 · '+kind,async({page}) => {
    const changed = structuredClone(extra)
    const h = changed.harness!
    const rows = Object.values(h.projects.runs)
    if (kind === 'missing') delete changed.harness
    if (kind === 'count') h.projects.metrics.accepted++
    if (kind === 'project') rows[0].attempts.pop()
    if (kind === 'order') rows[0].attempts[0].state = 'passed'
    if (kind === 'usage') rows[1].attempts[0].usage.prompt_tokens++
    if (kind === 'public') h.quixbugs.metrics.tested++
    if (kind === 'weights') h.weights_sha256 = '0'.repeat(64)
    if (kind === 'registration') h.protocol_at = h.first_request_at
    const errors: string[] = []
    page.on('pageerror',e => errors.push(e.message))
    await page.route('**/data/v3/diagnostics.json',r => r.fulfill({json:changed}))
    await page.goto('/#/eval')
    await expect(page.getByLabel('完整流程成绩')).toContainText('3 / 30')
    const model = page.getByLabel('本机模型补充实验')
    await model.locator('summary').click()
    await expect(model).toContainText('暂仅展示前三组')
    await expect(model.locator('tbody tr')).toHaveCount(3)
    await expect(model.getByRole('button',{name:'v4 行级编辑'})).toHaveCount(0)
    await page.getByLabel('跨来源复核').locator('summary').click()
    await expect(page.getByRole('table',{name:'公开样本对比'}).locator('tbody tr')).toHaveCount(3)
    expect(errors).toEqual([])
  })
}
