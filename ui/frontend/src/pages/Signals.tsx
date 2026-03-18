import { Header } from '../components/layout/Header'
import { SignalFeed } from '../components/signals/SignalFeed'
import { useBotStore } from '../store/botStore'

const STRATEGIES = ['longshot_fade', 'llm_trader', 'arb_trader', 'binance_poly', 'all'] as const

export default function Signals() {
  const signals = useBotStore((s) => s.signals)

  const byStrategy: Record<string, number> = {}
  for (const s of signals) {
    byStrategy[s.strategy] = (byStrategy[s.strategy] ?? 0) + 1
  }

  return (
    <div className="flex flex-col h-full overflow-hidden">
      <Header title="Signal Feed" />
      <div className="flex-1 overflow-y-auto p-6 space-y-4">

        {/* Stats row */}
        <div className="flex flex-wrap gap-3">
          {Object.entries(byStrategy).map(([strat, count]) => (
            <span key={strat} className="bg-zinc-900 border border-zinc-800 rounded px-3 py-1 text-xs font-mono text-zinc-400">
              {strat.replace('_', ' ')}: <span className="text-zinc-200">{count}</span>
            </span>
          ))}
          <span className="bg-zinc-900 border border-zinc-800 rounded px-3 py-1 text-xs font-mono text-zinc-400">
            Total: <span className="text-zinc-200">{signals.length}</span>
          </span>
        </div>

        <section className="bg-zinc-900 border border-zinc-800 rounded-lg p-4">
          <h2 className="text-xs font-mono text-zinc-500 uppercase tracking-wider mb-3">
            Live Signal Feed (last 100)
          </h2>
          <SignalFeed signals={signals} />
        </section>

      </div>
    </div>
  )
}
