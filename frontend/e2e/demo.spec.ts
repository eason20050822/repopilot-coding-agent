import { expect, test as base, type Page } from '@playwright/test'
import { readFileSync } from 'node:fs'
import { STRATEGIES, type Evaluation } from '../src/evaluation'
import type { Replay } from '../src/types'

function data<T>(name: string): T {
  return JSON.parse(readFileSync(new URL('../public/data/' + (name === 'tools' ? '' : 'v3/') + name + '.json', import.meta.url), 'utf8'))
}

// Select examples from the packaged evidence. A score or round count changing
// between solver versions should not require rewriting the interaction tests.
const archive = data<Evaluation>('results')
const versions = Object.entries(archive.versions)
const [latest, experiment] = versions.at(-1)!
const full = (id: string) => experiment.runs[id]['RepoPilot-Full']
const solved = archive.cases.find(c => full(c.id).status === 'passed')!
const retry = archive.cases.find(c => full(c.id).attempts.length > 1)
const review = retry ?? solved

const test = base.extend({
  page: async ({ page, baseURL }, use) => {
    const errors: string[] = []
    page.on('pageerror', err => errors.push(err.message))
    page.on('console', msg => { if (msg.type() === 'error') errors.push(msg.text()) })
    page.on('request', r => {
      if (r.url().startsWith('http') && (new URL(r.url()).origin !== baseURL || r.method() !== 'GET'))
        errors.push('Unexpected demo request ' + r.method() + ' ' + r.url())
    })
    page.on('response', r => { if (r.status() >= 400) errors.push(r.status() + ' ' + r.url()) })
    page.on('requestfailed', r => errors.push(r.url() + ': ' + r.failure()?.errorText))
    await use(page)
    expect(errors, 'No browser errors, failed resources, or backend calls').toEqual([])
  },
})

function button(page: Page, name: string) {
  return page.getByRole('button', { name, exact: true })
}

async function openCase(page: Page, id = solved.id) {
  await page.goto('/#/repair?case=' + id)
  await expect(button(page, '回放修复')).toBeEnabled()
  await expect(page.locator('.rp-selector')).toContainText('#' + id)
}

async function fitsWindow(page: Page) {
  await page.evaluate(() => document.fonts.ready)
  await expect.poll(() => page.evaluate(() =>
    document.documentElement.scrollWidth - document.documentElement.clientWidth,
  )).toBeLessThanOrEqual(1)
}

test('键盘关闭弹窗、选题后保留触发位置', async ({ page }) => {
  await openCase(page)
  const settings = button(page, '连接设置')
  await settings.focus()
  await page.keyboard.press('Enter')
  await expect(page.getByRole('dialog')).toBeVisible()
  await page.keyboard.press('Escape')
  await expect(settings).toBeFocused()
  const selector = page.locator('.rp-selector')
  await selector.focus()
  await page.keyboard.press('Space')
  const alternate = archive.cases.find(c => c.id !== solved.id)!
  const search = page.getByLabel('搜索用例')
  await search.fill(alternate.id)
  await page.keyboard.press('Tab')
  await page.keyboard.press('Enter')
  await expect(selector).toContainText('#' + alternate.id)
  await expect(button(page,'回放修复')).toBeEnabled()
  await expect(selector).toBeFocused()
})

test('键盘逐轮审批先聚焦审批区，按回车不会自动批准', async ({ page }) => {
  await openCase(page, review.id)
  await page.getByLabel('回放速度').selectOption('4')
  await page.getByRole('switch').press('Space')
  await button(page, '回放修复').press('Enter')
  for (const n of [1, 2]) {
    const group = page.getByRole('group', { name: '第 ' + n + ' 轮补丁审批' })
    await expect(group).toBeFocused()
    await page.keyboard.press('Enter')
    await expect(group).toBeFocused()
    await page.keyboard.press('Tab')
    await expect(button(page,'拒绝')).toBeFocused()
    if (n === 1) {
      await page.keyboard.press('Tab')
      await expect(button(page,'批准')).toBeFocused()
    }
    await page.keyboard.press('Enter')
  }
  await expect(page.locator('.rp-outcome')).toHaveText('已拒绝')
  await expect(page.locator('.rp-outcome')).toBeFocused()
})

test('选择项目、重新载入深链接、查看问题描述与真实节点', async ({ page }) => {
  const alternate = archive.cases.find(c => c.id !== solved.id)!
  await openCase(page, alternate.id)
  await page.locator('.rp-selector').click()
  await page.getByLabel('搜索用例').fill(solved.title)
  const incoming = page.waitForResponse(r => r.url().endsWith('/data/v3/runs-' + latest + '/' + solved.id + '.json'))
  await page.getByRole('dialog').getByRole('button', { name: new RegExp('#' + solved.id) }).click()
  await (await incoming).finished()
  await expect(page).toHaveURL(new RegExp('case=' + solved.id + '&version=' + latest + '$'))
  await expect(page.getByRole('status')).toHaveText('修复通过')
  await page.reload()
  await expect(page.locator('.rp-selector')).toContainText(solved.title)
  await button(page, '问题描述').click()
  await expect(page.getByText(solved.issue, { exact: true })).toBeVisible()
  await button(page, '定位 LOCALIZE').click()
  await expect(page.locator('.rp-node-info')).toContainText('LOCALIZE')
  await button(page, '关闭节点详情').click()
  await expect(page.locator('.rp-node-info')).toHaveCount(0)
})

test('中英文问题可检索，回放保留英文报障原文和中文说明', async ({page}) => {
  await page.setViewportSize({width:320,height:800})
  await openCase(page)
  await page.locator('.rp-selector').click()
  await page.getByLabel('搜索用例').fill('交接时刻')
  await page.getByRole('dialog').getByRole('button',{name:/#021/}).click()
  await expect(page.locator('.rp-selector')).toContainText('#021')
  await button(page,'问题描述').click()
  await expect(page.locator('.rp-issue p[lang="zh-CN"]')).toContainText('发车屏')
  await expect(page.locator('.rp-issue p[lang=en]')).toContainText('departure_board')
  await fitsWindow(page)
  await page.goto('/#/eval?group=all')
  await page.getByLabel('搜索评测题目').fill('转义的引号')
  await expect(page.locator('.rp-eval-case')).toHaveCount(1)
  await page.locator('.rp-eval-case').click()
  await page.getByText('问题描述与基线',{exact:false}).first().click()
  await expect(page.locator('.rp-issue-text p[lang="zh-CN"]')).toContainText('</items?after=a,b>')
  await expect(page.locator('.rp-issue-text p[lang=en]')).toContainText('page_links')
  await fitsWindow(page)
})

test('补丁并排与统一视图，逐字节校验下载内容', async ({ page }) => {
  await openCase(page)
  const split = button(page, '并排比较')
  await expect(split).toHaveAttribute('aria-pressed', 'true')
  await button(page, '统一视图').click()
  await expect(split).toHaveAttribute('aria-pressed', 'false')
  await expect(page.locator('.dv-add').first()).toBeVisible()
  await expect(page.locator('.dv-remove').first()).toBeVisible()
  await split.click()
  await expect(page.getByText('原始代码')).toBeVisible()
  await button(page, '展开补丁').click()
  await expect(page.getByLabel('代码索引')).toBeHidden()
  await button(page, '还原布局').click()
  const downloadPromise = page.waitForEvent('download')
  await button(page, '下载此轮补丁').click()
  const patch = await downloadPromise
  expect(patch.suggestedFilename()).toMatch(/\.patch$/)
  expect(readFileSync(await patch.path(), 'utf8')).toBe(full(solved.id).diff)
})

test('轮次切换与反思来自同一轮测试记录', async ({ page }) => {
  await openCase(page, review.id)
  const report = full(review.id)
  const first = report.attempts[0]
  await button(page, '第 1 轮补丁').click()
  await expect(button(page, '第 1 轮补丁')).toHaveAttribute('aria-pressed', 'true')
  await expect(page.locator('.dv-file').first()).toContainText(first.diff.split('\n')[0].replace(/^--- a\//, ''))
  await button(page, '原文').click()
  await expect(page.locator('.rp-log pre')).toContainText(report.baseline_failed[0])
  if (first.reflection) {
    await page.locator('.rp-terminal').getByRole('button', { name: /^反思/ }).click()
    await expect(page.locator('.rp-log')).toContainText(first.reflection)
  }
  await button(page, '第 ' + report.attempts.length + ' 轮补丁').click()
  await button(page, '测试').click()
  await page.getByRole('button', { name: /查看失败/ }).click()
  await expect(page.getByRole('button', { name: /收起/ })).toHaveAttribute('aria-expanded', 'true')
})

test('暂停、调速、跳到结果与停止回放', async ({ page }) => {
  await openCase(page)
  await button(page, '回放修复').click()
  await button(page, '暂停回放').click()
  await expect(page.getByRole('status')).toHaveText('暂停回放')
  await page.getByLabel('回放速度').selectOption('4')
  await button(page, '继续回放').click()
  await button(page, '跳到结果').click()
  await expect(page.getByRole('status')).toHaveText('修复通过')
  await button(page, '回放修复').click()
  await button(page, '停止').click()
  await expect(page.getByRole('status')).toHaveText('已停止')
})

for (const approved of [false, true]) {
  test('逐轮人工审批 · ' + (approved ? '批准' : '拒绝'), async ({ page }) => {
    await openCase(page)
    await page.getByLabel('回放速度').selectOption('4')
    await page.getByRole('switch', { name: '人工审批' }).click()
    await button(page, '回放修复').click()
    for (const attempt of full(solved.id).attempts) {
      await expect(page.getByRole('status')).toHaveText('等待审批')
      await expect(button(page, '第 ' + attempt.number + ' 轮补丁')).toHaveAttribute('aria-pressed', 'true')
      await expect(button(page, '跳到结果')).toHaveCount(0)
      await button(page, approved ? '批准' : '拒绝').click()
      if (!approved) break
    }
    await expect(page.getByRole('status')).toHaveText(approved ? '修复通过' : '已拒绝')
    if (!approved) await expect(page.locator('.rp-test-foot')).toHaveCount(0)
  })
}

test('调用图检索、键盘定位、过滤测试与缩放', async ({ page }) => {
  await openCase(page)
  const graph = data<Replay>('runs-' + latest + '/' + solved.id).events.find(e => e.data.graph)!.data.graph!
  const testSymbol = graph.symbols.find(s => s.name.startsWith('test_'))!
  await button(page, '在调用图中打开').click()
  // A horizontal SVG edge has a zero-height box but positive path length.
  const edge = page.locator('.rpgraph-map svg > path').first()
  await expect(edge).toBeAttached()
  expect(await edge.evaluate(el => (el as SVGPathElement).getTotalLength())).toBeGreaterThan(0)
  const search = page.getByLabel('搜索文件或符号')
  await search.fill(testSymbol.id)
  await search.press('Enter')
  const detail = page.getByLabel('节点详情')
  await expect(detail).toContainText(testSymbol.qualname)
  await page.getByLabel('显示测试').uncheck()
  await expect(page.locator('.rpgraph-module').getByTitle(testSymbol.id)).toHaveCount(0)
  await button(page, '定位故障').click()
  await expect(detail).toContainText('Agent 定位')
  await button(page, '放大图谱').click()
  await expect(page.locator('.rpgraph-zoom output')).not.toHaveText('100%')
  await button(page, '重置缩放').click()
  await expect(page.locator('.rpgraph-zoom output')).toHaveText('100%')
})

test('看板逐个版本及策略核对 Pass@3 与已录制结果', async ({ page }) => {
  await page.goto('/#/eval?group=all')
  await expect(page.locator('.rp-eval-chart svg.recharts-surface')).toHaveCount(2)
  await button(page, '精确数值').click()
  for (const [version, current] of versions) {
    await button(page, version).click()
    const row = page.getByRole('row').filter({ hasText: 'Pass@3' })
    await expect(row.getByRole('cell')).toHaveText(
      STRATEGIES.map(k => Number(current.metrics[k].pass3.toFixed(2)) + '%'),
    )
    await expect(page.locator('.rp-eval-fraction').first()).toContainText(
      current.metrics['RepoPilot-Full'].solved + ' / ' + archive.cases.length,
    )
  }
  await button(page, '查看图表').click()
  await button(page, '指标说明').click()
  await expect(page.getByText(new RegExp(archive.source_sha256))).toBeVisible()
})

test('按题筛选、失败复盘、回归日志和工作台跳转', async ({ page }) => {
  await page.goto('/#/eval?group=all')
  await page.getByLabel('搜索评测题目').fill('no_such_repository_000')
  await button(page, '清空筛选').click()
  await page.getByLabel('缺陷类别').selectOption(review.category)
  await page.getByLabel('搜索评测题目').fill('#' + review.id)
  await expect(page.locator('.rp-eval-case')).toHaveCount(1)
  await page.locator('.rp-eval-case').click()
  const panel = page.getByLabel('单题复盘')
  await expect(panel).toContainText(review.title)
  await button(page, '单文件').click()
  await expect(panel).toContainText(experiment.runs[review.id]['Baseline-SingleFile'].summary)
  await button(page, '完整流程').click()
  await page.getByLabel('补丁轮次').getByRole('button').first().click()
  await button(page, 'pytest').click()
  const first = full(review.id).attempts[0]
  await expect(panel.locator('pre')).toHaveText(first.detail || '无测试输出')
  await button(page, '回归 ' + first.regressions.length).click()
  await expect(panel.locator('pre')).toHaveText(first.regressions.join('\n') || '未记录新增回归。')
  await button(page, '回放 ' + latest + ' 完整流程').click()
  await expect(page.locator('.rp-selector')).toContainText(review.title)
  await expect(button(page, '回放修复')).toBeEnabled()
})

test('六项 MCP 调用、输入输出 Schema、审计拦截和设置', async ({ page }) => {
  await page.goto('/#/tools')
  const catalog = data<{tools: {name:string}[]; audit: {status:string}[]}>('tools')
  const list = page.getByLabel('工具列表')
  const json = page.getByLabel('JSON 内容')
  expect(catalog.tools).toHaveLength(6)
  for (const tool of catalog.tools) {
    await list.getByRole('button', { name: new RegExp(tool.name) }).click()
    await expect(json).toContainText('"method": "tools/call"')
    await expect(json).toContainText(tool.name)
    await button(page, '响应').click()
    await expect(json).toContainText('"revision"')
    for (const tab of ['输入 Schema', '输出 Schema']) {
      await button(page, tab).click()
      await expect(json).toContainText('"properties"')
    }
  }
  const count = catalog.audit.filter(a => a.status === 'blocked').length
  await button(page, '拦截 ' + count).click()
  await expect(page.locator('.tv-log li')).toHaveCount(count)
  await expect(button(page, '只读调用')).toHaveCount(0)
  await button(page, 'API 设置').click()
  await expect(page.getByRole('dialog')).toContainText('离线回放')
  await page.keyboard.press('Escape')
  await expect(page.getByRole('dialog')).toHaveCount(0)
})

for (const width of [320, 390, 768, 1280]) {
  test('四页导航与视口边界 · ' + width + 'px', async ({ page }) => {
    await page.setViewportSize({ width, height: 844 })
    await openCase(page)
    await fitsWindow(page)
    if (width <= 390) {
      await expect(button(page, '统一视图')).toHaveAttribute('aria-pressed', 'true')
      await button(page, '并排比较').click()
      await fitsWindow(page)
      await page.locator('.rp-selector').click()
      await expect(page.getByRole('dialog')).toBeVisible()
      await fitsWindow(page)
      await button(page, '关闭').click()
    }
    for (const [link, selector] of [
      ['调用图谱', '.rpgraph-map'], ['评测看板', '.rp-eval-chart svg.recharts-surface'],
      ['MCP 工具', '.tv-code'], ['修复工作台', '.rp-editor .dv-body'],
    ]) {
      await page.getByRole('link', { name: link, exact: true }).click()
      await expect(page.locator(selector).first()).toBeVisible()
      await fitsWindow(page)
    }
  })
}
