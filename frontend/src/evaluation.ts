import { VERSIONS, type CaseInfo, type Report, type Strategy, type Version } from './types'
import { validPools, validTransfer, type Pools, type Transfer } from './evidence'
import { validHarness, type Harness } from './harness'

export const STRATEGIES: Strategy[] = ['Baseline-SingleFile', 'SingleShot-AST', 'RepoPilot-Full']
export type Metrics = {
  total: number; solved_first: number; solved: number
  pass1: number; pass3: number; regression_rate: number; avg_attempts: number
  syntax_rate: number; token_saving: number; proposed: number; regressions: number
}
export type Experiment = {
  metrics: Record<Strategy, Metrics>
  runs: Record<string, Record<Strategy, Report>>
}
export type Evaluation = {
  schema: number; generated_at: string; source_sha256: string
  environment: Record<string, string>
  cases: CaseInfo[]; versions: Record<Version, Experiment>
  splits: Record<'foundation' | 'extension' | 'blind', string[]>
  solver_sha256: string; blind_sha256: string; freeze_commit: string
}
type AuditRow = { tests: number; failed: number; before: number }
export const modelArms = ['native', 'function', 'body'] as const
export type ModelArm = typeof modelArms[number]
export type ModelStep = {
  state: 'passed' | 'blocked' | 'rolled_back'
  reason: string; hash: string; regressions: number; diff: string
}
export type ModelData = {
  solver_sha256: string; blind_sha256: string; model: string
  study_sha256: string; body_sha256: string; weights_sha256: string
  arms: Record<ModelArm, {
    title: string; verified: number; projects_applied: number; blocked: Record<string, number>; pytest: number
    metrics: Metrics & {
      applied: number; compiled: number; rollbacks: number; timeouts: number
      prompt_tokens: number; completion_tokens: number
    }
    runs: Record<string, { passed: boolean; accepted: boolean | null; attempts: ModelStep[] }>
  }>
}
type Review = {
  invariant: string; v2: string; v3: string; check: string
}
export type Diagnostics = {
  model?: ModelData
  harness?: Harness
  pools?: Pools
  transfer?: Transfer
  source_sha256: string; solver_sha256: string; blind_sha256: string; generated_at: string
  reviews: Record<string, Review>
  accepted: Record<Version, Record<string, AuditRow>>
  controls: { title: string; foundation: number; extension: number; blind: number; regressions: number; proposed: number; lost: string[]; gained: string[] }[]
  family_rates: Record<Version, number>
  families: Record<string, Record<Version, number> & { ids: string[] }>
  variants: { title: string; solved: number; first: number; regressions: number }[]
  intervals: Record<Version, [number, number]>
}

// An incomplete companion file must not turn missing evidence into a zero score.
const count = (n: unknown) => Number.isSafeInteger(n) && Number(n) >= 0
const percent = (n: unknown) => typeof n === 'number' && n >= 0 && n <= 100
const label = (s: unknown) => typeof s === 'string' && s.trim().length > 0

function compatibleModel(model: ModelData | undefined, data: Evaluation) {
  if (!model || model.solver_sha256 !== data.solver_sha256 || model.blind_sha256 !== data.blind_sha256) return false
  return modelArms.every(key => {
    const arm = model.arms?.[key], m = arm?.metrics
    if (!label(arm?.title) || m?.total !== data.splits.blind.length || !arm.blocked ||
      ![m.applied, m.compiled, m.proposed, m.prompt_tokens, m.completion_tokens, m.regressions,
        m.solved, m.rollbacks, arm.verified, arm.projects_applied, ...Object.values(arm.blocked)].every(count)) return false
    const rows = data.splits.blind.map(i => arm.runs?.[i])
    if (!rows.every(r => Array.isArray(r?.attempts) && r.attempts.length >= 1 && r.attempts.length <= 3 &&
      r.attempts.every(s => ['passed','blocked','rolled_back'].includes(s?.state) && typeof s.reason === 'string'
        && count(s.regressions) && typeof s.diff === 'string' && typeof s.hash === 'string' && /^[0-9a-f]{64}$/.test(s.hash))
      && typeof r.passed === 'boolean' && r.passed === r.attempts.some(s => s.state === 'passed')
      && (r.passed ? typeof r.accepted === 'boolean' : r.accepted === null))) return false
    const steps = rows.flatMap(r => r.attempts)
    return m.proposed === steps.length && m.applied === steps.filter(s => s.state !== 'blocked').length &&
      m.compiled === m.applied && arm.pytest === m.total + m.compiled &&
      arm.projects_applied === rows.filter(r => r.attempts.some(s => s.state !== 'blocked')).length &&
      m.rollbacks === steps.filter(s => s.state === 'rolled_back').length &&
      m.solved === rows.filter(r => r.passed).length && arm.verified === rows.filter(r => r.accepted).length &&
      Object.values(arm.blocked).reduce((n,v) => n+v,0) === m.proposed - m.applied
  })
}

export function pairedDiagnostics(extra: Diagnostics | undefined, data: Evaluation): Diagnostics | undefined {
  if (!extra || extra.source_sha256 !== data.source_sha256 || extra.solver_sha256 !== data.solver_sha256 ||
    extra.blind_sha256 !== data.blind_sha256 || extra.generated_at !== data.generated_at ||
    !Array.isArray(extra.controls) || !extra.controls.length || !Array.isArray(extra.variants) || !extra.variants.length ||
    !extra.families || !Object.keys(extra.families).length) return
  if (!extra.controls.every(r => label(r?.title) && [r.foundation,r.extension,r.blind,r.regressions,r.proposed].every(count)) ||
      !extra.variants.every(r => label(r?.title) && [r.solved,r.first,r.regressions].every(count))) return
  for (const id of data.splits.extension.concat(data.splits.blind)) {
    const note = extra.reviews?.[id]
    if (!note || ![note.invariant,note.v2,note.v3,note.check].every(label)) return
  }
  for (const version of VERSIONS) {
    const span = extra.intervals?.[version]
    if (!percent(extra.family_rates?.[version]) || !Array.isArray(span) || span.length !== 2 ||
        !span.every(percent) || span[0] > span[1] || !extra.accepted?.[version]) return
    for (const {id} of data.cases) {
      const audit = extra.accepted[version][id]
      const won = data.versions[version].runs[id]['RepoPilot-Full'].status === 'passed'
      if (won !== Boolean(audit) || (audit !== undefined && (!audit || ![audit.tests,audit.failed,audit.before].every(count)
          || !audit.tests || Math.max(audit.before,audit.failed) > audit.tests))) return
    }
  }
  const model = compatibleModel(extra.model, data) ? extra.model : undefined
  const transfer = validTransfer(extra.transfer) ? extra.transfer : undefined
  return {
    ...extra,
    model, transfer,
    harness: validHarness(extra.harness, data, model, transfer) ? extra.harness : undefined,
    pools: validPools(extra.pools, data) ? extra.pools : undefined,
  }
}
