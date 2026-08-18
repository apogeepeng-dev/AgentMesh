import type { TraceEvent } from '../lib/sse'
import { isImageDataUrl } from '../lib/format'

interface Props {
  events: TraceEvent[]
}

function badgeClass(type: string): string {
  if (type === 'tool_call' || type === 'tool_result') return 'tool'
  if (type === 'final_answer') return 'final'
  if (type === 'approval') return 'approval'
  return ''
}

function summarize(e: TraceEvent): string {
  const d = e.data
  if (e.type === 'tool_call') return `${String(d.name ?? '')} ${JSON.stringify(d.arguments ?? {})}`
  if (e.type === 'tool_result') {
    return d.error ? `error: ${String(d.error)}` : `ok: ${String(d.result ?? '')}`
  }
  if (e.type === 'final_answer' || e.type === 'user_message') return String(d.content ?? '')
  if (e.type === 'assistant_message') {
    const content = d.content
    return typeof content === 'string' ? content : '（思考/工具调用）'
  }
  return JSON.stringify(d)
}

export default function TracePanel({ events }: Props) {
  return (
    <>
      <div className="panel-title">实时 Trace</div>
      <div className="trace">
        {events.map((e) => (
          <div key={e.id} className="event">
            <span className={`badge ${badgeClass(e.type)}`}>{e.type}</span>
            <div className="body">
              {summarize(e)}
              {isImageDataUrl(e.data.content) && (
                <img className="thumb" src={e.data.content} alt="环境截图" />
              )}
            </div>
          </div>
        ))}
      </div>
    </>
  )
}
