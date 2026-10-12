export interface TraceEvent {
  id: string
  type: string
  data: Record<string, unknown>
  seq: number
  timestamp: number
}

export interface Message {
  role: 'user' | 'assistant' | 'status'
  content: string
  /** 生成结果的 data URL（图像任务用） */
  image?: string
}

/**
 * 剥掉 ReAct 文本协议里的动作块（```json {"action_type":...}``` 或裸 JSON），
 * 用户只应看到自然语言，不应看到模型与运行时之间的协议细节。
 */
export function stripActionJson(text: string): string {
  return text
    .replace(/```json\s*\{[\s\S]*?"action_type"[\s\S]*?\}\s*```/g, '')
    .replace(/\{\s*"action_type"[\s\S]*?"inputs"\s*:\s*\{[\s\S]*?\}\s*\}/g, '')
    .replace(/\s{2,}/g, ' ')
    .trim()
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
