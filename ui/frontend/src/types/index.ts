// ─── Portfolio ────────────────────────────────────────────────────────────────

export interface EquityPoint {
  ts: string
  value: number
}

export interface PortfolioData {
  portfolio_usdc: number
  deployed_usdc: number
  realized_pnl: number
  open_positions: number
  closed_trades: number
  win_rate: number
  equity_history: EquityPoint[]
}

// ─── Positions ────────────────────────────────────────────────────────────────

export interface Position {
  market_id: string
  token_id: string
  direction: 'YES' | 'NO'
  strategy: string
  entry_price: number
  current_price: number
  size_usdc: number
  size_shares: number
  unrealized_pnl: number
  unrealized_pnl_pct: number
  mae: number
  mfe: number
  category: string
  entry_time: string
  days_initial: number
  hedge_symbol: string | null
  hedge_size: number
  hedge_side: string
}

// ─── Trades ───────────────────────────────────────────────────────────────────

export interface ClosedTrade {
  market_id: string
  strategy: string
  direction: 'YES' | 'NO'
  entry_price: number
  exit_price: number
  size_shares: number
  realized_pnl: number
  realized_pnl_pct: number
  mae: number
  mfe: number
  hold_time_hours: number
  exit_reason: string
}

// ─── Signals ──────────────────────────────────────────────────────────────────

export interface Signal {
  market_id: string
  direction: 'YES' | 'NO'
  strategy: string
  model_prob: number
  market_price: number
  edge: number
  confidence: number
  rationale: string
  strength: 'WEAK' | 'MEDIUM' | 'STRONG' | 'UNKNOWN'
  ts: string
}

// ─── Strategies ───────────────────────────────────────────────────────────────

export interface StrategyStatus {
  name: string
  running: boolean
  scan_interval_sec: number
}

// ─── Risk ─────────────────────────────────────────────────────────────────────

export interface RiskSummary {
  halted: boolean
  halt_reason: string
  portfolio_peak: number
  daily_start_value: number
  current_drawdown_pct: number
  daily_pnl_pct: number
  total_exposure_pct: number
  error?: string
}

// ─── WebSocket message envelope ───────────────────────────────────────────────

export type WsMessageType = 'portfolio' | 'positions' | 'signals' | 'risk' | 'strategies' | 'heartbeat'

export interface WsMessage<T = unknown> {
  type: WsMessageType
  ts: string
  payload: T
}
