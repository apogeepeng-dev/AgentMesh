import type { Message, TraceEvent } from './sse'
import { extractStreamingUserText, extractUserText } from './sse'

/**
 * 事件 → 聊天消息的**纯函数**归约。
 *
 * 抽出来的理由：这部分逻辑（流式增量累加、落定时替换、协议 JSON 剥离、
 * 图像与状态提示）是前端最容易出错的地方，而它跟 React 无关。
 * 纯函数可以直接单测，App.tsx 只负责把结果丢进 state。
 */
export interface ChatState {
  messages: Message[]
}

export const initialChatState: ChatState = { messages: [] }

/** 思考中的临时提示用这个前缀做 messageId，落定后按 id 移除。 */
const THINKING_PREFIX = 'thinking:'

function replaceAt(messages: Message[], index: number, message: Message): Message[] {
  return [...messages.slice(0, index), message, ...messages.slice(index + 1)]
}

function removeAt(messages: Message[], index: number): Message[] {
  return [...messages.slice(0, index), ...messages.slice(index + 1)]
}

/** 按 message_id 定位消息；缺失时退化为"最后一条正在流式的助手消息"。 */
function findMessageIndex(messages: Message[], messageId: unknown): number {
  if (typeof messageId === 'string' && messageId) {
    return messages.findIndex((m) => m.messageId === messageId)
  }
  for (let i = messages.length - 1; i >= 0; i--) {
    if (messages[i].role === 'assistant' && messages[i].streaming) return i
  }
  return -1
}

function str(value: unknown): string {
  return typeof value === 'string' ? value : ''
}

export function appendMessage(state: ChatState, message: Message): ChatState {
  return { messages: [...state.messages, message] }
}

export function reduceChatEvent(state: ChatState, event: TraceEvent): ChatState {
  const { messages } = state
  const data = event.data

  switch (event.type) {
    // 正文增量：累加到 raw，再重新做一次协议剥离后渲染。
    // 只带增量、不带累计，由这里累加（与后端 StreamAdapter 的契约一致）。
    case 'assistant_streaming_message': {
      const delta = str(data.content)
      if (!delta) return state
      const index = findMessageIndex(messages, data.message_id)
      if (index === -1) {
        return {
          messages: [
            ...messages,
            {
              role: 'assistant',
              content: extractStreamingUserText(delta),
              raw: delta,
              messageId: typeof data.message_id === 'string' ? data.message_id : undefined,
              streaming: true,
            },
          ],
        }
      }
      const raw = (messages[index].raw ?? '') + delta
      return {
        messages: replaceAt(messages, index, {
          ...messages[index],
          raw,
          content: extractStreamingUserText(raw),
          streaming: true,
        }),
      }
    }

    // 落定：用完整正文替换流式期间的内容；纯动作轮（剥完为空）直接不展示，
    // 避免把 `{"action_type":"click",...}` 泄给用户。
    case 'assistant_message': {
      const clean = extractUserText(str(data.content))
      const index = findMessageIndex(messages, data.message_id)
      if (!clean) {
        return index === -1 ? state : { messages: removeAt(messages, index) }
      }
      if (index === -1) {
        return {
          messages: [
            ...messages,
            {
              role: 'assistant',
              content: clean,
              messageId: typeof data.message_id === 'string' ? data.message_id : undefined,
            },
          ],
        }
      }
      return {
        messages: replaceAt(messages, index, {
          ...messages[index],
          content: clean,
          raw: undefined,
          streaming: false,
        }),
      }
    }

    // 思考中：只给一个轻提示，不把推理原文当正文灌进对话
    case 'assistant_streaming_thinking_message': {
      const messageId = str(data.message_id)
      if (!messageId) return state
      const index = messages.findIndex((m) => m.messageId === `${THINKING_PREFIX}${messageId}`)
      if (index !== -1) return state
      return {
        messages: [
          ...messages,
          { role: 'status', content: '💭 正在思考…', messageId: `${THINKING_PREFIX}${messageId}` },
        ],
      }
    }

    case 'assistant_thinking_message': {
      const phase = str(data.phase)
      if (phase === 'reasoning') {
        const index = messages.findIndex(
          (m) => m.messageId === `${THINKING_PREFIX}${str(data.message_id)}`,
        )
        return index === -1 ? state : { messages: removeAt(messages, index) }
      }
      // 动作执行状态（ReAct 路径）：长耗时动作的进度反馈
      if (data.name === 'generate_image') {
        if (phase === 'action_start') {
          return appendMessage(state, { role: 'status', content: '🎨 正在生成图片，请稍候…' })
        }
        if (phase === 'action_end') {
          const ok = !data.error
          return appendMessage(state, {
            role: 'status',
            content: ok ? '✅ 图片生成完成' : `❌ 图片生成失败：${String(data.error)}`,
          })
        }
      }
      return state
    }

    // 最终回答：通常与已展示的 assistant_message 内容相同，此时只做去重收尾
    case 'final_answer': {
      const content = extractUserText(str(data.content))
      if (!content) return state
      const last = messages[messages.length - 1]
      if (last && last.role === 'assistant' && last.content === content) {
        return { messages: replaceAt(messages, messages.length - 1, { ...last, streaming: false }) }
      }
      return appendMessage(state, { role: 'assistant', content, streaming: false })
    }

    case 'tool_call': {
      if (data.name !== 'generate_image') return state
      return appendMessage(state, { role: 'status', content: '🎨 正在生成图片，请稍候…' })
    }

    case 'tool_result': {
      if (data.name !== 'generate_image') return state
      const ok = !data.error
      return appendMessage(state, {
        role: 'status',
        content: ok ? '✅ 图片生成完成' : `❌ 图片生成失败：${String(data.error)}`,
      })
    }

    // 复杂任务被 delegation 守卫拦下：移除已经流出去、但不会采用的直接回答，
    // 避免用户看到“先说一半，随后又重来”。
    case 'system': {
      if (
        data.event === 'delegation_required' &&
        typeof data.message_id === 'string'
      ) {
        const index = messages.findIndex((m) => m.messageId === data.message_id)
        if (index === -1) return state
        return { messages: removeAt(messages, index) }
      }
      return state
    }

    // 截图事件：生成结果直接内嵌到对话流
    case 'environment_input': {
      if (data.type !== 'screenshot') return state
      const url = data.content
      if (typeof url !== 'string' || !url) return state
      return appendMessage(state, { role: 'assistant', content: '', image: url })
    }

    default:
      return state
  }
}

/** 依次归约一批事件（重连补放时用）。 */
export function reduceChatEvents(state: ChatState, events: TraceEvent[]): ChatState {
  return events.reduce(reduceChatEvent, state)
}

/** 找出事件流里最大的 seq —— 断线重连时的续传游标。 */
export function lastSeq(events: TraceEvent[]): number {
  return events.reduce((max, e) => (typeof e.seq === 'number' && e.seq > max ? e.seq : max), 0)
}
