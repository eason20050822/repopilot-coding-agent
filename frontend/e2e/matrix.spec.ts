/** npm run test:matrix after building. Set REPOPILOT_MATRIX_CASES=021,030 for a subset. */
import { execFileSync } from 'node:child_process'
import { readFileSync } from 'node:fs'
import { expect, test } from '@playwright/test'
import type { Evaluation } from '../src/evaluation'
import type { Report, TraceEvent } from '../src/types'

const runs = 'http://127.0.0.1:8765/api/runs'

function archive(python: string): Evaluation {
  // The same reference selection as the CLI, including Python 3.14 annotation semantics.
  const path = execFileSync(python, ['-X', 'utf8', '-c',
    'from backend.benchmark.generalization import reference; print(reference(None)[0])',
  ], { cwd: new URL('../../', import.meta.url), encoding: 'utf8' }).trim()
  return JSON.parse(readFileSync(path, 'utf8'))
}

function decisions(report: Report) {
  // Traceback text, wall clocks and the wording of reflections vary by platform.
  return report.attempts.map(({detail, reflection, ...rest}) => rest)
}

test('三个算法版本共用同一工作台逐题实跑、审批并复核审计', async ({ page, request }, info) => {
  test.setTimeout(30 * 60_000)
  const data = archive(info.config.metadata.python)
  const subset = process.env.REPOPILOT_MATRIX_CASES?.trim()
  const ids = subset ? subset.split(',').map(s => s.trim()) : data.cases.map(c => c.id)
  expect(ids.length).toBeGreaterThan(0)
  for (const id of ids) expect(data.cases.some(c => c.id === id), 'Unknown case ' + id).toBe(true)

  const faults: string[] = []
  page.on('pageerror', err => faults.push(err.message))
  page.on('console', m => { if (m.type() === 'error') faults.push(m.text()) })
  // Observe the actual Chromium EventSource without substituting a response or a second reader.
  const network = await page.context().newCDPSession(page)
  await network.send('Network.enable')
  const events: TraceEvent[] = []
  let done = ''
  network.on('Network.eventSourceMessageReceived', frame => {
    if (frame.eventName === 'done') done = JSON.parse(frame.data).status
    else events.push(JSON.parse(frame.data))
  })

  const button = (name: string) => page.getByRole('button', { name, exact:true })
  const status = page.locator('.rp-outcome')
  await page.goto('/#/repair')
  await button('连接设置').click()
  await button('检测服务').click()
  await expect(page.getByText('连接成功')).toBeVisible()
  await page.getByRole('button', { name:/本地规则引擎/ }).click()
  await page.getByRole('switch', {name:'人工审批'}).click()

  let approvals = 0
  for (const version of ['v1','v2','v3'] as const) {
    const picker = page.getByLabel('算法版本')
    await picker.selectOption(version)
    await expect(picker).toHaveValue(version)
    for (const id of ids) await test.step(version + ' / ' + id, async () => {
      const expected = data.versions[version]!.runs[id]['RepoPilot-Full']
      await page.locator('.rp-selector').click()
      await page.getByLabel('搜索用例').fill(id)
      await page.locator('.rp-case-list button').filter({hasText:'#' + id}).click()
      await expect(page.locator('.rp-selector span')).toHaveText('#' + id)
      await expect(status).toHaveText('待运行')
      events.length = 0
      done = ''
      const started = page.waitForResponse(r => r.url() === runs && r.request().method() === 'POST')
      await button('运行修复').click()
      const response = await started
      expect(response.status()).toBe(202)
      expect(response.request().postDataJSON()).toMatchObject({case_id:id, version, hitl:true, engine:'local'})
      const url = runs + '/' + (await response.json()).id

      for (const attempt of expected.attempts) {
        await expect(button('批准')).toBeVisible({timeout:30_000})
        await expect(status).toHaveText('等待审批')
        await expect(button('第 ' + attempt.number + ' 轮补丁')).toHaveAttribute('aria-pressed','true')
        const pending = page.waitForEvent('download')
        await button('下载此轮补丁').click()
        expect(readFileSync(await (await pending).path(), 'utf8')).toBe(attempt.diff)
        await button('批准').click()
        approvals++
      }
      await expect(status).toHaveText(expected.status === 'passed' ? '修复通过' : '未通过', {timeout:30_000})
      await expect(page.locator('.rp-rounds button')).toHaveCount(expected.attempts.length)
      await expect(page.locator('.rp-process')).toContainText('实时运行')
      await expect.poll(() => done).toBe(expected.status)
      expect(events.map(e => e.seq)).toEqual(events.map((_, i) => i + 1))
      // A contiguous stream alone cannot detect stdout closed before its last line.
      const results = events.filter(e => e.data.returncode !== undefined)
      expect(results).toHaveLength(1 + expected.attempts.filter(a => a.syntax_ok).length)
      for (const suite of results) {
        const output = events.filter(e => e.attempt === suite.attempt && e.kind === 'line')
        const timedOut = expected.attempts.find(a => a.number === suite.attempt)?.detail === 'pytest timeout'
        expect(suite.data.timed_out).toBe(timedOut)
        if (timedOut) {
          expect(suite.data.returncode).toBe(124)
          expect(output.some(e => e.message.includes('pytest timeout after'))).toBe(true)
        } else {
          expect(output.some(e => / in [0-9.]+s\s*=+/.test(e.message))).toBe(true)
        }
        expect(output.at(-1)!.seq).toBeLessThan(suite.seq)
      }
      expect(events.filter(e => e.kind === 'approval').map(e => e.attempt))
        .toEqual(expected.attempts.map(a => a.number))
      const record = await (await request.get(url)).json()
      expect(record).toMatchObject({case_id:id, status:expected.status})
      expect(events.at(-1)?.data.report).toEqual(record.report)
      expect(record.report).toMatchObject({
        version, strategy:expected.strategy, runner:expected.runner, engine:expected.engine,
        context_tokens:expected.context_tokens, full_tokens:expected.full_tokens,
        diff:expected.diff, baseline_passed:expected.baseline_passed, baseline_failed:expected.baseline_failed,
      })
      expect(decisions(record.report)).toEqual(decisions(expected))
      expect(record.patches).toEqual(expected.attempts.map(a => ({
        attempt:a.number, decision:'approved', diff:a.diff,
        outcome:a.passed ? 'passed' : a.rolled_back ? 'rolled_back' : 'not_applied',
      })))
      expect(faults).toEqual([])
      if (Number(id) % 10 === 0) console.log(version, id, 'checked, total approvals', approvals)
    })
    console.log(version, ids.length, 'cases checked, total approvals', approvals)
  }
})
