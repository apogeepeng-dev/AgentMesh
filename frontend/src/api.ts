import type { TraceEvent } from './lib/sse'

export interface Task {
  id: string
  goal: string
  status: string
}

export async function createTask(goal: string): Promise<Task> {
  const res = await fetch('/api/tasks', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ goal }),
  })
  if (!res.ok) throw new Error(`创建任务失败：${res.status}`)
  return res.json()
}

export async function runTask(taskId: string): Promise<void> {
  const res = await fetch(`/api/tasks/${taskId}/run`, { method: 'POST' })
  if (!res.ok) throw new Error(`启动任务失败：${res.status}`)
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
