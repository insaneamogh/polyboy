"""
Order Flow Imbalance (OFI) signal.

OFI = (bid_volume - ask_volume) / (bid_volume + ask_volume)

Research finding: OFI ratios exceeding 0.65 predict price increases within
15-30 minutes with 58% accuracy (vs random baseline).

Used as a confirmation signal — not a standalone entry trigger.
"""
from __future__ import annotations

import logging
from typing import Optional

from signals.base import SignalResult
from config.settings import OFI_DEPTH_LEVELS, OFI_BULLISH_THRESHOLD, OFI_BEARISH_THRESHOLD

log = logging.getLogger(__name__)


def compute_ofi(
    bids: list[tuple[float, float]],
    asks: list[tuple[float, float]],
    depth: int = OFI_DEPTH_LEVELS,
) -> float:
    """
    Compute Order Flow Imbalance from L2 orderbook.

    Args:
        bids: [(price, size), ...] sorted descending
        asks: [(price, size), ...] sorted ascending
        depth: how many levels to include

    Returns:
        OFI in [-1, +1]. Positive = more buy pressure.
    """
    bid_vol = sum(size for _, size in bids[:depth])
    ask_vol = sum(size for _, size in asks[:depth])
    total = bid_vol + ask_vol
    if total == 0:
        return 0.0
    return (bid_vol - ask_vol) / total


def ofi_signal(
    market_id: str,
    yes_token_id: str,
    yes_price: float,
    bids: list[tuple[float, float]],
    asks: list[tuple[float, float]],
) -> Optional[SignalResult]:
    """
    Generate a directional signal based on order flow imbalance.
    Returns None if OFI is not extreme enough.
    """
    ofi = compute_ofi(bids, asks)

    if ofi >= OFI_BULLISH_THRESHOLD:
        # Strong buy pressure → price likely to rise → BUY YES
        confidence = min(0.75, 0.58 + (ofi - OFI_BULLISH_THRESHOLD) * 0.5)
        # Model prob: use OFI-adjusted midprice estimate
        model_prob = min(0.95, yes_price * (1 + (ofi - 0.5) * 0.15))
        edge = model_prob - yes_price
        if edge < 0.03:
            return None
        return SignalResult(
            market_id=market_id,
            token_id=yes_token_id,
            direction="YES",
            model_prob=model_prob,
            market_price=yes_price,
            edge=edge,
            confidence=confidence,
            strategy="order_flow",
            rationale=f"OFI={ofi:.3f} > {OFI_BULLISH_THRESHOLD} → bullish pressure",
        )

    if ofi <= OFI_BEARISH_THRESHOLD:
        # Strong sell pressure → price likely to fall → BUY NO
        confidence = min(0.75, 0.58 + (abs(ofi) - abs(OFI_BEARISH_THRESHOLD)) * 0.5)
        no_price = 1 - yes_price
        model_no_prob = min(0.95, no_price * (1 + (abs(ofi) - 0.5) * 0.15))
        edge = model_no_prob - no_price
        if edge < 0.03:
            return None
        return SignalResult(
            market_id=market_id,
            token_id="",   # caller fills in no_token_id
            direction="NO",
            model_prob=model_no_prob,
            market_price=no_price,
            edge=edge,
            confidence=confidence,
            strategy="order_flow",
            rationale=f"OFI={ofi:.3f} < {OFI_BEARISH_THRESHOLD} → bearish pressure",
        )

    return None
