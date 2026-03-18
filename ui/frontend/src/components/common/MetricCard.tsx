import type { ReactNode } from 'react'

interface MetricCardProps {
  label: string
  value: ReactNode
  sub?: ReactNode
  positive?: boolean   // undefined = neutral, true = green, false = red
  icon?: ReactNode
}

export function MetricCard({ label, value, sub, positive, icon }: MetricCardProps) {
  const valueColor =
    positive === undefined
      ? 'text-zinc-100'
      : positive
      ? 'text-emerald-400'
      : 'text-red-400'

  return (
    <div className="bg-zinc-900 border border-zinc-800 rounded-lg p-4 flex flex-col gap-1">
      <div className="flex items-center justify-between">
        <span className="text-xs text-zinc-500 uppercase tracking-wider font-mono">{label}</span>
        {icon && <span className="text-zinc-600">{icon}</span>}
      </div>
      <div className={`text-2xl font-mono font-semibold ${valueColor}`}>{value}</div>
      {sub && <div className="text-xs text-zinc-500 font-mono">{sub}</div>}
    </div>
  )
}
