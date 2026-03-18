import { useState } from 'react'
import axios from 'axios'
import { AlertTriangle } from 'lucide-react'
import { Header } from '../components/layout/Header'
import { StrategyToggle } from '../components/controls/StrategyToggle'
import { RiskPanel } from '../components/controls/RiskPanel'
import { useBotStore } from '../store/botStore'

export default function Controls() {
  const strategies = useBotStore((s) => s.strategies)
  const risk = useBotStore((s) => s.risk)
  const setStrategies = useBotStore((s) => s.setStrategies)

  const [haltLoading, setHaltLoading] = useState(false)
  const [haltDone, setHaltDone] = useState(false)

  async function haltAll() {
    if (!confirm('Halt ALL running strategies? This will stop all trading immediately.')) return
    setHaltLoading(true)
    try {
      await axios.post('/api/strategies/halt-all')
      setStrategies(strategies.map((s) => ({ ...s, running: false })))
      setHaltDone(true)
    } catch (err) {
      console.error('Halt failed:', err)
    } finally {
      setHaltLoading(false)
    }
  }

  const runningCount = strategies.filter((s) => s.running).length

  return (
    <div className="flex flex-col h-full overflow-hidden">
      <Header title="Controls" />
      <div className="flex-1 overflow-y-auto p-6 space-y-5">

        {/* Emergency halt */}
        <div className="bg-zinc-900 border border-red-500/20 rounded-lg p-4">
          <div className="flex items-center justify-between">
            <div>
              <div className="flex items-center gap-2 mb-1">
                <AlertTriangle size={16} className="text-red-400" />
                <span className="text-sm font-mono font-medium text-zinc-100">Emergency Halt</span>
              </div>
              <p className="text-xs text-zinc-500 font-mono">
                Immediately stop all {runningCount} running {runningCount === 1 ? 'strategy' : 'strategies'}.
                Open positions are NOT closed — only new signals are blocked.
              </p>
            </div>
            <button
              onClick={haltAll}
              disabled={haltLoading || runningCount === 0}
              className="shrink-0 flex items-center gap-1.5 px-4 py-2 rounded text-sm font-mono font-bold
                bg-red-500/15 text-red-400 border border-red-500/30
                hover:bg-red-500/25 transition-all
                disabled:opacity-40 disabled:cursor-not-allowed"
            >
              {haltLoading ? '…' : haltDone ? '✓ HALTED' : '⏹ HALT ALL'}
            </button>
          </div>
        </div>

        {/* Strategy toggles */}
        <div>
          <h2 className="text-xs font-mono text-zinc-500 uppercase tracking-wider mb-3">
            Strategy Control
          </h2>
          <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
            {strategies.length === 0 ? (
              <p className="text-zinc-600 text-xs font-mono col-span-2">
                No strategies registered — bot may not be running.
              </p>
            ) : (
              strategies.map((s) => (
                <StrategyToggle key={s.name} strategy={s} />
              ))
            )}
          </div>
        </div>

        {/* Risk panel */}
        <div>
          <h2 className="text-xs font-mono text-zinc-500 uppercase tracking-wider mb-3">
            Risk Monitor
          </h2>
          <RiskPanel risk={risk} />
        </div>

      </div>
    </div>
  )
}
