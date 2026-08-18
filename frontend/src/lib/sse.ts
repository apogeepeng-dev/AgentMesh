export interface TraceEvent {
  id: string
  type: string
  data: Record<string, unknown>
  seq: number
  timestamp: number
}

export interface Message {
  role: 'user' | 'assistant'
  content: string
}

/** 解析一段 SSE 文本（`data: {...}` 行），到 `data: [DONE]` 停止。 */
export function parseSseEvents(text: string): TraceEvent[] {
  const events: TraceEvent[] = []
  for (const line of text.split('\n')) {
    if (!line.startsWith('data: ')) continue
    const payload = line.slice(6)
    if (payload === '[DONE]') break
    try {
      events.push(JSON.parse(payload) as TraceEvent)
    } catch {
      // 忽略无法解析的行
    }
  }
  return events
}
