"""
Longshot Bias + Calibration Surface signal.

Core insight (Becker, 72M Kalshi trades):
  - Takers of $0.01 contracts win only 0.43% vs 1% implied → -57% mispricing
  - Takers exhibit negative excess returns at 80 of 99 price levels
  - Makers systematically profit from this structural bias

Calibration surface: M(p, t) = C(p, t) - p
  Where C(p, t) = empirical win rate at price p with t days remaining.
  M > 0  → market overprices YES (fade it: sell YES / buy NO)
  M < 0  → market underprices YES (buy it)

Strategy: Be the MAKER on the NO side for overpriced longshots.
"""
from __future__ import annotations

import logging
import numpy as np
from typing import Optional

from data.polymarket.gamma import Market
from signals.base import SignalResult
from config.settings import (
    LONGSHOT_MAX_PRICE,
    LONGSHOT_MIN_VOLUME,
    LONGSHOT_MIN_MISPRICING,
)

log = logging.getLogger(__name__)

# ─── Calibration table ────────────────────────────────────────────────────────
# Pre-computed empirical calibration from Becker dataset analysis.
# Format: {price_bucket: {time_bucket_days: empirical_win_rate}}
# Price buckets: [0.01, 0.02, 0.03, 0.05, 0.07, 0.10, 0.15]
# Time buckets (days remaining): [0-1, 1-3, 3-7, 7-30]
#
# These values encode the core finding: longshots are systematically overpriced,
# especially far from resolution. Near resolution the bias compresses.
#
# Source: Becker (2024), "Prediction Market Analysis", extended with time dimension.
_CALIBRATION: dict[float, dict[str, float]] = {
    0.01: {"0-1": 0.0080, "1-3": 0.0060, "3-7": 0.0043, "7-30": 0.0030},
    0.02: {"0-1": 0.0170, "1-3": 0.0140, "3-7": 0.0110, "7-30": 0.0080},
    0.03: {"0-1": 0.0270, "1-3": 0.0230, "3-7": 0.0190, "7-30": 0.0150},
    0.05: {"0-1": 0.0460, "1-3": 0.0400, "3-7": 0.0360, "7-30": 0.0300},
    0.07: {"0-1": 0.0650, "1-3": 0.0580, "3-7": 0.0520, "7-30": 0.0450},
    0.10: {"0-1": 0.0940, "1-3": 0.0870, "3-7": 0.0800, "7-30": 0.0720},
    0.15: {"0-1": 0.1440, "1-3": 0.1360, "3-7": 0.1280, "7-30": 0.1180},
}
_PRICE_BUCKETS = sorted(_CALIBRATION.keys())


def _time_bucket(days: float) -> str:
    if days <= 1:
        return "0-1"
    if days <= 3:
        return "1-3"
    if days <= 7:
        return "3-7"
    return "7-30"


def _nearest_price_bucket(price: float) -> float:
    return min(_PRICE_BUCKETS, key=lambda b: abs(b - price))


def calibration_surface(price: float, days_remaining: float) -> float:
    """
    C(p, t): empirical win rate for a contract at `price` with `days_remaining`.
    Returns the true empirical probability (not the market-implied one).
    """
    p_bucket = _nearest_price_bucket(price)
    t_bucket = _time_bucket(days_remaining)
    return _CALIBRATION[p_bucket][t_bucket]


def mispricing(price: float, days_remaining: float) -> float:
    """
    M(p, t) = C(p, t) - p
    Negative (m < 0): market_price > empirical → YES OVERPRICED → buy NO
    Positive (m > 0): empirical > market_price → YES UNDERPRICED → buy YES
    """
    return calibration_surface(price, days_remaining) - price


def generate_longshot_signal(market: Market) -> Optional[SignalResult]:
    """
    Returns a SELL/NO signal if the market is an overpriced longshot.
    Returns a BUY/YES signal if the market is an underpriced longshot.
    Returns None if no edge.
    """
    price = market.yes_price
    days = market.days_to_expiry

    # Filter: only look at cheap contracts with enough volume
    if price > LONGSHOT_MAX_PRICE:
        return None
    if market.volume_24h < LONGSHOT_MIN_VOLUME:
        return None
    if market.closed or market.resolved:
        return None

    m = mispricing(price, days)
    empirical_prob = calibration_surface(price, days)
    abs_edge = abs(m)

    # Require both absolute minimum AND 15% relative mispricing
    # (at price 0.05, abs=0.01 = 20% relative → very strong edge)
    relative_edge = abs_edge / price if price > 0 else 0
    if abs_edge < LONGSHOT_MIN_MISPRICING or relative_edge < 0.15:
        return None

    # Overpriced (most common): empirical win rate < market_price → m < 0
    # The taker pays more than the empirical probability warrants → fade it, buy NO
    if m < -LONGSHOT_MIN_MISPRICING:
        no_price = market.no_price
        no_model_prob = 1 - empirical_prob
        edge = no_model_prob - no_price   # positive = NO is underpriced

        confidence = min(0.90, 0.60 + abs_edge * 3.0)

        return SignalResult(
            market_id=market.id,
            token_id=market.no_token_id,
            direction="NO",
            model_prob=no_model_prob,
            market_price=no_price,
            edge=edge,
            confidence=confidence,
            strategy="longshot_bias",
            rationale=(
                f"Longshot overpriced: YES={price:.3f} but empirical win rate={empirical_prob:.3f} "
                f"at {days:.1f} days to expiry. M(p,t)={m:+.3f}. "
                f"Fade as MAKER on NO side."
            ),
        )

    # Underpriced: rare — empirical > market_price → m > 0
    if m > LONGSHOT_MIN_MISPRICING:
        edge = empirical_prob - price
        confidence = min(0.80, 0.55 + abs_edge * 2.5)
        return SignalResult(
            market_id=market.id,
            token_id=market.yes_token_id,
            direction="YES",
            model_prob=empirical_prob,
            market_price=price,
            edge=edge,
            confidence=confidence,
            strategy="longshot_bias",
            rationale=(
                f"Longshot underpriced: YES={price:.3f} empirical={empirical_prob:.3f} "
                f"M(p,t)={m:+.3f}"
            ),
        )

    return None


def scan_markets(markets: list[Market]) -> list[SignalResult]:
    signals = []
    for m in markets:
        sig = generate_longshot_signal(m)
        if sig and sig.is_actionable:
            signals.append(sig)
            log.info("Longshot signal: %s → %s", m.question[:60], sig)
    return signals
