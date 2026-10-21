import type { TraceEvent } from './lib/sse'

export interface Task {
  id: string
  goal: string
  status: string
}

export async function createTask(goal: string, sessionId?: string | null): Promise<Task> {
  const res = await fetch('/api/tasks', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    // session_id 随消息上传：后端据此回灌同会话历史，实现多轮记忆
    body: JSON.stringify({ goal, session_id: sessionId ?? null }),
  })
  if (!res.ok) throw new Error(`创建任务失败：${res.status}`)
  return res.json()
}

export interface Session {
  id: string
  title: string
}

/** 创建会话，返回带 id 的 Session。 */
export async function createSession(title = '新会话'): Promise<Session> {
  const res = await fetch('/api/sessions', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ title }),
  })
  if (!res.ok) throw new Error(`创建会话失败：${res.status}`)
  return res.json()
}

export async function runTask(taskId: string): Promise<void> {
  const res = await fetch(`/api/tasks/${taskId}/run`, { method: 'POST' })
  if (!res.ok) throw new Error(`启动任务失败：${res.status}`)
}

/**
 * 请求停止任务（幂等）。
 *
 * 后端立即返回 202，中止在下一个检查点生效；最终状态由后台会话落库为 aborted，
 * 事件流随之收到 `[DONE]`，因此调用方不需要额外轮询。
 */
export async function stopTask(taskId: string): Promise<Task> {
  const res = await fetch(`/api/tasks/${taskId}/stop`, { method: 'POST' })
  if (!res.ok) throw new Error(`停止任务失败：${res.status}`)
  return res.json()
}

export interface Trace {
  task_id: string
  latency_ms: number | null
  event_count: number
  total_prompt_tokens: number
  total_completion_tokens: number
  total_cost: number
}

export async function getTrace(taskId: string): Promise<Trace> {
  const res = await fetch(`/api/traces/${taskId}`)
  if (!res.ok) throw new Error(`获取 Trace 失败：${res.status}`)
  return res.json()
}

export interface Approval {
  id: string
  tool_name: string
  status: string
}

export async function listApprovals(): Promise<Approval[]> {
  const res = await fetch('/api/approvals')
  if (!res.ok) return []
  return res.json()
}

export async function approveApproval(id: string): Promise<void> {
  await fetch(`/api/approvals/${id}/approve`, { method: 'POST' })
}

export async function denyApproval(id: string): Promise<void> {
  await fetch(`/api/approvals/${id}/deny`, { method: 'POST' })
}

/** 通过 GET 流式读取任务事件，逐条回调。 */
export async function streamEvents(
  taskId: string,
  onEvent: (event: TraceEvent) => void,
): Promise<void> {
  const res = await fetch(`/api/tasks/${taskId}/stream`)
  if (!res.ok) throw new Error(`事件流连接失败：${res.status}`)
  if (!res.body) return
  const reader = res.body.getReader()
  const decoder = new TextDecoder()
  let buffer = ''
  for (;;) {
    const { done, value } = await reader.read()
    if (done) break
    buffer += decoder.decode(value, { stream: true })
    const lines = buffer.split('\n')
    buffer = lines.pop() ?? ''
    for (const line of lines) {
      if (!line.startsWith('data: ')) continue
      const payload = line.slice(6)
      if (payload === '[DONE]') return
      try {
        onEvent(JSON.parse(payload) as TraceEvent)
      } catch {
        // 忽略坏行
      }
    }
  }
}

/**
 * 回放已落库的事件（断线重连）。
 *
 * 只返回 durable 事件——流式增量不落库。这是安全的：整段内容由
 * assistant_message 承载，而回放的 seq 与推流的 seq 是同一套编号
 * （见后端 AgentSession._drain），所以 after 游标不会漏事件。
 */
export async function replayEvents(taskId: string, afterSeq = 0): Promise<TraceEvent[]> {
  const res = await fetch(`/api/tasks/${taskId}/events?after=${afterSeq}`)
  if (!res.ok) throw new Error(`事件回放失败：${res.status}`)
  const stored = (await res.json()) as Array<{
    id: string
    type: string
    data: Record<string, unknown>
    seq: number
    timestamp: number
  }>
  return stored.map((e) => ({
    id: e.id,
    type: e.type,
    data: e.data,
    seq: e.seq,
    timestamp: e.timestamp,
  }))
}
