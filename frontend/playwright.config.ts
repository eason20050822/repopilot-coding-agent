import { defineConfig } from '@playwright/test'
import { existsSync } from 'node:fs'
import { resolve } from 'node:path'

const baseURL = 'http://127.0.0.1:4173'
const live = process.env.REPOPILOT_LIVE === '1'
const envPython = resolve('..', '.venv', process.platform === 'win32' ? 'Scripts/python.exe' : 'bin/python')
const python = existsSync(envPython) ? '"' + envPython + '"' : 'python'

export default defineConfig({
  testDir: 'e2e',
  testIgnore: live ? [] : ['**/live.spec.ts'],
  forbidOnly: Boolean(process.env.CI),
  fullyParallel: true,
  workers: process.env.CI ? 2 : 3,
  timeout: 30_000,
  expect: { timeout: 7_000 },
  use: {
    baseURL,
    browserName: 'chromium',
    locale: 'zh-CN',
    viewport: { width: 1440, height: 900 },
    trace: 'retain-on-failure',
    screenshot: 'only-on-failure',
  },
  webServer: [{
    command: 'npm run preview',
    url: baseURL,
    reuseExistingServer: false,
    timeout: 30_000,
  }, ...(live ? [{
    command: python + ' -m scripts.browser_server',
    cwd: resolve('..'),
    url: 'http://127.0.0.1:8765/api/health',
    reuseExistingServer: false,
    timeout: 30_000,
  }] : [])],
})
