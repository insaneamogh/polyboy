import { Header } from '../components/layout/Header'
import { MetricsBar } from '../components/portfolio/MetricsBar'
import { EquityCurve } from '../components/portfolio/EquityCurve'
import { PositionsTable } from '../components/positions/PositionsTable'
import { SignalFeed } from '../components/signals/SignalFeed'
import { useBotStore } from '../store/botStore'

export default function Dashboard() {
  const portfolio = useBotStore((s) => s.portfolio)
  const risk = useBotStore((s) => s.risk)
  const positions = useBotStore((s) => s.positions)
  const signals = useBotStore((s) => s.signals)

  return (
    <div className="flex flex-col h-full overflow-hidden">
      <Header title="Dashboard" />
      <div className="flex-1 overflow-y-auto p-6 space-y-5">

        {/* Metrics row */}
        <MetricsBar portfolio={portfolio} risk={risk} />

        {/* Equity curve */}
        <section className="bg-zinc-900 border border-zinc-800 rounded-lg p-4">
          <h2 className="text-xs font-mono text-zinc-500 uppercase tracking-wider mb-3">
            Equity Curve (24h)
          </h2>
          <EquityCurve data={portfolio?.equity_history ?? []} />
        </section>

        {/* Bottom two-column grid */}
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">

          {/* Open Positions */}
          <section className="bg-zinc-900 border border-zinc-800 rounded-lg p-4">
            <div className="flex items-center justify-between mb-3">
              <h2 className="text-xs font-mono text-zinc-500 uppercase tracking-wider">
                Open Positions ({positions.length})
              </h2>
              <a href="/positions" className="text-xs text-zinc-600 hover:text-zinc-400 font-mono transition-colors">
                View all →
              </a>
            </div>
            <PositionsTable positions={positions.slice(0, 5)} compact />
          </section>

          {/* Signal Feed */}
          <section className="bg-zinc-900 border border-zinc-800 rounded-lg p-4">
            <div className="flex items-center justify-between mb-3">
              <h2 className="text-xs font-mono text-zinc-500 uppercase tracking-wider">
                Recent Signals
              </h2>
              <a href="/signals" className="text-xs text-zinc-600 hover:text-zinc-400 font-mono transition-colors">
                View all →
              </a>
            </div>
            <SignalFeed signals={signals} compact />
          </section>

        </div>
      </div>
    </div>
  )
}
