import { describe, it, expect } from 'vitest'
import { extractStreamingUserText, extractUserText } from './sse'

describe('extractUserText', () => {
  it('finished 动作只取 answer，不把协议 JSON 给用户看', () => {
    const raw = JSON.stringify({ action_type: 'finished', answer: '图片已生成完成 ✅' })
    expect(extractUserText(raw)).toBe('图片已生成完成 ✅')
  })

  it('纯动作（非 finished）没有可展示内容', () => {
    const raw = JSON.stringify({ action_type: 'click', inputs: { x: 1 } })
    expect(extractUserText(raw)).toBe('')
  })

  it('普通自然语言原样返回', () => {
    expect(extractUserText('这是一段普通回答')).toBe('这是一段普通回答')
  })

  it('剥掉夹在正文里的动作代码块，但保留段落换行', () => {
    const text = '先想一下\n```json\n{"action_type": "click", "inputs": {}}\n```\n完成'
    expect(extractUserText(text)).toBe('先想一下\n\n完成')
  })

  it('保留 Markdown 表格行，不把换行压成空格', () => {
    const text = '| A | B |\n| --- | --- |\n| 1 | 2 |'
    expect(extractUserText(text)).toBe(text)
  })
})

describe('extractStreamingUserText', () => {
  it('自然语言逐片增长，这是真正的打字机效果', () => {
    expect(extractStreamingUserText('你')).toBe('你')
    expect(extractStreamingUserText('你好')).toBe('你好')
    expect(extractStreamingUserText('你好，世界')).toBe('你好，世界')
  })

  it('半截动作 JSON 绝不泄漏到界面上', () => {
    // 逐个前缀都不应显示协议细节
    const full = JSON.stringify({ action_type: 'click', inputs: { x: 1 } })
    for (let i = 1; i <= full.length; i++) {
      expect(extractStreamingUserText(full.slice(0, i))).toBe('')
    }
  })

  it('answer 字段流到一半也能显示已到达的部分', () => {
    expect(extractStreamingUserText('{"action_type": "finished", "answer": "你好')).toBe('你好')
    expect(extractStreamingUserText('{"action_type": "finished", "answer": "你好，世界')).toBe(
      '你好，世界',
    )
  })

  it('action_type 还没流到时什么都不显示', () => {
    expect(extractStreamingUserText('{"acti')).toBe('')
  })

  it('JSON 完整后返回 answer', () => {
    const full = JSON.stringify({ action_type: 'finished', answer: '完成' })
    expect(extractStreamingUserText(full)).toBe('完成')
  })

  it('还原 answer 里的转义序列', () => {
    expect(extractStreamingUserText('{"action_type": "finished", "answer": "第一行\\n第二行')).toBe(
      '第一行\n第二行',
    )
  })
})
