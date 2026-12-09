import {
  useCallback,
  useRef,
  useState,
  type PointerEvent as ReactPointerEvent,
} from 'react'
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
const SPLIT_KEY = 'agentmesh_split_ratio'
const MIN_SPLIT = 0.22
const MAX_SPLIT = 0.78

/** 从 localStorage 恢复上次的会话（刷新页面后多轮记忆仍连续）。 */
function loadSessionId(): string | null {
  return window.localStorage.getItem(SESSION_KEY)
}

/** 恢复上次的左右分栏比例（默认 5:7）。 */
function loadSplitRatio(): number {
  const raw = window.localStorage.getItem(SPLIT_KEY)
  const value = raw ? Number(raw) : NaN
  if (!Number.isFinite(value)) return 5 / 12
  return Math.min(MAX_SPLIT, Math.max(MIN_SPLIT, value))
}

export default function App() {
  const [events, setEvents] = useState<TraceEvent[]>([])
  const [chat, setChat] = useState<ChatState>(initialChatState)
  const [taskId, setTaskId] = useState<string | null>(null)
  const [done, setDone] = useState(false)
  const [sessionId, setSessionId] = useState<string | null>(loadSessionId)
  /** 是否有任务正在运行（决定"停止"按钮可用性） */
  const [running, setRunning] = useState(false)

  // 左右分栏拖拽：ratio 是左栏占比，持久化到 localStorage
  const [splitRatio, setSplitRatio] = useState(loadSplitRatio)
  const [resizing, setResizing] = useState(false)
  const bodyRef = useRef<HTMLDivElement>(null)
  const splitRatioRef = useRef(splitRatio)
  const dragRef = useRef({ active: false, startX: 0, startRatio: splitRatio })

  const startResize = useCallback((event: ReactPointerEvent<HTMLDivElement>) => {
    const body = bodyRef.current
    if (!body) return
    event.preventDefault()
    event.currentTarget.setPointerCapture(event.pointerId)
    dragRef.current = {
      active: true,
      startX: event.clientX,
      startRatio: splitRatioRef.current,
    }
    setResizing(true)
  }, [])

  const moveResize = useCallback((event: ReactPointerEvent<HTMLDivElement>) => {
    if (!dragRef.current.active) return
    const body = bodyRef.current
    if (!body) return
    const rect = body.getBoundingClientRect()
    const handleWidth = 8
    const usable = Math.max(1, rect.width - handleWidth)
    const ratio =
      (event.clientX - rect.left - handleWidth / 2) / usable
    const clamped = Math.min(MAX_SPLIT, Math.max(MIN_SPLIT, ratio))
    splitRatioRef.current = clamped
    setSplitRatio(clamped)
  }, [])

  const endResize = useCallback((event: ReactPointerEvent<HTMLDivElement>) => {
    if (!dragRef.current.active) return
    dragRef.current.active = false
    setResizing(false)
    if (event.currentTarget.hasPointerCapture(event.pointerId)) {
      event.currentTarget.releasePointerCapture(event.pointerId)
    }
    window.localStorage.setItem(SPLIT_KEY, String(splitRatioRef.current))
  }, [])

  const nudgeSplit = useCallback((delta: number) => {
    const next = Math.min(
      MAX_SPLIT,
      Math.max(MIN_SPLIT, splitRatioRef.current + delta),
    )
    splitRatioRef.current = next
    setSplitRatio(next)
    window.localStorage.setItem(SPLIT_KEY, String(next))
  }, [])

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
          // token 级增量只用于聊天区的打字机效果，不进 Trace：
          // 一次回答几百个 chunk 会把语义事件淹掉，并且造成大量无意义 re-render。
          if (!e.streaming) setEvents((prev) => [...prev, e])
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
      <div
        className={`body${resizing ? ' resizing' : ''}`}
        ref={bodyRef}
        style={{
          gridTemplateColumns: `minmax(0, ${splitRatio}fr) 8px minmax(0, ${1 - splitRatio}fr)`,
        }}
      >
        <div className="panel">
          <ChatConsole
            messages={messages}
            onSend={handleSend}
            onStop={handleStop}
            running={running}
          />
        </div>
        <div
          className="split-handle"
          role="separator"
          aria-orientation="vertical"
          aria-label="调整对话与 Trace 的宽度"
          tabIndex={0}
          onPointerDown={startResize}
          onPointerMove={moveResize}
          onPointerUp={endResize}
          onPointerCancel={endResize}
          onKeyDown={(event) => {
            if (event.key === 'ArrowLeft') {
              event.preventDefault()
              nudgeSplit(-0.02)
            } else if (event.key === 'ArrowRight') {
              event.preventDefault()
              nudgeSplit(0.02)
            }
          }}
        />
        <div className="panel">
          <TracePanel events={events} />
          <TraceSummary taskId={taskId} done={done} />
          <ApprovalPanel />
        </div>
      </div>
    </div>
  )
}
