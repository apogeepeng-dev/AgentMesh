import { useEffect, useState } from 'react'
import { getTrace, type Trace } from '../api'
import { formatCost, formatLatency } from '../lib/format'

interface Props {
  taskId: string | null
  done: boolean
}

export default function TraceSummary({ taskId, done }: Props) {
  const [trace, setTrace] = useState<Trace | null>(null)

  useEffect(() => {
    if (!taskId || !done) return
    let cancelled = false
    getTrace(taskId)
      .then((t) => {
        if (!cancelled) setTrace(t)
      })
      .catch(() => {})
    return () => {
      cancelled = true
    }
  }, [taskId, done])

  if (!trace) return null

  return (
    <div className="summary">
      <div className="metric">
        <div className="v">{formatLatency(trace.latency_ms)}</div>
        <div className="k">latency</div>
      </div>
      <div className="metric">
        <div className="v">{trace.total_prompt_tokens + trace.total_completion_tokens}</div>
        <div className="k">tokens</div>
      </div>
      <div className="metric">
        <div className="v">{formatCost(trace.total_cost)}</div>
        <div className="k">cost</div>
      </div>
      <div className="metric">
        <div className="v">{trace.event_count}</div>
        <div className="k">events</div>
      </div>
    </div>
  )
}
