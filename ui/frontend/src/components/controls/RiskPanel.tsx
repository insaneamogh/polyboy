import { ShieldAlert, ShieldCheck } from 'lucide-react'
import type { RiskSummary } from '../../types'

interface RiskPanelProps {
  risk: RiskSummary | null
}

function Row({ label, value, warn }: { label: string; value: string; warn?: boolean }) {
  return (
    <div className="flex justify-between items-center py-2 border-b border-zinc-800 last:border-0">
      <span className="text-zinc-500 text-xs font-mono">{label}</span>
      <span className={`text-xs font-mono font-medium ${warn ? 'text-red-400' : 'text-zinc-200'}`}>
        {value}
      </span>
    </div>
  )
}

export function RiskPanel({ risk }: RiskPanelProps) {
  if (!risk) {
    return (
      <div className="bg-zinc-900 border border-zinc-800 rounded-lg p-4 text-zinc-600 font-mono text-xs">
        Loading risk state…
      </div>
    )
  }

  const drawdownWarn = (risk.current_drawdown_pct ?? 0) > 0.10
  const dailyWarn = (risk.daily_pnl_pct ?? 0) < -0.03

  return (
    <div className={`bg-zinc-900 border rounded-lg p-4 ${
      risk.halted ? 'border-red-500/50' : 'border-zinc-800'
    }`}>
      <div className="flex items-center gap-2 mb-3">
        {risk.halted ? (
          <ShieldAlert size={16} className="text-red-400" />
        ) : (
          <ShieldCheck size={16} className="text-emerald-400" />
        )}
        <span className="text-sm font-mono font-medium text-zinc-100">Risk Monitor</span>
        {risk.halted && (
          <span className="ml-auto bg-red-500/20 text-red-400 text-xs font-mono px-2 py-0.5 rounded border border-red-500/30 animate-pulse">
            HALTED
          </span>
        )}
      </div>

      {risk.halted && risk.halt_reason && (
        <div className="mb-3 bg-red-500/10 border border-red-500/30 rounded p-2 text-red-400 text-xs font-mono">
          Reason: {risk.halt_reason}
        </div>
      )}

      <Row label="Current Drawdown" value={`${((risk.current_drawdown_pct ?? 0) * 100).toFixed(2)}%`} warn={drawdownWarn} />
      <Row label="Portfolio Peak" value={`$${(risk.portfolio_peak ?? 0).toFixed(2)}`} />
      <Row label="Daily P&L" value={`${((risk.daily_pnl_pct ?? 0) * 100).toFixed(2)}%`} warn={dailyWarn} />
      <Row label="Daily Start Value" value={`$${(risk.daily_start_value ?? 0).toFixed(2)}`} />
      <Row label="Total Exposure" value={`${((risk.total_exposure_pct ?? 0) * 100).toFixed(1)}%`} warn={(risk.total_exposure_pct ?? 0) > 0.55} />

      {/* Thresholds reminder */}
      <div className="mt-3 pt-3 border-t border-zinc-800 text-xs text-zinc-600 font-mono space-y-0.5">
        <div>Halt at: drawdown &gt; 20% or daily loss &gt; 5%</div>
        <div>Max exposure: 60% | Per category: 20%</div>
      </div>
    </div>
  )
}
