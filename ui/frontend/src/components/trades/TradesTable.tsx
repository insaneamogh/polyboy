import type { ClosedTrade } from '../../types'

interface TradesTableProps {
  trades: ClosedTrade[]
}

function pnlClass(v: number) {
  if (v > 0) return 'text-emerald-400'
  if (v < 0) return 'text-red-400'
  return 'text-zinc-400'
}

const EXIT_LABELS: Record<string, string> = {
  target: 'Target',
  stop: 'Stop',
  expiry: 'Expiry',
  manual: 'Manual',
}

export function TradesTable({ trades }: TradesTableProps) {
  if (trades.length === 0) {
    return (
      <div className="text-center py-8 text-zinc-600 font-mono text-sm">
        No closed trades yet
      </div>
    )
  }

  const totalPnl = trades.reduce((s, t) => s + t.realized_pnl, 0)
  const wins = trades.filter((t) => t.realized_pnl > 0).length
  const winRate = trades.length > 0 ? (wins / trades.length) * 100 : 0
  const avgHold = trades.reduce((s, t) => s + t.hold_time_hours, 0) / trades.length

  return (
    <div className="space-y-4">
      {/* Summary bar */}
      <div className="grid grid-cols-4 gap-3 text-xs font-mono">
        <div className="bg-zinc-900 border border-zinc-800 rounded p-3">
          <div className="text-zinc-500 mb-1">Total P&L</div>
          <div className={`text-base font-semibold ${pnlClass(totalPnl)}`}>
            {totalPnl >= 0 ? '+' : ''}${totalPnl.toFixed(2)}
          </div>
        </div>
        <div className="bg-zinc-900 border border-zinc-800 rounded p-3">
          <div className="text-zinc-500 mb-1">Win Rate</div>
          <div className={`text-base font-semibold ${winRate >= 50 ? 'text-emerald-400' : 'text-zinc-300'}`}>
            {winRate.toFixed(1)}%
          </div>
        </div>
        <div className="bg-zinc-900 border border-zinc-800 rounded p-3">
          <div className="text-zinc-500 mb-1">Trades</div>
          <div className="text-base font-semibold text-zinc-200">{trades.length}</div>
        </div>
        <div className="bg-zinc-900 border border-zinc-800 rounded p-3">
          <div className="text-zinc-500 mb-1">Avg Hold</div>
          <div className="text-base font-semibold text-zinc-200">{avgHold.toFixed(1)}h</div>
        </div>
      </div>

      {/* Table */}
      <div className="overflow-x-auto">
        <table className="w-full text-xs font-mono">
          <thead>
            <tr className="border-b border-zinc-800 text-zinc-500 text-left">
              <th className="pb-2 pr-3">Market</th>
              <th className="pb-2 pr-3">Dir</th>
              <th className="pb-2 pr-3">Strategy</th>
              <th className="pb-2 pr-3 text-right">Entry</th>
              <th className="pb-2 pr-3 text-right">Exit</th>
              <th className="pb-2 pr-3 text-right">P&L $</th>
              <th className="pb-2 pr-3 text-right">P&L %</th>
              <th className="pb-2 pr-3 text-right">Hold</th>
              <th className="pb-2 text-right">Exit</th>
            </tr>
          </thead>
          <tbody>
            {trades.map((t, i) => (
              <tr key={`${t.market_id}-${i}`} className="border-b border-zinc-900 hover:bg-zinc-900/40 transition-colors">
                <td className="py-2 pr-3 text-zinc-300 max-w-[140px] truncate" title={t.market_id}>
                  {t.market_id.substring(0, 16)}…
                </td>
                <td className="py-2 pr-3">
                  <span className={t.direction === 'YES' ? 'text-emerald-400' : 'text-red-400'}>
                    {t.direction}
                  </span>
                </td>
                <td className="py-2 pr-3 text-zinc-400">{t.strategy.replace('_', ' ')}</td>
                <td className="py-2 pr-3 text-right text-zinc-300">{t.entry_price.toFixed(3)}</td>
                <td className="py-2 pr-3 text-right text-zinc-300">{t.exit_price.toFixed(3)}</td>
                <td className={`py-2 pr-3 text-right ${pnlClass(t.realized_pnl)}`}>
                  {t.realized_pnl >= 0 ? '+' : ''}${t.realized_pnl.toFixed(2)}
                </td>
                <td className={`py-2 pr-3 text-right ${pnlClass(t.realized_pnl_pct)}`}>
                  {(t.realized_pnl_pct * 100).toFixed(1)}%
                </td>
                <td className="py-2 pr-3 text-right text-zinc-500">{t.hold_time_hours.toFixed(1)}h</td>
                <td className="py-2 text-right">
                  <span className={`px-1.5 py-0.5 rounded text-xs ${
                    t.exit_reason === 'stop'
                      ? 'bg-red-500/20 text-red-400'
                      : t.exit_reason === 'target'
                      ? 'bg-emerald-500/20 text-emerald-400'
                      : 'bg-zinc-800 text-zinc-400'
                  }`}>
                    {EXIT_LABELS[t.exit_reason] ?? t.exit_reason}
                  </span>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  )
}
