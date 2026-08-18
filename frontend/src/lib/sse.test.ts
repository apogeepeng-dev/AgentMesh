import { describe, it, expect } from 'vitest'
import { parseSseEvents } from './sse'

describe('parseSseEvents', () => {
  it('解析 data 行并在 [DONE] 停止', () => {
    const text =
      'data: {"id":"1","type":"tool_call","data":{},"seq":1,"timestamp":1}\n\n' +
      'data: [DONE]\n\n' +
      'data: {"id":"2","type":"final_answer","data":{},"seq":2,"timestamp":2}\n\n'
    const events = parseSseEvents(text)
    expect(events).toHaveLength(1)
    expect(events[0].type).toBe('tool_call')
  })

  it('忽略非 data 行与坏 JSON', () => {
    const text =
      'event: ping\ndata: not-json\n' +
      'data: {"id":"2","type":"final_answer","data":{},"seq":2,"timestamp":2}\n'
    const events = parseSseEvents(text)
    expect(events).toHaveLength(1)
    expect(events[0].type).toBe('final_answer')
  })
})
