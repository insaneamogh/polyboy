import type { Signal } from '../../types'

interface SignalFeedProps {
  signals: Signal[]
  compact?: boolean
}

const STRENGTH_COLORS: Record<string, string> = {
  STRONG: 'bg-emerald-500/20 text-emerald-400 border-emerald-500/30',
  MEDIUM: 'bg-yellow-500/20 text-yellow-400 border-yellow-500/30',
  WEAK:   'bg-zinc-500/20 text-zinc-400 border-zinc-500/30',
  UNKNOWN:'bg-zinc-500/20 text-zinc-500 border-zinc-500/30',
}

function formatTime(ts: string) {
  try {
    return new Date(ts).toLocaleTimeString('en-US', { hour12: false })
  } catch {
    return ts
  }
}

export function SignalFeed({ signals, compact = false }: SignalFeedProps) {
  const shown = compact ? signals.slice(0, 5) : signals

  if (shown.length === 0) {
    return (
      <div className="text-center py-8 text-zinc-600 font-mono text-sm">
        No signals yet — scanning in progress…
      </div>
    )
  }

  return (
    <div className="space-y-1.5">
      {shown.map((sig, i) => (
        <div
          key={`${sig.market_id}-${sig.ts}-${i}`}
          className="flex items-start gap-3 bg-zinc-900/60 border border-zinc-800 rounded-md px-3 py-2"
        >
          {/* Time */}
          <span className="text-zinc-600 text-xs font-mono shrink-0 mt-0.5 w-16">
            {formatTime(sig.ts)}
          </span>

          {/* Strategy */}
          <span className="text-zinc-500 text-xs font-mono shrink-0 w-20 truncate">
            {sig.strategy.replace('_', '\u200b_')}
          </span>

          {/* Direction badge */}
          <span
            className={`text-xs font-mono font-medium px-1.5 py-0.5 rounded shrink-0 ${
              sig.direction === 'YES'
                ? 'bg-emerald-500/20 text-emerald-400'
                : 'bg-red-500/20 text-red-400'
            }`}
          >
            {sig.direction}
          </span>

          {/* Market snippet */}
          <span className="text-zinc-300 text-xs font-mono flex-1 truncate" title={sig.market_id}>
            {sig.market_id.substring(0, compact ? 20 : 36)}
          </span>

          {/* Edge */}
          <span
            className={`text-xs font-mono shrink-0 ${
              Math.abs(sig.edge) >= 0.12
                ? 'text-emerald-400'
                : Math.abs(sig.edge) >= 0.06
                ? 'text-yellow-400'
                : 'text-zinc-400'
            }`}
          >
            {sig.edge > 0 ? '+' : ''}{(sig.edge * 100).toFixed(1)}%
          </span>

          {/* Strength badge */}
          <span
            className={`text-xs font-mono px-1.5 py-0.5 rounded border shrink-0 ${
              STRENGTH_COLORS[sig.strength] ?? STRENGTH_COLORS.UNKNOWN
            }`}
          >
            {sig.strength}
          </span>
        </div>
      ))}
    </div>
  )
}
