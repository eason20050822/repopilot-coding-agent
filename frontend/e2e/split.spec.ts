import { readFileSync } from 'node:fs'
import { expect, test } from '@playwright/test'
import { STRATEGIES, type Evaluation } from '../src/evaluation'
import type { Report } from '../src/types'

const data: Evaluation = JSON.parse(readFileSync(
  new URL('../public/data/v3/results.json', import.meta.url), 'utf8',
))
const partitions = [
  ['全部', data.cases],
  ['首批题', data.cases.slice(0,25)],
  ['旧新增题', data.cases.slice(25,40)],
  ['开发集', data.cases.slice(0,40)],
  ['冻结后盲测', data.cases.slice(40)],
  ['局部缺陷', data.cases.slice(40).filter(c => Number(c.id) % 2 === 1)],
  ['组合行为', data.cases.slice(40).filter(c => Number(c.id) % 2 === 0)],
] as const

// Reconstruct results from termination state and round count, independently
// of the dashboard's per-attempt predicate and the precomputed JSON scores.
const pct = (n: number, total: number) => Number((100 * n / (total || 1)).toFixed(2)) + '%'
const passedBy = (runs: Report[], n: number) =>
  runs.filter(r => r.status === 'passed' && r.attempts.length <= n).length
function expected(runs: Report[]) {
  const attempts = runs.flatMap(r => r.attempts)
  const contexts = runs.filter(r => r.full_tokens)
  const savings = contexts.reduce((sum, r) => sum + (r.full_tokens - r.context_tokens) / r.full_tokens, 0)
  return [
    pct(passedBy(runs, 1), runs.length), pct(passedBy(runs, 3), runs.length),
    pct(runs.filter(r => r.attempts.flatMap(a => a.regressions).length).length, runs.length),
    pct(attempts.filter(a => a.syntax_ok).length, attempts.length), pct(savings, contexts.length),
    String(Number((attempts.length / runs.length).toFixed(3))), String(attempts.length),
  ]
}

test('开发题和新增题分别复算全部指标与曲线，切换时清除旧筛选', async ({ page }) => {
  await page.goto('/#/eval')
  const controls = page.getByRole('group', { name: '评测题组' })
  await page.getByRole('button', { name: '精确数值' }).click()
  for (const [label, cases] of partitions) {
    expect(cases.length).toBeGreaterThan(0)
    const button = controls.getByRole('button', { name: label, exact: true })
    await button.click()
    await expect(button).toHaveAttribute('aria-pressed', 'true')
    await expect(page.getByLabel('搜索评测题目')).toHaveValue('')
    await expect(page.locator('.rp-eval-case code')).toHaveText(cases.map(c => '#' + c.id))
    for (const [version, exp] of Object.entries(data.versions)) {
      await page.getByRole('button', { name: version, exact: true }).click()
      const columns = STRATEGIES.map(strategy => expected(cases.map(c => exp.runs[c.id][strategy])))
      const cells = columns[0].flatMap((_, i) => columns.map(col => col[i]))
      await expect(page.getByRole('table').getByRole('cell')).toHaveText(cells)
      const runs = cases.map(c => exp.runs[c.id]['RepoPilot-Full'])
      const headline = page.getByLabel('完整流程成绩')
      await expect(headline.locator('strong').first()).toContainText(passedBy(runs, 3) + ' / ' + cases.length)
      const points = [1, 2, 3].map(i => pct(passedBy(runs, i), runs.length))
      await expect(page.getByLabel('各轮累计通过率')).toContainText(version + ' ' + points.join(' / '))
      await expect(page.locator('.rp-eval-fraction').first()).toHaveText(
        passedBy(runs, 3) + ' / ' + runs.length + ' 题',
      )
    }
    await page.getByLabel('搜索评测题目').fill('#' + cases.at(-1)!.id)
    await expect(page.locator('.rp-eval-case')).toHaveCount(1)
  }
})

test('窄屏新增题跳转到所选版本的真实轨迹', async ({ page }) => {
  await page.setViewportSize({ width: 320, height: 790 })
  await page.goto('/#/eval')
  await page.getByRole('button', { name: '旧新增题', exact: true }).click()
  await expect(page.getByText(/在 v2 冻结后编写/)).toBeVisible()
  await expect(page.locator('.rp-eval-chart svg.recharts-surface')).toHaveCount(2)
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(321)
  await page.getByRole('button', { name: 'v1', exact: true }).click()
  const id = partitions[2][1][0].id
  await page.getByLabel('搜索评测题目').fill('#' + id)
  await page.locator('.rp-eval-case').click()
  const recording = page.waitForResponse(r => r.url().endsWith('/data/v3/runs-v1/' + id + '.json'))
  await page.getByRole('button', { name: '回放 v1 完整流程' }).click()
  expect((await recording).ok()).toBe(true)
  await expect(page.getByLabel('算法版本')).toHaveValue('v1')
  await expect(page.locator('.rp-selector')).toContainText('#' + id)
})
