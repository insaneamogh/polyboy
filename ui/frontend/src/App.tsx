import { BrowserRouter, Routes, Route } from 'react-router-dom'
import { useEffect } from 'react'
import axios from 'axios'
import { Sidebar } from './components/layout/Sidebar'
import { useWebSocket } from './hooks/useWebSocket'
import { useBotStore } from './store/botStore'

import Dashboard from './pages/Dashboard'
import Positions from './pages/Positions'
import Signals from './pages/Signals'
import Trades from './pages/Trades'
import Controls from './pages/Controls'

function AppInner() {
  const { setStrategies, setTrades } = useBotStore()

  // Connect WebSocket for live updates
  useWebSocket()

  // Bootstrap REST data on mount
  useEffect(() => {
    axios.get('/api/strategies').then((r) => setStrategies(r.data)).catch(() => {})
    axios.get('/api/trades').then((r) => setTrades(r.data)).catch(() => {})
  }, [setStrategies, setTrades])

  return (
    <div className="flex h-screen bg-terminal text-zinc-100 overflow-hidden">
      <Sidebar />
      <main className="flex-1 flex flex-col min-w-0 overflow-hidden">
        <Routes>
          <Route path="/"          element={<Dashboard />} />
          <Route path="/positions" element={<Positions />} />
          <Route path="/signals"   element={<Signals />} />
          <Route path="/trades"    element={<Trades />} />
          <Route path="/controls"  element={<Controls />} />
        </Routes>
      </main>
    </div>
  )
}

export default function App() {
  return (
    <BrowserRouter>
      <AppInner />
    </BrowserRouter>
  )
}
