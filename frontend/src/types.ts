export const VERSIONS = ['v1', 'v2', 'v3'] as const
export type Version = (typeof VERSIONS)[number]
export const parseVersion = (value?: string | null): Version => VERSIONS.find(v => v === value) ?? 'v3'
export type Candidate = {
  rule: string; target: string; line: number; sites: number; score: number
  failed_hits: number; passed_hits: number; reason: string
}
export type Category = 'boundary' | 'state' | 'async' | 'parsing' | 'regression'
export type CaseInfo = { id: string; category: Category; title: string; issue: string }
export type SymbolInfo = {
  id: string; path: string; name: string; qualname: string; start: number; end: number
  kind: string; signature: string
}
export type Edge = { source: string; target: string; line: number }
export type RepoGraph = {
  files: string[]; symbols: SymbolInfo[]; calls: Edge[]; imports: Edge[]; warnings: string[]
}
export const STEPS = [
  ['INDEX_REPO', '索引'], ['REPRODUCE_BUG', '复现'], ['LOCALIZE', '定位'],
  ['PLAN_PATCH', '规划'], ['GENERATE_DIFF', '补丁'], ['HITL_APPROVAL', '审批'],
  ['APPLY_AND_VERIFY', '验证'], ['SELF_HEAL_REFLECT', '反思'], ['FINAL_REPORT', '报告'],
] as const
export type Stage = (typeof STEPS)[number][0]
export type Strategy = 'Baseline-SingleFile' | 'SingleShot-AST' | 'RepoPilot-Full'
export type Attempt = {
  number: number; target: string; rule: string; diff: string; syntax_ok: boolean
  applied: boolean; rolled_back: boolean; passed: boolean; regressions: string[]
  failures: string[]; detail: string; reflection: string
}
export type Status = 'passed' | 'failed' | 'rejected' | 'clean' | 'error' | 'cancelled'
export type Report = {
  status: Status; summary: string; strategy: Strategy; version: Version
  runner: string; engine: string; baseline_passed: string[]; baseline_failed: string[]
  attempts: Attempt[]; full_tokens: number; context_tokens: number; duration_ms: number
  diff: string; export_diff?: string
}
export type TraceEvent = {
  seq: number; node: Stage; kind: 'enter' | 'info' | 'line' | 'approval' | 'result'
  attempt: number; message: string; elapsed_ms: number
  data: {
    execution?: Pick<Report, 'version' | 'runner' | 'engine' | 'strategy'> & { hitl: boolean }
    graph?: RepoGraph; repo_map?: string; targets?: string[]; target?: string; rule?: string
    context_tokens?: number; full_tokens?: number; diff?: string; passed?: string[]
    failed?: string[]; skipped?: string[]; duration_ms?: number; returncode?: number
    timed_out?: boolean; rolled_back?: boolean; regressions?: string[]; syntax_ok?: boolean
    evidence?: string; approved?: boolean; blocked?: boolean; report?: Report
    candidates?: Candidate[]
  }
}
export type RunParams = {
  case_id?: string; path?: string; issue?: string; hitl: boolean; engine: 'local' | 'remote'
  version?: Version
}
export type Replay = { case: CaseInfo; events: TraceEvent[] }
export type RunRow = {
  id: string; title: string; created_at: string; status: Status | 'running' | 'waiting'
  case_id: string | null
}
export type Health = { remote_configured: boolean; model: string; version: string; trusted_count: number }
export const CATEGORIES: Record<Category, string> = {
  boundary: '算法边界', state: '跨文件状态', async: '并发缓存', parsing: '解析与类型', regression: '回归陷阱',
}
