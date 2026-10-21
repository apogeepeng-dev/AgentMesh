import { useCallback, useEffect, useRef, useState } from 'react'
import { approveApproval, denyApproval, listApprovals, type Approval } from '../api'

/** 轮询间隔：Agent 挂起后要让人尽快看到请求，2s 足够且不吵。 */
const POLL_INTERVAL_MS = 2000

/** 把后端给的参数摘要渲染成一行可读文本。 */
function summarize(a: Approval): string {
  const summary = a.arguments?.summary
  if (typeof summary !== 'string' || !summary) return ''
  return summary.length > 160 ? `${summary.slice(0, 160)}…` : summary
}

export default function ApprovalPanel() {
  const [approvals, setApprovals] = useState<Approval[]>([])
  const disposed = useRef(false)

  const refresh = useCallback(async () => {
    const next = await listApprovals()
    if (!disposed.current) setApprovals(next)
  }, [])

  useEffect(() => {
    disposed.current = false
    void refresh()
    // 轮询：Agent 在另一条协程里挂起，前端不刷新就永远看不到审批请求
    const timer = window.setInterval(() => void refresh(), POLL_INTERVAL_MS)
    return () => {
      disposed.current = true
      window.clearInterval(timer)
    }
  }, [refresh])

  async function act(id: string, approve: boolean) {
    // 先乐观移除：避免用户连点两次
    setApprovals((prev) => prev.filter((a) => a.id !== id))
    if (approve) await approveApproval(id)
    else await denyApproval(id, 'admin', '用户在面板上拒绝')
    await refresh()
  }

  if (approvals.length === 0) return null

  return (
    <div className="approval-list">
      <div className="panel-title">待审批（{approvals.length}）</div>
      {approvals.map((a) => (
        <div key={a.id} className="approval-card">
          <div className="approval-head">
            <span className="approval-name">{a.tool_name}</span>
            {a.risk && <span className="badge approval-risk">{a.risk}</span>}
          </div>
          {summarize(a) && <div className="approval-args">{summarize(a)}</div>}
          <div className="approval-hint">批准后 Agent 会继续执行这次调用</div>
          <div className="actions">
            <button className="btn btn-approve" onClick={() => void act(a.id, true)}>
              批准
            </button>
            <button className="btn btn-deny" onClick={() => void act(a.id, false)}>
              拒绝
            </button>
          </div>
        </div>
      ))}
    </div>
  )
}
