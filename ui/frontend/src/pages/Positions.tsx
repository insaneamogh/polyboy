import { Header } from '../components/layout/Header'
import { PositionsTable } from '../components/positions/PositionsTable'
import { useBotStore } from '../store/botStore'

export default function Positions() {
  const positions = useBotStore((s) => s.positions)

  const totalPnl = positions.reduce((s, p) => s + p.unrealized_pnl, 0)
  const totalDeployed = positions.reduce((s, p) => s + p.size_usdc, 0)

  return (
    <div className="flex flex-col h-full overflow-hidden">
      <Header title="Open Positions" />
      <div className="flex-1 overflow-y-auto p-6 space-y-4">

        {/* Summary */}
        <div className="flex gap-4 text-xs font-mono text-zinc-400">
          <span>{positions.length} positions open</span>
          <span>·</span>
          <span>Deployed: <span className="text-zinc-200">${totalDeployed.toFixed(2)}</span></span>
          <span>·</span>
          <span>
            Unrealized P&L:{' '}
            <span className={totalPnl >= 0 ? 'text-emerald-400' : 'text-red-400'}>
              {totalPnl >= 0 ? '+' : ''}${totalPnl.toFixed(2)}
            </span>
          </span>
        </div>

        <section className="bg-zinc-900 border border-zinc-800 rounded-lg p-4">
          <PositionsTable positions={positions} />
        </section>

      </div>
    </div>
  )
}
