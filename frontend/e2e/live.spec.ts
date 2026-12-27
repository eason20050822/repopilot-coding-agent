import { test, expect, type Page } from '@playwright/test'

const API = 'http://127.0.0.1:8765'
const button = (page:Page, name:string) => page.getByRole('button', { name, exact:true })

test.describe.configure({ mode: 'serial' })
test.beforeEach(async ({ page }) => {
  await page.goto('/#/repair?case=001')
  await button(page, '连接设置').click()
  await button(page, '检测服务').click()
  await expect(page.getByText('连接成功')).toBeVisible()
  await page.getByRole('button', { name: /本地规则引擎/ }).click()
  await expect(button(page, '运行修复')).toBeEnabled()
})
const faults: string[] = []
test.beforeEach(({ page }) => {
  faults.length = 0
  page.on('pageerror', e => faults.push(e.message))
  page.on('console', m => { if (m.type() === 'error') faults.push(m.text()) })
})
test.afterEach(() => expect(faults).toEqual([]))

test('真实 SSE、审批、下载以及历史重放', async ({ page, request }) => {
  await page.getByRole('switch').click()
  const created = page.waitForResponse(r => r.url() === API + '/api/runs' && r.status() === 202)
  await button(page,'运行修复').click()
  const {id} = await (await created).json()
  await expect(button(page,'批准')).toBeVisible({timeout:15000})
  await expect(page.locator('.dv-body')).toContainText('weight')
  await button(page,'批准').click()
  await expect(page.locator('.rp-outcome')).toHaveText('修复通过')
  const report = await (await request.get(API + '/api/runs/' + id)).json()
  expect(report.status).toBe('passed')
  expect(report.patches.at(-1).decision).toBe('approved')
  const saved = page.waitForEvent('download')
  await button(page,'下载此轮补丁').click()
  expect((await saved).suggestedFilename()).toMatch(/001-r\d+.patch/)
  await button(page,'任务历史').click()
  await page.locator('.rp-history button').first().click()
  await expect(page.locator('.rp-process')).toContainText('任务历史')
  await expect(page.locator('.rp-outcome')).toHaveText('修复通过')
  await expect(button(page,'批准')).toHaveCount(0)
})

test('拒绝后不应用补丁，取消等待中的任务', async ({page}) => {
  await page.getByRole('switch').click()
  await button(page,'运行修复').click()
  await button(page,'拒绝').click()
  await expect(page.locator('.rp-outcome')).toHaveText('已拒绝')
  await button(page,'运行修复').click()
  await expect(button(page,'批准')).toBeVisible()
  await button(page,'停止').click()
  await expect(page.locator('.rp-outcome')).toHaveText('已取消')
})

test('在受信任的非题库目录上完成真实修复', async ({page,request}) => {
  const {path} = await (await request.get(API + '/test/fixture')).json()
  await page.locator('.rp-selector').click()
  await button(page,'本地路径').click()
  await page.getByLabel('绝对路径').fill(path)
  await page.getByLabel('预期行为与故障现象').fill('fits should accept the exact weight limit')
  await button(page,'选择此项目').click()
  await button(page,'运行修复').click()
  await expect(page.locator('.rp-process')).toContainText('实时运行')
  await expect(page.locator('.rp-outcome')).toHaveText('修复通过')
  await expect(page.locator('.dv-file')).toContainText('cart.py')
  const exported = page.waitForEvent('download')
  await button(page,'下载此轮补丁').click()
  expect((await exported).suggestedFilename()).toBe('repopilot-local-r1.patch')
})

test('重跑历史版本时保留原题及版本', async ({page,request}) => {
  const created = await request.post(API + '/api/runs', { data: { case_id:'021', version:'v1' } })
  const {id} = await created.json()
  await expect.poll(async () => (await (await request.get(API + '/api/runs/' + id)).json()).status,
    {timeout:20000}).toBe('passed')
  await button(page,'任务历史').click()
  await page.locator('.rp-history button').first().click()
  await expect(page.getByLabel('算法版本')).toHaveValue('v1')
  await expect(page.locator('.rp-outcome')).toHaveText('修复通过')
  const payload = page.waitForRequest(req => req.method() === 'POST' && req.url() === API + '/api/runs')
  await button(page,'运行修复').click()
  expect((await payload).postDataJSON()).toMatchObject({case_id:'021',version:'v1'})
  await expect(page.locator('.rp-outcome')).toHaveText('修复通过',{timeout:15000})
  await expect(page.getByLabel('算法版本')).toHaveValue('v1')
  await page.getByLabel('算法版本').selectOption('v2')
  await expect(page.locator('.rp-selector')).toContainText('#021')
  await expect(page.getByLabel('算法版本')).toHaveValue('v2')
})

test('MCP 只读实调并刷新服务端审计', async ({page}) => {
  await page.getByRole('link',{ name:'MCP 工具' }).click()
  await page.getByLabel('工具列表').getByRole('button', { name: /get_repo_map/ }).click()
  await button(page,'只读调用').click()
  await expect(page.getByText('本机响应')).toBeVisible()
  await expect(page.getByLabel('JSON 内容')).toContainText('tariffs.py')
  await expect(page.locator('.tv-log')).toContainText('get_repo_map')
})
