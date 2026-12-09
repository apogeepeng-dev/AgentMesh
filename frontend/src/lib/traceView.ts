import type { TraceEvent } from './sse'
import { stripActionJson } from './sse'

/**
 * Trace 的“语义视图”。
 *
 * 后端事件流同时承载两类东西：
 * 1. 渲染用的 token 增量（assistant_streaming_message 等，`streaming=true`）；
 * 2. 可观测的语义事件（assistant_message / thinking / tool_call / hook / plan）。
 *
 * 直接在 Trace 里逐条渲染第 1 类会得到几百行噪音。这里把它们过滤掉，并把
 * tool_call + tool_result 合成一张卡；subagent 的子事件聚合成一张可折叠卡，
 * 更接近 Claude Code / DeepSeek harness 的“步骤视图”。
 */
export type TraceRow =
  | { kind: 'user'; id: string; content: string; timestamp: number }
  | { kind: 'assistant'; id: string; content: string; timestamp: number }
  | {
      kind: 'thinking'
      id: string
      content: string
      durationMs?: number
      timestamp: number
    }
  | {
      kind: 'tool'
      id: string
      name: string
      arguments?: unknown
      result?: unknown
      error?: string
      ok?: boolean
      durationMs?: number
      timestamp: number
    }
  | {
      kind: 'system'
      id: string
      name: string
      data: Record<string, unknown>
      timestamp: number
    }
  | {
      kind: 'plan'
      id: string
      action: string
      plan: string[]
      reason: string
      timestamp: number
    }
  | {
      kind: 'subagent'
      id: string
      spanId: string
      role: string
      task: string
      status: 'running' | 'ok' | 'error'
      durationMs?: number
      summaryChars?: number
      error?: string
      children: TraceRow[]
      timestamp: number
    }
  | { kind: 'image'; id: string; url: string; timestamp: number }
  | { kind: 'final'; id: string; content: string; timestamp: number }

function text(value: unknown): string {
  return typeof value === 'string' ? value : ''
}

function number(value: unknown): number | undefined {
  return typeof value === 'number' && Number.isFinite(value) ? value : undefined
}

function childRow(
  eventId: string,
  childType: string,
  data: Record<string, unknown>,
  timestamp: number,
): TraceRow | null {
  switch (childType) {
    case 'tool_call':
      return {
        kind: 'tool',
        id: text(data.id) || eventId,
        name: text(data.name),
        arguments: data.arguments,
        timestamp,
      }
    case 'tool_result':
      return {
        kind: 'tool',
        id: text(data.tool_call_id) || eventId,
        name: text(data.name),
        result: data.result,
        error: data.error ? text(data.error) : undefined,
        ok: data.ok === true,
        durationMs: number(data.execution_time_ms),
        timestamp,
      }
    case 'assistant_message': {
      const content = stripActionJson(text(data.content))
      return content
        ? { kind: 'assistant', id: eventId, content, timestamp }
        : null
    }
    case 'assistant_thinking_message': {
      if (data.phase === 'reasoning') {
        const content = text(data.content)
        return content
          ? {
              kind: 'thinking',
              id: eventId,
              content,
              durationMs: number(data.thinking_duration_ms),
              timestamp,
            }
          : null
      }
      return {
        kind: 'system',
        id: eventId,
        name: `action:${text(data.phase) || 'state'}`,
        data,
        timestamp,
      }
    }
    case 'final_answer': {
      const content = stripActionJson(text(data.content))
      return content ? { kind: 'final', id: eventId, content, timestamp } : null
    }
    case 'environment_input':
      if (data.type === 'screenshot' && text(data.content)) {
        return {
          kind: 'image',
          id: eventId,
          url: text(data.content),
          timestamp,
        }
      }
      return null
    case 'system':
      return {
        kind: 'system',
        id: eventId,
        name: text(data.event) || 'system',
        data,
        timestamp,
      }
    default:
      return {
        kind: 'system',
        id: eventId,
        name: childType,
        data,
        timestamp,
      }
  }
}

function mergeToolRow(rows: TraceRow[], index: number, incoming: Extract<TraceRow, { kind: 'tool' }>) {
  const existing = rows[index]
  if (existing?.kind !== 'tool') return
  rows[index] = {
    ...existing,
    ...incoming,
    id: existing.id,
    name: existing.name || incoming.name,
    arguments: existing.arguments,
    timestamp: existing.timestamp,
  }
}

export function buildTraceRows(events: TraceEvent[]): TraceRow[] {
  const rows: TraceRow[] = []
  const toolRows = new Map<string, number>()
  const subagents = new Map<
    string,
    { rowIndex: number; toolRows: Map<string, number> }
  >()

  for (const event of events) {
    if (event.streaming) continue
    const data = event.data ?? {}

    switch (event.type) {
      case 'user_message':
        // 内部提醒（如 delegation nudge）不展示成“用户说的话”，
        // 对应的 delegation_required system 事件已经能说明原因。
        if (data.internal === true) break
        rows.push({
          kind: 'user',
          id: event.id,
          content: text(data.content),
          timestamp: event.timestamp,
        })
        break

      case 'assistant_message': {
        const content = stripActionJson(text(data.content))
        if (content) {
          rows.push({
            kind: 'assistant',
            id: event.id,
            content,
            timestamp: event.timestamp,
          })
        }
        break
      }

      case 'assistant_thinking_message': {
        if (data.phase === 'reasoning') {
          const content = text(data.content)
          if (content) {
            rows.push({
              kind: 'thinking',
              id: event.id,
              content,
              durationMs: number(data.thinking_duration_ms),
              timestamp: event.timestamp,
            })
          }
        } else {
          rows.push({
            kind: 'system',
            id: event.id,
            name: `action:${text(data.phase) || 'state'}`,
            data,
            timestamp: event.timestamp,
          })
        }
        break
      }

      case 'tool_call': {
        const id = text(data.id) || event.id
        toolRows.set(id, rows.length)
        rows.push({
          kind: 'tool',
          id,
          name: text(data.name),
          arguments: data.arguments,
          timestamp: event.timestamp,
        })
        break
      }

      case 'tool_result': {
        const id = text(data.tool_call_id)
        const index = toolRows.get(id)
        const incoming: Extract<TraceRow, { kind: 'tool' }> = {
          kind: 'tool',
          id: id || event.id,
          name: text(data.name),
          result: data.result,
          error: data.error ? text(data.error) : undefined,
          ok: data.ok === true,
          durationMs: number(data.execution_time_ms),
          timestamp: event.timestamp,
        }
        if (index !== undefined) mergeToolRow(rows, index, incoming)
        else rows.push(incoming)
        break
      }

      case 'system': {
        const name = text(data.event) || 'system'
        if (name === 'subagent_started') {
          const spanId = text(data.span_id) || event.id
          subagents.set(spanId, { rowIndex: rows.length, toolRows: new Map() })
          rows.push({
            kind: 'subagent',
            id: event.id,
            spanId,
            role: text(data.role),
            task: text(data.task),
            status: 'running',
            children: [],
            timestamp: event.timestamp,
          })
          break
        }
        if (name === 'subagent_event') {
          const spanId = text(data.span_id)
          const state = subagents.get(spanId)
          const parent = state ? rows[state.rowIndex] : undefined
          if (!state || parent?.kind !== 'subagent') {
            rows.push({
              kind: 'system',
              id: event.id,
              name,
              data,
              timestamp: event.timestamp,
            })
            break
          }
          const childType = text(data.child_type)
          const childData =
            data.data && typeof data.data === 'object' && !Array.isArray(data.data)
              ? (data.data as Record<string, unknown>)
              : {}
          const child = childRow(event.id, childType, childData, event.timestamp)
          if (!child) break
          if (child.kind === 'tool') {
            const existingIndex = state.toolRows.get(child.id)
            if (existingIndex !== undefined) {
              mergeToolRow(parent.children, existingIndex, child)
              break
            }
            state.toolRows.set(child.id, parent.children.length)
          }
          parent.children.push(child)
          break
        }
        if (name === 'subagent_finished') {
          const spanId = text(data.span_id)
          const state = subagents.get(spanId)
          const parent = state ? rows[state.rowIndex] : undefined
          if (state && parent?.kind === 'subagent') {
            parent.status = data.ok ? 'ok' : 'error'
            parent.durationMs = number(data.duration_ms)
            parent.summaryChars = number(data.summary_chars)
            parent.error = data.error ? text(data.error) : undefined
          }
          break
        }
        rows.push({
          kind: 'system',
          id: event.id,
          name,
          data,
          timestamp: event.timestamp,
        })
        break
      }

      case 'plan_update':
        rows.push({
          kind: 'plan',
          id: event.id,
          action: text(data.action) || 'update',
          plan: Array.isArray(data.plan) ? data.plan.map(String) : [],
          reason: text(data.reason),
          timestamp: event.timestamp,
        })
        break

      case 'environment_input':
        if (data.type === 'screenshot' && text(data.content)) {
          rows.push({
            kind: 'image',
            id: event.id,
            url: text(data.content),
            timestamp: event.timestamp,
          })
        }
        break

      case 'final_answer': {
        const content = stripActionJson(text(data.content))
        if (!content) break
        const last = rows[rows.length - 1]
        if (last?.kind === 'assistant' && last.content === content) break
        rows.push({
          kind: 'final',
          id: event.id,
          content,
          timestamp: event.timestamp,
        })
        break
      }

      default:
        break
    }
  }

  return rows
}
