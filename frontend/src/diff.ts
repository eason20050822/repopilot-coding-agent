/** Display only. The server is responsible for validating and applying patches. */
export type DiffLine = {
  kind: 'same' | 'add' | 'remove'
  old?: number
  next?: number
  text: string
  noEol?: boolean
  changed?: [number, number]
}
export type Pair = { left?: DiffLine; right?: DiffLine }
export type Hunk = { header: string; lines: DiffLine[]; pairs: Pair[] }
export type DiffFile = { path: string; hunks: Hunk[]; added: number; removed: number }

// Emphasize the differing substring. Work in code points so an edit cannot split
// the two UTF-16 halves of a single character.
function emphasize(left: DiffLine, right: DiffLine) {
  const a = Array.from(left.text)
  const b = Array.from(right.text)
  const min = Math.min(a.length, b.length)
  let prefix = 0
  let suffix = 0
  while (prefix < min && a[prefix] === b[prefix]) prefix++
  while (suffix < min - prefix && a.at(-suffix - 1) === b.at(-suffix - 1)) suffix++
  // Keep a changed comparison operator together (e.g. < versus <=).
  if (prefix && /[<>=!]/.test(a[prefix - 1]) && (a[prefix] === '=' || b[prefix] === '=')) {
    prefix--
  }
  const start = a.slice(0, prefix).join('').length
  const tail = suffix ? a.slice(-suffix).join('').length : 0
  if (!start && !tail) return
  if (start + tail < left.text.length) left.changed = [start, left.text.length - tail]
  if (start + tail < right.text.length) right.changed = [start, right.text.length - tail]
}

function align(lines: DiffLine[]) {
  const rows: Pair[] = []
  let removed: DiffLine[] = []
  let added: DiffLine[] = []
  function flush() {
    for (let i = 0; i < Math.max(removed.length, added.length); i++) {
      if (removed[i] && added[i]) emphasize(removed[i], added[i])
      rows.push({ left: removed[i], right: added[i] })
    }
    removed = []
    added = []
  }
  for (const line of lines) {
    if (line.kind === 'same') {
      flush()
      rows.push({ left: line, right: line })
    } else if (line.kind === 'remove') {
      removed.push(line)
    } else {
      added.push(line)
    }
  }
  flush()
  return rows
}

const hunkPattern = /^@@ -(\d{1,8})(?:,(\d{1,8}))? \+(\d{1,8})(?:,(\d{1,8}))? @@(?: .*)?$/

/** Read hunk lengths instead of guessing whether a --- line begins a new file.
 * Malformed input falls back to a raw view, never a partially parsed diff. */
export function parseDiff(diff: string): DiffFile[] {
  const rows = diff.replace(/\r\n/g, '\n').replace(/\n$/, '').split('\n')
  if (rows.length > 10000) return []
  const result: DiffFile[] = []
  let i = 0
  while (i < rows.length) {
    if (rows[i].startsWith('diff --git ')) {
      i++
      if (rows[i]?.startsWith('index ')) i++
    }
    if (!rows[i]?.startsWith('--- ') || !rows[i + 1]?.startsWith('+++ ')) return []
    const oldPath = rows[i++].slice(4).split('\t')[0]
    const newPath = rows[i++].slice(4).split('\t')[0]
    const prefixed = oldPath.startsWith('a/') && newPath.startsWith('b/')
    const path = prefixed ? newPath.slice(2) : newPath
    if (!path || path !== (prefixed ? oldPath.slice(2) : oldPath)) return []
    const file: DiffFile = { path, hunks: [], added: 0, removed: 0 }
    while (rows[i]?.startsWith('@@')) {
      const header = rows[i++]
      const match = hunkPattern.exec(header)
      if (!match) return []
      let old = Number(match[1]), next = Number(match[3])
      const oldEnd = old + Number(match[2] ?? '1')
      const nextEnd = next + Number(match[4] ?? '1')
      const lines: DiffLine[] = []
      while (old < oldEnd || next < nextEnd) {
        const raw = rows[i++]
        if (!raw || !' +-'.includes(raw[0])) return []
        const kind = raw[0] === '+' ? 'add' : raw[0] === '-' ? 'remove' : 'same'
        const line: DiffLine = { kind, text: raw.slice(1) }
        if (kind !== 'add') line.old = old++
        if (kind !== 'remove') line.next = next++
        if (kind === 'add') file.added++
        if (kind === 'remove') file.removed++
        if (rows[i] === '\\ No newline at end of file') {
          line.noEol = true
          i++
        }
        lines.push(line)
      }
      if (old !== oldEnd || next !== nextEnd || !lines.length) return []
      file.hunks.push({ header, lines, pairs: align(lines) })
    }
    if (!file.hunks.length) return []
    result.push(file)
  }
  return result
}

// Display invisible direction overrides explicitly in code and paths.
export function visible(text: string) {
  return text.replace(/[\u061c\u200e\u200f\u202a-\u202e\u2066-\u2069]/g,
    char => '\\u' + char.charCodeAt(0).toString(16).padStart(4, '0'))
}

const python = /(#.*)|((?:[rRbBuUfF]{0,2})(?:"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'))|\b(def|class|from|import|as|for|in|if|elif|else|while|or|and|not|is|try|except|finally|raise|return|yield|async|await|with|pass|lambda|break|continue|assert|match|case)\b|\b(None|True|False|self|\d+(?:\.\d+)?)\b|([A-Za-z_]\w*)(?=\s*\()|([=+\-<>*/%!:|&]+)/g
const tokenClasses = ['comment', 'string', 'keyword', 'literal', 'call', 'op']

/** A lightweight Python lexer, not an HTML generator. All text is rendered by React. */
export function highlight(text: string) {
  const tokens: { text: string; className?: string }[] = []
  if (text.length > 2048) return [{ text, className: undefined }]
  let pos = 0
  for (const match of text.matchAll(python)) {
    const start = match.index
    if (start > pos) tokens.push({ text: text.slice(pos, start) })
    const group = match.slice(1).findIndex(value => value !== undefined)
    tokens.push({ text: match[0], className: 'dv-' + tokenClasses[group] })
    pos = start + match[0].length
  }
  if (pos < text.length) tokens.push({ text: text.slice(pos) })
  return tokens
}
