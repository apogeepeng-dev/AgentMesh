export default function ChatConsole() {
  return (
    <>
      <div className="panel-title">Chat Console</div>
      <div className="chat">
        <div className="msg user">
          帮我生成一张"赛博朋克风格的猫"，并确保画质清晰。
          <div className="meta">10:32:01</div>
        </div>
        <div className="msg assistant">
          好的，我先拆解任务：1) 生成图像 prompt；2) 调用图像生成；3) Critic 评分。
          <div className="meta">10:32:02 · planner</div>
        </div>
      </div>
      <div className="input-row">
        <input className="input" placeholder="输入任务目标…" />
        <button className="btn">发送</button>
      </div>
    </>
  )
}
