import { describe, expect, it } from 'vitest'
import { buildTraceRows } from './traceView'
import type { TraceEvent } from './sse'

let seq = 0
function ev(
  type: string,
  data: Record<string, unknown>,
  streaming = false,
): TraceEvent {
  seq += 1
  return { id: `e${seq}`, type, data, seq, timestamp: seq, streaming }
}

describe('buildTraceRows', () => {
  it('过滤 token 级流式事件', () => {
    const rows = buildTraceRows([
      ev('assistant_streaming_message', { content: '你' }, true),
      ev('assistant_streaming_message', { content: '好' }, true),
      ev('assistant_message', { content: '你好' }),
    ])
    expect(rows).toHaveLength(1)
    expect(rows[0]).toMatchObject({ kind: 'assistant', content: '你好' })
  })

  it('把 tool_call 与 tool_result 合成一张卡', () => {
    const rows = buildTraceRows([
      ev('tool_call', { id: 't1', name: 'echo', arguments: { text: 'hi' } }),
      ev('tool_result', {
        tool_call_id: 't1',
        name: 'echo',
        result: 'hi',
        ok: true,
        execution_time_ms: 12,
      }),
    ])
    expect(rows).toHaveLength(1)
    expect(rows[0]).toMatchObject({
      kind: 'tool',
      name: 'echo',
      arguments: { text: 'hi' },
      result: 'hi',
      ok: true,
      durationMs: 12,
    })
  })

  it('展示 thinking、hook 与 plan 事件', () => {
    const rows = buildTraceRows([
      ev('assistant_thinking_message', {
        phase: 'reasoning',
        content: '先检索',
        thinking_duration_ms: 30,
      }),
      ev('system', { event: 'hook', hook: 'on_think', tool_calls: 1 }),
      ev('plan_update', {
        action: 'replan',
        plan: ['image'],
        reason: '检索失败',
      }),
    ])
    expect(rows.map((row) => row.kind)).toEqual(['thinking', 'system', 'plan'])
    expect(rows[0]).toMatchObject({ kind: 'thinking', durationMs: 30 })
    expect(rows[1]).toMatchObject({ kind: 'system', name: 'hook' })
    expect(rows[2]).toMatchObject({
      kind: 'plan',
      action: 'replan',
      plan: ['image'],
    })
  })

  it('把 subagent 事件聚合成一张可折叠卡', () => {
    const rows = buildTraceRows([
      ev('system', {
        event: 'subagent_started',
        role: 'reviewer',
        span_id: 'sub-1',
        task: '评审方案',
      }),
      ev('system', {
        event: 'subagent_event',
        role: 'reviewer',
        span_id: 'sub-1',
        child_type: 'tool_call',
        data: { id: 't1', name: 'echo', arguments: { text: 'hi' } },
      }),
      ev('system', {
        event: 'subagent_event',
        role: 'reviewer',
        span_id: 'sub-1',
        child_type: 'tool_result',
        data: {
          tool_call_id: 't1',
          name: 'echo',
          result: 'hi',
          ok: true,
          execution_time_ms: 12,
        },
      }),
      ev('system', {
        event: 'subagent_finished',
        role: 'reviewer',
        span_id: 'sub-1',
        ok: true,
        duration_ms: 12,
      }),
    ])
    expect(rows).toHaveLength(1)
    const row = rows[0]
    expect(row.kind).toBe('subagent')
    if (row.kind !== 'subagent') throw new Error('expected subagent row')
    expect(row.status).toBe('ok')
    expect(row.durationMs).toBe(12)
    expect(row.children).toHaveLength(1)
    expect(row.children[0]).toMatchObject({
      kind: 'tool',
      name: 'echo',
      result: 'hi',
      ok: true,
      durationMs: 12,
    })
  })

  it('不把纯动作轮的空 assistant_message 放进 Trace', () => {
    const rows = buildTraceRows([
      ev('assistant_message', { content: '' }),
      ev('assistant_message', {
        content: '{"action_type":"generate_image","inputs":{"prompt":"x"}}',
      }),
    ])
    expect(rows).toEqual([])
  })
})
