"""
Event-driven backtesting engine.
Replays trades from the Becker dataset chronologically.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Callable, Optional

import numpy as np
import pandas as pd

from backtest.metrics import compute_metrics, BacktestMetrics
from signals.longshot import mispricing, calibration_surface
from sizing.kelly import compute_sizing

log = logging.getLogger(__name__)


@dataclass
class BacktestPosition:
    market_id: str
    entry_price: float
    model_prob: float
    size_usdc: float
    direction: str
    strategy: str
    kelly_f: float
    max_adverse: float = 0.0
    max_favorable: float = 0.0
    entry_idx: int = 0


class BacktestEngine:
    """
    Simulates strategy logic on historical Becker data.
    Each tick: update prices → check signals → simulate fills.
    """

    def __init__(
        self,
        initial_capital: float = 1000.0,
        strategy: str = "longshot_bias",
    ):
        self._capital = initial_capital
        self._strategy = strategy
        self._positions: dict[str, BacktestPosition] = {}
        self._closed_trades: list[dict] = []
        self._equity_curve: list[float] = [initial_capital]

    def run(self, trades_df: pd.DataFrame) -> BacktestMetrics:
        """
        Run backtest on a DataFrame of historical trades.
        Expected columns: timestamp, market_id, price, volume, outcome, taker_side
        """
        if trades_df.empty:
            log.warning("BacktestEngine: empty trades dataframe")
            return compute_metrics([])

        log.info("Backtesting on %d ticks...", len(trades_df))

        for idx, row in trades_df.iterrows():
            market_id = str(row["market_id"])
            price = float(row["price"])
            outcome = str(row.get("outcome", ""))

            # Update existing positions
            self._update_positions(market_id, price, outcome, idx)

            # Check for new entry signal
            if market_id not in self._positions:
                self._check_entry(market_id, price, idx)

        # Close any remaining open positions at last price
        for mid in list(self._positions.keys()):
            pos = self._positions[mid]
            self._close_position(mid, pos.entry_price, "end_of_data")

        metrics = compute_metrics(self._closed_trades, self._capital)
        return metrics

    def _check_entry(self, market_id: str, price: float, idx: int):
        """Check if current price triggers an entry signal."""
        if self._strategy == "longshot_bias":
            if price > 0.15:
                return
            # Use calibration surface (assume 2 days remaining for simplicity)
            m = mispricing(price, days_remaining=2.0)
            if m < 0.04:
                return
            no_price = 1 - price
            model_prob_no = 1 - calibration_surface(price, 2.0)
            edge = model_prob_no - no_price

            sizing = compute_sizing(
                model_prob=model_prob_no,
                market_price=no_price,
                strategy=self._strategy,
                portfolio_usdc=self._capital,
            )
            if not sizing:
                return

            pos = BacktestPosition(
                market_id=market_id,
                entry_price=no_price,
                model_prob=model_prob_no,
                size_usdc=sizing.position_usdc,
                direction="NO",
                strategy=self._strategy,
                kelly_f=sizing.final_fraction,
                entry_idx=idx,
            )
            self._positions[market_id] = pos
            self._capital -= sizing.position_usdc

    def _update_positions(self, market_id: str, price: float, outcome: str, idx: int):
        """Update open positions and check exit conditions."""
        pos = self._positions.get(market_id)
        if not pos:
            return

        # For NO position: current value = (1 - price) * shares
        current_no_price = 1 - price

        pnl = (current_no_price - pos.entry_price) * (pos.size_usdc / pos.entry_price)
        if pnl < pos.max_adverse:
            pos.max_adverse = pnl
        if pnl > pos.max_favorable:
            pos.max_favorable = pnl

        # Exit at resolution
        if outcome in ("yes", "no"):
            final_price = 0.0 if outcome == "yes" else 1.0  # NO pays out if YES fails
            self._close_position(market_id, final_price, "resolution")

    def _close_position(self, market_id: str, exit_price: float, reason: str):
        pos = self._positions.pop(market_id, None)
        if not pos:
            return

        realized_pnl = (exit_price - pos.entry_price) * (pos.size_usdc / pos.entry_price)
        self._capital += pos.size_usdc + realized_pnl
        self._equity_curve.append(self._capital)

        self._closed_trades.append({
            "market_id": market_id,
            "entry_price": pos.entry_price,
            "exit_price": exit_price,
            "model_prob": pos.model_prob,
            "size_usdc": pos.size_usdc,
            "mae": abs(pos.max_adverse),
            "mfe": pos.max_favorable,
            "kelly_f": pos.kelly_f,
            "exit_reason": reason,
        })
