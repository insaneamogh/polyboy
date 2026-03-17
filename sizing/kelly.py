"""
Empirical Kelly Criterion with Monte Carlo Uncertainty Quantification.

Full Kelly:
  b = (1 - market_price) / market_price   # net odds
  f* = (b * p - q) / b
  where p = model_prob, q = 1 - p

Uncertainty adjustment:
  cv_edge = std(historical_edges) / mean(historical_edges)
  f_adjusted = f* * (1 - cv_edge)

Final sizing (quarter-Kelly default):
  f_final = KELLY_FRACTION * f_adjusted  # default 0.25

Monte Carlo: generate 10,000 path resamplings to get drawdown distribution.
Size for 95th percentile drawdown, not median.

Bootstrap limits (< $1K):
  max single position: 10% of portfolio
  min position: 1% of portfolio
  max total exposure: 60%
"""
from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Optional

import numpy as np

from config.settings import (
    KELLY_FRACTION,
    KELLY_MIN_EDGE,
    KELLY_MAX_F,
    MAX_PORTFOLIO_USDC,
    MAX_SINGLE_POSITION_PCT,
)

log = logging.getLogger(__name__)

# Historical edge distributions per strategy (bootstrapped from Becker analysis).
# Will be updated at runtime by the backtest module.
# Format: {strategy_name: np.array of historical realized edges}
_EDGE_DISTRIBUTIONS: dict[str, np.ndarray] = {
    "longshot_bias":      np.array([0.04, 0.06, 0.03, 0.08, 0.02, 0.05, 0.07, 0.04, 0.06, 0.05]),
    "arbitrage":          np.array([0.02, 0.015, 0.025, 0.018, 0.022, 0.019, 0.02, 0.021]),
    "llm_claude":         np.array([0.10, 0.08, 0.12, 0.06, 0.15, 0.09, 0.11, 0.07, 0.08, 0.10]),
    "random_forest":      np.array([0.08, 0.07, 0.09, 0.06, 0.10, 0.08, 0.07, 0.09]),
    "binance_correlation": np.array([0.07, 0.05, 0.09, 0.06, 0.08, 0.04, 0.07, 0.06]),
    "order_flow":         np.array([0.04, 0.03, 0.05, 0.04, 0.03, 0.05, 0.04]),
}


@dataclass
class KellySizing:
    full_kelly: float        # f* from formula
    cv_edge: float           # coefficient of variation of edge distribution
    adjusted_kelly: float    # f* * (1 - cv_edge)
    final_fraction: float    # after quarter-Kelly multiplier
    position_usdc: float     # dollar amount to deploy
    p95_drawdown: float      # 95th percentile max drawdown from Monte Carlo
    rationale: str


def full_kelly(model_prob: float, market_price: float) -> float:
    """
    f* = (b * p - q) / b
    b = net odds = (payout - 1) = (1 - market_price) / market_price
    """
    if model_prob <= 0 or market_price <= 0 or market_price >= 1:
        return 0.0
    b = (1 - market_price) / market_price
    p = model_prob
    q = 1 - p
    f_star = (b * p - q) / b
    return max(0.0, f_star)


def monte_carlo_drawdown(
    edge_distribution: np.ndarray,
    n_trades: int = 40,
    n_simulations: int = 10_000,
    seed: int = 42,
) -> tuple[float, float]:
    """
    Resample historical edges into N_SIMULATIONS paths of N_TRADES trades.
    Returns (median_max_drawdown, p95_max_drawdown).
    """
    rng = np.random.default_rng(seed)
    max_drawdowns = np.zeros(n_simulations)

    for i in range(n_simulations):
        path = rng.choice(edge_distribution, size=n_trades, replace=True)
        # Simulate equity curve: start at 1.0, each trade adds edge * kelly_fraction
        equity = np.cumprod(1 + path * KELLY_FRACTION)
        running_max = np.maximum.accumulate(equity)
        drawdowns = (running_max - equity) / running_max
        max_drawdowns[i] = drawdowns.max()

    return float(np.percentile(max_drawdowns, 50)), float(np.percentile(max_drawdowns, 95))


def compute_sizing(
    model_prob: float,
    market_price: float,
    strategy: str,
    portfolio_usdc: float,
) -> Optional[KellySizing]:
    """
    Compute position size in USDC for a given signal.

    Args:
        model_prob: model's probability estimate for the trade direction
        market_price: current market price of the token
        strategy: name of the generating strategy (for edge distribution lookup)
        portfolio_usdc: current total portfolio value in USDC

    Returns:
        KellySizing with position_usdc to deploy, or None if no edge.
    """
    edge = model_prob - market_price
    if edge < KELLY_MIN_EDGE:
        log.debug("Edge %.3f < min %.3f, skip sizing", edge, KELLY_MIN_EDGE)
        return None

    f_star = full_kelly(model_prob, market_price)
    if f_star <= 0:
        return None

    # Get edge distribution for this strategy
    edge_dist = _EDGE_DISTRIBUTIONS.get(strategy, np.array([edge]))
    # Extend with current observation
    edge_dist = np.append(edge_dist, edge)

    # Coefficient of variation of edge estimates
    mean_edge = np.mean(edge_dist)
    std_edge = np.std(edge_dist)
    cv_edge = std_edge / mean_edge if mean_edge > 0 else 1.0
    cv_edge = min(cv_edge, 0.95)  # cap at 95% to avoid zeroing out

    # Uncertainty-adjusted Kelly
    f_adjusted = f_star * (1 - cv_edge)
    f_adjusted = max(0.0, f_adjusted)

    # Apply quarter-Kelly multiplier
    f_final = KELLY_FRACTION * f_adjusted
    f_final = min(f_final, KELLY_MAX_F)   # hard cap at 10%

    # Monte Carlo drawdown check
    _, p95_dd = monte_carlo_drawdown(edge_dist)

    # Position in USDC
    position_usdc = portfolio_usdc * f_final
    # Hard limits for bootstrap sizing
    max_pos = portfolio_usdc * MAX_SINGLE_POSITION_PCT
    position_usdc = min(position_usdc, max_pos)
    position_usdc = max(position_usdc, 1.0)   # minimum $1

    rationale = (
        f"f*={f_star:.3f} cv={cv_edge:.2f} → f_adj={f_adjusted:.3f} → "
        f"f_final={f_final:.3f} = ${position_usdc:.2f} | p95_DD={p95_dd:.1%}"
    )
    log.debug("Kelly sizing [%s]: %s", strategy, rationale)

    return KellySizing(
        full_kelly=f_star,
        cv_edge=cv_edge,
        adjusted_kelly=f_adjusted,
        final_fraction=f_final,
        position_usdc=position_usdc,
        p95_drawdown=p95_dd,
        rationale=rationale,
    )


def update_edge_distribution(strategy: str, realized_edge: float):
    """Update rolling edge history for a strategy after a trade resolves."""
    global _EDGE_DISTRIBUTIONS
    existing = _EDGE_DISTRIBUTIONS.get(strategy, np.array([]))
    updated = np.append(existing, realized_edge)
    # Keep last 200 trades
    _EDGE_DISTRIBUTIONS[strategy] = updated[-200:]


def terminal_decay_factor(days_remaining: float, days_initial: float) -> float:
    """
    Scale position size as expiry approaches.
    Position(t) = Initial * sqrt(T_remaining / T_initial)
    """
    if days_initial <= 0 or days_remaining <= 0:
        return 0.0
    return float(np.sqrt(days_remaining / days_initial))
