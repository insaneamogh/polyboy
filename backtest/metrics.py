"""
Backtest performance metrics.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass

import numpy as np
import pandas as pd

log = logging.getLogger(__name__)


@dataclass
class BacktestMetrics:
    total_trades: int
    win_rate: float
    avg_edge: float
    total_return_pct: float
    sharpe_ratio: float
    max_drawdown: float
    avg_mae: float          # avg max adverse excursion per trade
    avg_mfe: float          # avg max favorable excursion per trade
    avg_kelly_f: float
    calmar_ratio: float     # annual return / max drawdown

    def print_report(self):
        print("\n" + "═" * 50)
        print("  BACKTEST RESULTS")
        print("═" * 50)
        print(f"  Total trades      : {self.total_trades}")
        print(f"  Win rate          : {self.win_rate:.1%}")
        print(f"  Avg edge/trade    : {self.avg_edge:+.3f}")
        print(f"  Total return      : {self.total_return_pct:+.1%}")
        print(f"  Sharpe Ratio      : {self.sharpe_ratio:.2f}")
        print(f"  Max Drawdown      : {self.max_drawdown:.1%}")
        print(f"  Calmar Ratio      : {self.calmar_ratio:.2f}")
        print(f"  Avg MAE           : {self.avg_mae:.3f}")
        print(f"  Avg MFE           : {self.avg_mfe:.3f}")
        print(f"  Avg Kelly f*      : {self.avg_kelly_f:.3f}")
        print("═" * 50)
        if self.sharpe_ratio >= 2.0:
            print("  ✓ Sharpe >= 2.0 — READY FOR LIVE")
        elif self.sharpe_ratio >= 1.5:
            print("  ~ Sharpe 1.5–2.0 — ACCEPTABLE")
        else:
            print("  ✗ Sharpe < 1.5 — DO NOT DEPLOY LIVE")
        print()


def compute_metrics(trades: list[dict], initial_capital: float = 1000.0) -> BacktestMetrics:
    """
    trades: list of dicts with keys:
      entry_price, exit_price, model_prob, size_usdc, mae, mfe, kelly_f
    """
    if not trades:
        return BacktestMetrics(0, 0, 0, 0, 0, 0, 0, 0, 0, 0)

    df = pd.DataFrame(trades)
    df["pnl"] = (df["exit_price"] - df["entry_price"]) * (df["size_usdc"] / df["entry_price"])
    df["return"] = (df["exit_price"] - df["entry_price"]) / df["entry_price"]
    df["log_return"] = np.log(df["exit_price"] / df["entry_price"].clip(lower=1e-6))
    df["win"] = df["pnl"] > 0
    df["edge"] = df["model_prob"] - df["entry_price"]

    # Portfolio equity curve
    equity = initial_capital + df["pnl"].cumsum()
    equity = np.concatenate([[initial_capital], equity.values])

    # Drawdown
    running_max = np.maximum.accumulate(equity)
    drawdowns = (running_max - equity) / running_max
    max_dd = drawdowns.max()

    # Sharpe Ratio (annualized, assume 252 trading days)
    log_returns = df["log_return"].values
    rf_daily = 0.0001  # ~4% annual
    mean_ret = log_returns.mean()
    std_ret = log_returns.std()
    sharpe = (mean_ret - rf_daily) / std_ret * np.sqrt(252) if std_ret > 0 else 0.0

    # Calmar
    annual_return = (equity[-1] / equity[0]) ** (252 / max(len(df), 1)) - 1
    calmar = annual_return / max_dd if max_dd > 0 else 0.0

    total_return = (equity[-1] - initial_capital) / initial_capital

    return BacktestMetrics(
        total_trades=len(df),
        win_rate=float(df["win"].mean()),
        avg_edge=float(df["edge"].mean()),
        total_return_pct=float(total_return),
        sharpe_ratio=float(sharpe),
        max_drawdown=float(max_dd),
        avg_mae=float(df.get("mae", pd.Series([0])).mean()),
        avg_mfe=float(df.get("mfe", pd.Series([0])).mean()),
        avg_kelly_f=float(df.get("kelly_f", pd.Series([0])).mean()),
        calmar_ratio=float(calmar),
    )
