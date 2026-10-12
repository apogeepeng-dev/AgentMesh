import { useState } from 'react'
import type { Message } from '../lib/sse'

interface Props {
  messages: Message[]
  onSend: (goal: string) => void | Promise<void>
}

export default function ChatConsole({ messages, onSend }: Props) {
  const [input, setInput] = useState('')

  function submit() {
    const goal = input.trim()
    if (!goal) return
    void onSend(goal)
    setInput('')
  }

  return (
    <>
      <div className="panel-title">Chat Console</div>
      <div className="chat">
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
                {m.content && <div style={{ marginBottom: 6 }}>{m.content}</div>}
                <img src={m.image} alt="生成结果" className="chat-image" />
              </div>
            )
          }
          return (
            <div key={i} className={`msg ${m.role}${m.streaming ? ' streaming' : ''}`}>
              {m.content}
            </div>
          )
        })}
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
        <button className="btn" onClick={submit}>
          发送
        </button>
      </div>
    </>
  )
}
