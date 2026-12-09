import { describe, expect, it } from 'vitest'
import { parseInline, parseMarkdown } from './markdown'

describe('parseMarkdown', () => {
  it('保留段落换行并识别标题/列表', () => {
    const blocks = parseMarkdown(
      '# 方案\n\n第一段第一行\n第一段第二行\n\n- 要点 A\n- 要点 B\n\n1. 步骤一\n2. 步骤二',
    )
    expect(blocks[0]).toEqual({ type: 'heading', level: 1, text: '方案' })
    expect(blocks[1]).toEqual({
      type: 'paragraph',
      text: '第一段第一行\n第一段第二行',
    })
    expect(blocks[2]).toEqual({
      type: 'list',
      ordered: false,
      items: ['要点 A', '要点 B'],
    })
    expect(blocks[3]).toEqual({
      type: 'list',
      ordered: true,
      items: ['步骤一', '步骤二'],
    })
  })

  it('解析 GFM 表格和列对齐', () => {
    const blocks = parseMarkdown(
      '| 模块 | 说明 | 状态 |\n| :--- | :---: | ---: |\n| 订单 | 创建订单 | 完成 |\n| 库存 | 扣减库存 | 进行中 |',
    )
    expect(blocks).toHaveLength(1)
    expect(blocks[0]).toEqual({
      type: 'table',
      headers: ['模块', '说明', '状态'],
      align: ['left', 'center', 'right'],
      rows: [
        ['订单', '创建订单', '完成'],
        ['库存', '扣减库存', '进行中'],
      ],
    })
  })

  it('解析代码块，不把内容当表格/列表', () => {
    const blocks = parseMarkdown('说明\n\n```python\nx = 1\n- not a list\n```\n\n结束')
    expect(blocks[0]).toEqual({ type: 'paragraph', text: '说明' })
    expect(blocks[1]).toEqual({
      type: 'code',
      language: 'python',
      code: 'x = 1\n- not a list',
    })
    expect(blocks[2]).toEqual({ type: 'paragraph', text: '结束' })
  })

  it('解析引用和分隔线', () => {
    const blocks = parseMarkdown('> 注意\n\n---')
    expect(blocks[0]).toEqual({ type: 'blockquote', text: '注意' })
    expect(blocks[1]).toEqual({ type: 'hr' })
  })
})

describe('parseInline', () => {
  it('识别粗体与行内代码', () => {
    expect(parseInline('这是 **重点** 和 `code`')).toEqual([
      { type: 'text', text: '这是 ' },
      { type: 'bold', text: '重点' },
      { type: 'text', text: ' 和 ' },
      { type: 'code', text: 'code' },
    ])
  })
})
