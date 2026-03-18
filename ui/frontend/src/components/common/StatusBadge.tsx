interface StatusBadgeProps {
  running: boolean
  label?: string
}

export function StatusBadge({ running, label }: StatusBadgeProps) {
  const text = label ?? (running ? 'ACTIVE' : 'STOPPED')
  return (
    <span
      className={`inline-flex items-center gap-1.5 px-2 py-0.5 rounded text-xs font-mono font-medium ${
        running
          ? 'bg-emerald-500/20 text-emerald-400 border border-emerald-500/30'
          : 'bg-red-500/20 text-red-400 border border-red-500/30'
      }`}
    >
      <span className={`w-1.5 h-1.5 rounded-full ${running ? 'bg-emerald-400 animate-pulse' : 'bg-red-400'}`} />
      {text}
    </span>
  )
}
