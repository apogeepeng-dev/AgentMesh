import { useCallback, useState } from 'react'
import ChatConsole from './components/ChatConsole'
import TracePanel from './components/TracePanel'
import TraceSummary from './components/TraceSummary'
import ApprovalPanel from './components/ApprovalPanel'
import { createSession, createTask, runTask, streamEvents } from './api'
import { stripActionJson } from './lib/sse'
import type { Message, TraceEvent } from './lib/sse'

const SESSION_KEY = 'agentmesh_session_id'

/** 从 localStorage 恢复上次的会话（刷新页面后多轮记忆仍连续）。 */
function loadSessionId(): string | null {
  return window.localStorage.getItem(SESSION_KEY)
}

export default function App() {
  const [events, setEvents] = useState<TraceEvent[]>([])
  const [messages, setMessages] = useState<Message[]>([])
  const [taskId, setTaskId] = useState<string | null>(null)
  const [done, setDone] = useState(false)
  const [sessionId, setSessionId] = useState<string | null>(loadSessionId)

  const handleSend = useCallback(async (goal: string) => {
    setMessages((prev) => [...prev, { role: 'user', content: goal }])
    setEvents([])
    setDone(false)
    try {
      // 首条消息时才创建会话；后续消息复用同一 session_id
      let sid = sessionId
      if (!sid) {
        const session = await createSession()
        sid = session.id
        setSessionId(sid)
        window.localStorage.setItem(SESSION_KEY, sid)
      }
      const task = await createTask(goal, sid)
      setTaskId(task.id)
      await runTask(task.id)
      await streamEvents(task.id, (e) => {
        setEvents((prev) => [...prev, e])
        // 最终回答：剥掉协议 JSON，只给用户看自然语言
        if (e.type === 'final_answer' && typeof e.data.content === 'string') {
          const content = stripActionJson(e.data.content)
          setMessages((prev) => [...prev, { role: 'assistant', content }])
          return
        }
        // 工具开始执行：立即给出状态反馈，消除长耗时操作（如图像生成）的静默期
        if (e.type === 'tool_call' && e.data.name === 'generate_image') {
          setMessages((prev) => [...prev, { role: 'status', content: '🎨 正在生成图片，请稍候…' }])
          return
        }
        // 工具执行结束：成功/失败状态可见
        if (e.type === 'tool_result' && e.data.name === 'generate_image') {
          const ok = !e.data.error
          setMessages((prev) => [
            ...prev,
            {
              role: 'status',
              content: ok ? '✅ 图片生成完成' : `❌ 图片生成失败：${String(e.data.error)}`,
            },
          ])
          return
        }
        // ReAct 动作路径（operator.execute）的状态事件：图像生成的主路径不走
        // tool_call，进度提示在这里补上
        if (e.type === 'assistant_thinking_message' && e.data.name === 'generate_image') {
          const phase = e.data.phase
          if (phase === 'action_start') {
            setMessages((prev) => [...prev, { role: 'status', content: '🎨 正在生成图片，请稍候…' }])
          } else if (phase === 'action_end') {
            const ok = !e.data.error
            setMessages((prev) => [
              ...prev,
              {
                role: 'status',
                content: ok ? '✅ 图片生成完成' : `❌ 图片生成失败：${String(e.data.error)}`,
              },
            ])
          }
          return
        }
        // 截图事件：生成结果直接内嵌到对话流
        if (e.type === 'environment_input' && e.data.type === 'screenshot') {
          const url = e.data.content
          if (typeof url === 'string') {
            setMessages((prev) => [...prev, { role: 'assistant', content: '', image: url }])
          }
        }
      })
      setDone(true)
    } catch (err) {
      setMessages((prev) => [...prev, { role: 'assistant', content: `错误：${String(err)}` }])
      setDone(true)
    }
  }, [sessionId])

  /** 开启新会话：清空本地状态与 localStorage，下一条消息触发新 session 创建。 */
  const handleNewSession = useCallback(() => {
    setSessionId(null)
    setMessages([])
    setEvents([])
    setTaskId(null)
    window.localStorage.removeItem(SESSION_KEY)
  }, [])

  return (
    <div className="app">
      <header className="header">
        <div className="logo">
          <span>Agent</span>Mesh
        </div>
        <span className="pill">deepseek-chat</span>
        <div className="spacer" />
        <button className="pill" onClick={handleNewSession}>
          新会话
        </button>
        <span className="pill">{sessionId ? `会话 ${sessionId.slice(0, 8)}` : '未开始'}</span>
        <span className="pill">admin</span>
      </header>
      <div className="body">
        <div className="panel">
          <ChatConsole messages={messages} onSend={handleSend} />
        </div>
        <div className="panel">
          <TracePanel events={events} />
          <TraceSummary taskId={taskId} done={done} />
          <ApprovalPanel />
        </div>
      </div>
    </div>
  )
}
