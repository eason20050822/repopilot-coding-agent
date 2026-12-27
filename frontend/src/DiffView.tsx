import { memo, useLayoutEffect, useMemo, useRef, useState } from 'react'
import { Columns2, FileCode2, Files, GitCompareArrows, Rows2, WrapText } from 'lucide-react'
import { highlight, parseDiff, visible } from './diff'
import type { DiffLine, Hunk } from './diff'
import './DiffView.css'

type Layout = 'split' | 'unified'
type Side = 'left' | 'right' | 'both'

function Python({ line }: { line: DiffLine }) {
  const [start, end] = line.changed ?? [-1, -1]
  let pos = 0
  return <code>{highlight(line.text).map(({ className, text }, index) => {
    const begin = pos
    pos += text.length
    if (begin >= end || pos <= start) {
      return className ? <span className={className} key={index}>{visible(text)}</span> : visible(text)
    }
    const a = Math.max(0, start - begin), b = Math.min(text.length, end - begin)
    return <span className={className} key={index}>
      {visible(text.slice(0, a))}<mark>{visible(text.slice(a, b))}</mark>{visible(text.slice(b))}
    </span>
  })}{line.noEol && <span className="dv-eol" title="文件末尾无换行">↵̸</span>}</code>
}

function Line({ line, side }: { line?: DiffLine; side: Side }) {
  if (!line) return <div className="dv-blank" aria-hidden="true" />
  const sign = line.kind === 'remove' ? '−' : line.kind === 'add' ? '+' : ''
  return <div className={'dv-line dv-' + line.kind}>
    <span className="dv-gutter">
      {side !== 'right' && <span>{line.old}</span>}
      {side !== 'left' && <span>{line.next}</span>}
      <b>{sign}</b>
    </span>
    <Python line={line} />
  </div>
}

function HunkBody({ hunk, split, wrap }: { hunk: Hunk; split: boolean; wrap: boolean }) {
  if (!split) {
    return <div className="dv-pane">
      {hunk.lines.map((line, i) => <Line key={i} side="both" line={line} />)}
    </div>
  }
  // When wrapped, each row shares the height of its taller cell. When unwrapped
  // the panes have fixed line heights, so they can scroll horizontally on their own.
  if (wrap) {
    return hunk.pairs.map((pair, i) => <div className="dv-columns" key={i}>
      <Line side="left" line={pair.left} />
      <Line side="right" line={pair.right} />
    </div>)
  }
  return <div className="dv-columns">
    {(['left', 'right'] as const).map(side => <div className="dv-pane" key={side}>
      {hunk.pairs.map((pair, i) => <Line key={i} side={side} line={pair[side]} />)}
    </div>)}
  </div>
}

function Filename({ path }: { path: string }) {
  return <span className="dv-file" title={visible(path)}>
    <FileCode2 size={15} aria-hidden /><bdi>{visible(path)}</bdi>
  </span>
}

function DiffView({ diff }: { diff: string }) {
  const root = useRef<HTMLDivElement>(null)
  const files = useMemo(() => parseDiff(diff), [diff])
  const [compact, setCompact] = useState(false)
  const [mode, setMode] = useState<Layout>()
  const [wrap, setWrap] = useState(true)
  const split = mode ? mode === 'split' : !compact

  useLayoutEffect(() => {
    const node = root.current
    if (!node) return
    const observer = new ResizeObserver(([entry]) => setCompact(entry.contentRect.width < 600))
    observer.observe(node)
    return () => observer.disconnect()
  }, [])

  const added = files.reduce((n, f) => n + f.added, 0)
  const removed = files.reduce((n, f) => n + f.removed, 0)
  const longest = files.reduce((max, file) => file.hunks.reduce((width, hunk) =>
    hunk.lines.reduce((digits, line) => Math.max(digits,
      String(line.old ?? 0).length, String(line.next ?? 0).length), width), max), 2)

  return <div className="dv" ref={root}>
    {!diff.trim() ? <div className="dv-empty">
      <GitCompareArrows size={28} strokeWidth={1.4} aria-hidden />
      暂无补丁
    </div> : !files.length ? <div className="dv-raw">
      <p>无法分栏，显示补丁原文</p><pre>{visible(diff)}</pre>
    </div> : <>
      <div className="dv-tools">
        {files.length === 1 ? <Filename path={files[0].path} /> :
          <span className="dv-file"><Files size={15} aria-hidden />{files.length} 个文件</span>}
        <span className="dv-counts" aria-label={'增加 ' + added + ' 行，删除 ' + removed + ' 行'}>
          <span>+{added}</span><span>−{removed}</span>
        </span>
        <button type="button" className="dv-wrap-button" title="自动换行" aria-label="自动换行"
          aria-pressed={wrap} onClick={() => setWrap(v => !v)}><WrapText size={15} /></button>
        <div className="dv-toggle" role="group" aria-label="补丁布局">
          <button type="button" title="并排比较" aria-label="并排比较" aria-pressed={split}
            onClick={() => setMode('split')}><Columns2 size={14} aria-hidden /><span>并排</span></button>
          <button type="button" title="统一视图" aria-label="统一视图" aria-pressed={!split}
            onClick={() => setMode('unified')}><Rows2 size={14} aria-hidden /><span>统一</span></button>
        </div>
      </div>
      {split && <div className="dv-columns dv-heading">
        <span>原始代码</span><span>修复补丁</span>
      </div>}
      <div key={diff} className={wrap ? 'dv-body' : 'dv-body dv-nowrap'} role="region"
        tabIndex={0} aria-label="补丁内容" style={{ '--dv-digits': longest + 'ch' } as React.CSSProperties}>
        {files.map((file, i) => <div key={i} className="dv-block">
          {files.length > 1 && <Filename path={file.path} />}
          {file.hunks.map((hunk, j) => <div key={j}>
            <div className="dv-hunk">{visible(hunk.header)}</div>
            <HunkBody hunk={hunk} split={split} wrap={wrap} />
          </div>)}
        </div>)}
      </div>
    </>}
  </div>
}

export default memo(DiffView)
