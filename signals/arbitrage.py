"""
Arbitrage signal: complete-set arbitrage on binary and multi-outcome markets.

Binary invariant:  YES_price + NO_price = 1.00
Violation:
  arb_gap > 0 → buy both (guaranteed $1 at resolution, paid < $1)
  arb_gap < 0 → sell both (collect > $1 now, pay $1 at resolution — requires existing position)

Minimum profitable gap after Polygon gas (~$0.01 per tx, 2 txs needed):
  min_arb = (2 * gas_cost) / position_size
"""
from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Optional

from data.polymarket.gamma import Market
from signals.base import SignalResult
from config.settings import ARB_MIN_GAP, ARB_MIN_POSITION_USDC

log = logging.getLogger(__name__)

GAS_COST_USDC = 0.01   # ~$0.01 per tx on Polygon


@dataclass
class ArbOpportunity:
    market: Market
    yes_price: float
    no_price: float
    arb_gap: float          # 1 - (yes + no): positive = buy both
    direction: str          # "BUY_BOTH" | "SELL_BOTH"
    net_profit_pct: float   # after gas
    min_position_usdc: float

    @property
    def is_profitable(self) -> bool:
        return self.net_profit_pct > 0 and self.min_position_usdc >= ARB_MIN_POSITION_USDC

    def __repr__(self) -> str:
        return (
            f"Arb({self.direction} | gap={self.arb_gap:+.4f} "
            f"profit={self.net_profit_pct:.2%} minpos=${self.min_position_usdc:.0f})"
        )


def check_binary_arb(market: Market) -> Optional[ArbOpportunity]:
    """
    Check a single binary market for complete-set arbitrage.
    """
    yes_p = market.yes_price
    no_p = market.no_price
    arb_gap = 1.0 - (yes_p + no_p)

    if abs(arb_gap) < ARB_MIN_GAP:
        return None

    # Buying both: cost = yes_p + no_p, payout = 1.00
    # Minimum position to cover gas: 2 * gas / arb_gap
    min_pos = (2 * GAS_COST_USDC) / arb_gap if arb_gap > 0 else float("inf")
    net_profit_pct = arb_gap - (2 * GAS_COST_USDC / max(min_pos, ARB_MIN_POSITION_USDC))

    direction = "BUY_BOTH" if arb_gap > 0 else "SELL_BOTH"

    return ArbOpportunity(
        market=market,
        yes_price=yes_p,
        no_price=no_p,
        arb_gap=arb_gap,
        direction=direction,
        net_profit_pct=net_profit_pct,
        min_position_usdc=max(min_pos, ARB_MIN_POSITION_USDC),
    )


def arb_to_signals(arb: ArbOpportunity) -> list[SignalResult]:
    """Convert an arb opportunity into two SignalResults (one per leg)."""
    signals = []
    if arb.direction == "BUY_BOTH":
        # Buy YES leg
        signals.append(SignalResult(
            market_id=arb.market.id,
            token_id=arb.market.yes_token_id,
            direction="YES",
            model_prob=1.0,    # guaranteed payout at resolution
            market_price=arb.yes_price,
            edge=1.0 - arb.yes_price,
            confidence=0.99,
            strategy="arbitrage",
            rationale=(
                f"Complete-set arb: YES({arb.yes_price:.3f})+NO({arb.no_price:.3f})"
                f"={arb.yes_price+arb.no_price:.3f} < 1.00. Gap={arb.arb_gap:.4f}"
            ),
        ))
        # Buy NO leg
        signals.append(SignalResult(
            market_id=arb.market.id,
            token_id=arb.market.no_token_id,
            direction="NO",
            model_prob=1.0,
            market_price=arb.no_price,
            edge=1.0 - arb.no_price,
            confidence=0.99,
            strategy="arbitrage",
            rationale=f"Complete-set arb NO leg. Gap={arb.arb_gap:.4f}",
        ))
    return signals


def scan_markets(markets: list[Market]) -> list[ArbOpportunity]:
    """Scan all binary markets for arbitrage opportunities."""
    opportunities = []
    for m in markets:
        if m.closed or m.resolved:
            continue
        arb = check_binary_arb(m)
        if arb and arb.is_profitable:
            opportunities.append(arb)
            log.info("ARB: %s | %s", m.question[:60], arb)
    return opportunities
