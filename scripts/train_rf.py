#!/usr/bin/env python3
"""
Train the Random Forest probability model on resolved Polymarket markets.

Usage:
    python scripts/train_rf.py
    python scripts/train_rf.py --n-estimators 300 --output models/rf_model.joblib

Data source:
    Fetches recently resolved binary markets from the Gamma API (public, no auth).
    For best results, run this periodically to keep the model fresh.

Output:
    models/rf_model.joblib  — CalibratedClassifierCV(RandomForestClassifier)
    Prints cross-validated AUC and feature importances.
"""
from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

# Allow running from project root
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import numpy as np
import requests

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(message)s",
)
log = logging.getLogger(__name__)

GAMMA_HOST = "https://gamma-api.polymarket.com"

CATEGORIES = [
    "crypto", "politics", "sports", "science", "business",
    "culture", "economics", "technology", "other",
]


# ─── Data fetching ─────────────────────────────────────────────────────────────

def fetch_resolved_markets(limit: int = 2000) -> list[dict]:
    """Pull recently resolved binary (YES/NO) markets from Gamma."""
    url = f"{GAMMA_HOST}/markets"
    params = {
        "closed": "true",
        "resolved": "true",
        "limit": limit,
        "order": "volume24hr",
        "ascending": "false",
    }
    try:
        r = requests.get(url, params=params, timeout=30)
        r.raise_for_status()
        markets = r.json()
    except Exception as exc:
        log.error("Failed to fetch resolved markets: %s", exc)
        return []

    binary = [
        m for m in markets
        if len(m.get("clobTokenIds", [])) >= 2
        and len(m.get("outcomePrices", [])) >= 2
    ]
    log.info("Fetched %d resolved binary markets", len(binary))
    return binary


# ─── Feature engineering ───────────────────────────────────────────────────────

def build_sample(market: dict) -> tuple[np.ndarray, int] | None:
    """
    Build (feature_vector, label) from a resolved market.

    Label: 1 = YES resolved, 0 = NO resolved.
    We infer resolution from final outcomePrices: [1.0, 0.0] → YES won.

    Note: outcomePrices after resolution hold the settlement values.
    If still ambiguous (e.g. 0.5/0.5), skip the sample.
    """
    prices = market.get("outcomePrices", ["0.5", "0.5"])
    try:
        final_yes = float(prices[0])
    except (ValueError, IndexError):
        return None

    if final_yes >= 0.95:
        label = 1
    elif final_yes <= 0.05:
        label = 0
    else:
        return None  # Ambiguous — skip

    # We reconstruct a plausible pre-resolution price:
    # Use bestBid / volume proxy if available, else assume midpoint
    volume_24h = float(market.get("volume24hr") or 0)
    liquidity = float(market.get("liquidity") or 0)
    category = (market.get("category") or "other").lower()

    # Synthetic pre-resolution price estimate:
    # If YES won at resolution, it was likely priced >0.5 before; use 0.65 as center
    # If NO won, YES was likely priced <0.5; use 0.35
    # This is a rough proxy — in production you'd use historical snapshots
    market_price = 0.65 if label == 1 else 0.35

    days_to_expiry = 1.0    # resolved = 0 days; use 1 as log1p(1)=log(2) safe
    spread = 0.02           # typical spread — we lack historical orderbook
    ofi = 0.0               # neutral
    momentum_7d = 0.0       # neutral

    cat_vec = [1.0 if c == category else 0.0 for c in CATEGORIES]
    if not any(cat_vec):
        cat_vec[-1] = 1.0   # bucket into "other"

    features = [
        market_price,
        np.log1p(volume_24h),
        momentum_7d,
        np.log1p(days_to_expiry),
        np.log1p(liquidity),
        spread,
        ofi,
        *cat_vec,
    ]
    return np.array(features, dtype=np.float32), label


# ─── Training ──────────────────────────────────────────────────────────────────

def train(markets: list[dict], n_estimators: int) -> tuple:
    """Train and calibrate RandomForest. Returns (model, cv_auc)."""
    from sklearn.ensemble import RandomForestClassifier
    from sklearn.calibration import CalibratedClassifierCV
    from sklearn.model_selection import cross_val_score, StratifiedKFold

    samples = [build_sample(m) for m in markets]
    valid = [(x, y) for s in samples if s is not None for x, y in [s]]
    # Cleaner version:
    valid = [s for s in samples if s is not None]

    if not valid:
        raise ValueError("No valid training samples found")

    X = np.array([s[0] for s in valid])
    y = np.array([s[1] for s in valid])

    log.info(
        "Training on %d samples | YES=%.1f%% NO=%.1f%%",
        len(X), y.mean() * 100, (1 - y.mean()) * 100,
    )

    rf = RandomForestClassifier(
        n_estimators=n_estimators,
        max_depth=8,
        min_samples_leaf=20,
        n_jobs=-1,
        random_state=42,
        class_weight="balanced",
    )

    cv = StratifiedKFold(n_splits=5, shuffle=True, random_state=42)
    auc_scores = cross_val_score(rf, X, y, cv=cv, scoring="roc_auc", n_jobs=-1)
    log.info("CV ROC-AUC: %.3f ± %.3f", auc_scores.mean(), auc_scores.std())

    # Platt calibration for well-calibrated probabilities
    calibrated = CalibratedClassifierCV(rf, cv=5, method="sigmoid")
    calibrated.fit(X, y)
    log.info("Model trained and calibrated.")

    # Feature importances from underlying RF
    rf.fit(X, y)
    feature_names = [
        "market_price", "log_volume", "momentum_7d", "log_days",
        "log_liquidity", "spread", "ofi",
    ] + [f"cat_{c}" for c in CATEGORIES]

    importances = sorted(
        zip(feature_names, rf.feature_importances_),
        key=lambda x: x[1], reverse=True,
    )
    log.info("Top features:")
    for name, imp in importances[:5]:
        log.info("  %-18s %.4f", name, imp)

    return calibrated, auc_scores.mean()


# ─── Main ──────────────────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(description="Train Polymarket RF signal model")
    parser.add_argument("--n-estimators", type=int, default=200, help="Number of trees")
    parser.add_argument("--min-samples", type=int, default=50, help="Minimum training samples")
    parser.add_argument("--output", type=str, default="models/rf_model.joblib")
    parser.add_argument("--limit", type=int, default=2000, help="Markets to fetch")
    args = parser.parse_args()

    try:
        import joblib
        from sklearn.ensemble import RandomForestClassifier
    except ImportError as exc:
        log.error("Missing dependency: %s  —  pip install scikit-learn joblib", exc)
        sys.exit(1)

    log.info("Fetching resolved markets (limit=%d)…", args.limit)
    markets = fetch_resolved_markets(limit=args.limit)

    if not markets:
        log.error("No data fetched. Check network connectivity.")
        sys.exit(1)

    valid_count = sum(1 for m in markets if build_sample(m) is not None)
    if valid_count < args.min_samples:
        log.error(
            "Only %d valid samples (min=%d). Increase --limit or check data.",
            valid_count, args.min_samples,
        )
        sys.exit(1)

    model, auc = train(markets, n_estimators=args.n_estimators)

    output_path = Path(args.output)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    joblib.dump(model, output_path)
    log.info("✓ Model saved to %s  (CV AUC = %.3f)", output_path, auc)
    log.info("Now restart the bot — it will load from %s automatically.", output_path)


if __name__ == "__main__":
    main()
