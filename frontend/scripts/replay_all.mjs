/**
 * Extended end-to-end check. Play all archived runs on one page, without
 * skipping the clock or replacing the HTTP responses. No API, key or database.
 *
 * npm run test:replays -- --width 390 --speed 1 --approve
 */
import assert from 'node:assert/strict'
import { readFile } from 'node:fs/promises'
import { parseArgs } from 'node:util'
import { pathToFileURL } from 'node:url'
import { expect, chromium, firefox, webkit } from '@playwright/test'
import { preview } from 'vite'

const { values } = parseArgs({ options: {
  browser: { type: 'string', default: 'chromium' },
  offline: { type: 'boolean', default: false },
  width: { type: 'string', default: '1440' },
  speed: { type: 'string', default: '4' },
  approve: { type: 'boolean', default: false },
}})
const width = Number(values.width)
const engines = { chromium, firefox, webkit }
assert(Object.hasOwn(engines, values.browser), 'Choose chromium, firefox or webkit')
assert(Number.isInteger(width) && width >= 320 && width <= 3840)
assert(['0.5', '1', '2', '4'].includes(values.speed))
const data = async name => JSON.parse(await readFile('public/data/' + name + '.json', 'utf8'))
const cases = await data('cases')
const server = values.offline ? null : await preview({ preview: { host: '127.0.0.1', port: 0, open: false } })
const site = server ? 'http://127.0.0.1:' + server.httpServer.address().port + '/'
  : pathToFileURL('standalone/RepoPilot.html').href
let browser
let completed = 0
let rounds = 0
let approvals = 0
let current = ''
const errors = []
const started = Date.now()
try {
  browser = await engines[values.browser].launch({ headless:true })
  const page = await browser.newPage({
    viewport:{width, height:width < 600 ? 844 : 900},
    locale:'zh-CN',
    hasTouch:width < 600,
    offline:values.offline,
  })
  page.on('console', m => { if (m.type() === 'error') errors.push(m.text()) })
  page.on('pageerror', e => errors.push(e.message))
  page.on('request', r => { if (!r.url().startsWith(site) || r.method() !== 'GET') errors.push(r.url()) })
  page.on('response', r => { if (r.status() >= 400) errors.push(r.url()) })
  const button = name => page.getByRole('button', { name, exact:true })
  const status = page.locator('.rp-outcome')
  const fits = async () => assert(await page.evaluate(() =>
    document.documentElement.scrollWidth <= window.innerWidth + 1
  ), 'Horizontal overflow')
  for (const version of ['v2','v1']) {
    for (const {id} of cases) {
      current = version + '/' + id
      const name = (version === 'v1' ? 'runs-v1/' : 'runs/') + id
      const {events} = await data(name)
      const result = events.at(-1).data.report
      const title = result.status === 'passed' ? '修复通过' : '未通过'
      const response = server && page.waitForResponse(site + 'data/' + name + '.json')
      await page.goto(site + '#/repair?case=' + id + '&version=' + version)
      const replay = response ? await (await response).json()
        : JSON.parse(await page.locator('[id="rp-data-' + name + '"]').textContent())
      assert.deepEqual(replay.events, events)
      await expect(page.locator('.rp-selector span')).toHaveText('#' + id)
      await expect(page.getByLabel('算法版本')).toHaveValue(version)
      await expect(status).toHaveText(title)
      await expect(button('回放修复')).toBeEnabled()
      if (!completed) {
        await page.getByLabel('回放速度').selectOption(values.speed)
        if (values.approve) await page.getByRole('switch').click()
      }
      await button('回放修复').click()
      await expect(button('暂停回放')).toBeVisible()
      if (completed % 8 === 0) {
        await button('暂停回放').click()
        await expect(status).toHaveText('暂停回放')
        await button('继续回放').click()
      }
      if (values.approve) for (const attempt of result.attempts) {
        await expect(status).toHaveText('等待审批', {timeout:60_000})
        await expect(button('第 ' + attempt.number + ' 轮补丁')).toHaveAttribute('aria-pressed','true')
        await expect(button('跳到结果')).toHaveCount(0)
        await fits()
        await button('批准').click()
        approvals++
      }
      await expect(status).toHaveText(title, {timeout:120_000})
      await expect(page.locator('.rp-rounds button')).toHaveCount(result.attempts.length)
      for (const attempt of result.attempts) {
        await button('第 ' + attempt.number + ' 轮补丁').click()
        const expected = attempt.rolled_back ? '已回滚' : attempt.passed ? '语法与测试通过' : '未应用'
        await expect(page.locator('.rp-editor-foot')).toContainText(expected)
        const verdict = events.find(e => e.node === 'APPLY_AND_VERIFY' &&
          e.attempt === attempt.number && e.data.returncode !== undefined)
        if (verdict) {
          await expect(page.locator('.rp-test-foot')).toContainText(verdict.data.passed.length + ' 通过')
          await expect(page.locator('.rp-test-foot')).toContainText(verdict.data.failed.length + ' 失败')
        }
        rounds++
      }
      await fits()
      assert.deepEqual(errors, [])
      completed++
      if (completed % 5 === 0) console.log(new Date().toISOString(), {current,completed,rounds,approvals})
    }
  }
  console.log('PASS', {browser:values.browser,width,speed:values.speed,completed,rounds,approvals,seconds:(Date.now()-started)/1000})
} catch (error) {
  console.error('Replay failed',current,errors)
  throw error
} finally {
  await browser?.close()
  await server?.close()
}
