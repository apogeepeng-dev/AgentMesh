import { useCallback, useState } from 'react'
import ChatConsole from './components/ChatConsole'
import TracePanel from './components/TracePanel'
import { createTask, runTask, streamEvents } from './api'
import type { Message, TraceEvent } from './lib/sse'

export default function App() {
  const [events, setEvents] = useState<TraceEvent[]>([])
  const [messages, setMessages] = useState<Message[]>([])

  const handleSend = useCallback(async (goal: string) => {
    setMessages((prev) => [...prev, { role: 'user', content: goal }])
    try {
      const task = await createTask(goal)
      await runTask(task.id)
      await streamEvents(task.id, (e) => {
        setEvents((prev) => [...prev, e])
        if (e.type === 'final_answer' && typeof e.data.content === 'string') {
          const content = e.data.content
          setMessages((prev) => [...prev, { role: 'assistant', content }])
        }
      })
    } catch (err) {
      setMessages((prev) => [...prev, { role: 'assistant', content: `错误：${String(err)}` }])
    }
  }, [])

  return (
    <div className="app">
      <header className="header">
        <div className="logo">
          <span>Agent</span>Mesh
        </div>
        <span className="pill">deepseek-chat</span>
        <div className="spacer" />
        <span className="pill">会话 #1</span>
        <span className="pill">admin</span>
      </header>
      <div className="body">
        <div className="panel">
          <ChatConsole messages={messages} onSend={handleSend} />
        </div>
        <div className="panel">
          <TracePanel events={events} />
        </div>
      </div>
    </div>
  )
}
