import type { CaseInfo, Report, Strategy } from './types'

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
  cases: CaseInfo[]; versions: { v1: Experiment; v2?: Experiment }
}
