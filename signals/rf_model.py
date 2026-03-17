"""
Random Forest probability estimator.

Features:
  - market_price        : current YES midprice
  - volume_24h          : 24h USDC volume
  - momentum_7d         : (price_now - price_7d_ago) / price_7d_ago
  - days_to_expiry      : days until resolution
  - liquidity_depth     : sum of top-5 bids + asks (USDC)
  - bid_ask_spread      : best_ask - best_bid
  - ofi                 : order flow imbalance (top-5 levels)
  - category_*          : one-hot encoded market category

Entry rule: market_price <= model_prob * 0.5  (2× below model value)
Exit rule:  market_price >= model_prob * 0.9  (converged)

Training: use Becker dataset via scripts/train_rf.py
"""
from __future__ import annotations

import logging
import os
from pathlib import Path
from typing import Optional

import numpy as np

from data.polymarket.gamma import Market
from signals.base import SignalResult
from config.settings import (
    RF_MODEL_PATH,
    RF_MIN_PROB,
    RF_ENTRY_THRESHOLD,
    RF_EXIT_THRESHOLD,
)

log = logging.getLogger(__name__)

_CATEGORIES = [
    "crypto", "politics", "sports", "science", "business",
    "culture", "economics", "technology", "other"
]

_model = None


def load_model():
    global _model
    path = Path(RF_MODEL_PATH)
    if path.exists():
        import joblib
        _model = joblib.load(path)
        log.info("RF model loaded from %s", path)
    else:
        log.warning(
            "RF model not found at %s. Run scripts/train_rf.py first. "
            "Falling back to market price as proxy.",
            path
        )
        _model = None


def _encode_features(
    market_price: float,
    volume_24h: float,
    momentum_7d: float,
    days_to_expiry: float,
    liquidity_depth: float,
    bid_ask_spread: float,
    ofi: float,
    category: str,
) -> np.ndarray:
    cat_vec = [1.0 if c == category.lower() else 0.0 for c in _CATEGORIES]
    features = [
        market_price,
        np.log1p(volume_24h),
        momentum_7d,
        np.log1p(days_to_expiry),
        np.log1p(liquidity_depth),
        bid_ask_spread,
        ofi,
        *cat_vec,
    ]
    return np.array(features, dtype=np.float32).reshape(1, -1)


def predict_probability(
    market_price: float,
    volume_24h: float,
    days_to_expiry: float,
    liquidity_depth: float,
    bid_ask_spread: float,
    ofi: float,
    category: str,
    momentum_7d: float = 0.0,
) -> tuple[float, float]:
    """
    Returns (probability, confidence).
    If model not loaded, returns (market_price, 0.4) as fallback.
    """
    if _model is None:
        return market_price, 0.40

    X = _encode_features(
        market_price, volume_24h, momentum_7d, days_to_expiry,
        liquidity_depth, bid_ask_spread, ofi, category
    )
    prob = float(_model.predict_proba(X)[0][1])
    # Confidence proxy: distance from 0.5 (certainty of direction)
    confidence = min(0.85, 0.50 + abs(prob - 0.5) * 0.80)
    return prob, confidence


def generate_rf_signal(
    market: Market,
    ofi: float = 0.0,
    momentum_7d: float = 0.0,
    bids: Optional[list] = None,
    asks: Optional[list] = None,
) -> Optional[SignalResult]:
    """
    Generate a signal if the RF model sees significant mispricing.
    Entry rule: market_price <= model_prob * RF_ENTRY_THRESHOLD
    """
    # Compute liquidity depth from orderbook if provided
    if bids and asks:
        depth = 5
        liq = sum(s for _, s in bids[:depth]) + sum(s for _, s in asks[:depth])
        spread = (asks[0][0] - bids[0][0]) if bids and asks else 0.02
    else:
        liq = market.liquidity
        spread = 0.02

    prob, conf = predict_probability(
        market_price=market.yes_price,
        volume_24h=market.volume_24h,
        days_to_expiry=market.days_to_expiry,
        liquidity_depth=liq,
        bid_ask_spread=spread,
        ofi=ofi,
        category=market.category,
        momentum_7d=momentum_7d,
    )

    if prob < RF_MIN_PROB and (1 - prob) < RF_MIN_PROB:
        return None   # not confident in either direction

    price = market.yes_price
    edge = prob - price

    # Entry rule: price must be at least 2x below model value
    if price > prob * RF_ENTRY_THRESHOLD:
        return None

    direction = "YES"
    return SignalResult(
        market_id=market.id,
        token_id=market.yes_token_id,
        direction=direction,
        model_prob=prob,
        market_price=price,
        edge=edge,
        confidence=conf,
        strategy="random_forest",
        rationale=(
            f"RF: model_prob={prob:.3f} vs market={price:.3f}. "
            f"Market price is {prob/price:.1f}x below model estimate."
        ),
    )


def should_exit(market_price: float, model_prob: float) -> bool:
    """Exit when price has converged to 90% of model estimate."""
    return market_price >= model_prob * RF_EXIT_THRESHOLD
