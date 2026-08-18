import ChatConsole from './components/ChatConsole'
import TracePanel from './components/TracePanel'

export default function App() {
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
          <ChatConsole />
        </div>
        <div className="panel">
          <TracePanel />
        </div>
      </div>
    </div>
  )
}
