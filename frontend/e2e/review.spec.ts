import { test, expect } from '@playwright/test'
import type { Replay } from '../src/types'

test('长题名和审批操作都在手机视口内', async ({page}) => {
  await page.setViewportSize({width:390,height:844})
  await page.goto('/#/repair?case=027')
  await expect(page.locator('.rp-selector')).toContainText('#027')
  const fits = async () => expect(await page.evaluate(() =>
    document.documentElement.scrollWidth - window.innerWidth)).toBeLessThanOrEqual(1)
  await fits()
  await page.getByLabel('回放速度').selectOption('4')
  await page.getByRole('switch').click()
  await page.getByRole('button',{name:'回放修复'}).click()
  await expect(page.getByRole('button',{name:'批准',exact:true})).toBeVisible()
  await fits()
  await page.setViewportSize({width:320,height:760})
  await fits()
})

test('被拦截的候选不能显示为验证成功', async ({page}) => {
  // The real engine is deterministic. Inject the event shape for a malformed
  // model response so this state stays testable without a commercial model.
  await page.route('**/data/v3/runs-v3/001.json', async route => {
    const original = await route.fetch()
    const run:Replay = await original.json()
    const result = run.events.at(-1)!
    const report = result.data.report!
    const index = run.events.findIndex(e => e.node === 'APPLY_AND_VERIFY')
    const enter = run.events[index]
    const bad = { ...enter, seq:enter.seq+1, kind:'info' as const, message:'Invalid hunk', data:{ blocked:true } }
    const skipped = { ...bad, seq:bad.seq+1, data:{ rolled_back:false, syntax_ok:false } }
    Object.assign(report, { status:'failed', diff:'', summary:'候选已拦截' })
    report.attempts = [{
      ...report.attempts[0], passed:false, applied:false, syntax_ok:false,
      rolled_back:false, regressions:[], failures:[], detail:'Invalid hunk',
    }]
    run.events = [...run.events.slice(0,index+1), bad, skipped, run.events.at(-2)!, result]
    await route.fulfill({ json:run })
  })
  await page.goto('/#/repair?case=001')
  await expect(page.locator('.rp-editor-foot')).toContainText('校验拦截 · 未应用')
  await expect(page.locator('.rp-rounds .rp-green')).toHaveCount(0)
  await expect(page.locator('.rp-flow button[title=APPLY_AND_VERIFY]')).toHaveAttribute('data-state','failed')
  await expect(page.locator('.rp-outcome')).toHaveText('未通过')
})

test('查看上一轮同时更新回归数、所审查的行和终端', async ({page}) => {
  await page.goto('/#/repair?case=021&version=v2')
  await expect(page.getByLabel('修复依据')).toContainText('test_visible_from_first_minute')
  await page.getByRole('button',{name:'查看上轮'}).click()
  await expect(page.locator('.rp-editor-foot')).toContainText('已回滚 · 新增 1 项回归')
  await expect(page.locator('.rp-test-foot')).toContainText('失败')
  await expect(page.locator('.dv-body')).toContainText('self.start')
  await page.getByRole('button',{name:'第 2 轮补丁'}).click()
  await expect(page.locator('.rp-editor-foot')).toContainText('语法与测试通过')
  await expect(page.locator('.rp-test-foot')).toContainText('0 失败')
})
