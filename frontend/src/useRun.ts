import { useEffect, useRef, useState } from 'react'
import { API, cancelRun, decide, loadData, postRun } from './api'
import type { Replay, RunParams, TraceEvent } from './types'

type Phase = 'loading' | 'ready' | 'playing' | 'paused' | 'waiting' | 'rejected' | 'cancelled' | 'error'

/** Both drivers consume the same append-only stream. Demo pacing never changes recorded durations. */
export function useRun(caseId: string, version: 'v1' | 'v2', live: boolean) {
  const trace = useRef<TraceEvent[]>([])
  const current = useRef(0)
  const generation = useRef(0)
  const stream = useRef<EventSource | null>(null)
  const [events, setEvents] = useState<TraceEvent[]>([])
  const [phase, setPhase] = useState<Phase>('loading')
  const [speed, setSpeed] = useState(1)
  const [error, setError] = useState('')
  const [hitl, setHitl] = useState(false)
  const [runId, setRunId] = useState('')
  const [source, setSource] = useState<'demo' | 'live' | 'history'>('demo')
  const [runVersion, setRunVersion] = useState(version)
  const busy = phase === 'playing' || phase === 'paused' || phase === 'waiting'
  const [reload, setReload] = useState(0)

  function reset() {
    generation.current++
    stream.current?.close()
    stream.current = null
    current.current = 0
    setRunId('')
    setRunVersion(version)
    setError('')
    setEvents([])
    setPhase('loading')
    return generation.current
  }

  useEffect(() => {
    if (!caseId) return
    const gen = reset()
    setSource(live ? 'live' : 'demo')
    trace.current = []
    if (live) {
      setPhase('ready')
      return () => { generation.current++; stream.current?.close() }
    }
    loadData<Replay>((version === 'v1' ? 'runs-v1/' : 'runs/') + caseId).then(data => {
      if (gen !== generation.current) return
      trace.current = data.events
      setEvents(data.events)
      setPhase('ready')
    }).catch(() => {
      if (gen !== generation.current) return
      setError('回放数据加载失败，请刷新重试。')
      setPhase('error')
    })
    return () => { generation.current++; stream.current?.close() }
  }, [caseId, version, reload, live])

  useEffect(() => {
    if (source !== 'demo' || phase !== 'playing') return
    const gen = generation.current
    let timeout = 0
    const tick = () => {
      if (gen !== generation.current) return
      const log = trace.current
      const event = log[current.current++]
      if (!event) { setPhase('ready'); return }
      // Batch test output while leaving each node and diff visible.
      if (event.kind === 'line') {
        let batch = 0
        while (log[current.current]?.kind === 'line' && batch++ < 6) current.current++
      }
      const visible = log.slice(0, current.current)
      if (hitl && event.data.approved) visible[visible.length - 1] = { ...event, message:'回放中已批准' }
      setEvents(visible)
      if (event.kind === 'enter' && event.node === 'HITL_APPROVAL' && hitl) {
        setPhase('waiting')
        return
      }
      if (event.kind === 'result') { setPhase('ready'); return }
      const delay = event.data.diff ? 680 : event.node === 'SELF_HEAL_REFLECT' ? 450
        : event.kind === 'enter' ? 270 : event.kind === 'line' ? 65 : 125
      timeout = window.setTimeout(tick, delay / speed)
    }
    timeout = window.setTimeout(tick, 60)
    return () => window.clearTimeout(timeout)
  }, [source, phase, speed, hitl])

  function listen(id: string, historical = false) {
    const gen = generation.current
    setRunId(id)
    setSource(historical ? 'history' : 'live')
    const es = new EventSource(API + '/api/runs/' + id + '/events')
    stream.current = es
    let latest = 0
    let misses = 0
    es.onopen = () => { if (gen === generation.current) setError('') }
    es.onmessage = m => {
      if (gen !== generation.current) return
      const e: TraceEvent = JSON.parse(m.data)
      if (e.seq <= latest) return
      latest = e.seq
      misses = 0
      setEvents(old => [...old, e])
      if (e.kind === 'approval') setPhase('waiting')
      else if (e.kind === 'result') setPhase('ready')
      else setPhase('playing')
    }
    es.addEventListener('done', e => {
      es.close()
      if (gen !== generation.current) return
      if (JSON.parse(e.data).status === 'error') setError('本次任务已中断，请检查本地服务。')
      setPhase('ready')
    })
    es.onerror = () => {
      if (gen !== generation.current) { es.close(); return }
      if (++misses > 2 || es.readyState === EventSource.CLOSED) {
        es.close()
        setError('事件流已断开。可从任务历史重新连接。')
        setPhase('error')
      } else setError('连接中断，正在从最近一条事件恢复…')
    }
  }

  async function start(params?: RunParams) {
    if (busy) return
    const gen = reset()
    if (!params) {
      if (trace.current.length === 0) { setReload(n => n + 1); return }
      setSource('demo')
      setPhase('playing')
      return
    }
    setSource('live')
    try {
      setRunVersion(params.version ?? version)
      const { id } = await postRun({ ...params, version: params.version ?? version })
      if (gen === generation.current) listen(id)
    } catch (e) {
      if (gen !== generation.current) return
      setError(e instanceof Error ? e.message : '创建任务失败')
      setPhase('error')
    }
  }

  async function respond(approved: boolean) {
    if (phase !== 'waiting') return
    if (source === 'demo') {
      setPhase(approved ? 'playing' : 'rejected')
      return
    }
    const gen = generation.current
    setPhase('playing')
    try { await decide(runId, events.at(-1)?.attempt ?? 0, approved) }
    catch {
      if (gen !== generation.current || stream.current?.readyState === EventSource.CLOSED) return
      setError('审批未送达，请从任务历史核对当前轮次。')
      setPhase('error')
    }
  }

  async function stop() {
    if (source !== 'demo' && runId) {
      try { await cancelRun(runId) }
      catch { setError('任务已结束或服务不可达，请核对任务历史。') }
    } else setPhase('cancelled')
  }

  function finish() {
    if (source === 'demo' && phase !== 'waiting' && !hitl) {
      setEvents(trace.current)
      setPhase('ready')
    }
  }

  function history(id: string) { reset(); listen(id, true) }
  return { events, phase, error, hitl, setHitl, speed, setSpeed, runId, source, busy, version:runVersion,
    start, respond, stop, finish, history, restore: () => setReload(n => n + 1),
    pause: () => setPhase(p => p === 'playing' ? 'paused' : 'playing') }
}
export type Controller = ReturnType<typeof useRun>
