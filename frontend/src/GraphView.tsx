import { useId, useLayoutEffect, useMemo, useRef, useState } from 'react'
import {
  ArrowDownLeft, ArrowUpRight, Box, ChevronRight, Crosshair, FileCode2, FlaskConical,
  FunctionSquare, Maximize, Minus, Network, Plus, Search, X,
} from 'lucide-react'
import type { Edge, RepoGraph, SymbolInfo } from './types'
import './GraphView.css'

type Props = { graph: RepoGraph; target: string; title: string }
type Item = { id: string; path: string; label: string; symbol?: SymbolInfo }
type Position = { column: number; x: number; y: number }
type Relation = Edge & { imported: boolean; lines: number[] }

const ROW = 39
const HEAD = 44
const MAX_MODULES = 6
const MAX_SYMBOLS = 24
const isTest = (path: string) => /(^|\/)(tests?\/|test_|conftest\.py)|_tests?\.py$/i.test(path)
const basename = (path: string) => path.split('/').at(-1) || path
const kind = (item: Item) => {
  if (!item.symbol) return '模块'
  const type = item.symbol.kind
  if (type === 'class') return '类'
  return (type.startsWith('async') ? '异步' : '') + (type.endsWith('method') ? '方法' : '函数')
}

function Icon({ item }: { item: Item }) {
  const Glyph = !item.symbol ? (isTest(item.path) ? FlaskConical : FileCode2)
    : item.symbol.kind === 'class' ? Box : FunctionSquare
  return <Glyph size={15} className={item.symbol?.kind === 'class' ? 'rpgraph-class' : ''} />
}

// A module's header is also a node. Group duplicate calls, retaining every call site.
function indexGraph(graph: RepoGraph) {
  const byId = new Map<string, Item>()
  const members = new Map<string, Item[]>()
  for (const path of graph.files) {
    byId.set(path, { id: path, path, label: basename(path) })
    members.set(path, [])
  }
  for (const symbol of graph.symbols) {
    const item = { id: symbol.id, path: symbol.path, label: symbol.name, symbol }
    byId.set(item.id, item)
    members.get(symbol.path)?.push(item)
  }
  const links = new Map<string, Relation>()
  const importedBy = new Map<string, number>()
  for (const [imported, group] of [[true, graph.imports], [false, graph.calls]] as const) {
    for (const edge of group) {
      if (!byId.has(edge.source) || !byId.has(edge.target)) continue
      const key = edge.source + '\0' + edge.target
      const link = links.get(key)
      if (link) link.lines.push(edge.line)
      else {
        links.set(key, { ...edge, imported, lines: [edge.line] })
        if (imported) importedBy.set(edge.target, (importedBy.get(edge.target) || 0) + 1)
      }
    }
  }
  return { byId, members, links: Array.from(links.values()), importedBy }
}
type Index = ReturnType<typeof indexGraph>

function arrange(index: Index, selected: Item, located: Item | undefined, tests: boolean,
                 width: number) {
  const vertical = width < 756
  const neighbours = new Set<string>()
  for (const link of index.links) {
    if (link.source === selected.id) neighbours.add(link.target)
    if (link.target === selected.id) neighbours.add(link.source)
  }
  const around = new Set(Array.from(neighbours, id => index.byId.get(id)?.path))
  const priority = (p: string) => p === selected.path ? 0 : p === located?.path ? 1
    : around.has(p) ? 2 : isTest(p) ? 4 : 3
  // Keep large user projects responsive. Search and the inspector still cover the full index.
  const files = Array.from(index.members.keys()).filter(p => tests || !isTest(p))
  const visible = files.sort((a, b) => priority(a) - priority(b)).slice(0, MAX_MODULES)
  visible.sort((a, b) => Number(isTest(b)) - Number(isTest(a))
    || (index.importedBy.get(a) || 0) - (index.importedBy.get(b) || 0) || a.localeCompare(b))
  const gap = 68
  const cardWidth = vertical ? Math.max(195, Math.min(360, width - 82))
    : Math.max(180, Math.min(270, Math.floor((width - 80 - gap * (visible.length - 1)) / visible.length)))
  let limited = visible.length < files.length
  const panels = visible.map(path => {
    const entries = index.members.get(path)!
    const score = (id: string) => id === selected.id ? 0 : id === located?.id ? 1 : neighbours.has(id) ? 2 : 3
    if (entries.length > MAX_SYMBOLS) limited = true
    const items = entries.length <= MAX_SYMBOLS ? entries : [...entries]
      .sort((a, b) => score(a.id) - score(b.id)).slice(0, MAX_SYMBOLS)
      .sort((a, b) => a.symbol!.start - b.symbol!.start)
    return { file: index.byId.get(path)!, items, height: HEAD + ROW * items.length, x: 0, y: 0 }
  })
  const maxHeight = Math.max(...panels.map(panel => panel.height), 230)
  const positions = new Map<string, Position>()
  let top = 28
  panels.forEach((panel, column) => {
    panel.x = 40 + (vertical ? 0 : (cardWidth + gap) * column)
    panel.y = vertical ? top : 72 + (maxHeight - panel.height) / 2
    top += panel.height + 34
    const { x, y } = panel
    positions.set(panel.file.id, { x, y: y + HEAD / 2, column })
    panel.items.forEach((item, i) => {
      positions.set(item.id, { x, y: y + HEAD + (i + 0.5) * ROW, column })
    })
  })
  const height = vertical ? top : maxHeight + 116
  const span = vertical ? cardWidth + 80 : (cardWidth + gap) * panels.length - gap + 80
  return { panels, positions, height, span, cardWidth, vertical, limited }
}

// Curves stay in the gutters. Long edges bypass intermediate modules along the top rail.
function route(a: Position, b: Position, w: number, vertical: boolean, edge: Relation) {
  const gap = Math.abs(a.column - b.column)
  const offset = 15 + edge.line % 6 * 3
  if (vertical || gap === 0) {
    const left = vertical && (gap === 0 || edge.imported)
    const x = left ? a.x : a.x + w
    const rail = x + (left ? -offset : offset)
    const end = b.y === a.y ? b.y + 8 : b.y
    const start = b.y === a.y ? a.y - 8 : a.y
    return `M${x},${start} C${rail},${start} ${rail},${start} ${rail},${start + Math.sign(end-start) * 8}
      L${rail},${end - Math.sign(end-start) * 8} Q${rail},${end} ${x},${end}`
  }
  const dir = a.column < b.column ? 1 : -1
  const x = a.x + (dir > 0 ? w : 0)
  const end = b.x + (dir > 0 ? 0 : w)
  if (gap === 1) return `M${x},${a.y} C${x + dir * 40},${a.y} ${end - dir * 40},${b.y} ${end},${b.y}`
  const from = x + dir * offset
  const to = end - dir * offset
  const rail = 12 + edge.line % 7 * 7
  return `M${x},${a.y} Q${from},${a.y} ${from},${a.y - 12} V${rail + 10}
    Q${from},${rail} ${from + dir * 10},${rail} H${to - dir * 10}
    Q${to},${rail} ${to},${rail + 10} V${b.y - 12} Q${to},${b.y} ${end},${b.y}`
}

function Inspector({ item, index, located, select }: {
  item: Item; index: Index; located?: Item; select: (item: Item) => void
}) {
  const symbol = item.symbol
  const members = index.members.get(item.path) ?? []
  const owner = symbol && members.find(m => m.symbol?.qualname === symbol.qualname.split('.').slice(0,-1).join('.'))
  const siblings = symbol?.kind === 'class' ? members.filter(m =>
    m.symbol?.qualname.startsWith(symbol.qualname+'.') && m.symbol?.kind.endsWith('method')) : []
  return <aside className="rpgraph-inspector" aria-label="节点详情">
    <div className="rpgraph-info">
      <div className="rpgraph-kind"><Icon item={item} />{kind(item)}
        {located?.id === item.id && <span><Crosshair size={13} /> Agent 定位</span>}
      </div>
      <h3>{symbol?.qualname || item.label}</h3>
      <button onClick={() => select(index.byId.get(item.path)!)} disabled={!symbol}
        className="rpgraph-path">{item.path}{symbol && ` · L${symbol.start}–${symbol.end}`}</button>
      {symbol && <pre>{symbol.signature}</pre>}
      {owner && <button className="rpgraph-owner" onClick={() => select(owner)}>
        所属{kind(owner)} <Icon item={owner} /> {owner.label} <ChevronRight size={14}/>
      </button>}
    </div>
    {(['source', 'target'] as const).map(side => {
      const incoming = side === 'source'
      const edges = index.links.filter(e => (incoming ? e.target : e.source) === item.id)
      const label = symbol ? (incoming ? '调用方' : '调用目标') : (incoming ? '导入此模块' : '导入的模块')
      return <div className="rpgraph-refs" key={side}>
        <h4>{incoming ? <ArrowDownLeft size={15} /> : <ArrowUpRight size={15} />}{label}
          <span>{edges.length}</span>
        </h4>
        {!edges.length && <p>未发现静态{symbol ? '调用' : '导入'}</p>}
        {edges.map(edge => {
          const other = index.byId.get(edge[side])!
          return <button key={other.id} onClick={() => select(other)} title={other.id}>
            <span>{other.symbol?.qualname ?? other.path}
              <small>{basename(index.byId.get(edge.source)!.path)} · {edge.lines.map(n => 'L'+n).join(', ')}</small>
            </span><ChevronRight size={14} />
          </button>
        })}
      </div>
    })}
    {!!siblings.length && <div className="rpgraph-refs">
      <h4><FunctionSquare size={15} />类方法<span>{siblings.length}</span></h4>
      {siblings.map(child => <button key={child.id} onClick={() => select(child)}>
        <span>{child.label} · L{child.symbol?.start}</span><ChevronRight size={14} />
      </button>)}
    </div>}
  </aside>
}

export default function GraphView(props: Props) {
  if (!props.graph?.files.length) return <div className="rpgraph-empty"><Network size={24} />
    暂无图谱，完成仓库索引后可查看调用关系。</div>
  return <GraphExplorer key={props.title + props.target} {...props} />
}

function GraphExplorer({ graph, target, title }: Props) {
  const uid = useId().replace(/[^a-z0-9]/gi, '')
  const index = useMemo(() => indexGraph(graph), [graph])
  const located = index.byId.get(target) ?? index.byId.get(target.split(':')[0])
  const [choice, setChoice] = useState(located?.id || '')
  const selected = index.byId.get(choice) ?? index.byId.get(graph.files[0])!
  const [tests, setTests] = useState(true)
  const [term, setTerm] = useState('')
  const [zoom, setZoom] = useState(1)
  const [recenter, setRecenter] = useState(0)
  const [width, setWidth] = useState(900)
  const viewport = useRef<HTMLDivElement>(null)
  const drag = useRef<{x: number; y: number} | null>(null)
  const matches = useMemo(() => term.trim() ? Array.from(index.byId.values())
    .filter(item => item.id.toLowerCase().includes(term.trim().toLowerCase())).slice(0, 8) : [], [term, index])
  const layout = useMemo(() => arrange(index, selected, located, tests, width),
    [index, selected, located, tests, width])
  const { panels, positions, span, height, cardWidth, vertical } = layout
  const links = index.links.filter(e => positions.has(e.source) && positions.has(e.target))
  const touches = (e: Relation) => e.source === selected.id || e.target === selected.id
  const neighbours = new Set(links.filter(touches).flatMap(e => [e.source, e.target]))
  const select = (item: Item) => {
    if (isTest(item.path)) setTests(true)
    setTerm('')
    setChoice(item.id)
    setRecenter(n => n + 1)
  }
  useLayoutEffect(() => {
    const pane = viewport.current!
    const resize = new ResizeObserver(() => setWidth(pane.clientWidth))
    resize.observe(pane)
    return () => resize.disconnect()
  }, [])
  useLayoutEffect(() => {
    const pane = viewport.current!
    const pos = positions.get(selected.id)
    if (!pos) return
    pane.scrollTo((pos.x + cardWidth / 2) * zoom - width / 2, pos.y * zoom - pane.clientHeight / 2)
  }, [positions, selected.id, cardWidth, width, zoom, recenter])

  return <section className="rpgraph">
    <header className="rpgraph-header">
      <div><h2>调用图谱</h2><p>{title}</p></div>
      <div className="rpgraph-metrics">
        {[['文件', graph.files.length], ['符号', graph.symbols.length], ['调用点', graph.calls.length],
          ['导入', graph.imports.length]].map(([label, value]) =>
          <span key={label}><b>{value}</b>{label}</span>)}
      </div>
    </header>
    <div className="rpgraph-shell">
      <div className="rpgraph-main">
        <div className="rpgraph-tools">
          <div className="rpgraph-find" onBlur={e => {
            if (!e.currentTarget.contains(e.relatedTarget)) setTerm('')
          }} onKeyDown={e => { if (e.key === 'Escape') setTerm('') }}>
            <Search size={15} />
            <input type="text" aria-label="搜索文件或符号" placeholder="搜索文件或符号"
              value={term} onChange={e => setTerm(e.target.value)}
              onKeyDown={e => { if (e.key === 'Enter' && matches.length) select(matches[0]) }} />
            {term && <button aria-label="清空搜索" onClick={() => setTerm('')}><X size={14} /></button>}
            {term.trim() && <div className="rpgraph-options">
              {!matches.length && <p>未找到匹配项</p>}
              {matches.map(item => <button key={item.id} onClick={() => select(item)}>
                <Icon item={item} />{item.id}
              </button>)}
            </div>}
          </div>
          <label><input type="checkbox" checked={tests} onChange={e => {
            if (!e.target.checked && isTest(selected.path)) {
              const first = graph.files.find(p => !isTest(p))
              if (!first) return
              select(index.byId.get(first)!)
            }
            setTests(e.target.checked)
          }} />显示测试</label>
          {located && <button className="rpgraph-jump" onClick={() => select(located)}>
            <Crosshair size={15} />定位故障
          </button>}
        </div>
        <div className="rpgraph-viewport" ref={viewport} tabIndex={0} aria-label="依赖图，可拖动画布"
          onPointerDown={e => {
            if (e.pointerType !== 'mouse' || e.button !== 0 || (e.target as Element).closest('button')) return
            const pane = e.currentTarget
            drag.current = { x: e.clientX + pane.scrollLeft, y: e.clientY + pane.scrollTop }
            pane.setPointerCapture(e.pointerId)
          }} onPointerMove={e => {
            if (drag.current) e.currentTarget.scrollTo(drag.current.x - e.clientX, drag.current.y - e.clientY)
          }} onLostPointerCapture={() => { drag.current = null }}>
          <div className="rpgraph-space" style={{ width: span * zoom, height: height * zoom }}>
            <div className="rpgraph-map" style={{ width: span, height, transform: `scale(${zoom})` }}>
              <svg aria-hidden="true" width={span} height={height}>
                <defs>{['rest', 'import', 'active'].map(style =>
                  <marker key={style} id={uid+style} markerWidth="7" markerHeight="7" refX="7"
                    refY="3.5" orient="auto" markerUnits="userSpaceOnUse">
                    <path d="M0,0 L7,3.5 L0,7 Z" fill={`var(--edge-${style})`} />
                  </marker>)}</defs>
                {links.sort((a,b) => Number(touches(a))-Number(touches(b))).map(e => {
                  const style = touches(e) ? 'active' : e.imported ? 'import' : 'rest'
                  return <path key={e.source+'→'+e.target} fill="none"
                    d={route(positions.get(e.source)!, positions.get(e.target)!, cardWidth, vertical, e)}
                    markerEnd={`url(#${uid+style})`} stroke={`var(--edge-${style})`}
                    strokeWidth={touches(e) ? 2 : 1.3} strokeDasharray={e.imported ? '5 4' : undefined} />
                })}
              </svg>
              {panels.map(({ file, items, x, y }) =>
                <div className="rpgraph-module" key={file.id} style={{ left: x, top: y, width: cardWidth }}>
                  {[file, ...items].map(item => <button key={item.id} title={item.id}
                    onClick={() => select(item)} aria-pressed={selected.id === item.id}
                    data-agent={located?.id === item.id} data-related={neighbours.has(item.id)}
                    className={item.symbol ? 'rpgraph-symbol' : 'rpgraph-file'}
                    style={{ height: item.symbol ? ROW : HEAD,
                      paddingLeft: 11 + Math.min(2, (item.symbol?.qualname.split('.').length ?? 1) - 1) * 12 }}>
                    <Icon item={item} />
                    <span>{item.label}</span>
                    {located?.id === item.id ? <Crosshair size={15} aria-label="Agent 定位" />
                      : <small>{item.symbol ? 'L'+item.symbol.start : index.members.get(item.path)?.length}</small>}
                  </button>)}
                </div>)}
            </div>
          </div>
        </div>
        <div className="rpgraph-foot">
          <div className="rpgraph-legend"><span>调用</span><span>导入</span><span>选中关联</span></div>
          <div className="rpgraph-zoom">
            <button aria-label="缩小图谱" disabled={zoom <= 0.6} onClick={() => setZoom(Math.max(0.6, zoom - 0.15))}><Minus size={15} /></button>
            <output>{Math.round(zoom*100)}%</output>
            <button aria-label="放大图谱" disabled={zoom >= 1.9} onClick={() => setZoom(Math.min(1.9, zoom + 0.15))}><Plus size={15} /></button>
            <button aria-label="重置缩放" title="重置缩放" onClick={() => { setZoom(1); setRecenter(n => n+1) }}><Maximize size={14} /></button>
          </div>
        </div>
      </div>
      <Inspector item={selected} index={index} located={located} select={select} />
    </div>
    <div className="rpgraph-notes">
      {layout.limited && <p>当前仅显示选中节点附近的部分模块与符号，可搜索完整索引。</p>}
      仅展示 AST 可静态解析的仓内关系，动态分派可能遗漏。
      {!!graph.warnings.length && <details><summary>索引提示 ({graph.warnings.length})</summary>
        {graph.warnings.map((warning,i) => <p key={i}>{warning}</p>)}
      </details>}
    </div>
  </section>
}
