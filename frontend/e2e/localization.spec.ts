import { readFileSync } from 'node:fs'
import { expect, test } from '@playwright/test'
import type { Localization } from '../src/EvalView'
import type { Evaluation } from '../src/evaluation'

const read = <T>(name: string): T => JSON.parse(readFileSync(
  new URL('../public/data/v3/' + name + '.json', import.meta.url), 'utf8',
))
const location = read<Localization>('localization')
const data = read<Evaluation>('results')

test('故障定位按题组和版本复算，命中与生成候选各按题计一次', async ({ page }) => {
  await page.goto('/#/eval?group=all&version=v2')
  const panel = page.getByLabel('故障定位统计')
  await panel.locator('summary').click()
  for (const [group, ids] of [
    ['全部', data.cases.map(c => c.id)], ['首批题', data.splits.foundation],
    ['旧新增题', data.splits.extension], ['冻结后盲测', data.splits.blind],
  ] as const) {
    const cases = data.cases.filter(c => ids.includes(c.id))
    await page.getByRole('button', {name: group, exact:true}).click()
    for (const [version, exp] of Object.entries(data.versions)) {
      await page.getByRole('button', {name: version, exact:true}).click()
      const ranks = cases.map(({id}) => location.versions[version][id].rankings.map(
        names => names.indexOf(location.labels[id].target) + 1,
      ))
      const edited = cases.filter(({id}) => location.versions[version][id].edited)
      const counts = [
        ranks.filter(r => r[0] === 1).length,
        ranks.filter(r => [1,2,3].includes(r[0])).length,
        ranks.filter(r => r.some(rank => rank > 0)).length,
        edited.length,
      ]
      await expect(panel.locator('dd')).toHaveText(counts.map(n => n + ' / ' + cases.length))
      const failed = edited.filter(({id}) => exp.runs[id]['RepoPilot-Full'].status !== 'passed')
      await expect(panel.locator('p')).toContainText('有 ' + failed.length + ' 题')
    }
  }
})

test('窄屏单题复盘展示每次实际检索，含没有补丁的题目', async ({page}) => {
  await page.setViewportSize({width:320, height:780})
  await page.goto('/#/eval?group=all&version=v2')
  await page.getByLabel('故障定位统计').locator('summary').click()
  const detail = page.getByLabel('参考函数与检索排名')
  for (const id of ['005', '026', '030']) {
    await page.getByLabel('搜索评测题目').fill('#' + id)
    await page.locator('.rp-eval-case').click()
    await detail.locator('summary').click()
    const {target, why} = location.labels[id]
    const {rankings} = location.versions.v2[id]
    await expect(detail.locator('code')).toHaveText(target)
    await expect(detail.locator('p')).toHaveText(why)
    await expect(detail.locator('li')).toHaveText(rankings.flat())
    await expect(detail.locator('b')).toHaveText(rankings.map((names, index) => {
      const rank = names.indexOf(target)
      return '第 ' + (index + 1) + ' 次检索 · ' + (rank < 0 ? '未命中' : '第 ' + (rank + 1) + ' 位')
    }))
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(321)
  }
  await page.getByRole('button', {name:'单轮 AST', exact:true}).click()
  await expect(detail).toHaveCount(0)
})

for (const fault of ['mismatch', 'empty', 'malformed']) {
  test('定位数据异常时其余评测仍可使用 · ' + fault, async ({page}) => {
    const body = fault === 'malformed' ? '{' : JSON.stringify(fault === 'mismatch'
      ? {...location, source_sha256:'stale'}
      : {...location, versions:{}})
    await page.route('**/data/v3/localization.json', route => route.fulfill({body, contentType:'application/json'}))
    await page.goto('/#/eval?group=all&version=v2')
    await expect(page.locator('.rp-eval-case')).toHaveCount(data.cases.length)
    await expect(page.getByLabel('故障定位统计')).toHaveCount(0)
    await expect(page.getByLabel('参考函数与检索排名')).toHaveCount(0)
    await page.getByRole('button', {name:'精确数值'}).click()
    await expect(page.getByRole('table')).toBeVisible()
  })
}
