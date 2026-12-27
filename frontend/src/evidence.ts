import type { Evaluation } from './evaluation'

export type Candidate = {
  sha256: string; diff: string; target: string; rule: string; tried: boolean
  ranks: [number, number, number][]; status: 'passed' | 'failed' | 'timeout' | 'collection'
  passed: number; failed: string[]; regressions: number
  extra: {tests: number; failed: number} | null
}
export type Pool = {
  version: 'v2' | 'v3'; total: number; tried: number; original: number; accepted: number
  collection: number; timeout: number; archive: string; runs: Record<string, Candidate[]>
}
export type Pools = Record<'extension' | 'blind', Pool>
export const methods = ['v2', 'v3', 'body'] as const
type TransferMode = typeof methods[number]
type TransferRun = {attempts: number; passed: boolean; accepted: boolean | null}
export type Transfer = {
  commit: string; counts: {passed:number; failed:number; skipped:number}
  arms: Record<TransferMode, {
    total:number; solved:number; first:number; proposed:number; accepted:number
    compiled:number; rolled_back:number; regressions:number
  }>
  runs: Record<string, {active:number; skipped:number} & Record<TransferMode, TransferRun>>
}

const natural = (n:unknown) => Number.isSafeInteger(n) && Number(n) >= 0
const present = (s:unknown) => typeof s === 'string' && s.trim().length > 0

function validCandidate(c:Candidate) {
  return c && /^[a-f0-9]{64}$/.test(c.sha256) && [c.target,c.rule,c.diff].every(present) &&
    typeof c.tried === 'boolean' && natural(c.passed) && natural(c.regressions) &&
    ['passed','failed','timeout','collection'].includes(c.status) &&
    Array.isArray(c.failed) && c.failed.every(present) &&
    Array.isArray(c.ranks) && c.ranks.every(row => Array.isArray(row) && row.length === 3 &&
      row.every(Number.isSafeInteger) && row[0] >= 1 && row[0] <= 3 && row[1] >= 1) &&
    (c.status === 'passed' ? !c.failed.length && c.extra && natural(c.extra.tests) && c.extra.tests > 0 &&
      natural(c.extra.failed) && c.extra.failed <= c.extra.tests : c.extra === null)
}

export function validPools(pools: Pools | undefined, data:Evaluation) {
  return pools && (['extension','blind'] as const).every(group => {
    const pool = pools[group], ids = data.splits[group]
    if (pool?.version !== (group === 'extension' ? 'v2' : 'v3') ||
        pool.archive !== (group === 'extension' ? 'candidate_audit.json' : 'blind_candidates.json') ||
        !pool.runs || Object.keys(pool.runs).length !== ids.length) return false
    for (const id of ids) {
      const items = pool.runs[id], base = data.versions[pool.version].runs[id]['RepoPilot-Full']
      if (!Array.isArray(items) || !items.every(validCandidate) ||
          new Set(items.map(s => s.sha256)).size !== items.length ||
          items.filter(s => s.tried).length !== base.attempts.length ||
          !base.attempts.every(a => items.some(s => s.tried && a.diff === s.diff && a.passed === (s.status === 'passed')))) return false
    }
    const all = ids.flatMap(id => pool.runs[id])
    return all.length === pool.total && pool.tried === all.filter(a => a.tried).length &&
      pool.original === all.filter(a => a.status === 'passed').length &&
      pool.accepted === all.filter(a => a.extra?.failed === 0).length &&
      pool.collection === all.filter(a => a.status === 'collection').length &&
      pool.timeout === all.filter(a => a.status === 'timeout').length
  })
}

export function validTransfer(data: Transfer | undefined) {
  if (!data || !/^[a-f0-9]{40}$/.test(data.commit) || !data.runs || !data.arms || !data.counts) return false
  const rows = Object.values(data.runs)
  const counts = data.counts
  if (rows.length !== 22 || ![counts.passed,counts.failed,counts.skipped].every(natural) ||
      !rows.every(row => natural(row?.active) && natural(row?.skipped)) ||
      rows.reduce((n,r)=>n+r.active,0) !== counts.failed + counts.passed ||
      rows.reduce((n,r)=>n+r.skipped,0) !== counts.skipped) return false
  return methods.every(k => {
    const m = data.arms[k], runs = rows.map(row => row[k])
    if (m?.total !== rows.length || ![m.compiled,m.rolled_back,m.regressions].every(natural) ||
        !runs.every(r => natural(r?.attempts) && r.attempts <= 3 && typeof r.passed === 'boolean' &&
          (r.passed ? typeof r.accepted === 'boolean' && r.attempts > 0 : r.accepted === null))) return false
    return m.proposed === runs.reduce((n,r)=>n+r.attempts,0) &&
      m.solved === runs.filter(r=>r.passed).length && m.accepted === runs.filter(r=>r.accepted).length &&
      m.first === runs.filter(r=>r.passed && r.attempts === 1).length
  })
}
