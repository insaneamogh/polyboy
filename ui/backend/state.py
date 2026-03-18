"""
BotState singleton — shared in-memory bridge between the trading bot and the UI layer.

All references are wired in main.py after initialization.
"""
from __future__ import annotations

import asyncio
from collections import deque
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Callable, Optional


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


@dataclass
class EquityPoint:
    ts: str
    value: float


class BotState:
    """
    Module-level singleton that holds live references to all bot components.
    Populated by main.py at startup; read by FastAPI route handlers and WS broadcaster.
    """

    def __init__(self):
        # Set by main.py after initialization
        self.tracker = None                          # execution.order_tracker.OrderTracker
        self.strategies: dict[str, Any] = {}         # name → BaseStrategy instance
        self._strategy_tasks: dict[str, asyncio.Task] = {}  # name → running Task
        self.signals_buffer: deque = deque(maxlen=100)       # last 100 SignalResult objects
        self.equity_history: list[EquityPoint] = []          # 1-min snapshots, max 1440 (24h)
        self.get_portfolio: Callable[[], float] = lambda: 0.0
        self._start_time: str = _now_iso()

    # ── Positions ─────────────────────────────────────────────────────────────

    def get_positions_json(self) -> list[dict]:
        if not self.tracker:
            return []
        result = []
        for market_id, pos in self.tracker.positions.items():
            result.append({
                "market_id": market_id,
                "token_id": pos.token_id,
                "direction": pos.direction,
                "strategy": pos.strategy,
                "entry_price": pos.entry_price,
                "current_price": pos.current_price,
                "size_usdc": pos.size_usdc,
                "size_shares": pos.size_shares,
                "unrealized_pnl": pos.unrealized_pnl,
                "unrealized_pnl_pct": pos.unrealized_pnl_pct,
                "mae": pos.max_adverse_excursion,
                "mfe": pos.max_favorable_excursion,
                "category": pos.category,
                "entry_time": pos.entry_time.isoformat(),
                "days_initial": pos.days_initial,
                "hedge_symbol": pos.hedge_symbol,
                "hedge_size": pos.hedge_size,
                "hedge_side": pos.hedge_side,
            })
        return result

    # ── Trades ────────────────────────────────────────────────────────────────

    def get_trades_json(self, limit: int = 50) -> list[dict]:
        if not self.tracker:
            return []
        trades = self.tracker.closed_trades[-limit:]
        return [
            {
                "market_id": t.market_id,
                "strategy": t.strategy,
                "direction": t.direction,
                "entry_price": t.entry_price,
                "exit_price": t.exit_price,
                "size_shares": t.size_shares,
                "realized_pnl": t.realized_pnl,
                "realized_pnl_pct": t.realized_pnl_pct,
                "mae": t.mae,
                "mfe": t.mfe,
                "hold_time_hours": t.hold_time_hours,
                "exit_reason": t.exit_reason,
            }
            for t in reversed(trades)
        ]

    # ── Portfolio summary ─────────────────────────────────────────────────────

    def get_portfolio_payload(self) -> dict:
        portfolio_usdc = self.get_portfolio()
        summary = self.tracker.summary() if self.tracker else {}
        return {
            "portfolio_usdc": portfolio_usdc,
            "deployed_usdc": summary.get("deployed_usdc", 0.0),
            "realized_pnl": summary.get("realized_pnl", 0.0),
            "open_positions": summary.get("open_positions", 0),
            "closed_trades": summary.get("closed_trades", 0),
            "win_rate": summary.get("win_rate", 0.0),
            "equity_history": [{"ts": e.ts, "value": e.value} for e in self.equity_history],
        }

    # ── Signals ───────────────────────────────────────────────────────────────

    def get_signals_json(self) -> list[dict]:
        result = []
        for sig in reversed(list(self.signals_buffer)):
            try:
                result.append({
                    "market_id": sig.market_id,
                    "direction": sig.direction,
                    "strategy": sig.strategy,
                    "model_prob": sig.model_prob,
                    "market_price": sig.market_price,
                    "edge": sig.edge,
                    "confidence": sig.confidence,
                    "rationale": sig.rationale,
                    "strength": sig.strength.name if hasattr(sig, "strength") else "UNKNOWN",
                    "ts": _now_iso(),
                })
            except Exception:
                pass
        return result

    # ── Strategies ────────────────────────────────────────────────────────────

    def get_strategies_json(self) -> list[dict]:
        from config.settings import (
            LONGSHOT_SCAN_INTERVAL_SEC, LLM_SCAN_INTERVAL_SEC,
            ARB_SCAN_INTERVAL_SEC, BINANCE_SCAN_INTERVAL_SEC,
        )
        intervals = {
            "longshot_fade": LONGSHOT_SCAN_INTERVAL_SEC,
            "llm_trader": LLM_SCAN_INTERVAL_SEC,
            "arb_trader": ARB_SCAN_INTERVAL_SEC,
            "binance_poly": BINANCE_SCAN_INTERVAL_SEC,
        }
        result = []
        for name, strategy in self.strategies.items():
            task = self._strategy_tasks.get(name)
            running = (
                task is not None
                and not task.done()
                and getattr(strategy, "_running", False)
            )
            result.append({
                "name": name,
                "running": running,
                "scan_interval_sec": intervals.get(name, 60),
            })
        return result

    async def toggle_strategy(self, name: str) -> dict:
        """Start or stop a named strategy. Returns new status dict."""
        strategy = self.strategies.get(name)
        if not strategy:
            return {"error": f"Unknown strategy: {name}"}

        task = self._strategy_tasks.get(name)
        currently_running = (
            task is not None
            and not task.done()
            and getattr(strategy, "_running", False)
        )

        if currently_running:
            # Stop it
            strategy.stop()
            if task:
                task.cancel()
                try:
                    await asyncio.wait_for(asyncio.shield(task), timeout=2.0)
                except Exception:
                    pass
            self._strategy_tasks.pop(name, None)
            return {"name": name, "running": False}
        else:
            # Start it
            strategy._running = True
            new_task = asyncio.create_task(strategy.run(), name=name)
            self._strategy_tasks[name] = new_task
            return {"name": name, "running": True}


# Module-level singleton — imported everywhere
bot_state = BotState()
