import {
  AreaChart,
  Area,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  ResponsiveContainer,
} from 'recharts'
import type { EquityPoint } from '../../types'

interface EquityCurveProps {
  data: EquityPoint[]
}

function formatTime(ts: string) {
  try {
    return new Date(ts).toLocaleTimeString('en-US', {
      hour: '2-digit',
      minute: '2-digit',
      hour12: false,
    })
  } catch {
    return ts
  }
}

function formatUSD(v: number) {
  return `$${v.toFixed(0)}`
}

export function EquityCurve({ data }: EquityCurveProps) {
  if (!data || data.length === 0) {
    return (
      <div className="h-48 flex items-center justify-center text-zinc-600 font-mono text-sm">
        No equity data yet — recording starts at bot launch
      </div>
    )
  }

  // Determine color based on first vs last
  const first = data[0]?.value ?? 0
  const last = data[data.length - 1]?.value ?? 0
  const isPositive = last >= first
  const strokeColor = isPositive ? '#34d399' : '#f87171'
  const fillId = isPositive ? 'equityGreen' : 'equityRed'
  const fillColor = isPositive ? '#34d399' : '#f87171'

  return (
    <ResponsiveContainer width="100%" height={180}>
      <AreaChart data={data} margin={{ top: 4, right: 8, left: 0, bottom: 0 }}>
        <defs>
          <linearGradient id={fillId} x1="0" y1="0" x2="0" y2="1">
            <stop offset="5%" stopColor={fillColor} stopOpacity={0.25} />
            <stop offset="95%" stopColor={fillColor} stopOpacity={0} />
          </linearGradient>
        </defs>
        <CartesianGrid strokeDasharray="3 3" stroke="#27272a" vertical={false} />
        <XAxis
          dataKey="ts"
          tickFormatter={formatTime}
          tick={{ fill: '#71717a', fontSize: 10, fontFamily: 'monospace' }}
          axisLine={false}
          tickLine={false}
          interval="preserveStartEnd"
        />
        <YAxis
          tickFormatter={formatUSD}
          tick={{ fill: '#71717a', fontSize: 10, fontFamily: 'monospace' }}
          axisLine={false}
          tickLine={false}
          width={55}
        />
        <Tooltip
          contentStyle={{
            background: '#18181b',
            border: '1px solid #3f3f46',
            borderRadius: 6,
            fontFamily: 'monospace',
            fontSize: 12,
          }}
          labelFormatter={formatTime}
          formatter={(v: number) => [`$${v.toFixed(2)}`, 'Portfolio']}
        />
        <Area
          type="monotone"
          dataKey="value"
          stroke={strokeColor}
          strokeWidth={2}
          fill={`url(#${fillId})`}
          dot={false}
          activeDot={{ r: 4, fill: strokeColor }}
        />
      </AreaChart>
    </ResponsiveContainer>
  )
}
