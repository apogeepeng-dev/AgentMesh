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
        {messages.map((m, i) => (
          <div key={i} className={`msg ${m.role}`}>
            {m.content}
          </div>
        ))}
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
