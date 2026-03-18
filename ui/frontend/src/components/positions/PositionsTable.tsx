import type { Position } from '../../types'

interface PositionsTableProps {
  positions: Position[]
  compact?: boolean
}

function fmt(v: number, decimals = 3) {
  return v.toFixed(decimals)
}

function pnlClass(v: number) {
  if (v > 0) return 'text-emerald-400'
  if (v < 0) return 'text-red-400'
  return 'text-zinc-400'
}

function age(entryTime: string) {
  const ms = Date.now() - new Date(entryTime).getTime()
  const h = Math.floor(ms / 3600000)
  const m = Math.floor((ms % 3600000) / 60000)
  return h > 0 ? `${h}h ${m}m` : `${m}m`
}

export function PositionsTable({ positions, compact = false }: PositionsTableProps) {
  if (positions.length === 0) {
    return (
      <div className="text-center py-8 text-zinc-600 font-mono text-sm">
        No open positions
      </div>
    )
  }

  return (
    <div className="overflow-x-auto">
      <table className="w-full text-xs font-mono">
        <thead>
          <tr className="border-b border-zinc-800 text-zinc-500 text-left">
            <th className="pb-2 pr-3">Market</th>
            <th className="pb-2 pr-3">Dir</th>
            <th className="pb-2 pr-3">Strategy</th>
            <th className="pb-2 pr-3 text-right">Entry</th>
            <th className="pb-2 pr-3 text-right">Current</th>
            <th className="pb-2 pr-3 text-right">PnL $</th>
            <th className="pb-2 pr-3 text-right">PnL %</th>
            <th className="pb-2 pr-3 text-right">Size</th>
            {!compact && <th className="pb-2 pr-3 text-right">MAE</th>}
            {!compact && <th className="pb-2 pr-3 text-right">MFE</th>}
            <th className="pb-2 text-right">Age</th>
          </tr>
        </thead>
        <tbody>
          {positions.map((pos) => (
            <tr key={pos.market_id} className="border-b border-zinc-900 hover:bg-zinc-900/40 transition-colors">
              <td className="py-2 pr-3 text-zinc-300 max-w-[140px] truncate" title={pos.market_id}>
                {pos.market_id.substring(0, 16)}…
              </td>
              <td className="py-2 pr-3">
                <span className={pos.direction === 'YES' ? 'text-emerald-400' : 'text-red-400'}>
                  {pos.direction}
                </span>
              </td>
              <td className="py-2 pr-3 text-zinc-400">{pos.strategy.replace('_', ' ')}</td>
              <td className="py-2 pr-3 text-right text-zinc-300">{fmt(pos.entry_price)}</td>
              <td className="py-2 pr-3 text-right text-zinc-300">{fmt(pos.current_price)}</td>
              <td className={`py-2 pr-3 text-right ${pnlClass(pos.unrealized_pnl)}`}>
                {pos.unrealized_pnl > 0 ? '+' : ''}${fmt(pos.unrealized_pnl, 2)}
              </td>
              <td className={`py-2 pr-3 text-right ${pnlClass(pos.unrealized_pnl_pct)}`}>
                {(pos.unrealized_pnl_pct * 100).toFixed(1)}%
              </td>
              <td className="py-2 pr-3 text-right text-zinc-400">${fmt(pos.size_usdc, 2)}</td>
              {!compact && (
                <td className="py-2 pr-3 text-right text-red-400/70">${fmt(pos.mae, 2)}</td>
              )}
              {!compact && (
                <td className="py-2 pr-3 text-right text-emerald-400/70">${fmt(pos.mfe, 2)}</td>
              )}
              <td className="py-2 text-right text-zinc-500">{age(pos.entry_time)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}
