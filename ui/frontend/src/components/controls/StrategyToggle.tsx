import { useState } from 'react'
import { Play, Square, Clock } from 'lucide-react'
import axios from 'axios'
import { useBotStore } from '../../store/botStore'
import type { StrategyStatus } from '../../types'

interface StrategyToggleProps {
  strategy: StrategyStatus
}

const STRATEGY_LABELS: Record<string, { label: string; desc: string }> = {
  longshot_fade: {
    label: 'Longshot Fade',
    desc: 'MAKER on NO side — fades overpriced longshots via calibration surface M(p,t)',
  },
  llm_trader: {
    label: 'LLM Trader',
    desc: 'Claude-powered news assessment — finds mispriced markets via edge > 8%',
  },
  arb_trader: {
    label: 'Arb Trader',
    desc: 'Complete-set arbitrage — buys YES+NO when sum < $1.00',
  },
  binance_poly: {
    label: 'Binance Poly',
    desc: 'BTC/ETH momentum → Polymarket crypto signals + delta-neutral hedge',
  },
}

export function StrategyToggle({ strategy }: StrategyToggleProps) {
  const [loading, setLoading] = useState(false)
  const updateStrategyStatus = useBotStore((s) => s.updateStrategyStatus)
  const info = STRATEGY_LABELS[strategy.name] ?? { label: strategy.name, desc: '' }

  async function toggle() {
    setLoading(true)
    try {
      const res = await axios.post(`/api/strategies/${strategy.name}/toggle`)
      updateStrategyStatus(strategy.name, res.data.running)
    } catch (err) {
      console.error('Toggle failed:', err)
    } finally {
      setLoading(false)
    }
  }

  return (
    <div className={`bg-zinc-900 border rounded-lg p-4 transition-colors ${
      strategy.running
        ? 'border-emerald-500/30'
        : 'border-zinc-800'
    }`}>
      <div className="flex items-start justify-between gap-3">
        <div className="flex-1 min-w-0">
          <div className="flex items-center gap-2 mb-1">
            <span className="text-zinc-100 font-mono font-medium text-sm">{info.label}</span>
            <span className={`w-2 h-2 rounded-full shrink-0 ${
              strategy.running ? 'bg-emerald-400 animate-pulse' : 'bg-zinc-600'
            }`} />
          </div>
          <p className="text-zinc-500 text-xs font-mono leading-relaxed">{info.desc}</p>
          <div className="flex items-center gap-1 mt-2 text-zinc-600 text-xs font-mono">
            <Clock size={10} />
            <span>Scan every {strategy.scan_interval_sec}s</span>
          </div>
        </div>

        <button
          onClick={toggle}
          disabled={loading}
          className={`shrink-0 flex items-center gap-1.5 px-3 py-1.5 rounded text-xs font-mono font-medium transition-all ${
            strategy.running
              ? 'bg-red-500/15 text-red-400 border border-red-500/30 hover:bg-red-500/25'
              : 'bg-emerald-500/15 text-emerald-400 border border-emerald-500/30 hover:bg-emerald-500/25'
          } disabled:opacity-50`}
        >
          {loading ? (
            <span className="animate-spin">◌</span>
          ) : strategy.running ? (
            <><Square size={12} /> STOP</>
          ) : (
            <><Play size={12} /> START</>
          )}
        </button>
      </div>
    </div>
  )
}
