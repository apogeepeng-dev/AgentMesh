import { describe, it, expect } from 'vitest'
import type { TraceEvent } from './sse'
import {
  initialChatState,
  lastSeq,
  reduceChatEvent,
  reduceChatEvents,
  type ChatState,
} from './chatStream'

let counter = 0
function ev(type: string, data: Record<string, unknown>, seq = ++counter): TraceEvent {
  return { id: `e${seq}`, type, data, seq, timestamp: seq }
}

function run(events: TraceEvent[], state: ChatState = initialChatState): ChatState {
  return reduceChatEvents(state, events)
}

describe('delegation 守卫', () => {
  it('delegation_required 会移除被丢弃的直接回答', () => {
    const state = run([
      ev('assistant_streaming_message', { content: '直接回答', message_id: 'm1' }),
      ev('assistant_message', { content: '直接回答', message_id: 'm1' }),
      ev('system', { event: 'delegation_required', message_id: 'm1' }),
    ])
    expect(state.messages).toHaveLength(0)
  })
})

describe('流式增量 → 打字机', () => {
  it('同一 message_id 的增量累加到同一条消息上', () => {
    const state = run([
      ev('assistant_streaming_message', { content: '你', message_id: 'm1' }),
      ev('assistant_streaming_message', { content: '好', message_id: 'm1' }),
      ev('assistant_streaming_message', { content: '！', message_id: 'm1' }),
    ])

    expect(state.messages).toHaveLength(1)
    expect(state.messages[0]).toMatchObject({
      role: 'assistant',
      content: '你好！',
      messageId: 'm1',
      streaming: true,
    })
  })

  it('不同 message_id 各自成一条消息', () => {
    const state = run([
      ev('assistant_streaming_message', { content: 'A', message_id: 'm1' }),
      ev('assistant_streaming_message', { content: 'B', message_id: 'm2' }),
    ])

    expect(state.messages.map((m) => m.content)).toEqual(['A', 'B'])
  })

  it('动作 JSON 的增量不产生可见内容', () => {
    const full = JSON.stringify({ action_type: 'click', inputs: { x: 1 } })
    const deltas = full.match(/.{1,4}/g) ?? []
    const state = run(
      deltas.map((d) => ev('assistant_streaming_message', { content: d, message_id: 'm1' })),
    )

    expect(state.messages[0].content).toBe('')
    expect(state.messages[0].raw).toBe(full)
  })
})

describe('落定（assistant_message）', () => {
  it('用完整正文替换流式期间的内容并结束 streaming', () => {
    const state = run([
      ev('assistant_streaming_message', { content: '你', message_id: 'm1' }),
      ev('assistant_message', { content: '你好，世界', message_id: 'm1' }),
    ])

    expect(state.messages).toHaveLength(1)
    expect(state.messages[0]).toMatchObject({
      content: '你好，世界',
      streaming: false,
    })
    expect(state.messages[0].raw).toBeUndefined()
  })

  it('纯动作轮：流式期间不留空壳，落定时整条移除', () => {
    const click = JSON.stringify({ action_type: 'click', inputs: { x: 1 } })
    const state = run([
      ev('assistant_streaming_message', { content: click.slice(0, 6), message_id: 'm1' }),
      ev('assistant_message', { content: click, message_id: 'm1' }),
    ])

    expect(state.messages).toHaveLength(0)
  })

  it('没有对流式消息时也能直接补出一条', () => {
    const state = run([ev('assistant_message', { content: '直接落定', message_id: 'm9' })])

    expect(state.messages).toHaveLength(1)
    expect(state.messages[0].content).toBe('直接落定')
  })
})

describe('最终回答去重', () => {
  it('final_answer 与已展示内容相同时不重复插入', () => {
    const state = run([
      ev('assistant_message', { content: '答案', message_id: 'm1' }),
      ev('final_answer', { content: '答案' }),
    ])

    expect(state.messages).toHaveLength(1)
    expect(state.messages[0].streaming).toBe(false)
  })

  it('内容不同则作为新消息追加', () => {
    const state = run([
      ev('assistant_message', { content: '过程说明', message_id: 'm1' }),
      ev('final_answer', { content: '最终答案' }),
    ])

    expect(state.messages.map((m) => m.content)).toEqual(['过程说明', '最终答案'])
  })

  it('final_answer 是动作 JSON 时只展示 answer', () => {
    const state = run([
      ev('final_answer', { content: JSON.stringify({ action_type: 'finished', answer: '结果' }) }),
    ])

    expect(state.messages[0].content).toBe('结果')
  })
})

describe('思考提示', () => {
  it('思考流开始时给一条轻提示，落定时移除', () => {
    const thinking = run([
      ev('assistant_streaming_thinking_message', { content: '嗯', message_id: 'm1' }),
      ev('assistant_streaming_thinking_message', { content: '让我想', message_id: 'm1' }),
    ])
    expect(thinking.messages).toHaveLength(1)
    expect(thinking.messages[0].role).toBe('status')
    expect(thinking.messages[0].content).toContain('思考')

    const done = run(
      [ev('assistant_thinking_message', { phase: 'reasoning', message_id: 'm1' })],
      thinking,
    )
    expect(done.messages).toHaveLength(0)
  })

  it('思考原文不会作为正文灌进对话', () => {
    const state = run([
      ev('assistant_streaming_thinking_message', { content: '这是推理原文', message_id: 'm1' }),
    ])

    expect(state.messages.some((m) => m.content.includes('推理原文'))).toBe(false)
  })
})

describe('图像与状态提示', () => {
  it('截图事件内嵌到对话流', () => {
    const state = run([
      ev('environment_input', { type: 'screenshot', content: 'data:image/png;base64,AAA' }),
    ])

    expect(state.messages[0]).toMatchObject({ role: 'assistant', image: 'data:image/png;base64,AAA' })
  })

  it('generate_image 的工具生命周期给出状态条', () => {
    const state = run([
      ev('tool_call', { name: 'generate_image' }),
      ev('tool_result', { name: 'generate_image' }),
    ])

    expect(state.messages.map((m) => m.content)).toEqual([
      '🎨 正在生成图片，请稍候…',
      '✅ 图片生成完成',
    ])
  })

  it('其他工具不制造状态噪音', () => {
    const state = run([ev('tool_call', { name: 'knowledge_search' })])

    expect(state.messages).toHaveLength(0)
  })

  it('动作路径的 generate_image 状态也覆盖（ReAct 主路径）', () => {
    const state = run([
      ev('assistant_thinking_message', { phase: 'action_start', name: 'generate_image' }),
      ev('assistant_thinking_message', { phase: 'action_end', name: 'generate_image' }),
    ])

    expect(state.messages).toHaveLength(2)
  })
})

describe('重连游标', () => {
  it('lastSeq 取最大 seq', () => {
    expect(lastSeq([ev('user_message', {}, 3), ev('final_answer', {}, 7), ev('x', {}, 5)])).toBe(7)
  })

  it('空事件流返回 0', () => {
    expect(lastSeq([])).toBe(0)
  })
})

describe('无关事件', () => {
  it('不改动状态', () => {
    const state = initialChatState
    expect(reduceChatEvent(state, ev('agent_run_start', {}))).toBe(state)
    expect(reduceChatEvent(state, ev('user_message', { content: 'hi' }))).toBe(state)
  })
})
