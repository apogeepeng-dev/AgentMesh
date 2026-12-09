/** 轻量 Markdown 解析：只覆盖聊天里最常见的段落、标题、列表、代码块和表格。 */

export type Alignment = 'left' | 'center' | 'right'

export type MdBlock =
  | { type: 'heading'; level: number; text: string }
  | { type: 'paragraph'; text: string }
  | { type: 'code'; language: string; code: string }
  | { type: 'list'; ordered: boolean; items: string[] }
  | {
      type: 'table'
      headers: string[]
      align: Alignment[]
      rows: string[][]
    }
  | { type: 'blockquote'; text: string }
  | { type: 'hr' }

export type InlineToken =
  | { type: 'text'; text: string }
  | { type: 'bold'; text: string }
  | { type: 'code'; text: string }

function splitRow(line: string): string[] {
  const trimmed = line.trim()
  const core = trimmed.startsWith('|') ? trimmed.slice(1) : trimmed
  const withoutEnd = core.endsWith('|') ? core.slice(0, -1) : core
  return withoutEnd.split('|').map((cell) => cell.trim())
}

function isSeparator(line: string | undefined): boolean {
  if (!line || !line.includes('-')) return false
  const cells = splitRow(line)
  return cells.length > 0 && cells.every((cell) => /^:?-{2,}:?$/.test(cell))
}

function tableAlign(line: string): Alignment[] {
  return splitRow(line).map((cell) => {
    const left = cell.startsWith(':')
    const right = cell.endsWith(':')
    if (left && right) return 'center'
    if (right) return 'right'
    return 'left'
  })
}

function isBlockStart(line: string, next: string | undefined): boolean {
  const trimmed = line.trim()
  return (
    /^```/.test(trimmed) ||
    /^#{1,6}\s+/.test(trimmed) ||
    /^---+$/.test(trimmed) ||
    /^\s*([-*+]|\d+\.)\s+/.test(line) ||
    /^\s*>/.test(line) ||
    (line.includes('|') && isSeparator(next))
  )
}

export function parseMarkdown(text: string): MdBlock[] {
  const lines = text.replace(/\r\n/g, '\n').split('\n')
  const blocks: MdBlock[] = []
  let index = 0

  while (index < lines.length) {
    const line = lines[index]
    if (!line.trim()) {
      index += 1
      continue
    }

    // fenced code
    if (/^```/.test(line.trim())) {
      const language = line.trim().slice(3).trim()
      const codeLines: string[] = []
      index += 1
      while (index < lines.length && !/^```/.test(lines[index].trim())) {
        codeLines.push(lines[index])
        index += 1
      }
      if (index < lines.length) index += 1
      blocks.push({ type: 'code', language, code: codeLines.join('\n') })
      continue
    }

    // heading
    const heading = /^(#{1,6})\s+(.*)$/.exec(line)
    if (heading) {
      blocks.push({
        type: 'heading',
        level: heading[1].length,
        text: heading[2].trim(),
      })
      index += 1
      continue
    }

    // horizontal rule
    if (/^---+\s*$/.test(line.trim())) {
      blocks.push({ type: 'hr' })
      index += 1
      continue
    }

    // GFM table
    if (line.includes('|') && isSeparator(lines[index + 1])) {
      const headers = splitRow(line)
      const align = tableAlign(lines[index + 1])
      index += 2
      const rows: string[][] = []
      while (
        index < lines.length &&
        lines[index].includes('|') &&
        lines[index].trim() !== ''
      ) {
        rows.push(splitRow(lines[index]))
        index += 1
      }
      blocks.push({ type: 'table', headers, align, rows })
      continue
    }

    // list
    const listItem = /^\s*([-*+]|\d+\.)\s+(.*)$/.exec(line)
    if (listItem) {
      const ordered = /^\d+\.$/.test(listItem[1])
      const items: string[] = []
      while (index < lines.length) {
        const match = /^\s*([-*+]|\d+\.)\s+(.*)$/.exec(lines[index])
        if (!match || /^\d+\.$/.test(match[1]) !== ordered) break
        items.push(match[2].trim())
        index += 1
      }
      blocks.push({ type: 'list', ordered, items })
      continue
    }

    // blockquote
    if (/^\s*>/.test(line)) {
      const quoteLines: string[] = []
      while (index < lines.length && /^\s*>/.test(lines[index])) {
        quoteLines.push(lines[index].replace(/^\s*>\s?/, ''))
        index += 1
      }
      blocks.push({ type: 'blockquote', text: quoteLines.join('\n') })
      continue
    }

    // paragraph
    const paragraph: string[] = []
    while (index < lines.length && lines[index].trim() !== '') {
      if (
        paragraph.length > 0 &&
        isBlockStart(lines[index], lines[index + 1])
      ) {
        break
      }
      paragraph.push(lines[index])
      index += 1
    }
    if (paragraph.length > 0) {
      blocks.push({ type: 'paragraph', text: paragraph.join('\n') })
    } else {
      index += 1
    }
  }

  return blocks
}

/** 行内 **粗体** 与 `代码`；其余按纯文本返回。 */
export function parseInline(text: string): InlineToken[] {
  const tokens: InlineToken[] = []
  const pattern = /(\*\*[^*]+\*\*|`[^`]+`)/g
  let last = 0
  for (const match of text.matchAll(pattern)) {
    const start = match.index ?? 0
    if (start > last) {
      tokens.push({ type: 'text', text: text.slice(last, start) })
    }
    const raw = match[0]
    if (raw.startsWith('**')) {
      tokens.push({ type: 'bold', text: raw.slice(2, -2) })
    } else {
      tokens.push({ type: 'code', text: raw.slice(1, -1) })
    }
    last = start + raw.length
  }
  if (last < text.length) {
    tokens.push({ type: 'text', text: text.slice(last) })
  }
  return tokens
}
