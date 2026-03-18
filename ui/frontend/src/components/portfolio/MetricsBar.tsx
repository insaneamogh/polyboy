import { DollarSign, TrendingUp, TrendingDown, Target, Activity, BarChart2 } from 'lucide-react'
import { MetricCard } from '../common/MetricCard'
import type { PortfolioData, RiskSummary } from '../../types'

interface MetricsBarProps {
  portfolio: PortfolioData | null
  risk: RiskSummary | null
}

function pct(v: number) {
  return `${(v * 100).toFixed(1)}%`
}

function usd(v: number) {
  return `$${v.toFixed(2)}`
}

export function MetricsBar({ portfolio, risk }: MetricsBarProps) {
  const pnl = portfolio?.realized_pnl ?? 0
  const pnlPositive = pnl >= 0
  const drawdown = risk?.current_drawdown_pct ?? 0

  return (
    <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-3">
      <MetricCard
        label="Portfolio"
        value={usd(portfolio?.portfolio_usdc ?? 0)}
        sub={`Deployed: ${usd(portfolio?.deployed_usdc ?? 0)}`}
        icon={<DollarSign size={14} />}
      />
      <MetricCard
        label="Realized P&L"
        value={`${pnlPositive ? '+' : ''}${usd(pnl)}`}
        positive={pnl !== 0 ? pnlPositive : undefined}
        icon={pnlPositive ? <TrendingUp size={14} /> : <TrendingDown size={14} />}
      />
      <MetricCard
        label="Win Rate"
        value={pct(portfolio?.win_rate ?? 0)}
        positive={(portfolio?.win_rate ?? 0) >= 0.5 ? true : undefined}
        icon={<Target size={14} />}
      />
      <MetricCard
        label="Open Positions"
        value={portfolio?.open_positions ?? 0}
        sub={`${portfolio?.closed_trades ?? 0} closed`}
        icon={<Activity size={14} />}
      />
      <MetricCard
        label="Drawdown"
        value={pct(drawdown)}
        positive={drawdown < 0.1 ? true : drawdown > 0.15 ? false : undefined}
        sub={`Peak: $${(risk?.portfolio_peak ?? 0).toFixed(0)}`}
        icon={<BarChart2 size={14} />}
      />
      <MetricCard
        label="Daily P&L"
        value={`${((risk?.daily_pnl_pct ?? 0) * 100).toFixed(2)}%`}
        positive={(risk?.daily_pnl_pct ?? 0) >= 0 ? true : false}
        sub={risk?.halted ? `⚠ HALTED` : 'Trading active'}
      />
    </div>
  )
}
