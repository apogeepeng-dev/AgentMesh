import { useCallback, useState } from 'react'
import ChatConsole from './components/ChatConsole'
import TracePanel from './components/TracePanel'
import TraceSummary from './components/TraceSummary'
import ApprovalPanel from './components/ApprovalPanel'
import { createSession, createTask, replayEvents, runTask, stopTask, streamEvents } from './api'
import type { Message, TraceEvent } from './lib/sse'
import {
  initialChatState,
  lastSeq,
  reduceChatEvent,
  reduceChatEvents,
  type ChatState,
} from './lib/chatStream'

const SESSION_KEY = 'agentmesh_session_id'

/** 从 localStorage 恢复上次的会话（刷新页面后多轮记忆仍连续）。 */
function loadSessionId(): string | null {
  return window.localStorage.getItem(SESSION_KEY)
}

export default function App() {
  const [events, setEvents] = useState<TraceEvent[]>([])
  const [chat, setChat] = useState<ChatState>(initialChatState)
  const [taskId, setTaskId] = useState<string | null>(null)
  const [done, setDone] = useState(false)
  const [sessionId, setSessionId] = useState<string | null>(loadSessionId)
  /** 是否有任务正在运行（决定"停止"按钮可用性） */
  const [running, setRunning] = useState(false)

  const messages: Message[] = chat.messages

  const handleSend = useCallback(
    async (goal: string) => {
      setChat((prev) => ({ messages: [...prev.messages, { role: 'user', content: goal }] }))
      setEvents([])
      setDone(false)
      setRunning(true)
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

        // 事件 → Trace 面板 + 聊天消息（纯函数归约，见 lib/chatStream.ts）
        const received: TraceEvent[] = []
        const consume = (e: TraceEvent) => {
          received.push(e)
          setEvents((prev) => [...prev, e])
          setChat((prev) => reduceChatEvent(prev, e))
        }

        try {
          await streamEvents(task.id, consume)
        } catch (streamError) {
          // 断线重连：用已收到的最大 seq 作游标回放 durable 事件。
          // 流式增量不落库，但整段内容由 assistant_message 承载，因此不会丢结果。
          setChat((prev) => ({
            messages: [
              ...prev.messages,
              { role: 'status', content: `⚠️ 连接中断，正在补放事件：${String(streamError)}` },
            ],
          }))
          const missed = await replayEvents(task.id, lastSeq(received))
          setEvents((prev) => [...prev, ...missed])
          setChat((prev) => reduceChatEvents(prev, missed))
        }
        setDone(true)
      } catch (err) {
        setChat((prev) => ({
          messages: [...prev.messages, { role: 'assistant', content: `错误：${String(err)}` }],
        }))
        setDone(true)
      } finally {
        setRunning(false)
      }
    },
    [sessionId],
  )

  /** 请求停止当前任务。中止在下一个检查点生效，事件流随后收到 [DONE]。 */
  const handleStop = useCallback(async () => {
    if (!taskId || !running) return
    setChat((prev) => ({
      messages: [...prev.messages, { role: 'status', content: '⏹ 已请求停止，正在中止…' }],
    }))
    try {
      await stopTask(taskId)
    } catch (err) {
      setChat((prev) => ({
        messages: [...prev.messages, { role: 'status', content: `停止失败：${String(err)}` }],
      }))
    }
  }, [taskId, running])

  /** 开启新会话：清空本地状态与 localStorage，下一条消息触发新 session 创建。 */
  const handleNewSession = useCallback(() => {
    setSessionId(null)
    setChat(initialChatState)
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
          <ChatConsole
            messages={messages}
            onSend={handleSend}
            onStop={handleStop}
            running={running}
          />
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
