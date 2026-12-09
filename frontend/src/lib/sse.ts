export interface TraceEvent {
  id: string
  type: string
  data: Record<string, unknown>
  seq: number
  timestamp: number
  /**
   * 该事件是否为"只推流、不落库"的瞬时事件。
   *
   * 后端对这类事件不推进 seq 游标（复用当前 durable 游标），因此它不会出现在
   * `events?after=` 的回放里——整段内容由随后的 assistant_message 承载。
   */
  streaming?: boolean
}

export interface Message {
  role: 'user' | 'assistant' | 'status'
  content: string
  /** 生成结果的 data URL（图像任务用） */
  image?: string
  /** 关联流式增量与落定消息（对应后端的 message_id） */
  messageId?: string
  /** 原始增量累计：用于反复做协议剥离，不直接渲染 */
  raw?: string
  /** 是否仍在流式接收，UI 据此显示"输入中"光标 */
  streaming?: boolean
}

/**
 * 剥掉 ReAct 文本协议里的动作块（```json {"action_type":...}``` 或裸 JSON），
 * 用户只应看到自然语言，不应看到模型与运行时之间的协议细节。
 */
export function stripActionJson(text: string): string {
  return (
    text
      .replace(/```json\s*\{[\s\S]*?"action_type"[\s\S]*?\}\s*```/g, '')
      .replace(/\{\s*"action_type"[\s\S]*?"inputs"\s*:\s*\{[\s\S]*?\}\s*\}/g, '')
      // 只清理行尾空白和多余空行，**不能**把换行压成空格：
      // 否则 Markdown 段落、列表和表格会被挤成一行。
      .replace(/[ \t]+\n/g, '\n')
      .replace(/\n{3,}/g, '\n\n')
      .trim()
  )
}

/** 把 JSON 字符串片段里的转义还原（容忍流式中途被截断的不完整转义）。 */
function unescapeJsonFragment(text: string): string {
  return text.replace(/\\(u[0-9a-fA-F]{0,4}|[\s\S])/g, (_match, esc: string) => {
    switch (esc[0]) {
      case 'n':
        return '\n'
      case 't':
        return '\t'
      case 'r':
        return '\r'
      case '"':
        return '"'
      case '\\':
        return '\\'
      case '/':
        return '/'
      case 'b':
        return '\b'
      case 'f':
        return '\f'
      case 'u':
        // \u 还没收全时先不显示，等后续分片到达
        return esc.length < 5 ? '' : String.fromCharCode(parseInt(esc.slice(1), 16))
      default:
        return esc
    }
  })
}

/** 若整段文本是一个动作 JSON 对象则返回它，否则返回 null。 */
function parseActionBlock(text: string): Record<string, unknown> | null {
  if (!text.startsWith('{')) return null
  try {
    const parsed: unknown = JSON.parse(text)
    if (parsed && typeof parsed === 'object' && !Array.isArray(parsed) && 'action_type' in parsed) {
      return parsed as Record<string, unknown>
    }
    return null
  } catch {
    return null
  }
}

// answer 字段的收尾引号可缺失——流式过程中字符串常常只到一半
const ANSWER_FIELD = /"answer"\s*:\s*"((?:[^"\\]|\\.)*)"?/

/**
 * 从模型输出里取出「应该给用户看的那部分」。
 *
 * ReAct 文本协议下助手消息的正文其实就是动作 JSON，用户不该看到
 * `{"action_type":"click","inputs":{...}}` 这种运行时协议细节；
 * finished 动作的 answer 字段才是给人看的自然语言。
 */
export function extractUserText(text: string): string {
  const action = parseActionBlock(text.trim())
  if (action) {
    return typeof action.answer === 'string' ? action.answer.trim() : ''
  }
  return stripActionJson(text)
}

/**
 * 流式版本的剥离：文本可能只到一半（JSON 还没闭合）。
 *
 * 规则（宁可暂时不显示，也绝不把半截 JSON 打到屏幕上）：
 * 1. 不是以 `{` 开头 → 按普通自然语言处理，这时才是真正的打字机效果；
 * 2. 已能完整解析成动作对象 → 只返回 answer；
 * 3. 是尚未闭合的 JSON → 只返回已经到达的 answer 片段，拿不到就什么都不显示。
 */
export function extractStreamingUserText(raw: string): string {
  const trimmed = raw.trim()
  if (!trimmed) return ''
  if (!trimmed.startsWith('{')) return stripActionJson(raw)

  const action = parseActionBlock(trimmed)
  if (action) {
    return typeof action.answer === 'string' ? action.answer.trim() : ''
  }

  const match = ANSWER_FIELD.exec(trimmed)
  return match ? unescapeJsonFragment(match[1]) : ''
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
