import { create } from 'zustand'
import type {
  PortfolioData,
  Position,
  Signal,
  ClosedTrade,
  StrategyStatus,
  RiskSummary,
} from '../types'

interface BotStore {
  portfolio: PortfolioData | null
  positions: Position[]
  signals: Signal[]
  trades: ClosedTrade[]
  strategies: StrategyStatus[]
  risk: RiskSummary | null
  connected: boolean
  lastUpdate: string | null

  setPortfolio: (p: PortfolioData) => void
  setPositions: (p: Position[]) => void
  setSignals: (s: Signal[]) => void
  setTrades: (t: ClosedTrade[]) => void
  setStrategies: (s: StrategyStatus[]) => void
  setRisk: (r: RiskSummary) => void
  setConnected: (c: boolean) => void
  setLastUpdate: (ts: string) => void
  updateStrategyStatus: (name: string, running: boolean) => void
}

export const useBotStore = create<BotStore>((set) => ({
  portfolio: null,
  positions: [],
  signals: [],
  trades: [],
  strategies: [],
  risk: null,
  connected: false,
  lastUpdate: null,

  setPortfolio: (p) => set({ portfolio: p, lastUpdate: new Date().toISOString() }),
  setPositions: (p) => set({ positions: p }),
  setSignals: (s) => set({ signals: s }),
  setTrades: (t) => set({ trades: t }),
  setStrategies: (s) => set({ strategies: s }),
  setRisk: (r) => set({ risk: r }),
  setConnected: (c) => set({ connected: c }),
  setLastUpdate: (ts) => set({ lastUpdate: ts }),
  updateStrategyStatus: (name, running) =>
    set((state) => ({
      strategies: state.strategies.map((s) =>
        s.name === name ? { ...s, running } : s
      ),
    })),
}))
