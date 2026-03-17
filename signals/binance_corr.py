"""
Binance price momentum → Polymarket crypto market signal.

Strategy:
1. Track rolling 30-min return on BTC/ETH/SOL
2. Find Polymarket markets that depend on the same underlying
   (e.g. "Will BTC exceed $X by end of month?")
3. If Binance moved significantly but Polymarket hasn't repriced:
   → trade the lag (3–15 min window before market catches up)
4. Optionally: open delta-neutral hedge on Binance futures

Key math:
  lag_score = btc_return_30m - poly_price_change_30m
  If lag_score > lag_threshold AND |btc_return| > move_threshold → signal
"""
from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from typing import Optional

from data.polymarket.gamma import Market
from signals.base import SignalResult
from config.settings import (
    BINANCE_RETURN_WINDOW_MIN,
    BINANCE_MOVE_THRESHOLD,
    BINANCE_LAG_THRESHOLD,
)

log = logging.getLogger(__name__)


@dataclass
class CryptoMarketMatch:
    """A Polymarket market matched to a Binance symbol + direction."""
    market: Market
    symbol: str          # e.g. "BTC/USDT"
    direction: str       # "ABOVE" | "BELOW" (resolves YES if price is above/below strike)
    strike: Optional[float] = None   # dollar level in question


# ─── Market → symbol matcher ─────────────────────────────────────────────────

_SYMBOL_PATTERNS = [
    (r"\b(BTC|Bitcoin)\b", "BTC/USDT"),
    (r"\b(ETH|Ethereum)\b", "ETH/USDT"),
    (r"\b(SOL|Solana)\b", "SOL/USDT"),
    (r"\b(BNB)\b", "BNB/USDT"),
]

_STRIKE_PATTERN = re.compile(r"\$\s*([\d,]+(?:\.\d+)?)[kK]?")


def _parse_strike(question: str) -> Optional[float]:
    m = _STRIKE_PATTERN.search(question)
    if m:
        val = float(m.group(1).replace(",", ""))
        if "k" in m.group(0).lower():
            val *= 1000
        return val
    return None


def match_market_to_symbol(market: Market) -> Optional[CryptoMarketMatch]:
    """Try to match a market question to a Binance trading symbol."""
    q = market.question
    for pattern, symbol in _SYMBOL_PATTERNS:
        if re.search(pattern, q, re.IGNORECASE):
            strike = _parse_strike(q)
            # Determine direction from question phrasing
            direction = "ABOVE"
            if re.search(r"\b(below|under|less than|not reach)\b", q, re.IGNORECASE):
                direction = "BELOW"
            return CryptoMarketMatch(
                market=market,
                symbol=symbol,
                direction=direction,
                strike=strike,
            )
    return None


def generate_binance_signal(
    match: CryptoMarketMatch,
    binance_return: float,         # 30-min return on the matched symbol
    current_price: float,          # current Binance spot price
) -> Optional[SignalResult]:
    """
    Generate a Polymarket trade signal based on Binance momentum.

    If BTC is up 4% in 30m and the Polymarket "BTC > $90K" market
    hasn't repriced, we buy YES (price should catch up).
    """
    market = match.market
    yes_price = market.yes_price
    strike = match.strike

    # If we don't know the strike, fall back to momentum-only signal
    if strike is None:
        # Pure momentum: big move → YES should rise (ABOVE framing)
        if abs(binance_return) < BINANCE_MOVE_THRESHOLD:
            return None

        if binance_return > 0:
            model_prob = min(0.95, yes_price + binance_return * 2.0)
            direction = "YES" if match.direction == "ABOVE" else "NO"
        else:
            model_prob = max(0.05, yes_price + binance_return * 2.0)
            direction = "NO" if match.direction == "ABOVE" else "YES"

        edge = model_prob - yes_price
        if abs(edge) < BINANCE_LAG_THRESHOLD:
            return None

        token_id = market.yes_token_id if direction == "YES" else market.no_token_id
        price = yes_price if direction == "YES" else market.no_price
        mp = model_prob if direction == "YES" else (1 - model_prob)

        return SignalResult(
            market_id=market.id,
            token_id=token_id,
            direction=direction,
            model_prob=mp,
            market_price=price,
            edge=mp - price,
            confidence=0.65,
            strategy="binance_correlation",
            rationale=(
                f"{match.symbol} return={binance_return:+.2%} over {BINANCE_RETURN_WINDOW_MIN}m. "
                f"Polymarket price lag detected."
            ),
        )

    # Known strike: compute probability from distance
    # If strike = $90K and current BTC = $92K → higher P(>$90K)
    # Rough: P(above strike) ~ normal CDF of distance
    import numpy as np
    from scipy.stats import norm

    # Estimate daily vol from 30m return (annualize then scale)
    daily_vol_estimate = abs(binance_return) * np.sqrt(48) * 0.5  # 0.5 dampening
    days_left = max(market.days_to_expiry, 0.1)

    # Log-normal model for terminal price
    # P(S_T > K) = N(d2) where d2 = ln(S/K) / (vol * sqrt(T))
    vol = max(daily_vol_estimate, 0.02)  # floor at 2% daily vol
    t_years = days_left / 365.0
    if current_price > 0 and strike > 0:
        d2 = np.log(current_price / strike) / (vol * np.sqrt(t_years))
        model_prob_above = norm.cdf(d2)
    else:
        return None

    model_prob_above = max(0.01, min(0.99, model_prob_above))
    model_prob = model_prob_above if match.direction == "ABOVE" else (1 - model_prob_above)

    edge = model_prob - yes_price
    if abs(edge) < BINANCE_LAG_THRESHOLD:
        return None
    if abs(binance_return) < BINANCE_MOVE_THRESHOLD:
        return None

    direction = "YES" if edge > 0 else "NO"
    token_id = market.yes_token_id if direction == "YES" else market.no_token_id
    price = yes_price if direction == "YES" else market.no_price
    mp = model_prob if direction == "YES" else (1 - model_prob)

    return SignalResult(
        market_id=market.id,
        token_id=token_id,
        direction=direction,
        model_prob=mp,
        market_price=price,
        edge=mp - price,
        confidence=min(0.80, 0.60 + abs(edge)),
        strategy="binance_correlation",
        rationale=(
            f"{match.symbol} @ ${current_price:,.0f} vs strike ${strike:,.0f}. "
            f"30m return={binance_return:+.2%}. "
            f"Model P(>strike)={model_prob_above:.3f} vs market={yes_price:.3f}"
        ),
    )
