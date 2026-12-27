import type { Health, RunParams } from './types'

export const API = 'http://127.0.0.1:8765'
export const portable = import.meta.env.MODE === 'portable'
const dataPath = (name: string) => import.meta.env.BASE_URL + 'data/' + (name === 'tools' ? '' : 'v3/') + name + '.json'
function embedded(name: string) {
  const source = document.getElementById('rp-data-' + name)?.textContent
  if (!source) throw new Error('离线演示缺少数据文件')
  return source
}
// One download URL for the lifetime of this static document.
export const resultsUrl = portable
  ? URL.createObjectURL(new Blob([embedded('results')], { type: 'application/json' }))
  : dataPath('results')
export const remoteRepo = 'https://github.com/eason20050822/repopilot-coding-agent'

async function request<T>(url: string, body?: unknown): Promise<T> {
  const response = await fetch(url, {
    signal: AbortSignal.timeout(10000),
    ...(body === undefined ? {} : {
      method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body),
    }),
  })
  if (!response.ok) {
    const info = await response.json().catch(() => null)
    throw new Error(typeof info?.detail === 'string' ? info.detail : '请求失败 (' + response.status + ')')
  }
  return response.json()
}

export async function loadData<T>(name: string): Promise<T> {
  return portable ? JSON.parse(embedded(name)) : request<T>(dataPath(name))
}
export const health = () => request<Health>(API + '/api/health')
export const postRun = (params: RunParams) => request<{ id: string }>(API + '/api/runs', params)
export const decide = (id: string, attempt: number, approved: boolean) =>
  request(API + '/api/runs/' + id + '/decision', { attempt, approved })
export const cancelRun = (id: string) => request(API + '/api/runs/' + id + '/cancel', {})
export const localOrigin = !portable && (location.hostname === '127.0.0.1' || location.hostname === 'localhost')

export function download(text: string, name: string) {
  const url = URL.createObjectURL(new Blob([text], { type: 'text/plain;charset=utf-8' }))
  const a = document.createElement('a')
  a.href = url
  a.download = name
  a.click()
  setTimeout(() => URL.revokeObjectURL(url), 1000)
}
