import { useEffect, useState } from 'react'
import { Box, ChevronDown, ChevronRight, FileCode2, Files, FlaskConical, FolderOpen, FunctionSquare, Network } from 'lucide-react'
import type { RepoGraph, SymbolInfo } from './types'

function TreeFile({ path, symbols, selected, pick }: {
  path: string; symbols: SymbolInfo[]; selected: string; pick: (id:string) => void
}) {
  const active = selected.startsWith(path + ':')
  const test = path.split('/').at(-1)?.startsWith('test_')
  const [open, setOpen] = useState(!test)
  useEffect(() => { if (active) setOpen(true) }, [active])
  const Arrow = open ? ChevronDown : ChevronRight
  const FileIcon = test ? FlaskConical : FileCode2
  return <div className="rp-tree-file">
    <button className="rp-file" onClick={() => setOpen(o => !o)} aria-expanded={open}>
      <Arrow size={13}/><FileIcon color={test ? 'var(--accent)' : 'var(--blue)'} size={15}/>
      <span title={path}>{path}</span>
    </button>
    {open && <div className="rp-branches">
      {symbols.map(s => {
        const Glyph = s.kind === 'class' ? Box : FunctionSquare
        return <button key={s.id} aria-pressed={s.id === selected} onClick={() => pick(s.id)} title={s.signature}
          style={{paddingLeft: 9 + 12 * (s.qualname.split('.').length - 1)}}>
          <Glyph size={13} color={s.kind === 'class' ? 'var(--warn)' : '#b89bff'}/>
          <span>{s.name}</span><small>{s.start}</small>
        </button>
      })}
      {!symbols.length && <small>无静态符号</small>}
    </div>}
  </div>
}

export default function Explorer({ graph, target, go, caseId }: {
  graph?: RepoGraph; target: string; go: (id:string) => void; caseId: string
}) {
  const [inspected, setInspected] = useState('')
  useEffect(() => setInspected(''), [target, graph])
  const selected = inspected || target
  const symbol = graph?.symbols.find(s => s.id === selected)
  return <section className="rp-pane rp-explorer" aria-label="代码索引">
    <div className="rp-pane-head"><Files size={16}/><h2>Repo Map</h2>
      <button className="rp-icon ml-auto" aria-label="在调用图中打开" title="在调用图中打开" disabled={!graph}
        onClick={() => go(selected)}><Network size={16}/></button>
    </div>
    <div className="rp-tree">
      <div className="rp-root"><FolderOpen size={15}/>{caseId ? 'case-' + caseId : 'workspace'}</div>
      {graph?.files.map(path => <TreeFile key={path} path={path} selected={selected} pick={setInspected}
        symbols={graph.symbols.filter(s => s.path === path)} />)}
      {!graph && <p className="rp-hint">等待 AST 索引…</p>}
    </div>
    {symbol && <div className="rp-symbol">
      <div>{inspected && inspected !== target ? '所选符号' : '定位符号'}<span>L{symbol.start}–{symbol.end}</span></div>
      <code>{symbol.signature || symbol.qualname}</code>
      {inspected && inspected !== target && target && <button onClick={() => setInspected('')}>返回故障位置</button>}
    </div>}
    <div className="rp-tree-meta">{graph?.files.length ?? 0} 个文件 · {graph?.symbols.length ?? 0} 个符号</div>
  </section>
}
