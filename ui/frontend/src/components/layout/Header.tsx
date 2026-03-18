import { useBotStore } from '../../store/botStore'

interface HeaderProps {
  title: string
}

export function Header({ title }: HeaderProps) {
  const lastUpdate = useBotStore((s) => s.lastUpdate)
  const risk = useBotStore((s) => s.risk)

  const ts = lastUpdate
    ? new Date(lastUpdate).toLocaleTimeString('en-US', { hour12: false })
    : '--:--:--'

  return (
    <header className="h-14 border-b border-zinc-800 bg-zinc-950/80 backdrop-blur flex items-center justify-between px-6 shrink-0">
      <h1 className="text-zinc-100 font-mono font-semibold text-sm tracking-wide uppercase">
        {title}
      </h1>
      <div className="flex items-center gap-4 text-xs font-mono text-zinc-500">
        {risk?.halted && (
          <span className="bg-red-500/20 text-red-400 border border-red-500/30 px-2 py-0.5 rounded animate-pulse">
            ⚠ TRADING HALTED: {risk.halt_reason}
          </span>
        )}
        <span>Updated: {ts}</span>
      </div>
    </header>
  )
}
