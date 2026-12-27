import casesA from '../../backend/benchmark/issues_zh/001-014.json'
import casesB from '../../backend/benchmark/issues_zh/015-027.json'
import casesC from '../../backend/benchmark/issues_zh/028-040.json'
import blindZh from './blindZh.json'
import type { CaseInfo } from './types'

// Read the same Chinese reports as the paired prompt experiment. The workbench
// still uses the archived English issue when launching a built-in project.
export const chineseIssues: Readonly<Record<string,string>> = { ...casesA, ...casesB, ...casesC, ...blindZh }

export function IssueText({ info }: { info: CaseInfo }) {
  const translated = chineseIssues[info.id]
  return <div className="rp-issue-text">
    {translated && <div><span>中文转述</span><p lang="zh-CN">{translated}</p></div>}
    <div><span>英文原题</span><p lang="en">{info.issue}</p></div>
  </div>
}
