import { useRef, useState } from 'react'
import type { Message } from '../lib/sse'
import { useStickToBottom } from '../lib/useStickToBottom'
import MarkdownMessage from './MarkdownMessage'

interface Props {
  messages: Message[]
  onSend: (goal: string) => void | Promise<void>
  /** 请求停止当前运行的任务；仅 running 时可用 */
  onStop?: () => void | Promise<void>
  /** 是否有任务正在运行 */
  running?: boolean
}

export default function ChatConsole({ messages, onSend, onStop, running }: Props) {
  const [input, setInput] = useState('')
  const chatRef = useRef<HTMLDivElement>(null)
  const { stuck, scrollToBottom } = useStickToBottom(chatRef, messages)

  function submit() {
    const goal = input.trim()
    if (!goal) return
    void onSend(goal)
    setInput('')
  }

  return (
    <>
      <div className="panel-title">Chat Console</div>
      <div className="scroll-wrap">
        <div className="chat" ref={chatRef}>
          {messages.map((m, i) => {
          // 状态条：工具执行中的进度反馈（如"正在生成图片…"）
          if (m.role === 'status') {
            return (
              <div key={i} className="msg status">
                {m.content}
              </div>
            )
          }
          // 空壳消息不渲染：纯动作轮的流式增量剥完协议后可能暂时为空，
          // 直接跳过，避免闪出一个空气泡
          if (!m.image && !m.content) return null
          // 带图消息：生成的图片直接内嵌在对话里
          if (m.image) {
            return (
              <div key={i} className="msg assistant">
                {m.content && (
                  <div style={{ marginBottom: 6 }}>
                    <MarkdownMessage content={m.content} />
                  </div>
                )}
                <img src={m.image} alt="生成结果" className="chat-image" />
              </div>
            )
          }
          return (
            <div key={i} className={`msg ${m.role}${m.streaming ? ' streaming' : ''}`}>
              <MarkdownMessage content={m.content} />
            </div>
          )
          })}
        </div>
        {!stuck && (
          <button className="scroll-bottom" onClick={scrollToBottom}>
            ↓ 回到最新
          </button>
        )}
      </div>
      <div className="input-row">
        <input
          className="input"
          placeholder="输入任务目标…"
          value={input}
          onChange={(e) => setInput(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === 'Enter') submit()
          }}
        />
        <button className="btn" onClick={submit} disabled={running}>
          发送
        </button>
        {onStop && (
          <button className="btn btn-stop" onClick={() => void onStop()} disabled={!running}>
            停止
          </button>
        )}
      </div>
    </>
  )
}
