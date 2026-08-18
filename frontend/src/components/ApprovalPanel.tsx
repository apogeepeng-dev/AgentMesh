import { useCallback, useEffect, useState } from 'react'
import { approveApproval, denyApproval, listApprovals, type Approval } from '../api'

export default function ApprovalPanel() {
  const [approvals, setApprovals] = useState<Approval[]>([])

  const refresh = useCallback(async () => {
    setApprovals(await listApprovals())
  }, [])

  useEffect(() => {
    void refresh()
  }, [refresh])

  async function act(id: string, approve: boolean) {
    if (approve) await approveApproval(id)
    else await denyApproval(id)
    await refresh()
  }

  if (approvals.length === 0) return null

  return (
    <div className="approval-list">
      <div className="panel-title">待审批</div>
      {approvals.map((a) => (
        <div key={a.id} className="approval-card">
          <span className="approval-name">{a.tool_name}</span>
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
