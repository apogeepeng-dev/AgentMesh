export default function TracePanel() {
  return (
    <>
      <div className="panel-title">实时 Trace</div>
      <div className="trace">
        <div className="event">
          <span className="badge tool">tool_call</span>
          <div className="body">generate_image {'{prompt: "cyberpunk cat"}'}</div>
        </div>
        <div className="event">
          <span className="badge final">final_answer</span>
          <div className="body">✅ 图片已生成</div>
        </div>
      </div>
      <div className="summary">
        <div className="metric">
          <div className="v">3.2s</div>
          <div className="k">latency</div>
        </div>
        <div className="metric">
          <div className="v">1,240</div>
          <div className="k">tokens</div>
        </div>
        <div className="metric">
          <div className="v">$0.004</div>
          <div className="k">cost</div>
        </div>
      </div>
    </>
  )
}
