import type { Evaluation, ModelData } from './evaluation'
import type { Transfer } from './evidence'

type Attempt = {
  state: 'passed' | 'blocked' | 'rolled_back'
  reason: string; hash: string; diff?: string; cleaning: string[]
  answer?: string; feedback?: string
  edits: number; compiled: boolean; applied: boolean; ready: boolean; decoded: boolean
  fixed: number; regressions: number; duplicate: boolean; elapsed: number
  usage: { prompt_tokens: number; completion_tokens: number }
}
type Run = {
  attempts: Attempt[]; passed: boolean; accepted: boolean | null; note: string
  additional?: number; failed_after?: number
}
export type Cohort = {
  python: string
  runs: Record<string, Run>
  metrics: {
    total: number; proposed: number; decoded: number; ready: number; applied: number
    compiled: number; duplicate: number; cleaned: number; pairs: number; tested: number
    first: number; solved: number; accepted: number; regressions: number; rollbacks: number
    timeouts: number; pytest: number; inference_ms: number; prompt_tokens: number; completion_tokens: number
  }
}
export type Harness = {
  protocol_at: string; first_request_at: string; published_at: string
  weights_sha256: string; protocol_commit: string; harness_sha256: string
  archive_sha256: string; solver_sha256: string; blind_sha256: string; quix_commit: string
  history: {
    top_three: { nested_definition: number; unclosed_string: number; unchanged_ast: number }
    regression_proposals: number; compiled: number
  }
  projects: Cohort; quixbugs: Cohort
}

const count = (n: unknown) => Number.isSafeInteger(n) && Number(n) >= 0
const digest = (s: unknown) => typeof s === 'string' && /^[a-f0-9]{64}$/.test(s)

function validRun(r: Run, withDiff: boolean) {
  if (!r || typeof r.note !== 'string' || !r.note.trim() || typeof r.passed !== 'boolean' ||
      !Array.isArray(r.attempts) || r.attempts.length < 1 || r.attempts.length > 3) return false
  if (r.passed) {
    if (typeof r.accepted !== 'boolean' || !count(r.additional) || !r.additional ||
        !count(r.failed_after) || r.failed_after! > r.additional || r.accepted !== (r.failed_after === 0)) return false
  } else if (r.attempts.length !== 3 || r.accepted !== null || r.additional != null || r.failed_after != null) return false
  const prior = new Set<string>()
  return r.attempts.every((a, index) => {
    const win = r.passed && index === r.attempts.length - 1
    if (!a || typeof a.reason !== 'string' || win !== (a.reason === '') ||
        ![a.ready, a.applied, a.compiled, a.decoded, a.duplicate].every(v => typeof v === 'boolean') ||
        ![a.edits, a.fixed, a.regressions, a.elapsed, a.usage?.prompt_tokens, a.usage?.completion_tokens].every(count) ||
        !a.elapsed || !a.usage.prompt_tokens || a.usage.completion_tokens > 2048 || a.edits > 2 ||
        !Array.isArray(a.cleaning) || a.cleaning.some(s => typeof s !== 'string') ||
        (a.ready ? !digest(a.hash) || !a.edits || !a.decoded : a.hash !== '') ||
        (withDiff && (typeof a.diff !== 'string' || Boolean(a.diff) !== a.ready)) ||
        (withDiff && (typeof a.answer !== 'string' || typeof a.feedback !== 'string' || win !== !a.feedback)) ||
        (a.applied && !a.ready) || (a.compiled && !a.applied) ||
        (win && (!a.compiled || a.regressions > 0)) || a.duplicate !== prior.has(a.hash) ||
        a.state !== (win ? 'passed' : a.applied ? 'rolled_back' : 'blocked')) return false
    if (a.hash) prior.add(a.hash)
    return true
  })
}

// Do not turn a missing run, a partial wave or an unmatched denominator into a score.
function validCohort(group: Cohort, keys: string[], withDiff: boolean) {
  if (!group?.runs || !group.metrics || Object.keys(group.runs).length !== keys.length) return false
  const rows = keys.map(key => group.runs[key])
  if (!rows.every(r => validRun(r, withDiff))) return false
  const all = rows.flatMap(r => r.attempts)
  const m = group.metrics
  return m.total === rows.length && m.proposed === all.length &&
    (['applied','compiled','ready','decoded','duplicate'] as const).every(k => m[k] === all.filter(a => a[k]).length) &&
    m.cleaned === all.filter(a => a.cleaning.some(c => c !== 'reindent')).length &&
    m.pairs === all.filter(a => a.ready && a.edits === 2).length &&
    m.tested === rows.filter(r => r.attempts.some(a => a.compiled)).length &&
    m.first === rows.filter(r => r.passed && r.attempts.length === 1).length &&
    m.solved === rows.filter(r => r.passed).length && m.accepted === rows.filter(r => r.accepted).length &&
    m.regressions === rows.filter(r => r.attempts.some(a => a.regressions)).length &&
    m.rollbacks === all.filter(a => a.state === 'rolled_back').length &&
    m.timeouts === all.filter(a => a.reason === 'timeout').length && m.pytest === m.total + m.compiled &&
    m.inference_ms === all.reduce((n,a) => n + a.elapsed, 0) &&
    (['prompt_tokens','completion_tokens'] as const).every(k => m[k] === all.reduce((n,a) => n + a.usage[k], 0))
}

export function validHarness(h: Harness | undefined, data: Evaluation, model?: ModelData, transfer?: Transfer) {
  if (!h || !model || !transfer || !h.history?.top_three ||
      !(Date.parse(h.protocol_at) < Date.parse(h.first_request_at) &&
        Date.parse(h.first_request_at) < Date.parse(h.published_at)) ||
      h.weights_sha256 !== model.weights_sha256 || h.solver_sha256 !== data.solver_sha256 ||
      h.blind_sha256 !== data.blind_sha256 || h.quix_commit !== transfer.commit ||
      ![h.archive_sha256, h.harness_sha256, h.weights_sha256].every(digest) ||
      !/^[a-f0-9]{40}$/.test(h.protocol_commit)) return false
  const old = model.arms.body
  const causes = h.history.top_three
  return causes.nested_definition === old.blocked.invalid && causes.unclosed_string === old.blocked.syntax &&
    causes.unchanged_ast === old.blocked.unchanged && old.metrics.compiled === h.history.compiled &&
    h.history.regression_proposals === Object.values(old.runs).flatMap(r => r.attempts).filter(a => a.regressions).length &&
    validCohort(h.projects, data.splits.blind, true) && validCohort(h.quixbugs, Object.keys(transfer.runs), false)
}
