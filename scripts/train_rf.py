"""
Train Random Forest model on Becker dataset.
Run: python scripts/train_rf.py

Saves model to models/rf_model.joblib
"""
import sys
import os
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

import logging
import numpy as np
import pandas as pd
from pathlib import Path

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger(__name__)


def build_features(df: pd.DataFrame) -> tuple[np.ndarray, np.ndarray]:
    """Build feature matrix from Becker trade data."""
    from signals.rf_model import _encode_features, _CATEGORIES

    features = []
    labels = []

    for _, row in df.iterrows():
        try:
            price = float(row.get("price", 0.5))
            volume = float(row.get("volume", 0))
            days = float(row.get("days_remaining", 7))
            outcome = str(row.get("outcome", ""))
            if outcome not in ("yes", "no"):
                continue

            X = _encode_features(
                market_price=price,
                volume_24h=volume * 24,   # scale up from single trade
                momentum_7d=0.0,          # not available per-trade
                days_to_expiry=days,
                liquidity_depth=volume * 10,
                bid_ask_spread=0.02,
                ofi=0.0,
                category="other",
            )
            features.append(X.flatten())
            labels.append(1 if outcome == "yes" else 0)
        except Exception:
            continue

    return np.array(features), np.array(labels)


def train():
    from backtest.becker import BeckerDataset
    from sklearn.ensemble import RandomForestClassifier
    from sklearn.model_selection import cross_val_score
    from sklearn.metrics import roc_auc_score
    import joblib

    log.info("Loading Becker dataset...")
    ds = BeckerDataset()
    ds.connect()

    # Load a representative sample
    df = ds.get_trades(limit=500_000)
    if df.empty:
        log.error("No data loaded. Make sure Becker dataset is downloaded.")
        return

    log.info("Building features from %d trades...", len(df))
    X, y = build_features(df)
    log.info("Feature matrix: %s, labels: %s (%.1f%% YES)", X.shape, y.shape, y.mean() * 100)

    if len(X) < 1000:
        log.error("Too few samples to train. Need Becker dataset.")
        return

    log.info("Training Random Forest (200 trees)...")
    from config.settings import RF_N_ESTIMATORS
    clf = RandomForestClassifier(
        n_estimators=RF_N_ESTIMATORS,
        max_features="sqrt",
        min_samples_leaf=50,
        class_weight="balanced",
        n_jobs=-1,
        random_state=42,
    )

    scores = cross_val_score(clf, X, y, cv=5, scoring="roc_auc")
    log.info("CV ROC-AUC: %.3f ± %.3f", scores.mean(), scores.std())

    clf.fit(X, y)
    y_pred = clf.predict_proba(X)[:, 1]
    auc = roc_auc_score(y, y_pred)
    log.info("Train ROC-AUC: %.3f", auc)

    Path("models").mkdir(exist_ok=True)
    joblib.dump(clf, "models/rf_model.joblib")
    log.info("Model saved to models/rf_model.joblib")
    ds.close()


if __name__ == "__main__":
    train()
