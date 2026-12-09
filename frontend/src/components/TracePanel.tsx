import { useRef, useState } from 'react'
import type { TraceEvent } from '../lib/sse'
import { buildTraceRows, type TraceRow } from '../lib/traceView'
import { useStickToBottom } from '../lib/useStickToBottom'

interface Props {
  events: TraceEvent[]
}

function badgeClass(row: TraceRow): string {
  switch (row.kind) {
    case 'tool':
      return 'tool'
    case 'final':
      return 'final'
    case 'thinking':
      return 'thinking'
    case 'plan':
      return 'plan'
    case 'subagent':
      return 'subagent'
    case 'system':
      return 'system'
    case 'image':
      return 'approval'
    default:
      return ''
  }
}

function badgeText(row: TraceRow): string {
  switch (row.kind) {
    case 'user':
      return 'user'
    case 'assistant':
      return 'assistant'
    case 'thinking':
      return 'thinking'
    case 'tool':
      return 'tool'
    case 'system':
      return 'system'
    case 'plan':
      return 'plan'
    case 'subagent':
      return 'subagent'
    case 'image':
      return 'image'
    case 'final':
      return 'final'
    default:
      return 'event'
  }
}

function text(value: unknown): string {
  return typeof value === 'string' ? value : ''
}

function preview(value: unknown, limit = 320): string {
  if (value === undefined || value === null) return ''
  let rendered: string
  if (typeof value === 'string') {
    rendered = value
  } else {
    try {
      rendered = JSON.stringify(value)
    } catch {
      rendered = String(value)
    }
  }
  return rendered.length > limit ? `${rendered.slice(0, limit)}…` : rendered
}

function fullText(value: unknown): string {
  if (value === undefined || value === null) return ''
  if (typeof value === 'string') return value
  try {
    return JSON.stringify(value, null, 2)
  } catch {
    return String(value)
  }
}

function CollapsibleText({
  text,
  limit = 280,
  className = 'trace-text',
}: {
  text: string
  limit?: number
  className?: string
}) {
  const [expanded, setExpanded] = useState(false)
  if (!text) return null
  const tooLong = text.length > limit
  return (
    <div className={className}>
      <span>{expanded || !tooLong ? text : `${text.slice(0, limit)}…`}</span>
      {tooLong && (
        <button
          type="button"
          className="link-btn"
          onClick={() => setExpanded((value) => !value)}
        >
          {expanded ? '收起' : '展开全文'}
        </button>
      )}
    </div>
  )
}

function systemTitle(row: Extract<TraceRow, { kind: 'system' }>): string {
  const data = row.data
  if (row.name === 'hook') return `hook: ${text(data.hook)}`
  if (row.name === 'context_compacted') {
    return `context_compacted: ${String(data.tokens_before)}→${String(data.tokens_after)} token（${String(data.summarized_groups)} 组）`
  }
  if (row.name === 'critic_verdict') {
    return `critic_verdict: ${data.passed ? '通过' : '未通过'}（score=${String(data.score)}）`
  }
  if (row.name === 'retry') {
    return `retry: ${text(data.label)} #${String(data.attempt)}（${text(data.kind)}）`
  }
  if (row.name === 'approval_required') {
    return `approval_required: ${text(data.tool_name)}`
  }
  if (row.name === 'approval_decided') {
    return `approval_decided: ${text(data.tool_name)} → ${text(data.status)}`
  }
  if (row.name === 'subagent_started') {
    return `subagent ▶ ${text(data.role)}（${text(data.span_id)}）`
  }
  if (row.name === 'subagent_finished') {
    const icon = data.ok ? '✓' : '✗'
    return `subagent ■ ${text(data.role)} ${icon} · ${String(data.duration_ms)}ms`
  }
  if (row.name === 'subagent_event') {
    return `[${text(data.role)}] ${text(data.child_type)}`
  }
  if (row.name.startsWith('action:')) {
    return `${row.name}${data.name ? ` ${String(data.name)}` : ''}`
  }
  const reason = data.reason ?? data.error
  return reason ? `${row.name}: ${String(reason)}` : row.name
}

function systemDetail(row: Extract<TraceRow, { kind: 'system' }>): string {
  const data = row.data
  if (row.name === 'hook') {
    const parts: string[] = []
    if (data.tool_calls !== undefined) parts.push(`tool_calls=${String(data.tool_calls)}`)
    if (data.reasoning_chars !== undefined) parts.push(`reasoning=${String(data.reasoning_chars)}`)
    if (data.action !== undefined) parts.push(`action=${String(data.action)}`)
    if (data.error) parts.push(`error=${String(data.error)}`)
    return parts.join(' · ')
  }
  if (row.name === 'context_compacted') {
    // 事件里带完整快照，Trace 只展示摘要开头，避免把旧消息全打出来
    return preview(text(data.summary), 200)
  }
  if (row.name === 'critic_verdict') {
    return preview(text(data.suggestions), 200)
  }
  if (row.name === 'retry') {
    return preview(data.error, 200)
  }
  if (row.name === 'subagent_started') {
    return preview(data.task, 200)
  }
  if (row.name === 'subagent_finished') {
    return preview(data.error ?? `summary_chars=${String(data.summary_chars)}`, 200)
  }
  if (row.name === 'subagent_event') {
    return preview(data.data, 240)
  }
  if (row.name.startsWith('action:')) {
    return preview(data.inputs ?? data.arguments ?? data.error, 200)
  }
  return preview(data, 200)
}

function renderBody(row: TraceRow) {
  switch (row.kind) {
    case 'user':
    case 'assistant':
    case 'final':
      return <CollapsibleText text={row.content} limit={360} />

    case 'thinking':
      return (
        <details>
          <summary>
            💭 思考过程
            {row.durationMs !== undefined ? `（${Math.round(row.durationMs)}ms）` : ''}
            <span className="trace-meta"> {preview(row.content, 100)}</span>
          </summary>
          <pre className="trace-pre">{row.content}</pre>
        </details>
      )

    case 'tool': {
      const status =
        row.ok === undefined
          ? '运行中…'
          : row.ok
            ? '✓ 成功'
            : '✗ 失败'
      const duration =
        row.durationMs !== undefined ? ` · ${Math.round(row.durationMs)}ms` : ''
      return (
        <div>
          <div>
            <strong>{row.name}</strong>{' '}
            <span className="trace-meta">
              {status}
              {duration}
            </span>
          </div>
          {row.arguments !== undefined && (
            <CollapsibleText
              text={fullText(row.arguments)}
              limit={220}
              className="trace-pre"
            />
          )}
          {row.error ? (
            <CollapsibleText
              text={`error: ${row.error}`}
              limit={260}
              className="trace-error"
            />
          ) : row.result !== undefined ? (
            <div className="trace-result">
              → <CollapsibleText text={fullText(row.result)} limit={260} className="trace-inline" />
            </div>
          ) : null}
        </div>
      )
    }

    case 'system':
      return (
        <div>
          <div>{systemTitle(row)}</div>
          {systemDetail(row) && <div className="trace-meta">{systemDetail(row)}</div>}
        </div>
      )

    case 'plan':
      return (
        <div>
          <div>
            <strong>{row.action}</strong>
            {row.reason ? `: ${row.reason}` : ''}
          </div>
          {row.plan.length > 0 && (
            <div className="plan-chips">
              {row.plan.map((step) => (
                <span className="plan-chip" key={step}>
                  {step}
                </span>
              ))}
            </div>
          )}
        </div>
      )

    case 'subagent': {
      const status =
        row.status === 'running'
          ? '运行中…'
          : row.status === 'ok'
            ? '✓ 完成'
            : '✗ 失败'
      const duration =
        row.durationMs !== undefined ? ` · ${Math.round(row.durationMs)}ms` : ''
      return (
        <div>
          <div>
            <strong>{row.role || 'subagent'}</strong>{' '}
            <span className="trace-meta">
              {status}
              {duration}
              {row.children.length > 0 ? ` · ${row.children.length} 个事件` : ''}
            </span>
          </div>
          {row.task && <div className="trace-meta">{preview(row.task, 200)}</div>}
          {row.error && <div className="trace-error">{row.error}</div>}
          {row.children.length > 0 && (
            <details>
              <summary>展开子 Agent 过程</summary>
              <div className="subtrace">
                {row.children.map((child) => (
                  <div key={child.id} className="subtrace-row">
                    <span className={`badge ${badgeClass(child)}`}>
                      {badgeText(child)}
                    </span>
                    <div className="subtrace-body">{renderBody(child)}</div>
                  </div>
                ))}
              </div>
            </details>
          )}
        </div>
      )
    }

    case 'image':
      return <img className="thumb" src={row.url} alt="环境截图" />

    default:
      return null
  }
}

export default function TracePanel({ events }: Props) {
  // 过滤掉 token 级流式增量，并合并 tool_call + tool_result
  const rows = buildTraceRows(events)
  const traceRef = useRef<HTMLDivElement>(null)
  const { stuck, scrollToBottom } = useStickToBottom(traceRef, events)
  return (
    <>
      <div className="panel-title">实时 Trace</div>
      <div className="scroll-wrap">
        <div className="trace" ref={traceRef}>
          {rows.map((row) => (
            <div key={row.id} className="event">
              <span className={`badge ${badgeClass(row)}`}>{badgeText(row)}</span>
              <div className="body">{renderBody(row)}</div>
            </div>
          ))}
        </div>
        {!stuck && (
          <button className="scroll-bottom" onClick={scrollToBottom}>
            ↓ 回到最新
          </button>
        )}
      </div>
    </>
  )
}
