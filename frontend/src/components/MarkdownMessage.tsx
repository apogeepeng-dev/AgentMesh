import { parseInline, parseMarkdown, type MdBlock } from '../lib/markdown'

function Inline({ text }: { text: string }) {
  return (
    <>
      {parseInline(text).map((token, index) => {
        if (token.type === 'bold') return <strong key={index}>{token.text}</strong>
        if (token.type === 'code') {
          return (
            <code className="md-inline-code" key={index}>
              {token.text}
            </code>
          )
        }
        return <span key={index}>{token.text}</span>
      })}
    </>
  )
}

function Block({ block }: { block: MdBlock }) {
  switch (block.type) {
    case 'heading': {
      const Tag = (`h${Math.min(block.level, 3)}` as 'h1' | 'h2' | 'h3')
      return <Tag className="md-heading"><Inline text={block.text} /></Tag>
    }
    case 'paragraph':
      return (
        <p className="md-paragraph">
          <Inline text={block.text} />
        </p>
      )
    case 'code':
      return (
        <pre className="md-code">
          <code>{block.code}</code>
        </pre>
      )
    case 'list': {
      const items = block.items.map((item, index) => (
        <li key={index}>
          <Inline text={item} />
        </li>
      ))
      return block.ordered ? (
        <ol className="md-list">{items}</ol>
      ) : (
        <ul className="md-list">{items}</ul>
      )
    }
    case 'table':
      return (
        <div className="md-table-wrap">
          <table className="md-table">
            <thead>
              <tr>
                {block.headers.map((header, index) => (
                  <th key={index} style={{ textAlign: block.align[index] ?? 'left' }}>
                    <Inline text={header} />
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {block.rows.map((row, rowIndex) => (
                <tr key={rowIndex}>
                  {block.headers.map((_, cellIndex) => (
                    <td
                      key={cellIndex}
                      style={{ textAlign: block.align[cellIndex] ?? 'left' }}
                    >
                      <Inline text={row[cellIndex] ?? ''} />
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )
    case 'blockquote':
      return (
        <blockquote className="md-blockquote">
          <Inline text={block.text} />
        </blockquote>
      )
    case 'hr':
      return <hr className="md-hr" />
  }
}

export default function MarkdownMessage({ content }: { content: string }) {
  const blocks = parseMarkdown(content)
  if (blocks.length === 0) return null
  return (
    <div className="md">
      {blocks.map((block, index) => (
        <Block block={block} key={index} />
      ))}
    </div>
  )
}
