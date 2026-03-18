import { useEffect } from 'react'
import axios from 'axios'
import { Header } from '../components/layout/Header'
import { TradesTable } from '../components/trades/TradesTable'
import { useBotStore } from '../store/botStore'

export default function Trades() {
  const trades = useBotStore((s) => s.trades)
  const setTrades = useBotStore((s) => s.setTrades)

  // Fetch trades on mount (WS doesn't push full history)
  useEffect(() => {
    axios.get('/api/trades?limit=200').then((r) => setTrades(r.data)).catch(() => {})
  }, [setTrades])

  return (
    <div className="flex flex-col h-full overflow-hidden">
      <Header title="Trade History" />
      <div className="flex-1 overflow-y-auto p-6">
        <section className="bg-zinc-900 border border-zinc-800 rounded-lg p-4">
          <TradesTable trades={trades} />
        </section>
      </div>
    </div>
  )
}
